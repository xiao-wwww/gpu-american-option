# 原始 profiling 文件与独立备份

单卡基线 `f1aae4f` 的原始文件仍位于实验机项目下的 `.local/profiles/`。本轮重新打开源文件、读取全部字节并计算 SHA256。10 个 Nsight Systems 报告与 SQLite 数据库均与上一轮清单匹配，8 个采集或诊断日志也已登记。[逐文件路径、字节数、SHA256 与备份状态](../results/delivery/profile-inventory.csv) · [源端回读日志](../results/delivery/profile-readback.txt)

| 范围 | 文件数 | 未压缩字节数 |
| --- | ---: | ---: |
| 五组 `.nsys-rep` 与对应 `.sqlite` | 10 | 2,785,276 |
| 原始采集、NCU 与 Sanitizer 日志 | 8 | 50,795 |
| 完整目录 | 18 | **2,836,071（约 2.70 MiB）** |

当前状态为**源文件校验完成，独立副本待核实**。项目已有记录仅指定实验机上的源目录。GitHub 持有清单、代码与选定的实验记录。备份完整目录时可预留 4 MiB 给当前数据、清单和文件系统开销。原始 profiler 数据和主机日志仅复制到项目获准使用的位置。

在实验机仓库根目录可只读复核源端。收到独立存储位置后，保留采集子目录名，将副本根目录传给同一命令。工具逐文件回读校验，报告缺失、大小或哈希不符，并检查是否直接指向源文件。

```bash
python3 bench/verify_profile_backup.py
python3 bench/verify_profile_backup.py --backup /mounted/approved-location/profiles
```

独立备份验收需登记目标介质或存储服务与源盘的独立性、核验时间、18 项回读结果及访问责任方。目标有既存同名文件时先核对内容，保留有差异的旧版本。仅有另一个目录名、SHA256 或同步任务状态都不足以确认副本可恢复。
