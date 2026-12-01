#include "crr_auto.hpp"
#include "crr_workload.hpp"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

int main(int argc, char** argv) try {
    if (argc > 2) throw std::invalid_argument("usage: crr_demo_prices [calibration.csv]");
    constexpr int steps = 512;
    constexpr std::size_t batch = 256;
    std::vector<crr::Option> options;
    for (std::size_t i = 0; i < batch; ++i) options.push_back(crr::calibration_option(i));

    crr::CalibrationContext context(argc == 2 ? argv[1] : "");
    const auto run = context.price(options,steps);
    if (run.result.prices.size() != batch) throw std::runtime_error("wrong price count");
    double max_error = 0;
    for (std::size_t i = 0; i < batch; ++i) {
        const double error = std::abs(run.result.prices[i] - crr::rolling(options[i],steps));
        if (!std::isfinite(error) || error > 1e-8) throw std::runtime_error("CPU price comparison failed");
        max_error = std::max(max_error,error);
    }
    std::cout << std::setprecision(17)
              << "steps,batch,actual,reason,first_put_price,second_call_price,max_abs_error\n"
              << steps << ',' << batch << ',' << run.actual_method << ',' << run.selection_reason
              << ',' << run.result.prices[0] << ',' << run.result.prices[1] << ',' << max_error << '\n';
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
