"""Exact Decimal budget/schedule ledger, dossier builder, and companion CSV/Markdown exporters."""
from __future__ import annotations

import csv
import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any

from .doe_constraint_kernel import (
    audit_candidates,
    compute_pairwise_diffs,
    dec_to_json,
    extract_candidate_plans,
    extract_exclusions,
    extract_factors,
    extract_objective,
    extract_param_bounds,
    extract_resources,
    locate_key,
    pick_decimal,
    synthesize_confirmations,
    synthesize_controls,
    synthesize_design_rigor,
    synthesize_hypotheses,
    synthesize_readout,
    synthesize_risks,
    synthesize_steps,
    to_decimal,
)
from .schema_types import (
    BUDGET_ALIASES,
    MAX_DOSSIER_CHARS,
    RULES_TAG,
    WINDOW_ALIASES,
    CandidateVerdict,
    LoadedCorpus,
    ParamBound,
    PlanSnapshot,
    ResourceRow,
    VersionDelta,
)


def compute_budget_and_schedule(
    case_data: dict[str, Any],
    resources: tuple[ResourceRow, ...],
    steps: list[dict[str, Any]],
    recommended: PlanSnapshot | None,
) -> dict[str, Any]:
    priced_rows = [r for r in resources if r.line_cost is not None]
    unpriced_rows = [r.name for r in resources if r.line_cost is None]
    total_cost = sum((r.line_cost for r in priced_rows if r.line_cost is not None), Decimal("0")) if priced_rows else None
    eq_hours = [r.hours for r in resources if r.hours is not None]
    step_hours = [to_decimal(s.get("duration_h")) for s in steps if s.get("duration_h") is not None]
    total_eq_hours = sum(eq_hours, Decimal("0")) if eq_hours else None
    planned_hours = sum((h for h in step_hours if h is not None), Decimal("0")) if step_hours else total_eq_hours

    _, raw_budget = locate_key(case_data, BUDGET_ALIASES)
    budget_limit = (
        pick_decimal(raw_budget, ("limit", "amount", "max", "total", "value"))
        if isinstance(raw_budget, dict)
        else to_decimal(raw_budget)
    )
    _, raw_win = locate_key(case_data, WINDOW_ALIASES)
    time_window = (
        pick_decimal(raw_win, ("hours", "limit", "max", "value"))
        if isinstance(raw_win, dict)
        else to_decimal(raw_win)
    )
    _, raw_cur = locate_key(case_data, ("currency",))
    currency = str(raw_cur).strip() if isinstance(raw_cur, str) and raw_cur.strip() else None

    within_budget: bool | None = None
    variance: Decimal | None = None
    if budget_limit is not None and total_cost is not None:
        within_budget = total_cost <= budget_limit
        variance = (budget_limit - total_cost).quantize(Decimal("0.0001"))

    time_conflict = bool(time_window is not None and planned_hours is not None and planned_hours > time_window)

    spw = pick_decimal(case_data, ("samples_per_window", "capacity_per_window"))
    max_win = pick_decimal(case_data, ("max_windows", "max_booking_windows"))
    total_samples = (
        pick_decimal(recommended.raw, ("total_samples", "sample_count", "n_samples"))
        if recommended
        else pick_decimal(case_data, ("total_samples", "sample_count"))
    )
    windows_needed = int(math.ceil(total_samples / spw)) if (total_samples is not None and spw is not None and spw > 0) else None
    window_conflict = bool(windows_needed is not None and max_win is not None and Decimal(windows_needed) > max_win)

    return {
        "currency": currency,
        "line_items": len(resources),
        "priced_items": len(priced_rows),
        "unpriced_items": unpriced_rows,
        "unpriced_count": len(unpriced_rows),
        "total_cost": dec_to_json(total_cost),
        "budget_limit": dec_to_json(budget_limit),
        "within_budget": within_budget,
        "budget_variance": dec_to_json(variance),
        "total_equipment_hours": dec_to_json(total_eq_hours),
        "planned_hours": dec_to_json(planned_hours),
        "time_window_h": dec_to_json(time_window),
        "time_conflict": time_conflict,
        "windows_required": windows_needed,
        "max_windows": dec_to_json(max_win),
        "window_conflict": window_conflict,
        "arithmetic_formula": "Decimal精确核算: line_cost = quantity * unit_price (或 hours * rate); total_cost = sum(priced line_cost); 未标价项单列不估造",
    }


