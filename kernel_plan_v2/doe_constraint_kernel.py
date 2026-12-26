"""Deterministic DoE synthesis, finite-domain solver, and multi-version revision analyzer."""
from __future__ import annotations

import itertools
import json
import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterator

from .schema_types import (
    BUDGET_ALIASES,
    CANDIDATE_ALIASES,
    ETHICS_TOKENS,
    EXCLUSION_ALIASES,
    FACTOR_ALIASES,
    OBJECTIVE_ALIASES,
    PARAM_ALIASES,
    RESOURCE_ALIASES,
    RISK_TEMPLATES,
    STEP_BLUEPRINTS,
    UNAVAILABLE_TOKENS,
    WINDOW_ALIASES,
    CandidateVerdict,
    ExclusionRule,
    FactorSpec,
    LoadedCorpus,
    ParamBound,
    PlanSnapshot,
    ResourceRow,
    VersionDelta,
)

_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_VER_SPLIT_RE = re.compile(r"(\d+)")
_CLAUSE_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|==|!=|>|<)\s*([-+]?\d+(?:\.\d+)?|'[^']*'|\"[^\"]*\")")


def to_decimal(val: Any) -> Decimal | None:
    match val:
        case bool() | None:
            return None
        case Decimal():
            return val
        case int() | float():
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                return None
            return Decimal(str(val))
        case str():
            s = val.strip().replace(",", "")
            if not s:
                return None
            try:
                return Decimal(s)
            except InvalidOperation:
                return None
        case _:
            return None


def dec_to_json(val: Decimal | None) -> float | int | None:
    if val is None:
        return None
    norm = val.normalize()
    if norm == norm.to_integral_value():
        return int(norm)
    return float(round(val, 6))


def compact_str(val: Any, cap: int = 360) -> str:
    match val:
        case str():
            return " ".join(val.split())[:cap]
        case int() | float() | Decimal() if not isinstance(val, bool):
            return str(val)
        case _:
            return ""


def iter_tree(node: Any, trail: str = "") -> Iterator[tuple[str, Any]]:
    match node:
        case dict():
            for k, v in node.items():
                nxt = f"{trail}.{k}" if trail else str(k)
                yield nxt, v
                yield from iter_tree(v, nxt)
        case list():
            for i, v in enumerate(node):
                nxt = f"{trail}[{i}]"
                yield nxt, v
                yield from iter_tree(v, nxt)
        case _:
            return


def locate_key(data: dict[str, Any], aliases: tuple[str, ...]) -> tuple[str | None, Any]:
    alias_set = {a.lower() for a in aliases}
    # Priority 1: top-level direct match in alias order
    for key in aliases:
        for k, v in data.items():
            if k.lower() == key.lower() and v not in (None, "", [], {}):
                return k, v
    # Priority 2: nested tree scan
    for path, val in iter_tree(data):
        leaf = path.rsplit(".", 1)[-1].split("[", 1)[0].lower()
        if leaf in alias_set and val not in (None, "", [], {}):
            return path, val
    return None, None


def locate_records(data: dict[str, Any], aliases: tuple[str, ...]) -> tuple[str | None, list[dict[str, Any]]]:
    path, raw = locate_key(data, aliases)
    match raw:
        case list():
            out: list[dict[str, Any]] = []
            for idx, item in enumerate(raw):
                if isinstance(item, dict):
                    out.append(item)
                else:
                    out.append({"name": compact_str(item, 120) or f"item_{idx + 1}", "value": item})
            return path, out
        case dict():
            out = []
            for k, v in raw.items():
                rec = dict(v) if isinstance(v, dict) else {"value": v}
                rec.setdefault("name", str(k))
                out.append(rec)
            return path, out
        case _:
            return path, []


def pick_decimal(record: dict[str, Any], keys: tuple[str, ...]) -> Decimal | None:
    lower_map = {str(k).lower(): v for k, v in record.items()}
    for k in keys:
        if k.lower() in lower_map:
            parsed = to_decimal(lower_map[k.lower()])
            if parsed is not None:
                return parsed
    return None


