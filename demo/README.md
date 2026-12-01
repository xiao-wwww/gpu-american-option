# 最小定价演示

从仓库根目录执行。Demo 生成固定顺序的 256 份美式合约，在 512 步 CRR 树上计算全部根节点价格。前两份分别是现价 90 的看跌和现价 91 的看涨，执行价均为 100；程序显示两份价格，并将整批逐份与同 N、双精度单线程 CPU 对照。[合约生成公式](../include/crr_workload.hpp) · [C++ 调用示例](../bench/demo_prices.cpp)

首次检出可使用 SSH 获取包含 Demo 和外部复核工具的交付分支。

```bash
git clone --branch delivery/single-gpu-baseline git@github.com:xiao-wwww/gpu-american-option.git
cd gpu-american-option
```

## 仅 CPU

```bash
cmake -S . -B build-demo-cpu -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=OFF
cmake --build build-demo-cpu --target crr_bench crr_demo_prices --parallel 4
python3 demo/run.py build-demo-cpu
```

无需校准文件。两种 auto 入口都会打印 `cpu-rolling` 和 `missing-calibration`。本次运行的两份价格为 11.2238086735 和 4.4538570120。[CPU 实跑输出](../results/delivery/demo-cpu.txt)

## 单卡基线与外部设备

以下示例使用单卡基线机器的 sm_120、项目工具链和本机 V2 表。在其他架构上按外部流程选择目标架构，并把 `--calibration` 指向新机自己的冻结表。省略该参数也能演示显式 GPU 与 auto 缺表回退。[第二架构构建与重新校准](../docs/EXTERNAL_REVIEW.md)

```bash
export PATH="$PWD/.local/toolchain/cmake/bin:$PWD/.local/toolchain/cuda/bin:$PATH"
cmake -S . -B build-demo-gpu -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_CUDA_FLAGS=-lineinfo
cmake --build build-demo-gpu --target crr_bench crr_demo_prices --parallel 4
python3 demo/run.py build-demo-gpu --gpu --calibration results/auto-20261202/admission/calibration.csv
```

`--gpu` 运行显式逐层 GPU 和融合 GPU；另两行分别调用一次性 `price_auto`、复用 `CalibrationContext::price`。`actual` 和 `reason` 给出实际路径与选路原因。归档的本机 Demo 中，两条 auto 路径均选 `gpu-values256`，256 份合约最大绝对差为 1.24345e-14。[GPU 实跑输出](../results/delivery/demo-gpu.txt)

| 输出列（ms） | 含义 |
| --- | --- |
| `init` | 复用上下文的单独构造耗时。单次入口每次调用内部读表，成本已在该次调用中。 |
| `first_call` | 每个方法在独立进程中的第一次定价（第一轮预热）。 |
| `init_plus_first` | 同一进程内初始化与首次定价两段之和；显式和单次入口等于首次定价。 |
| `warm_median` | 每方法预热两次后的三次完整调用中位数，包括定价所需的准备、分配、传输、同步和释放。复用上下文只保留校准快照。 |

Demo 用于检查可运行性和计时口径。正式的多进程、交错顺序性能验收、误差与适用域见[单卡阶段技术报告](../docs/SINGLE_GPU_REPORT.md)。