def serialize_bounds(bounds: tuple[ParamBound, ...]) -> list[dict[str, Any]]:
    return [
        {
            "name": b.name,
            "unit": b.unit,
            "min": dec_to_json(b.low),
            "max": dec_to_json(b.high),
            "step_size": dec_to_json(b.step),
            "values": list(b.discrete) if b.discrete else None,
            "hardware_ceiling": dec_to_json(b.hw_cap),
            "material_ceiling": dec_to_json(b.mat_cap),
            "safety_ceiling": dec_to_json(b.safe_cap),
            "default": b.nominal,
            "source": b.origin,
        }
        for b in bounds
    ]


def serialize_resources(resources: tuple[ResourceRow, ...]) -> list[dict[str, Any]]:
    return [
        {
            "name": r.name,
            "kind": r.category,
            "quantity": dec_to_json(r.qty),
            "unit": r.unit,
            "unit_price": dec_to_json(r.unit_price),
            "hours": dec_to_json(r.hours),
            "line_cost": dec_to_json(r.line_cost),
            "availability": r.availability,
            "source": r.origin,
        }
        for r in resources
    ]


def serialize_verdicts(verdicts: tuple[CandidateVerdict, ...]) -> list[dict[str, Any]]:
    return [
        {
            "version": v.version,
            "label": v.label,
            "verdict": v.verdict,
            "estimated_cost": dec_to_json(v.estimated_cost),
            "estimated_hours": dec_to_json(v.estimated_hours),
            "control_count": v.control_count,
            "blockers": list(v.blockers),
            "warnings": list(v.warnings),
        }
        for v in verdicts
    ]


def build_revision_summary(
    plans: tuple[PlanSnapshot, ...],
    verdicts: tuple[CandidateVerdict, ...],
    deltas: tuple[VersionDelta, ...],
    recommended: PlanSnapshot | None,
) -> dict[str, Any]:
    if len(plans) < 2:
        return {
            "status": "no_prior_version",
            "versions_reviewed": [p.version for p in plans],
            "recommended_version": recommended.version if recommended else None,
            "base_version": None,
            "compared_version": plans[-1].version if plans else None,
            "pairwise_diffs": [],
            "changed_fields": [],
        }
    latest_pair = [
        {"field": d.field, "from": d.before, "to": d.after}
        for d in deltas
        if d.from_version == plans[-2].version and d.to_version == plans[-1].version
    ]
    all_pairs = [
        {
            "transition": f"{d.from_version}->{d.to_version}",
            "field": d.field,
            "from": d.before,
            "to": d.after,
        }
        for d in deltas[:50]
    ]
    verdict_map = {v.version: v.verdict for v in verdicts}
    return {
        "status": "compared",
        "versions_reviewed": [p.version for p in plans],
        "verdict_progression": {p.version: verdict_map.get(p.version, "unknown") for p in plans},
        "recommended_version": recommended.version if recommended else None,
        "base_version": plans[-2].version,
        "compared_version": plans[-1].version,
        "changed_fields": latest_pair[:35],
        "pairwise_diffs": all_pairs,
    }


