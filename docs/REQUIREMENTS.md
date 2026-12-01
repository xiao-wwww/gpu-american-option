# 申报书要求与单卡阶段证据

核对基线为 `baseline/single-gpu-20261202`（`f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1`）。本页列明申报文本、实现、测试和实测之间的对应关系。“完成”限于行内写明的负载和设备，“部分完成”逐项列出缺口，“受限”指需要的设备、权限或外部凭证尚未取得，“未开展”指尚无该项实施或交付记录。[单卡技术报告](SINGLE_GPU_REPORT.md) · [外部复核流程](EXTERNAL_REVIEW.md)

## 用于核对的三个原件

| 代号 | 本地原件文件名 | 封面项目题名 | 整个 DOCX 的 SHA256 |
| --- | --- | --- | --- |
| A | 附件1-项目申报书(2).docx | 基于 GPU 并行加速的离散资产路径模拟与美式期权动态规划 | `31bbe7b210da925bb9dd1041847cfb76a90370f9511f1071796f8beb70fa2f16` |
| B | 附件1-项目申报书(2)(1).docx | 基于 C++/CUDA 的美式期权批量定价加速与并行动态规划优化 | `66feb7d41bcc5bf5da99ef108694783bbbcc939003a4ae6953a56d23aca85d65` |
| C | 附件1-项目申报书(2)(3).docx | 基于 C++/CUDA 的美式期权批量定价加速与并行动态规划优化 | `ecce660ce89806576a30c8bc383d08197e3814c072ad7e778e99d55abe25b2de` |

A 的第三节只有填写提示，第五节只有表头与阶段名，第四节有三项创新和七项成果。B、C 的第三至五节均已填写，逐段核对所得的 43 段非空文字（含表格单元）完全相同。复核正文的方法为按 Word 正文顺序抽取第三节标题至第六节标题前各段，合并段内文本、去掉段首尾空白和空段，以 LF 连接，UTF-8 无末尾换行计算 SHA256，结果为 `484eb36c844b0bcb735ea26807cf57d134e1cc529d4c7de9a32866214c313151`。这只覆盖指定章节。三份原件均在仓库外，尚无正式报送版回执，以下分列有实质差异的条款。

## 第三节研究内容、路线与实验方法（B、C）

