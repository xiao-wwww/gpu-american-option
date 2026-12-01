# 美式期权 auto 性能修正与独立验收

校准仅覆盖实测的精确 (N,batch) 和有序合约序列。序号 i 从零起，执行价 100、期限 1 年、利率 0.04，现价 90+i%21，股息率 0.01×(i%4)，波动率 0.18+0.01×(i%5)，偶数序号看跌、奇数序号看涨，均为美式。域外走 CPU rolling。本机、构建和协议指纹见[测量清单](admission/manifest.json)。

测量配置 `full`，提名数据 SHA256 `105da7be810566011986b0f77b35afe60342b9e17b09fd6ac829ce39f65aacea`。[代码版本、硬件与构建参数](admission/environment.txt) · [工具链版本](toolchain.txt)

## 修复前后的同轮完整成本

同输入按轮次交错运行四种入口，每种入口独立启动进程。下表的时延为预热后的整批中位数 / P95（ms）；V2 一次性调用每次计入读表。

| N | batch | 每方法进程 / 样本 | 直接 CPU | V1 一次性 | V2 一次性 | V2 复用 | V1 → V2 实际路径 | CPU/V2 | CPU/复用 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 256 | 64 | 4 / 28 | 0.887 / 0.922 | 2.997 / 6.361 | 3.287 / 3.962 | 0.878 / 0.926 | gpu-values256 → cpu-rolling | 0.270 | 1.010 |
| 256 | 32 | 4 / 28 | 0.432 / 0.461 | 2.323 / 2.956 | 2.820 / 3.572 | 0.420 / 0.453 | cpu-rolling → cpu-rolling | 0.153 | 1.029 |
| 1024 | 1024 | 4 / 28 | 200.618 / 206.104 | 38.045 / 41.012 | 38.108 / 39.245 | 35.397 / 36.566 | gpu-values256 → gpu-values256 | 5.264 | 5.668 |

原反例 N=256、batch=64 的 V2 选路原因为 `calibrated-cpu`。一次性调用仍慢于同轮显式 CPU。复用上下文的同轮 CPU 加速比为 1.010×。

[原始调用](comparison/samples.csv) · [逐轮统计](comparison/rounds.csv) · [二进制与校准表标识](comparison/inputs.txt)

## 提名、撤销和冻结后的独立验收

显式历史样本只用于提名。每一个 GPU 提名都用一次性和可复用 auto 与同轮单线程 CPU 重新比较。两个入口均须总体至少 1.05×，且逐轮中位数均领先。每次冻结之后另起进程验收；若撤销失败格，整张修订表使用新进程重新验收。

| 冻结版本 | 阶段 | 格点 | 功能通过 | GPU 性能通过 | GPU 撤销或未通过 N/batch |
| --- | --- | --- | --- | --- | --- |
| [revision-1](admission/revision-1/REPORT.md) | selection | 35 | 35 | 12 | 256/64 (slower), 512/32 (slower), 1024/16 (slower), 2048/8 (slower), 8192/8 (uncertain), 256/256 (slower), 512/64 (slower) |
| [revision-1](admission/revision-1/REPORT.md) | final | 35 | 35 | 12 | — |

发布表 `revision-1` 共 35 格，实际分配为 cpu-rolling 23 格、gpu-rolling 3 格、gpu-values256 9 格。下表的进程数 / 定价样本数分别取自各方法的实际输出。`cpu-control` 表示保守 CPU 路由的实测成本；当 CPU/auto 小于 1，直接 CPU 较快。

| N | batch | 实际 | 功能 | 性能 | CPU 进程/样本 | 一次性进程/样本 | 复用进程/样本 | CPU/一次性 | CPU/复用 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 256 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.006 | 0.995 |
| 256 | 16 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.077 | 1.050 |
| 256 | 32 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.137 | 1.018 |
| 256 | 64 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.238 | 0.914 |
| 256 | 256 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.546 | 0.989 |
| 512 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.016 | 1.006 |
| 512 | 16 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.225 | 1.019 |
| 512 | 32 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.372 | 0.992 |
| 512 | 64 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.539 | 1.002 |
| 512 | 256 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 1.963 | 3.630 |
| 1024 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.061 | 1.046 |
| 1024 | 4 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.202 | 0.992 |
| 1024 | 8 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.315 | 0.993 |
| 1024 | 16 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.534 | 1.000 |
| 1024 | 256 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 3.992 | 5.266 |
| 1024 | 1024 | gpu-values256 | passed | accepted | 5/35 | 5/35 | 5/35 | 4.947 | 5.393 |
| 2048 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.217 | 0.988 |
| 2048 | 4 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.520 | 1.001 |
| 2048 | 8 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.645 | 0.942 |
| 2048 | 16 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 1.694 | 2.899 |
| 2048 | 256 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 5.313 | 5.779 |
| 4096 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.518 | 1.014 |
| 4096 | 4 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.791 | 0.949 |
| 4096 | 8 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 1.437 | 1.800 |
| 4096 | 16 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 2.691 | 3.225 |
| 4096 | 64 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 4.393 | 4.649 |
| 6335 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.720 | 0.996 |
| 6335 | 16 | gpu-values256 | passed | accepted | 3/15 | 3/15 | 3/15 | 2.054 | 2.180 |
| 6336 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.718 | 0.991 |
| 6336 | 16 | gpu-rolling | passed | accepted | 3/15 | 3/15 | 3/15 | 1.228 | 1.291 |
| 8192 | 1 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.799 | 1.002 |
| 8192 | 4 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 0.928 | 1.000 |
| 8192 | 8 | cpu-rolling | passed | cpu-control | 3/15 | 3/15 | 3/15 | 1.023 | 1.099 |
| 8192 | 16 | gpu-rolling | passed | accepted | 3/15 | 3/15 | 3/15 | 1.799 | 1.997 |
| 8192 | 64 | gpu-rolling | passed | accepted | 3/15 | 3/15 | 3/15 | 3.562 | 3.565 |