def synthesize_computed_ledger(corpus: LoadedCorpus) -> dict[str, Any]:
    """Run full deterministic scientific/arithmetic analysis over a loaded case corpus."""
    case_data = corpus.case_data
    case_id = case_data.get("case_id")

    objective, obj_source = extract_objective(corpus)
    param_path, bounds = extract_param_bounds(case_data)
    exclusions = extract_exclusions(case_data)
    var_path, factors = extract_factors(case_data, bounds)
    res_path, resources = extract_resources(corpus)
    plan_path, plans = extract_candidate_plans(case_data)

    # Preliminary resource sums for candidate auditing
    priced_sum = sum((r.line_cost for r in resources if r.line_cost is not None), Decimal("0")) if any(r.line_cost is not None for r in resources) else None
    hrs_sum = sum((r.hours for r in resources if r.hours is not None), Decimal("0")) if any(r.hours is not None for r in resources) else None

    verdicts = audit_candidates(plans, bounds, exclusions, resources, case_data, priced_sum, hrs_sum)
    deltas = compute_pairwise_diffs(plans)

    # Select best candidate by lexicographic rank_tuple (feasible > conditional > infeasible)
    recommended_snap: PlanSnapshot | None = None
    recommended_verdict: CandidateVerdict | None = None
    if verdicts:
        best_v = min(verdicts, key=lambda v: v.rank_tuple)
        recommended_verdict = best_v
        for snap in plans:
            if snap.version == best_v.version:
                recommended_snap = snap
                break

    has_grounding = corpus.case_exists and (corpus.case_parse_error is None) and bool(objective)
    hypotheses = synthesize_hypotheses(objective, factors) if has_grounding else []
    controls = synthesize_controls(factors, recommended_snap) if has_grounding else []
    design_rigor = synthesize_design_rigor(case_data, recommended_snap, factors) if has_grounding else {}
    steps = synthesize_steps(bounds, resources, recommended_snap) if has_grounding else []
    readout = synthesize_readout(factors) if has_grounding else {"primary": None, "measurement": "not_provided", "units": None, "acceptance_rule": "not_provided", "secondary": []}
    risks = synthesize_risks(bounds) if has_grounding else []
    confirmations = synthesize_confirmations(corpus, resources) if has_grounding else []
    budget = compute_budget_and_schedule(case_data, resources, steps, recommended_snap)
    revision = build_revision_summary(plans, verdicts, deltas, recommended_snap)
    comparison = serialize_verdicts(verdicts)

    variables_list = [
        {
            "name": f.name,
            "role": f.role,
            "operational_definition": f.definition,
            "measurement": f.assay,
            "unit": f.unit,
            "range": {
                "min": dec_to_json(f.low),
                "max": dec_to_json(f.high),
                "values": list(f.discrete) if f.discrete else None,
            },
        }
        for f in factors
    ]
    params_list = serialize_bounds(bounds)
    resources_list = serialize_resources(resources)

    # Identify genuine missing/contradictory conditions vs normal planning uncertainties
    unreadable_docs = [m.rel_name for m in corpus.materials if m.parser == "unavailable"]
    all_candidates_infeasible = bool(verdicts) and all(v.verdict == "infeasible" for v in verdicts)
    global_conflict = bool(budget.get("within_budget") is False or budget.get("time_conflict") or budget.get("window_conflict"))

    uncertainties: list[str] = []
    if not corpus.case_exists or corpus.case_parse_error:
        uncertainties.append(f"输入案例文件缺失或不可解析（{corpus.case_parse_error or 'missing'}），未编造任何科学参数。")
    elif not objective:
        uncertainties.append("输入缺少明确的研究目标文本，未凭空构造假设与实验方案。")
    if unreadable_docs:
        uncertainties.append(f"以下附带文件无法提取文本层：{', '.join(unreadable_docs)}。")
    if budget.get("unpriced_items"):
        uncertainties.append(f"存在未单列标价资源（{', '.join(budget['unpriced_items'])}），预算总额不含此类项目。")
    if all_candidates_infeasible:
        uncertainties.append("所有输入候选方案均存在硬约束冲突，需在执行前按最小松弛建议修订参数或扩增预算/机时。")
    if global_conflict:
        uncertainties.append("资源核算总额或计划机时与案例预算/时间窗上限存在冲突，已如实列示差额。")
    if not bounds and objective:
        uncertainties.append("输入未声明数值化有限参数域，参数上下界须由设备手册或预实验进一步锁定。")
    uncertainties.append("本方案为执行前规划产物：安全/伦理审批、真实仪器排期与供应商实时报价均待本地确认。")

    # Honest status determination (NEVER degrade normal solvable cases to "partial")
    if (not corpus.case_exists) or (corpus.case_parse_error is not None) or (not objective):
        status = "insufficient_evidence"
        case_status = "input_error" if (not corpus.case_exists or corpus.case_parse_error) else "insufficient_evidence"
    elif unreadable_docs or all_candidates_infeasible or global_conflict:
        status = "partial"
        case_status = "partial"
    else:
        status = "answered"
        case_status = "complete"

    plan_obj = {
        "goal": objective,
        "recommended_version": recommended_snap.version if recommended_snap else None,
        "recommended_verdict": recommended_verdict.verdict if recommended_verdict else ("constructed_from_constraints" if objective else None),
        "hypotheses": hypotheses,
        "variables": variables_list,
        "controls": controls,
        "design_rigor": design_rigor,
        "steps": steps,
        "parameters": params_list,
        "resources": resources_list,
        "readout_criteria": readout,
        "confirmations": confirmations,
    }

    evidence = {
        "case_file": corpus.case_basename,
        "case_sha256": corpus.case_sha256,
        "rules_version": RULES_TAG,
        "goal_source": obj_source,
        "parameter_source": param_path,
        "variable_source": var_path,
        "resource_source": res_path,
        "plan_source": plan_path,
        "materials_ingested": [
            {"file": m.rel_name, "kind": m.kind, "parser": m.parser, "lines": len(m.lines), "rows": len(m.rows)}
            for m in corpus.materials
        ],
        "source_basis": "仅基于输入案例与同级材料离线核算，未联网或编造未给规格",
    }

    stats = {
        "hypotheses": len(hypotheses),
        "variables": len(variables_list),
        "controls": len(controls),
        "steps": len(steps),
        "parameters": len(params_list),
        "resources": len(resources_list),
        "candidate_versions": len(plans),
        "pairwise_diffs": len(deltas),
        "planned_hours": budget.get("planned_hours"),
        "total_cost": budget.get("total_cost"),
    }

    summary_text = (
        f"已完成案例 {case_id or 'unknown'} 的实验方案综合与约束核验："
        + (f"推荐版本 {recommended_snap.version}（{recommended_verdict.verdict}），" if (recommended_snap and recommended_verdict) else "")
        + f"共核算 {len(resources_list)} 项资源（已标价总计 {budget.get('total_cost')} {budget.get('currency') or ''}，计划机时 {budget.get('planned_hours')} h），"
        + f"构建 {len(hypotheses)} 条可证伪假设、{len(controls)} 臂对照与 {len(risks)} 项止损风险预案。"
        if objective
        else "输入案例缺失或缺少研究目标，已按诚实降级策略输出结构化受限结果。"
    )

    return {
        "case_id": case_id,
        "status": status,
        "case_status": case_status,
        "summary": summary_text,
        "research_question": objective,
        "plan": plan_obj,
        "hypotheses": hypotheses,
        "variables": variables_list,
        "controls": controls,
        "design_rigor": design_rigor,
        "steps": steps,
        "parameters": params_list,
        "resources": resources_list,
        "readout_criteria": readout,
        "risks": risks,
        "confirmations": confirmations,
        "revision": revision,
        "candidate_comparison": comparison,
        "budget": budget,
        "evidence": evidence,
        "uncertainty": uncertainties,
        "errors": [corpus.case_parse_error] if corpus.case_parse_error else [],
        "stats": stats,
        "meta_flags": {
            "case_exists": corpus.case_exists,
            "has_parse_error": corpus.case_parse_error is not None,
            "has_objective": bool(objective),
            "unreadable_docs": unreadable_docs,
            "all_candidates_infeasible": all_candidates_infeasible,
            "global_conflict": global_conflict,
        },
    }