def extract_objective(corpus: LoadedCorpus) -> tuple[str | None, str | None]:
    data = corpus.case_data
    for alias in OBJECTIVE_ALIASES:
        path, val = locate_key(data, (alias,))
        match val:
            case dict():
                for sub in ("objective", "goal", "question", "description", "summary", "prompt"):
                    txt = compact_str(val.get(sub), 720)
                    if txt:
                        return txt, f"{path}.{sub}"
                joined = compact_str(" ".join(compact_str(x, 200) for x in val.values()), 720)
                if joined:
                    return joined, path
            case _:
                txt = compact_str(val, 720)
                if txt:
                    return txt, path
    if corpus.task_text:
        meaningful = [
            ln.lstrip("#> -*").strip()
            for ln in corpus.task_text.splitlines()
            if ln.strip() and not ln.strip().startswith(">")
        ]
        if meaningful:
            return compact_str(" ".join(meaningful[:4]), 720), "task.md"
    return None, None


def extract_param_bounds(data: dict[str, Any]) -> tuple[str | None, tuple[ParamBound, ...]]:
    path, rows = locate_records(data, PARAM_ALIASES)
    bounds: list[ParamBound] = []
    for row in rows:
        name = compact_str(row.get("name") or row.get("parameter") or row.get("key") or row.get("id"), 80)
        if not name:
            continue
        raw_vals = row.get("values") or row.get("levels") or row.get("allowed")
        discrete = tuple(raw_vals) if isinstance(raw_vals, list) else ()
        bounds.append(
            ParamBound(
                name=name,
                unit=compact_str(row.get("unit") or row.get("units"), 28) or None,
                low=pick_decimal(row, ("min", "minimum", "lower", "range_min", "low")),
                high=pick_decimal(row, ("max", "maximum", "upper", "range_max", "high")),
                step=pick_decimal(row, ("step_size", "step", "increment", "grid_step")),
                discrete=discrete,
                hw_cap=pick_decimal(row, ("hardware_ceiling", "equipment_max", "instrument_max")),
                mat_cap=pick_decimal(row, ("material_ceiling", "substrate_max", "material_limit")),
                safe_cap=pick_decimal(row, ("safety_ceiling", "safety_limit", "max_safe")),
                nominal=row.get("default") if row.get("default") is not None else row.get("value"),
                origin=compact_str(row.get("source") or row.get("basis"), 120) or (path or "case.json"),
            )
        )
    return path, tuple(bounds)


def extract_exclusions(data: dict[str, Any]) -> tuple[ExclusionRule, ...]:
    _, rows = locate_records(data, EXCLUSION_ALIASES)
    rules: list[ExclusionRule] = []
    for idx, row in enumerate(rows, start=1):
        rid = compact_str(row.get("id") or f"MX-{idx:02d}", 32)
        expr = compact_str(row.get("rule") or row.get("expression") or row.get("condition"), 240)
        reason = compact_str(row.get("reason") or row.get("description") or "触发案例声明的互斥组合约束", 240)
        clauses: list[tuple[str, str, Any]] = []
        raw_conds = row.get("conditions")
        if isinstance(raw_conds, list):
            for cond in raw_conds:
                if isinstance(cond, dict) and cond.get("param") and cond.get("op"):
                    clauses.append((str(cond["param"]), str(cond["op"]), cond.get("value")))
        if not clauses and expr:
            for pname, op, raw_lit in _CLAUSE_RE.findall(expr):
                lit = raw_lit.strip("'\"")
                dec = to_decimal(lit)
                clauses.append((pname, op, dec if dec is not None else lit))
        if clauses:
            rules.append(ExclusionRule(rid, tuple(clauses), expr, reason))
    return tuple(rules)


