#include "crr.hpp"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>

namespace {
using namespace crr;

int checks = 0;

void check(bool ok, const std::string& name) {
    if (!ok) throw std::runtime_error(name);
    ++checks;
}

void near(double actual, double expected, double tolerance, const std::string& name) {
    if (!(std::abs(actual - expected) <= tolerance)) {
        std::cerr << name << ": got " << actual << ", expected " << expected
                  << ", tolerance " << tolerance << '\n';
        throw std::runtime_error(name);
    }
    ++checks;
}

double intrinsic(const Option& o, double stock) {
    return std::max(0.0, o.kind == Kind::Call ? stock - o.strike : o.strike - stock);
}

// Enumerate paths without recombining nodes. Small N keeps this oracle inexpensive.
double paths(const Option& o, int left, double stock, double u, double p, double discount) {
    if (!left) return intrinsic(o, stock);
    const double up = paths(o, left - 1, stock * u, u, p, discount);
    const double down = paths(o, left - 1, stock / u, u, p, discount);
    const double hold = discount * (p * up + (1 - p) * down);
    return o.style == Style::American ? std::max(hold, intrinsic(o, stock)) : hold;
}

void compare_trees() {
    double max_cross = 0, max_path = 0;
    for (double spot : {60., 100., 140.}) {
        for (double rate : {-0.01, 0.05}) {
            for (double q : {0., 0.07}) {
                for (auto kind : {Kind::Call, Kind::Put}) {
                    Option o{spot, 100, rate, q, 0.25, 0.75, kind, Style::European};
                    double european = 0;
                    for (auto style : {Style::European, Style::American}) {
                        o.style = style;
                        const int n = 7;
                        const double dt = o.maturity / n;
                        const double u = std::exp(o.volatility * std::sqrt(dt));
                        const double p = (std::exp((rate - q) * dt) - 1/u) / (u - 1/u);
                        const double oracle = paths(o, n, spot, u, p, std::exp(-rate * dt));
                        near(rolling(o, n), oracle, 1e-10, "enumerated paths");
                        max_path = std::max(max_path, std::abs(rolling(o, n) - oracle));
                        const double value = rolling(o, 193);
                        const double complete = full(o, 193);
                        near(value, complete, 1e-8, "full vs rolling");
                        max_cross = std::max(max_cross, std::abs(complete - value));
                        check(value >= 0, "nonnegative");
                        if (style == Style::European) european = value;
                        else {
                            check(value + 1e-11 >= european, "American dominates European");
                            check(value + 1e-11 >= intrinsic(o, spot), "exercise lower bound");
                            if (kind == Kind::Call && q == 0 && rate >= 0)
                                near(value, european, 1e-10, "no early exercise call");
                        }
                    }
                }
            }
        }
    }
    Option deep{50, 100, 0.1, 0, 0.15, 1, Kind::Put, Style::American};
    near(rolling(deep, 128), 50., 1e-10, "deep put exercised immediately");
    deep.style = Style::European;
    check(rolling(deep, 128) < 50., "strict early exercise premium");
    std::cout << "max_abs_full_minus_rolling=" << max_cross
              << " max_abs_rolling_minus_path_oracle=" << max_path << '\n';
}

void monotonicity() {
    // Fix the tree, including probabilities and exercise dates. A change in
    // spot scales stocks on every path, and a change in strike leaves stocks
    // unchanged. Payoffs, nonnegative continuation weights and the American
    // exercise maximum preserve the corresponding weak ordering.
    for (auto price : {full, rolling}) {
        for (auto style : {Style::American, Style::European}) {
            for (auto kind : {Kind::Call, Kind::Put}) {
                for (auto field : {&Option::spot, &Option::strike}) {
                    Option o{100, 100, 0.03, 0.06, 0.26, 1.125, kind, style};
                    const int n = 193;
                    const bool increasing = (kind == Kind::Call) == (field == &Option::spot);
                    o.*field = 70.;
                    double previous = price(o, n);
                    for (double level : {85., 100., 115., 130.}) {
                        o.*field = level;
                        const double next = price(o, n);
                        const double change = increasing ? next - previous : previous - next;
                        check(change >= -1e-11, std::string(kind == Kind::Call ? "call" : "put") +
                              (field == &Option::spot ? " spot" : " strike") + " monotonicity at " +
                              std::to_string(level));
                        previous = next;
                    }
                }
            }
        }
    }
}

double black_scholes(const Option& o) {
    auto cdf = [](double z) { return 0.5 * std::erfc(-z / std::sqrt(2.)); };
    const double vol = o.volatility * std::sqrt(o.maturity);
    const double d1 = (std::log(o.spot/o.strike) + (o.rate - o.dividend) * o.maturity) / vol + vol/2;
    const double d2 = d1 - vol;
    const double s = o.spot * std::exp(-o.dividend * o.maturity);
    const double k = o.strike * std::exp(-o.rate * o.maturity);
    return o.kind == Kind::Call ? s*cdf(d1) - k*cdf(d2) : k*cdf(-d2) - s*cdf(-d1);
}

void convergence() {
    for (auto kind : {Kind::Call, Kind::Put}) {
        const Option o{100, 100, 0.05, 0.02, 0.2, 1, kind, Style::European};
        const double bs = black_scholes(o);
        double previous = std::numeric_limits<double>::infinity();
        for (int n : {16, 64, 256, 1024}) {
            const double tree = rolling(o, n);
            const double error = std::abs(tree - bs);
            std::cout << (kind == Kind::Call ? "call" : "put") << " steps=" << n
                      << " tree=" << tree << " BS=" << bs << " abs_error=" << error << '\n';
            check(error < previous, "even ATM steps converge for selected example");
            previous = error;
        }
        check(previous < 0.003, "BS tolerance at 1024 steps");
    }
}

void boundaries() {
    for (auto price : {full, rolling}) {
        Option o{120, 100, 0.03, 0.02, 0.2, 0, Kind::Call, Style::American};
        near(price(o, 1), 20, 0, "expired call");
        o.kind = Kind::Put;
        near(price(o, 1), 0, 0, "expired put");
        o = {150, 100, 0.12, 0.06, 0, 10, Kind::Call, Style::American};
        // Deterministic discounted payoff peaks between 2.5 and 5 years,
        // and the largest value on this four-step grid occurs at t=5.
        near(price(o, 4), 150*std::exp(-0.3) - 100*std::exp(-0.6), 1e-12,
             "zero-vol American interior exercise");
        o.style = Style::European;
        near(price(o, 4), 150*std::exp(-0.6) - 100*std::exp(-1.2), 1e-12,
             "zero-vol European terminal only");
        o = {100, 100, 0.25, 0, 0.25, 1, Kind::Call, Style::European};
        near(price(o, 1), (100*std::exp(0.25)-100)*std::exp(-0.25), 1e-12, "p=1");
        o.rate = -0.25;
        near(price(o, 1), 0, 0, "p=0");

        auto rejects = [&](Option bad, int steps) {
            try { (void)price(bad, steps); }
            catch (const std::invalid_argument&) { ++checks; return; }
            throw std::runtime_error("invalid input accepted");
        };
        rejects(o, 0);
        o.rate = -0.26;
        rejects(o, 1);
        o.rate = 0.26;
        rejects(o, 1);
        for (auto field : {&Option::spot, &Option::strike, &Option::rate, &Option::dividend,
                           &Option::volatility, &Option::maturity}) {
            auto bad = o;
            bad.maturity = 0;
            bad.*field = std::numeric_limits<double>::quiet_NaN();
            rejects(bad, 4);
            bad.*field = std::numeric_limits<double>::infinity();
            rejects(bad, 4);
        }
        o.maturity = 0;
        for (auto field : {&Option::spot, &Option::strike, &Option::volatility, &Option::maturity}) {
            auto bad = o;
            bad.*field = -1;
            rejects(bad, 4);
        }
        o.kind = static_cast<Kind>(99);
        rejects(o, 4);
        o.kind = Kind::Put;
        o.style = static_cast<Style>(99);
        rejects(o, 4);
    }
}
} // namespace

int main() {
    try {
        std::cout << std::setprecision(15);
        compare_trees();
        monotonicity();
        convergence();
        boundaries();
        std::cout << "PASS " << checks << " checks\n";
    } catch (const std::exception& ex) {
        std::cerr << "FAIL after " << checks << " checks: " << ex.what() << '\n';
        return 1;
    }
}
