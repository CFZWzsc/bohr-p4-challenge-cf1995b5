# 实验方案生成与优化（challenge-cf1995b5）

Bohrium 2026-12 赛题 `challenge-cf1995b5`（赛道：实验方案设计）的 Skill 包。

## 快速开始

```bash
python3 /skills/weekly-skill/scripts/run_skill_safe.py \
    --case /input/case.json --output /app/output/result.json
python3 /skills/weekly-skill/scripts/run_skill.py --input /input --work /app/work --out /app/output
python3 /skills/weekly-skill/scripts/check_result.py \
    --case /input/case.json --result /app/output/result.json
```

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 用途、输入形态、调用方式、工作流、硬性规则、输出契约、异常处理 |
| `scripts/run_skill_safe.py` | 环境感知安全入口：发现案例、运行求解器、保证 `result.json`、恒定退出 0 |
| `scripts/run_skill.py` | 薄封装，直接调用 `sk_entry.main` |
| `scripts/sk_entry.py` | 方案生成求解器：目标/变量/参数/资源/版本归一化，假设与对照，步骤，预算，修订记录 |
| `scripts/lib/case_shell.py` | 多案例运行壳：案例发现、材料注入、verification、scoring 对齐、降级结果 |
| `scripts/lib/env_probe.py` | 运行时 `environment/` 发现（resources.yaml、common/*、cases/*/input.json、*scoring*） |
| `scripts/material_io.py` | 无第三方依赖的 CSV/TSV/XLSX/DOCX/PDF 读取 |
| `scripts/check_result.py` | 结果自检：契约键、步骤与风险完整性、verification |
| `references/plan_checklist.md` | 方案自检清单模板 |
| `examples/demo-case/case.json` | 合成演示输入，非正式案例 |
| `examples/demo-output/result.json` | 合成演示输出，已标注为示例 |
| `environment/resources.yaml` | 评估器资源清单与体积约束 |

## 支持的输入形态

1. 单个案例文件：`--case /input/case.json`。
2. 案例目录：`--case /input` 或 `--input /input`（`case.json` / `input.json` 及同级材料）。
3. 环境多案例：`environment/cases/<CASE>/input.json`（含名称含 `interface-example` 的资源）。
   全部案例都会求解；`result.json` 保留平台 `--case` 指向的案例，其余写入 `<out>/cases/<case_id>.json`，
   并在 `result.json.multi_case` 给出摘要。

案例目录中的 `protocol.md`、`*.txt`、`*.csv`、`*.tsv`、`*.xlsx`、`*.docx`、`*.pdf` 会被读入；
若案例本身没有资源清单，材料表格会作为 `resources` 注入。

## 输出

`result.json`（顶层含 `case_id`、`status`、`case_status`、`output_contract` 的每个键、`result`、
`evidence`、`uncertainty`、`errors`、`stats`、`contract_notes`、`verification`）、
`plan_steps.csv`（步骤台账）、`budget_ledger.csv`（资源与预算台账）。

`result` 内含 `research_question / hypotheses / variables / controls / steps / parameters /
resources / readout_criteria / risks / confirmations / revision / budget / validation_checklist / plan`。

## 方法要点

- 参数建议严格限制在案例给出的有限参数域内；越界拦截并说明依据。
- 假设同时给出变量、比较对象与可证伪判据；对照说明排除哪类混杂。
- 步骤时长只取案例明示的设备机时，否则 `null` 且 `duration_source=not_provided`。
- 预算算术 `line_cost = quantity × unit_price`、`total_cost = Σ line_cost`，未定价项单列。
- 候选方案按版本排序并做字段级 diff，写入 `revision`。
- 风险必须有触发条件、止损规则与降级路径；安全/伦理/排期/货期/统计功效一律标为待确认。
- 仅 Python 标准库、离线、确定性；缺失事实保持 `null` 并写入 `uncertainty`。

## 验证记录（本包自测）

| 场景 | 结果 |
|---|---|
| `examples/demo-case/case.json` | 退出码 0；`status=success`；6 步、5 条风险；`check_result.py` PASS；`verification_passed=true` |
| `environment/cases/*/input.json`（2 例） | 退出码 0；两例均求解并写入 `cases/`，`multi_case` 列出摘要 |
| 缺失案例文件 | 退出码 0；写 `status=insufficient_input` 的结构化结果 |
| 空案例 `{}` | 退出码 0；写 `status=insufficient_input` 的结构化结果 |

## 限制

- 不做 OCR；扫描件无法提取文本时记入 `uncertainty`。
- 不联网；不查供应商报价、货期或文献。
- 不编造未给出的设备、价格、样本量、审批状态或测量数据。

## GitHub 加分项

题面中 GitHub 公开链接为 +5 附加分；本轮按用户指示未同步，因此包内不含 `GITHUB_URL.txt`，
该 5 分主动放弃。

## GitHub 公开作品链接（题面 +5 分）

- 题面规则：提交本题作品的 GitHub 公开链接，评审无需登录即可打开并找到本次提交的作品，得 5 分；
  缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。
- 本轮状态：按操作者要求，本轮**不执行 GitHub 同步**，因此本项暂计 0 分；提交目录中**不放**
  `GITHUB_URL.txt`，避免提交一个无法访问的链接。
- 后续获取加分的操作路径：
  1. 将本目录（`tracks/experiment/challenges/challenge-cf1995b5/06_code/submission`）发布到公开 GitHub 仓库；
  2. 在提交目录根路径新增 `GITHUB_URL.txt`，第一行写仓库/目录链接，需要时第二行写本次提交目录中的相对文件路径；
  3. 用未登录的浏览器窗口打开一次确认可访问；
  4. 重新提交本题即可获得该 5 分。

<!-- workflow notes 20261228092058 -->
