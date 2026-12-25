# ExpDesignForge — 作品提交说明

## 好任务

在真实科研实践中，研究团队往往面临从“研究设想”到“可排期、可核查、可安全落地的实验方案”之间的鸿沟：常见基础对话生成的方案通常只停留在笼统步骤罗列，缺少变量操作定义、量程单位与设备绑定，对照组常仅保留单一空白组而缺失阳性基准或重复梯度，预算与机时估算流于拍脑袋，且在预算压缩、机时冲突或候选方案多轮迭代时无法追溯参数变更与可行性边界。

`ExpDesignForge` 面向前瞻性实验方案生成、有限域核验与多版本修订任务，围绕**假设与变量操作化、多臂对照与随机区组、仪器耗材绑定、精确预算与排期窗口、有限参数域及互斥约束、失败止损与审批确认门禁**六大核心环节，将科研输入与设施 SOP 转化为可复算、可同行复核的结构化方案及配套台账，并严格守住前瞻规划的认知边界（不编造已完成开机实验、实时商业报价、EHS/伦理批文或未来实测数据）。

## 好作品

本作品采用完全独立设计的模块化 Python 包架构（`exp_design_forge/` + `bin/protocol_forge.py` + `scripts/run_skill_safe.py`），离线、确定性、标准库优先（可选第三方解析器均做 `ImportError` 安全隔离），并内置四份领域方法参考文档与全新电化学 DoE 合成演示样例：

- **输入发现与多格式摄取（`exp_design_forge/intake_manifest.py`）**：统一支持单文件 `--case`、目录 `--input` 及多案例环境目录，兼容 `.md/.txt/.json/.csv/.tsv/.xlsx/.docx/.pdf` 同级科研材料与 SHA-256 溯源摘要，提取逐字原文引文池。
- **DoE 因素矩阵与精确算术引擎（`exp_design_forge/factor_matrix_engine.py`）**：归一化自变量/因变量/控制变量与有限参数域（`min/max`、`step_size`、硬件/安全/材料三层上限及多参数互斥规则 `mutual_exclusions`）；全程采用 `decimal.Decimal` 执行分项单价或前瞻性设施合同算术（预算余额、机时窗口、预约时段上限）；对多版本候选方案逐一判定可行性并生成逐版前后差异矩阵（`rev1 -> rev2 -> rev3`），坚决拦截越界参数、未校准仪器与单空白对照方案。
- **对照、风险与前瞻边界审计（`exp_design_forge/control_safety_audit.py`）**：构建阴性空白、阳性基准、梯度/中心点重复三类对照与混杂排除映射，输出“触发判据—硬止损—降级路径—升级责任人”五元组风险预案，单列安全/伦理/设备预约/采购/统计功效待确认门禁，并内置前瞻认知越界正则审计。
- **契约绑定与 22 KB 预算守护（`exp_design_forge/contract_binder.py`）**：100% 映射输入 `output_contract` 的扁平键、嵌套对象及路径型产物（同步生成 `protocol_report.md`、`protocol_steps.csv`、`resource_ledger.csv`、`version_diff_matrix.csv` 及契约指定路径文件）；内置无损分级压缩器，硬性保证 `/app/output/result.json <= 22,528 B`。
- **双入口与自检体系（`bin/protocol_forge.py`、`scripts/run_skill_safe.py`）**：提供 `run`、`audit --compact` 与 `selftest` 子命令；`run_skill_safe.py` 保证异常或缺失/空输入下始终写出合法降级 `result.json` 且退出码恒为 `0`。

## 好效果

以下仅陈述本机离线实测结果，不虚构任何平台评测分数：

- **全新电化学合成样例验证（`samples/electrochem_doe_demo/`）**：围绕 NiFe-LDH 析氧催化剂（OER）与 EIS 筛选的三版本方案（含 1850 USD 预算上限、14.0 h 窗口、`MX-CAUSTIC-SEAL` 碱浓度-温度互斥及仪器未校准状态），准确识别 `rev1`（超安全/材料上限、触发互斥、超预算与单空白对照）和 `rev2`（超预算且 RDE 待校准）均不可行，推荐 `rev3_feasible_release`（6 电极、9.0 h、1395.00 USD、四重对照完备），`result.json` 稳定控制在 22 KB 以内且全部契约键与路径产物完整落盘。
- **离线自测与三态健壮性**：内置 `protocol_forge.py selftest` 覆盖正常电化学样例、缺失案例文件（`status=failed`）、空 `{}` 案例（`status=insufficient_input`）、超 22 KB 负载自动压缩与前瞻认知越界检测五项检查；同时通过单包结构合规检查、三态冒烟测试及 16,384-token 本地沙盒端到端回放验证。
- **已知边界**：演示样例为合成数据，仅用于接口与逻辑校验；本 Skill 不联网检索实时报价或文献，亦不替代机构安全、伦理审查与专业生物统计功效计算。
