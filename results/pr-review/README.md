# 单卡送审前的 WSL 干净构建验证

被测源码为已审阅提交 `647e4aad4b8ab1d4604015d4b7ef495357c69b58`。复测脚本通过 `git archive` 把该提交的源码和校准表导入 Ubuntu-22.04 的 ext4，在同一文件系统分别新建 CPU 和 CUDA 构建目录。编译器与上次交付一致，均为 Release、GCC 11.4.0、CMake 3.31.6，CUDA 构建使用 NVCC 12.9.86、`sm_120` 和 `-lineinfo`。主机为 RTX 5060 Laptop GPU，驱动 621.14。工具链使用原本所在路径；构建日志中的 `<repo>` 代指本机私有检出目录。[实际文件系统、工具链和校准表 SHA256](environment.txt) · [逐条命令](reproduce.sh)

## 复测

在本机仓库根目录运行。脚本创建新的 `/var/tmp/crr-pr-review-*` 目录，打印日志位置，依次运行 CPU 和 CUDA 的构建、CTest、Demo 及逐方法数值核对。

```powershell
wsl -d Ubuntu-22.04 -- bash results/pr-review/reproduce.sh 647e4aad4b8ab1d4604015d4b7ef495357c69b58
```

首次尝试使用 `/tmp`，进程完成后再次访问时已找不到该目录。送审记录使用随后在 `/var/tmp` 的完整重跑，在同一次 WSL 调用内取回日志。

## 构建与时钟

| 构建 | 原交付日志中未来时间戳 / Clock skew 条数 | 此次 ext4 日志中未来时间戳 / Clock skew 条数 | 此次 CTest |
| --- | ---: | ---: | --- |
| CPU-only | 10 / 10 | 0 / 0 | 3/3 通过 |
| CUDA | 13 / 13 | 0 / 0 | 4/4 通过，包含实卡测试 |

原日志的未来时间戳出现在 Makefile、中间文件或编译产物上。此次首次配置、编译、链接、测试均成功，两个构建均未复现该警告。两轮的源码及构建目录所在文件系统有变化，旧时间戳偏差的产生环节尚未单独定位。此次 Demo 用于确认价格和执行路径，正式性能仍采用冻结的独立验收数据。[原 CPU 日志](../delivery/build-cpu.txt) · [原 CUDA 日志](../delivery/build-gpu.txt) · [新 CPU 日志](build-cpu.txt) · [新 CUDA 日志](build-cuda.txt) · [冻结性能报告](../../docs/SINGLE_GPU_REPORT.md)

## Demo 的实际路径及误差

Demo 使用 512 步、256 份固定顺序的基准合约。每个方法在独立进程中执行两次预热和三次采样，逐次检查整批价格。另以相同输入逐方法调用 `crr_bench`（一次预热、一次正式核对），保存实际路径、选择原因和完整双精度误差。表中的误差来自这些独立数值核对，单位为价格的绝对差，参考为同 N 的单线程 CPU rolling。[CPU Demo](demo-cpu.txt) · [CUDA Demo](demo-cuda.txt) · [逐方法原始 CSV](probes/)

| 构建 | 请求方法 | 实际方法 | 选路原因 | 256 份合约的最大绝对差 |
| --- | --- | --- | --- | ---: |
| CPU-only | `cpu-rolling` | `cpu-rolling` | explicit | 0 |
| CPU-only | `auto`、`auto-reuse` | `cpu-rolling` | missing-calibration | 0 |
| CUDA | `cpu-rolling` | `cpu-rolling` | explicit | 0 |
| CUDA | `gpu-rolling` | `gpu-rolling` | explicit | 1.2434497875801753e-14 |
| CUDA | `gpu-values256` | `gpu-values256` | explicit | 1.2434497875801753e-14 |
| CUDA | `auto`、`auto-reuse` | `gpu-values256` | calibrated | 1.2434497875801753e-14 |

CUDA Demo 使用冻结的 V2 表，运行时指纹与表头一致。缺表 CPU 路径和两种显式 GPU 实现均可运行。适用域和正式单次、复用及首次调用性能详见[阶段技术报告](../../docs/SINGLE_GPU_REPORT.md)。[CPU 指纹](fingerprint-cpu.txt) · [CUDA 指纹](fingerprint-cuda.txt)
