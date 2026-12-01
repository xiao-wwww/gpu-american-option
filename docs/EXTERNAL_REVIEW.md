# 第二种 GPU 架构的独立复核

单卡对照为提交 `f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1` 上的 RTX 5060 Laptop GPU（Blackwell，计算能力 12.0）。目前仓库只归档了这台机器的实测。以下配置供取得授权的另一架构机器使用。GPU 型号、产品架构、计算能力、实际 UUID、CPU 型号和独立运行目录共同标识一条新记录。[单卡结果](../results/auto-20261202/REPORT.md)

## 构建与设备确认

在新机器的 Linux shell 中进入检出目录，准备该 GPU 支持的驱动、CUDA Toolkit、CMake、C++17 编译器、Python 3.10+ 和 Git。选择一个可单独使用的时段。当前实验器用 `nvidia-smi -i 0` 采集遥测，以下命令绑定驱动所见设备 0 的 UUID。多卡设施可由管理员给任务分配仅暴露目标卡的环境，核实其中 CUDA 与 nvidia-smi 的 UUID 一致。

```bash
set -eu
run=$(mktemp -d "$PWD/build-external-review-XXXXXX")
gpu=$(nvidia-smi -i 0 --query-gpu=uuid --format=csv,noheader)
export CUDA_VISIBLE_DEVICES="$gpu"
sm=$(nvidia-smi -i "$gpu" --query-gpu=compute_cap --format=csv,noheader | tr -d '.[:space:]')
printf '%s\n' "$sm" | grep -Eq '^[0-9]{2,3}$'
nvidia-smi -q -i "$gpu" > "$run/inventory.txt"
git rev-parse HEAD > "$run/revision.txt"
git status --porcelain --untracked-files=no > "$run/tracked-changes.txt"
lscpu > "$run/cpu.txt"
build="$run/build"
cmake -S . -B "$build" -DCMAKE_BUILD_TYPE=Release -DCRR_ENABLE_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES="$sm" -DCMAKE_CUDA_FLAGS=-lineinfo
cmake --build "$build" --parallel 4
"$build/crr_bench" --fingerprint > "$run/fingerprint.txt"
```

检查 `inventory.txt` 中的 Product Name、Product Architecture、计算能力与驱动；工具缺少家族字段、报告未知名称或更新型号时，随记录附厂商型号资料以人工核对。另一张同家族 GPU 可贡献同架构复测，跨架构证据需明确不同家族。记录驱动/Toolkit/CMake 版本、电源供电、功率/时钟控制现状、其他 GPU 负载和校准表所在文件系统；在开始与结束时各记录一次。禁用 profiler 的正式计时与后面的诊断串行执行。实验继承机器已有设置。

## 新机自己的校准

```bash
python3 bench/external_review.py calibrate --plan "$build" "$run/formal"
python3 bench/external_review.py calibrate --profile quick "$build" "$run/smoke"
python3 bench/external_review.py calibrate --profile full "$build" "$run/formal"
```

三阶段依次为 CTest、显式 CPU/GPU 交错测量、根据**刚刚生成**的 `formal/explicit/samples.csv` 执行 V2 准入。主机实测的单线程 CPU rolling 是每一轮加速比的分母。源机的性能数字、胜出方法、交界 batch、共享内存边界、校准表和提名 CSV 均不可移植。

`review.json` 的 status 表示校准运行状态，architecture 单列驱动报告的家族与 Blackwell 的比较。入口在准入前后校验本机二进制及显式原始 CSV 的 SHA256，确认样本与准入清单使用相同指纹和数据。在发布时校验最终通过轮的清单 SHA256、该轮 `frozen.csv` 与发布的 `calibration.csv` 三者一致，证据保存在 `release_check`。运行失败保留日志、错误与已有输入。

