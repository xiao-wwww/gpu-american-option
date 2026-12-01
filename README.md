# GPU American Option

基于 C++ / CUDA 的美式期权批量定价与并行动态规划优化。

CRR binomial-tree pricing on CPU and GPU, with a focus on rolling buffers, memory layout, and batched workloads.

## 当前状态

`study/calibrated-pricing` 在同一台 RTX 5060 Laptop GPU 上复测了 35 个 `(N, batch)` 格点。N=batch=1024 时，单线程 CPU rolling、逐层 GPU rolling、共享价值行 `gpu-values256` 的端到端中位数依次为 **210.834、48.786、35.792 ms**，每种方法 9 个独立进程、99 个样本。融合版相对同轮 CPU 为 **5.891×**，P95 为 **58.347 ms**。目标格的同 N 最大绝对差为 1.60e-14，全显式矩阵最大为 1.954e-14。[本轮报告、热力图与全部样本](results/repro-20261201/REPORT.md)

`auto` 按设备、构建和实测格点选择方法。单独复核时，目标负载含选择开销为 **37.714 ms（5.243×）**。在交界格 N=256、batch=64，auto 为 **3.034 ms**，直接调用 CPU 为 **0.881 ms**。每块共享容量为 101,376 字节的本机在 N=6336 转回逐层 GPU。其他机器、供电条件或未覆盖的格点需要各自校准。[快速检查、完整实验和跨架构复现](docs/REPRODUCTION.md) · [可用的本机校准表](results/repro-20261201/calibration.csv)

### 历史结果

在 RTX 5060 Laptop GPU 上，1024 步、1024 份美式期权的整批端到端中位耗时从原 GPU 滚动版 **47.981 ms** 降至 **35.349 ms**。优化分支 `perf/shared-rollback` 采用每合约一个 256 线程 block，把两行双精度价值放进共享内存，在一次 kernel 中完成所有层的反推。四轮交错复测每种方法各 28 个样本，优化版 P95 为 37.732 ms，吞吐 28,968 份/秒。按固定历史单线程 CPU 基线为 **5.368 倍**，按同轮 CPU 为 **5.742 倍**，目标负载最大绝对差 1.60e-14。[实验与复测命令](results/fusion/STUDY.md) · [原始样本](results/fusion/expand/samples.csv) · [正确性与诊断](results/fusion/DIAGNOSTICS.md)

首轮美式合约实验在 N=1024、batch=1024 时得到 4.09 倍端到端加速。单线程 CPU 滚动版中位数 189.75 ms，GPU 滚动版 46.36 ms，每种配置测量 7 次。N=256、batch=1 时分别为 0.012 和 3.55 ms。[原始样本](results/benchmark/samples.csv) · [实验口径](docs/BENCHMARK.md)

## 构建和运行

在仓库根目录执行。CPU 构建需 C++17 编译器和 CMake 3.18 或更新版本。

```bash
cmake -S . -B build-cpu-only -DCMAKE_BUILD_TYPE=Release
cmake --build build-cpu-only --parallel
(cd build-cpu-only && ctest --output-on-failure)
```

本机 WSL 的 CUDA 构建使用项目私有 CMake 3.31.6 和 Toolkit 12.9.1。工具来源与版本见[环境记录](results/environment/toolchain.md)。已将工具链装入 PATH 的机器可以直接从 cmake 配置命令开始；架构参数 120 对应本机 GPU。

```bash
export PATH="$PWD/.local/toolchain/cmake/bin:$PWD/.local/toolchain/cuda/bin:$PATH"
cmake -S . -B build-gpu -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120
cmake --build build-gpu --parallel
ctest --test-dir build-gpu --output-on-failure
build-gpu/crr_bench gpu-rolling 1024 64 2 7
build-gpu/crr_bench gpu-values256 1024 1024 2 7
python3 bench/sweep.py build-gpu/crr_bench build-gpu/new-results --gpu
```

## 项目范围

- 标准美式看涨 / 看跌期权，支持连续股息率。
- CRR 二叉树与逆向动态规划；保留欧式模式用于解析解校验。
- CPU 完整树、CPU 滚动缓冲区、GPU 逐层并行完整树和滚动版，以及独立可选的尾部和全程融合版本。
- 统一双精度基线，配套正确性测试、benchmark 与 profiling。

## 验证口径

- CPU / GPU 对比必须使用相同输入、相同步数和相同精度。
- 双精度绝对差目标为 `1e-8`，指相同步数下 CPU / GPU 实现结果之差，不是相对连续时间理论价格的误差。
- 欧式模式与 Black-Scholes 解析解比较，并单独观察树步数带来的收敛行为。
- 加速比使用同一台机器上的 CPU 基线，明确端到端计时范围。
- 记录实际执行的测试与原始结果；未执行的项目标记为待验证。
- 代表性大批量负载下超过 5 倍吞吐提升属于长期目标，按相同负载的实测中位数判定。

## 推进顺序

环境确认 → 模型与边界约定 → CPU 基线 → 正确性验证 → GPU 实现 → 性能测量与瓶颈分析。

阶段产物和完成判据见 [项目阶段清单](docs/ROADMAP.md)。

## 文件与备份

源码、文档、实验配置和经过检查的 CSV / JSON / 文本结果纳入 Git。
构建目录、缓存、本地凭据和原始大型 profiling 文件由 `.gitignore` 排除。

GitHub 保存已提交并推送的版本；被忽略的文件和仅留在本地的修改不会自动备份。
原始 profiling 文件单独留存在本机 `.local/profiles/`，仓库内保存采集记录和校验值。
本轮逐件盘点了 10 个报告与 SQLite 文件，独立备份尚未核实。[路径、大小、校验结果和备份状态](results/repro-20261201/diagnostics/profile-archive.csv)
