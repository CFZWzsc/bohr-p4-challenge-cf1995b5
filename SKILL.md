---
name: exp-protocol-doe-optimizer
description: 用于依据真实科研材料、前瞻性资源与预约合同及多版本候选方案，执行实验方案生成、有限参数域约束裁剪、十进制预算机时复算与 ARRIVE 2.0 / CONSORT 2025 前瞻合规审计。当输入含 case.json 与科研附件并要求交付带 output_contract 全部键的可执行方案、版本对比表与风险止损预案时触发。
---

# 实验方案因子设计与前瞻约束优化协议

## 核心契约与交付路径（必读）

- **输入位置**：`/input/case.json`、`/input/task.md` 及同级/子目录全部真实科研材料（`.pdf/.xlsx/.docx/.csv/.md/.txt/.json/.yaml`）。严禁凭标签猜内容，必须读真实文件。
- **工作区**：`/app/work/protocol_brief.md`（精炼事实与算术摘要）与 `/app/work/ingested_facts.json`（全量结构化事实与定位锚点）。
- **最终产物（`/app/output/`）**：
  - `/app/output/result.json`：保留 `case_id` 与 `output_contract` 声明的全部顶层键，无损压缩且硬门禁 `<= 21,500 B`。
  - 自动实体化 `output_contract` 声明的全部路径型文件（如 `*.md` 协议报告、`*.csv` 版本差异或预算台账），并附带 `version_comparison.csv`、`resource_budget.csv` 与 `protocol_report.md`。

## 早落盘三步执行闭环（防上下文耗尽）

> **效率铁律**：严禁浪费轮次阅读 `/skills/weekly-skill/scripts/` 源码！直接调用下方 CLI 子命令，在第 2–3 轮内立即产出合法的 `/app/output/result.json` 与全部路径型文件，再基于原文增量深化科学论述。

### 第一步：早落盘基线与精确算术核验（第 1–2 轮）
先读取 `/input/case.json` 与 `/input/task.md`，紧接着立即运行 `oneshot`：
```bash
python3 /skills/weekly-skill/scripts/run_skill.py oneshot --input /input --work /app/work --output /app/output
```
该命令一次性解析全部科研附件、有限参数域（含 `finite_domains`、`material/safety/hardware_ceiling`）、算符型互斥规则、前瞻性资源/按样本计费合同及多版本候选方案，完成 `Decimal` 费用/机时/预约窗口/设备就绪与对照完整性校验，并立即写出 `/app/work/protocol_brief.md`、`/app/output/result.json` 及全部声明路径文件。（如仅需先提取摘要，可单独执行 `intake --input /input --work /app/work`。）

### 第二步：基于原文的深度科学精修（第 3–6 轮）
读取 `/app/work/protocol_brief.md` 及必要的原始科研文献段落，在不篡改已核实算术的前提下，完善 `/app/output/result.json` 与声明的 Markdown 方案报告，确保六大要素与国际规范逐项落地（细则见 `references/arrive_consort_rules.md` 与 `references/prospective_contract_schema.md`）：
1. **可证伪假设与变量操作定义**：每条假设含 `H1 / H0` 与量化证伪判据；变量区分 `independent / dependent / controlled / confounder`，注明测定法、单位与有限域。
2. **完整对照链与混杂排除**：必含阴性/空白/暗对照与阳性/参比对照（多水平因子配梯度臂），逐条说明 `confounder_excluded`。
3. **ARRIVE 2.0 / CONSORT 2025 与 SAMPL 统计规划**：写明区组随机化、编码隐藏与盲法策略（单人台面操作受限时标 `not_applicable` 并补数据审计）、生物学与技术重复分离、功效要素（缺失时标 `not_reported` 并入确认项）及前提检验→精确双侧 `p` 值→效应量与 95% CI→多重校正流程。
4. **设备材料与三版本演化证明**：步骤绑定设备型号、量程、可替代性、前置依赖与并行拓扑；在版本对比中用精确算术说明淘汰版本违规点及选定版本如何全部过关。
5. **风险、止损点与降级路径**：覆盖污染/携带、信号失真/漂移、重复性差、耗材/机时冲突，每条具备定量 `trigger`、`stop_loss`、`fallback` 与升级责任人。
6. **待确认项（`confirmations`）**：安全/危废、伦理/生物安全、设施预约排期、实时报价与货期、统计功效复核，状态统一为 `pending_confirmation` 或 `not_applicable`。

### 第三步：非破坏性封包与硬门禁终审（收尾轮）
```bash
python3 /skills/weekly-skill/scripts/run_skill.py finalize --input /input --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/run_skill.py audit --case /input/case.json --result /app/output/result.json
```
- `finalize` 保留已精修的科学内容，回填缺失契约键、实体化声明路径文件并将 `result.json` 稳定压缩至 `<= 21,500 B`（超限直接判不通过）；`audit` 验证契约完整性、文件存在性、体量硬上限与前瞻诚实性。
- 离线六场景对抗自测：`python3 /skills/weekly-skill/scripts/run_skill.py --selftest`。

## 状态判定与前瞻诚实性红线

| 场景 | `status` 取值 | 处理规则 |
|---|---|---|
| 正常可解案例且存在满足硬约束的方案 | `success` | 严禁因前瞻审批尚未落地而误标 `partial` |
| 全部候选版本存在不可调和硬冲突或关键材料损坏 | `partial` | 列出算术冲突明细、有限域修复建议与缺失清单 |
| 输入目录或 `case.json` 不存在 | `missing_input` | 输出诚实降级结果，退出码 `0` |
| `case.json` 为空对象 `{}` 且无有效材料 | `empty_input` | 输出诚实降级结果，退出码 `0` |

- **三态诚实性**：已证实事实标 `reported`（附 `source_file`、`locator` 与原文引文）；输入未提供一律留 `null` 并标 `not_reported` 记入 `uncertainty`（未定价项单列 `unpriced_items`，未明示机时不猜数）；不适用项标 `not_applicable`。
- **前瞻边界铁律**：组织方资源/价格/预约合同仅属规划情景，严禁写成已发生的湿实验测量结果、已获正式供应商报价或已通过安全/伦理审批。脚本标准输出恒定 `<= 2 KB` 紧凑 JSON。

## 适用边界与交付前核查清单

- **适用/不适用**：适用于真实材料驱动的多版本实验方案生成、算术裁剪与修订追踪；不适用于纯文献综述、事后统计建模、联网询价或替代机构安全/伦理审批。
- **契约字段与路径实体化**：脚本自动兼容 `plan / refinement_summary / versioned_plans / revision_diffs / budget / evidence` 等别名及 `{"type":"path","value":"..."}` 声明；对任意 `.md` / `.csv` 路径键均在 `/app/output/` 下生成同名实体文件并回填相对路径，严禁留空 `null`。
- **终检 5 项**：
  1. 核对 `case_id`、全部 `output_contract` 顶层键与声明路径文件均齐备且非空。
  2. 核对 `/app/output/result.json` 体量 `<= 21,500 B` 且 `audit` 返回 `audit_passed: true`。
  3. 核对各候选版本费用、机时、预约窗口与 `version_comparison.csv` 可由原始合同独立复算。
  4. 核对对照链（含 `confounder_excluded`）、ARRIVE/CONSORT 要素与定量风险止损预案齐全。
  5. 核对 `honesty_violations` 为空，未将前瞻规划写成已发生实验/已获批件，且未混入示例目录内容。
