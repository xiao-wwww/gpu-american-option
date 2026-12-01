# 本次环境覆盖

本机设备清单

```text
index, name, compute_cap
0, NVIDIA GeForce RTX 5060 Laptop GPU, 12.0
```

本次运行仅使用当前 CUDA 设备。另一种架构的授权计算环境待提供，复测需在该设备重新构建和校准。设备总显存和命令前后的利用率已记录。进程显存快照即使有读数也只覆盖部分时刻，无法可靠确定进程峰值。全局数组、显式 cudaMalloc 总量、每块共享内存分别报告。大型报告清单位于 [profile-archive.csv](profile-archive.csv)，独立备份尚未验证。各项动态检查状态见 [sanitizer.txt](sanitizer.txt)。
