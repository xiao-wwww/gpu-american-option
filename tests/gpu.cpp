#include "crr_gpu.hpp"

#include <algorithm>
#include <cmath>
#include <exception>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace crr;

struct Mode {
    GpuMethod method;
    const char* name;
    int threads;
    int tail;
    bool cache_stocks;
};

constexpr Mode modes[] = {
    {GpuMethod::Full, "full", 0, 0, false},
    {GpuMethod::Rolling, "rolling", 0, 0, false},
    {GpuMethod::Tail128, "tail128", 256, 128, false},
    {GpuMethod::Tail256, "tail256", 256, 256, false},
    {GpuMethod::Values128, "values128", 128, 0, false},
    {GpuMethod::Values256, "values256", 256, 0, false},
    {GpuMethod::Stocks128, "stocks128", 128, 0, true},
    {GpuMethod::Stocks256, "stocks256", 256, 0, true},
};

std::vector<Option> contracts() {
    std::vector<Option> inputs;
    // Cross a thread-block boundary even on the final rollback launch.
    for (int i = 0; i < 259; ++i) {
        inputs.push_back({80.0 + i % 47, 100.0 + i % 3, i % 2 ? 0.04 : -0.01,
                          0.012 * (i % 5), 0.20 + 0.01 * (i % 7), 0.5 + 0.1 * (i % 3),
                          i % 2 ? Kind::Put : Kind::Call,
                          i % 4 < 2 ? Style::American : Style::European});
    }
    inputs[3].maturity = 0;
    inputs[8].volatility = 0;
    inputs.back().volatility = 0;
    return inputs;
}

void verify(const GpuResult& result, const Mode& mode, int steps, std::size_t active,
            const std::vector<double>& reference) {
    const std::string context = std::string(mode.name) + " steps=" + std::to_string(steps);
    bool expect_fallback = false;
    int levels = 0;
    std::size_t shared = 0;
    const std::size_t n = steps;
    if (mode.threads && active) {
        levels = mode.tail ? std::min(mode.tail, steps) : steps;
        shared = (2 * (std::size_t(levels) + 1) + (mode.cache_stocks ? 2*n + 1 : 0))
                 * sizeof(double);
        if (result.shared_limit_bytes == 0)
            throw std::runtime_error(context + " missing device shared limit");
        expect_fallback = shared > result.shared_limit_bytes;
        if (expect_fallback) {
            levels = 0;
            shared = 0;
        }
    }
    if (result.fallback != expect_fallback || result.fused_levels != levels ||
        result.shared_bytes != shared || (levels && (result.threads_per_block != mode.threads ||
                                                      result.active_blocks_per_sm < 1))) {
        throw std::runtime_error(context + " incorrect fusion dispatch or launch resources");
    }

    std::size_t cells = 2 * (n + 1);
    if (mode.method == GpuMethod::Full) cells = (n + 1) * (n + 2) / 2;
    if (levels == steps) cells = 1;
    const std::size_t expected_bytes = (2*n + 1 + cells) * active * sizeof(double);
    if (result.workspace_bytes != expected_bytes ||
        (active ? result.allocated_bytes <= expected_bytes : result.allocated_bytes != 0)) {
        throw std::runtime_error(context + " incorrect device allocation accounting");
    }
    if (result.prices.size() != reference.size())
        throw std::runtime_error(context + " incorrect batch size");
    double max_error = 0;
    for (std::size_t i = 0; i < reference.size(); ++i) {
        const double error = std::abs(reference[i] - result.prices[i]);
        if (!(error <= 1e-8)) {
            std::cerr << std::setprecision(17) << context << " batch_index=" << i
                      << " reference=" << reference[i] << " gpu=" << result.prices[i]
                      << " abs_error=" << error << '\n';
            throw std::runtime_error("GPU price differs from CPU reference");
        }
        max_error = std::max(max_error, error);
    }
    std::cout << "mode=" << context << " batch=" << reference.size() << " active=" << active
              << " fused_levels=" << levels << " shared_bytes=" << shared
              << " fallback=" << result.fallback
              << " max_abs_error=" << std::setprecision(17) << max_error << '\n';
}

void compare(const std::vector<Option>& inputs, int steps) {
    std::vector<double> reference;
    std::size_t active = 0;
    for (const auto& o : inputs) {
        reference.push_back(full(o, steps));
        active += !prepare(o, steps).direct;
    }
    for (const auto& mode : modes) {
        // Exercise the pre-existing bool API for both controls.
        auto result = mode.threads ? gpu(inputs, steps, mode.method)
                                   : gpu(inputs, steps, mode.method == GpuMethod::Rolling);
        verify(result, mode, steps, active, reference);
    }
}

void fallback_boundaries(const Option& input) {
    for (const auto& mode : modes) {
        if (!mode.threads || mode.tail) continue;
        const auto probe = gpu({input}, 1, mode.method);
        const std::size_t doubles = probe.shared_limit_bytes / sizeof(double);
        if (doubles < 7) throw std::runtime_error("invalid shared memory limit in probe");
        // V = 2*(N+1) doubles. With stocks the total is V + (2*N+1).
        const int last = static_cast<int>(mode.cache_stocks ? (doubles-3)/4 : doubles/2-1);
        for (int n : {last, last+1}) {
            const auto result = gpu({input}, n, mode.method);
            verify(result, mode, n, 1, {rolling(input, n)});
            if (result.fallback != (n == last+1))
                throw std::runtime_error(std::string(mode.name) + " incorrect fallback boundary");
        }
    }
}

void rejects(const std::vector<Option>& inputs, int steps) {
    for (const auto& mode : modes) {
        try {
            gpu(inputs, steps, mode.method);
        } catch (const std::invalid_argument&) {
            continue;
        } catch (const std::domain_error&) {
            continue;
        }
        throw std::runtime_error("GPU accepted invalid input");
    }
}

}  // namespace

int main(int argc, char** argv) {
    try {
        auto inputs = contracts();
        // Four live style/payoff combinations and two direct cases interleaved.
        const std::vector<Option> mixed{
            inputs[0], inputs[3], inputs[1], inputs[2], inputs[8], inputs[7]};
        if (argc == 2 && std::string(argv[1]) == "--sanitizer") {
            // One odd width exercises strided work for both block sizes and
            // a global-to-shared handoff with both tail thresholds.
            compare(mixed, 257);
            std::cout << "GPU sanitizer workload passed\n";
            return 0;
        }
        if (argc != 1) throw std::invalid_argument("usage: gpu_tests [--sanitizer]");
        compare({}, 1);
        compare({inputs[3], inputs[8]}, 2);
        compare(inputs, 1);
        compare(inputs, 32);
        compare(inputs, 129);
        compare({inputs[0], inputs[1], inputs[2], inputs[4]}, 513);
        for (int n : {127, 128, 255, 256, 257, 1024}) compare(mixed, n);
        fallback_boundaries(inputs[0]);
        rejects({}, 0);
        auto bad = inputs.front();
        bad.spot = std::numeric_limits<double>::quiet_NaN();
        rejects({inputs.front(), bad}, 10);
        bad = inputs.front();
        bad.rate = 5;
        rejects({bad}, 1);
        std::cout << "GPU correctness checks passed\n";
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
