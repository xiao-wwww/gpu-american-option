#include "crr.hpp"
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
};

Run price(const std::string& method, const std::vector<crr::Option>& options, int steps) {
#ifdef CRR_ENABLE_CUDA
    if (method == "gpu-full" || method == "gpu-rolling") {
        auto result = crr::gpu(options, steps, method == "gpu-rolling");
        return {std::move(result.prices), result.device_ms, result.workspace_bytes,
                result.allocated_bytes};
    }
#endif
    if (method != "cpu-full" && method != "cpu-rolling")
        throw std::invalid_argument("unknown or unbuilt method: " + method);
    const bool full = method == "cpu-full";
    const std::uint64_t n = steps;
    Run run;
    run.workspace = sizeof(double) * (2*n + 1 + (full ? (n+1)*(n+2)/2 : n+1));
    run.prices.reserve(options.size());
    for (const auto& option : options)
        run.prices.push_back(full ? crr::full(option, steps) : crr::rolling(option, steps));
    return run;
}
}

int main(int argc, char** argv) try {
    if (argc != 6) throw std::invalid_argument(
        "usage: crr_bench METHOD STEPS BATCH WARMUPS REPETITIONS");
    const std::string method = argv[1];
    const int steps = positive(argv[2]), batch = positive(argv[3]);
    const int warmups = positive(argv[4]), reps = positive(argv[5]);
    const auto options = portfolio(batch);
    std::vector<double> reference;
    for (const auto& option : options) reference.push_back(crr::rolling(option, steps));

    std::cout << "method,steps,batch,warmups,rep,e2e_ms,options_per_s,device_ms,"
                 "workspace_bytes,device_allocated_bytes,max_abs_error\n" << std::setprecision(17);
    for (int i = -warmups; i < reps; ++i) {
        const auto start = std::chrono::steady_clock::now();
        auto run = price(method, options, steps);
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
            if (method.rfind("gpu-",0) == 0) std::cout << run.device_ms;
            std::cout << ',' << run.workspace << ',' << run.allocated << ',' << error << '\n';
        }
        if (error > 1e-8) throw std::runtime_error("absolute tolerance exceeded");
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
