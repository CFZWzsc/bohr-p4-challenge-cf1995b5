# 作品提交说明：四轮分步实验方案因子设计与优化套件（`exp-protocol-doe-optimizer` R0034）

## 一、任务定位与核心挑战

科研实验从研究目标转化为可执行台面方案时，常见痛点集中在四个方面：其一，参数设定超出设备量程或违背离散步长网格；其二，多版本迭代缺乏可独立复算的十进制预算与机时差值证据；其三，对照链、随机化、盲法及统计功效规划不完整；其四，易把前瞻性规划合同误写成已完成的实测结果或已获批的安全/伦理/报价状态。本套件面向真实材料驱动的实验方案生成、参数域约束裁剪与迭代论证场景。

## 二、干净室 Split-Turn（Paradigm 1）架构升级

在原有五模块确定性引擎基础上，本版本新增 `scripts/doe_protocol_studio/split_turn_bridge.py` 并将入口升级为严格的四轮分步协同闭环（零网络依赖、可选依赖均受 `try/except ImportError` 保护、全部 CLI 入口配备顶层异常保护并稳定退出码 `0`）：

1. **Turn-1 确定性分片抽取（`extract`）**：解析 `case.json`、`task.md` 及多格式科研附件，执行有限参数域/互斥组合/十进制费用/关键路径机时校验与设计矩阵审计，以套件专属前缀 `/app/work/optexp_v4_*.json` 写出全部 `<= 6 KB` 分片及索引清单，统一标记 `status: "partial"`。
2. **Turn-2 分片精读**：智能体通过 `read_file` 逐片读取精炼事实，避免单次大文件截断或上下文耗尽。
3. **Turn-3A1 / Turn-3A2 / Turn-3B 轻量一次性综合**：分别以 `write_file` 一次性写出 `<= 4.0 KB` 的 `/app/work/optexp_v4_synth_core.json`（核心结论与 `all_infeasible` 处理）、`<= 4.0 KB` 的 `/app/work/optexp_v4_synth_plan.json`（排序优化计划、对照盲法矩阵、决策门控与定量风险）及 `<= 6.5 KB` 的 `/app/work/optexp_v4_protocol.md`（协议精修论证），严禁循环重写或辅助裁剪脚本。
4. **Turn-4 无损合并与硬门禁终审（`finalize`）**：非破坏性合并 Turn-1 精确算术与 Turn-3 分析成果，交叉校验数值引用与原文引文，彻底清除 `partial` 残留并将 `result.json` 稳定控制在 `100..19,000 B`（终态 `status: "answered"`），过滤任何宿主机路径后输出 `{"ok": true, "signal": "DONE_STOP_NOW"}`。

## 三、模块分工

- `scripts/run_skill.py`：轻量四轮 CLI 入口（支持 `extract` / `intake` / `finalize` / `audit` / `oneshot` / `--selftest`）。
- `scripts/doe_protocol_studio/split_turn_bridge.py`：分片切分器、Turn-3 读取器、数值与引文核验器、`partial` 清除器及安全合并器。
- `scripts/doe_protocol_studio/source_ingestor.py`：多源事实与有限域抽取。
- `scripts/doe_protocol_studio/constraint_arithmetic.py`：`Decimal` 精确约束核验与版本差异矩阵。
- `scripts/doe_protocol_studio/arrive_consort_auditor.py`：ARRIVE 2.0 / CONSORT 2025 与前瞻诚实性审计。
- `scripts/doe_protocol_studio/contract_compiler.py`：契约回填、路径文件实体化与 `<= 20,500 B` 无损压缩。
- `scripts/doe_protocol_studio/selftest_runner.py`：离线对抗与 Split-Turn 端到端自测套件。
