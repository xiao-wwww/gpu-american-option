# 合并审阅说明

**单卡阶段基线交付**从 `delivery/single-gpu-baseline` 送审至 `main`。单卡实测版本为 `f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1`，冻结标签为 `baseline/single-gpu-20261202`。[代码比较](https://github.com/xiao-wwww/gpu-american-option/compare/main...delivery/single-gpu-baseline) · [阶段技术报告](SINGLE_GPU_REPORT.md)

## 差异分两段审阅

| 范围 | 内容 | 单独检查的原因 |
| --- | --- | --- |
| `4716d06953f9bb93f5ec11b5d67a1d250d53b58c..f1aae4f` | CUDA 融合及资源回退、选择器和失效、校准统计、测试、CPU CI、分阶段原始结果 | 前者是核验时的远端 main 及共同祖先。共 12 个提交、187 个变更文件，其中 147 个在 results/，其余 40 个为实现、测试、实验脚本及项目文档。 |
| `f1aae4f..delivery/single-gpu-baseline` | 已审阅的 `647e4aa` 包含申报要求对照、技术报告、Demo、外机配置和备份清单。其后的送审增量包含最终构建验证与下一阶段待办。 | 逐项核对单卡性能的原始样本，并用 [WSL Linux 文件系统构建记录](../results/pr-review/README.md) 查看被测源码版本、工具链、CTest、Demo 与时间戳警告。 |

**可复算差异。** 以下 Git 命令在仓库根目录执行。远端分支若有后续推进，以明确 SHA 复核本次固定的第一段，最后再查看当前目标分支与送审分支的差异。

```bash
git fetch origin
git merge-base 4716d06953f9bb93f5ec11b5d67a1d250d53b58c f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1
git log --reverse --oneline 4716d069..f1aae4f
git diff --stat 4716d069...f1aae4f -- . ':(exclude)results/**'
git diff --name-status f1aae4f..origin/delivery/single-gpu-baseline
git diff --check origin/main...origin/delivery/single-gpu-baseline
```

## 评审顺序

1. **定价核心及兼容性。** main 已包含 CRR、单线程 CPU 完整树和滚动版、GPU 逐层实现及首轮基准。新增六种尾部和全程融合候选保留原显式方法，布尔版 GPU 接口仍可调用。复核两个共享行交换、全块同步以及共享容量/网格/驻留块检测。源码里用 CUDA occupancy API 得到的每 SM 上限为资源预测值，实测占用率仍待取得硬件计数器权限。[GPU 接口](../include/crr_gpu.hpp) · [GPU 核心](../src/crr_gpu.cu) · [融合、边界与诊断](../results/fusion/DIAGNOSTICS.md)
2. **选路正确性与生命周期。** 校准表 V2 关联实现、负载、计时、主机与设备指纹。只有有序负载和精确格点可触发校准 GPU。新表应原子发布，复用者显式刷新快照。检查并发刷新、调用线程换设备、缺表、V1 表和非法输入，尤其是 CPU-only 构建的退路。[选择器实现](../src/auto.cpp) · [设备身份](../src/identity.cpp) · [真实与模拟测试说明](AUTO.md) · [版本失效回归结果](../results/auto-20261202/identity-check.txt)
3. **性能准入与反例。** 审查计时是否包含每次工作区分配、释放、传输与同步，按独立进程轮换方法，准入和验收使用不同样本。检查 N=256、batch=64 的 GPU 提名撤销及完整成本，并检查目标格显式 GPU、一次性 auto、复用 auto 和首次调用。35 格的冻结表中 12 个 GPU 选择经最终性能验收，23 个 CPU 控制单列功能与成本。[准入规则](../bench/auto_policy.py) · [冻结版本及数据哈希](../results/auto-20261202/admission/manifest.json) · [原始样本](../results/auto-20261202/admission/revision-1/samples.csv) · [独立报告](../results/auto-20261202/REPORT.md)
4. **合并后的测试入口。** 冻结提交的 GitHub 托管 runner 执行 CPU-only CTest、CPU 收敛、Python 统计和报告回归及校准失效检查。实卡的 CUDA CTest 与性能验收由独立入口运行。评审可把托管 CI 与实卡日志分别核对至对应提交和机器。[冻结提交的 CPU CI](https://github.com/xiao-wwww/gpu-american-option/actions/runs/46697780388) · [工作流](../.github/workflows/cpu.yml) · [CUDA CTest](../results/auto-20261202/admission/ctest.txt) · [收敛](../results/auto-20261202/admission/convergence.csv)
5. **交付增量。** 从申报书原文定位到实现、测试和运行结果，按 Demo 检查输出含义，再检查第二架构外部流程是否使用该机自己的 CPU 基线与准入样本。核对原始文件清单、所需容量和独立副本的实测状态。[需求清单](REQUIREMENTS.md) · [Demo](../demo/run.py) · [外部复核流程](EXTERNAL_REVIEW.md) · [备份状态](PROFILE_BACKUP.md)

## 风险与剩余限制

| 事项 | 合并时应保留的事实 | 复核证据 |
| --- | --- | --- |
| 性能适用域 | 实测仅覆盖一台机器的固定基准组合。不同设备、编译配置、负载或运行条件要独立测量。小批量逐次读表仍可慢于显式 CPU。 | [同轮 V1/V2 对照](../results/auto-20261202/comparison/summary.csv) |
| GPU 回退与计时 | RTX 5060 上 B256 在 N=6336 转回逐层。历史 event 超过主机耗时的根因仍未知。所有比较均使用主机端到端时间。 | [资源边界与原始时延](../results/repro-20261201/summary.csv) · [时基探针](../results/repro-20261201/diagnostics/timing.md) |
| 环境覆盖 | WDDM Sanitizer、受限硬件计数器、可靠的进程显存峰值、第二类物理架构仍待环境复核。CPU CI 中模拟设备切换覆盖选择器逻辑。 | [受限检查](../results/repro-20261201/diagnostics/limits.md) · [设备切换模拟](../tests/device_switch.cpp) |
| 原始 profiling | Git 保存摘要和哈希。原始报告、SQLite 和日志已在源端逐件回读，独立副本仍待获准位置和目标端回读。 | [文件清单](../results/delivery/profile-inventory.csv) · [备份核验](PROFILE_BACKUP.md) |

## 下一阶段待办及验收

同一台外机先完成无 profiler 的正式测量，再串行进行三项诊断。诊断工具如遇权限或接口限制，保留原始日志，逐项登记受限状态。[外机实验配置与完整命令](EXTERNAL_REVIEW.md)

| 待办及当前状态 | 所需条件与执行入口 | 完成证据 |
| --- | --- | --- |
| 第二种 GPU 架构，尚未实测 | 取得与 Blackwell 不同家族的授权 GPU，在目标机器按其计算能力构建，运行 `bench/external_review.py calibrate --profile full`。以新机同轮单线程 CPU rolling 为分母，从该机自己的显式样本重新校准。 | 设备家族与 UUID、构建指纹、`review.json`、新机原始样本和冻结表，以及独立验收各格的误差、实际路径、分轮中位数和 P95。[外机入口](../bench/external_review.py) |
| Compute Sanitizer，本机 WDDM 调试接口受限 | 取得支持调试的驱动和工具，在实卡上对 `gpu_tests --sanitizer` 分别运行 memcheck、racecheck、synccheck。 | 各工具版本、原始日志和退出码，确认价格检查完成、工具初始化成功且摘要无错误。逐条复核 racecheck 的 hazard 和 warning。[动态检查命令](EXTERNAL_REVIEW.md) |
| 硬件计数器，本机权限受限 | 在有 Nsight Compute 和计数器读取权限的机器执行 `bench/profile_layers.sh`，对原 rolling 反推的层宽 1024、512、32 各采一个 kernel。 | 三层对应的原始报告、散列和导出 CSV，并按硬件支持情况报告 FP64、访存/缓存、整数索引、占用率、有效线程和等待指标。[采样脚本](../bench/profile_layers.sh) |
| 进程显存峰值，尚无可靠读数 | 在支持驱动 accounting 且已核实宿主 PID 命名空间的机器运行 `bench/external_review.py peak --host-pids`，逐项测 `gpu-rolling` 和 `gpu-values256`。 | 每种方法的 `pricing.csv` 实际路径、`peak.json` 内同设备 UUID、新 PID 的已结束 accounting 记录及 `peak_mib`。只有快照时保留采样下界，峰值继续待办。[峰值复核流程](EXTERNAL_REVIEW.md) |
| Profiling 独立备份，源端已核实 | 取得独立磁盘或存储服务的授权目录，预留约 4 MiB。登记已有副本或按采集子目录复制，再执行 `python3 bench/verify_profile_backup.py --backup <副本根目录>`。 | 记录目标存储与源盘的独立性、回读时间、访问责任方，以及 18 个文件合计 2,836,071 字节的逐件大小和 SHA256 匹配结果。[备份清单与命令](PROFILE_BACKUP.md) |
| 正式结题材料，现有阶段稿 | 按确认的报送版逐项核对第四节成果 7 和第五节结项阶段，用技术报告、样本和 Demo 编制结题报告及答辩 PPT。若采用 B/C 稿，附预算执行说明、原始记录与复现归档。 | 最终版报告、答辩 PPT、对应版本所需附件以及提交回执。预算执行说明中的支出可回溯到实际凭证。[申报书版本及逐项要求](REQUIREMENTS.md) · [阶段稿](SINGLE_GPU_REPORT.md) |

**尚缺三项信息**，分别影响正式结题、跨架构复核和独立备份。

1. 正式报送的申报书原件或可与 A/B/C 的文件哈希对应的回执。B/C 的第三至五节正文一致，现有材料无法确定报送版本。
2. 获准使用的第二架构 GPU 型号、可用主机或作业入口及访问方式。设备分配后记录实际 UUID，并核实诊断工具的可用权限。
3. 获准写入或可回读现有副本的准确目录，以及目标存储与实验机源盘的关系。

如需在评审环境复跑显式方法，可用 `cpu-rolling`、`gpu-rolling` 或 `gpu-values256` 运行相同输入。新的 kernel 优化另行立项。
