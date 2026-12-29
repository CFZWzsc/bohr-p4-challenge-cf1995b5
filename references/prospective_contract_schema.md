# 前瞻性资源合同、有限参数域与输出契约规范

本参考定义 `scripts/run_skill.py` 在 `intake`、`finalize`、`oneshot` 模式下遵循的算术核验与契约压缩规则。

## 1. 有限参数域与精确十进制算术
- 所有数值校验均通过 `Decimal` 精确运算执行，避免二进制浮点误差。
- 逐一检查每个候选方案版本（如 `v1 / v2 / v3`）：
  1. 连续边界 `[min, max]`、步长网格 `(x - min) % step == 0`、仪器上限 `equipment_ceiling` 及离散允许集 `allowed_values`。
  2. 互斥组合约束（`mutual_exclusions`）：命中禁忌参数组合立即判为硬违规。
  3. 重复数下限（`min_replicates`）与最大运行次数（`max_runs`）。
  4. 成本台账：耗材按 `quantity × unit_price`，设备按机时费率核算，保留逐行算式字符串；缺失单价的条目单列 `unpriced_items` 且 `pricing_status = "not_reported"`，绝不私自补零或估价。
  5. 排期时长：依据步骤关键路径（并行组取最大值，串行累加）或合同机时核算，核对 `time_window_h` 与 `max_booking_hours`；未明示时长记为 `null`。

## 2. 多版本演进矩阵（`v1 -> v2 -> v3`）
- 自动输出相邻版本字段级差异、费用与时长差值，以及每步修订消除的违规项与新引入的违规项。
- 默认选定序号最高且零硬违规的候选版本；仅当全部候选版本均无法满足硬约束时输出 `all_candidates_infeasible: true`、有限域内修复建议，并将状态记为 `partial`。

## 3. 输出契约、三态诚实性与 21.5 KB 无损压缩
- 顶层必须保留与输入一致的 `case_id` 并回填 `output_contract` 声明的全部字段；无法映射的键写 `null` 并于 `contract_notes` 注明 `not_reported`。
- 缺失事实采用三态标记：`reported`（附来源定位与原文引文）、`not_reported`（保留 `null` 并登记 `uncertainty`）、`not_applicable`（当前体系不适用）。
- 正常可解案例在可行版本选定后应标记 `status = "success"`，不得因前瞻审批尚未落地而误判为 `partial`；输入路径缺失记 `missing_input`，空对象记 `empty_input`。
- `result.json` 采用紧凑 UTF-8 序列化（`separators=(",",":")`）与安全去重，严格控制在 `<= 21,500 B`，全程完整保留契约键、引文、定位锚点与核验结论。
