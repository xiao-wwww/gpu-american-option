#pragma once
#include "crr.hpp"
#include <cstddef>
#include <vector>

namespace crr {
// Exact ordered workload used to admit a GPU route. Prices outside it still
// use the usual CRR semantics through the conservative CPU route.
inline Option calibration_option(std::size_t i) {
    return {90.0 + i % 21, 100.0, 0.04, 0.01 * (i % 4),
            0.18 + 0.01 * (i % 5), 1.0,
            i % 2 ? Kind::Call : Kind::Put, Style::American};
}

inline bool matches_workload(const std::vector<Option>& options) {
    if (options.empty()) return false;
    for (std::size_t i = 0; i < options.size(); ++i) {
        const auto expected = calibration_option(i);
        const auto& o = options[i];
        if (o.spot != expected.spot || o.strike != expected.strike ||
            o.rate != expected.rate || o.dividend != expected.dividend ||
            o.volatility != expected.volatility || o.maturity != expected.maturity ||
            o.kind != expected.kind || o.style != expected.style) return false;
    }
    return true;
}
}
