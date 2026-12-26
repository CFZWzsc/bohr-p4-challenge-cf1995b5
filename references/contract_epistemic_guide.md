# 输出契约、认知诚实与体积控制准则

本文档规范最终交付物 `/app/output/result.json` 及配套文件的契约对齐、状态口径、前瞻性边界核查与 22 KB 体积预算控制。

## 1. `output_contract` 全键绑定与路径产物

1. **顶层强制保留**：
   - `case_id` 必须与 `/input/case.json` 中的 `case_id` 逐字符一致；
   - `/input/case.json -> output_contract` 中声明的**每一个键**都必须出现在 `result.json` 顶层（不得仅藏在嵌套子字典中）；
   - 当契约键为路径规格（如 `{"type": "path", "value": "xxx.md"}` 或 `.csv`/`.json` 路径）时，顶层键值填写该相对路径字符串，且 `/app/output/<value>` 文件必须真实落地并包含完整实质内容。
2. **未映射字段处理**：若输入契约包含完全无输入依据的冷门扩展键，设为 `null` 并在 `contract_notes` 记录 `unmapped_contract_field:<key>`，绝不编造虚假数据填充。
3. **禁止空壳预写**：第 1 步 `inspect` 仅在 `/app/work/` 输出简报与中间核算结果；最终 `/app/output/result.json` 须由综合阶段产出完整内容后，再交由 `finalize --autofix` 执行非阻断校核与补全。

## 2. 诚实三态状态机（严禁正常案例误降级）

| 运行情形 | `status` | `case_status` | 判定条件与动作 |
|---|---|---|---|
| 正常完整求解 | `"answered"` | `"complete"` | 成功读取案例与研究目标，产出可执行方案及核验记录；旧候选版已被新版本修复或常规待确认门控**不触发降级** |
| 输入部分缺失或无解矛盾 | `"partial"` | `"partial"` | 关键附带文档不可读、或所有约束存在无法调和的硬冲突导致无法在不臆造的前提下形成唯一可行版 |
| 案例缺失/损坏/空输入 | `"insufficient_evidence"` | `"input_error"` 或 `"insufficient_evidence"` | `case.json` 不存在、JSON 解析失败、内容为空 `{}` 或完全缺乏研究目标；保持退出码 `0` 且不编造内容 |

## 3. 前瞻规划边界与认知诚实扫描

实验方案设计属于**执行前规划场景**，交付文本（JSON 与 Markdown）必须严格遵守四条边界红线：

1. 不得宣称湿实验/物理测试已经实际完成或已获得未来观测读数；
2. 不得将输入中的前瞻性参考价目写成已签字的商业供应商实时报价或真实库存承诺；
3. 不得宣称已获得机构安全（EHS）、生物安全或伦理委员会（IRB/IACUC）正式批文；
4. 所有引用的参数边界、单价与设备规格必须可追溯至输入文件或明确标记为 `not_provided` / `requires_local_confirmation`。

## 4. `result.json <= 22,528` 字节分级无损压缩

`finalize --autofix` 在写盘前自动检查 `len(json_bytes)`，超过 `22,528` UTF-8 字节时按以下优先级逐级压缩，确保绝不丢失任何契约顶层键与核心核验数值：

1. **L1 紧凑排版**：移除缩进空格（`separators=(",", ":")`）；
2. **L2 去重冗余镜像**：若某核心对象（如 `steps`、`resources`、`risks`、`revision`）已在顶层契约键中完整给出，则 `result` 摘要对象内仅保留紧凑计数/指针，消除双倍体积；
3. **L3 外部报告分流**：将冗长散文论述与大段原始引文完整保留在 `/app/output/experiment_plan_report.md`，`result.json` 内保留精炼摘要与来源锚点；
4. **L4 列表截断保底**：在极端多条目输入下对非契约诊断明细做有序截断并注明 `truncated_count`，保证最终文件严格 `<= 22,528` 字节且 100% 合法 UTF-8 JSON。
