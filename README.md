# GPU American Option

基于 C++ / CUDA 的美式期权批量定价与并行动态规划优化。

CRR binomial-tree pricing on CPU and GPU, with a focus on rolling buffers, memory layout, and batched workloads.

## 当前状态

仓库初始化阶段。尚无已完成的定价实现、正确性测试结果或性能实验结果。

## 项目范围

- 标准美式看涨 / 看跌期权，支持连续股息率。
- CRR 二叉树与逆向动态规划；保留欧式模式用于解析解校验。
- CPU 完整树、CPU 滚动缓冲区、GPU 逐层并行及 GPU 滚动缓冲区。
- 统一双精度基线，配套正确性测试、benchmark 与 profiling。

## 验证口径

- CPU / GPU 对比必须使用相同输入、相同步数和相同精度。
- 双精度绝对差目标为 `1e-8`，指相同步数下 CPU / GPU 实现结果之差，不是相对连续时间理论价格的误差。
- 欧式模式与 Black-Scholes 解析解比较，并单独观察树步数带来的收敛行为。
- 加速比使用同一台机器上的 CPU 基线，明确端到端计时范围。
- 记录实际执行的测试与原始结果；未执行的项目标记为待验证。
- 代表性大批量负载下超过 5 倍吞吐提升属于长期目标，目前没有实测结论。

## 推进顺序

环境确认 → 模型与边界约定 → CPU 基线 → 正确性验证 → GPU 实现 → 性能测量与瓶颈分析。

阶段产物和完成判据见 [项目阶段清单](docs/ROADMAP.md)。

## 文件与备份

源码、文档、实验配置和经过检查的 CSV / JSON / 文本结果纳入 Git。
构建目录、缓存、本地凭据和原始大型 profiling 文件由 `.gitignore` 排除。

GitHub 保存已提交并推送的版本；被忽略的文件和仅留在本地的修改不会自动备份。
原始大型 profiling 文件的单独归档方式将在首次采集前确定。