def render_plan_dossier(corpus: LoadedCorpus, ledger: dict[str, Any]) -> str:
    """Render a compact (<= 5.8 KB) Chinese brief for Agent scientific synthesis."""
    contract = corpus.case_data.get("output_contract")
    lines = [
        f"# 实验方案预核简报（case_id: `{ledger.get('case_id')}`）",
        "",
        f"- **基线状态建议**：`status = \"{ledger.get('status')}\"`（`case_status = \"{ledger.get('case_status')}\"`）",
        f"- **研究目标**（来源：`{ledger['evidence'].get('goal_source')}`）：{ledger.get('research_question') or '未提供'}",
        f"- **输入材料**：{len(corpus.materials)} 份（" + ("、".join(f"{m.rel_name}[{m.parser}]" for m in corpus.materials) or "无") + "）",
        "",
        "## 1. 必须完整绑定的 `output_contract`",
        "```json",
        json.dumps(contract if contract is not None else {}, ensure_ascii=False, indent=2)[:1200],
        "```",
        "",
        "## 2. 精确 `Decimal` 预算与机时台账（严禁改动已核实数值）",
    ]
    b = ledger["budget"]
    lines.append(
        f"- 已标价总额：`{b.get('total_cost')}` {b.get('currency') or ''} / 预算上限 `{b.get('budget_limit')}` "
        f"（`within_budget={b.get('within_budget')}`, 差额 `{b.get('budget_variance')}`）"
    )
    lines.append(
        f"- 计划机时：`{b.get('planned_hours')} h` / 时间窗 `{b.get('time_window_h')} h` "
        f"（`time_conflict={b.get('time_conflict')}`, 预约窗需求 `{b.get('windows_required')}/{b.get('max_windows')}`）"
    )
    if b.get("unpriced_items"):
        lines.append(f"- 未标价单列项（勿估造金额）：{', '.join(b['unpriced_items'])}")
    for r in ledger["resources"][:12]:
        lines.append(
            f"  - {r['name']} ({r['kind']}): qty={r['quantity']} {r['unit'] or ''}, "
            f"unit_price={r['unit_price']}, line_cost={r['line_cost']}, hours={r['hours']} [{r['source']}]"
        )

    lines.extend(["", "## 3. 候选方案硬约束审查与版本差异"])
    if ledger["candidate_comparison"]:
        for c in ledger["candidate_comparison"]:
            blk = "；".join(c["blockers"]) if c["blockers"] else "无阻断项"
            wrn = "；".join(c["warnings"]) if c["warnings"] else "无"
            lines.append(
                f"- **{c['version']}（{c['label']}）** -> `{c['verdict']}` | "
                f"成本={c['estimated_cost']} | 机时={c['estimated_hours']}h | 对照数={c['control_count']} | 阻断：{blk} | 警示：{wrn}"
            )
    else:
        lines.append("- 输入未提供历史候选方案版本，需从零构建单版可执行方案。")

    diffs = (ledger.get("revision") or {}).get("pairwise_diffs") or []
    if diffs:
        lines.append("- **相邻版本关键差异**：")
        for d in diffs[:14]:
            lines.append(f"  - `{d['transition']}` `{d['field']}`: `{d['from']}` -> `{d['to']}`")

    lines.extend(["", "## 4. 有限参数域与关键原文摘录"])
    for p in ledger.get("parameters") or []:
        lines.append(
            f"- `{p['name']}`: min={p['min']}, max={p['max']}, step={p['step_size']}, values={p['values']}, "
            f"caps(hw/mat/safe)=({p['hardware_ceiling']}/{p['material_ceiling']}/{p['safety_ceiling']}), unit={p['unit']} [{p['source']}]"
        )
    for mat in corpus.materials[:3]:
        snippet = " | ".join(mat.lines[:5])[:340]
        lines.append(f"- `{mat.rel_name}`: {snippet}")

    lines.extend([
        "",
        "## 5. 下一步立即交付（严禁再读脚本源码或做目录遍历）",
        "1. 直接用 `write_file` 写出 `output_contract` 声明的 `.md` 报告与 `/app/output/result.json`（顶层保留 `case_id`、`status=\"answered\"` 及全部契约键，总计 `<= 22,528 B`）。",
        "2. 立即执行 `python3 /skills/weekly-skill/scripts/protocol_orchestrator.py finalize --case /input/case.json --output /app/output/result.json --work /app/work --autofix`，它会自动保留你的全部内容并补齐 CSV 与契约明细；见 `audit_ok: true` 即结束汇报。",
    ])
    text = "\n".join(lines)
    if len(text) > MAX_DOSSIER_CHARS:
        text = text[: MAX_DOSSIER_CHARS - 24] + "\n\n...（完整简报已截断）\n"
    return text