def extract_factors(data: dict[str, Any], bounds: tuple[ParamBound, ...]) -> tuple[str | None, tuple[FactorSpec, ...]]:
    path, rows = locate_records(data, FACTOR_ALIASES)
    factors: list[FactorSpec] = []
    for row in rows:
        name = compact_str(row.get("name") or row.get("variable") or row.get("label"), 80)
        if not name:
            continue
        raw_role = compact_str(row.get("role") or row.get("type"), 40).lower()
        match raw_role:
            case "independent" | "factor" | "treatment" | "自变量":
                role = "independent"
            case "dependent" | "endpoint" | "response" | "readout" | "因变量":
                role = "dependent"
            case "controlled" | "fixed" | "控制变量":
                role = "controlled"
            case "confounder" | "nuisance" | "blocking" | "混杂因素":
                role = "confounder"
            case _:
                role = "dependent"
        rng = row.get("range") if isinstance(row.get("range"), dict) else {}
        low = pick_decimal(row, ("min", "range_min")) or pick_decimal(rng, ("min", "lower"))
        high = pick_decimal(row, ("max", "range_max")) or pick_decimal(rng, ("max", "upper"))
        vals = row.get("values") or rng.get("values")
        discrete = tuple(vals) if isinstance(vals, list) else ()
        default_def = (
            "在输入限定参数域内设置实验水平并留存实测日志"
            if role == "independent"
            else "依据案例声明的测量方法记录定量读数与不确定度"
        )
        factors.append(
            FactorSpec(
                name=name,
                role=role,
                definition=compact_str(row.get("operational_definition") or row.get("definition"), 240) or default_def,
                assay=compact_str(row.get("measurement") or row.get("assay") or row.get("method"), 180) or "not_provided",
                unit=compact_str(row.get("unit") or row.get("units"), 28) or None,
                low=low,
                high=high,
                discrete=discrete,
            )
        )
    if not factors and bounds:
        for b in bounds:
            factors.append(
                FactorSpec(
                    name=b.name,
                    role="independent",
                    definition=f"在参数域 [{b.low}, {b.high}] ({b.unit or '无量纲'}) 内调控并记录实际执行水平",
                    assay="设备运行参数日志记录",
                    unit=b.unit,
                    low=b.low,
                    high=b.high,
                    discrete=b.discrete,
                )
            )
    return path, tuple(factors)


def extract_resources(corpus: LoadedCorpus) -> tuple[str | None, tuple[ResourceRow, ...]]:
    path, rows = locate_records(corpus.case_data, RESOURCE_ALIASES)
    origin_default = path or "case.json"
    if not rows:
        # Harvest from sibling CSV/TSV/XLSX tables when case.json omits inline resources
        harvested: list[dict[str, Any]] = []
        for mat in corpus.materials:
            if mat.kind == "table" and mat.rows:
                for r_idx, r in enumerate(mat.rows, start=2):
                    item = dict(r)
                    item.setdefault("source", f"{mat.rel_name}#row{r_idx}")
                    harvested.append(item)
        if harvested:
            rows = harvested
            origin_default = "material_table"

    parsed_rows: list[ResourceRow] = []
    for row in rows:
        name = compact_str(
            row.get("name") or row.get("item") or row.get("resource") or row.get("model") or row.get("试剂") or row.get("名称"),
            120,
        )
        if not name:
            continue
        qty = pick_decimal(row, ("quantity", "qty", "count", "n", "amount", "数量"))
        unit_price = pick_decimal(row, ("unit_price", "price", "unit_cost", "cost_per_unit", "rate", "单价"))
        hours = pick_decimal(row, ("hours", "duration_h", "booking_hours", "machine_hours", "机时"))
        if qty is not None and unit_price is not None:
            line_cost = (qty * unit_price).quantize(Decimal("0.0001"))
        elif qty is None and hours is not None and unit_price is not None:
            line_cost = (hours * unit_price).quantize(Decimal("0.0001"))
        else:
            line_cost = None
        parsed_rows.append(
            ResourceRow(
                name=name,
                category=compact_str(row.get("kind") or row.get("type") or row.get("category"), 40) or "unspecified",
                qty=qty,
                unit=compact_str(row.get("unit") or row.get("units"), 24) or None,
                unit_price=unit_price,
                hours=hours,
                line_cost=line_cost,
                availability=compact_str(row.get("availability") or row.get("status"), 64) or "not_stated",
                origin=compact_str(row.get("source"), 100) or origin_default,
            )
        )
    return (origin_default if parsed_rows else path), tuple(parsed_rows)


def _version_sort_key(ver: str) -> tuple[Any, ...]:
    parts = _VER_SPLIT_RE.split(str(ver))
    return tuple((0, int(p)) if p.isdigit() else (1, p.lower()) for p in parts if p)


def extract_candidate_plans(data: dict[str, Any]) -> tuple[str | None, tuple[PlanSnapshot, ...]]:
    path, rows = locate_records(data, CANDIDATE_ALIASES)
    snaps: list[PlanSnapshot] = []
    for idx, row in enumerate(rows, start=1):
        ver = compact_str(row.get("version") or row.get("revision") or row.get("version_id") or row.get("id") or f"v{idx}", 32)
        lbl = compact_str(row.get("label") or row.get("name") or row.get("title") or ver, 96)
        snaps.append(PlanSnapshot(version=ver, label=lbl, order_index=idx, raw=dict(row)))
    snaps.sort(key=lambda s: (_version_sort_key(s.version), s.order_index))
    return path, tuple(snaps)


