# 正确性、内核计数器与调试记录

本轮以同一台 RTX 5060 Laptop GPU、WSL Ubuntu 22.04.5、Release、sm_120 双精度代码进行。CUDA 仍用 12.9.86 编译，增加 `-lineinfo` 以支持内核诊断。CPU 优化参数仍为 `-O3 -DNDEBUG`。定价、运行时资源检查、间接开销及临时数组释放均在原端到端计时范围内。[构建日志](validation/build.txt)

## 原版定位

原版逐层 kernel 的 Nsight Systems 轨迹已给出宽层、中间层和尾部的设备执行时间。本轮另外试用 Nsight Compute 2026.4.0 的七个 section，覆盖计算管线、存储层级、指令、占用率、调度、warp 等待与源代码计数。采样方案在一次预热后分别跳过 1024、1536、2016 次匹配的 rollback，只重放宽度 1024、512、32 的各一次发射。第一层连接成功后返回 `ERR_NVGPUCTRPERM`，停止后续同权限采集。原始诊断留在本机 `.local/profiles/fusion-layers-20261201T140747Z/raw-ncu.log`，公开日志仅替换了检出目录。从当前数据无法判定 DRAM 或 FP64 是否饱和，也没有实测缓存命中率、动态整数指令数量、有效线程比例或主要等待原因。[采样命令与错误](counters/width-1024.log) · [原版二进制 SHA256](counters/binary.sha256)

## 原版与选定实现的设备时间线

正式计时完成后，用同一 Release 二进制、同一输入、同一 Nsight Systems 2026.5.2 设置各采一批，预热一次。N=batch=1024，首末 kernel 之间的范围与各 kernel 活跃之和来自原始 SQLite。

| 设备时间 | 原 GPU rolling | 全程价值行融合，256 线程 |
| --- | ---: | ---: |
| kernel 发射数 | 1026 | 2 |
| 全部 kernel 活跃之和 | 41.456 ms | 32.680 ms |
| 其中反推（融合版含终端收益） | 41.020 ms | 32.314 ms |
| 首个 kernel 开始至末次结束 | 46.384 ms | 32.682 ms |

全程融合把终端收益和 1024 层反推放在一次发射中，另一次发射准备标的表。原版时间线的 kernel 间隔合计约 4.929 ms，融合版约 0.002 ms；设备执行部分也减少了约 8.776 ms。数据支持启动间隔和 kernel 活跃时长均有改善。共享与全局访问方式、索引和 block 调度同时改变，各自贡献无法由这两次时间线分解。[原版统计](timelines/gpu-rolling-n1024-b1024-20261201T141328Z/kernels.csv) · [融合版统计](timelines/gpu-values256-n1024-b1024-20261201T141333Z/kernels.csv)

设备有 26 个 SM，每 SM 最多 1536 线程。N=1024 时 B256 的理论线程占用率上界为 5×256/1536=83.3%，C256 为 3×256/1536=50.0%。此值由资源限制与启动形状计算，实际活跃 warp 比例仍需计数器。[设备属性](validation/device.txt) · [启动资源](screen/summary.csv)

原始报告在本机 `.local/profiles/` 下的同名采集目录，以各目录 `SHA256SUMS` 校验。以下命令复建两个独立报告目录。

```bash
for method in gpu-rolling gpu-values256; do
    PROFILE_RESULTS=build-fusion/new-traces NSYS=nsys bash bench/profile.sh build-fusion/crr_bench 1024 "$method"
done
```

## 数值和同步

CTest 覆盖八种方法、四种期权类型/行权组合、含息和负利率、零期限与零波动率、空批与非法输入。常规用例按合约比较 CPU 完整树，超限边界用单合约 CPU 滚动版。A 在阈值前后均经过测试。B 在 N=6335 时实用 101376 B/block，N=6336 回退；C 在 N=3167 时实用 101368 B/block，N=3168 回退。这些是本机 opt-in 上限下的实测，其他设备按运行时检查选择。价格误差上限为 1e-8。[完整 CTest 日志](validation/ctest.txt)

融合区间一个 block 独占一份合约。输入行与输出行在共享内存中不重叠，线程按步长处理节点。每个线程每层都参加屏障，再交换两行的读写角色。尾部融合把根写到全局双缓冲的另一半，避开其他 block 尚在读取的输入。C 在各线程完成股价表复制后另有一次全块屏障。

实际启动了 Compute Sanitizer 的三种检查。每次都返回 WDDM debugger interface 初始化错误以及 Device not supported。测试进程打印的价格比较成功只证明数值复核通过；动态内存越界、共享内存竞争和屏障检查仍待可用调试环境复核。本轮保留了驱动的权限与调试设置。[memcheck](validation/memcheck.txt) · [racecheck](validation/racecheck.txt) · [synccheck](validation/synccheck.txt)

## 复测

从 NVIDIA Ubuntu 22.04 x86_64 包索引下载下列包，核对 SHA256，用 `dpkg-deb -x` 解包到本机项目私有目录。Compute Sanitizer 和 Nsight Compute 使用各自包内的可执行文件。[NVIDIA 软件源](https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/)

| 文件 | SHA256 |
| --- | --- |
| nsight-compute-2026.4.0_2026.4.0.10-1_amd64.deb | `b4e7dc2d29e51562785a32e71b790c4dcedefba1775e75b9cf7c0852b040f687` |
| cuda-sanitizer-13-5_13.5.25-1_amd64.deb | `e74984dd15132f5fd1107ebb1c94e097f5cb54202ffd6fb3e689e37584b9f302` |

```bash
ctest --test-dir build-fusion -V
for tool in memcheck racecheck synccheck; do
    compute-sanitizer --tool "$tool" --error-exitcode 2 build-fusion/gpu_tests --sanitizer
done
NCU=ncu bash bench/profile_layers.sh build-fusion/crr_bench build-fusion/counter-review
```