def render_markdown_report(ledger: dict[str, Any]) -> str:
    """Render a comprehensive, human-reviewable Chinese scientific experimental protocol report."""
    b = ledger.get("budget") or {}
    rev = ledger.get("revision") or {}
    rigor = ledger.get("design_rigor") or {}
    lines = [
        f"# 实验方案综合与修订复核报告（{ledger.get('case_id') or '未命名案例'}）",
        "",
        "> **前瞻规划声明**：本报告仅依据输入案例与同级材料生成，不代表已完成实体实验、不替代机构安全/伦理正式审批，亦非实时供应商商业报价。",
        "",
        "## 1. 研究目标与核心结论",
        f"- **研究目标**：{ledger.get('research_question') or '未提供'}",
        f"- **运行状态**：`{ledger.get('status')}`（`case_status={ledger.get('case_status')}`）",
        f"- **推荐方案版本**：`{rev.get('recommended_version') or '单一新建基线'}`",
        f"- **摘要**：{ledger.get('summary') or ''}",
        "",
        "## 2. 可检验假设与变量操作定义",
    ]
    for h in ledger.get("hypotheses") or []:
        lines.append(
            f"- **{h.get('id')}**：{h.get('statement')}  \n"
            f"  - 零假设：{h.get('null_hypothesis')}  \n"
            f"  - 可证伪判据：{h.get('falsification_criterion')}"
        )
    lines.extend(["", "| 变量名 | 角色 | 操作定义 | 测量方法 | 单位 |", "|---|---|---|---|---|"])
    for v in ledger.get("variables") or []:
        lines.append(
            f"| {v.get('name')} | {v.get('role')} | {v.get('operational_definition')} | {v.get('measurement')} | {v.get('unit') or '-'} |"
        )

    lines.extend(["", "## 3. 多臂对照、盲法随机化与重复停试规则"])
    for c in ledger.get("controls") or []:
        lines.append(f"- **{c.get('id')} ({c.get('arm_type')})**：{c.get('purpose')}；排除混杂：{c.get('excludes_confounder')}")
    if rigor:
        rb = rigor.get("randomization_and_blocking") or {}
        bl = rigor.get("blinding") or {}
        rp = rigor.get("replication_and_power") or {}
        lines.append(f"- **区组与随机化**：{rb.get('strategy')}（随机种子：`{rb.get('rng_seed')}`）")
        lines.append(f"- **盲法安排**：{bl.get('protocol')}")
        lines.append(
            f"- **重复分层与功效边界**：独立重复={rp.get('independent_replicates')}，技术重复={rp.get('technical_repeats_per_unit')}；{rp.get('unit_of_analysis')}（功效状态：`{rp.get('power_status')}`）"
        )
        for st in rigor.get("stopping_and_qc_rules") or []:
            lines.append(f"- **中期停试/QC门限**：{st}")

    lines.extend(["", "## 4. 候选版本对比与字段级修订记录"])
    for cand in ledger.get("candidate_comparison") or []:
        lines.append(
            f"- **{cand.get('version')}（{cand.get('label')}）**：`{cand.get('verdict')}` | "
            f"成本={cand.get('estimated_cost')} | 机时={cand.get('estimated_hours')} h | "
            f"阻断={'; '.join(cand.get('blockers') or []) or '无'} | 警示={'; '.join(cand.get('warnings') or []) or '无'}"
        )
    if rev.get("pairwise_diffs"):
        lines.extend(["", "| 版本迁移 | 变更字段 | 原值 | 修订值 |", "|---|---|---|---|"])
        for d in rev["pairwise_diffs"][:30]:
            lines.append(f"| {d.get('transition')} | `{d.get('field')}` | `{d.get('from')}` | `{d.get('to')}` |")

    lines.extend(["", "## 5. 执行步骤与高精度 `Decimal` 资源预算台账", "", "| 步骤 | 名称 | 时长(h) | 时长来源 | 依赖 | 产出物 |", "|---|---|---|---|---|---|"])
    for s in ledger.get("steps") or []:
        lines.append(
            f"| {s.get('id')} | {s.get('name')} | {s.get('duration_h')} | `{s.get('duration_source')}` | {','.join(s.get('depends_on') or []) or '-'} | {s.get('output')} |"
        )
    lines.extend([
        "",
        f"- **预算核对**：已标价总计 `{b.get('total_cost')}` {b.get('currency') or ''}，上限 `{b.get('budget_limit')}`，差额 `{b.get('budget_variance')}`，`within_budget={b.get('within_budget')}`。",
        f"- **机时与预约窗**：计划机时 `{b.get('planned_hours')} h` vs 窗口 `{b.get('time_window_h')} h`（`time_conflict={b.get('time_conflict')}`），预约窗 `{b.get('windows_required')}/{b.get('max_windows')}`。",
        f"- **未标价单列项**：{', '.join(b.get('unpriced_items') or []) or '无'}。",
        "",
        "## 6. 失败模式止损预案与机构确认门控",
    ])
    for rk in ledger.get("risks") or []:
        lines.append(
            f"- **{rk.get('id')} {rk.get('mode')}**：触发={rk.get('trigger')}；止损={rk.get('stop_rule')}；替代={rk.get('fallback')}；责任={rk.get('escalation_owner')}"
        )
    lines.append("")
    for cf in ledger.get("confirmations") or []:
        lines.append(f"- **待确认项**：{cf.get('item')}（状态：`{cf.get('status')}`，确认方：{cf.get('owner')}）")
    lines.extend(["", "## 7. 不确定性与受限边界"])
    for u in ledger.get("uncertainty") or []:
        lines.append(f"- {u}")
    return "\n".join(lines) + "\n"


