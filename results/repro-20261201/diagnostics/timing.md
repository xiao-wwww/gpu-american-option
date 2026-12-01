# CUDA event 与主机端到端时间

原筛选同一原始行的异常为 125/336，最大超出 1.540523 ms，集中于进程 8–25，覆盖全部七种 GPU 方法。代码审查确认两种时长来自同一次调用。主机 steady_clock 从进入定价前计到返回后，CUDA 在同一流记录开始、结束事件，等待结束事件，随后回传根节点、释放临时分配。CSV 汇总没有把不同调用进行配对。

当前显式矩阵的异常为 0/608，最大超出 0.000000 ms。另建独立诊断，节点计算、精度与工作区均沿用原版。仅在诊断路径上用 steady_clock 和 CLOCK_MONOTONIC_RAW 包围 cudaEventRecord(begin) 至 cudaEventSynchronize(end) 返回。其 72 行的 event 超过外层 e2e 为 0/72，最大超出 0.000000 ms；event 超过嵌套主机间隔 0 行，内层 steady_clock 超过外层 steady_clock 0 行。两种嵌套主机时长最大绝对差 1.140969 ms。Linux clocksource 为 `tsc`。首个诊断进程额外采样设备进程显存，诊断样本独立于正式性能样本。

这些记录能检查计时窗口的包含关系。历史异常期间缺少同场双主机时钟和设备时基的独立参考，根因仍未确定。全部样本保留，加速比始终取主机端到端时间。[探针原始数据](timing.csv) · [命令](timing-commands.txt)
