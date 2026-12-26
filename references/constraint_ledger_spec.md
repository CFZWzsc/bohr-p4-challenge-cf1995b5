# 有限参数域、版本修订与算术台账规范

本文档定义实验方案生成与修订过程中由确定性引擎强制执行的数学核验与候选裁决规则。

## 1. 有限参数域五重门禁

对输入中声明的每一个可控参数及每个候选方案版本的参数赋值，依次执行五项硬校验：

1. **区间边界校验**：检查数值是否满足 $\text{min} \le v \le \text{max}$；若声明了离散允许集 `values`/`levels`，检查 $v \in \text{values}$。
2. **步长网格对齐（`step_size`）**：当定义步长 $s > 0$ 且存在基准下界 $v_{\min}$ 时，以高精度 `Decimal` 核验 $(v - v_{\min}) \bmod s = 0$（允许浮点解析残差 $\le 10^{-9}$）。
3. **三级上限门控**：独立核验 `hardware_ceiling`（仪器物理量程）、`material_ceiling`（样品/基底耐受极限）与 `safety_ceiling`（操作安全红线），超限即记为阻断级违规。
4. **参数互斥矩阵（`mutual_exclusions`）**：解析案例中声明的联合禁区（如高温与易挥发溶剂组合、高转速与高黏度溶胶组合），命中即阻断该候选版本。
5. **设备与关键耗材可用性**：若候选方案依赖标记为 `unavailable`、`maintenance`、`out_of_stock` 或未校准的设备/试剂，禁止将该版本标记为推荐可行版。

## 2. 多版本候选方案比对与字典序裁决

当输入包含多个版本化候选方案（通常为 3 个版本，如 `v1`、`v2`、`v3`）时：

1. **有序归一化**：按版本号自然序排列，扁平化嵌套字段，计算相邻版本对（`v1 -> v2`、`v2 -> v3`）的逐字段变更表（`field`, `from`, `to`），保留完整变更原因与受影响约束。
2. **可行性分级**：
   - `feasible`：零硬约束违约、预算与时间窗均满足、多臂对照完备；
   - `conditional_needs_revision`：无物理/安全硬违约，但存在待补全对照、未定价项或需轻微调参压缩工期；
   - `infeasible`：存在参数越界/上限突破/互斥命中/设备不可用/预算超支或时间窗硬冲突。
3. **字典序优选原则**：优先选择无安全与硬域违约的方案 → 其次满足预算与预约时间窗 → 其次对照与重复完备度最高 → 最后比较成本与机时效率。若全部既有候选均不可行，须输出最小冲突集合与可执行松弛修订建议，而非强行粉饰某一不可行候选。

## 3. 高精度 `Decimal` 预算与排期算术

- 所有金额与机时运算均使用 Python `decimal.Decimal` 执行，避免二进制浮点误差：
  - 耗材/试剂行成本：$\text{line\_cost}_i = \text{quantity}_i \times \text{unit\_price}_i$；
  - 设备机时费用：若单价单位为机时费率且提供 `hours`（或 `booking_hours`），按有效计费口径复算并注明公式；
  - 总成本：$\text{total\_cost} = \sum_{i \in \text{priced}} \text{line\_cost}_i$，与 `budget_limit` 比对得 `variance = budget_limit - total_cost` 与 `within_budget`。
- **未标价项隔离**：缺少单价或数量的条目不估造数值，`line_cost = null`，统一记入 `unpriced_items` 并在总预算说明中注明“不含未标价项”。
- **排期与时间窗核验**：步骤时长仅采集案例明示值，未明示步骤保持 `duration_h = null` 与 `duration_source = "not_provided"`；若给定单窗口通量 `samples_per_window` 与总样本数 $N$，按 $\lceil N / \text{samples\_per\_window} \rceil$ 计算所需预约窗口数，并与 `time_window_h` / `max_windows` 严格比对。
