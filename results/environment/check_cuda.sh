#!/usr/bin/env bash
# Run from the repository root after unpacking CUDA into .local/toolchain/cuda.
set -ex
cuda_root=.local/toolchain/cuda
"$cuda_root/bin/nvcc" --version
mkdir -p build/smoke
"$cuda_root/bin/nvcc" -std=c++17 -O2 -arch=sm_120 -L"$cuda_root/lib" \
    results/environment/cuda_smoke.cu -o build/smoke/cuda_smoke
build/smoke/cuda_smoke
