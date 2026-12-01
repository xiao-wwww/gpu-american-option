#include <cuda_runtime.h>
#include <cstdio>

__global__ void square(double* value) { *value *= *value; }

bool ok(cudaError_t status) {
    if (status == cudaSuccess) return true;
    std::fprintf(stderr, "%s\n", cudaGetErrorString(status));
    return false;
}

int main() {
    double* device = nullptr;
    double host = 7.0;
    if (!ok(cudaMalloc(&device, sizeof(host)))) return 1;
    if (!ok(cudaMemcpy(device, &host, sizeof(host), cudaMemcpyHostToDevice))) return 1;
    square<<<1, 1>>>(device);
    if (!ok(cudaGetLastError())) return 1;
    if (!ok(cudaMemcpy(&host, device, sizeof(host), cudaMemcpyDeviceToHost))) return 1;
    if (!ok(cudaFree(device))) return 1;
    std::printf("square(7) = %.1f\n", host);
    return host == 49.0 ? 0 : 1;
}