Linux 上的 `before`、`after` 分别在启动与结束时读取 sysfs 的外接电源在线状态、ACPI platform profile 和 CPU 频率 governor。对应的 `gpu-power-before.txt`、`gpu-power-after.txt` 保存 GPU 0 的 `nvidia-smi -q` 全量输出或查询错误。无可读来源的字段标为 unknown；两个端点快照无法证明中途供电状态始终相同。实验期间的 GPU 温度/频率与负载沿用显式测量原始遥测。

| 配置项 | full 取值与记录 |
| --- | --- |
| 显式对照 | 双精度 `cpu-rolling`、`gpu-rolling`、`gpu-values256`；目标 N=batch=1024 每方法 9 进程×11 次，预热 2 次 |
| 交界与资源 | 对 N=256、512、1024、2048、4096、8192 粗扫后加密；非目标格通常每法 2 进程×3 次。values 路径两价值行需 16×(N+1) 字节/块。脚本按实测共享上限选择边界及下一步并测 batch=1、16；回读 actual_method、fallback、shared_bytes 和 active_blocks_per_sm |
| 自动选择 | 只对精确 (N,batch) 和固定有序美式合约序列校准。逐份匹配执行价、现价、期限、波动、股息、利率、类型与风格，域外走 CPU；准入与冻结验收各用独立进程 |
| 统一判据 | 两条公开 auto 入口均在每轮领先、总体中位 CPU 加速比均达到 1.05，这是预先声明的版本化准入规则。每台机器由自己的数据产生选择。5× 是另报的目标，随总体和逐轮结果报告 |
| 验收样本 | 每阶段目标每方法 5 进程×7 次，其他格 3 进程×5 次，预热均为 2 次。失败格撤销后另采全表的新进程终验 |

保存 `formal/review.json`、`stage-*.log`、完整 `explicit/` 与 `admission/`。核对 `admission/ctest.txt`、`convergence.csv`、各 revision 的 `decisions.csv`、`rounds.csv`、`summary.csv`、`REPORT.md` 和最终校准表。报告目标格及交界格的样本数、中位、P95、价格差、实际路径与供电遥测。CPU 控制格、未测格点、性能反例单列。调用输出的 `init_ms` 与 `first_call_ms` 用同一进程配对，原始样本保留。大完整树只按 `full-tree-plan.csv` 的内存预算与实验设计运行。机器之间可并列报告各自的结果，跨机除法不能替代单机同轮基线。[负载与计时语义](AUTO.md)

## 正式计时结束后的三个独立复核