def _flatten_mapping(obj: Any, prefix: str = "") -> dict[str, Any]:
    acc: dict[str, Any] = {}
    match obj:
        case dict():
            for k in sorted(obj):
                nxt = f"{prefix}.{k}" if prefix else str(k)
                acc.update(_flatten_mapping(obj[k], nxt))
        case list():
            acc[prefix] = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        case _:
            acc[prefix] = obj
    return acc


def compute_pairwise_diffs(plans: tuple[PlanSnapshot, ...]) -> tuple[VersionDelta, ...]:
    if len(plans) < 2:
        return ()
    deltas: list[VersionDelta] = []
    for prev_snap, curr_snap in itertools.pairwise(plans):
        left = _flatten_mapping(prev_snap.raw)
        right = _flatten_mapping(curr_snap.raw)
        for key in sorted(set(left) | set(right)):
            if key in ("version", "revision", "version_id"):
                continue
            if left.get(key) != right.get(key):
                deltas.append(
                    VersionDelta(
                        from_version=prev_snap.version,
                        to_version=curr_snap.version,
                        field=key,
                        before=left.get(key),
                        after=right.get(key),
                    )
                )
    return tuple(deltas)


def _eval_clause(actual: Any, op: str, expected: Any) -> bool:
    d_act = to_decimal(actual)
    d_exp = to_decimal(expected)
    if d_act is not None and d_exp is not None:
        match op:
            case ">=":
                return d_act >= d_exp
            case "<=":
                return d_act <= d_exp
            case ">":
                return d_act > d_exp
            case "<":
                return d_act < d_exp
            case "==":
                return d_act == d_exp
            case "!=":
                return d_act != d_exp
            case _:
                return False
    s_act = str(actual).strip().lower()
    s_exp = str(expected).strip().lower()
    return (s_act == s_exp) if op == "==" else (s_act != s_exp if op == "!=" else False)


def _candidate_param_value(raw: dict[str, Any], pname: str) -> Any:
    if pname in raw:
        return raw[pname]
    nested = raw.get("parameters") or raw.get("params") or raw.get("settings")
    if isinstance(nested, dict) and pname in nested:
        return nested[pname]
    low = pname.lower()
    for k, v in raw.items():
        if str(k).lower() == low:
            return v
    if isinstance(nested, dict):
        for k, v in nested.items():
            if str(k).lower() == low:
                return v
    return None


