# GPU 美式期权复现实验

配置 `full`，显式测量提交 `994600a563a3eb8c82350481043a760b9d55e14a`。设备、驱动与显存为 NVIDIA GeForce RTX 5060 Laptop GPU, 621.14, 8151 MiB。可执行文件 SHA256 为 `557c83f85e6fa5859e7251bd0b439f7e7c2ee4234dc2fa46b916aa5959ae5ce6`。[测量环境和编译参数](environment.txt) · [绘图环境](plot-environment.txt)

目标负载每次定价含分配、参数准备、传输、同步和临时工作区释放。表中加速比取同轮单线程 CPU rolling 与相同输入 GPU 的主机端到端耗时中位数之比。

## 目标负载

N=1024，batch=1024，各轮采用独立进程、交错顺序。各组样本均经同 N 双精度 CPU 参考复核。

| 方法 | 样本 | 中位 ms | P95 ms | 最小–最大 ms | 份/s | CPU 加速 | 最大绝对差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cpu-rolling | 99 | 210.834 | 218.254 | 196.149–222.032 | 4,857 | 1.000× | 0 |
| gpu-rolling | 99 | 48.786 | 70.558 | 45.721–74.406 | 20,990 | 4.322× | 1.6e-14 |
| gpu-values256 | 99 | 35.792 | 58.347 | 34.152–59.063 | 28,610 | 5.891× | 1.6e-14 |

![独立进程目标负载时延](target-latency.png)

P95 采用最近秩法，曲线阴影为每轮实测最小值至 P95。[各轮中位数、P95、样本数](rounds.csv) · [全部汇总](summary.csv) · [未经剔除的逐次测量](samples.csv)

## CPU/GPU 交界与覆盖范围

热力图各格取 CPU 与该格较快的实测 GPU 路径之比。融合请求触发回退时，该格采用显式 GPU rolling 耗时。颜色分界为 1，灰格未测。交界区间仅由相邻的已测 batch 框定。接近 1（比值 0.95–1.05）或各轮胜负不稳定的格点另列。独立校准采用更保守的规则：GPU 在所有轮中均快于 CPU 且总体至少快 5%，才在该精确格点启用最快的合格 GPU 方法。运行时回退的候选不参加择优。

![CPU/GPU 实测加速矩阵](speedup.png)

| N | 实测 batch | CPU/GPU 中位数交界 | 样本不足、近似平手或跨轮不一致 |
| ---: | --- | --- | --- |
| 256 | 1, 16, 32, 64, 256 | 32–64 (CPU→GPU) | — |
| 512 | 1, 16, 32, 64, 256 | 16–32 (CPU→GPU) | — |
| 1024 | 1, 4, 8, 16, 256, 1024 | 8–16 (CPU→GPU) | — |
| 2048 | 1, 4, 8, 16, 256 | 4–8 (CPU→GPU) | — |
| 4096 | 1, 4, 8, 16, 64 | 4–8 (CPU→GPU) | — |
| 6335 | 1, 16 | 1–16 (CPU→GPU) | — |
| 6336 | 1, 16 | 1–16 (CPU→GPU) | — |
| 8192 | 1, 4, 8, 16, 64 | 4–8 (CPU→GPU) | — |

## 共享内存边界和分配

![显式数组与分配](memory.png)

CPU 工作数组一次覆盖一份合约。GPU cudaMalloc 总量包括合约参数和全局数组，每块动态共享内存另记。上下文、驱动和分配器还会占用显存，进程显存峰值单列为未测量。

| N | batch | 请求 | 实际 | 中位 ms | fallback | 共享 B/block | 工作数组 B | cudaMalloc B |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 6335 | 1 | cpu-rolling | cpu-rolling | 7.571 | 0 | 0 | 152056 | 0 |
| 6335 | 1 | gpu-rolling | gpu-rolling | 63.653 | 0 | 0 | 202744 | 202792 |
| 6335 | 1 | gpu-values256 | gpu-values256 | 32.656 | 0 | 101376 | 101376 | 101424 |
| 6335 | 16 | cpu-rolling | cpu-rolling | 122.057 | 0 | 0 | 152056 | 0 |
| 6335 | 16 | gpu-rolling | gpu-rolling | 77.643 | 0 | 0 | 3243904 | 3244672 |
| 6335 | 16 | gpu-values256 | gpu-values256 | 33.040 | 0 | 101376 | 1622016 | 1622784 |
| 6336 | 1 | cpu-rolling | cpu-rolling | 7.345 | 0 | 0 | 152080 | 0 |
| 6336 | 1 | gpu-rolling | gpu-rolling | 60.211 | 0 | 0 | 202776 | 202824 |
| 6336 | 1 | gpu-values256 | gpu-rolling | 62.198 | 1 | 0 | 202776 | 202824 |
| 6336 | 16 | cpu-rolling | cpu-rolling | 120.103 | 0 | 0 | 152080 | 0 |
| 6336 | 16 | gpu-rolling | gpu-rolling | 77.859 | 0 | 0 | 3244416 | 3245184 |
| 6336 | 16 | gpu-values256 | gpu-rolling | 73.204 | 1 | 0 | 3244416 | 3245184 |

在本机，共享内存容量允许 `gpu-values256` 融合到 N=6335。下表在同一 batch 对比 N=6335 和 N=6336 的中位数（后者除以前者）。

| batch | cpu-rolling 比值 | gpu-rolling 比值 | gpu-values256 请求比值 |
| ---: | ---: | ---: | ---: |
| 1 | 0.970× | 0.946× | 1.905× |
| 16 | 0.984× | 1.003× | 2.216× |

