---
name: experiment-evidence-workflow
description: 实验方案生成技能：可执行、可核查的实验设计交付
---

# 实验方案生成技能：可执行、可核查的实验设计交付

本技能面向 `/input` 中的实验案例，产出**可执行、可复核的实验方案**：可验证的假设与对照、参数域合规检查、资源与预算台账算术、带降级路径的风险触发器、版本化候选计划的字段级差异，以及离线确定性纯标准库运行。所有数值字段由脚本计算，Agent 只负责运行入口、复核与文字汇报，不手写 `result.json`。

## 入口与运行方式

首选入口是 `run_skill__mb6b1f5.py`；它自动探测环境、保证写盘，并且恒定退出 0。等价入口与自检命令如下：

```bash
# 首选（自动发现环境、保证写盘、恒定退出 0）
python3 /skills/weekly-skill/scripts/run_skill__mb6b1f5.py --case /input/case.json --output /app/output/result.json

# 等价入口
python3 /skills/weekly-skill/scripts/run_skill.py --case /input/case.json --output /app/output/result.json
python3 /skills/weekly-skill/scripts/run_skill.py --input /input --work /app/work --out /app/output

# 自检
python3 /skills/weekly-skill/scripts/check_resu_m23ae70.py --case /input/case.json --result /app/output/result.json
```

支持的输入形式：`--case /input/case.json` 单案例文件；`--case /input` 或 `--input /input` 的目录形式（目录内为 `case.json` 或 `input.json`）；多案例场景下的 `environment/cases/<CASE>/input.json`，含 `interface-example*` 一类接口样例。材料文件（`protocol.md`、`*.txt`、`*.csv`、`*.tsv`、`*.xlsx`、`*.docx`、`*.pdf`）从案例所在目录读取，并落入 `material_documents` 与 `material_tables` 以供溯源。

输出：`/app/output/result.json`、`/app/output/plan_steps.csv`、`/app/output/budget_ledger.csv`；多案例时另生成 `<out>/cases/<case_id>.json`。若输出目录不可写，脚本仍以退出码 0 结束，错误信息写至 stderr。

## 分工边界

- 脚本负责写 `result.json`、`plan_steps.csv`、`budget_ledger.csv` 与 `cases/<case_id>.json`，并计算一切数值字段：成本、合计、`within_budget`、`time_conflict`、时长、版本差异；脚本同时产出 verification 列表与 `verification_passed`。
- Agent 负责调用入口脚本，**不得**手写 `result.json`；可补充假设与对照的领域性文字，但不得改动已核验的数值。
- Agent 需人工复核 `plan_steps.csv` 与 `budget_ledger.csv`；存在 `multi_case` 时逐个确认每个案例已完成；最终只通过正文汇报，不改写机器字段。

## 处理流程（九段，按序执行）

1. **定位目标**：从 `objective/research_goal/goal/question` 读取案例目标，并记录字段路径到 `goal_source`。
2. **归一化参数域与变量**：参数域统一为 `min/max/values/unit/default/source`；变量统一为 role、操作化定义、测量方法、单位、取值范围。
3. **版本差异**：按版本号对 `candidate_plans/plans/versions` 排序，做字段级 diff 写入 `revision`；若无候选计划则 `revision.status=no_prior_version`。
4. **假设与读出**：由因变量派生假设（每个含变量、比较、可否证的判据，含原假设）以及 `readout_criteria` 与验收规则。
5. **固定六步骨架**：依次输出准备、随机化/区组、对照+处理执行、仪器设置/校准、测量、读出与质量控制；时长只取自案例明示的设备时间，否则为 `null` 且 `duration_source=not_provided`。
6. **预算与资源台账**：`line_cost = quantity × unit_price`，`total_cost = Σ line_cost`；未定价条目单独列出且不计入合计；与 `budget_limit`、`time_window_h` 比较后置 `within_budget` 与 `time_conflict`。
7. **风险与确认项**：每条风险给出 trigger、stop-loss 规则与 downgrade path；就安全、伦理、排期、供应商交期、统计功效分别生成待确认项。
8. **核对清单与契约回填**：生成 `validation_checklist`，回填 `output_contract` 中每个顶级键；无法映射的键以 `unmapped_contract_field` 记入 `contract_notes`。
9. **核验**：确认退出码 0 且 `result.json` 可解析，全部 verification 条目通过，数值与案例及材料文件逐项回查；存在 `multi_case` 时打开 `cases/<case_id>.json` 复核。