def audit_candidates(
    plans: tuple[PlanSnapshot, ...],
    bounds: tuple[ParamBound, ...],
    exclusions: tuple[ExclusionRule, ...],
    resources: tuple[ResourceRow, ...],
    case_data: dict[str, Any],
    default_total_cost: Decimal | None,
    default_total_hours: Decimal | None,
) -> tuple[CandidateVerdict, ...]:
    budget_cap = _extract_budget_cap(case_data)
    window_cap = _extract_window_cap(case_data)
    min_rep = pick_decimal(case_data, ("min_replicates", "minimum_replicates"))
    spw = pick_decimal(case_data, ("samples_per_window", "capacity_per_window"))
    max_win = pick_decimal(case_data, ("max_windows", "max_booking_windows"))

    unavailable_items = [
        r.name for r in resources if any(tok in r.availability.lower() for tok in UNAVAILABLE_TOKENS)
    ]

    verdicts: list[CandidateVerdict] = []
    for snap in plans:
        raw = snap.raw
        blockers: list[str] = []
        warnings: list[str] = []

        # 1. Finite parameter domain + step grid + 3 ceilings
        for b in bounds:
            val = _candidate_param_value(raw, b.name)
            if val is None:
                continue
            dval = to_decimal(val)
            if b.discrete:
                allowed_dec = [to_decimal(x) for x in b.discrete]
                in_discrete = (dval is not None and dval in allowed_dec) or (val in b.discrete)
                if not in_discrete:
                    blockers.append(f"参数 {b.name}={val} 不在允许离散集合 {list(b.discrete)} 内")
            if dval is not None:
                if b.low is not None and dval < b.low:
                    blockers.append(f"参数 {b.name}={dval} 低于允许下界 {b.low} ({b.unit or ''})")
                if b.high is not None and dval > b.high:
                    blockers.append(f"参数 {b.name}={dval} 超出允许上界 {b.high} ({b.unit or ''})")
                if b.hw_cap is not None and dval > b.hw_cap:
                    blockers.append(f"参数 {b.name}={dval} 突破硬件量程上限 hardware_ceiling={b.hw_cap}")
                if b.mat_cap is not None and dval > b.mat_cap:
                    blockers.append(f"参数 {b.name}={dval} 突破材料耐受上限 material_ceiling={b.mat_cap}")
                if b.safe_cap is not None and dval > b.safe_cap:
                    blockers.append(f"参数 {b.name}={dval} 突破安全红线 safety_ceiling={b.safe_cap}")
                if b.step is not None and b.step > 0 and b.low is not None:
                    rem = abs((dval - b.low) % b.step)
                    if rem > Decimal("1e-9") and abs(b.step - rem) > Decimal("1e-9"):
                        blockers.append(f"参数 {b.name}={dval} 未对齐步长网格 step_size={b.step}（基准 {b.low}）")

        # 2. Mutual exclusions
        for rule in exclusions:
            matched_all = True
            for pname, op, target_val in rule.clauses:
                actual = _candidate_param_value(raw, pname)
                if actual is None or not _eval_clause(actual, op, target_val):
                    matched_all = False
                    break
            if matched_all:
                blockers.append(f"触发互斥规则 {rule.rule_id}（{rule.expression}）：{rule.reason}")

        # 3. Minimum replicates
        rep = pick_decimal(raw, ("replicates", "biological_replicates", "n_replicates"))
        if min_rep is not None and rep is not None and rep < min_rep:
            blockers.append(f"独立重复数 replicates={rep} 低于案例最低要求 min_replicates={min_rep}")

        # 4. Controls completeness check
        raw_ctrls = raw.get("controls")
        ctrl_count = len(raw_ctrls) if isinstance(raw_ctrls, list) else (1 if raw_ctrls else 0)
        if isinstance(raw_ctrls, list) and ctrl_count < 2:
            warnings.append(f"对照组仅声明 {ctrl_count} 项（缺少阳性基准或梯度对照），存在混杂未排除风险")

        # 5. Cost, hours & booking-window arithmetic checks
        est_cost = pick_decimal(raw, ("estimated_cost_cny", "estimated_cost", "total_cost", "cost"))
        if est_cost is None and len(plans) == 1:
            est_cost = default_total_cost
        est_hours = pick_decimal(raw, ("estimated_hours", "total_hours", "planned_hours", "duration_h"))
        if est_hours is None and len(plans) == 1:
            est_hours = default_total_hours

        if budget_cap is not None and est_cost is not None and est_cost > budget_cap:
            over = (est_cost - budget_cap).quantize(Decimal("0.01"))
            blockers.append(f"预计预算 {est_cost} 超出预算上限 {budget_cap}（超支 {over}）")
        if window_cap is not None and est_hours is not None and est_hours > window_cap:
            over_h = (est_hours - window_cap).quantize(Decimal("0.01"))
            blockers.append(f"预计总机时 {est_hours} h 超出可用时间窗 {window_cap} h（超时 {over_h} h）")

        total_samples = pick_decimal(raw, ("total_samples", "sample_count", "n_samples"))
        if total_samples is not None and spw is not None and spw > 0 and max_win is not None:
            needed_win = Decimal(math.ceil(total_samples / spw))
            if needed_win > max_win:
                blockers.append(f"总样本数 {total_samples} 需 {needed_win} 个预约窗，超过上限 max_windows={max_win}")

        # 6. Unavailable equipment reference check
        if unavailable_items:
            raw_blob = json.dumps(raw, ensure_ascii=False).lower()
            for u_name in unavailable_items:
                if u_name.lower() in raw_blob:
                    blockers.append(f"候选版本引用了不可用设备/耗材：{u_name}")

        if blockers:
            status_lbl = "infeasible"
            feas_rank = 2
        elif warnings:
            status_lbl = "conditional_needs_revision"
            feas_rank = 1
        else:
            status_lbl = "feasible"
            feas_rank = 0

        rank_tuple = (
            feas_rank,
            len(blockers),
            len(warnings),
            -ctrl_count,
            est_cost if est_cost is not None else Decimal("999999999"),
            est_hours if est_hours is not None else Decimal("999999999"),
        )
        verdicts.append(
            CandidateVerdict(
                version=snap.version,
                label=snap.label,
                verdict=status_lbl,
                rank_tuple=rank_tuple,
                blockers=tuple(blockers),
                warnings=tuple(warnings),
                estimated_cost=est_cost,
                estimated_hours=est_hours,
                control_count=ctrl_count,
            )
        )
    return tuple(verdicts)


