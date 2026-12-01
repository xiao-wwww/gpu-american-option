# GPU 美式期权复现实验

配置 `quick`，显式测量提交 `24eb836f12336f3ba8205753882aed7d4eebbcde`。设备、驱动与显存为 NVIDIA GeForce RTX 5060 Laptop GPU, 621.14, 8151 MiB。可执行文件 SHA256 为 `53fbe3eac16e4b1fcd2836cf3fcd29f16ca28e34d713256c38d2a43582c8ee3d`。[测量环境和编译参数](environment.txt) · [绘图环境](plot-environment.txt)

目标负载每次定价含分配、参数准备、传输、同步和临时工作区释放。表中加速比取同轮单线程 CPU rolling 与相同输入 GPU 的主机端到端耗时中位数之比。

## 目标负载

N=1024，batch=1024，各轮采用独立进程、交错顺序。各组样本均经同 N 双精度 CPU 参考复核。

| 方法 | 样本 | 中位 ms | P95 ms | 最小–最大 ms | 份/s | CPU 加速 | 最大绝对差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cpu-rolling | 4 | 199.968 | 200.886 | 198.425–200.886 | 5,121 | 1.000× | 0 |
| gpu-rolling | 4 | 69.919 | 70.358 | 69.410–70.358 | 14,646 | 2.860× | 1.6e-14 |
| gpu-values256 | 4 | 58.948 | 61.147 | 57.169–61.147 | 17,371 | 3.392× | 1.6e-14 |

![独立进程目标负载时延](target-latency.png)

P95 采用最近秩法，曲线阴影为每轮实测最小值至 P95。[各轮中位数、P95、样本数](rounds.csv) · [全部汇总](summary.csv) · [未经剔除的逐次测量](samples.csv)

## CPU/GPU 交界与覆盖范围

热力图各格取 CPU 与该格较快的实测 GPU 路径之比。融合请求触发回退时，该格采用显式 GPU rolling 耗时。颜色分界为 1，灰格未测。交界区间仅由相邻的已测 batch 框定。接近 1（比值 0.95–1.05）或各轮胜负不稳定的格点另列。显式提名采用以下规则：GPU 在所有轮中均快于 CPU 且总体至少快 5%，才将该格点较快的 GPU 方法送入准入实验。运行时回退的候选不参加择优。

![CPU/GPU 实测加速矩阵](speedup.png)

| N | 实测 batch | CPU/GPU 中位数交界 | 样本不足、近似平手或跨轮不一致 |
| ---: | --- | --- | --- |
| 256 | 1, 64 | 实测范围均为 CPU 较快，未观测交界 | 1, 64 |
| 1024 | 1, 64, 1024 | 1–64 (CPU→GPU) | 1, 64 |

## 共享内存边界和分配

![显式数组与分配](memory.png)

CPU 工作数组一次覆盖一份合约。GPU cudaMalloc 总量包括合约参数和全局数组，每块动态共享内存另记。上下文、驱动和分配器还会占用显存，进程显存峰值单列为未测量。

| N | batch | 请求 | 实际 | 中位 ms | fallback | 共享 B/block | 工作数组 B | cudaMalloc B |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| — | — | quick 未测边界 | — | — | — | — | — | — |

完整树的三角节点、股价表及合约参数在运行前估算。只运行 (256,1) 对照，其他规模的内存预算与跳过原因逐格存档。[完整树计划](full-tree-plan.csv)

## 计时边界与供电

主机使用 steady_clock 包住完整定价调用。CUDA 事件覆盖设备阶段，定价调用返回前等待结束事件并取回输出。按同一原始行比较两种计时，不以两个中位数之差代替单次异常。

| 数据集 | GPU 行 | event > e2e | 最大超出 ms |
| --- | ---: | ---: | ---: |
| 本轮显式矩阵 | 26 | 0 | 0.000 |
| 本轮自动验证 | 45 | 0 | 0.000 |
| 上轮筛选 | 336 | 125 | 1.541 |

全部原始行保留。事件与主机计时差值本身无法识别成因。

[计时源与独立复核](diagnostics/timing.md)

采集窗口位于独立进程之前和结束后。快照覆盖空闲及过渡状态；计算进程统计仅代表驱动可见进程。

- temperature.gpu：64–71 °C
- clocks.current.sm：187–2677 MHz
- clocks.current.memory：405–12001 MHz
- power.draw：7.59–42.88 W
- utilization.gpu：0–90 %
- visible_compute_processes：0–0 个可见计算进程

