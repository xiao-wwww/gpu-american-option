# Auto V2 的使用与复测

## 调用和适用域

路径入口 `price_auto(options,steps,path)` 先检查负载，对域内输入读取当次调用可见的表。复用入口将表的生命周期交给调用者。两种入口均返回价格、`actual_method`、`selection_reason` 和实际定价器的资源统计。

```cpp
crr::CalibrationContext selector("calibration.csv");
auto priced = selector.price(options, steps);
// 发布方先将完整新文件原子替换到同一路径。
selector.refresh();
```

- 构造和刷新读取并解析完整表、验证宿主与实现版本。缺文件、坏文件或不兼容的版本会产生走 CPU 的快照；随后发布有效文件并刷新即可恢复。复用期间文件更改只在显式刷新后可见。路径入口逐次读取，域外输入可直接进入 CPU 定价。
- 多个调用线程可共享同一上下文。刷新串行执行并原子替换快照，已取得旧快照的调用可用它完成定价。每个线程自行设置 CUDA 当前设备。在 GPU 候选派发前查询该线程的设备编号，切换后重新取得并核对 UUID、设备及软件属性。GPU 不可用或身份不符时走 CPU。表内 CPU 选择和未测格点均无需初始化 CUDA。不可变宿主信息在进程内复用。
- 所有合约按下标逐一比较基准生成器的八个字段。固定 K=100、T=1、r=0.04，美式；S=90+i%21，q=0.01×(i%4)，sigma=0.18+0.01×(i%5)，偶数下标看跌，奇数下标看涨。浮点比较使用该生成器的 double 值。顺序、参数或类型发生变化即走 CPU，保持原有退化路径、非法输入和边界语义。[可执行负载定义](../include/crr_workload.hpp)
- `CRR_CALIBRATION_V2`、宿主配置、带 GPU UUID 的设备身份以及构建时源码哈希共同限定表的效期。CMake 追踪定价、负载、auto、benchmark 时钟边界、实验调度和准入策略源文件。Markdown、原始数据和生成的报告独立于指纹。[构建依赖](../CMakeLists.txt)

## 本机复测

在仓库根目录的 WSL shell 中执行。以下私有工具链路径适用于这台笔记本。其他硬件须选择对应架构、实测显式候选并独立运行两阶段准入。正式测量保持串行。

```bash
export PATH="$PWD/.local/toolchain/cmake/bin:$PWD/.local/toolchain/cuda/bin:$PATH"
cmake -S . -B build-auto-v2 -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_CUDA_FLAGS=-lineinfo
cmake --build build-auto-v2 --parallel 4
python3 -m unittest discover -s tests -v
run=$(mktemp -d build-auto-v2/auto-run-XXXXXX)
python3 bench/auto_study.py full build-auto-v2 results/repro-20261201/samples.csv "$run/admission"
build-auto-v2/crr_bench auto 1024 1024 2 7 "$run/admission/calibration.csv"
build-auto-v2/crr_bench auto-reuse 1024 1024 2 7 "$run/admission/calibration.csv"
```

`quick` 复测少量格点。上述 `full` 使用本机旧显式矩阵提名，所有选路结论来自新的独立进程。也可先执行 `python3 bench/study.py full build-auto-v2 "$run/explicit" --phase measure`，再将生成的 `"$run/explicit/samples.csv"` 传给 `auto_study.py`。原完整入口 `bench/study.py quick|full BUILD EMPTY_DIR` 也接入 V2 准入。它另行执行基础实验、历史时基诊断和绘图，依赖见 [复现说明](REPRODUCTION.md)。

每阶段的目标格每方法 5 个独立进程、每进程 2 次预热和 7 次记录；其他 full 格点为 3 个独立进程、每进程 2 次预热和 5 次记录。quick 为 2×3。准入与最终验收使用不同进程，最终阶段保存冻结时间和表 SHA256。仅当两个公开 auto 入口的总体 CPU 加速比均达到 1.05 且各轮均领先时，才接受该 GPU 路由。任何最终 GPU 性能反例都保留在对应修订目录，触发撤销并用新表重新验证所有格点。报告分别列出功能、性能和 CPU 控制结果。逐轮、总体中位数及最近秩 P95 均可离线复算。

```bash
for revision in "$run"/admission/revision-*; do
  python3 bench/auto_policy.py "$revision" || echo "参见该修订的未通过项"
done
```

## 分项诊断与前后对照

`--auto-probe` 用主机单调时钟在同一次调用内记录读表（含打开和关闭）、解析、身份检查、选路和定价。分项计时仅在诊断时启用，分配析构等残余与探针自身开销仍可体现在外层。各分项中位数独立汇总。正式定价路径不开启分项时钟。`init_ms` 为复用上下文构造成本，`first_call_ms` 是该进程首次预热调用，在统计表中还按同一进程记录两者之和。复用只涉及校准表，定价工作区仍逐次分配和释放。

```bash
python3 bench/selector_probe.py v2 build-auto-v2/crr_bench "$run/admission/calibration.csv" "$run/v2-probe"
```

复测旧版本时将父提交放入独立源码目录，使用相同编译参数。V1 分项探针补丁只用于诊断；前后正式对照使用未打补丁的 V1 可执行文件。两版本都在同一台机器、同一文件系统上读取各自的校准表。

```bash
mkdir "$run/v1-src"
git archive 949365db6e4c23d0f6f99719db3617b5a6b63df8 | tar -x -C "$run/v1-src"
flags=(-DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_CUDA_FLAGS=-lineinfo)
cmake -S "$run/v1-src" -B "$run/v1" "${flags[@]}"
cmake --build "$run/v1" --target crr_bench --parallel 4
cp "$run/v1/crr_bench" "$run/v1-release"
(cd "$run/v1-src" && patch -p1 < "$OLDPWD/bench/legacy-auto-probe.patch")
cmake --build "$run/v1" --target crr_bench --parallel 4
python3 bench/selector_probe.py v1 "$run/v1/crr_bench" results/repro-20261201/calibration.csv "$run/v1-probe"
python3 bench/compare_auto.py "$run/v1-release" build-auto-v2/crr_bench \
  results/repro-20261201/calibration.csv "$run/admission/calibration.csv" "$run/comparison"
python3 bench/auto_report.py "$run"
```

另一类 GPU 的硬件复核、可用 WDDM 调试接口上的三个 Compute Sanitizer 检查、可靠的进程显存峰值和原始 profiling 文件的独立备份继续作为外部待办。[先前环境与文件盘点](../results/repro-20261201/diagnostics/limits.md)