def _extract_budget_cap(data: dict[str, Any]) -> Decimal | None:
    _, raw = locate_key(data, BUDGET_ALIASES)
    if isinstance(raw, dict):
        return pick_decimal(raw, ("limit", "amount", "max", "total", "value"))
    return to_decimal(raw)


def _extract_window_cap(data: dict[str, Any]) -> Decimal | None:
    _, raw = locate_key(data, WINDOW_ALIASES)
    if isinstance(raw, dict):
        return pick_decimal(raw, ("hours", "limit", "max", "value"))
    return to_decimal(raw)


def synthesize_hypotheses(objective: str | None, factors: tuple[FactorSpec, ...]) -> list[dict[str, Any]]:
    if not objective:
        return []
    indeps = [f for f in factors if f.role == "independent"][:3]
    deps = [f for f in factors if f.role == "dependent"][:3]
    if not deps:
        deps = list(factors[:2])
    out: list[dict[str, Any]] = []
    if indeps and deps:
        for i, iv in enumerate(indeps, start=1):
            dv = deps[(i - 1) % len(deps)]
            unit_tag = f"（单位：{dv.unit}）" if dv.unit else ""
            out.append(
                {
                    "id": f"H{i}",
                    "independent_variable": iv.name,
                    "dependent_variable": dv.name,
                    "statement": f"在核准有限参数域内调控 {iv.name}，将引起 {dv.name}{unit_tag} 相对匹配对照组出现可复现的单调或阈值响应。",
                    "null_hypothesis": f"在全部测试水平下，{iv.name} 的改变不会使 {dv.name} 相对匹配对照组产生超出测量不确定度的差异。",
                    "falsification_criterion": f"当各测试水平的 {dv.name} 与匹配对照组的 95% 置信区间完全重叠，或组内差异小于合并测量不确定度且阳性对照有效时，反驳该假设。",
                }
            )
    elif deps:
        dv = deps[0]
        out.append(
            {
                "id": "H1",
                "independent_variable": "treatment_condition",
                "dependent_variable": dv.name,
                "statement": f"实验处理组在 {dv.name} 指标上相对匹配对照组产生超过测量不确定度的可验证差异。",
                "null_hypothesis": f"处理组与匹配对照组的 {dv.name} 无显著差异。",
                "falsification_criterion": f"处理组与对照组的 {dv.name} 差异落入合并测量误差带内且阳性对照正常响应。",
            }
        )
    else:
        out.append(
            {
                "id": "H1",
                "independent_variable": "planned_intervention",
                "dependent_variable": "primary_readout",
                "statement": f"围绕目标“{objective[:140]}”设计的受控处理组相对空白/阴性对照产生可复现效应。",
                "null_hypothesis": "受控处理组与匹配对照无超出基线漂移的差异。",
                "falsification_criterion": "在阳性基准有效的前提下，处理组响应未突破空白基线加 3 倍标准差阈值。",
            }
        )
    return out


def synthesize_controls(factors: tuple[FactorSpec, ...], recommended: PlanSnapshot | None) -> list[dict[str, Any]]:
    deps = [f.name for f in factors if f.role == "dependent"]
    primary_ep = deps[0] if deps else "主要因变量读数"
    declared = recommended.raw.get("controls") if (recommended and isinstance(recommended.raw.get("controls"), list)) else []
    declared_note = "；对应候选声明：" + "、".join(str(x) for x in declared[:4]) if declared else ""
    return [
        {
            "id": "CTRL-1",
            "arm_type": "blank_or_negative",
            "purpose": f"量化试剂/基底本底与仪器零点漂移对 {primary_ep} 的贡献{declared_note}",
            "excludes_confounder": "交叉污染、基底吸收/本底干扰与仪器基线漂移",
        },
        {
            "id": "CTRL-2",
            "arm_type": "positive_benchmark",
            "purpose": f"验证整条制备与检测链路对 {primary_ep} 处于有效灵敏度区间",
            "excludes_confounder": "检测系统失灵、试剂失活与假阴性批次",
        },
        {
            "id": "CTRL-3",
            "arm_type": "condition_gradient_or_center_point",
            "purpose": "通过多水平梯度或跨窗中心点重复区分真实趋势与偶发单点伪影",
            "excludes_confounder": "非单调随机噪声、炉次/时间窗间漂移",
        },
    ]


