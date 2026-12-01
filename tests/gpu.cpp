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

void compare(const std::vector<Option>& inputs, int steps) {
    std::vector<double> reference;
    std::size_t active = 0;
    for (const auto& o : inputs) {
        reference.push_back(full(o, steps));
        active += !prepare(o, steps).direct;
    }
    for (bool use_rolling : {false, true}) {
        auto result = gpu(inputs, steps, use_rolling);
        if (result.prices.size() != reference.size()) {
            throw std::runtime_error("incorrect batch size");
        }
        const std::size_t n = steps;
        const auto cells = use_rolling ? 2 * (n + 1) : (n + 1) * (n + 2) / 2;
        const auto expected_bytes = (2 * n + 1 + cells) * active * sizeof(double);
        if (result.workspace_bytes != expected_bytes ||
            (active ? result.allocated_bytes <= expected_bytes : result.allocated_bytes != 0)) {
            throw std::runtime_error("incorrect device allocation accounting");
        }
        double max_error = 0;
        for (std::size_t i = 0; i < inputs.size(); ++i) {
            const double error = std::abs(reference[i] - result.prices[i]);
            if (!(error <= 1e-8)) {
                std::cerr << std::setprecision(17) << "batch_index=" << i << " steps=" << n
                          << " rolling=" << use_rolling << " reference=" << reference[i]
                          << " gpu=" << result.prices[i] << " abs_error=" << error << '\n';
                throw std::runtime_error("GPU price differs from CPU full tree");
            }
            max_error = std::max(max_error, error);
        }
        std::cout << "mode=" << (use_rolling ? "rolling" : "full") << " steps=" << steps
                  << " batch=" << inputs.size() << " active=" << active
                  << " max_abs_error=" << std::setprecision(17) << max_error << '\n';
    }
}

void rejects(const std::vector<Option>& inputs, int steps) {
    for (bool use_rolling : {false, true}) {
        try {
            gpu(inputs, steps, use_rolling);
        } catch (const std::invalid_argument&) {
            continue;
        } catch (const std::domain_error&) {
            continue;
        }
        throw std::runtime_error("GPU accepted invalid input");
    }
}

}  // namespace

int main() {
    try {
        auto inputs = contracts();
        compare({}, 1);
        compare({inputs[3], inputs[8]}, 2);
        compare(inputs, 1);
        compare(inputs, 32);
        compare(inputs, 129);
        compare({inputs[0], inputs[1], inputs[2], inputs[4]}, 513);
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