阶段开始供电及计划 `Online / 电源方案 GUID: 64a64f24-65b9-4b56-befd-5ec1eaced9b3  (Silent)`，阶段结束 `Online / 电源方案 GUID: 64a64f24-65b9-4b56-befd-5ec1eaced9b3  (Silent)`。[逐次遥测](telemetry.csv) · [环境与编译参数](environment.txt) · [实际命令](commands.csv)

## 美式离散收敛与实现一致性

6 组参数，共 24 行。高步数价格是数值参考。同 N CPU/GPU 比较用于验证不同实现，改变 N 后与数值参考的差异用于观察树离散误差。

| 指标 | 最大绝对值 |
| --- | ---: |
| abs_gpu_rolling_minus_cpu_same_n | 1.065814e-14 |
| abs_gpu_values256_minus_cpu_same_n | 1.065814e-14 |
| reference_double_abs_change | 0.004590877 |
| reference_parity_abs_change | 0.001717989 |
| N=63 与高步数参考的差 | 0.03818875 |
| N=128 与高步数参考的差 | 0.01936573 |

[逐合约参数、参考稳定性与价格](convergence.csv)

## 自动选择复核

| 场景 | N | batch | 请求 | 实际 | 选择原因 | 样本 | 中位 ms | P95 ms |
| --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |
| auto-validation | 1024 | 1024 | cpu-rolling | cpu-rolling | explicit | 15 | 215.0798 | 234.5757 |
| auto-validation | 1024 | 1024 | gpu-values256 | gpu-values256 | explicit | 15 | 35.3410 | 36.8720 |
| auto-validation | 1024 | 1024 | auto | gpu-values256 | calibrated | 15 | 37.5735 | 41.9506 |
| auto-validation | 256 | 64 | cpu-rolling | cpu-rolling | explicit | 15 | 0.8849 | 0.9450 |
| auto-validation | 256 | 64 | gpu-values256 | gpu-values256 | explicit | 15 | 0.8416 | 1.0824 |
| auto-validation | 256 | 64 | auto | cpu-rolling | calibrated-cpu | 15 | 2.5023 | 3.0150 |
| auto-missing | 256 | 1 | auto | cpu-rolling | missing-calibration | 2 | 0.5370 | 0.5469 |
| auto-outside | 255 | 3 | auto | cpu-rolling | unmeasured-shape | 2 | 1.6163 | 1.7957 |

计入每次选择的端到端开销。各方法在独立进程测量，总体中位数的差同时包含进程之间波动。[auto 与同轮对照](auto-samples.csv)

- N=1024、batch=1024 选用 gpu-values256，同轮 CPU/auto 为 5.724×。auto 中位数减显式 gpu-values256 中位数为 +2.2325 ms。
- N=256、batch=64 选用 cpu-rolling，同轮 CPU/auto 为 0.354×。auto 中位数减显式 cpu-rolling 中位数为 +1.6175 ms。

## 执行清单

| 项目 | 状态 | 记录 |
| --- | --- | --- |
| explicit matrix | passed | 5 measured shapes |
| full-tree safety | passed | (256,1) measured. Other estimates and decisions in full-tree-plan.csv |
| nomination | passed | 5 explicit cells for independent admission |
| CTest | passed | ctest --test-dir build-auto-v2 -V |
| convergence | passed | convergence.csv |
| auto | passed | auto-samples.csv |
| timing probe | passed | 18 independent diagnostic samples; historical cause unresolved |
| memcheck | skipped | quick profile |
| racecheck | skipped | quick profile |
| synccheck | skipped | quick profile |
| second GPU architecture | external | only current device measured; independent recalibration required |
| process VRAM peak | limited | instantaneous snapshots cannot establish a process peak |
| 非小规模完整树 | 跳过 | [内存估算和各配置决策](full-tree-plan.csv) |
| 进程显存峰值 | 未测量 | 驱动快照按设备汇总，无法可靠重建单进程峰值 |
| Sanitizer、第二 GPU 环境与其他限制 | 见实测状态 | [诊断说明](diagnostics/limits.md) |
| 大型报告位置、字节数、校验值与备份状态 | 已登记 | [原始文件清单](diagnostics/profile-archive.csv) |

V2 校准表已通过完整 auto 与复用 auto 的独立复核。[逐格准入和冻结后的验收](admission/revision-1/REPORT.md)

[校准表](calibration.csv) · [测量会话标识](session.json)
