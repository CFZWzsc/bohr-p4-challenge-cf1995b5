"""Deterministic Decimal constraint arithmetic & multi-version diff engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import Any

from .source_ingestor import (
    CandidateVersionSpec,
    IngestedCaseBundle,
    ParameterDomainSpec,
    ResourceLineSpec,
)

HOUR_UNIT_TOKENS = frozenset({"h", "hr", "hrs", "hour", "hours", "机时", "小时"})
QUANT_2 = Decimal("0.01")
UNAVAILABLE_EQUIPMENT_STATES = frozenset(
    {"awaiting_calibration", "offline", "unavailable", "broken", "maintenance", "booked_out", "decommissioned", "failed_qc"}
)
CTRL_NEG_KEYS = ("blank", "negative", "vehicle", "sham", "dark", "bare", "空白", "阴性", "暗对照")
CTRL_POS_KEYS = ("positive", "reference", "standard", "benchmark", "阳性", "标准", "参比")


def to_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        try:
            dec = Decimal(str(value))
            return dec if dec.is_finite() else None
        except InvalidOperation:
            return None
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            dec = Decimal(cleaned)
            return dec if dec.is_finite() else None
        except InvalidOperation:
            return None
    return None


def fmt_dec(value: Decimal | None) -> float | None:
    if value is None:
        return None
    normalized = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP).normalize()
    return float(normalized)


def fmt_money(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value.quantize(QUANT_2, rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class ConstraintViolation:
    rule_type: str
    field: str
    actual: Any
    limit: Any
    delta: Any
    formula: str
    detail: str
    severity: str = "hard"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "rule_type": self.rule_type,
            "field": self.field,
            "actual": self.actual,
            "limit": self.limit,
            "formula": self.formula,
            "detail": self.detail,
        }
        if self.delta is not None:
            out["delta"] = self.delta
        if self.severity != "hard":
            out["severity"] = self.severity
        return out


@dataclass(frozen=True)
class LineCostRecord:
    item_id: str
    name: str
    category: str
    unit: str
    quantity: float | None
    hours: float | None
    unit_price: float | None
    line_cost: float | None
    pricing_status: str  # reported | not_reported
    formula: str
    stock_ok: bool | None
    booking_ok: bool | None
    locator: str

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "item_id": self.item_id,
            "name": self.name,
            "category": self.category,
            "unit": self.unit,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "line_cost": self.line_cost,
            "pricing_status": self.pricing_status,
            "formula": self.formula,
            "locator": self.locator,
        }
        if self.hours is not None:
            out["hours"] = self.hours
        if self.stock_ok is not None:
            out["stock_ok"] = self.stock_ok
        if self.booking_ok is not None:
            out["booking_ok"] = self.booking_ok
        return out


@dataclass(frozen=True)
class CostLedgerSummary:
    currency: str
    line_items: tuple[LineCostRecord, ...]
    priced_total: Decimal
    unpriced_items: tuple[str, ...]
    budget_limit: Decimal | None
    budget_margin: Decimal | None
    within_budget: bool | None
    arithmetic_trace: str
    declared_resource_records: tuple[LineCostRecord, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "priced_total": fmt_money(self.priced_total),
            "unpriced_items": list(self.unpriced_items),
            "unpriced_note": (
                f"Unpriced items ({', '.join(self.unpriced_items)}) are excluded from priced_total and require live procurement verification."
                if self.unpriced_items
                else "All declared resources carry prospective unit rates."
            ),
            "budget_limit": fmt_money(self.budget_limit),
            "budget_margin": fmt_money(self.budget_margin),
            "within_budget": self.within_budget,
            "arithmetic_trace": self.arithmetic_trace,
            "line_items": [item.to_dict() for item in self.line_items],
        }


@dataclass(frozen=True)
class ScheduleSummary:
    total_duration_h: Decimal | None
    time_window_h: Decimal | None
    time_margin_h: Decimal | None
    within_window: bool | None
    duration_source: str
    parallel_channels: int | None
    arithmetic_trace: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_duration_h": fmt_dec(self.total_duration_h),
            "time_window_h": fmt_dec(self.time_window_h),
            "time_margin_h": fmt_dec(self.time_margin_h),
            "within_window": self.within_window,
            "duration_source": self.duration_source,
            "parallel_channels": self.parallel_channels,
            "arithmetic_trace": self.arithmetic_trace,
        }


@dataclass(frozen=True)
class VersionEvaluation:
    version_id: str
    order_index: int
    label: str
    parameters: dict[str, Any]
    replicates: Any
    runs: Any
    feasible: bool
    violations: tuple[ConstraintViolation, ...]
    cost_ledger: CostLedgerSummary
    schedule: ScheduleSummary
    notes: str
    locator: str
    steps: tuple[dict[str, Any], ...] = ()
    controls_specified: tuple[str, ...] = ()
    safety_prerequisites: tuple[str, ...] = ()
    equipment_status: dict[str, str] = field(default_factory=dict)
    booking_windows_needed: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "order_index": self.order_index,
            "label": self.label,
            "parameters": dict(self.parameters),
            "replicates": self.replicates,
            "runs": self.runs,
            "feasible": self.feasible,
            "violation_count": len(self.violations),
            "violations": [v.to_dict() for v in self.violations],
            "cost_ledger": self.cost_ledger.to_dict(),
            "schedule": self.schedule.to_dict(),
            "notes": self.notes,
            "locator": self.locator,
        }


@dataclass(frozen=True)
class PairwiseRevisionDiff:
    from_version: str
    to_version: str
    parameter_changes: tuple[dict[str, Any], ...]
    cost_delta: Decimal | None
    duration_delta: Decimal | None
    resolved_violations: tuple[str, ...]
    new_violations: tuple[str, ...]
    remaining_violations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "from_version": self.from_version,
            "to_version": self.to_version,
            "parameter_changes": list(self.parameter_changes),
            "cost_delta": fmt_money(self.cost_delta),
            "duration_delta": fmt_dec(self.duration_delta),
            "resolved_violations": list(self.resolved_violations),
            "new_violations": list(self.new_violations),
            "remaining_violations": list(self.remaining_violations),
        }


@dataclass
class FeasibilityBundle:
    versions: tuple[VersionEvaluation, ...]
    pairwise_diffs: tuple[PairwiseRevisionDiff, ...]
    selected_version: str | None
    all_candidates_infeasible: bool
    baseline_cost_ledger: CostLedgerSummary
    baseline_schedule: ScheduleSummary
    repair_suggestions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_count": len(self.versions),
            "selected_version": self.selected_version,
            "all_candidates_infeasible": self.all_candidates_infeasible,
            "versions": [v.to_dict() for v in self.versions],
            "pairwise_diffs": [d.to_dict() for d in self.pairwise_diffs],
            "baseline_cost_ledger": self.baseline_cost_ledger.to_dict(),
            "baseline_schedule": self.baseline_schedule.to_dict(),
            "repair_suggestions": list(self.repair_suggestions),
        }


class ConstraintArithmeticEngine:
    """Evaluates finite domains, mutual exclusions, Decimal costs, and schedules across candidate plans."""

    def evaluate(self, bundle: IngestedCaseBundle) -> FeasibilityBundle:
        domain_index = {dom.name.lower(): dom for dom in bundle.parameter_domains}
        base_ledger, _ = self._compute_cost_ledger(bundle.resources, (), bundle.constraints, version_runs=None, version_booking_h=None)
        base_schedule, _, _ = self._compute_schedule(None, bundle.resources, bundle.constraints)

        if not bundle.candidate_versions:
            return FeasibilityBundle(
                versions=(),
                pairwise_diffs=(),
                selected_version=None,
                all_candidates_infeasible=False,
                baseline_cost_ledger=base_ledger,
                baseline_schedule=base_schedule,
            )

        evaluated: list[VersionEvaluation] = []
        for cand in bundle.candidate_versions:
            evaluated.append(self._evaluate_version(cand, domain_index, bundle.resources, bundle.constraints))

        diffs: list[PairwiseRevisionDiff] = []
        for idx in range(len(evaluated) - 1):
            diffs.append(self._diff_versions(evaluated[idx], evaluated[idx + 1]))

        feasible_versions = [ev for ev in evaluated if ev.feasible]
        selected: str | None = feasible_versions[-1].version_id if feasible_versions else None
        all_infeasible = len(feasible_versions) == 0

        repairs: list[str] = []
        if all_infeasible and evaluated:
            latest = evaluated[-1]
            for vio in latest.violations:
                repairs.append(f"Adjust {vio.field} ({vio.rule_type}): {vio.detail}")

        return FeasibilityBundle(
            versions=tuple(evaluated),
            pairwise_diffs=tuple(diffs),
            selected_version=selected,
            all_candidates_infeasible=all_infeasible,
            baseline_cost_ledger=base_ledger,
            baseline_schedule=base_schedule,
            repair_suggestions=repairs,
        )

    def _evaluate_version(
        self,
        cand: CandidateVersionSpec,
        domain_index: dict[str, ParameterDomainSpec],
        base_resources: tuple[ResourceLineSpec, ...],
        constraints: dict[str, Any],
    ) -> VersionEvaluation:
        violations: list[ConstraintViolation] = []

        # 1. Finite parameter domain checks (bounds, step-grid, discrete enum, equipment ceiling)
        for p_name, raw_val in cand.parameters.items():
            dom = domain_index.get(p_name.lower())
            if dom is None:
                continue
            violations.extend(self._check_domain_value(dom, raw_val))

        # 2. Mutual exclusion & forbidden combination checks
        exclusions = constraints.get("mutual_exclusions") or constraints.get("forbidden_combinations") or []
        if isinstance(exclusions, list):
            for idx, rule in enumerate(exclusions):
                vio = self._check_mutual_exclusion(rule, cand.parameters, idx)
                if vio is not None:
                    violations.append(vio)

        # 3. Replicate & run floor/ceiling checks
        min_rep = to_decimal(constraints.get("min_replicates"))
        rep_val = to_decimal(cand.replicates)
        if min_rep is not None and rep_val is not None and rep_val < min_rep:
            delta = rep_val - min_rep
            violations.append(
                ConstraintViolation(
                    rule_type="replicate_floor",
                    field="replicates",
                    actual=fmt_dec(rep_val),
                    limit=fmt_dec(min_rep),
                    delta=fmt_dec(delta),
                    formula=f"{rep_val} < {min_rep}",
                    detail=f"Replicates {rep_val} below minimum floor {min_rep}.",
                )
            )
        max_runs = to_decimal(constraints.get("max_runs"))
        runs_val = to_decimal(cand.runs)
        if max_runs is not None and runs_val is not None and runs_val > max_runs:
            delta = runs_val - max_runs
            violations.append(
                ConstraintViolation(
                    rule_type="run_ceiling",
                    field="runs",
                    actual=fmt_dec(runs_val),
                    limit=fmt_dec(max_runs),
                    delta=fmt_dec(delta),
                    formula=f"{runs_val} > {max_runs}",
                    detail=f"Run count {runs_val} exceeds maximum {max_runs}.",
                )
            )

        # 4. Equipment availability & control-chain completeness per candidate version
        for eq_name, eq_state in cand.equipment_status.items():
            state_low = eq_state.strip().lower()
            if state_low in UNAVAILABLE_EQUIPMENT_STATES or state_low.startswith(("awaiting", "unavail", "offline", "fault")):
                violations.append(
                    ConstraintViolation(
                        rule_type="equipment_unavailable",
                        field=eq_name,
                        actual=eq_state,
                        limit="available",
                        delta=None,
                        formula=f"{eq_name}.status == {eq_state}",
                        detail=f"Required instrument '{eq_name}' is not ready (status={eq_state}).",
                    )
                )

        if cand.controls_specified:
            joined_ctrl = " ".join(c.lower() for c in cand.controls_specified)
            has_neg = any(tok in joined_ctrl for tok in CTRL_NEG_KEYS)
            has_pos = any(tok in joined_ctrl for tok in CTRL_POS_KEYS)
            if not (has_neg and has_pos):
                missing_c = []
                if not has_neg:
                    missing_c.append("negative/blank")
                if not has_pos:
                    missing_c.append("positive/benchmark")
                violations.append(
                    ConstraintViolation(
                        rule_type="control_chain_incomplete",
                        field="controls_specified",
                        actual=list(cand.controls_specified),
                        limit="negative_and_positive_controls",
                        delta=None,
                        formula=f"missing={','.join(missing_c)}",
                        detail=f"Candidate controls omit required {' & '.join(missing_c)} control arm(s).",
                    )
                )

        # 5. Exact Decimal cost & stock ledger (supports both per-sample prospective contracts and line-item tables)
        sample_cnt = to_decimal(cand.sample_count)
        cost_ledger, cost_vios = self._compute_cost_ledger(
            base_resources,
            cand.resource_overrides,
            constraints,
            version_runs=runs_val,
            version_booking_h=to_decimal(cand.booking_hours),
            version_sample_count=sample_cnt,
        )
        violations.extend(cost_vios)

        # 6. Wall-clock schedule & booking window check
        schedule, sched_vios, booking_windows = self._compute_schedule(cand, base_resources, constraints)
        violations.extend(sched_vios)

        return VersionEvaluation(
            version_id=cand.version_id,
            order_index=cand.order_index,
            label=cand.label,
            parameters=dict(cand.parameters),
            replicates=cand.replicates,
            runs=cand.runs,
            feasible=(len(violations) == 0),
            violations=tuple(violations),
            cost_ledger=cost_ledger,
            schedule=schedule,
            notes=cand.notes,
            locator=cand.locator,
            steps=cand.steps,
            controls_specified=cand.controls_specified,
            safety_prerequisites=cand.safety_prerequisites,
            equipment_status=dict(cand.equipment_status),
            booking_windows_needed=booking_windows,
        )

    @staticmethod
    def _check_domain_value(dom: ParameterDomainSpec, raw_val: Any) -> list[ConstraintViolation]:
        out: list[ConstraintViolation] = []
        dec_val = to_decimal(raw_val)
        min_d = to_decimal(dom.min_value)
        max_d = to_decimal(dom.max_value)
        step_d = to_decimal(dom.step)
        ceil_d = to_decimal(dom.equipment_ceiling)

        if dom.allowed_values:
            matched = False
            for allowed in dom.allowed_values:
                a_dec = to_decimal(allowed)
                if dec_val is not None and a_dec is not None and dec_val == a_dec:
                    matched = True
                    break
                if str(raw_val).strip().lower() == str(allowed).strip().lower():
                    matched = True
                    break
            if not matched:
                out.append(
                    ConstraintViolation(
                        rule_type="discrete_domain",
                        field=dom.name,
                        actual=raw_val,
                        limit=list(dom.allowed_values),
                        delta=None,
                        formula=f"{raw_val} not in {list(dom.allowed_values)}",
                        detail=f"{dom.name}={raw_val} is outside finite allowed set {list(dom.allowed_values)}.",
                    )
                )

        if dec_val is not None:
            if min_d is not None and dec_val < min_d:
                out.append(
                    ConstraintViolation(
                        rule_type="domain_min",
                        field=dom.name,
                        actual=fmt_dec(dec_val),
                        limit=fmt_dec(min_d),
                        delta=fmt_dec(dec_val - min_d),
                        formula=f"{dec_val} < {min_d}",
                        detail=f"{dom.name}={dec_val} {dom.unit or ''} is below min {min_d}.",
                    )
                )
            if max_d is not None and dec_val > max_d:
                out.append(
                    ConstraintViolation(
                        rule_type="domain_max",
                        field=dom.name,
                        actual=fmt_dec(dec_val),
                        limit=fmt_dec(max_d),
                        delta=fmt_dec(dec_val - max_d),
                        formula=f"{dec_val} > {max_d}",
                        detail=f"{dom.name}={dec_val} {dom.unit or ''} exceeds max {max_d}.",
                    )
                )
            ceil_checks = list(dom.ceilings) if dom.ceilings else (
                [("equipment_ceiling", dom.equipment_ceiling)] if dom.equipment_ceiling is not None else []
            )
            for c_label, c_raw in ceil_checks:
                c_dec = to_decimal(c_raw)
                if c_dec is not None and dec_val > c_dec:
                    out.append(
                        ConstraintViolation(
                            rule_type=c_label,
                            field=dom.name,
                            actual=fmt_dec(dec_val),
                            limit=fmt_dec(c_dec),
                            delta=fmt_dec(dec_val - c_dec),
                            formula=f"{dec_val} > {c_dec}",
                            detail=f"{dom.name}={dec_val} exceeds {c_label} {c_dec}.",
                        )
                    )
            if step_d is not None and step_d > 0 and min_d is not None:
                rem = (dec_val - min_d) % step_d
                if rem != Decimal(0):
                    out.append(
                        ConstraintViolation(
                            rule_type="step_grid",
                            field=dom.name,
                            actual=fmt_dec(dec_val),
                            limit=f"min={min_d}, step={step_d}",
                            delta=fmt_dec(rem),
                            formula=f"({dec_val} - {min_d}) % {step_d} = {rem}",
                            detail=f"{dom.name}={dec_val} does not lie on discrete grid step={step_d} from {min_d}.",
                        )
                    )
        return out

    @staticmethod
    def _check_mutual_exclusion(
        rule: Any, params: dict[str, Any], idx: int
    ) -> ConstraintViolation | None:
        if not isinstance(rule, dict):
            return None
        lower_params = {k.lower(): v for k, v in params.items()}

        # Format A: Operator-based conditions list [{"parameter": ..., "op": ">=", "value": ...}, ...]
        conditions = rule.get("conditions")
        if isinstance(conditions, list) and conditions:
            matched_parts: list[str] = []
            fields: list[str] = []
            for cond in conditions:
                if not isinstance(cond, dict):
                    return None
                p_name = str(cond.get("parameter") or cond.get("param") or cond.get("field") or "").strip()
                op_str = str(cond.get("op") or "==").strip()
                target = cond.get("value")
                if not p_name or p_name.lower() not in lower_params:
                    return None
                actual = lower_params[p_name.lower()]
                if not ConstraintArithmeticEngine._eval_predicate(actual, op_str, target):
                    return None
                matched_parts.append(f"{p_name}({actual}) {op_str} {target}")
                fields.append(p_name)
            reason = str(rule.get("description") or rule.get("reason") or f"Forbidden combination #{idx + 1}")
            rule_id = str(rule.get("id") or f"MX-{idx + 1}")
            expr = " & ".join(matched_parts)
            return ConstraintViolation(
                rule_type="mutual_exclusion",
                field="+".join(fields),
                actual=expr,
                limit=rule_id,
                delta=None,
                formula=expr,
                detail=f"Mutual exclusion {rule_id} triggered ({expr}): {reason}",
            )

        # Format B: Equality mapping {"when": {"param_a": val_a, "param_b": val_b}}
        when = rule.get("when")
        if not isinstance(when, dict) or not when:
            return None
        for cond_k, cond_v in when.items():
            if cond_k.lower() not in lower_params:
                return None
            actual = lower_params[cond_k.lower()]
            if not ConstraintArithmeticEngine._eval_predicate(actual, "==", cond_v):
                return None
        reason = str(rule.get("reason") or rule.get("description") or f"Forbidden parameter combination #{idx + 1}")
        cond_desc = " & ".join(f"{k}={v}" for k, v in when.items())
        return ConstraintViolation(
            rule_type="mutual_exclusion",
            field="+".join(when.keys()),
            actual=cond_desc,
            limit="forbidden_combination",
            delta=None,
            formula=cond_desc,
            detail=f"Mutual exclusion triggered ({cond_desc}): {reason}",
        )

    @staticmethod
    def _eval_predicate(actual: Any, op_str: str, target: Any) -> bool:
        d_act = to_decimal(actual)
        d_tgt = to_decimal(target)
        if d_act is not None and d_tgt is not None:
            if op_str == "==":
                return d_act == d_tgt
            if op_str == "!=":
                return d_act != d_tgt
            if op_str == ">=":
                return d_act >= d_tgt
            if op_str == ">":
                return d_act > d_tgt
            if op_str == "<=":
                return d_act <= d_tgt
            if op_str == "<":
                return d_act < d_tgt
            return False
        s_act = str(actual).strip().lower()
        s_tgt = str(target).strip().lower()
        if op_str == "==":
            return s_act == s_tgt
        if op_str == "!=":
            return s_act != s_tgt
        return False

    def _compute_cost_ledger(
        self,
        base_resources: tuple[ResourceLineSpec, ...],
        overrides: tuple[dict[str, Any], ...],
        constraints: dict[str, Any],
        *,
        version_runs: Decimal | None,
        version_booking_h: Decimal | None,
        version_sample_count: Decimal | None = None,
    ) -> tuple[CostLedgerSummary, list[ConstraintViolation]]:
        prc = constraints.get("prospective_resource_contract")
        if (
            isinstance(prc, dict)
            and version_sample_count is not None
            and to_decimal(prc.get("hours_per_sample")) is not None
            and to_decimal(prc.get("instrument_rate_per_hour")) is not None
        ):
            return self._compute_per_sample_contract_ledger(
                prc, version_sample_count, constraints, base_resources, overrides
            )

        override_map: dict[str, dict[str, Any]] = {}
        for ov in overrides:
            key = str(ov.get("name") or ov.get("item_id") or "").strip().lower()
            if key:
                override_map[key] = ov

        records: list[LineCostRecord] = []
        violations: list[ConstraintViolation] = []
        total = Decimal("0")
        unpriced: list[str] = []
        formula_terms: list[str] = []

        for res in base_resources:
            ov = override_map.get(res.name.lower()) or override_map.get(res.item_id.lower()) or {}
            qty = to_decimal(ov.get("quantity") if "quantity" in ov else res.quantity)
            hrs = to_decimal(ov.get("hours") if "hours" in ov else res.hours)
            price = to_decimal(ov.get("unit_price") if "unit_price" in ov else res.unit_price)
            stock = to_decimal(res.available_stock)
            max_book = to_decimal(res.max_booking_hours)

            # Apply version-level booking hour override to primary equipment booking if not individually overridden
            if (
                version_booking_h is not None
                and "hours" not in ov
                and res.category in {"equipment", "booking"}
                and hrs is not None
                and ov.get("scale_with_booking", True)
            ):
                if len([r for r in base_resources if r.category in {"equipment", "booking"} and to_decimal(r.hours) is not None]) == 1:
                    hrs = version_booking_h

            # Scale per-run consumables only when override explicitly requests per_run_qty
            if "per_run_quantity" in ov and version_runs is not None:
                per_run = to_decimal(ov.get("per_run_quantity"))
                if per_run is not None:
                    qty = per_run * version_runs

            stock_ok: bool | None = None
            if stock is not None and qty is not None:
                stock_ok = qty <= stock
                if not stock_ok:
                    violations.append(
                        ConstraintViolation(
                            rule_type="stock_limit",
                            field=res.name,
                            actual=fmt_dec(qty),
                            limit=fmt_dec(stock),
                            delta=fmt_dec(qty - stock),
                            formula=f"{qty} > {stock}",
                            detail=f"Requested quantity {qty} {res.unit} exceeds prospective stock {stock}.",
                        )
                    )

            booking_ok: bool | None = None
            if max_book is not None and hrs is not None:
                booking_ok = hrs <= max_book
                if not booking_ok:
                    violations.append(
                        ConstraintViolation(
                            rule_type="booking_limit",
                            field=res.name,
                            actual=fmt_dec(hrs),
                            limit=fmt_dec(max_book),
                            delta=fmt_dec(hrs - max_book),
                            formula=f"{hrs} h > {max_book} h",
                            detail=f"Equipment booking {hrs} h exceeds prospective slot limit {max_book} h.",
                        )
                    )

            line_cost: Decimal | None = None
            if price is None:
                unpriced.append(res.name)
                pricing_status = "not_reported"
                formula = "unit_price=not_reported"
            else:
                pricing_status = "reported"
                eff_units, formula = self._resolve_billable_units(res.category, res.unit, qty, hrs, price)
                line_cost = (eff_units * price).quantize(QUANT_2, rounding=ROUND_HALF_UP)
                total += line_cost
                formula_terms.append(f"{res.item_id}:{line_cost}")

            records.append(
                LineCostRecord(
                    item_id=res.item_id,
                    name=res.name,
                    category=res.category,
                    unit=res.unit,
                    quantity=fmt_dec(qty),
                    hours=fmt_dec(hrs),
                    unit_price=fmt_money(price),
                    line_cost=fmt_money(line_cost),
                    pricing_status=pricing_status,
                    formula=formula,
                    stock_ok=stock_ok,
                    booking_ok=booking_ok,
                    locator=res.locator,
                )
            )

        budget_limit = to_decimal(constraints.get("budget_limit"))
        budget_margin: Decimal | None = None
        within_budget: bool | None = None
        if budget_limit is not None:
            budget_margin = (budget_limit - total).quantize(QUANT_2, rounding=ROUND_HALF_UP)
            within_budget = total <= budget_limit
            if not within_budget:
                overage = (total - budget_limit).quantize(QUANT_2, rounding=ROUND_HALF_UP)
                violations.append(
                    ConstraintViolation(
                        rule_type="budget_limit",
                        field="total_cost",
                        actual=fmt_money(total),
                        limit=fmt_money(budget_limit),
                        delta=fmt_money(overage),
                        formula=f"{total} - {budget_limit} = +{overage}",
                        detail=f"Total prospective cost {total} exceeds budget_limit {budget_limit} by {overage}.",
                    )
                )

        trace = " + ".join(formula_terms) + f" = {total.quantize(QUANT_2)}" if formula_terms else "0.00 (no priced items)"
        ledger = CostLedgerSummary(
            currency=str(constraints.get("currency") or "CNY"),
            line_items=tuple(records),
            priced_total=total.quantize(QUANT_2, rounding=ROUND_HALF_UP),
            unpriced_items=tuple(unpriced),
            budget_limit=budget_limit,
            budget_margin=budget_margin,
            within_budget=within_budget,
            arithmetic_trace=trace,
            declared_resource_records=tuple(records),
        )
        return ledger, violations

    @staticmethod
    def _compute_per_sample_contract_ledger(
        prc: dict[str, Any],
        sample_count: Decimal,
        constraints: dict[str, Any],
        base_resources: tuple[ResourceLineSpec, ...] = (),
        overrides: tuple[dict[str, Any], ...] = (),
    ) -> tuple[CostLedgerSummary, list[ConstraintViolation]]:
        hrs_per = to_decimal(prc.get("hours_per_sample")) or Decimal(0)
        inst_rate = to_decimal(prc.get("instrument_rate_per_hour")) or Decimal(0)
        reag_rate = to_decimal(prc.get("reagent_gas_per_sample")) or Decimal(0)
        cons_rate = to_decimal(prc.get("consumable_per_sample")) or Decimal(0)
        setup_fee = to_decimal(prc.get("setup_fee")) or Decimal(0)

        hours = sample_count * hrs_per
        inst_cost = (hours * inst_rate).quantize(QUANT_2, rounding=ROUND_HALF_UP)
        reag_cost = (sample_count * reag_rate).quantize(QUANT_2, rounding=ROUND_HALF_UP)
        cons_cost = (sample_count * cons_rate).quantize(QUANT_2, rounding=ROUND_HALF_UP)
        setup_q = setup_fee.quantize(QUANT_2, rounding=ROUND_HALF_UP)
        total = (setup_q + inst_cost + reag_cost + cons_cost).quantize(QUANT_2, rounding=ROUND_HALF_UP)

        override_map = {
            str(ov.get("name") or ov.get("item_id") or "").strip().lower(): ov
            for ov in overrides
            if str(ov.get("name") or ov.get("item_id") or "").strip()
        }
        declared_records: list[LineCostRecord] = []
        unpriced: list[str] = []
        unpriced_records: list[LineCostRecord] = []
        for res in base_resources:
            ov = override_map.get(res.name.lower()) or override_map.get(res.item_id.lower()) or {}
            qty = to_decimal(ov.get("quantity") if "quantity" in ov else res.quantity)
            hrs = to_decimal(ov.get("hours") if "hours" in ov else res.hours)
            price = to_decimal(ov.get("unit_price") if "unit_price" in ov else res.unit_price)
            stock = to_decimal(res.available_stock)
            max_book = to_decimal(res.max_booking_hours)
            stock_ok = (qty <= stock) if (stock is not None and qty is not None) else None
            booking_ok = (hrs <= max_book) if (max_book is not None and hrs is not None) else None
            if price is None:
                unpriced.append(res.name)
                rec = LineCostRecord(
                    item_id=res.item_id,
                    name=res.name,
                    category=res.category,
                    unit=res.unit,
                    quantity=fmt_dec(qty),
                    hours=fmt_dec(hrs),
                    unit_price=None,
                    line_cost=None,
                    pricing_status="not_reported",
                    formula="unit_price=not_reported",
                    stock_ok=stock_ok,
                    booking_ok=booking_ok,
                    locator=res.locator,
                )
                declared_records.append(rec)
                unpriced_records.append(rec)
            else:
                eff_units, formula = ConstraintArithmeticEngine._resolve_billable_units(
                    res.category, res.unit, qty, hrs, price
                )
                l_cost = (eff_units * price).quantize(QUANT_2, rounding=ROUND_HALF_UP)
                declared_records.append(
                    LineCostRecord(
                        item_id=res.item_id,
                        name=res.name,
                        category=res.category,
                        unit=res.unit,
                        quantity=fmt_dec(qty),
                        hours=fmt_dec(hrs),
                        unit_price=fmt_money(price),
                        line_cost=fmt_money(l_cost),
                        pricing_status="reported",
                        formula=formula,
                        stock_ok=stock_ok,
                        booking_ok=booking_ok,
                        locator=res.locator,
                    )
                )

        # Reconcile non-overlapping ledger lines so sum(line_cost) == total with ZERO double-counting
        declared_priced_sum = sum(
            (to_decimal(r.line_cost) or Decimal(0) for r in declared_records if r.line_cost is not None),
            Decimal(0),
        ).quantize(QUANT_2, rounding=ROUND_HALF_UP)
        contract_var_sum = (inst_cost + reag_cost + cons_cost).quantize(QUANT_2, rounding=ROUND_HALF_UP)

        setup_line = LineCostRecord(
            item_id="PRC-SETUP",
            name="Prospective Facility Setup Fee",
            category="booking",
            unit="session",
            quantity=1.0,
            hours=None,
            unit_price=fmt_money(setup_q),
            line_cost=fmt_money(setup_q),
            pricing_status="reported",
            formula=f"1 session x {setup_q} = {setup_q}",
            stock_ok=None,
            booking_ok=None,
            locator="case.json#prospective_resource_contract.setup_fee",
        )

        if declared_records and declared_priced_sum == total:
            # Declared named resources already sum exactly to total (including setup)
            contract_records = list(declared_records)
        elif declared_records and declared_priced_sum == contract_var_sum:
            # Declared named resources reconcile exactly with inst+reagent+consumable; add setup fee once
            contract_records = ([setup_line] if setup_q > 0 else []) + list(declared_records)
        else:
            # Scaled version (e.g., different sample_count): use parametric contract lines + unpriced declared items only
            contract_records = [
                setup_line,
                LineCostRecord(
                    item_id="PRC-INST",
                    name="Instrument Booking Time",
                    category="equipment",
                    unit="h",
                    quantity=fmt_dec(sample_count),
                    hours=fmt_dec(hours),
                    unit_price=fmt_money(inst_rate),
                    line_cost=fmt_money(inst_cost),
                    pricing_status="reported",
                    formula=f"{sample_count} samples x {hrs_per} h/sample x {inst_rate}/h = {inst_cost}",
                    stock_ok=None,
                    booking_ok=None,
                    locator="case.json#prospective_resource_contract.instrument_rate_per_hour",
                ),
                LineCostRecord(
                    item_id="PRC-REAG",
                    name="Reagent & Gas Allocation",
                    category="reagent",
                    unit="sample",
                    quantity=fmt_dec(sample_count),
                    hours=None,
                    unit_price=fmt_money(reag_rate),
                    line_cost=fmt_money(reag_cost),
                    pricing_status="reported",
                    formula=f"{sample_count} samples x {reag_rate} = {reag_cost}",
                    stock_ok=None,
                    booking_ok=None,
                    locator="case.json#prospective_resource_contract.reagent_gas_per_sample",
                ),
                LineCostRecord(
                    item_id="PRC-CONS",
                    name="Consumables Allocation",
                    category="consumable",
                    unit="sample",
                    quantity=fmt_dec(sample_count),
                    hours=None,
                    unit_price=fmt_money(cons_rate),
                    line_cost=fmt_money(cons_cost),
                    pricing_status="reported",
                    formula=f"{sample_count} samples x {cons_rate} = {cons_cost}",
                    stock_ok=None,
                    booking_ok=None,
                    locator="case.json#prospective_resource_contract.consumable_per_sample",
                ),
            ]
            contract_records.extend(unpriced_records)

        violations: list[ConstraintViolation] = []
        budget_limit = to_decimal(constraints.get("budget_limit"))
        budget_margin: Decimal | None = None
        within_budget: bool | None = None
        if budget_limit is not None:
            budget_margin = (budget_limit - total).quantize(QUANT_2, rounding=ROUND_HALF_UP)
            within_budget = total <= budget_limit
            if not within_budget:
                overage = (total - budget_limit).quantize(QUANT_2, rounding=ROUND_HALF_UP)
                violations.append(
                    ConstraintViolation(
                        rule_type="budget_limit",
                        field="total_cost",
                        actual=fmt_money(total),
                        limit=fmt_money(budget_limit),
                        delta=fmt_money(overage),
                        formula=f"{setup_q}+{inst_cost}+{reag_cost}+{cons_cost}={total} > {budget_limit}",
                        detail=f"Prospective total {total} exceeds budget_limit {budget_limit} by {overage}.",
                    )
                )

        unpriced_suffix = f" (excludes {len(unpriced)} unpriced item(s): {', '.join(unpriced)})" if unpriced else ""
        trace = f"setup({setup_q})+inst({inst_cost})+reagent({reag_cost})+consumable({cons_cost})={total}{unpriced_suffix}"
        return (
            CostLedgerSummary(
                currency=str(prc.get("currency") or constraints.get("currency") or "USD"),
                line_items=tuple(contract_records),
                priced_total=total,
                unpriced_items=tuple(unpriced),
                budget_limit=budget_limit,
                budget_margin=budget_margin,
                within_budget=within_budget,
                arithmetic_trace=trace,
                declared_resource_records=tuple(declared_records),
            ),
            violations,
        )

    @staticmethod
    def _resolve_billable_units(
        category: str, unit: str, qty: Decimal | None, hrs: Decimal | None, price: Decimal
    ) -> tuple[Decimal, str]:
        unit_low = unit.strip().lower()
        if hrs is not None:
            if qty is None or qty == Decimal(1):
                return hrs, f"{hrs} h x {price} = {(hrs * price).quantize(QUANT_2)}"
            if qty == hrs and unit_low in HOUR_UNIT_TOKENS:
                return hrs, f"{hrs} {unit} x {price} = {(hrs * price).quantize(QUANT_2)}"
            if category in {"equipment", "booking"}:
                eff = qty * hrs
                return eff, f"{qty} x {hrs} h x {price} = {(eff * price).quantize(QUANT_2)}"
        eff_q = qty if qty is not None else Decimal(1)
        return eff_q, f"{eff_q} {unit} x {price} = {(eff_q * price).quantize(QUANT_2)}"

    @staticmethod
    def _compute_schedule(
        cand: CandidateVersionSpec | None,
        resources: tuple[ResourceLineSpec, ...],
        constraints: dict[str, Any],
    ) -> tuple[ScheduleSummary, list[ConstraintViolation], int | None]:
        violations: list[ConstraintViolation] = []
        time_window = to_decimal(constraints.get("time_window_h"))
        total_h: Decimal | None = None
        source = "not_reported"
        trace = "duration not declared in inputs"
        channels: int | None = None
        booking_windows: int | None = None

        prc = constraints.get("prospective_resource_contract")
        if cand is not None:
            if isinstance(cand.parallel_channels, int) and cand.parallel_channels > 0:
                channels = cand.parallel_channels
            step_h = ConstraintArithmeticEngine._sum_step_critical_path(cand.steps)
            cand_dur = to_decimal(cand.duration_h)
            cand_book = to_decimal(cand.booking_hours)
            cand_samples = to_decimal(cand.sample_count)
            hrs_per = to_decimal(prc.get("hours_per_sample")) if isinstance(prc, dict) else None
            if cand_samples is not None and hrs_per is not None:
                total_h = cand_samples * hrs_per
                source = "case.json#prospective_resource_contract.hours_per_sample"
                trace = f"{cand_samples} samples x {hrs_per} h/sample = {total_h} h"
            elif cand_dur is not None:
                total_h = cand_dur
                source = f"{cand.locator}.duration_h"
                trace = f"declared duration_h={cand_dur}"
            elif step_h is not None:
                total_h = step_h
                source = f"{cand.locator}.steps"
                trace = f"critical_path_sum(steps)={step_h}"
            elif cand_book is not None:
                total_h = cand_book
                source = f"{cand.locator}.booking_hours"
                trace = f"declared booking_hours={cand_book}"

            # Check booking window count ceiling if samples_per_window & max_booking_windows exist
            spw = to_decimal(constraints.get("samples_per_window"))
            max_win = to_decimal(constraints.get("max_booking_windows"))
            if cand_samples is not None and spw is not None and spw > 0:
                win_dec = (cand_samples / spw).to_integral_value(rounding=ROUND_CEILING)
                booking_windows = int(win_dec)
                if max_win is not None and win_dec > max_win:
                    violations.append(
                        ConstraintViolation(
                            rule_type="booking_windows",
                            field="booking_windows",
                            actual=booking_windows,
                            limit=int(max_win),
                            delta=int(win_dec - max_win),
                            formula=f"ceil({cand_samples}/{spw})={booking_windows} > {int(max_win)}",
                            detail=f"Requires {booking_windows} booking windows, exceeding max_booking_windows={int(max_win)}.",
                        )
                    )

        if total_h is None:
            eq_hours = [to_decimal(r.hours) for r in resources if to_decimal(r.hours) is not None]
            if eq_hours:
                total_h = max(eq_hours)
                source = "resource_booking_contract"
                trace = f"max(equipment_booking_hours)={total_h}"

        margin: Decimal | None = None
        within: bool | None = None
        if total_h is not None and time_window is not None:
            margin = time_window - total_h
            within = total_h <= time_window
            if not within:
                over = total_h - time_window
                violations.append(
                    ConstraintViolation(
                        rule_type="time_window",
                        field="total_duration_h",
                        actual=fmt_dec(total_h),
                        limit=fmt_dec(time_window),
                        delta=fmt_dec(over),
                        formula=f"{total_h} h - {time_window} h = +{over} h",
                        detail=f"Required duration {total_h} h exceeds time_window_h {time_window} h by {over} h.",
                    )
                )

        return (
            ScheduleSummary(
                total_duration_h=total_h,
                time_window_h=time_window,
                time_margin_h=margin,
                within_window=within,
                duration_source=source,
                parallel_channels=channels,
                arithmetic_trace=trace,
            ),
            violations,
            booking_windows,
        )

    @staticmethod
    def _sum_step_critical_path(steps: tuple[dict[str, Any], ...]) -> Decimal | None:
        if not steps:
            return None
        groups: dict[str, Decimal] = {}
        serial = Decimal("0")
        found_any = False
        for step in steps:
            dur = to_decimal(step.get("duration_h") or step.get("hours"))
            if dur is None:
                continue
            found_any = True
            pg = step.get("parallel_group")
            if pg:
                key = str(pg)
                groups[key] = max(groups.get(key, Decimal("0")), dur)
            else:
                serial += dur
        if not found_any:
            return None
        return serial + sum(groups.values(), Decimal("0"))

    @staticmethod
    def _diff_versions(prev: VersionEvaluation, curr: VersionEvaluation) -> PairwiseRevisionDiff:
        all_keys = sorted(set(prev.parameters.keys()) | set(curr.parameters.keys()))
        changes: list[dict[str, Any]] = []
        for key in all_keys:
            v_old = prev.parameters.get(key)
            v_new = curr.parameters.get(key)
            if v_old != v_new:
                d_old, d_new = to_decimal(v_old), to_decimal(v_new)
                delta = fmt_dec(d_new - d_old) if (d_old is not None and d_new is not None) else None
                changes.append({"field": key, "before": v_old, "after": v_new, "delta": delta})
        for meta_key, v_old, v_new in (
            ("replicates", prev.replicates, curr.replicates),
            ("runs", prev.runs, curr.runs),
        ):
            if v_old != v_new:
                d_old, d_new = to_decimal(v_old), to_decimal(v_new)
                delta = fmt_dec(d_new - d_old) if (d_old is not None and d_new is not None) else None
                changes.append({"field": meta_key, "before": v_old, "after": v_new, "delta": delta})

        prev_vios = {f"{v.rule_type}:{v.field}" for v in prev.violations}
        curr_vios = {f"{v.rule_type}:{v.field}" for v in curr.violations}
        cost_delta = curr.cost_ledger.priced_total - prev.cost_ledger.priced_total
        dur_delta: Decimal | None = None
        if prev.schedule.total_duration_h is not None and curr.schedule.total_duration_h is not None:
            dur_delta = curr.schedule.total_duration_h - prev.schedule.total_duration_h

        return PairwiseRevisionDiff(
            from_version=prev.version_id,
            to_version=curr.version_id,
            parameter_changes=tuple(changes),
            cost_delta=cost_delta,
            duration_delta=dur_delta,
            resolved_violations=tuple(sorted(prev_vios - curr_vios)),
            new_violations=tuple(sorted(curr_vios - prev_vios)),
            remaining_violations=tuple(sorted(prev_vios & curr_vios)),
        )
