# Auto 选路复核

执行状态为 **完成**。
功能列检查同 N 价格误差、预期实现、选路原因、回退标志和进程样本完整性。
GPU 准入要求一次性调用和复用调用的总体 CPU 加速比分别至少为 1.05，且每个进程轮次均领先 CPU。CPU 控制格单列实测成本。CPU/auto 小于 1 表示对应路径比直接 CPU 慢，cpu-control 仅表示路由功能通过。校准阶段可撤销 GPU 推荐；最终阶段固定方法，性能反例留在验收记录中。

## 选路决策

| 阶段 | N | batch | 预期实现 | 选定/冻结方法 | 功能 | 性能 | CPU/完整 auto | CPU/复用 | 最低逐轮倍数 |
|---|---:|---:|---|---|---|---|---:|---:|---:|
| selection | 256 | 64 | gpu-values256 | cpu-rolling | passed | slower | 0.248 | 0.959 | 0.250 |
| selection | 1024 | 1024 | gpu-values256 | gpu-values256 | passed | accepted | 5.298 | 5.731 | 4.904 |
| selection | 256 | 32 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.142 | 1.028 | 0.128 |
| selection | 512 | 16 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.246 | 1.017 | 0.237 |
| selection | 512 | 32 | gpu-values256 | cpu-rolling | passed | slower | 0.421 | 1.406 | 0.384 |
| selection | 1024 | 8 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.364 | 1.002 | 0.356 |
| selection | 1024 | 16 | gpu-values256 | cpu-rolling | passed | slower | 0.621 | 1.267 | 0.547 |
| selection | 2048 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.522 | 0.985 | 0.508 |
| selection | 2048 | 8 | gpu-values256 | cpu-rolling | passed | slower | 0.879 | 1.399 | 0.872 |
| selection | 4096 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.887 | 0.974 | 0.857 |
| selection | 4096 | 8 | gpu-values256 | gpu-values256 | passed | accepted | 1.466 | 1.717 | 1.451 |
| selection | 8192 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.916 | 1.039 | 0.824 |
| selection | 8192 | 8 | gpu-rolling | cpu-rolling | passed | uncertain | 1.032 | 1.065 | 0.941 |
| selection | 256 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.006 | 1.004 | 0.006 |
| selection | 256 | 16 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.084 | 1.001 | 0.081 |
| selection | 256 | 256 | gpu-values256 | cpu-rolling | passed | slower | 0.926 | 2.783 | 0.864 |
| selection | 512 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.021 | 0.991 | 0.020 |
| selection | 512 | 64 | gpu-values256 | cpu-rolling | passed | slower | 0.805 | 2.340 | 0.787 |
| selection | 512 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 1.980 | 3.561 | 1.955 |
| selection | 1024 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.072 | 0.986 | 0.066 |
| selection | 1024 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.242 | 1.003 | 0.243 |
| selection | 1024 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 4.096 | 5.081 | 3.932 |
| selection | 2048 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.250 | 1.035 | 0.240 |
| selection | 2048 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 1.800 | 2.865 | 1.713 |
| selection | 2048 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 5.128 | 5.538 | 3.229 |
| selection | 4096 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.551 | 1.000 | 0.537 |
| selection | 4096 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 1.880 | 2.162 | 1.862 |
| selection | 4096 | 64 | gpu-values256 | gpu-values256 | passed | accepted | 2.684 | 2.797 | 2.474 |
| selection | 6335 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.741 | 0.995 | 0.738 |
| selection | 6335 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 2.135 | 2.221 | 1.941 |
| selection | 6336 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.758 | 1.002 | 0.730 |
| selection | 6336 | 16 | gpu-rolling | gpu-rolling | passed | accepted | 1.230 | 1.249 | 1.106 |
| selection | 8192 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.779 | 0.922 | 0.760 |
| selection | 8192 | 16 | gpu-rolling | gpu-rolling | passed | accepted | 1.484 | 1.492 | 1.411 |
| selection | 8192 | 64 | gpu-rolling | gpu-rolling | passed | accepted | 3.596 | 3.865 | 3.173 |
| final | 256 | 64 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.238 | 0.914 | 0.239 |
| final | 1024 | 1024 | gpu-values256 | gpu-values256 | passed | accepted | 4.947 | 5.393 | 4.677 |
| final | 256 | 32 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.137 | 1.018 | 0.128 |
| final | 512 | 16 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.225 | 1.019 | 0.217 |
| final | 512 | 32 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.372 | 0.992 | 0.355 |
| final | 1024 | 8 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.315 | 0.993 | 0.310 |
| final | 1024 | 16 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.534 | 1.000 | 0.517 |
| final | 2048 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.520 | 1.001 | 0.518 |
| final | 2048 | 8 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.645 | 0.942 | 0.622 |
| final | 4096 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.791 | 0.949 | 0.767 |
| final | 4096 | 8 | gpu-values256 | gpu-values256 | passed | accepted | 1.437 | 1.800 | 1.375 |
| final | 8192 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.928 | 1.000 | 0.933 |
| final | 8192 | 8 | cpu-rolling | cpu-rolling | passed | cpu-control | 1.023 | 1.099 | 0.860 |
| final | 256 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.006 | 0.995 | 0.005 |
| final | 256 | 16 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.077 | 1.050 | 0.071 |
| final | 256 | 256 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.546 | 0.989 | 0.529 |
| final | 512 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.016 | 1.006 | 0.015 |
| final | 512 | 64 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.539 | 1.002 | 0.512 |
| final | 512 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 1.963 | 3.630 | 1.963 |
| final | 1024 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.061 | 1.046 | 0.059 |
| final | 1024 | 4 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.202 | 0.992 | 0.201 |
| final | 1024 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 3.992 | 5.266 | 3.919 |
| final | 2048 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.217 | 0.988 | 0.195 |
| final | 2048 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 1.694 | 2.899 | 1.665 |
| final | 2048 | 256 | gpu-values256 | gpu-values256 | passed | accepted | 5.313 | 5.779 | 4.984 |
| final | 4096 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.518 | 1.014 | 0.508 |
| final | 4096 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 2.691 | 3.225 | 2.669 |
| final | 4096 | 64 | gpu-values256 | gpu-values256 | passed | accepted | 4.393 | 4.649 | 4.285 |
| final | 6335 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.720 | 0.996 | 0.703 |
| final | 6335 | 16 | gpu-values256 | gpu-values256 | passed | accepted | 2.054 | 2.180 | 2.049 |
| final | 6336 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.718 | 0.991 | 0.698 |
| final | 6336 | 16 | gpu-rolling | gpu-rolling | passed | accepted | 1.228 | 1.291 | 1.195 |
| final | 8192 | 1 | cpu-rolling | cpu-rolling | passed | cpu-control | 0.799 | 1.002 | 0.789 |
| final | 8192 | 16 | gpu-rolling | gpu-rolling | passed | accepted | 1.799 | 1.997 | 1.387 |
| final | 8192 | 64 | gpu-rolling | gpu-rolling | passed | accepted | 3.562 | 3.565 | 3.374 |

