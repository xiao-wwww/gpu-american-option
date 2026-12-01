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

显式 CPU rolling、GPU rolling 和 GPU values256 的结果用于提名。每个提名还要用实际的 `auto`、`auto-reuse` 和显式 CPU 做独立进程对照。同一精确格点的两条 auto 路径都须在每轮领先，且各自总体中位加速比至少为 1.05，才保留 GPU。随后冻结表，用全新进程复测所有格点。若验收中 GPU 失去优势，保留这次反例、改选 CPU、冻结新表并重测整个矩阵。CPU 控制格分别列出功能结果和相对显式 CPU 的成本。每个版本的提名、冻结和发布文件分开保存。[本轮复测与诊断命令](AUTO.md)

```bash
build-study/crr_bench --fingerprint
build-study/crr_bench auto 1024 1024 2 11 build-study/run-full/calibration.csv
build-study/crr_bench auto-reuse 1024 1024 2 11 build-study/run-full/calibration.csv
build-study/crr_bench gpu-rolling 1024 1024 2 11
build-study/crr_bench gpu-values256 1024 1024 2 11
```

V2 指纹覆盖 CPU/内核、GPU UUID 与设备属性、CUDA runtime/driver、可读的驱动版本、编译配置和相关源码。适用域逐份比对确定性基准生成器，包括顺序、现价、执行价、期限、利率、股息率、波动率、看涨/看跌及行权方式。所有字段均须匹配。其余合约走 CPU rolling，并沿用原有数值与输入校验。[负载定义](../include/crr_workload.hpp)

原库入口 `crr::price_auto(options,steps,path)` 在域内逐次读取当前表。可复用入口为 `crr::CalibrationContext ctx(path)` 和 `ctx.price(options,steps)`。构造或显式 `refresh()` 发布不可变快照。调用只在预备派发 GPU 时检查调用线程的当前设备。缺表、失效或域外均有可观察的 CPU 路径；资源不足触发 GPU 内部回退时返回实际方法和 fallback 标志。[生命周期与并发约定](AUTO.md)

构建会重新计算定价器、选择器、负载定义、benchmark、准入策略和调度源码的哈希。V1 表在 V2 程序上返回 stale-calibration。Markdown 和归档结果未计入指纹。供电与热状态单独记录，运行条件发生变化时应在新条件下复测。

完整测量得到的性能交界描述显式方法。auto 的独立对照另列，包含每次读取校准表和检查指纹的成本，交界处实测胜负也可能反转。复现实验时同时查看 `auto-samples.csv` 与 `samples.csv`。[本机交界复核](../results/repro-20261201/REPORT.md#自动选择复核)

## 在另一类设备上复现

1. 记录 CPU、GPU、驱动、Toolkit、供电和后台使用状况，选择该 GPU 的 CUDA 架构号，创建新的 Release 构建目录。
2. 调用上述 quick、full 命令写入新目录。报告中的 CPU 分母必须重新在该机测量。设备报告的每块共享内存上限决定本机需要测量的回退边界。
3. 在具备 Compute Sanitizer 的环境中可配置 `COMPUTE_SANITIZER` 指向其可执行文件。full 在正式计时后检查调试接口并记录 memcheck、racecheck 和 synccheck 的状态。
4. 交付整个实验目录和环境信息。已有 profiling 二进制文件单独盘点路径、大小、哈希与备份状态。复算哈希只能验证读取到的文件内容，独立备份需另行确认。

## CPU 托管 CI

GitHub Actions 的 CPU 工作流配置 `-DCRR_ENABLE_CUDA=OFF`，运行 CTest、收敛、统计与报告测试。独立构建检验文档改动后旧表继续有效，以及改动负载、策略、选择器或计时协议后旧表确实触发回退。GPU 定价及硬件性能验收由带 CUDA 构建的实验入口执行。

```bash
cmake -S . -B build-ci -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=OFF
cmake --build build-ci --parallel 2
ctest --test-dir build-ci --output-on-failure
build-ci/crr_convergence --quick
python3 -m unittest discover -s tests -v
python3 tests/check_calibration_identity.py
```