def synthesize_design_rigor(
    case_data: dict[str, Any],
    recommended: PlanSnapshot | None,
    factors: tuple[FactorSpec, ...],
) -> dict[str, Any]:
    raw = recommended.raw if recommended else {}
    bio_rep = pick_decimal(raw, ("replicates", "biological_replicates")) or pick_decimal(case_data, ("min_replicates",))
    tech_rep = pick_decimal(raw, ("technical_repeats", "technical_replicates"))
    confounders = [f.name for f in factors if f.role == "confounder"]
    return {
        "randomization_and_blocking": {
            "strategy": compact_str(raw.get("blocking"), 180)
            or "按预约时间窗与设备批次实施分层区组随机化，确保每区组均衡覆盖全部处理臂与对照组。",
            "rng_seed": raw.get("rng_seed", "待运行前记录固定随机种子"),
            "addressed_confounders": confounders or ["batch_drift", "equipment_slot_order"],
        },
        "blinding": {
            "level": "single_blind_outcome_assessment",
            "protocol": compact_str(raw.get("blinding"), 180)
            or "测样与判读环节采用匿名随机编码，待全部质控门限核验并锁定剔除记录后再执行解盲。",
        },
        "replication_and_power": {
            "independent_replicates": dec_to_json(bio_rep),
            "technical_repeats_per_unit": dec_to_json(tech_rep),
            "unit_of_analysis": "以独立制备单元（独立基底/独立培养批次）作为统计推断基本单元，技术重复仅用于降低单点测量噪声。",
            "power_status": "requires_biostatistician_confirmation_unless_pilot_variance_provided",
        },
        "stopping_and_qc_rules": [
            "空白/阴性对照超出本底门限时立即暂停后续批次，先完成洁净度与管路排查。",
            "阳性基准对照未达到有效灵敏响应阈值时，判定当批次检测无效，不得报告处理组结论。",
            "组内独立重复 CV 超标或关键参数发生越界漂移时立即止损并记录偏差单，严禁静默剔除异常点。",
        ],
    }


def synthesize_steps(
    bounds: tuple[ParamBound, ...],
    resources: tuple[ResourceRow, ...],
    recommended: PlanSnapshot | None,
) -> list[dict[str, Any]]:
    eq_rows = [r for r in resources if r.category.lower() in ("equipment", "instrument", "device")]
    eq_names = [r.name for r in eq_rows][:4] or ["not_provided"]
    param_names = [b.name for b in bounds][:5]
    timed_eq = [(r.name, r.hours) for r in eq_rows if r.hours is not None]

    # Map stated equipment hours cleanly to execution/measurement steps without inventing unstated durations
    step_hours_map: dict[str, tuple[Decimal, str]] = {}
    if len(timed_eq) == 1:
        step_hours_map["P5"] = (timed_eq[0][1], f"resources[{timed_eq[0][0]}].hours")
    elif len(timed_eq) == 2:
        step_hours_map["P4"] = (timed_eq[0][1], f"resources[{timed_eq[0][0]}].hours")
        step_hours_map["P5"] = (timed_eq[1][1], f"resources[{timed_eq[1][0]}].hours")
    elif len(timed_eq) >= 3:
        prep_h = sum((h for _, h in timed_eq[:-2]), Decimal("0"))
        prep_src = "+".join(f"resources[{n}].hours" for n, _ in timed_eq[:-2])
        step_hours_map["P3"] = (prep_h, prep_src)
        step_hours_map["P4"] = (timed_eq[-2][1], f"resources[{timed_eq[-2][0]}].hours")
        step_hours_map["P5"] = (timed_eq[-1][1], f"resources[{timed_eq[-1][0]}].hours")

    plan_ver = recommended.version if recommended else None
    bound_vals = []
    if recommended:
        for b in bounds:
            v = _candidate_param_value(recommended.raw, b.name)
            if v is not None:
                bound_vals.append(f"{b.name}={v}{(' ' + b.unit) if b.unit else ''}")
    param_clause = ("；执行推荐版本锁定参数：" + "，".join(bound_vals)) if bound_vals else ""

    steps: list[dict[str, Any]] = []
    for idx, (sid, title, action, deliverable) in enumerate(STEP_BLUEPRINTS):
        hrs, h_src = step_hours_map.get(sid, (None, "not_provided"))
        step_obj: dict[str, Any] = {
            "id": sid,
            "name": title,
            "action": action + (param_clause if sid in ("P4", "P5") else ""),
            "equipment": eq_names if sid in ("P3", "P4", "P5") else ["实验室常规耗材与记录台账"],
            "parameters": param_names if sid in ("P4", "P5") else [],
            "duration_h": dec_to_json(hrs),
            "duration_source": h_src,
            "depends_on": [] if idx == 0 else [STEP_BLUEPRINTS[idx - 1][0]],
            "output": deliverable,
        }
        if plan_ver and sid in ("P4", "P5"):
            step_obj["plan_version"] = plan_ver
        steps.append(step_obj)
    return steps