## result.json 结构契约

`output_contract` 要求的顶级键为 `plan`、`hypotheses`、`steps`、`risks`、`revision`、`budget`，必须全部存在且类型正确。状态枚举固定为 `success / partial / insufficient_input / failed`，`status` 与 `case_status` 语义一致。

```json
{
  "case_id": "…",
  "status": "success",
  "case_status": "success",
  "goal_source": "…",
  "result": {
    "research_question": null,
    "hypotheses": [{"variable": "…", "comparison": "…", "falsification_criteria": "…"}],
    "variables": [{"role": "…", "operational_definition": "…", "measurement_method": "…", "unit": "…", "range": "…"}],
    "controls": [{"…": "说明其排除的混杂因素"}],
    "steps": [{"name": "…", "duration": null, "duration_source": "not_provided", "outputs": ["…"]}],
    "parameters": [{"min": 0, "max": 0, "values": [], "unit": "…", "default": null, "source": "…"}],
    "resources": [{"quantity": 0, "unit_price": 0, "line_cost": 0, "source": "…"}],
    "readout_criteria": {"primary_metric": "…", "acceptance_rule": "…"},
    "risks": [{"trigger": "…", "stop_loss_rule": "…", "downgrade_path": "…"}],
    "confirmations": ["…"],
    "revision": {"status": "no_prior_version", "versions": [], "diffs": []},
    "budget": {"line_cost": 0, "total_cost": 0, "unpriced_items": [], "within_budget": true, "time_conflict": false, "time_window_h": null},
    "validation_checklist": ["…"],
    "plan": {}
  },
  "evidence": {"case_file": "…", "case_sha256": "…", "source_paths": {}, "rules_version": "…"},
  "verification": [],
  "verification_passed": true,
  "uncertainty": [],
  "errors": [],
  "stats": {},
  "contract_notes": [],
  "material_documents": [],
  "material_tables": [],
  "multi_case": []
}
```

## 数值与枚举约束

- 状态字面量只能是 `success / partial / insufficient_input / failed`；`case_status` 与之同义。
- 步骤骨架固定六步且顺序不变，`plan_steps.csv` 的 `line_count` 固定为 6。
- 参数取值不得越出案例给定的 min/max/values；越界须拦截并给出理由。
- `line_cost = quantity × unit_price`，`total_cost = Σ line_cost`；未定价条目计入 `unpriced_items` 而不计入 `total_cost`。
- 缺时长的步骤写 `null`，并置 `duration_source=not_provided`；无候选计划时 `revision.status=no_prior_version`。
- 输出中不得出现 `__pycache__`，结果须确定性可复现。
- `result.json` 体积控制在 21800 UTF-8 字节以内，绝不超过 22528 字节。

## 质量与安全底线

每个假设必须写明变量、比较与可否证判据；每个对照必须说明排除何种混杂因素；每个步骤需带 `duration_source` 与 outputs。资源数量与单价须可溯源至 `resources/materials/equipment/inventory`、案例或材料文件。风险条目缺 trigger、止损或降级路径均视为不完整。安全、伦理、排期、交期与统计功效一律标为待确认，不得代为批准。

缺失事实保留 `null` 并同时记入 `uncertainty` 与 `contract_notes`；不得虚构设备、价格、样本量、审批或测量读数。本技能不联网，不引用供应商报价或最新文献，也不能替代伦理与安全审批或统计学家的功效分析。

## 异常处置

输入缺失、字段无法解析或关键事实不足时，脚本仍退出 0，以 `insufficient_input` 或 `partial` 标注，并把缺口写进 `uncertainty`、`errors` 与 `contract_notes`；仅在无法形成任何可用输出时使用 `status=failed`。契约中找不到落点的键，用字面量 `unmapped_contract_field` 记录，供人工补齐。

## 复核与汇报

跑完入口后确认退出码为 0、`result.json` 可解析、全部 verification 条目通过，并对成本、合计、预算判定、时长与版本差异逐项回查案例与材料；`multi_case` 存在时逐个打开 `cases/<case_id>.json` 核对。最终结论在回复正文中以自然语言说明：状态、假设与对照、版本差异、预算是否在限、待确认项，以及任何缺口。