## 最终验证的端到端时间

每行报告该方法实测进程数和样本数。同一进程内重复调用共享运行条件。P95 取最近秩，各轮速度比用同轮 CPU 中位数作分母。

| N | batch | 方法 | 实际 | 进程 | 样本 | 中位 ms | P95 ms | CPU 加速 |
|---:|---:|---|---|---:|---:|---:|---:|---:|
| 256 | 64 | auto | cpu-rolling | 3 | 15 | 4.011 | 4.925 | 0.238 |
| 256 | 64 | auto-reuse | cpu-rolling | 3 | 15 | 1.046 | 1.191 | 0.914 |
| 256 | 64 | cpu-rolling | cpu-rolling | 3 | 15 | 0.956 | 1.348 | 1.000 |
| 1024 | 1024 | auto | gpu-values256 | 5 | 35 | 40.041 | 43.130 | 4.947 |
| 1024 | 1024 | auto-reuse | gpu-values256 | 5 | 35 | 36.728 | 39.506 | 5.393 |
| 1024 | 1024 | cpu-rolling | cpu-rolling | 5 | 35 | 198.069 | 221.391 | 1.000 |
| 1024 | 1024 | gpu-values256 | gpu-values256 | 5 | 35 | 34.815 | 39.343 | 5.689 |
| 256 | 32 | auto | cpu-rolling | 3 | 15 | 3.254 | 4.535 | 0.137 |
| 256 | 32 | auto-reuse | cpu-rolling | 3 | 15 | 0.440 | 0.468 | 1.018 |
| 256 | 32 | cpu-rolling | cpu-rolling | 3 | 15 | 0.447 | 0.499 | 1.000 |
| 512 | 16 | auto | cpu-rolling | 3 | 15 | 3.524 | 4.243 | 0.225 |
| 512 | 16 | auto-reuse | cpu-rolling | 3 | 15 | 0.778 | 0.803 | 1.019 |
| 512 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 0.793 | 0.858 | 1.000 |
| 512 | 32 | auto | cpu-rolling | 3 | 15 | 4.465 | 4.876 | 0.372 |
| 512 | 32 | auto-reuse | cpu-rolling | 3 | 15 | 1.672 | 1.788 | 0.992 |
| 512 | 32 | cpu-rolling | cpu-rolling | 3 | 15 | 1.659 | 1.697 | 1.000 |
| 1024 | 8 | auto | cpu-rolling | 3 | 15 | 5.177 | 5.519 | 0.315 |
| 1024 | 8 | auto-reuse | cpu-rolling | 3 | 15 | 1.641 | 2.072 | 0.993 |
| 1024 | 8 | cpu-rolling | cpu-rolling | 3 | 15 | 1.630 | 1.717 | 1.000 |
| 1024 | 16 | auto | cpu-rolling | 3 | 15 | 5.988 | 6.456 | 0.534 |
| 1024 | 16 | auto-reuse | cpu-rolling | 3 | 15 | 3.201 | 3.238 | 1.000 |
| 1024 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 3.200 | 3.310 | 1.000 |
| 2048 | 4 | auto | cpu-rolling | 3 | 15 | 5.680 | 6.922 | 0.520 |
| 2048 | 4 | auto-reuse | cpu-rolling | 3 | 15 | 2.950 | 3.013 | 1.001 |
| 2048 | 4 | cpu-rolling | cpu-rolling | 3 | 15 | 2.952 | 3.032 | 1.000 |
| 2048 | 8 | auto | cpu-rolling | 3 | 15 | 9.263 | 9.935 | 0.645 |
| 2048 | 8 | auto-reuse | cpu-rolling | 3 | 15 | 6.343 | 6.412 | 0.942 |
| 2048 | 8 | cpu-rolling | cpu-rolling | 3 | 15 | 5.974 | 6.442 | 1.000 |
| 4096 | 4 | auto | cpu-rolling | 3 | 15 | 16.072 | 17.143 | 0.791 |
| 4096 | 4 | auto-reuse | cpu-rolling | 3 | 15 | 13.394 | 13.904 | 0.949 |
| 4096 | 4 | cpu-rolling | cpu-rolling | 3 | 15 | 12.710 | 12.760 | 1.000 |
| 4096 | 8 | auto | gpu-values256 | 3 | 15 | 17.662 | 18.804 | 1.437 |
| 4096 | 8 | auto-reuse | gpu-values256 | 3 | 15 | 14.103 | 15.126 | 1.800 |
| 4096 | 8 | cpu-rolling | cpu-rolling | 3 | 15 | 25.383 | 25.540 | 1.000 |
| 4096 | 8 | gpu-values256 | gpu-values256 | 3 | 15 | 14.192 | 14.932 | 1.789 |
| 8192 | 4 | auto | cpu-rolling | 3 | 15 | 50.520 | 54.717 | 0.928 |
| 8192 | 4 | auto-reuse | cpu-rolling | 3 | 15 | 46.871 | 54.297 | 1.000 |
| 8192 | 4 | cpu-rolling | cpu-rolling | 3 | 15 | 46.863 | 51.059 | 1.000 |
| 8192 | 8 | auto | cpu-rolling | 3 | 15 | 102.473 | 111.525 | 1.023 |
| 8192 | 8 | auto-reuse | cpu-rolling | 3 | 15 | 95.407 | 105.045 | 1.099 |
| 8192 | 8 | cpu-rolling | cpu-rolling | 3 | 15 | 104.836 | 113.177 | 1.000 |
| 256 | 1 | auto | cpu-rolling | 3 | 15 | 2.476 | 3.144 | 0.006 |
| 256 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 0.014 | 0.014 | 0.995 |
| 256 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 0.014 | 0.032 | 1.000 |
| 256 | 16 | auto | cpu-rolling | 3 | 15 | 2.902 | 3.767 | 0.077 |
| 256 | 16 | auto-reuse | cpu-rolling | 3 | 15 | 0.213 | 0.233 | 1.050 |
| 256 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 0.224 | 0.263 | 1.000 |
| 256 | 256 | auto | cpu-rolling | 3 | 15 | 6.738 | 7.522 | 0.546 |
| 256 | 256 | auto-reuse | cpu-rolling | 3 | 15 | 3.721 | 4.126 | 0.989 |
| 256 | 256 | cpu-rolling | cpu-rolling | 3 | 15 | 3.681 | 3.767 | 1.000 |
| 512 | 1 | auto | cpu-rolling | 3 | 15 | 2.905 | 3.524 | 0.016 |
| 512 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 0.046 | 0.126 | 1.006 |
| 512 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 0.047 | 0.114 | 1.000 |
| 512 | 64 | auto | cpu-rolling | 3 | 15 | 6.162 | 6.910 | 0.539 |
| 512 | 64 | auto-reuse | cpu-rolling | 3 | 15 | 3.318 | 3.950 | 1.002 |
| 512 | 64 | cpu-rolling | cpu-rolling | 3 | 15 | 3.324 | 3.749 | 1.000 |
| 512 | 256 | auto | gpu-values256 | 3 | 15 | 6.936 | 9.848 | 1.963 |
| 512 | 256 | auto-reuse | gpu-values256 | 3 | 15 | 3.752 | 8.385 | 3.630 |
| 512 | 256 | cpu-rolling | cpu-rolling | 3 | 15 | 13.619 | 14.888 | 1.000 |
| 512 | 256 | gpu-values256 | gpu-values256 | 3 | 15 | 3.938 | 7.775 | 3.458 |
| 1024 | 1 | auto | cpu-rolling | 3 | 15 | 3.045 | 3.545 | 0.061 |
| 1024 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 0.177 | 0.469 | 1.046 |
| 1024 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 0.185 | 0.205 | 1.000 |
| 1024 | 4 | auto | cpu-rolling | 3 | 15 | 3.868 | 4.318 | 0.202 |
| 1024 | 4 | auto-reuse | cpu-rolling | 3 | 15 | 0.788 | 0.896 | 0.992 |
| 1024 | 4 | cpu-rolling | cpu-rolling | 3 | 15 | 0.781 | 0.885 | 1.000 |
| 1024 | 256 | auto | gpu-values256 | 3 | 15 | 13.016 | 16.074 | 3.992 |
| 1024 | 256 | auto-reuse | gpu-values256 | 3 | 15 | 9.867 | 11.655 | 5.266 |
| 1024 | 256 | cpu-rolling | cpu-rolling | 3 | 15 | 51.962 | 55.351 | 1.000 |
| 1024 | 256 | gpu-values256 | gpu-values256 | 3 | 15 | 10.286 | 12.222 | 5.052 |
| 2048 | 1 | auto | cpu-rolling | 3 | 15 | 3.508 | 4.127 | 0.217 |
| 2048 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 0.771 | 0.850 | 0.988 |
| 2048 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 0.762 | 0.873 | 1.000 |
| 2048 | 16 | auto | gpu-values256 | 3 | 15 | 7.493 | 8.034 | 1.694 |
| 2048 | 16 | auto-reuse | gpu-values256 | 3 | 15 | 4.378 | 8.278 | 2.899 |
| 2048 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 12.690 | 15.070 | 1.000 |
| 2048 | 16 | gpu-values256 | gpu-values256 | 3 | 15 | 4.348 | 4.780 | 2.919 |
| 2048 | 256 | auto | gpu-values256 | 3 | 15 | 38.263 | 43.366 | 5.313 |
| 2048 | 256 | auto-reuse | gpu-values256 | 3 | 15 | 35.178 | 35.970 | 5.779 |
| 2048 | 256 | cpu-rolling | cpu-rolling | 3 | 15 | 203.279 | 210.667 | 1.000 |
| 2048 | 256 | gpu-values256 | gpu-values256 | 3 | 15 | 34.973 | 36.472 | 5.812 |
| 4096 | 1 | auto | cpu-rolling | 3 | 15 | 6.011 | 6.628 | 0.518 |
| 4096 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 3.070 | 3.214 | 1.014 |
| 4096 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 3.113 | 3.608 | 1.000 |
| 4096 | 16 | auto | gpu-values256 | 3 | 15 | 17.687 | 19.792 | 2.691 |
| 4096 | 16 | auto-reuse | gpu-values256 | 3 | 15 | 14.757 | 15.433 | 3.225 |
| 4096 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 47.591 | 52.831 | 1.000 |
| 4096 | 16 | gpu-values256 | gpu-values256 | 3 | 15 | 14.717 | 15.054 | 3.234 |
| 4096 | 64 | auto | gpu-values256 | 3 | 15 | 45.189 | 46.974 | 4.393 |
| 4096 | 64 | auto-reuse | gpu-values256 | 3 | 15 | 42.699 | 43.510 | 4.649 |
| 4096 | 64 | cpu-rolling | cpu-rolling | 3 | 15 | 198.504 | 209.914 | 1.000 |
| 4096 | 64 | gpu-values256 | gpu-values256 | 3 | 15 | 42.989 | 44.992 | 4.618 |
| 6335 | 1 | auto | cpu-rolling | 3 | 15 | 10.398 | 11.070 | 0.720 |
| 6335 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 7.509 | 8.211 | 0.996 |
| 6335 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 7.482 | 7.685 | 1.000 |
| 6335 | 16 | auto | gpu-values256 | 3 | 15 | 57.417 | 61.060 | 2.054 |
| 6335 | 16 | auto-reuse | gpu-values256 | 3 | 15 | 54.084 | 54.993 | 2.180 |
| 6335 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 117.907 | 123.959 | 1.000 |
| 6335 | 16 | gpu-values256 | gpu-values256 | 3 | 15 | 52.507 | 55.204 | 2.246 |
| 6336 | 1 | auto | cpu-rolling | 3 | 15 | 10.336 | 10.848 | 0.718 |
| 6336 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 7.487 | 7.861 | 0.991 |
| 6336 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 7.421 | 7.560 | 1.000 |
| 6336 | 16 | auto | gpu-rolling | 3 | 15 | 98.248 | 105.441 | 1.228 |
| 6336 | 16 | auto-reuse | gpu-rolling | 3 | 15 | 93.471 | 103.412 | 1.291 |
| 6336 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 120.681 | 124.173 | 1.000 |
| 6336 | 16 | gpu-rolling | gpu-rolling | 3 | 15 | 94.444 | 104.646 | 1.278 |
| 8192 | 1 | auto | cpu-rolling | 3 | 15 | 15.606 | 16.063 | 0.799 |
| 8192 | 1 | auto-reuse | cpu-rolling | 3 | 15 | 12.443 | 12.543 | 1.002 |
| 8192 | 1 | cpu-rolling | cpu-rolling | 3 | 15 | 12.463 | 13.040 | 1.000 |
| 8192 | 16 | auto | gpu-rolling | 3 | 15 | 114.045 | 152.075 | 1.799 |
| 8192 | 16 | auto-reuse | gpu-rolling | 3 | 15 | 102.720 | 154.539 | 1.997 |
| 8192 | 16 | cpu-rolling | cpu-rolling | 3 | 15 | 205.158 | 221.446 | 1.000 |
| 8192 | 16 | gpu-rolling | gpu-rolling | 3 | 15 | 115.094 | 151.951 | 1.783 |
| 8192 | 64 | auto | gpu-rolling | 3 | 15 | 217.469 | 249.264 | 3.562 |
| 8192 | 64 | auto-reuse | gpu-rolling | 3 | 15 | 217.276 | 251.846 | 3.565 |
| 8192 | 64 | cpu-rolling | cpu-rolling | 3 | 15 | 774.690 | 789.689 | 1.000 |
| 8192 | 64 | gpu-rolling | gpu-rolling | 3 | 15 | 209.669 | 252.710 | 3.695 |

