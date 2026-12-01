#pragma once

namespace crr {

enum class Kind { Call, Put };
enum class Style { American, European };

struct Option {
    double spot, strike, rate, dividend, volatility, maturity;
    Kind kind;
    Style style;
};

struct Prepared {
    double log_up, probability, discount, direct_value;
    bool direct;
};

Prepared prepare(const Option& option, int steps);
double full(const Option& option, int steps);
double rolling(const Option& option, int steps);

} // namespace crr
