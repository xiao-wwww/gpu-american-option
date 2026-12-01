#include "crr.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>
#include <vector>

namespace crr {
namespace {

double positive_finite(double value) {
    if (!(std::isfinite(value) && value > 0.0)) {
        throw std::range_error("CRR factor or stock price outside double range");
    }
    return value;
}

double finite_root(double value) {
    if (!std::isfinite(value)) throw std::overflow_error("non-finite CPU root price");
    return value;
}

double payoff(Kind kind, double stock, double strike) {
    const double spread = kind == Kind::Call ? stock - strike : strike - stock;
    return std::max(spread, 0.0);
}

double deterministic(const Option& option, int steps) {
    auto discounted_payoff = [&](double time) {
        const double stock = positive_finite(option.spot * std::exp(-option.dividend * time));
        const double strike = positive_finite(option.strike * std::exp(-option.rate * time));
        return payoff(option.kind, stock, strike);
    };
    double best = discounted_payoff(option.maturity);
    if (option.style == Style::American) {
        for (int i = 0; i < steps; ++i) {
            const double time = (static_cast<double>(i) / steps) * option.maturity;
            best = std::max(best, discounted_payoff(time));
        }
    }
    return best;
}

std::size_t row_offset(std::size_t i) {
    const std::size_t a = i % 2 == 0 ? i / 2 : i;
    const std::size_t b = i % 2 == 0 ? i + 1 : (i + 1) / 2;
    if (a > std::numeric_limits<std::size_t>::max() / b) {
        throw std::length_error("full tree exceeds addressable size");
    }
    return a * b;
}

// All possible (2*j-i) exponents lie on the same 2*N+1-point grid.
std::vector<double> stock_grid(const Option& option, const Prepared& model, std::size_t n) {
    std::vector<double> stocks(2 * n + 1);
    for (std::size_t k = 0; k < stocks.size(); ++k) {
        const double exponent = (static_cast<double>(k) - n) * model.log_up;
        stocks[k] = option.spot * std::exp(exponent);
    }
    return stocks;
}

void terminal(double* row, const Option& option, const std::vector<double>& stocks,
              std::size_t n) {
    for (std::size_t j = 0; j <= n; ++j) {
        row[j] = payoff(option.kind, stocks[2 * j], option.strike);
    }
}

// Increasing j permits current and child to alias for an in-place rolling row.
void backward(double* current, const double* child, std::size_t i,
              const Option& option, const Prepared& model, const double* layer_stocks) {
    for (std::size_t j = 0; j <= i; ++j) {
        double value = model.discount * ((1.0 - model.probability) * child[j]
                                         + model.probability * child[j + 1]);
        if (option.style == Style::American) {
            value = std::max(value, payoff(option.kind, layer_stocks[2 * j], option.strike));
        }
        current[j] = value;
    }
}

} // namespace

Prepared prepare(const Option& o, int steps) {
    if (!std::isfinite(o.spot) || !std::isfinite(o.strike) || !std::isfinite(o.rate) ||
        !std::isfinite(o.dividend) || !std::isfinite(o.volatility) || !std::isfinite(o.maturity) ||
        o.spot <= 0 || o.strike <= 0 || o.volatility < 0 || o.maturity < 0 || steps < 1 ||
        (o.kind != Kind::Call && o.kind != Kind::Put) ||
        (o.style != Style::American && o.style != Style::European)) {
        throw std::invalid_argument("invalid CRR option or step count");
    }
    if (o.maturity == 0) {
        return {0, 0, 1, payoff(o.kind, o.spot, o.strike), true};
    }
    if (o.volatility == 0) {
        return {0, 0, 1, deterministic(o, steps), true};
    }
    const double dt = positive_finite(o.maturity / steps);
    const double a = positive_finite(o.volatility * std::sqrt(dt));
    const double drift = (o.rate - o.dividend) * dt;
    if (!std::isfinite(drift) || drift < -a || drift > a) {
        throw std::invalid_argument("CRR drift implies probability outside [0,1]");
    }

    const double denominator = positive_finite(std::expm1(2.0 * a));
    const double p = std::expm1(drift + a) / denominator;
    if (!(p >= 0 && p <= 1)) {
        throw std::range_error("unrepresentable CRR probability");
    }
    const double discount = positive_finite(std::exp(-o.rate * dt));
    const double maximum_stock = positive_finite(o.spot * std::exp(steps * a));
    positive_finite(o.spot * std::exp(-steps * a));
    if (o.rate < 0) {
        const double maximum_payoff = o.kind == Kind::Call ? maximum_stock : o.strike;
        positive_finite(maximum_payoff * std::exp(-o.rate * o.maturity));
    }
    return {a, p, discount, 0, false};
}

double full(const Option& option, int steps) {
    const Prepared model = prepare(option, steps);
    if (model.direct) return model.direct_value;

    const auto n = static_cast<std::size_t>(steps);
    const auto stocks = stock_grid(option, model, n);
    std::vector<double> values(row_offset(n + 1));
    terminal(values.data() + row_offset(n), option, stocks, n);
    for (std::size_t i = n; i-- > 0;) {
        backward(values.data() + row_offset(i), values.data() + row_offset(i + 1), i,
                 option, model, stocks.data() + n - i);
    }
    return finite_root(values.front());
}

double rolling(const Option& option, int steps) {
    const Prepared model = prepare(option, steps);
    if (model.direct) return model.direct_value;

    const auto n = static_cast<std::size_t>(steps);
    const auto stocks = stock_grid(option, model, n);
    std::vector<double> row(n + 1);
    terminal(row.data(), option, stocks, n);
    for (std::size_t i = n; i-- > 0;) {
        backward(row.data(), row.data(), i, option, model, stocks.data() + n - i);
    }
    return finite_root(row.front());
}

} // namespace crr