| 原文定位与核对项 | 阶段状态及证据 |
| --- | --- |
| 研究对象与边界：含连续股息的 CRR 美式看涨、看跌 | **完成。** 可配置步数，回溯比较立即行权与贴现续持价值。支持欧式校验以及零期限、零波动率特殊路径。[模型](MODEL.md) · [公共接口](../include/crr.hpp) · [CPU 测试](../tests/cpu.cpp) · [GPU 测试](../tests/gpu.cpp) |
| 研究对象与边界：核心模型完成后探索百慕大期权 | **未开展。** 当前行权方式仅有欧式和美式，尚无离散行权日期输入及其测试。[公共接口](../include/crr.hpp) |
| 研究内容一：双精度完整树与滚动行，统一参数校验与批量接口 | **完成。** 完整树与滚动行、路径枚举小树、非法输入及特殊边界有独立校验。[CPU 实现](../src/crr.cpp) · [测试源码](../tests/cpu.cpp) · [运行记录](../results/validation/cpu.txt) |
| 研究内容一：欧式解析对照，美式同 N、价格非负、行权下界、参数单调性 | **完成。** 欧式用 Black–Scholes 解析值，固定美式案例验证现价及执行价方向和离散收敛包络。六组美式案例以 N=16384 为数值参考，并核查 N=8192 和 16385 的稳定性。[CPU 性质测试](../tests/cpu.cpp) · [收敛测试](../tests/convergence.cpp) · [逐案例结果](../results/auto-20261202/admission/convergence.csv) |
| 研究内容二：逐层逐节点 CUDA 对照，连续布局、双缓冲与传输 | **完成。** 保留 GPU 完整树和 rolling，对批量参数传入设备，结果只取各合约根值；融合版在同一 block 内交替写两个共享价值行，层间有屏障。已评估额外缓存标的价格表的资源代价。pinned memory 与单独的寄存器缓存方案是原文按 profiling 决定的候选，尚无专项实验。[CUDA 实现](../src/crr_gpu.cu) · [候选与资源对照](../results/fusion/STUDY.md) · [四版基线](../results/benchmark/summary.csv) |
| 研究内容三：合约 × 情景 × 节点，优化窄层及批量调度 | **部分完成。** 已做跨合约并行、静态二维映射（保留未改善候选）、尾部及全程融合。独立情景维度、Greeks bump 调度、分桶、Streams 和 CUDA Graphs 的评估尚未开展。[二维映射补丁及结果](../results/variant/README.md) · [候选原始数据](../results/fusion/screen/samples.csv) |
| 技术路线：统一输入、精度和计时，从 CPU 对照到多硬件归档 | **部分完成。** 单卡保留双精度实现和统一端到端基准，profiling 单独采集，发布仓库提供构建命令、原始样本与归档索引。第二架构实测受限。[计时协议](BENCHMARK.md) · [基准入口](../bench/benchmark.cpp) · [同轮命令](../results/auto-20261202/admission/revision-1/commands.csv) · [外部流程](EXTERNAL_REVIEW.md) |
| 实验方法：六档 N，batch 从 1 至 1024 及以上；波动率、期限、执行价、股息组合 | **部分完成。** 分层性能矩阵覆盖六档 N（256 至 8192）及额外回退边界 6335/6336，已测 batch 最大为 1024。图和 CSV 按实测格展示，完整树按内存预算跳过大格点。固定性能组合中现价、波动率、股息和期权方向有变化；期限和执行价固定。尚无多期限、多执行价、变配比及 batch >1024 的性能归纳。数值性质试验单列。[实测矩阵](../results/repro-20261201/summary.csv) · [完整树安全计划](../results/repro-20261201/full-tree-plan.csv) · [负载生成器](../include/crr_workload.hpp) |
| 实验方法：预热、重复、median/P95、吞吐、kernel/e2e 时间、显存峰值、加速、误差、转折点与单因素消融 | **部分完成，峰值受限。** CPU/GPU 多版本及融合候选有交错计时、吞吐及误差记录，已给出 CPU/GPU 交界区间。显式数组、cudaMalloc 与进程显存峰值分列；现有环境未取得可靠峰值。时间线显示 kernel 启动数从 1026 减至 2，无法独立分解访存布局、索引和调度贡献。[分轮统计](../results/auto-20261202/admission/revision-1/rounds.csv) · [性能转折图](../results/repro-20261201/speedup.png) · [融合消融与诊断](../results/fusion/DIAGNOSTICS.md) · [显存观测](../results/repro-20261201/diagnostics/process-memory.csv) |
| 数据与平台：程序化网格，必要时才用授权行情，至少两类 NVIDIA 架构，记录环境和协议 | **参数与单卡记录完成，第二架构受限。** 已记录 RTX 5060 Laptop GPU（sm_120）、驱动、构建和测量配置，实测对象是确定性合成组合。市场快照是条件项，当前没有快照实验。第二架构须使用该机 CPU 分母、重新校准、独立验收。[硬件/协议清单](../results/auto-20261202/admission/manifest.json) · [工具链](../results/auto-20261202/toolchain.txt) · [迁移规程](EXTERNAL_REVIEW.md) |
| 风险与对策：小批量保留 CPU、硬件配置与数值边界、条件性云资源 | **单卡处理完成，多硬件受限。** 运行时检查共享内存和设备身份；小批量可显式选择 CPU，auto 对未测格点和域外负载使用 CPU。校准由具体负载、实现和设备共同约束。共享内存超限回退和数值差均有测试；跨架构调优待外部，云预算项以授权资源实际使用为前提。[选择策略](AUTO.md) · [auto 测试](../tests/auto.cpp) · [回退与数值测试](../tests/gpu.cpp) · [实测路由](../results/auto-20261202/admission/revision-1/decisions.csv) |

## 第四节三项创新设想（A、B、C）