### 初始化与首次调用

首次调用取每个进程的第一次预热定价，构造成本按同一进程加入首次调用后再汇总。稳态仍计入每次定价的全部工作区申请、传输、同步和释放。

| N | batch | 方法 | 进程 | 初始化中位 ms | 首次调用中位 ms | 合计中位 ms | 合计 P95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 256 | 32 | cpu-rolling | 3 | — | 0.466 | 0.466 | 0.485 |
| 256 | 32 | auto | 3 | — | 3.131 | 3.131 | 3.460 |
| 256 | 32 | auto-reuse | 3 | 2.971 | 0.433 | 3.403 | 3.946 |
| 256 | 64 | cpu-rolling | 3 | — | 0.883 | 0.883 | 1.035 |
| 256 | 64 | auto | 3 | — | 3.677 | 3.677 | 4.858 |
| 256 | 64 | auto-reuse | 3 | 3.547 | 1.088 | 4.635 | 4.943 |
| 1024 | 1024 | cpu-rolling | 5 | — | 201.584 | 201.584 | 213.889 |
| 1024 | 1024 | auto | 5 | — | 321.110 | 321.110 | 341.234 |
| 1024 | 1024 | auto-reuse | 5 | 3.835 | 283.235 | 287.070 | 303.357 |

### 目标格逐轮表现

| 入口 | 总体中位 / P95 ms | 总体 CPU 加速 | 各轮 CPU 加速 | 达到 5 倍的轮次 |
| --- | --- | --- | --- | --- |
| cpu-rolling | 198.069 / 221.391 | 1.000 | 1.000、1.000、1.000、1.000、1.000 | 0/5 |
| auto | 40.041 / 43.130 | 4.947 | 5.589、5.638、4.677、4.945、4.915 | 2/5 |
| auto-reuse | 36.728 / 39.506 | 5.393 | 6.313、5.501、5.676、5.270、5.385 | 5/5 |

[发布校准表](admission/calibration.csv) · [逐轮中位数与 P95](admission/revision-1/rounds.csv) · [过程样本](admission/revision-1/samples.csv) · [各轮遥测](admission/revision-1/telemetry.csv)

## 单次调用、初始化和复用

V2 一次性入口在域内读取当前文件并选择方法。上下文构造或显式刷新时读取并验证整张表，并发调用各持有一个完整快照。调用者发布新文件后显式刷新，或创建新的上下文。CPU 行、缺表及未测格点直接使用 CPU；GPU 行在调用线程检查当前设备。

下表由独立插桩进程给出。读表、解析、身份、路由和定价的计时区间都落在同一次调用内，每列分别汇总，分项中位数之和可能与整体中位数不同。初始化栏为每进程单次构造实测。首次调用和初始化在正式非插桩测量中另列。

