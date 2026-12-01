# GPU 美式期权项目交接

阶段送审分支为 `delivery/single-gpu-baseline`，单卡定价与性能基线固定为 `f1aae4f8ab5d1343bcc1c2941bbe26490fd79ef1`（标签 `baseline/single-gpu-20261202`）。接续时先对照[申报书条款](REQUIREMENTS.md)和[合并说明](MERGE_REVIEW.md)。本机可实跑[最小 Demo](../demo/README.md)；取得另一架构后按[外部复核](EXTERNAL_REVIEW.md)重测该机 CPU、重新校准并独立验收。18 个原始 profiling 文件的源端回读和副本状态见[备份记录](PROFILE_BACKUP.md)。新 kernel 实验应另开任务。

更新于 2026-12-02。基线分支 `study/auto-admission` 从 `study/calibrated-pricing` 的 `949365d` 延续。V2 选择器、功能测试和正式验收对应 `ccf0276`。同轮 V1/V2 对照使用旧分支已核对 SHA256 的发布二进制。报告重绘和插桩诊断与正式性能验收分开执行。[当前归档](../results/auto-20261202/REPORT.md) · [阶段状态](ROADMAP.md)

## 复现本机 auto 验收

使用 [Auto V2 复测说明](AUTO.md) 在新目录运行。当前发布表在 [admission/calibration.csv](../results/auto-20261202/admission/calibration.csv)，其来源、冻结时间与各次独立验收在 [manifest.json](../results/auto-20261202/admission/manifest.json)。只将通过准入与独立复核的 GPU 格点用于性能对外结论。CPU 控制格另列，尤其要检查读表开销是否超过该批次的定价耗时。

本机 19 个原 GPU 提名中保留 12 个（9 个全程融合、3 个逐层 rolling）。冻结表独立验证的 35 个格点均通过功能测试。N=256、batch=64 在单次和复用两入口都路由到 CPU；显式 CPU 与复用时延在前后对照中接近，单次仍受读表开销影响。N=batch=1024 的五轮最终验收中，单次与复用总体分别为 4.947×、5.393×。两者使用相同的每次调用独立定价工作区。[逐格结果和原始样本](../results/auto-20261202/admission/revision-1/REPORT.md)

测试 GPU 切换的 CPU CI 使用链接级模拟设备；本机另有实卡的定价与资源回退验证。后续在第二种物理 GPU 架构上仍须独立校准。文件原子替换后，复用上下文须由调用方显式刷新。外部动态检查、进程显存峰值与 profiling 独立备份仍待具备相应条件的环境。

## 上一轮 V1 实验

- 在 WSL 依照统一入口选择 `quick` 或 `full`，输出到新的空目录。通过 `--phase report` 可仅重绘已有报告。完整结果含 913 个显式样本、分轮统计、校准表和独立的 auto 验证。显式测量阶段起止均记录到交流供电、Silent 计划。逐进程遥测记录温度和时钟。热状态与供电变化后应重新校准。[复测命令](REPRODUCTION.md) · [运行条件及逐进程记录](../results/repro-20261201/telemetry.csv)
- 目标负载的显式融合中位为 35.792 ms、P95 为 58.347 ms。auto 的独立实测为 37.714 ms，相对同轮 CPU 为 5.243×。每次调用都校验指纹并读取表，N=256、batch=64 在复核时显式 CPU 已略快于 GPU，auto 在该格进一步落后。交界附近需要复测选路的总成本。[同轮对照](../results/repro-20261201/auto-samples.csv)
- `gpu-values256` 在 N=6335 恰好用足 101,376 字节/块。batch=16 时，从 N=6335 到 6336，显式请求的耗时从 33.040 增至 73.204 ms，后者实际执行 `gpu-rolling`。若以后改进大步数，可单独实验分段反推并保留这两点作对照。[资源、路径和各格耗时](../results/repro-20261201/summary.csv)
- CPU-only CTest 2/2，CUDA CTest 3/3。六组合约的高步数参考采用 N=16384，另查 8192 和 16385 两张网格。WDDM 调试接口仍无法初始化，三项 Compute Sanitizer 检查均未完成。目标进程未报告可用于重建峰值的显存数据。另一类 GPU 的构建与校准需在授权环境上执行。[CPU 日志](../results/repro-20261201/cpu-only.txt) · [GPU 与 auto 日志](../results/repro-20261201/ctest.txt) · [动态检查与限制](../results/repro-20261201/diagnostics/limits.md)
- 原筛选 125/336 行的 event 超过主机端到端。新显式测量 0/608，独立双时钟探针 0/72。已核查同步和逐行配对；历史根因仍未知。原始 Nsight 报告与 SQLite 共 10 项，8 项匹配先前登记值，2 项在本清单首次盘点，独立备份均待确认。[诊断记录](../results/repro-20261201/diagnostics/timing.md) · [文件清单](../results/repro-20261201/diagnostics/profile-archive.csv)

## 在本机继续工作