| 原文定位 | 单卡阶段可以验证的范围 |
| --- | --- |
| 创新 1，A 提出解决尾迹效应；B/C 提出跨任务缓解并测占用率、吞吐及延迟 | **部分完成，硬件计数器受限。** 有跨合约与融合计时。Nsight Systems 支持反推占主要设备时间以及启动间隔缩短；线程占用率只有资源上界。Nsight Compute 首个宽层返回权限错误。尚不能确定尾部一直高利用率、尾迹效应已消除、FP64 或显存带宽饱和。[候选实验](../results/fusion/STUDY.md) · [时间线与资源上界](../results/fusion/DIAGNOSTICS.md) · [计数器错误](../results/fusion/counters/width-1024.log) |
| 创新 2，A 的 O(N) 滚动显存优化；B/C 结合连续访存、统一接口与测量 | **空间阶数完成，峰值受限。** 完整树每份期权存储 O(N²) 个价值，滚动版每份 O(N)，整个批量需乘以合约数。资源字段与样本可复核，进程总显存峰值和“消除显存瓶颈”尚无测量支持。[CUDA 实现](../src/crr_gpu.cu) · [内存对照](../results/repro-20261201/memory.png) · [观测限制](../results/repro-20261201/diagnostics/limits.md) |
| 创新 3，A 的通用 DAG 算子及结构化产品；B/C 的逐层算子原型与评测 | **CRR 专用评测完成，通用化未开展。** 相邻层依赖已在定价 kernel 中实现，可独立调用的通用 DAG 算子、百慕大或敲入敲出产品实证尚无交付物。[现有公开接口](../include/crr.hpp) · [专用内核](../src/crr_gpu.cu) · [基准协议](BENCHMARK.md) |

## 第四节七项预期成果

| 原条款 | 交付物与状态 |
| --- | --- |
| A/B/C 成果 1，批量 C++/CUDA 原型 | **完成。** 支持两种方向、连续股息率、可配置 N、CPU/GPU 批量调用及 Demo。[接口](../include/crr.hpp) · [最小 Demo](../demo/run.py) · [GPU 测试](../tests/gpu.cpp) |
| A/B/C 成果 2，GitHub 源码、CPU/GPU 多版本、测试和复现配置 | **完成。** 含四类基础方法、融合候选、CPU CI 和独立 GPU 入口。[复现说明](REPRODUCTION.md) · [CPU CI](../.github/workflows/cpu.yml) · [候选源码](../src/crr_gpu.cu) |
| A 成果 3，CPU/GPU benchmark、加速比、显存占用及吞吐量曲线；B/C 成果 3，另需显存峰值与分项贡献 | **单卡计时与曲线完成；峰值受限，分项归因部分完成。** 吞吐曲线仅连接实测格点；显式数组量与设备分配量均可查。缺独立进程峰值及布局、调度、启动的完整单因素实验。[阶段报告](SINGLE_GPU_REPORT.md) · [吞吐量曲线](../results/delivery/throughput.png) · [显式基准样本](../results/repro-20261201/samples.csv) · [设备时间线](../results/fusion/DIAGNOSTICS.md) |
| A 成果 4，Black–Scholes 解析误差与收敛；B/C 成果 4，增加同 N 绝对误差 ≤1e−8、美式离散收敛与边界 | **完成于已测案例。** 欧式看涨解析对照示例的绝对差由 16 步约 0.1205 减到 1024 步约 0.00190。准入试测与冻结表最终验收合计 3775 条记录中，同 N 差最大为 1.95399e−14。美式随步数变化的误差独立以高步数数值参考计算，允许奇偶振荡。[解析及边界日志](../results/validation/cpu.txt) · [美式案例和稳定性](../results/auto-20261202/admission/convergence.csv) · [逐次同 N 误差](../results/auto-20261202/admission/revision-1/samples.csv) |
| A 成果 5，独立可复用的通用 DAG 算子库 | **未开展。** 当前公共接口以 CRR 合约定价为单位；尚无其他结构化产品使用的通用算子模块及测试。[公共接口](../include/crr.hpp) |
| B/C 成果 5，代表性 N≥1024、batch≥1024 相对单线程滚动 CPU 达 5 倍吞吐 | **显式 GPU 在本机目标格完成。** 最终验收 N=batch=1024，同轮 CPU 198.069 ms，显式 gpu-values256 为 34.815 ms（5.689×，5/5 轮达标）；单次 auto 40.041 ms（4.947×，2/5），复用 auto 36.728 ms（5.393×，5/5）。每种方法 5 个独立进程、35 个正式样本。A 第一节预期千步以上吞吐提升数倍至数十倍，现有目标格实测达到数倍，尚无达到数十倍的证据。其他行情、未测规模及第二架构不能沿用该结果。[总体统计](../results/auto-20261202/admission/revision-1/summary.csv) · [逐轮统计](../results/auto-20261202/admission/revision-1/rounds.csv) |
| A 成果 6，参加学科竞赛；B/C 成果 6，形成竞赛、软著或学术交流的候选材料，是否申报视安排决定 | **阶段展示材料完成，实际参赛、申请未开展。** 已提供程序说明、阶段报告和演示，目前无参赛或权利登记凭据。[Demo](../demo/run.py) · [阶段报告](SINGLE_GPU_REPORT.md) |
| A 成果 7，结题报告及答辩 PPT；B/C 成果 7，另附原始记录、预算执行说明与复现归档 | **部分完成。** 阶段报告、原始样本、构建/采样命令与复现说明可读取。正式结题报告、答辩 PPT、预算执行说明和提交凭据尚无归档；大型原始轨迹的异地或独立介质副本仍待核实。[原始样本](../results/auto-20261202/admission/revision-1/samples.csv) · [复现说明](REPRODUCTION.md) · [profiling 源文件清单](../results/delivery/profile-inventory.csv) |

