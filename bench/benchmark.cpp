#include "crr.hpp"
#include "crr_identity.hpp"
#include "crr_auto.hpp"
#ifdef CRR_ENABLE_CUDA
#include "crr_gpu.hpp"
#endif

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {
int positive(std::string_view text) {
    int n = 0;
    auto parsed = std::from_chars(text.data(), text.data() + text.size(), n);
    if (parsed.ec != std::errc() || parsed.ptr != text.data() + text.size() || n < 1)
        throw std::invalid_argument("expected a positive integer");
    return n;
}

// American portfolio with reproducible moneyness, volatility and dividend yield.
std::vector<crr::Option> portfolio(int batch) {
    std::vector<crr::Option> options;
    options.reserve(batch);
    for (int i = 0; i < batch; ++i)
        options.push_back({90.0 + i % 21, 100.0, 0.04, 0.01 * (i % 4),
                           0.18 + 0.01 * (i % 5), 1.0,
                           i % 2 ? crr::Kind::Call : crr::Kind::Put,
                           crr::Style::American});
    return options;
}

struct Run {
    std::vector<double> prices;
    double device_ms = 0;
    std::uint64_t workspace = 0;
    std::uint64_t allocated = 0;
    int fused_levels = 0, threads_per_block = 0, active_blocks_per_sm = 0;
    std::size_t shared_bytes = 0, shared_limit_bytes = 0;
    bool fallback = false;
    double host_window_ms = 0, raw_window_ms = 0;
    std::string actual_method, selection_reason;
};

Run priced_result(crr::GpuResult result, crr::GpuClockTrace trace,
                  std::string actual, std::string reason) {
    return {std::move(result.prices), result.device_ms, result.workspace_bytes, result.allocated_bytes,
            result.fused_levels, result.threads_per_block, result.active_blocks_per_sm, result.shared_bytes,
            result.shared_limit_bytes, result.fallback, trace.host_window_ms, trace.raw_window_ms,
            std::move(actual),std::move(reason)};
}

Run price(const std::string& method, const std::vector<crr::Option>& options, int steps, bool probe,
          const std::string& calibration) {
    if (method == "auto") {
        auto run = crr::price_auto(options,steps,calibration);
        return priced_result(std::move(run.result),{},std::move(run.actual_method),std::move(run.selection_reason));
    }
#ifdef CRR_ENABLE_CUDA
    if (method.rfind("gpu-", 0) == 0) {
        using M = crr::GpuMethod;
        static constexpr std::pair<std::string_view,M> methods[]{
            {"gpu-rolling",M::Rolling}, {"gpu-full",M::Full}, {"gpu-tail128",M::Tail128},
            {"gpu-tail256",M::Tail256}, {"gpu-values128",M::Values128}, {"gpu-values256",M::Values256},
            {"gpu-stocks128",M::Stocks128}, {"gpu-stocks256",M::Stocks256}};
        auto entry = std::find_if(std::begin(methods), std::end(methods),
                                  [&](const auto& item) { return item.first == method; });
        if (entry == std::end(methods)) throw std::invalid_argument("unknown method: " + method);
        crr::GpuClockTrace trace;
        auto result = crr::gpu(options, steps, entry->second, probe ? &trace : nullptr);
        const char* actual = result.fallback ? "gpu-rolling" : method.c_str();
        return priced_result(std::move(result),trace,actual,"explicit");
    }
#endif
    if (method != "cpu-full" && method != "cpu-rolling")
        throw std::invalid_argument("unknown or unbuilt method: " + method);
    const bool full = method == "cpu-full";
    const std::uint64_t n = steps;
    Run run;
    run.actual_method = method;
    run.selection_reason = "explicit";
    run.workspace = sizeof(double) * (2*n + 1 + (full ? (n+1)*(n+2)/2 : n+1));
    run.prices.reserve(options.size());
    for (const auto& option : options)
        run.prices.push_back(full ? crr::full(option, steps) : crr::rolling(option, steps));
    return run;
}
}

int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--fingerprint") {
        std::cout << crr::calibration_fingerprint() << '\n';
        return 0;
    }
    const bool probe = argc == 7 && std::string_view(argv[6]) == "--clock-probe";
    const bool auto_file = argc == 7 && std::string_view(argv[1]) == "auto" && !probe;
    if (argc != 6 && !probe && !auto_file) throw std::invalid_argument(
        "usage: crr_bench METHOD STEPS BATCH WARMUPS REPETITIONS [CALIBRATION_FILE or --clock-probe]");
    const std::string method = argv[1];
    if (probe && method.rfind("gpu-",0) != 0) throw std::invalid_argument("probe requires explicit GPU method");
    const std::string calibration = auto_file ? argv[6] : "";
    const int steps = positive(argv[2]), batch = positive(argv[3]);
    const int warmups = positive(argv[4]), reps = positive(argv[5]);
    const auto options = portfolio(batch);
    std::vector<double> reference;
    for (const auto& option : options) reference.push_back(crr::rolling(option, steps));

    std::cout << "method,steps,batch,warmups,rep,e2e_ms,options_per_s,device_ms,"
                 "workspace_bytes,device_allocated_bytes,max_abs_error,fused_levels,threads_per_block,"
                 "active_blocks_per_sm,shared_bytes,shared_limit_bytes,fallback,actual_method,selection_reason";
    if (probe) std::cout << ",host_event_window_ms,raw_event_window_ms";
    std::cout << '\n' << std::setprecision(17);
    for (int i = -warmups; i < reps; ++i) {
        const auto start = std::chrono::steady_clock::now();
        auto run = price(method, options, steps, probe, calibration);
        const auto stop = std::chrono::steady_clock::now();
        const double ms = std::chrono::duration<double,std::milli>(stop-start).count();
        if (run.prices.size() != reference.size()) throw std::runtime_error("wrong batch size");
        double error = 0;
        for (int j = 0; j < batch; ++j) {
            if (!std::isfinite(reference[j]) || !std::isfinite(run.prices[j]))
                throw std::runtime_error("nonfinite price at index " + std::to_string(j));
            error = std::max(error, std::abs(run.prices[j] - reference[j]));
        }
        if (i >= 0 || error > 1e-8) {
            std::cout << method << ',' << steps << ',' << batch << ',' << warmups << ','
                      << i+1 << ',' << ms << ',' << batch*1000.0/ms << ',';
            if (run.actual_method.rfind("gpu-",0) == 0) std::cout << run.device_ms;
            std::cout << ',' << run.workspace << ',' << run.allocated << ',' << error
                      << ',' << run.fused_levels << ',' << run.threads_per_block << ',' << run.active_blocks_per_sm
                      << ',' << run.shared_bytes << ',' << run.shared_limit_bytes << ',' << run.fallback
                      << ',' << run.actual_method << ',' << run.selection_reason;
            if (probe) std::cout << ',' << run.host_window_ms << ',' << run.raw_window_ms;
            std::cout << '\n';
        }
        if (error > 1e-8) throw std::runtime_error("absolute tolerance exceeded");
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