## 首次定价与上下文初始化

逐进程保留首次预热调用。复用路径在初始化完成后进行首次定价，合计按同一进程的两段时间求和，再汇总跨进程中位数和 P95。原始输入生成、CPU 参考计算及进程启动在计时范围外。其余格点见汇总 CSV。

| N | batch | 方法 | 进程 | 初始化中位 ms | 首次调用中位 ms | 合计中位 ms | 合计 P95 ms |
|---:|---:|---|---:|---:|---:|---:|---:|
| 256 | 64 | auto | 3 | — | 3.677 | 3.677 | 4.858 |
| 256 | 64 | auto-reuse | 3 | 3.547 | 1.088 | 4.635 | 4.943 |
| 256 | 64 | cpu-rolling | 3 | — | 0.883 | 0.883 | 1.035 |
| 1024 | 1024 | auto | 5 | — | 321.110 | 321.110 | 341.234 |
| 1024 | 1024 | auto-reuse | 5 | 3.835 | 283.235 | 287.070 | 303.357 |
| 1024 | 1024 | cpu-rolling | 5 | — | 201.584 | 201.584 | 213.889 |
| 1024 | 1024 | gpu-values256 | 5 | — | 264.800 | 264.800 | 308.908 |

目标格 auto 共 5 轮，其中 2 轮达到 5 倍。

目标格 auto-reuse 共 5 轮，其中 5 轮达到 5 倍。

[运行计划](plan.csv) · [全部原始样本](samples.csv) · [功能与性能判据](decisions.csv) · [各轮中位数与 P95](rounds.csv) · [各格总体统计](summary.csv)