## 第五节进度表（B、C）

表内月份为原计划，状态按本次可查交付物核对；现有记录不足以追认各阶段的实际准时完成日期。A 第五节未给出各行的任务或日期。

| 原阶段和计划月份 | 对应交付物与剩余事项 |
| --- | --- |
| 第一阶段，2026.06–08 | **基线内容完成。** CRR 模型与参数、双精度 CPU 完整树/滚动行、单元测试、参数网格和基准入口齐备。[模型](MODEL.md) · [CPU 验证](../results/validation/cpu.txt) · [基准入口](../bench/benchmark.cpp) |
| 第二阶段，2026.09–11 | **实现与精度复核完成，部分诊断受限。** 逐层 CUDA、连续布局与 ping-pong 有代码、精度及时间线。启动和同步边界可查，带宽饱和与等待原因仍需硬件计数器。[GPU 验证](../results/validation/gpu.txt) · [GPU 诊断](../results/fusion/DIAGNOSTICS.md) |
| 第三阶段，2026.12–2027.03 | **部分完成。** 单 GPU 上已有跨合约融合、对照和技术报告；跨情景调度、Streams、Graphs 未开展。至少两架构的性能、误差及消融报告待取得第二架构。[单卡候选报告](../results/fusion/STUDY.md) · [第二架构运行说明](EXTERNAL_REVIEW.md) |
| 结项阶段，2027.04–05 | **阶段交付已准备，正式结项未开展。** 当前冻结单卡基线，提供代码、Demo、阶段报告、原始结果和复现命令。独立备份尚无已验证副本；结题报告、答辩、预算执行、成果申报以各自的正式材料核销。[技术报告](SINGLE_GPU_REPORT.md) · [Demo](../demo/run.py) · [合并说明](MERGE_REVIEW.md) · [备份清单](../results/delivery/profile-inventory.csv) |

此外，第一、二节的风险管理、实时定价等应用动机没有相应的实盘或服务级测试记录。auto 是阶段额外交付，仅对冻结协议下本机实测格和规定的有序基准合约组合承诺按表选路。Compute Sanitizer 未能初始化，硬件计数器无权限，进程显存峰值未取得；这些项目在外部复核流程中各有独立状态。[auto 适用域](AUTO.md) · [Sanitizer 记录](../results/repro-20261201/diagnostics/sanitizer.txt) · [外部待办与验收](EXTERNAL_REVIEW.md)

## 第六节预算中涉及交付的安排

A 列出预算类别，金额与用途栏为空。B、C 的用途栏含以下安排。阶段证据可说明技术准备程度，费用执行须核对实际凭据。

| B/C 预算行 | 可核对的阶段证据 |
| --- | --- |
| 1 材料与耗材，双份存储 | **受限。** 预算按两块 1 TB 存储介质测算，范围含源码、容器镜像、benchmark 原始结果和阶段材料。档案已记录本机 profiling 源文件的尺寸和散列，独立备份目的地及副本读回仍待确认；预算未指定现有设备或授权写入路径。[源端回读与备份状态](PROFILE_BACKUP.md) · [本机清单](../results/delivery/profile-inventory.csv) |
| 2 测试与加工，3 数据与算力 | **单卡验证完成，额外资源受限。** 原预算拟覆盖至少两类 NVIDIA GPU，并估算了云 GPU 卡时、CPU 对照、存储与流量。当前无第二架构实测、云用量或支出凭据。[本机环境](../results/auto-20261202/admission/manifest.json) · [外部复核](EXTERNAL_REVIEW.md) |
| 4 知识产权与成果，5 调研与交流，6 其他 | **阶段技术材料完成，实际履行待凭证。** 代码、图表、报告和 Demo 已整理；软著申报、印制、会议交流、费用报销及预算执行说明均无本仓库可核验证据。[阶段报告](SINGLE_GPU_REPORT.md) · [演示](../demo/run.py) |
