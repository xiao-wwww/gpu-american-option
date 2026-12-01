# 构建、校准与实验报告

以下命令在仓库根目录的 WSL/Linux shell 中执行。本机需要 C++17、Python 3.10+、CMake、CUDA Toolkit 和可访问的 GPU。报告生成依赖 Matplotlib 和 NumPy。已有本机工具链使用下列环境变量。

```bash
export PATH="$PWD/.local/toolchain/cmake/bin:$PWD/.local/toolchain/cuda/bin:$PATH"
export PYTHONPATH="$PWD/.local/report-py${PYTHONPATH:+:$PYTHONPATH}"
cmake -S . -B build-study -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_CUDA_FLAGS=-lineinfo
cmake --build build-study --parallel 4
python3 bench/study.py quick build-study build-study/run-quick
python3 bench/study.py full build-study build-study/run-full
```

在新机器上，可在项目虚拟环境中执行 `python -m pip install -r bench/requirements-report.txt`。GPU 架构参数应匹配目标设备。quick 验证少量规模、校准、auto、收敛和报告管线。full 增加 9 轮目标负载、6 组步数的粗扫与交界加密、共享容量边界、完整收敛网格及独立诊断。两者均使用独立的空输出目录。可将 full 分为 `--phase measure` 和 `--phase finish` 两次执行。`--phase report` 从已有数据重绘，不占用 GPU。

本机已分别验证 quick 端到端入口、按检查点续跑、完整分阶段实验和独立 CPU 构建。[quick 执行记录](../results/repro-20261201/quick-check.txt) · [完整报告](../results/repro-20261201/REPORT.md) · [CPU-only 构建与测试](../results/repro-20261201/cpu-only.txt) · [CPU-only 收敛数据](../results/repro-20261201/cpu-only-convergence.csv)

## 校准表与 auto

校准阶段单独运行 CPU rolling、GPU rolling 和 GPU values256，同一格点使用同轮同批的单线程 CPU 作为性能基线。每个已测的 (N,batch) 只存一个选择。GPU 需要在该格点的每一个独立轮次领先 CPU，且总体中位数比值至少为 1.05。满足条件的实现中选择中位数最低者。触发共享内存回退的融合样本不作为融合候选。无满足条件的 GPU 时选择 CPU。这是有限样本下的保守选择规则，置信不足的区间见报告。

```bash
build-study/crr_bench --fingerprint
build-study/crr_bench auto 1024 1024 2 11 build-study/run-full/calibration.csv
build-study/crr_bench gpu-rolling 1024 1024 2 11
build-study/crr_bench gpu-values256 1024 1024 2 11
```

表头包含格式版本和实测时的指纹。指纹覆盖 CPU 型号、Linux 内核、GPU 型号/计算能力/SM 数/共享内存和显存容量、CUDA runtime/driver API、可读的 NVML 驱动版本、定价源码哈希、编译器、目标架构与编译配置。运行环境的负载、温度和供电会影响耗时，校准适用的运行条件应与采样记录一起检查。每个格点只针对全批有正期限、正波动率的美式合约，实验输入分布见 [benchmark 约定](BENCHMARK.md)。其他合约仍按其原有金融语义定价。

库入口为 `crr::price_auto(options, steps, calibration_path)`。返回价格和资源记录，以及 `actual_method`、`selection_reason`。每次调用在主机计时范围内检查表、环境与格点，首次进程初始化和预热口径与显式方法相同。文件缺失、格式错误、指纹变化、未覆盖的格点和不适合校准组合的输入均走 CPU rolling。显式 GPU 方法仍可直接调用。设备资源不足导致的融合回退报告实际 GPU rolling 和 fallback 标志。样本只支持实测设备、负载和输入范围，未测格点不作插值。

定价实现指纹在构建时按源码和构建选项生成。`crr-v1` 与 `CRR_CALIBRATION_V1` 标识本轮校准约定，修改输入生成、显式计时边界或择优规则时应更新相应版本并重新生成校准表。发布文档、图表和报告不会触发重新校准。供电与热状态单独记录；运行条件发生变化时应在新条件下复测。

完整测量得到的性能交界描述显式方法。auto 的独立对照另列，包含每次读取校准表和检查指纹的成本，交界处实测胜负也可能反转。复现实验时同时查看 `auto-samples.csv` 与 `samples.csv`。[本机交界复核](../results/repro-20261201/REPORT.md#自动选择复核)

## 在另一类设备上复现

1. 记录 CPU、GPU、驱动、Toolkit、供电和后台使用状况，选择该 GPU 的 CUDA 架构号，创建新的 Release 构建目录。
2. 调用上述 quick、full 命令写入新目录。报告中的 CPU 分母必须重新在该机测量。设备报告的每块共享内存上限决定本机需要测量的回退边界。
3. 在具备 Compute Sanitizer 的环境中可配置 `COMPUTE_SANITIZER` 指向其可执行文件。full 在正式计时后检查调试接口并记录 memcheck、racecheck 和 synccheck 的状态。
4. 交付整个实验目录和环境信息。已有 profiling 二进制文件单独盘点路径、大小、哈希与备份状态。复算哈希只能验证读取到的文件内容，独立备份需另行确认。

## CPU 托管 CI

GitHub Actions 的 CPU 工作流配置 `-DCRR_ENABLE_CUDA=OFF`，运行 CTest 和 `crr_convergence --quick`。本地可用以下命令复核。GPU 检查由上述带 CUDA 构建的统一入口执行。

```bash
cmake -S . -B build-ci -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=OFF
cmake --build build-ci --parallel 2
ctest --test-dir build-ci --output-on-failure
build-ci/crr_convergence --quick
```