**动态内存与同步。** 在有 Compute Sanitizer 的授权设备上运行下列三个工具；工作负载为 257 步的混合批次，覆盖两种 block 尺寸、非整齐宽度和尾部切换。保留工具版本、命令、退出码、全部输出和摘要。出现同一 WDDM 调试接口初始化失败就停止后续同类尝试，其余两项记为“受限，未运行”。各工具分别判定，程序自身打印的价格检查与 sanitizer 报告都须复核。[工具说明](https://docs.nvidia.com/compute-sanitizer/ComputeSanitizer/)

```bash
mkdir "$run/sanitizer"
if command -v compute-sanitizer >/dev/null; then
  compute-sanitizer --version > "$run/sanitizer/version.txt" 2>&1
  for tool in memcheck racecheck synccheck; do
    rc=0
    compute-sanitizer --tool "$tool" --error-exitcode 2 "$build/gpu_tests" --sanitizer \
      > "$run/sanitizer/$tool.log" 2>&1 || rc=$?
    printf '%s,%s\n' "$tool" "$rc" >> "$run/sanitizer/exits.csv"
    if grep -q 'Failed to initialize WDDM debugger interface' "$run/sanitizer/$tool.log"; then break; fi
  done
else
  echo 'limited: Compute Sanitizer unavailable' > "$run/sanitizer/status.txt"
fi
```

**硬件计数器。** `bench/profile_layers.sh` 过滤原版 rollback，每个宽度仅抓取一个匹配 launch。以 N=batch=1024、一次预热为条件，宽度 1024、512、32 的匹配跳过数依次为 1024、1536、2016。查看 FP64 管线、DRAM/L1/L2 流量与命中率、整数索引指令、理论与实际占用、有效线程和 warp 等待原因。附 section、实际指标名、单位、层宽和 kernel；架构上未暴露的指标逐项标为受限。缺权限产生的 `ERR_NVGPUCTRPERM` 留日志，此次停止同权限采集。工具生成的耗时仅用于诊断。[采样脚本](../bench/profile_layers.sh) · [Nsight Compute 过滤规则](https://docs.nvidia.com/nsight-compute/NsightComputeCli/)

```bash
mkdir "$run/counters"
if command -v ncu >/dev/null; then
  rc=0
  NCU="$(command -v ncu)" bash bench/profile_layers.sh "$build/crr_bench" "$run/counters" \
    > "$run/counters/driver.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$run/counters/exit.txt"
else
  echo 'limited: ncu unavailable' > "$run/counters/status.txt"
fi
```

导出的报告位于运行仓库的 `.local/profiles/fusion-layers-*/`。将该次 `counters/SHA256SUMS` 中的文件与交付目录关联，在获准的备份位置另行回读校验。复核每个目标层的非空原始报告、导出 CSV 和所需指标后再标为完成。

**进程显存峰值。** 在已确认定价程序与驱动使用相同宿主 PID 命名空间时运行下列两次诊断。每次启动单独进程，只测试一种显式方法。程序保存目标 GPU UUID、PID、原始 accounting 前后记录、按进程快照和定价资源字段。查询是只读的；获取不到 lifetime accounting 时可独立完成其他项。[NVIDIA accounting 字段与语义](https://docs.nvidia.com/deploy/nvml-api/latest/api/structnvmlAccountingStats__t.html) · [nvidia-smi 查询说明](https://docs.nvidia.com/deploy/nvidia-smi/)

```bash
python3 bench/external_review.py peak --host-pids gpu-rolling "$build" "$run/peak-rolling"
python3 bench/external_review.py peak --host-pids gpu-values256 "$build" "$run/peak-values"
```

仅在同 UUID、启动前 accounting 查询成功且未包含该 PID、终止后有唯一对应的有效 `max_memory_usage` 和正的上下文时间时，接受驱动记录的进程/设备高水位（CLI 分辨率 MiB）。该值包含驱动为该计算进程计入的开销。若 PID 命名空间未核实，省略 `--host-pids`，原始输出仍归档。WSL/容器 PID 映射、驱动能力或权限不足时，`peak_mib` 留空并记为受限。前置工具或 UUID 不可得时，`peak.json` 记录限制；身份冲突或定价失败则记录错误。只在进程运行期间观测到的匹配快照最大值记为 `sampled_lower_bound_mib`。显式工作数组字节、显式 `cudaMalloc` 字节和每块共享字节分别从 `pricing.csv` 读取。这些量与驱动归属的显存峰值具有不同口径。

## 交回时的状态

| 项目 | 完成证据 | 其余处理 |
| --- | --- | --- |
| 第二架构与校准 | 不同架构家族的设备资料、同一目标 UUID、新机自己的 fresh samples、冻结表和全格独立验收 | 设备不可用时“未开展”；同架构可单列复测；功能失败或性能反例按格保留 |
| 三项 Sanitizer | 工作负载完成、工具成功初始化、退出成功且摘要无错误，racecheck 同时复核 hazard / warning | 初始化/权限问题记“受限”；发现错误或竞争告警记“发现问题，待复查” |
| NCU | 三层各一个核、有效报告、CSV 和各指标结论 | 记录未取得的层或指标；单层许可错误属于受限 |
| 进程峰值 | `peak.json` 含可归属的完成记录与计量单位，`pricing.csv` 核对请求和实际实现 | 仅有快照时报告下界；峰值继续待办 |

上述外机步骤在本次单卡阶段均无第二种架构实机结果。单卡原始受限日志与已经核验的项目可通过 [阶段执行记录](../results/repro-20261201/diagnostics/limits.md) 和 [原始 NCU、Sanitizer 记录](../results/fusion/DIAGNOSTICS.md) 回读。
