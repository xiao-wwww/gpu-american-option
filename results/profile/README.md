# CUDA 逐层反推时间线

2026-12-01 在 WSL Ubuntu 22.04、RTX 5060 Laptop GPU 上用 Nsight Systems 2026.5.2 单独采集。程序来自提交 `7e562b5`，运行 `gpu-rolling 1024 64 1 1`，整批 64 个合约共用 1024 步。以下数据对应预热后的单批；预热行与实测行可分别在 [kernel 统计](gpu-rolling-n1024-b64-20261201T134209Z/kernels.csv) 中查看。

| 实测指标 | 值 |
| --- | ---: |
| 整批端到端时间 | 14.721 ms |
| 设备事件间隔 | 13.187 ms |
| Nsight 首次 kernel 开始至末次 kernel 结束 | 13.209 ms |
| 1026 次 kernel 活跃耗时之和 | 3.161 ms |
| 其中 1024 次逐层反推 | 3.134 ms |
| 其余 2 次（标的表、终端收益） | 0.028 ms |
| 最大 CPU/GPU 绝对差 | 8.88e-15 |

1026 次 kernel 在同一 stream 顺序执行。kernel 之间的间隔合计 10.047 ms，占首尾跨度的 76.1%。每次逐层反推平均执行 3.06 微秒。将这批 kernel 的 correlationId 与 CPU 端 runtime 活动匹配，得到 1026 次启动调用，调用耗时累计 8.317 ms，首次调用开始至末次返回为 8.648 ms。启动与设备计算存在重叠。此工作负载的主要时间开销集中在大量短 kernel 的逐层提交与执行间隔；本次跟踪无法进一步拆分驱动排队和操作系统调度。无 profiler 的同配置七次测量端到端中位数为 11.661 ms。[同机 benchmark](../benchmark/summary.csv)

运行以下 SQL 可在导出的 SQLite 中复核主机时间（纳秒）。前 1026 次启动属于预热。

```sql
WITH measured AS (
    SELECT correlationId FROM CUPTI_ACTIVITY_KIND_KERNEL
    ORDER BY start LIMIT 1026 OFFSET 1026
)
SELECT count(*), sum(end - start), max(end) - min(start)
FROM CUPTI_ACTIVITY_KIND_RUNTIME JOIN measured USING (correlationId);
```

## 1024 合约目标负载

第二次采集采用同一可执行文件和步数，将批量提高到 1024，同样预热一次并观测一批。端到端耗时为 48.163 ms，CUDA 事件间隔为 45.113 ms。Nsight 首末 kernel 跨度为 45.084 ms，1026 次 kernel 活跃耗时之和为 40.481 ms，占跨度的 89.8%，间隔合计 4.603 ms。逐层反推累计 40.054 ms，占活跃耗时的 98.9%。这次代表性负载下，单批耗时主要花在设备执行反推。该时间线只定位到 kernel 层级，区分内存访问、整数索引与双精度运算开销还需要设备计数器。[执行日志](gpu-rolling-n1024-b1024-20261201T134512Z/capture.log) · [kernel 统计](gpu-rolling-n1024-b1024-20261201T134512Z/kernels.csv)

单独进行的无 profiler 实验中，CPU 滚动版与 GPU 滚动版的七次端到端耗时中位数分别为 189.746 ms 和 46.359 ms，对应 4.09 倍吞吐。按此 CPU 基线，5 倍需要 GPU 端到端耗时低于 37.950 ms。本次采集的反推 kernel 累计用时已超过该数值。[benchmark 统计](../benchmark/summary.csv)

## 复测与原始文件

从 NVIDIA Ubuntu 22.04 x86_64 仓库下载 `nsight-systems-2026.5.2_2026.5.2.323-1_amd64.deb`。文件 SHA-256 为 `ff51b505d19de5f5dcdbebb6e6203894e8355c47466385c6967b3e3feafdb678`，与官方 `Packages.gz` 中记录一致。使用 `dpkg-deb --extract` 解包到项目的 `.local/toolchain/nsight-2026`。程序运行时仅跟踪 CUDA，关闭 CPU 抽样与上下文切换跟踪。[NVIDIA 软件源](https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/) · [Nsight Systems CLI](https://docs.nvidia.com/nsight-systems/UserGuide/)

```bash
NSYS=.local/toolchain/nsight-2026/opt/nvidia/nsight-systems/2026.5.2/bin/nsys \
    bash bench/profile.sh build-gpu/crr_bench
NSYS=.local/toolchain/nsight-2026/opt/nvidia/nsight-systems/2026.5.2/bin/nsys \
    bash bench/profile.sh build-gpu/crr_bench 1024
sha256sum -c results/profile/gpu-rolling-n1024-b64-20261201T134209Z/SHA256SUMS
sha256sum -c results/profile/gpu-rolling-n1024-b1024-20261201T134512Z/SHA256SUMS
```

原始 `report.nsys-rep`、`report.sqlite` 和终端日志 `capture.log` 留存在执行机器的项目子目录 `.local/profiles/gpu-rolling-n1024-b64-20261201T134209Z/`。从该目录按文件名读取或复制，下载仓库后可用上述命令重新采集。公开日志已移除终端进度动画和本机账户路径。[执行日志](gpu-rolling-n1024-b64-20261201T134209Z/capture.log) · [原始报告 SHA-256](gpu-rolling-n1024-b64-20261201T134209Z/SHA256SUMS)

1024 合约的同名原始文件保存在 `.local/profiles/gpu-rolling-n1024-b1024-20261201T134512Z/`。[目标负载原始报告 SHA-256](gpu-rolling-n1024-b1024-20261201T134512Z/SHA256SUMS)

首次单核试采用较早的 2025.3.2.474 运行 `nsys profile --sample=none --cpuctxsw=none --trace=cuda -o .local/profiles/smoke/report ./build/smoke/cuda_smoke`。报告记录了 runtime 调用，缺少 kernel 时长。诊断显示驱动 CUDA 13.5 超出该版 profiler 的支持范围。该次原始报告位于 `.local/profiles/smoke/report.nsys-rep`，SHA-256 为 `c7aabf91a2b2122a47e8c5616863143aab7f516b0fb7c2ccf7a8174854074068`。[原始诊断](smoke-diagnostics.txt)
