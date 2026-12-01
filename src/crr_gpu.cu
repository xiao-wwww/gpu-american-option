#include "crr_gpu.hpp"

#include <cuda_runtime.h>

#include <algorithm>
#include <chrono>
#include <ctime>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>

namespace crr {
namespace {

using std::size_t;

void check(cudaError_t error, const char* operation) {
    if (error != cudaSuccess) {
        throw std::runtime_error(std::string(operation) + ": " + cudaGetErrorString(error));
    }
}

size_t product(size_t a, size_t b) {
    if (b && a > std::numeric_limits<size_t>::max() / b) {
        throw std::length_error("device buffer size overflow");
    }
    return a * b;
}

size_t sum(size_t a, size_t b) {
    if (a > std::numeric_limits<size_t>::max() - b) {
        throw std::length_error("device allocation total overflow");
    }
    return a + b;
}

template <typename T>
struct DeviceArray {
    T* data = nullptr;
    explicit DeviceArray(size_t bytes) {
        check(cudaMalloc(reinterpret_cast<void**>(&data), bytes), "cudaMalloc");
    }
    ~DeviceArray() { cudaFree(data); }
    DeviceArray(const DeviceArray&) = delete;
    DeviceArray& operator=(const DeviceArray&) = delete;
};

struct Event {
    cudaEvent_t handle{};
    Event() { check(cudaEventCreate(&handle), "cudaEventCreate"); }
    ~Event() { cudaEventDestroy(handle); }
    Event(const Event&) = delete;
    Event& operator=(const Event&) = delete;
};

struct DeviceOption {
    double spot, strike, log_up, probability, discount;
    Kind kind;
    Style style;
};

constexpr unsigned block_size = 256;

unsigned blocks(size_t count) {
    return static_cast<unsigned>(std::min<size_t>((count - 1) / block_size + 1, 65535));
}

__global__ void build_stocks(const DeviceOption* options, size_t batch, size_t n,
                             double* stocks) {
    const size_t width = 2 * n + 1;
    for (size_t k = static_cast<size_t>(blockIdx.x) * blockDim.x + threadIdx.x;
         k < batch * width; k += static_cast<size_t>(gridDim.x) * blockDim.x) {
        const auto& o = options[k / width];
        const double displacement = static_cast<double>(k % width) - static_cast<double>(n);
        stocks[k] = o.spot * exp(displacement * o.log_up);
    }
}

__device__ double payoff(const DeviceOption& o, double spot) {
    return fmax(0.0, o.kind == Kind::Call ? spot - o.strike : o.strike - spot);
}

__global__ void terminal(const DeviceOption* options, const double* stocks, size_t batch,
                         size_t n, double* values) {
    const size_t width = n + 1;
    for (size_t k = static_cast<size_t>(blockIdx.x) * blockDim.x + threadIdx.x;
         k < batch * width; k += static_cast<size_t>(gridDim.x) * blockDim.x) {
        const size_t contract = k / width;
        const size_t j = k % width;
        values[k] = payoff(options[contract], stocks[contract * (2 * n + 1) + 2 * j]);
    }
}

// Each launch reads the completed child layer. The default stream orders layers.
__global__ void rollback(const DeviceOption* options, const double* stocks, size_t batch,
                         size_t n, size_t level, const double* children, double* parents) {
    const size_t width = level + 1;
    for (size_t k = static_cast<size_t>(blockIdx.x) * blockDim.x + threadIdx.x;
         k < batch * width; k += static_cast<size_t>(gridDim.x) * blockDim.x) {
        const size_t contract = k / width;
        const size_t j = k % width;
        const auto& o = options[contract];
        const size_t child = k + contract;  // previous layer has one extra node per contract
        const double hold = o.discount * ((1.0 - o.probability) * children[child] +
                                          o.probability * children[child + 1]);
        if (o.style == Style::American) {
            const size_t index = contract * (2 * n + 1) + (n - level) + 2 * j;
            parents[k] = fmax(hold, payoff(o, stocks[index]));
        } else {
            parents[k] = hold;
        }
    }
}

// One block owns one contract for the entire fused interval. The two global
// buffers passed for a partial tail are disjoint even after root compaction.
template<bool cache_stocks>
__global__ void fused_rollback(const DeviceOption* options, const double* stock_table,
                               int n, int depth, const double* input, double* roots) {
    extern __shared__ double shared[];
    const size_t c = blockIdx.x;
    const auto o = options[c];
    const size_t stock_width = 2 * static_cast<size_t>(n) + 1;
    const double* stocks = stock_table + c * stock_width;
    double* child = shared;
    double* parent = child + depth + 1;
    if constexpr (cache_stocks) {
        double* cached = parent + depth + 1;
        for (int k = threadIdx.x; k < static_cast<int>(stock_width); k += blockDim.x)
            cached[k] = stocks[k];
        __syncthreads();
        stocks = cached;
    }
    for (int j = threadIdx.x; j <= depth; j += blockDim.x) {
        child[j] = input ? input[c * (depth + 1) + j] : payoff(o, stocks[2*j]);
    }
    __syncthreads();
    for (int level = depth - 1; level >= 0; --level) {
        const double* layer = stocks + (n - level);
        for (int j = threadIdx.x; j <= level; j += blockDim.x) {
            const double hold = o.discount * ((1.0 - o.probability) * child[j] +
                                              o.probability * child[j+1]);
            parent[j] = o.style == Style::American ? fmax(hold, payoff(o, layer[2*j])) : hold;
        }
        __syncthreads();
        double* tmp = child;
        child = parent;
        parent = tmp;
    }
    if (threadIdx.x == 0) roots[c] = child[0];
}

bool caches_stocks(GpuMethod method) {
    return method == GpuMethod::Stocks128 || method == GpuMethod::Stocks256;
}

void configure_fusion(GpuMethod method, int steps, size_t batch, GpuResult& result) {
    int depth = steps, threads = 256;
    switch (method) {
        case GpuMethod::Full:
        case GpuMethod::Rolling: return;
        case GpuMethod::Tail128: depth = std::min(steps, 128); break;
        case GpuMethod::Tail256: depth = std::min(steps, 256); break;
        case GpuMethod::Values128:
        case GpuMethod::Stocks128: threads = 128; break;
        case GpuMethod::Values256:
        case GpuMethod::Stocks256: break;
        default: throw std::invalid_argument("unknown GPU method");
    }
    const size_t row_cells = 2 * (static_cast<size_t>(depth) + 1);
    const size_t stock_cells = caches_stocks(method) ? 2 * static_cast<size_t>(steps) + 1 : 0;
    const size_t bytes = (row_cells + stock_cells) * sizeof(double);
    auto kernel = caches_stocks(method) ? fused_rollback<true> : fused_rollback<false>;
    int device;
    check(cudaGetDevice(&device), "current device");
    cudaDeviceProp prop{};
    check(cudaGetDeviceProperties(&prop, device), "device resource limits");
    result.shared_limit_bytes = std::max(prop.sharedMemPerBlock, prop.sharedMemPerBlockOptin);
    // No static shared arrays in either specialization. Enable the device's
    // full opt-in limit when needed so concurrent calls use the same setting.
    if (bytes <= result.shared_limit_bytes && batch <= static_cast<size_t>(prop.maxGridSize[0]) &&
        threads <= prop.maxThreadsPerBlock) {
        if (bytes > prop.sharedMemPerBlock)
            check(cudaFuncSetAttribute(kernel, cudaFuncAttributeMaxDynamicSharedMemorySize,
                                       static_cast<int>(result.shared_limit_bytes)), "opt-in shared memory");
        int blocks_per_sm;
        check(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&blocks_per_sm, kernel, threads, bytes),
              "calculate fused occupancy");
        if (blocks_per_sm > 0) {
            result.fused_levels = depth;
            result.threads_per_block = threads;
            result.shared_bytes = bytes;
            result.active_blocks_per_sm = blocks_per_sm;
            return;
        }
    }
    result.fallback = true;
}

}  // namespace