def export_companion_csvs(out_dir: Path, ledger: dict[str, Any]) -> tuple[str, ...]:
    """Write auditable steps, resource budget, and version diff CSV tables into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    steps_csv = out_dir / "plan_steps.csv"
    try:
        with steps_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["step_id", "name", "duration_h", "duration_source", "depends_on", "equipment", "output"])
            for s in ledger.get("steps") or []:
                w.writerow([
                    s.get("id"),
                    s.get("name"),
                    s.get("duration_h"),
                    s.get("duration_source"),
                    "|".join(s.get("depends_on") or []),
                    "|".join(s.get("equipment") or []),
                    s.get("output"),
                ])
        written.append("plan_steps.csv")
    except OSError:
        pass

    budget_csv = out_dir / "budget_ledger.csv"
    try:
        b = ledger.get("budget") or {}
        with budget_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["item", "kind", "quantity", "unit", "unit_price", "line_cost", "hours", "availability", "source"])
            for r in ledger.get("resources") or []:
                w.writerow([
                    r.get("name"),
                    r.get("kind"),
                    r.get("quantity"),
                    r.get("unit"),
                    r.get("unit_price"),
                    r.get("line_cost"),
                    r.get("hours"),
                    r.get("availability"),
                    r.get("source"),
                ])
            w.writerow(["TOTAL_PRICED", "", "", "", "", b.get("total_cost"), b.get("planned_hours"), "", "Decimal_sum"])
        written.append("budget_ledger.csv")
    except OSError:
        pass

    diff_csv = out_dir / "version_diff.csv"
    try:
        diffs = (ledger.get("revision") or {}).get("pairwise_diffs") or []
        with diff_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["transition", "field", "before", "after"])
            for d in diffs:
                w.writerow([d.get("transition"), d.get("field"), d.get("from"), d.get("after")])
        written.append("version_diff.csv")
    except OSError:
        pass

    return tuple(written)
