#pragma once

#include "crr.hpp"

#include <cstddef>
#include <vector>

namespace crr {

enum class GpuMethod { Full, Rolling, Tail128, Tail256, Values128, Values256, Stocks128, Stocks256 };

struct GpuResult {
    std::vector<double> prices;
    // CUDA events around the stock table, terminal payoff, and rollback kernels.
    double device_ms = 0;
    // Stock table and value buffers for the entire active batch.
    std::size_t workspace_bytes = 0;
    // Sum of explicit cudaMalloc request sizes, including contract parameters.
    std::size_t allocated_bytes = 0;
    // Fused launch resources; active blocks per SM is an occupancy API prediction.
    int fused_levels = 0, threads_per_block = 0, active_blocks_per_sm = 0;
    std::size_t shared_bytes = 0, shared_limit_bytes = 0;
    bool fallback = false;
};

// Optional diagnostics around cudaEventRecord(begin)..cudaEventSynchronize(end).
struct GpuClockTrace { double host_window_ms = 0, raw_window_ms = 0; };
GpuResult gpu(const std::vector<Option>& options, int steps, GpuMethod method,
              GpuClockTrace* trace = nullptr);
GpuResult gpu(const std::vector<Option>& options, int steps, bool rolling);

}  // namespace crr