- 仓库为 `xiao-wwww/gpu-american-option`，默认分支为 `main`。Windows 工作副本的 origin 使用 SSH，本机实测可通过既有代理连接 GitHub 的 SSH 443 端口。认证、代理和主机配置留在本机。
- PowerShell 沙箱直接访问 WSL 返回过 `Wsl/E_ACCESSDENIED`。通过执行权限机制重新调用后，Ubuntu-22.04 实际运行、编译和访问 GPU 均成功。
- WSL 为 Ubuntu 22.04.5、GCC 11.4.0。RTX 5060 Laptop GPU 有 8151 MiB 显存，驱动 621.14，计算能力 12.0。私有 CUDA Toolkit 来自 12.9.1 发布包，nvcc 为 12.9.86，CMake 为 3.31.6，正式 profiler 为 Nsight Systems 2026.5.2。Windows 上的 MSVC 19.44 也通过 CPU 测试。[版本、来源和烟测](../results/environment/toolchain.md)
- 在 WSL 项目根目录按 [README](../README.md) 构建。工具链位于被忽略的 `.local/toolchain/`。首轮从 DrvFS 新目录构建时 GNU Make 报告亚秒级文件时钟偏差；完整编译和两项 CTest 均成功。也可把 CMake 二进制目录设在 WSL Linux 文件系统。

## 代码和正确性

`include/crr.hpp` 提供输入结构及 CPU 的 `full` 和 `rolling`。GPU 接口在 `include/crr_gpu.hpp`，整批调用返回根价格、设备事件时间以及设备数组字节数。每层节点并行，每个合约的节点连续存储，GPU 滚动版在两行间交替写入。[模型和边界](MODEL.md)

CPU 检查覆盖独立路径枚举、欧式 Black–Scholes 收敛、美式提前行权、含息看涨和看跌、负利率、退化与非法输入。CPU 完整树和滚动版的最大差为 0。N=1024 的欧式平值样例相对解析解仍有约 0.001898 的树离散误差。GPU 正确性测试逐合约比较同 N 的 CPU 完整树，性能实验逐合约比较 CPU 滚动版。[验证输出](../results/validation/)

## 首轮基线实验

首轮计时使用代码提交 `7e562b5d6a76573816b6a9eee077f1df3679cbd5`，每组预热 2 次、测量 7 次。下面是滚动版整批端到端的中位数。

| N | batch | 单线程 CPU (ms) | GPU (ms) | CPU 耗时 / GPU 耗时 |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 0.0121 | 3.549 | 0.0034× |
| 256 | 64 | 0.773 | 3.678 | 0.21× |
| 1024 | 64 | 11.880 | 11.661 | 1.02× |
| 1024 | 1024 | 189.746 | 46.359 | 4.09× |

目标负载的 GPU 滚动版吞吐为 22,088 份/秒，显式设备分配 33,628,160 字节，全矩阵最大绝对误差为 1.60e-14。N=1024、batch=64 时，完整树和滚动版 GPU 工作数组分别为 270,271,488 和 2,098,688 字节。大批量的完整 GPU 树仅节点就需要约 4.0 GiB，此项未纳入首轮。完整 CSV 包含两种 CPU 实现、两种 GPU 实现以及 P95。[原始样本](../results/benchmark/samples.csv) · [汇总](../results/benchmark/summary.csv) · [计时细则](BENCHMARK.md)

在 N=1024、batch=64 的实机跟踪中，1026 次 kernel 活跃时长合计 3.161 ms，首尾跨度 13.209 ms，间隔占 76.1%。batch=1024 时活跃时长升至 40.481 ms，占 45.084 ms 首尾跨度的 89.8%。大批量下，进一步提速需关注反推 kernel 本身。二维网格候选在该负载未缩短端到端中位数，其源码补丁和失败对照已保留。[profiling 报告与校验值](../results/profile/README.md) · [线程映射对照](../results/variant/README.md)

## 第二轮融合实验

本轮首选方法为 `gpu-values256`，在单个 block 内为一份合约逐层交换两个 shared double 行。原版可用 `gpu-rolling` 独立复测。新接口 `gpu(options, steps, GpuMethod)` 可显式选择两种尾部融合阈值和四种全程融合配置，既有 bool 接口继续调用原逐层实现。超限时同一次调用回退到 GPU rolling，返回的 `fallback` 和 `fused_levels` 可验证实际路径。此 GPU 的 B 配置从 6336 步、C 配置从 3168 步起触发共享容量回退。[实现](../src/crr_gpu.cu) · [验证](../results/fusion/validation/ctest.txt)

N=batch=1024 扩展复测各 28 个样本。单线程 CPU、原 GPU 和选定方法的端到端中位数依次为 202.964、47.981 和 35.349 ms。按固定历史 CPU 基线达到 5.368 倍，按同轮 CPU 达到 5.742 倍。筛选期间部分 CUDA event 间隔大于主机耗时，直接对照后两轮也有明显时钟波动；所有样本均已归档。[实验分析、温度与时钟](../results/fusion/STUDY.md)

目标负载的匹配时间线已归档。NCU 性能计数器和 Compute Sanitizer 的 WDDM 调试接口均受权限/环境限制，微架构归因和动态竞争验证仍待具备相应条件的环境。新试验应独立记录端到端计时，如引入工作区复用须另列稳态数据。原始 Nsight 报告、SQLite 和采集终端日志在本机 `.local/profiles/`，对应目录名与校验值见日志。[诊断与复测](../results/fusion/DIAGNOSTICS.md)
