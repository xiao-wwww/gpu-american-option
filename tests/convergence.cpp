#include "crr.hpp"
#ifdef CRR_ENABLE_CUDA
#include "crr_gpu.hpp"
#endif

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace crr;

struct Case {
    const char* name;
    Option option;
};

const Case cases[] = {
    {"put_itm",  {92,  100, 0.04,  0.00,  0.28, 0.75, Kind::Put,  Style::American}},
    {"put_atm",  {100, 100, 0.035, 0.01,  0.20, 2.00, Kind::Put,  Style::American}},
    {"put_otm",  {112, 100, 0.02,  0.055, 0.34, 1.25, Kind::Put,  Style::American}},
    {"call_itm", {110, 100, 0.035, 0.08,  0.30, 1.25, Kind::Call, Style::American}},
    {"call_atm", {100, 100, 0.03,  0.02,  0.18, 0.25, Kind::Call, Style::American}},
    {"call_otm", {90,  100, 0.04,  0.00,  0.45, 1.50, Kind::Call, Style::American}},
};

struct Reference {
    double half, fine, adjacent;
};
}

int main(int argc, char** argv) try {
    bool quick = false, use_gpu = false;
    for (int i = 1; i < argc; ++i) {
        const std::string flag(argv[i]);
        if (flag == "--quick") quick = true;
        else if (flag == "--gpu") use_gpu = true;
        else throw std::invalid_argument("usage: crr_convergence [--quick] [--gpu]");
    }
#ifndef CRR_ENABLE_CUDA
    if (use_gpu) throw std::invalid_argument("--gpu requires a CUDA-enabled build");
#endif
    const int fine = quick ? 2048 : 16384;
    const std::vector<int> steps = quick ? std::vector<int>{63, 64, 127, 128}
        : std::vector<int>{63, 64, 127, 128, 255, 256, 511, 512, 1024, 2048, 4096};
    std::vector<Option> inputs;
    std::vector<Reference> refs;
    for (const auto& c : cases) {
        inputs.push_back(c.option);
        refs.push_back({rolling(c.option, fine/2), rolling(c.option, fine),
                        rolling(c.option, fine+1)});
    }
    std::cout << std::setprecision(17)
              << "case,kind,spot,strike,rate,dividend,volatility,maturity,steps,cpu_rolling,"
                 "reference_steps,reference_price,half_steps,half_price,adjacent_steps,adjacent_price,"
                 "reference_double_abs_change,reference_parity_abs_change,abs_diff_to_numerical_reference,"
                 "gpu_rolling,gpu_values256,gpu_values256_fallback,abs_gpu_rolling_minus_cpu_same_n,"
                 "abs_gpu_values256_minus_cpu_same_n\n";
    bool passed = true;
    for (int n : steps) {
#ifdef CRR_ENABLE_CUDA
        GpuResult baseline, fused;
        if (use_gpu) {
            baseline = gpu(inputs, n, GpuMethod::Rolling);
            fused = gpu(inputs, n, GpuMethod::Values256);
            if (baseline.prices.size() != inputs.size() || fused.prices.size() != inputs.size())
                throw std::runtime_error("wrong convergence batch size");
        }
#endif
        for (std::size_t i = 0; i < inputs.size(); ++i) {
            const auto& o = inputs[i];
            const auto& ref = refs[i];
            const double price = rolling(o, n);
            const double intrinsic = std::max(0.0, o.kind == Kind::Call
                ? o.spot-o.strike : o.strike-o.spot);
            const double refinement = std::abs(ref.fine-ref.half);
            const double parity = std::abs(ref.adjacent-ref.fine);
            // One cent at strike 100 is a stability diagnostic for these
            // six contracts. Both changes are also recorded unrounded.
            bool valid = std::isfinite(price) && price + 1e-12 >= intrinsic &&
                         refinement <= 0.01 && parity <= 0.01;
            std::cout << cases[i].name << ',' << (o.kind == Kind::Call ? "call" : "put") << ','
                      << o.spot << ',' << o.strike << ',' << o.rate << ',' << o.dividend << ','
                      << o.volatility << ',' << o.maturity << ',' << n << ',' << price << ','
                      << fine << ',' << ref.fine << ',' << fine/2 << ',' << ref.half << ','
                      << fine+1 << ',' << ref.adjacent << ',' << refinement << ',' << parity << ','
                      << std::abs(price-ref.fine);
#ifdef CRR_ENABLE_CUDA
            if (use_gpu) {
                const double error_rolling = std::abs(baseline.prices[i]-price);
                const double error_fused = std::abs(fused.prices[i]-price);
                std::cout << ',' << baseline.prices[i] << ',' << fused.prices[i] << ','
                          << fused.fallback << ',' << error_rolling << ',' << error_fused;
                valid = valid && error_rolling <= 1e-8 && error_fused <= 1e-8;
            } else
#endif
            {
                std::cout << ",,,,,";
            }
            std::cout << '\n';
            if (!valid) {
                std::cerr << "convergence check failed for " << cases[i].name << " at N=" << n << '\n';
                passed = false;
            }
        }
    }
    return passed ? 0 : 1;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
