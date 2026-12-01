# 单卡阶段技术报告

冻结版本为 `f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1`。在 RTX 5060 Laptop GPU 的目标负载（1,024 步、1,024 份合约）上，最终独立验收得到显式融合 GPU **5.689×**、逐次读表的 auto **4.947×**、复用校准上下文的 auto **5.393×**。分母均为此次验收中相同输入的单线程 CPU rolling。[冻结提交](https://github.com/xiao-wwww/gpu-american-option/commit/f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1) · [独立验收统计](../results/auto-20261202/admission/revision-1/summary.csv)

## 模型与覆盖范围

CRR 二叉树预计算 2N+1 个标的价格。终端取到期收益，各层按风险中性概率对下一层两子节点做折现，美式再与即时行权价值取最大。实现使用 double，支持含连续股息的看涨、看跌，另有欧式路径用于解析校验。零期限返回内在价值，零波动率按确定性路径求值。单份合约需要 O(N²) 次节点运算，CPU 完整树和滚动行的价值存储分别为 O(N²)、O(N)。[模型与边界](MODEL.md) · [CPU 源码](../src/crr.cpp)

auto 的性能结论仅覆盖本机通过实测的精确 (N, batch) 与有序基准组合。序号 i 从 0 起，K=100、T=1 年、r=0.04、S=90+i%21、q=0.01×(i%4)、σ=0.18+0.01×(i%5)，偶数序号看跌，奇数序号看涨，均为美式。选择器逐份核对字段与顺序，域外、未测格点、缺表或校准失效时走 CPU。其他行情的数值定价遵循模型约定，其自动选路性能待另行采样。[可执行负载定义](../include/crr_workload.hpp) · [选择器](AUTO.md)

## 内核选择与资源边界

逐层 GPU rolling 在全局内存中交替写两行。候选 A 将末 128 或 256 层合并，B 用每份合约一个 block 在共享内存中交替写两行价值，C 再把该合约的标的价格表放入共享内存。线程跨步覆盖节点，每层读写不同的行，全块参与屏障。N=1024 时 B 用 16,400 B/block，C 用 32,792 B/block。B256 和 C256 的六轮直接比较中，B 有五轮中位数较低，因此保留 B256 作为 `gpu-values256` 显式候选。[实现](../src/crr_gpu.cu) · [候选与六轮对照](../results/fusion/STUDY.md)

同设置、独立于正式计时的 Nsight Systems 轨迹中，GPU rolling 与 B256 分别发射 1,026 和 2 个 kernel，活跃时长之和分别为 41.456 和 32.680 ms。B256 的两次发射分别生成标的表、计算终端收益并完成全部反推。FP64 利用率、带宽饱和度、缓存命中率及等待原因仍缺硬件计数器证据。[匹配的时间线与计数器日志](../results/fusion/DIAGNOSTICS.md)

本机每块可用共享内存为 101,376 B。N 从 6,335 增至 6,336 时，B256 请求触发逐层 GPU 回退。在 batch=16 的边界测量中，端到端中位数从 33.040 增至 73.204 ms，显式 cudaMalloc 量由 1,622,784 增至 3,245,184 B。工作数组字节数、显式设备分配量和每块动态共享字节分别记录，进程显存峰值仍待测。[边界原始汇总](../results/repro-20261201/summary.csv) · [分配图](../results/repro-20261201/memory.png)

## 目标负载的独立验收

主机为 Ryzen 9 8940HX，WSL Ubuntu 22.04，GPU 计算能力 12.0。Release 使用 GCC 11.4、CUDA 12.9.86、CMake 3.31.6、`-O3 -DNDEBUG`，CUDA 目标为 `sm_120`。实验起止记录到交流供电、Silent 计划。正式验收采样源码为 `ccf0276`，二进制 SHA256 已归档。每种方法各启 5 个独立进程，每轮交错执行，每进程预热 2 次、记录 7 次。端到端耗时包括本次参数准备、分配、传输、定价、同步和临时资源释放。输入生成、单线程 CPU 参考价与误差核对在计时窗外。[环境与构建参数](../results/auto-20261202/admission/environment.txt) · [运行命令](../results/auto-20261202/admission/revision-1/commands.csv)

| 方法 | 实际执行 | 中位数 ms | P95 ms | 总体 CPU 加速比 | 各轮 CPU 加速比 |
| --- | --- | ---: | ---: | ---: | --- |
| 显式 CPU rolling | CPU | 198.069 | 221.391 | 1.000× | 各轮分母 |
| 显式 gpu-values256 | 融合 GPU | 34.815 | 39.343 | 5.689× | 6.441、5.545、5.652、5.688、5.319 |
| 单次 auto | 读表后选融合 GPU | 40.041 | 43.130 | 4.947× | 5.589、5.638、4.677、4.945、4.915 |
| 复用 auto | 用既有快照选融合 GPU | 36.728 | 39.506 | 5.393× | 6.313、5.501、5.676、5.270、5.385 |

P95 取最近秩。总体使用各方法 35 次耗时的中位数，逐轮比值使用同轮两组中位数。单次 auto 有 2/5 轮达到 5×，复用 auto 有 5/5 轮达到 5×。慢轮成因仍待证据。其他格点的最终验收每方法为 3 进程、15 个样本。[逐次样本](../results/auto-20261202/admission/revision-1/samples.csv) · [分轮统计](../results/auto-20261202/admission/revision-1/rounds.csv)

### 首次调用与复用

下表取相同目标格每方法 5 个进程的首次预热调用。上下文构造包含读表、解析和宿主检查，首次走 GPU 才检查当前设备。合计先在每个进程内求和，再跨进程取中位数。复用仅保留校准快照，后续每次定价仍包含其工作区的分配与释放。[启动样本与字段](../results/auto-20261202/admission/revision-1/summary.csv) · [计时代码](../bench/benchmark.cpp)

| 入口 | 上下文构造中位 ms | 首次定价中位 ms | 构造及首次调用合计中位 ms |
| --- | ---: | ---: | ---: |
| 显式 gpu-values256 | — | 264.800 | 264.800 |
| 单次 auto | — | 321.110 | 321.110 |
| 复用 auto | 3.835 | 283.235 | 287.070 |

### 性能范围及反例

首轮目标格每方法 7 次，单线程 CPU 与逐层 GPU 分别为 189.746、46.359 ms（4.09×）。融合阶段的扩展实验每方法 4 进程、28 次，CPU、逐层 GPU、融合 GPU 分别为 202.964、47.981、35.349 ms（融合版 5.742×）。后续 9 轮显式复测每方法 99 次，三者分别为 210.834、48.786、35.792 ms（融合版 5.891×，P95 58.347 ms）。每次实验用该次的 CPU 中位数作分母。[首轮统计](../results/benchmark/summary.csv) · [融合扩展实验](../results/fusion/expand/summary.csv) · [独立显式复测](../results/repro-20261201/REPORT.md)

显式矩阵显示，N=256 的 CPU 与融合 GPU 交界位于已测 batch 32–64 之间，N=1024 位于 8–16 之间。图中折线连接 2026-12-01 显式复测的六个批量。batch=1、16、256 来自粗扫，4、8 来自交界加密，每种方法各有 2 个独立进程 × 3 个样本。batch=1024 来自目标格，每种方法有 9 个进程 × 11 个样本。吞吐量取合约数除以主机端到端中位秒数，目标格分别达到每秒 4,857、20,990 和 28,610 份。两个坐标轴均为对数。自动入口需另计读表、校验与选路。[吞吐原始样本](../results/repro-20261201/samples.csv) · [加速比矩阵](../results/repro-20261201/speedup.png)

![N=1024 时单线程 CPU rolling、GPU rolling 及融合 GPU 随批量变化的实测吞吐量](../results/delivery/throughput.png)

在已安装实验报告 Python 依赖的环境中，从仓库根目录离线重绘。[报告依赖](../bench/requirements-report.txt)

```bash
python3 bench/plot_stage_throughput.py results/repro-20261201/samples.csv results/delivery/throughput.png
```

本机 35 格中，19 个 GPU 提名分别由单次与复用 auto 对照同轮 CPU。准入阶段撤销 6 个较慢提名和 1 个不确定提名，冻结后另采样本独立验收。最终 9 格选融合 GPU、3 格选逐层 GPU、23 格为 CPU 控制。35 格功能通过，12 个 GPU 选择性能通过。[准入和验收判定](../results/auto-20261202/admission/revision-1/decisions.csv) · [冻结表及指纹](../results/auto-20261202/admission/manifest.json)

同一组 V1/V2 对照在 N=256、batch=64 的 CPU / V1 单次 / V2 单次 / V2 复用中位数依次为 **0.887 / 2.997 / 3.287 / 0.878 ms**（每方法 4 个进程、28 次）。V1 选融合 GPU，V2 两个入口都选 CPU。V2 分项探针在该格测得单次读表中位数 2.401 ms，复用调用跳过读表。单次入口仍慢于直接 CPU。在目标格的同组对照中，四者依次为 **200.618 / 38.045 / 38.108 / 35.397 ms**。这一组用于跨版本比较，上面的独立验收用于判定冻结表。[同轮跨版本汇总](../results/auto-20261202/comparison/summary.csv) · [调用内分项](../results/auto-20261202/v2-probe/components.csv)

## 正确性及外部待办

冻结基线的 CPU-only CTest 3/3、CUDA 构建 CTest 4/4、Python 回归 18/18 均通过。CPU 的 325 项检查覆盖退化及非法输入、解析对照、现价和执行价弱单调等。准入与验收共 3,775 个正式样本，同 N CPU/GPU 最大绝对差 1.954e-14，满足 1e-8 的实现一致性要求。六个固定美式案例的 66 个收敛点均通过回归包络。该实验同 N 两种 GPU 路径各自最大差为 1.421e-14。数值参考从 8,192 到 16,384 步最大变化约 0.000526，16,384 到 16,385 步约 0.000306，连续时间定价误差界仍未知。[CPU 测试](../results/auto-20261202/cpu-checks.txt) · [实卡测试](../results/auto-20261202/admission/ctest.txt) · [收敛数据](../results/auto-20261202/admission/convergence.csv) · [冻结提交的托管 CPU CI](https://github.com/xiao-wwww/gpu-american-option/actions/runs/46697780388)

本机 WDDM 调试接口未能初始化，动态内存、竞争和屏障检查均未完成。硬件计数器访问返回 `ERR_NVGPUCTRPERM`。历史筛选有 125/336 行 CUDA event 大于主机时间，最大超出 1.541 ms。后续显式测量有 0/608 行、独立双主机时钟探针有 0/72 行复现，历史原因仍未知。进程显存峰值与第二种物理 GPU 架构均待外部复核。新机须以自己的 CPU 和 GPU 重新测量、校准与冻结。[动态诊断](../results/fusion/DIAGNOSTICS.md) · [事件复核](../results/repro-20261201/diagnostics/timing.md) · [外部复核流程](EXTERNAL_REVIEW.md)

交付 Demo 为独立的小规模演示。N=512、batch=256 时，首份看跌期权价格为 11.2238086735，第二份看涨期权价格为 4.4538570120，本机选择融合 GPU，全部 256 个价格与同 N CPU 的最大差约为 1.24e-14。Demo 输出每个入口的初始化、首次和预热后耗时。[最小 Demo](../demo/run.py) · [实卡运行记录](../results/delivery/demo-gpu.txt) · [仅 CPU 运行记录](../results/delivery/demo-cpu.txt)

交付分支在两个新 Release 构建目录分别通过 CPU CTest 3/3 和 CUDA CTest 4/4。GNU Make 在 WSL 挂载目录上报告过文件时间戳偏差，完整输出已保留。两套产物均已实际运行，CUDA 构建的定价指纹与冻结表一致。外部诊断和备份工具另有离线检查。[CPU 构建及测试](../results/delivery/build-cpu.txt) · [CUDA 构建及测试](../results/delivery/build-gpu.txt) · [CPU 回归与校准失效验证](../results/delivery/cpu-regressions.txt) · [外机实验计划输出](../results/delivery/external-plan.txt)

评审时可按申报书条款追溯实现、测试、实验与待办。原始 profiling 文件已在源端逐件回读，独立副本待提供授权位置并核验。[需求对应清单](REQUIREMENTS.md) · [profiling 备份核验](PROFILE_BACKUP.md)
