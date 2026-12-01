#pragma once

#include "crr.hpp"

#include <cstddef>
#include <vector>

namespace crr {

struct GpuResult {
    std::vector<double> prices;
    // CUDA events around the stock table, terminal payoff, and rollback kernels.
    double device_ms = 0;
    // Stock table and value buffers for the entire active batch.
    std::size_t workspace_bytes = 0;
    // Sum of explicit cudaMalloc request sizes, including contract parameters.
    std::size_t allocated_bytes = 0;
};

GpuResult gpu(const std::vector<Option>& options, int steps, bool rolling);

}  // namespace crr