跨界时只增加一步，融合请求由单块内全部反推切换到逐层发射和全局行缓冲。CPU 与显式 GPU rolling 的两侧比值可用来观察同时段波动。如需扩大共享路径覆盖，可另外评测分段反推，使每段所需共享行落在设备容量内。本轮只测现有路径。

完整树的三角节点、股价表及合约参数在运行前估算。只运行 (256,1) 对照，其他规模的内存预算与跳过原因逐格存档。[完整树计划](full-tree-plan.csv)

## 计时边界与供电

主机使用 steady_clock 包住完整定价调用。CUDA 事件覆盖设备阶段，定价调用返回前等待结束事件并取回输出。按同一原始行比较两种计时，不以两个中位数之差代替单次异常。

| 数据集 | GPU 行 | event > e2e | 最大超出 ms |
| --- | ---: | ---: | ---: |
| 本轮显式矩阵 | 608 | 0 | 0.000 |
| 本轮自动验证 | 60 | 0 | 0.000 |
| 上轮筛选 | 336 | 125 | 1.541 |

全部原始行保留。事件与主机计时差值本身无法识别成因。

[计时源与独立复核](diagnostics/timing.md)

采集窗口位于独立进程之前和结束后。快照覆盖空闲及过渡状态；计算进程统计仅代表驱动可见进程。

- temperature.gpu：60.6–72.9 °C
- clocks.current.sm：180–2790 MHz
- clocks.current.memory：405–12001 MHz
- power.draw：6.62–51.58 W
- utilization.gpu：0–98 %
- visible_compute_processes：0–0 个可见计算进程

阶段开始供电及计划 `Online / 电源方案 GUID: 64a64f24-65b9-4b56-befd-5ec1eaced9b3  (Silent)`，阶段结束 `Online / 电源方案 GUID: 64a64f24-65b9-4b56-befd-5ec1eaced9b3  (Silent)`。[逐次遥测](telemetry.csv) · [环境与编译参数](environment.txt) · [实际命令](commands.csv)

## 美式离散收敛与实现一致性

6 组参数，共 66 行。高步数价格是数值参考。同 N CPU/GPU 比较用于验证不同实现，改变 N 后与数值参考的差异用于观察树离散误差。

| 指标 | 最大绝对值 |
| --- | ---: |
| abs_gpu_rolling_minus_cpu_same_n | 1.421085e-14 |
| abs_gpu_values256_minus_cpu_same_n | 1.421085e-14 |
| reference_double_abs_change | 0.0005258607 |
| reference_parity_abs_change | 0.0003063243 |
| N=63 与高步数参考的差 | 0.03909322 |
| N=4096 与高步数参考的差 | 0.0009308218 |

[逐合约参数、参考稳定性与价格](convergence.csv)

## 自动选择复核

| 场景 | N | batch | 请求 | 实际 | 选择原因 | 样本 | 中位 ms | P95 ms |
| --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |
| auto-validation | 1024 | 1024 | cpu-rolling | cpu-rolling | explicit | 15 | 197.7538 | 202.1575 |
| auto-validation | 1024 | 1024 | gpu-values256 | gpu-values256 | explicit | 15 | 35.7302 | 36.3647 |
| auto-validation | 1024 | 1024 | auto | gpu-values256 | calibrated | 15 | 37.7142 | 38.7801 |
| auto-validation | 256 | 64 | cpu-rolling | cpu-rolling | explicit | 15 | 0.8814 | 0.9755 |
| auto-validation | 256 | 64 | gpu-values256 | gpu-values256 | explicit | 15 | 0.8947 | 1.2494 |
| auto-validation | 256 | 64 | auto | gpu-values256 | calibrated | 15 | 3.0336 | 3.6435 |
| auto-missing | 256 | 1 | auto | cpu-rolling | missing-calibration | 2 | 0.7978 | 0.7981 |
| auto-outside | 255 | 3 | auto | cpu-rolling | unmeasured-shape | 2 | 1.9817 | 1.9900 |

计入每次选择的端到端开销。各方法在独立进程测量，总体中位数的差同时包含进程之间波动。[auto 与同轮对照](auto-samples.csv)

- N=1024、batch=1024 选用 gpu-values256，同轮 CPU/auto 为 5.243×。auto 中位数减显式 gpu-values256 中位数为 +1.9839 ms。
- N=256、batch=64 选用 gpu-values256，同轮 CPU/auto 为 0.291×。auto 中位数减显式 gpu-values256 中位数为 +2.1389 ms。

## 执行清单

| 项目 | 状态 | 记录 |
| --- | --- | --- |
| explicit matrix | passed | 35 measured shapes |
| full-tree safety | passed | (256,1) measured. Other estimates and decisions in full-tree-plan.csv |
| calibration | passed | 35 exact measured cells |
| CTest | passed | ctest --test-dir build-study -V |
| convergence | passed | convergence.csv |
| auto | passed | auto-samples.csv |
| timing probe | passed | 72 independent diagnostic samples; historical cause unresolved |
| memcheck | limited | WDDM debugger interface unavailable; 未完成 |
| racecheck | limited | tool or shared debugger interface unavailable |
| synccheck | limited | tool or shared debugger interface unavailable |
| second GPU architecture | external | only current device measured; independent recalibration required |
| process VRAM peak | limited | instantaneous snapshots cannot establish a process peak |
| 非小规模完整树 | 跳过 | [内存估算和各配置决策](full-tree-plan.csv) |
| 进程显存峰值 | 未测量 | 驱动快照按设备汇总，无法可靠重建单进程峰值 |
| Sanitizer、第二 GPU 环境与其他限制 | 见实测状态 | [诊断说明](diagnostics/limits.md) |
| 大型报告位置、字节数、校验值与备份状态 | 已登记 | [原始文件清单](diagnostics/profile-archive.csv) |

[校准表](calibration.csv) · [测量会话标识](session.json)