| 版 | 场景 | N/batch | 入口 | 实际 | 原因 | 读 ms | 解析 ms | 身份 ms | 路由 ms | 定价 ms | 整批 ms | 初始化 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | cpu | 256/32 | auto | cpu-rolling | calibrated | 2.07238 | 0.00611 | 0.01024 | 0.00058 | 0.43924 | 2.52699 | — |
| v1 | edge | 256/64 | auto | gpu-values256 | calibrated | 2.19099 | 0.00761 | 0.00510 | 0.00115 | 1.06977 | 3.38589 | — |
| v1 | gpu | 256/256 | auto | gpu-values256 | calibrated | 2.11963 | 0.00730 | 0.00481 | 0.00120 | 1.45304 | 3.71058 | — |
| v1 | missing | 256/64 | auto | cpu-rolling | missing-calibration | 1.30690 | 0.00131 | 0.00000 | 0.00032 | 0.84601 | 2.14889 | — |
| v1 | stale | 256/256 | auto | cpu-rolling | stale-calibration | 2.85922 | 0.00206 | 0.01340 | 0.00069 | 3.51839 | 6.39144 | — |
| v1 | unmeasured | 255/3 | auto | cpu-rolling | unmeasured-shape | 2.17922 | 0.00670 | 0.01071 | 0.00100 | 0.04417 | 2.24271 | — |
| v2 | accepted-gpu | 512/256 | auto | gpu-values256 | calibrated | 2.53190 | 0.00383 | 0.00173 | 0.00206 | 5.47016 | 7.92950 | — |
| v2 | accepted-gpu | 512/256 | auto-reuse | gpu-values256 | calibrated | 0.00000 | 0.00000 | 0.00110 | 0.00185 | 5.25071 | 5.25446 | 2.88899 |
| v2 | cpu | 256/32 | auto | cpu-rolling | calibrated-cpu | 2.44412 | 0.00328 | 0.00031 | 0.00039 | 0.42951 | 2.96297 | — |
| v2 | cpu | 256/32 | auto-reuse | cpu-rolling | calibrated-cpu | 0.00000 | 0.00000 | 0.00000 | 0.00026 | 0.43791 | 0.43831 | 2.31040 |
| v2 | edge | 256/64 | auto | cpu-rolling | calibrated-cpu | 2.40060 | 0.00334 | 0.00030 | 0.00056 | 0.84071 | 3.24620 | — |
| v2 | edge | 256/64 | auto-reuse | cpu-rolling | calibrated-cpu | 0.00000 | 0.00000 | 0.00000 | 0.00047 | 0.88843 | 0.88905 | 2.26430 |
| v2 | gpu | 256/256 | auto | cpu-rolling | calibrated-cpu | 2.85410 | 0.00359 | 0.00030 | 0.00174 | 3.47536 | 6.27587 | — |
| v2 | gpu | 256/256 | auto-reuse | cpu-rolling | calibrated-cpu | 0.00000 | 0.00000 | 0.00000 | 0.00174 | 3.64949 | 3.65171 | 2.76215 |
| v2 | missing | 256/64 | auto | cpu-rolling | missing-calibration | 1.32982 | 0.00000 | 0.00000 | 0.00040 | 0.83924 | 2.15500 | — |
| v2 | missing | 256/64 | auto-reuse | cpu-rolling | missing-calibration | 0.00000 | 0.00000 | 0.00000 | 0.00042 | 0.88169 | 0.88238 | 1.11716 |
| v2 | stale | 256/256 | auto | cpu-rolling | stale-calibration | 2.73079 | 0.00342 | 0.00004 | 0.00154 | 3.43227 | 6.18178 | — |
| v2 | stale | 256/256 | auto-reuse | cpu-rolling | stale-calibration | 0.00000 | 0.00000 | 0.00000 | 0.00158 | 3.58978 | 3.59174 | 2.64123 |
| v2 | unmeasured | 255/3 | auto | cpu-rolling | unmeasured-shape | 2.21748 | 0.00319 | 0.00029 | 0.00009 | 0.04091 | 2.26225 | — |
| v2 | unmeasured | 255/3 | auto-reuse | cpu-rolling | unmeasured-shape | 0.00000 | 0.00000 | 0.00000 | 0.00006 | 0.03929 | 0.03944 | 2.72115 |

各分项的 P95、样本数及初始化内部读表/解析/身份开销见原始诊断。[V1](v1-probe/components.csv) · [V2](v2-probe/components.csv)

## 数值与环境覆盖

CUDA 构建 CTest 共 4 项，失败 0 项。固定案例收敛检查共 66 行，通过 66 行。同 N CPU/GPU 最大绝对差为 1.421e-14。与归档 16384 步数值参考的偏差最大占对应案例回归包络的 77.0%；回归包络允许奇偶层波动。对现价、执行价的单调性在其他参数固定时检查。[测试日志](admission/ctest.txt) · [收敛与参考稳定性](admission/convergence.csv)

第二类 GPU 架构、WDDM 调试接口上的 Compute Sanitizer、可靠的进程显存峰值和 profiling 文件独立备份仍为外部待办。本轮沿用已记录的环境限制。供电模式在阶段起止采集，各轮设备遥测独立存档，慢轮的具体成因尚未确定。[上一轮环境记录](../repro-20261201/diagnostics/limits.md)

独立 CPU-only 构建通过 3 项 CTest，Python 策略与报告回归通过 18 项。[CPU 检查](cpu-checks.txt) · [CPU 收敛](cpu-convergence.csv)

隔离构建回归逐项修改文档、策略、负载、定时协议和选择器源码，验证旧表的实际选路原因。[版本失效检查](identity-check.txt)

完整入口的 quick 配置另在新目录运行。[集成检查日志](quick-integration.txt) · [quick 报告及原始数据](quick/REPORT.md)