GpuResult gpu(const std::vector<Option>& options, int steps, GpuMethod method, GpuClockTrace* trace) {
    if (steps <= 0) {
        throw std::invalid_argument("steps must be positive");
    }
    GpuResult result;
    result.prices.resize(options.size());
    std::vector<DeviceOption> active;
    std::vector<size_t> indices;
    for (size_t i = 0; i < options.size(); ++i) {
        const auto& o = options[i];
        const auto p = prepare(o, steps);
        if (p.direct) {
            result.prices[i] = p.direct_value;
        } else {
            indices.push_back(i);
            active.push_back({o.spot, o.strike, p.log_up, p.probability, p.discount,
                              o.kind, o.style});
        }
    }
    if (active.empty()) {
        return result;
    }

    const size_t batch = active.size();
    configure_fusion(method, steps, batch, result);
    const bool rolling = method != GpuMethod::Full;
    const bool shared_terminal = result.fused_levels == steps;
    const size_t n = static_cast<size_t>(steps);
    const size_t stock_count = product(2 * n + 1, batch);
    const size_t row_count = product(n + 1, batch);
    const size_t rolling_cells = shared_terminal ? 1 : 2 * (n + 1);
    const size_t values_per_contract = rolling ? rolling_cells : product(n + 1, n + 2) / 2;
    const size_t value_bytes = product(product(values_per_contract, batch), sizeof(double));
    const size_t stock_bytes = product(stock_count, sizeof(double));
    const size_t param_bytes = product(batch, sizeof(DeviceOption));
    result.workspace_bytes = sum(stock_bytes, value_bytes);
    result.allocated_bytes = sum(result.workspace_bytes, param_bytes);

    DeviceArray<DeviceOption> params(param_bytes);
    DeviceArray<double> stocks(stock_bytes);
    DeviceArray<double> values(value_bytes);
    check(cudaMemcpy(params.data, active.data(), param_bytes, cudaMemcpyHostToDevice),
          "copy contract parameters");

    Event begin, end;
    std::chrono::steady_clock::time_point host_begin;
#ifdef CLOCK_MONOTONIC_RAW
    timespec raw_begin{}, raw_end{};
#endif
    if (trace) {
        host_begin = std::chrono::steady_clock::now();
#ifdef CLOCK_MONOTONIC_RAW
        if (clock_gettime(CLOCK_MONOTONIC_RAW, &raw_begin)) throw std::runtime_error("read raw clock");
#endif
    }
    check(cudaEventRecord(begin.handle), "record begin");
    build_stocks<<<blocks(stock_count), block_size>>>(params.data, batch, n, stocks.data);
    check(cudaGetLastError(), "build_stocks launch");
    double* children = rolling ? values.data : values.data + (value_bytes / sizeof(double) - row_count);
    double* parents = nullptr;
    if (!shared_terminal) {
        if (rolling) parents = values.data + row_count;
        terminal<<<blocks(row_count), block_size>>>(params.data, stocks.data, batch, n, children);
        check(cudaGetLastError(), "terminal launch");
    }
    for (int level = steps - 1; level >= result.fused_levels; --level) {
        const size_t count = batch * (static_cast<size_t>(level) + 1);
        if (!rolling) {
            parents = children - count;
        }
        rollback<<<blocks(count), block_size>>>(params.data, stocks.data, batch, n, level,
                                                children, parents);
        check(cudaGetLastError(), "rollback launch");
        std::swap(parents, children);
    }
    if (result.fused_levels) {
        auto fused = caches_stocks(method) ? fused_rollback<true> : fused_rollback<false>;
        double* output = shared_terminal ? values.data : parents;
        fused<<<static_cast<unsigned>(batch), result.threads_per_block, result.shared_bytes>>>(
            params.data, stocks.data, steps, result.fused_levels,
            shared_terminal ? nullptr : children, output);
        check(cudaGetLastError(), "fused rollback launch");
        children = output;
    }
    check(cudaEventRecord(end.handle), "record end");
    check(cudaEventSynchronize(end.handle), "synchronize rollback");
    if (trace) {
#ifdef CLOCK_MONOTONIC_RAW
        if (clock_gettime(CLOCK_MONOTONIC_RAW, &raw_end)) throw std::runtime_error("read raw clock");
        trace->raw_window_ms = 1000.0 * (raw_end.tv_sec-raw_begin.tv_sec)
                             + 1e-6 * (raw_end.tv_nsec-raw_begin.tv_nsec);
#endif
        trace->host_window_ms = std::chrono::duration<double,std::milli>(
            std::chrono::steady_clock::now()-host_begin).count();
    }
    float elapsed;
    check(cudaEventElapsedTime(&elapsed, begin.handle, end.handle), "measure device time");
    result.device_ms = elapsed;

    std::vector<double> roots(batch);
    check(cudaMemcpy(roots.data(), children, batch * sizeof(double), cudaMemcpyDeviceToHost),
          "copy root prices");
    for (size_t i = 0; i < batch; ++i) {
        if (!std::isfinite(roots[i])) {
            throw std::overflow_error("non-finite GPU root price");
        }
        result.prices[indices[i]] = roots[i];
    }
    return result;
}

GpuResult gpu(const std::vector<Option>& options, int steps, bool rolling) {
    return gpu(options, steps, rolling ? GpuMethod::Rolling : GpuMethod::Full);
}

}  // namespace crr