def synthesize_readout(factors: tuple[FactorSpec, ...]) -> dict[str, Any]:
    deps = [f for f in factors if f.role == "dependent"]
    if not deps:
        return {
            "primary": None,
            "measurement": "not_provided",
            "units": None,
            "acceptance_rule": "not_provided：输入未声明具体因变量，需由研究者补齐后方可执行统计判读。",
            "secondary": [],
        }
    head = deps[0]
    return {
        "primary": head.name,
        "measurement": head.assay,
        "units": head.unit,
        "acceptance_rule": "在空白基线与阳性基准均通过 QC 门限后，以独立制备单元核算处理组与匹配对照差值及 95% 置信区间，须超出合并测量不确定度并保留完整原始数据与剔除日志。",
        "secondary": [d.name for d in deps[1:]],
    }


def synthesize_risks(bounds: tuple[ParamBound, ...]) -> list[dict[str, Any]]:
    key_params = "、".join(b.name for b in bounds[:3]) or "关键受控参数"
    return [
        {
            "id": rid,
            "mode": mode,
            "trigger": trigger,
            "stop_rule": stop_rule,
            "fallback": fallback.replace("关键受控参数", key_params),
            "escalation_owner": owner,
        }
        for rid, mode, trigger, stop_rule, fallback, owner in RISK_TEMPLATES
    ]


def synthesize_confirmations(corpus: LoadedCorpus, resources: tuple[ResourceRow, ...]) -> list[dict[str, Any]]:
    blob = (json.dumps(corpus.case_data, ensure_ascii=False) + "\n" + corpus.task_text).lower()
    ethics_triggered = any(tok in blob for tok in ETHICS_TOKENS)
    return [
        {
            "item": "试剂/高温/仪器操作安全与危废合规审查（EHS）",
            "status": "requires_local_confirmation",
            "owner": "实验室安全管理员",
            "note": "规划文档不替代机构正式安全审批。",
        },
        {
            "item": "伦理及生物/人畜样本合规审批（IRB/IACUC）",
            "status": "requires_local_confirmation" if ethics_triggered else "not_triggered_by_input_verify_locally",
            "owner": "伦理与合规委员会",
            "note": "若后续扩展涉及受试者或动物样本须先取得正式批文。",
        },
        {
            "item": "仪器真实可用性与洁净室/平台机时预约锁定",
            "status": "per_prospective_input_contract_only",
            "owner": "公共仪器平台管理员",
            "note": "当前机时仅依据输入前瞻契约核算，非实时排班确认。",
        },
        {
            "item": "耗材与试剂商业报价及实际交货期核实",
            "status": "per_prospective_input_contract_only",
            "owner": "科研采购负责人",
            "note": "输入单价仅作规划预算测算，未联机核实实时库存与报价。",
        },
        {
            "item": "正式统计功效与最小样本量复核",
            "status": "requires_expert_confirmation",
            "owner": "生物/工程统计学专家",
            "note": "未提供预实验方差与目标效应量前不宣称达到 80% 功效。",
        },
    ]
