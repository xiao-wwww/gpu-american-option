# 合并审阅说明

拟议标题为 **交付 GPU 美式期权单卡基线、校准选择器与外部复核包**。目标分支为 `main`，送审分支为 `delivery/single-gpu-baseline`。本说明供维护者审阅和决定合并。单卡实测冻结在 `study/auto-admission` 的 `f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1`。[代码比较](https://github.com/xiao-wwww/gpu-american-option/compare/main...delivery/single-gpu-baseline) · [阶段技术报告](SINGLE_GPU_REPORT.md)

## 差异分两段审阅

| 范围 | 内容 | 单独检查的原因 |
| --- | --- | --- |
| `4716d06953f9bb93f5ec11b5d67a1d250d53b58c..f1aae4f` | CUDA 融合及资源回退、选择器和失效、校准统计、测试、CPU CI、分阶段原始结果 | 前者是核验时的远端 main 及共同祖先。共 12 个提交、187 个变更文件，其中 147 个在 results/，其余 40 个为实现、测试、实验脚本及项目文档。 |
| `f1aae4f..delivery/single-gpu-baseline` | 申报要求对照、阶段技术报告、最小 Demo 与运行记录、第二架构配置、profiling 清单和备份核验、合并说明 | 这是单卡数据冻结后的交付层。审核运行说明能否在新机产生独立证据，并核验新报告引用的单卡数值。 |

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

如需在评审环境绕开自动选路，可直接用 `cpu-rolling`、`gpu-rolling` 或 `gpu-values256` 运行相同输入。单卡阶段可随时按冻结 SHA 检出并复核。新的 kernel 优化另行立项。
