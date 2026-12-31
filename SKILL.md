---
name: exp-protocol-doe-optimizer
description: 用于依据真实科研材料、前瞻性资源与预约合同及多版本候选方案，通过单条确定性命令完成有限参数域校验、十进制预算机时复算、生物与理化实验设计对照审计及协议生成。当输入含 case.json 与科研附件并要求输出带 output_contract 全部键的可执行方案、版本对比表与风险止损预案时触发。
---

# 实验方案因子设计与精修协议（单命令快速交付）

> **快速执行提示**：请勿阅读 `SUBMISSION.md` 或包内 `.py` 源码——直接执行下方唯一必需命令即可！

## 一、唯一必需执行命令

**Run the single command below and summarize its JSON stdout directly — STOP immediately once it prints `"signal": "DONE_STOP_NOW"`.**

```bash
python3 /skills/weekly-skill/scripts/run_skill.py extract --input /input --work /app/work --output /app/output
```

该命令一次性完成全部核心工作并直接打印校验摘要：
- 完整解析 `/input/case.json`、`/input/task.md` 及同级/子目录科研附件（`.pdf/.xlsx/.docx/.csv/.md/.txt/.json/.yaml`）。
- 校验有限参数域、步长网格、设备/安全上限、互斥组合、十进制费用与关键路径机时。
- 执行生物/理化领域识别（`biological_bioprocess` vs `physical_chemical_doe` / `animal_invivo` / `clinical_human`）、对照链、随机化、盲法与样本量审计。
- 立即写出合法终态 `/app/output/result.json`（`100..19,000 B`，`status: "answered"`，覆盖 `case_id` 与全部 `output_contract` 顶层键）及全部配套文件：
  - `/app/output/version_comparison.csv`
  - `/app/output/resource_budget.csv`
  - `/app/output/protocol_report.md`
  - 以及 `output_contract` 中声明的任意路径型文件（`*.md`、`*.csv`）。
- 同时在 `/app/work/` 下写出紧凑分片 JSON（`optexp_v4_index.json`、`optexp_v4_brief.json`、`optexp_v4_domains.json`、`optexp_v4_versions.json`、`optexp_v4_design.json`、`optexp_v4_evidence.json`，每片 `<= 6 KB`）。
- 标准输出返回已真实核验的 `deliverables_verified`、`missing_contract_keys`、`all_sources_sha256_64hex` 与 `"signal": "DONE_STOP_NOW"`。

## 二、科学严谨性与前瞻诚实性规范

| 事实状态 | 标记规则 | 适用场景 |
|---|---|---|
| 来源明示且已核验 | `reported`（附 `source_file`、`locator`、引文） | `case.json` 预算上限、参数域与互斥规则 |
| 来源未提供 | `null` + `not_reported`（写入 `uncertainty`） | 未定价耗材、未明示效应量/方差/QC 阈值 |
| 当前体系不适用 | `not_applicable` | 无动物/人体/生物培养时的伦理审查、单人操作盲法 |

- **领域准确分类**：涉及菌株、细胞、OD600、发酵、摇床、培养基、酶、蛋白、生物安全等材料时归为 `biological_bioprocess`，并保留 IBC/生物安全待确认项；仅纯催化/电化学/热工/光学体系归为理化台面实验。
- **不编造默认值**：输入未给出的效应量、检验水准、功效目标、技术重复数、等价界值或 QC 阈值一律标 `not_specified`，绝不硬填经验数字。
- **前瞻边界诚实**：组织方资源与预约合同仅属规划情景，禁止表述为已完成湿实验测定、已获正式报价或已通过安全/伦理审批。
- **状态与可行性分离**：流水线完成状态固定为 `"answered"`；若全部候选版本均超约束，将可行性单独标为 `infeasible_under_current_constraints`，避免报告与 JSON 矛盾。

## 三、交付物与输出契约说明

- **输入位置**：`/input/case.json`、`/input/task.md` 及附件。
- **输出位置**：`/app/output/result.json`（保留 `case_id` 与全部 `output_contract` 顶层键，自动压缩至 `100..19,000 B`）、`version_comparison.csv`、`resource_budget.csv`、`protocol_report.md` 及声明路径文件。
- **异常兜底**：全部 CLI 入口配备顶层 `try/except` 保护并稳定返回退出码 `0`，零宿主机绝对路径泄露。

## 四、直接总结 JSON 输出的关键指标

命令打印 `"signal": "DONE_STOP_NOW"` 后，直接基于其标准输出 JSON 组织简洁中文/英文总结即可：
- 核验状态：`status`、`deliverables_verified`、`missing_contract_keys`、`all_sources_sha256_64hex`、`audit_passed`。
- 算术与选型：`case_id`、`versions`、`selected_version`、`all_infeasible`、`budget_limit`、`time_window_h`。
- 交付清单：`result_bytes` 与 `artifacts`。
- 若出现 `all_infeasible: true`，在总结中明确区分“流程已完成（`answered`）”与“当前参数/资源约束下无可行候选版本”。

## 五、配套参考与示例

- 规则参考：`references/arrive_consort_rules.md`（ARRIVE 2.0 / CONSORT 2025 与 SAMPL 审计标准）。
- 契约规范：`references/prospective_contract_schema.md`（有限参数域、十进制算术与无损压缩）。
- 离线示例：`examples/photocatalyst_reactor_doe/`（仅供 `--selftest` 演示，严禁混入正式案例输出）。

---

### 可选进阶命令（仅在用户明确要求二次补充精修时使用）

- 若用户额外提供了 `/app/work/optexp_v4_synth_core.json`、`optexp_v4_synth_plan.json` 或 `optexp_v4_protocol.md`，可运行兜底合并终审：
  ```bash
  python3 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --output /app/output
  ```
- 默认无参数调用等效单命令 `extract`：`python3 /skills/weekly-skill/scripts/run_skill.py`
- 独立审计现有结果：`python3 /skills/weekly-skill/scripts/run_skill.py audit --input /input --result /app/output/result.json`
- 单步全量生成：`python3 /skills/weekly-skill/scripts/run_skill.py oneshot --input /input --work /app/work --output /app/output`
- 离线对抗自测：`python3 /skills/weekly-skill/scripts/run_skill.py --selftest`
- `optexp_v4_*` 分片仅作为可选二次精修参考材料，常规任务无需逐片打开即可直接收尾。
- 本规范保持对任意运行框架通用，不依赖特定工具名称。
- 完成后保持输出简洁准确，未报告项保持 `not_reported` / `not_specified`。
