#include "crr_gpu.hpp"

#include <cuda_runtime.h>

#include <algorithm>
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

}  // namespace

GpuResult gpu(const std::vector<Option>& options, int steps, bool rolling) {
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
    const size_t n = static_cast<size_t>(steps);
    const size_t stock_count = product(2 * n + 1, batch);
    const size_t row_count = product(n + 1, batch);
    const size_t values_per_contract = rolling ? 2 * (n + 1) : product(n + 1, n + 2) / 2;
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
    check(cudaEventRecord(begin.handle), "record begin");
    build_stocks<<<blocks(stock_count), block_size>>>(params.data, batch, n, stocks.data);
    check(cudaGetLastError(), "build_stocks launch");
    double* children = rolling ? values.data : values.data + (value_bytes / sizeof(double) - row_count);
    double* parents = rolling ? values.data + row_count : nullptr;
    terminal<<<blocks(row_count), block_size>>>(params.data, stocks.data, batch, n, children);
    check(cudaGetLastError(), "terminal launch");
    for (int level = steps - 1; level >= 0; --level) {
        const size_t count = batch * (static_cast<size_t>(level) + 1);
        if (!rolling) {
            parents = children - count;
        }
        rollback<<<blocks(count), block_size>>>(params.data, stocks.data, batch, n, level,
                                                children, parents);
        check(cudaGetLastError(), "rollback launch");
        std::swap(parents, children);
    }
    check(cudaEventRecord(end.handle), "record end");
    check(cudaEventSynchronize(end.handle), "synchronize rollback");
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

}  // namespace crr
