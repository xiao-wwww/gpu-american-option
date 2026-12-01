# 项目阶段清单

截至 2026-12-02，基础阶段及两轮自动选择实验已在同一台机器完成。下表按实际验收记录更新。

本机单卡阶段已冻结在 `f1aae4f`。本次交付可按[申报原件逐项核对](REQUIREMENTS.md)，并通过[阶段报告](SINGLE_GPU_REPORT.md)、[演示](../demo/README.md)和[合并说明](MERGE_REVIEW.md)复审。第二架构实测、三项动态检查、硬件计数器及进程显存峰值待[授权外机复核](EXTERNAL_REVIEW.md)。[备份清单](PROFILE_BACKUP.md)记录了已回读的本机文件与尚待确认的独立存储。

| 阶段 | 产物 | 完成判据 | 当前状态 |
| --- | --- | --- | --- |
| 仓库初始化 | 可同步的 main | 使用 SSH 拉取远端引用及推送阶段提交 | 完成 |
| 环境确认 | 编译器 / CMake / CUDA 版本与运行日志 | GCC、MSVC 已运行 C++；WSL 内 sm_120 kernel 回读 49.0 | [完成](../results/environment/toolchain.md) |
| 模型约定 | 输入、精度和边界 | 期限、波动率为零及非法参数均有处理规则 | [完成](MODEL.md) |
| CPU 基线 | 完整树、原地滚动及独立路径枚举 | 两实现同参数同 N 最大差 0 | [完成](../results/validation/cpu.txt) |
| 正确性验证 | 数值、模型性质、边界和解析解测试 | 261 项检查，GCC sanitizer 及 MSVC 另行通过 | [完成](../results/validation/) |
| GPU 实现 | 逐层并行完整树与双缓冲 | RTX 5060 上运行，CPU/GPU 差符合 1e-8 | [完成](../results/validation/cmake-gpu.txt) |
| 性能与 profiling | 15 组配置、105 个原始样本、Nsight 实测 | 比较四种方法，分别记录端到端、设备时间线与 kernel 活跃时间 | [完成首轮](../results/benchmark/summary.csv) · [profiling](../results/profile/README.md) |
| 共享内存融合 | 尾部融合、价值行融合、价值与标的表融合 | 六个候选经 CPU 对照，实测资源回退边界；目标负载按历史 CPU 基线超过 5 倍 | [完成](../results/fusion/STUDY.md) |
| 硬件计数器与动态诊断 | 宽/中/窄层采样、memcheck、racecheck、synccheck | 本机首次采样被驱动拒绝；三项检查均未能启用 WDDM 调试 | [受限，留存日志](../results/fusion/DIAGNOSTICS.md) |
| 分层校准与复测 | 35 格、913 个显式样本、分轮和总体统计、三张图 | 同轮 CPU 分母，验证目标、交界及 N=6335/6336 回退两侧 | [完成](../results/repro-20261201/REPORT.md) |
| 美式收敛与自动选择 | 6 组合约、66 行收敛结果、版本化校准表与保守 CPU 回退 | CPU-only CTest 2/2，CUDA 构建 3/3，记录选择成本和参考网格稳定性 | [正确性](../results/repro-20261201/ctest.txt) · [收敛](../results/repro-20261201/convergence.csv) · [auto](../results/repro-20261201/auto-samples.csv) |
| 自动报告与持续集成 | quick / full / 离线重绘，GitHub 托管 CPU 构建 | 原始数据、执行清单和复跑说明可从统一入口生成 | [复现说明](REPRODUCTION.md) · [CPU 工作流](../.github/workflows/cpu.yml) |
| 环境受限与外部复核 | WDDM 动态检查、可靠的进程显存峰值、第二种 GPU 架构、profiling 独立备份 | 当前显卡的计时探针已运行，历史时基异常原因仍未知 | [诊断与外部待办](../results/repro-20261201/diagnostics/limits.md) · [计时复核](../results/repro-20261201/diagnostics/timing.md) |
| V2 选择器与校准准入 | 同调用分项探针、显式刷新上下文、严格金融负载域、可重绘报告 | 分离提名、完整 auto 准入与冻结后的独立验收，逐格记录真实进程数和所有反例 | [报告与原始数据](../results/auto-20261202/REPORT.md) · [运行方法](AUTO.md) |
| 金融与工程回归 | 现价与执行价的弱单调性、六个有奇偶波动的回归包络、设备切换模拟、统计与离线报告测试 | CPU 托管 CI 与本机 CUDA 验证分别执行 | [金融判据](MODEL.md) · [当前硬件验证](../results/auto-20261202/admission/ctest.txt) |

首轮逐层滚动版实现 4.09 倍加速。第二轮 `perf/shared-rollback` 的全程融合在 N=batch=1024 下达到 5.742 倍（同轮 CPU）。本轮 `study/calibrated-pricing` 的九轮交错复测得到 5.891 倍；含自动选择开销的独立对照得到 5.243 倍。跨轮的功耗、时钟和尾部延迟见各轮实测记录。[首轮候选](../results/variant/README.md) · [第二轮扩展矩阵](../results/fusion/expand/summary.csv) · [本轮分轮统计](../results/repro-20261201/rounds.csv)

## 模型约定需明确的内容

输入参数为 S0、K、r、q、sigma、T 和 N；期权类型区分看涨 / 看跌以及欧式 / 美式。
基础范围采用 CRR 二叉树、连续股息率和双精度。

单棵树的节点计算量为 O(N²)。完整树存储为 O(N²)，滚动缓冲区目标工作内存为 O(N)。
批量工作内存需要单独记录；滚动缓冲区不改变节点计算量的阶数。

实现前记录以下选择：

- 零期限、零波动率、非有限输入、非法参数及概率越界的处理。
- 节点索引、股票价格计算方法、CPU / GPU 数据布局及线程映射。
- CPU 参考结果、欧式解析解与金融性质检查各自验证的内容。
- 计时是否包含分配、初始化、传输和结果回收，以及 GPU 同步方式。

## 实验记录要求

每次正式实验关联代码 commit、环境版本、输入配置、执行命令和原始输出。
性能比较至少保留整批端到端耗时、吞吐量、数值误差、工作内存及重复测量数据。
分别标注设备时间线、kernel 活跃耗时之和与端到端耗时。

实验矩阵在环境确认后选定。参考范围为 N = 256、512、1024、2048、4096、8192，
batch = 1、16、64、256、1024 及以上；不预先要求穷举全部组合。

失败样例和未达到精度 / 性能目标的结果同样保留。
大型 profiling 原始文件需单独归档，仓库内记录文件标识、校验值和可用的获取方式。

## 暂不自动纳入基础范围

CUDA Streams / Graphs、工作区复用、跨合约调度、跨 GPU 架构评测、
Greeks、复杂产品扩展及正式汇报材料，按基础实验结果另行安排。
