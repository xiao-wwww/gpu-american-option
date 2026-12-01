# GPU 美式期权项目交接

更新于 2026-12-01。已完成环境核验、模型、双精度 CPU/GPU 实现、正确性测试、首轮性能矩阵和实机 profiling。阶段验收见 [ROADMAP](ROADMAP.md)。

## 在本机继续工作

- 仓库为 `xiao-wwww/gpu-american-option`，默认分支为 `main`。Windows 工作副本的 origin 使用 SSH，本机实测可通过既有代理连接 GitHub 的 SSH 443 端口。认证、代理和主机配置留在本机。
- PowerShell 沙箱直接访问 WSL 返回过 `Wsl/E_ACCESSDENIED`。通过执行权限机制重新调用后，Ubuntu-22.04 实际运行、编译和访问 GPU 均成功。
- WSL 为 Ubuntu 22.04.5、GCC 11.4.0。RTX 5060 Laptop GPU 有 8151 MiB 显存，驱动 621.14，计算能力 12.0。私有 CUDA Toolkit 来自 12.9.1 发布包，nvcc 为 12.9.86，CMake 为 3.31.6，正式 profiler 为 Nsight Systems 2026.5.2。Windows 上的 MSVC 19.44 也通过 CPU 测试。[版本、来源和烟测](../results/environment/toolchain.md)
- 在 WSL 项目根目录按 [README](../README.md) 构建。工具链位于被忽略的 `.local/toolchain/`。首轮从 DrvFS 新目录构建时 GNU Make 报告亚秒级文件时钟偏差；完整编译和两项 CTest 均成功。也可把 CMake 二进制目录设在 WSL Linux 文件系统。

## 代码和正确性

`include/crr.hpp` 提供输入结构及 CPU 的 `full` 和 `rolling`。GPU 接口在 `include/crr_gpu.hpp`，整批调用返回根价格、设备事件时间以及设备数组字节数。每层节点并行，每个合约的节点连续存储，GPU 滚动版在两行间交替写入。[模型和边界](MODEL.md)

CPU 检查覆盖独立路径枚举、欧式 Black–Scholes 收敛、美式提前行权、含息看涨和看跌、负利率、退化与非法输入。CPU 完整树和滚动版的最大差为 0。N=1024 的欧式平值样例相对解析解仍有约 0.001898 的树离散误差。GPU 正确性测试逐合约比较同 N 的 CPU 完整树，性能实验逐合约比较 CPU 滚动版。[验证输出](../results/validation/)

## 已归档的实验

首轮计时使用代码提交 `7e562b5d6a76573816b6a9eee077f1df3679cbd5`，每组预热 2 次、测量 7 次。下面是滚动版整批端到端的中位数。

| N | batch | 单线程 CPU (ms) | GPU (ms) | CPU 耗时 / GPU 耗时 |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 0.0121 | 3.549 | 0.0034× |
| 256 | 64 | 0.773 | 3.678 | 0.21× |
| 1024 | 64 | 11.880 | 11.661 | 1.02× |
| 1024 | 1024 | 189.746 | 46.359 | 4.09× |

目标负载的 GPU 滚动版吞吐为 22,088 份/秒，显式设备分配 33,628,160 字节，全矩阵最大绝对误差为 1.60e-14。N=1024、batch=64 时，完整树和滚动版 GPU 工作数组分别为 270,271,488 和 2,098,688 字节。大批量的完整 GPU 树仅节点就需要约 4.0 GiB，此项未纳入首轮。完整 CSV 包含两种 CPU 实现、两种 GPU 实现以及 P95。[原始样本](../results/benchmark/samples.csv) · [汇总](../results/benchmark/summary.csv) · [计时细则](BENCHMARK.md)

在 N=1024、batch=64 的实机跟踪中，1026 次 kernel 活跃时长合计 3.161 ms，首尾跨度 13.209 ms，间隔占 76.1%。batch=1024 时活跃时长升至 40.481 ms，占 45.084 ms 首尾跨度的 89.8%。大批量下，进一步提速需关注反推 kernel 本身。二维网格候选在该负载未缩短端到端中位数，其源码补丁和失败对照已保留。[profiling 报告与校验值](../results/profile/README.md) · [线程映射对照](../results/variant/README.md)

## 接续点

超过 5 倍的长期目标仍待达成。下一轮可围绕实测的逐层启动间隔与批量扩展设计实验，以同一机器、参数、双精度和单线程 CPU 滚动版作为基线。共享内存、CUDA Graphs/Streams 及复杂调度按后续范围决策推进。新实验应使用独立结果目录并记录源码提交。原始 Nsight 报告和 SQLite 单独保存在本机 `.local/profiles/`；仓库包含其标识、SHA256、采集命令及小型统计。
