---
name: lab-protocol-architect-zh
description: 面向科研实验方案生成、约束校核与多版本修订的中文专业技能。当输入提供研究目标、有限参数域、资源价格/机时排期契约及候选方案版本（/input/case.json、task.md 与同级材料）时调用，执行确定性算术预核与专家级方案综合，交付完整绑定 output_contract 且不超过 22,528 字节的 /app/output/result.json 及配套报告与 CSV 台账。完全离线、确定性、恒定退出码 0。
---

# 科研实验方案生成、校核与修订技能

## 定位与适用边界

将科研目标、原始文献/SOP、有限参数区间与前瞻性资源契约转化为可排期、可复核、可执行的实验方案，并完成多版本候选方案的字段级对比与可行性裁决。

- **适用**：需给出可证伪假设、操作化变量、多臂对照与盲法随机化、绑定设备的步骤与参数、精确预算/机时算术、风险止损预案与待确认门控的实验规划任务。
- **不适用**：纯文献综述、实验后统计建模、论文润色翻译、联网查实时报价或替代机构安全/伦理/设备管理正式审批。

## 三步高速执行流（首轮直奔命令，严禁探路与读源码）

> **执行纪律**：禁止运行 `ls`、编写目录遍历脚本或阅读 `/skills/weekly-skill/` 下的 `.py` 源码；优先直接执行下列三步并在终验通过后立即收尾。**严禁第 1 步提前写入空壳 `result.json`**。

1. **第 1 步（首轮必做）：确定性材料解析与算术预核（`inspect`）**
   ```bash
   python3 /skills/weekly-skill/scripts/protocol_orchestrator.py inspect --input /input --work /app/work --out /app/output
   ```
   自动读取 `/input/case.json`、`task.md` 及同级 `.md/.txt/.csv/.tsv/.xlsx/.docx/.pdf`（及多案例 `environment/cases/`），完成 `Decimal` 预算与机时复算、有限参数域/步长/上限/互斥裁决与版本差异比对，写出紧凑简报 `/app/work/plan_dossier.md`（≤6 KB）与 `/app/work/computed_ledger.json`，且绝不预写 `result.json`。
2. **第 2 步：通读简报并直接写出最终交付物**
   并行使用 `read_file` 查阅 `/app/work/plan_dossier.md` 及关键 `/input/` 原始材料（无需读取 `computed_ledger.json` 全文或 `.py` 代码），随后直接用 `write_file` 写出：
   - `/app/output/result.json`：顶层保留 `case_id`、`status`（正常完成设为 `"answered"`）及 `output_contract` 全部键；结合领域科学逻辑充实假设、变量操作定义、多臂对照与盲法/区组随机化、重复分层与功效边界、中期停试规则、步骤排期、风险止损预案与修订论据，并严格沿用第 1 步核实的 `Decimal` 数值；
   - `output_contract` 声明的全部路径型 `.md` 报告文件（CSV 台账可由第 3 步自动生成或同步写出）。
3. **第 3 步：非阻断自动补全与终验（`finalize --autofix`）**
   ```bash
   python3 /skills/weekly-skill/scripts/protocol_orchestrator.py finalize --case /input/case.json --output /app/output/result.json --work /app/work --autofix
   ```
   无损保留模型撰写的全部实质字段，自动补齐遗漏契约键与路径型 `.md`/`.csv` 文件，执行七项自检与前瞻边界核查，若体积超限自动无损压缩至 `<= 22,528` 字节，恒定退出码 `0`。看到 stdout 输出 `"audit_ok": true` 后**立即停止调用工具**，直接向用户汇报简明中文结论。

> 离线兜底与三态冒烟入口：`python3 /skills/weekly-skill/scripts/run_skill_safe.py --case /input/case.json --output /app/output/result.json`（缺失或空输入亦稳定输出降级 JSON 且退出码 0）。

## 核心科学硬约束与状态口径

| 核验维度 | 必须满足的科学标准 | 违规处置 |
|---|---|---|
| 假设与变量 | 每条假设写清自变量、因变量、零假设与可证伪阈值；变量标注角色、操作定义、测量法、单位与边界 | 禁止将预期猜想写成已获事实 |
| 对照与随机化 | 必含阴性/空白对照 + 阳性基准对照 + 条件梯度或中心点重复，逐项说明排除的混杂；给出区组/随机化与盲法策略 | 仅含单一空白对照者不得判为推荐版 |
| 有限参数域 | 严格核验 `[min, max]`、`step_size`、离散集合、硬件/安全/材料上限与 `mutual_exclusions` | 任一越界或互斥即阻断，严禁标为可行 |
| 预算与排期 | `Decimal` 精确复算行成本与总机时；未标价项单列 `unpriced_items`；未给时长写 `null`（`duration_source="not_provided"`） | 超预算或超时间窗须列出精确差额与松弛方案 |
| 重复、功效与停试 | 区分生物学/独立单元重复与技术重复；缺预实验方差时标明功效待统计学专家复核；预设定量止损/停试门限 | 禁止混同技术重复为独立样本 |
| 风险与确认门控 | 每条风险含触发判据、止损规则、回退路径与升级责任人；安全、伦理、排期与采购一律标为待本地确认 | 严禁宣称已执行湿实验或已获批文报价 |

- **诚实状态机**：正常求解完成一律输出 `status="answered"`（`case_status="complete"`），**绝不因常规待确认门控或已被新版本修复的旧版违约而自降为 `"partial"`**；仅当核心输入真实缺失/损坏或所有候选均存在无法调和的硬冲突时，如实输出 `"insufficient_evidence"` 或 `"partial"`。
- **体积与路径纪律**：`/app/output/result.json` 严格 `<= 22,528` UTF-8 字节（详述写 Markdown 报告，明细放 CSV）；严禁输出宿主机绝对路径。

## 渐进式参考文档与合成示例

按需查阅中文规范文档（不必提前全量读取）：
- [实验设计六维核验标准](references/doe_rigor_rubric.md) — 假设、变量、多臂对照、盲法随机化、重复功效与中期停试细则。
- [有限参数域与算术台账规范](references/constraint_ledger_spec.md) — 参数越界/互斥判定、三版本 diff、字典序优选与 `Decimal` 算术公式。
- [输出契约与认知诚实准则](references/contract_epistemic_guide.md) — `output_contract` 全键绑定、三态降级、前瞻边界核查与 22 KB 无损压缩。

合成离线验证示例位于 `samples/zno_spincoat_doe_demo/`（纯合成材料光学示例，非官方测试案例）：
```bash
python3 /skills/weekly-skill/scripts/run_skill_safe.py --case /skills/weekly-skill/samples/zno_spincoat_doe_demo/case.json --output /app/output/result.json
```
