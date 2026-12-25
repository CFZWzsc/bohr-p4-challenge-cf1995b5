"""DoE factor matrix, finite-domain solver, exact Decimal ledger, and multi-version diff engine."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterator

from exp_design_forge.intake_manifest import IntakeBundle

_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")


def to_decimal(raw: Any) -> Decimal | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and (math.isnan(raw) or math.isinf(raw)):
            return None
        return Decimal(str(raw))
    if isinstance(raw, str):
        cleaned = raw.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None
    return None


def dec_float(val: Decimal | None, quant: Decimal = _Q2) -> float | None:
    if val is None:
        return None
    return float(val.quantize(quant, rounding=ROUND_HALF_UP))


def compact_str(raw: Any, max_len: int = 360) -> str:
    if isinstance(raw, str):
        return " ".join(raw.split())[:max_len]
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return str(raw)
    return ""


def iter_json_nodes(node: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for k, v in node.items():
            nxt = f"{prefix}.{k}" if prefix else str(k)
            yield nxt, v
            yield from iter_json_nodes(v, nxt)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            nxt = f"{prefix}[{idx}]"
            yield nxt, item
            yield from iter_json_nodes(item, nxt)


def locate_field(payload: dict[str, Any], candidates: tuple[str, ...]) -> tuple[str | None, Any]:
    wanted = {c.lower() for c in candidates}
    for path, val in iter_json_nodes(payload):
        leaf = path.rsplit(".", 1)[-1].split("[", 1)[0].lower()
        if leaf in wanted and val not in (None, "", [], {}):
            return path, val
    return None, None


def locate_records(payload: dict[str, Any], candidates: tuple[str, ...]) -> tuple[str | None, list[dict[str, Any]]]:
    path, raw = locate_field(payload, candidates)
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(item)
            elif item not in (None, ""):
                out.append({"name": compact_str(item, 120)})
        return path, out
    if isinstance(raw, dict):
        out = []
        for k, v in raw.items():
            if isinstance(v, dict):
                merged = dict(v)
                merged.setdefault("name", k)
                out.append(merged)
            else:
                out.append({"name": k, "value": v})
        return path, out
    return path, []


def pick_decimal(record: dict[str, Any], keys: tuple[str, ...]) -> Decimal | None:
    for k in keys:
        if k in record:
            val = to_decimal(record[k])
            if val is not None:
                return val
    return None


@dataclass(frozen=True, slots=True)
class DomainBound:
    name: str
    unit: str | None
    min_val: Decimal | None
    max_val: Decimal | None
    step_size: Decimal | None
    hardware_ceiling: Decimal | None
    safety_ceiling: Decimal | None
    material_ceiling: Decimal | None
    allowed_values: tuple[Any, ...]
    default_val: Any
    constraint_basis: str
    provenance_path: str | None

    @property
    def effective_upper(self) -> Decimal | None:
        caps = [c for c in (self.max_val, self.hardware_ceiling, self.safety_ceiling, self.material_ceiling) if c is not None]
        return min(caps) if caps else None

    def check_value(self, raw_value: Any) -> list[str]:
        violations: list[str] = []
        if self.allowed_values:
            if raw_value not in self.allowed_values and str(raw_value) not in {str(v) for v in self.allowed_values}:
                violations.append(f"{self.name}={raw_value} outside allowed discrete set {list(self.allowed_values)}")
            return violations
        val = to_decimal(raw_value)
        if val is None:
            violations.append(f"{self.name}={raw_value} is non-numeric for bounded parameter")
            return violations
        if self.min_val is not None and val < self.min_val:
            violations.append(f"{self.name}={val} below min {self.min_val} {self.unit or ''}".strip())
        if self.max_val is not None and val > self.max_val:
            violations.append(f"{self.name}={val} above max {self.max_val} {self.unit or ''}".strip())
        if self.hardware_ceiling is not None and val > self.hardware_ceiling:
            violations.append(f"{self.name}={val} exceeds hardware_ceiling {self.hardware_ceiling}")
        if self.safety_ceiling is not None and val > self.safety_ceiling:
            violations.append(f"{self.name}={val} exceeds safety_ceiling {self.safety_ceiling}")
        if self.material_ceiling is not None and val > self.material_ceiling:
            violations.append(f"{self.name}={val} exceeds material_ceiling {self.material_ceiling}")
        if self.step_size is not None and self.step_size > 0 and self.min_val is not None:
            offset = (val - self.min_val) % self.step_size
            if offset != 0:
                violations.append(f"{self.name}={val} off step_size={self.step_size} grid from min={self.min_val}")
        return violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "unit": self.unit,
            "min": dec_float(self.min_val, _Q4),
            "max": dec_float(self.max_val, _Q4),
            "effective_upper": dec_float(self.effective_upper, _Q4),
            "step_size": dec_float(self.step_size, _Q4),
            "hardware_ceiling": dec_float(self.hardware_ceiling, _Q4),
            "safety_ceiling": dec_float(self.safety_ceiling, _Q4),
            "material_ceiling": dec_float(self.material_ceiling, _Q4),
            "values": list(self.allowed_values) if self.allowed_values else None,
            "default": self.default_val,
            "source": self.constraint_basis,
            "path": self.provenance_path,
        }


@dataclass(frozen=True, slots=True)
class ExclusionRule:
    rule_id: str
    description: str
    predicates: tuple[dict[str, Any], ...]

    def triggered_by(self, param_map: dict[str, Any]) -> bool:
        if not self.predicates:
            return False
        for pred in self.predicates:
            pname = str(pred.get("parameter") or pred.get("name") or "")
            op = str(pred.get("op") or "==").strip()
            target = to_decimal(pred.get("value"))
            actual = to_decimal(param_map.get(pname))
            if actual is None or target is None:
                return False
            match op:
                case ">=":
                    ok = actual >= target
                case "<=":
                    ok = actual <= target
                case ">":
                    ok = actual > target
                case "<":
                    ok = actual < target
                case "==" | "=":
                    ok = actual == target
                case "!=":
                    ok = actual != target
                case _:
                    ok = False
            if not ok:
                return False
        return True


@dataclass(frozen=True, slots=True)
class FactorRecord:
    name: str
    role: str
    operational_definition: str
    measurement_method: str
    unit: str | None
    min_val: float | None
    max_val: float | None
    allowed_values: tuple[Any, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "operational_definition": self.operational_definition,
            "measurement": self.measurement_method,
            "unit": self.unit,
            "range": {
                "min": self.min_val,
                "max": self.max_val,
                "values": list(self.allowed_values) if self.allowed_values else None,
            },
        }


@dataclass(frozen=True, slots=True)
class EngineOutput:
    research_goal: str | None
    goal_source: str | None
    domains: tuple[DomainBound, ...]
    domain_source: str | None
    exclusions: tuple[ExclusionRule, ...]
    factors: tuple[FactorRecord, ...]
    factor_source: str | None
    hypotheses: tuple[dict[str, Any], ...]
    readout_criteria: dict[str, Any]
    resource_rows: tuple[dict[str, Any], ...]
    budget_summary: dict[str, Any]
    versioned_plans: tuple[dict[str, Any], ...]
    revision_diffs: tuple[dict[str, Any], ...]
    revision_summary: dict[str, Any]
    recommended_version_id: str | None
    protocol_steps: tuple[dict[str, Any], ...]
    constraint_notes: tuple[str, ...]
    plan_source: str | None


class FactorMatrixEngine:
    """Transforms raw case manifest into bounded DoE matrix, Decimal ledger, and versioned plan audit."""

    _GOAL_KEYS = (
        "objective",
        "research_goal",
        "goal",
        "research_question",
        "question",
        "task_instruction",
        "instruction",
    )
    _DOMAIN_KEYS = ("finite_domains", "parameter_domains", "parameter_ranges", "parameters", "domains")
    _VAR_KEYS = ("variables", "factors", "independent_variables", "measurements", "endpoints")
    _PLAN_KEYS = ("candidate_plans", "plans", "plan_versions", "versions", "candidates")
    _RESOURCE_KEYS = ("resources", "materials", "equipment", "consumables", "reagents", "inventory", "catalog")

    def run(self, bundle: IntakeBundle) -> EngineOutput:
        case = bundle.raw_case
        goal, goal_src = self._extract_goal(case, bundle.task_brief)
        dom_src, domains = self._extract_domains(case)
        exclusions = self._extract_exclusions(case)
        var_src, factors = self._extract_factors(case, domains)
        hypotheses = self._build_hypotheses(goal, factors)
        readout = self._build_readout(factors)
        resources, budget_base = self._build_resource_ledger(case, bundle)
        plan_src, raw_plans = locate_records(case, self._PLAN_KEYS)
        contract_cfg = case.get("prospective_resource_contract") if isinstance(case.get("prospective_resource_contract"), dict) else {}

        evaluated_plans, recommended_id = self._evaluate_candidate_plans(
            raw_plans, domains, exclusions, contract_cfg, budget_base
        )
        diffs, rev_summary = self._compute_revision_diffs(evaluated_plans, recommended_id)

        # Merge selected plan's prospective contract cost/hours into top-level budget if applicable
        budget = self._finalize_budget(case, budget_base, contract_cfg, evaluated_plans, recommended_id)
        steps = self._build_protocol_steps(domains, resources, evaluated_plans, recommended_id, contract_cfg)

        notes: list[str] = []
        for dom in domains:
            if dom.min_val is None and dom.max_val is None and not dom.allowed_values:
                notes.append(f"unbounded_parameter_domain:{dom.name}")
        if budget.get("unpriced_items"):
            notes.append(f"unpriced_resource_items:{budget['unpriced_items']}")
        if not evaluated_plans:
            notes.append("no_candidate_plan_supplied")
        if budget.get("time_conflict"):
            notes.append("schedule_window_conflict")
        if budget.get("within_budget") is False:
            notes.append(f"budget_overrun:{budget.get('variance')}")
        if evaluated_plans and recommended_id is None:
            notes.append("no_feasible_candidate_plan_found")

        return EngineOutput(
            research_goal=goal,
            goal_source=goal_src,
            domains=tuple(domains),
            domain_source=dom_src,
            exclusions=tuple(exclusions),
            factors=tuple(factors),
            factor_source=var_src,
            hypotheses=tuple(hypotheses),
            readout_criteria=readout,
            resource_rows=tuple(resources),
            budget_summary=budget,
            versioned_plans=tuple(evaluated_plans),
            revision_diffs=tuple(diffs),
            revision_summary=rev_summary,
            recommended_version_id=recommended_id,
            protocol_steps=tuple(steps),
            constraint_notes=tuple(notes),
            plan_source=plan_src,
        )

    def _extract_goal(self, case: dict[str, Any], task_brief: str) -> tuple[str | None, str | None]:
        for key in self._GOAL_KEYS:
            path, val = locate_field(case, (key,))
            txt = compact_str(val, 600)
            if txt:
                return txt, path
        path, task_val = locate_field(case, ("task", "prompt", "title"))
        if isinstance(task_val, dict):
            for sub in ("goal", "objective", "question", "description", "prompt"):
                txt = compact_str(task_val.get(sub), 600)
                if txt:
                    return txt, f"{path}.{sub}"
        txt = compact_str(task_val, 600)
        if txt:
            return txt, path
        if task_brief:
            for ln in task_brief.splitlines():
                cleaned = ln.strip().lstrip("#").strip()
                if len(cleaned) >= 16:
                    return cleaned[:600], "task.md"
        return None, None

    def _extract_domains(self, case: dict[str, Any]) -> tuple[str | None, list[DomainBound]]:
        path, records = locate_records(case, self._DOMAIN_KEYS)
        out: list[DomainBound] = []
        for rec in records:
            name = compact_str(rec.get("name") or rec.get("parameter") or rec.get("key"), 96)
            if not name:
                continue
            vals = rec.get("values") or rec.get("levels") or rec.get("allowed")
            allowed = tuple(vals) if isinstance(vals, list) else ()
            out.append(
                DomainBound(
                    name=name,
                    unit=compact_str(rec.get("unit") or rec.get("units"), 24) or None,
                    min_val=pick_decimal(rec, ("min_val", "min", "minimum", "lower", "low", "range_min")),
                    max_val=pick_decimal(rec, ("max_val", "max", "maximum", "upper", "high", "range_max")),
                    step_size=pick_decimal(rec, ("step_size", "step", "increment")),
                    hardware_ceiling=pick_decimal(rec, ("hardware_ceiling", "instrument_ceiling")),
                    safety_ceiling=pick_decimal(rec, ("safety_ceiling", "ehs_ceiling")),
                    material_ceiling=pick_decimal(rec, ("material_ceiling", "reagent_ceiling")),
                    allowed_values=allowed,
                    default_val=rec.get("default") if rec.get("default") is not None else rec.get("value"),
                    constraint_basis=compact_str(rec.get("constraint_basis") or rec.get("source") or rec.get("basis"), 180)
                    or "case_input_domain",
                    provenance_path=path,
                )
            )
        return path, out

    @staticmethod
    def _extract_exclusions(case: dict[str, Any]) -> list[ExclusionRule]:
        raw = case.get("mutual_exclusions")
        if not isinstance(raw, list):
            return []
        rules: list[ExclusionRule] = []
        for idx, item in enumerate(raw, start=1):
            if not isinstance(item, dict):
                continue
            conds = item.get("conditions")
            preds = tuple(c for c in conds if isinstance(c, dict)) if isinstance(conds, list) else ()
            rules.append(
                ExclusionRule(
                    rule_id=compact_str(item.get("id"), 48) or f"MX-{idx}",
                    description=compact_str(item.get("description"), 240) or "parameter combination excluded",
                    predicates=preds,
                )
            )
        return rules

    def _extract_factors(
        self, case: dict[str, Any], domains: list[DomainBound]
    ) -> tuple[str | None, list[FactorRecord]]:
        path, records = locate_records(case, self._VAR_KEYS)
        domain_idx = {d.name.lower(): d for d in domains}
        out: list[FactorRecord] = []
        for rec in records:
            name = compact_str(rec.get("name") or rec.get("variable") or rec.get("label"), 96)
            if not name:
                continue
            role = compact_str(rec.get("role") or rec.get("type"), 32).lower()
            if role not in {"independent", "dependent", "controlled", "confounder"}:
                role = "dependent"
            dom = domain_idx.get(name.lower())
            lo = pick_decimal(rec, ("min", "min_val", "range_min")) or (dom.min_val if dom else None)
            hi = pick_decimal(rec, ("max", "max_val", "range_max")) or (dom.effective_upper if dom else None)
            vals = rec.get("values") if isinstance(rec.get("values"), list) else (list(dom.allowed_values) if dom else [])
            default_op = (
                "varied across declared finite parameter levels and logged per run"
                if role == "independent"
                else "quantified via declared primary assay under matched controls"
            )
            out.append(
                FactorRecord(
                    name=name,
                    role=role,
                    operational_definition=compact_str(rec.get("operational_definition") or rec.get("definition"), 200)
                    or default_op,
                    measurement_method=compact_str(rec.get("measurement") or rec.get("assay") or rec.get("method"), 160)
                    or "not_provided_in_case",
                    unit=compact_str(rec.get("unit") or rec.get("units"), 24) or (dom.unit if dom else None),
                    min_val=dec_float(lo, _Q4),
                    max_val=dec_float(hi, _Q4),
                    allowed_values=tuple(vals),
                )
            )
        if not out and domains:
            for dom in domains:
                desc = f"manipulated within [{dom.min_val}, {dom.effective_upper}] {dom.unit or ''}".strip()
                out.append(
                    FactorRecord(
                        name=dom.name,
                        role="independent",
                        operational_definition=desc,
                        measurement_method="logged instrument setpoint",
                        unit=dom.unit,
                        min_val=dec_float(dom.min_val, _Q4),
                        max_val=dec_float(dom.effective_upper, _Q4),
                        allowed_values=dom.allowed_values,
                    )
                )
        return path, out

    @staticmethod
    def _build_hypotheses(goal: str | None, factors: list[FactorRecord]) -> list[dict[str, Any]]:
        if not goal:
            return []
        indep = [f for f in factors if f.role == "independent"][:3]
        dep = [f for f in factors if f.role == "dependent"][:3]
        if not dep:
            dep = factors[:2]
        hyps: list[dict[str, Any]] = []
        if indep and dep:
            for idx, factor in enumerate(indep, start=1):
                response = dep[(idx - 1) % len(dep)]
                hyps.append({
                    "id": f"H{idx}",
                    "independent_factor": factor.name,
                    "dependent_response": response.name,
                    "statement": (
                        f"Modulating {factor.name} across its bounded domain produces a reproducible, "
                        f"directionally consistent shift in {response.name} relative to the matched control arm."
                    ),
                    "null_hypothesis": (
                        f"No systematic shift in {response.name} across tested {factor.name} levels beyond control variance."
                    ),
                    "falsification_criterion": (
                        f"Observed {response.name} delta remains inside the pooled control 95% confidence band or fails monotonicity across replicates."
                    ),
                })
        elif dep:
            primary = dep[0]
            hyps.append({
                "id": "H1",
                "independent_factor": "treatment_arm",
                "dependent_response": primary.name,
                "statement": f"The candidate protocol alters {primary.name} beyond combined measurement uncertainty relative to matched control.",
                "null_hypothesis": f"No detectable difference in {primary.name} between treatment and matched control.",
                "falsification_criterion": f"Treatment and control {primary.name} intervals overlap across all biological replicates.",
            })
        else:
            hyps.append({
                "id": "H1",
                "independent_factor": "protocol_condition",
                "dependent_response": "primary_endpoint",
                "statement": f"Structured execution targeting '{goal[:140]}' separates active treatment from negative control beyond assay noise.",
                "null_hypothesis": "No separation between treatment arm and negative baseline control.",
                "falsification_criterion": "Primary endpoint fails to exceed blank baseline plus 3x blank standard deviation.",
            })
        return hyps

    @staticmethod
    def _build_readout(factors: list[FactorRecord]) -> dict[str, Any]:
        dep = [f for f in factors if f.role == "dependent"]
        if not dep:
            return {
                "primary": None,
                "measurement": "not_provided_in_case",
                "units": None,
                "acceptance_rule": "not_provided: define primary quantitative assay and replicate CV ceiling before run",
                "secondary": [],
            }
        lead = dep[0]
        return {
            "primary": lead.name,
            "measurement": lead.measurement_method,
            "units": lead.unit,
            "acceptance_rule": (
                f"Treatment vs matched control difference in {lead.name} must exceed pooled replicate uncertainty "
                "with positive control within reference bounds and blank below baseline threshold."
            ),
            "secondary": [f.name for f in dep[1:]],
        }

    def _build_resource_ledger(
        self, case: dict[str, Any], bundle: IntakeBundle
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        src_path, items = locate_records(case, self._RESOURCE_KEYS)
        if not items and bundle.tables:
            for tbl in bundle.tables:
                for row in tbl.records:
                    copied = dict(row)
                    copied.setdefault("source", tbl.source_name)
                    items.append(copied)
            src_path = bundle.tables[0].source_name

        rows: list[dict[str, Any]] = []
        total_cost = Decimal("0")
        total_hours = Decimal("0")
        priced_count = 0
        hours_seen = False

        for rec in items:
            name = compact_str(rec.get("name") or rec.get("item") or rec.get("model") or rec.get("resource"), 96)
            if not name:
                continue
            kind_str = compact_str(rec.get("kind") or rec.get("type") or rec.get("category"), 36) or "unspecified"
            qty = pick_decimal(rec, ("quantity", "qty", "count", "n", "units", "amount"))
            price = pick_decimal(rec, ("unit_price", "price", "unit_cost", "cost_per_unit", "rate"))
            hours = pick_decimal(rec, ("hours", "duration_h", "booking_hours", "machine_hours"))
            line_cost: Decimal | None = None
            is_equip = kind_str.lower() in {"equipment", "instrument", "device", "facility"}
            if is_equip and hours is not None and price is not None and (qty is None or qty == Decimal("1")):
                line_cost = (hours * price).quantize(_Q2, rounding=ROUND_HALF_UP)
                total_cost += line_cost
                priced_count += 1
            elif qty is not None and price is not None:
                line_cost = (qty * price).quantize(_Q2, rounding=ROUND_HALF_UP)
                total_cost += line_cost
                priced_count += 1
            elif hours is not None and price is not None:
                line_cost = (hours * price).quantize(_Q2, rounding=ROUND_HALF_UP)
                total_cost += line_cost
                priced_count += 1
            if hours is not None:
                total_hours += hours
                hours_seen = True
            rows.append({
                "name": name,
                "kind": kind_str,
                "quantity": dec_float(qty, _Q4),
                "unit": compact_str(rec.get("unit") or rec.get("units"), 24) or None,
                "unit_price": dec_float(price, _Q2),
                "hours": dec_float(hours, _Q2),
                "line_cost": dec_float(line_cost, _Q2),
                "availability": compact_str(rec.get("availability") or rec.get("status"), 64) or "not_stated",
                "source": compact_str(rec.get("source"), 96) or src_path,
            })

        _, cur_val = locate_field(case, ("currency",))
        summary = {
            "currency": compact_str(cur_val, 12) or None,
            "line_items": len(rows),
            "priced_items": priced_count,
            "unpriced_items": len(rows) - priced_count,
            "line_item_total_cost": dec_float(total_cost, _Q2) if priced_count else None,
            "total_cost": dec_float(total_cost, _Q2) if priced_count else None,
            "total_hours": dec_float(total_hours, _Q2) if hours_seen else None,
            "arithmetic_formula": "line_cost = Decimal(quantity) * Decimal(unit_price); total_cost = sum(line_cost)",
            "source": src_path,
        }
        return rows, summary

    @staticmethod
    def _calc_prospective_contract(
        sample_count: int | None, contract_cfg: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not contract_cfg or sample_count is None:
            return None
        n = Decimal(sample_count)
        setup = pick_decimal(contract_cfg, ("setup_fee", "base_fee")) or Decimal("0")
        rate_hr = pick_decimal(contract_cfg, ("instrument_rate_per_hour", "hourly_rate")) or Decimal("0")
        hrs_per = pick_decimal(contract_cfg, ("hours_per_sample", "duration_per_sample_h")) or Decimal("0")
        reag_per = pick_decimal(contract_cfg, ("reagent_gas_per_sample", "reagent_per_sample")) or Decimal("0")
        cons_per = pick_decimal(contract_cfg, ("consumable_per_sample", "consumables_per_sample")) or Decimal("0")

        total_hours = (n * hrs_per).quantize(_Q2, rounding=ROUND_HALF_UP)
        instrument_cost = (total_hours * rate_hr).quantize(_Q2, rounding=ROUND_HALF_UP)
        reagent_cost = (n * reag_per).quantize(_Q2, rounding=ROUND_HALF_UP)
        consumable_cost = (n * cons_per).quantize(_Q2, rounding=ROUND_HALF_UP)
        total_cost = (setup + instrument_cost + reagent_cost + consumable_cost).quantize(_Q2, rounding=ROUND_HALF_UP)

        budget_cap = pick_decimal(contract_cfg, ("budget_limit", "max_cost"))
        sched_cap = pick_decimal(contract_cfg, ("schedule_limit_hours", "time_window_h"))
        spw = pick_decimal(contract_cfg, ("samples_per_window",))
        max_win = pick_decimal(contract_cfg, ("max_booking_windows",))
        windows_needed = math.ceil(sample_count / int(spw)) if (spw and spw > 0) else None
        windows_ok = (windows_needed <= int(max_win)) if (windows_needed is not None and max_win is not None) else None

        return {
            "sample_count": sample_count,
            "setup_fee": dec_float(setup, _Q2),
            "instrument_cost": dec_float(instrument_cost, _Q2),
            "reagent_cost": dec_float(reagent_cost, _Q2),
            "consumable_cost": dec_float(consumable_cost, _Q2),
            "total_cost": dec_float(total_cost, _Q2),
            "budget_limit": dec_float(budget_cap, _Q2),
            "within_budget": (total_cost <= budget_cap) if budget_cap is not None else None,
            "budget_margin": dec_float(budget_cap - total_cost, _Q2) if budget_cap is not None else None,
            "total_hours": dec_float(total_hours, _Q2),
            "schedule_limit_hours": dec_float(sched_cap, _Q2),
            "within_schedule": (total_hours <= sched_cap) if sched_cap is not None else None,
            "booking_windows_needed": windows_needed,
            "max_booking_windows": int(max_win) if max_win is not None else None,
            "within_booking_windows": windows_ok,
            "formula": (
                f"{setup} + {sample_count} * ({hrs_per}h*{rate_hr}/h + {reag_per} + {cons_per}) = {total_cost}"
            ),
        }

    def _evaluate_candidate_plans(
        self,
        raw_plans: list[dict[str, Any]],
        domains: list[DomainBound],
        exclusions: list[ExclusionRule],
        contract_cfg: dict[str, Any],
        budget_base: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], str | None]:
        domain_by_name = {d.name: d for d in domains}
        evaluated: list[dict[str, Any]] = []

        for idx, raw in enumerate(raw_plans, start=1):
            vid = compact_str(raw.get("version_id") or raw.get("version") or raw.get("revision"), 64) or f"v{idx}"
            label = compact_str(raw.get("label") or raw.get("title") or raw.get("name"), 140) or f"Candidate {vid}"
            params_obj = raw.get("parameters") if isinstance(raw.get("parameters"), dict) else {}
            if not params_obj:
                params_obj = {
                    k: v
                    for k, v in raw.items()
                    if k not in {"version", "version_id", "revision", "label", "title", "name", "controls_specified", "safety_prerequisites", "equipment_status"}
                    and isinstance(v, (int, float, str))
                }

            domain_violations: list[str] = []
            for pname, pval in params_obj.items():
                bound = domain_by_name.get(pname)
                if bound is not None:
                    domain_violations.extend(bound.check_value(pval))

            exclusion_hits = [
                f"{rule.rule_id}: {rule.description}"
                for rule in exclusions
                if rule.triggered_by(params_obj)
            ]

            controls_raw = raw.get("controls_specified")
            controls = [compact_str(c, 120) for c in controls_raw] if isinstance(controls_raw, list) else []
            control_issues: list[str] = []
            if isinstance(controls_raw, list):
                if len(controls) < 2:
                    control_issues.append("insufficient_controls: fewer than 2 distinct control arms (single blank alone is inadequate)")
                joined_ctrl = " ".join(controls).lower()
                if "positive" not in joined_ctrl and "benchmark" not in joined_ctrl and "reference" not in joined_ctrl and "阳性" not in joined_ctrl:
                    control_issues.append("missing_positive_or_benchmark_control")

            equip_raw = raw.get("equipment_status")
            equip_issues: list[str] = []
            if isinstance(equip_raw, dict):
                for eq_name, eq_state in equip_raw.items():
                    st = compact_str(eq_state, 64).lower()
                    if st not in {"available", "ready", "calibrated", "ok"}:
                        equip_issues.append(f"equipment_unavailable:{eq_name}={st}")

            safety_raw = raw.get("safety_prerequisites")
            safety_list = [compact_str(s, 140) for s in safety_raw] if isinstance(safety_raw, list) else []
            safety_pending = [s for s in safety_list if "pending" in s.lower() or "unapproved" in s.lower() or "待" in s]

            sc_dec = pick_decimal(raw, ("sample_count", "n_samples", "replicates"))
            sample_count = int(sc_dec) if sc_dec is not None else None
            prosp = self._calc_prospective_contract(sample_count, contract_cfg)

            resource_issues: list[str] = []
            if prosp:
                if prosp.get("within_budget") is False:
                    resource_issues.append(
                        f"over_budget: cost={prosp['total_cost']} > limit={prosp['budget_limit']}"
                    )
                if prosp.get("within_schedule") is False:
                    resource_issues.append(
                        f"over_schedule: hours={prosp['total_hours']} > limit={prosp['schedule_limit_hours']}"
                    )
                if prosp.get("within_booking_windows") is False:
                    resource_issues.append(
                        f"over_booking_windows: needed={prosp['booking_windows_needed']} > max={prosp['max_booking_windows']}"
                    )

            hard_blockers = domain_violations + exclusion_hits + equip_issues
            if hard_blockers:
                verdict = "infeasible_hard_violation"
                feasible = False
            elif resource_issues:
                verdict = "infeasible_resource_or_schedule"
                feasible = False
            elif control_issues or safety_pending:
                verdict = "conditional_needs_revision"
                feasible = False
            else:
                verdict = "feasible_recommended"
                feasible = True

            evaluated.append({
                "version_id": vid,
                "label": label,
                "sample_count": sample_count,
                "parameters": params_obj,
                "controls_specified": controls,
                "safety_prerequisites": safety_list,
                "equipment_status": equip_raw if isinstance(equip_raw, dict) else {},
                "domain_violations": domain_violations,
                "exclusion_violations": exclusion_hits,
                "control_issues": control_issues,
                "equipment_issues": equip_issues,
                "safety_pending_flags": safety_pending,
                "resource_issues": resource_issues,
                "prospective_cost_schedule": prosp,
                "feasible": feasible,
                "verdict": verdict,
                "raw_snapshot": raw,
            })

        evaluated.sort(key=lambda item: str(item["version_id"]))
        feasible_candidates = [p for p in evaluated if p["feasible"]]
        recommended_id = feasible_candidates[-1]["version_id"] if feasible_candidates else None
        return evaluated, recommended_id

    @staticmethod
    def _flatten_dict(obj: Any, prefix: str = "") -> dict[str, Any]:
        flat: dict[str, Any] = {}
        if isinstance(obj, dict):
            for k, v in obj.items():
                nxt = f"{prefix}.{k}" if prefix else str(k)
                flat.update(FactorMatrixEngine._flatten_dict(v, nxt))
        elif isinstance(obj, list):
            flat[prefix] = "; ".join(str(x) for x in obj)
        else:
            flat[prefix] = obj
        return flat

    def _compute_revision_diffs(
        self, evaluated_plans: list[dict[str, Any]], recommended_id: str | None
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if len(evaluated_plans) < 2:
            return [], {
                "status": "no_prior_version",
                "versions_evaluated": len(evaluated_plans),
                "recommended_version_id": recommended_id,
                "base_version": None,
                "compared_version": evaluated_plans[-1]["version_id"] if evaluated_plans else None,
                "changed_fields": [],
            }

        diffs: list[dict[str, Any]] = []
        last_changed: list[dict[str, Any]] = []
        for prev, curr in zip(evaluated_plans, evaluated_plans[1:]):
            old_flat = self._flatten_dict(prev["raw_snapshot"])
            new_flat = self._flatten_dict(curr["raw_snapshot"])
            changed: list[dict[str, Any]] = []
            for key in sorted(set(old_flat) | set(new_flat)):
                if key in {"version_id", "version", "label"}:
                    continue
                if old_flat.get(key) != new_flat.get(key):
                    changed.append({"field": key, "before": old_flat.get(key), "after": new_flat.get(key)})
            prev_cost = (prev.get("prospective_cost_schedule") or {}).get("total_cost")
            curr_cost = (curr.get("prospective_cost_schedule") or {}).get("total_cost")
            cost_delta = round(curr_cost - prev_cost, 2) if (prev_cost is not None and curr_cost is not None) else None
            diffs.append({
                "from_version": prev["version_id"],
                "to_version": curr["version_id"],
                "from_verdict": prev["verdict"],
                "to_verdict": curr["verdict"],
                "cost_delta": cost_delta,
                "resolved_violations": [
                    v for v in (prev["domain_violations"] + prev["exclusion_violations"] + prev["resource_issues"] + prev["control_issues"])
                    if v not in (curr["domain_violations"] + curr["exclusion_violations"] + curr["resource_issues"] + curr["control_issues"])
                ],
                "changed_fields": changed[:40],
            })
            last_changed = changed[:40]

        progression = " -> ".join(f"{p['version_id']}({p['verdict']})" for p in evaluated_plans)
        summary = {
            "status": "compared",
            "versions_evaluated": len(evaluated_plans),
            "recommended_version_id": recommended_id,
            "revision_progression": progression,
            "base_version": evaluated_plans[-2]["version_id"],
            "compared_version": evaluated_plans[-1]["version_id"],
            "changed_fields": last_changed,
        }
        return diffs, summary

    @staticmethod
    def _finalize_budget(
        case: dict[str, Any],
        budget_base: dict[str, Any],
        contract_cfg: dict[str, Any],
        evaluated_plans: list[dict[str, Any]],
        recommended_id: str | None,
    ) -> dict[str, Any]:
        budget = dict(budget_base)
        _, lim_raw = locate_field(case, ("budget_limit", "budget", "max_cost", "cost_limit"))
        if isinstance(lim_raw, dict):
            lim_raw = lim_raw.get("budget_limit") or lim_raw.get("amount") or lim_raw.get("total")
        limit = to_decimal(lim_raw)
        if limit is None and contract_cfg:
            limit = pick_decimal(contract_cfg, ("budget_limit", "max_cost"))

        _, win_raw = locate_field(case, ("time_window_h", "schedule_limit_hours", "time_window", "deadline_h"))
        window = to_decimal(win_raw)
        if window is None and contract_cfg:
            window = pick_decimal(contract_cfg, ("schedule_limit_hours", "time_window_h"))

        selected_plan = next((p for p in evaluated_plans if p["version_id"] == recommended_id), None)
        if selected_plan is None and evaluated_plans:
            selected_plan = evaluated_plans[-1]

        prosp = selected_plan.get("prospective_cost_schedule") if selected_plan else None
        if prosp and prosp.get("total_cost") is not None:
            budget["prospective_contract_cost"] = prosp["total_cost"]
            budget["prospective_contract_formula"] = prosp["formula"]
            budget["prospective_hours"] = prosp["total_hours"]
            budget["booking_windows_needed"] = prosp["booking_windows_needed"]
            budget["max_booking_windows"] = prosp["max_booking_windows"]
            budget["total_cost"] = prosp["total_cost"]
            budget["planned_hours"] = prosp["total_hours"]
            if not budget.get("currency") and contract_cfg.get("currency"):
                budget["currency"] = str(contract_cfg["currency"])
        else:
            budget["planned_hours"] = budget.get("total_hours")

        budget["limit"] = dec_float(limit, _Q2)
        budget["time_window_h"] = dec_float(window, _Q2)
        tc = to_decimal(budget.get("total_cost"))
        ph = to_decimal(budget.get("planned_hours"))
        if limit is not None and tc is not None:
            budget["within_budget"] = tc <= limit
            budget["variance"] = dec_float(limit - tc, _Q2)
        else:
            budget["within_budget"] = None
            budget["variance"] = None
        budget["time_conflict"] = bool(window is not None and ph is not None and ph > window)
        return budget

    @staticmethod
    def _build_protocol_steps(
        domains: list[DomainBound],
        resources: list[dict[str, Any]],
        evaluated_plans: list[dict[str, Any]],
        recommended_id: str | None,
        contract_cfg: dict[str, Any],
    ) -> list[dict[str, Any]]:
        param_names = [d.name for d in domains][:5]
        equip_rows = [
            r for r in resources
            if str(r.get("kind", "")).lower() in {"equipment", "instrument", "device", "facility"}
        ]
        equip_names = [r["name"] for r in equip_rows][:4] or ["not_provided_in_case"]
        timed_equip = [(r["name"], r["hours"]) for r in equip_rows if r.get("hours") is not None]

        selected = next((p for p in evaluated_plans if p["version_id"] == recommended_id), None)
        if selected is None and evaluated_plans:
            selected = evaluated_plans[-1]
        selected_vid = selected["version_id"] if selected else None
        prosp_hrs = (selected.get("prospective_cost_schedule") or {}).get("total_hours") if selected else None
        bound_params = (
            ", ".join(f"{k}={v}" for k, v in list((selected.get("parameters") or {}).items())[:5])
            if selected
            else ""
        )

        template: list[tuple[str, str, str, list[str]]] = [
            ("P1", "Reagent & Sample Preparation", "Verify reagent lot numbers, tare consumables, equilibrate stock solutions, and label sample vials.", []),
            ("P2", "Stratified Blocking & Seeded Randomization", "Assign samples and matched controls to execution blocks with a fixed logged RNG seed to counter drift.", ["P1"]),
            ("P3", "Control & Treatment Arm Staging", "Stage negative/blank, positive reference, and bounded treatment levels concurrently without cross-contamination.", ["P2"]),
            ("P4", "Instrument Qualification & Calibration", "Confirm interlocks, zero baseline, run reference calibration standard, and verify range ceilings prior to acquisition.", ["P1"]),
            ("P5", "Primary Assay Acquisition", "Execute measurements under locked parameter setpoints, saving raw instrument traces and timestamps.", ["P3", "P4"]),
            ("P6", "Readout QC, Exclusion Audit & Statistical Hand-off", "Apply pre-registered acceptance thresholds, archive raw outputs plus exclusion log, and hand off to statistical review.", ["P5"]),
        ]

        steps: list[dict[str, Any]] = []
        for sid, title, desc, deps in template:
            dur: float | None = None
            dur_src = "not_provided"
            if sid == "P5":
                if prosp_hrs is not None:
                    dur = prosp_hrs
                    dur_src = f"prospective_resource_contract({selected_vid})"
                elif timed_equip:
                    dur = timed_equip[0][1]
                    dur_src = f"resources[{timed_equip[0][0]}].hours"
            action = desc
            if sid in {"P3", "P5"} and bound_params:
                action = f"{desc} Locked setpoints ({selected_vid}): {bound_params}."
            entry: dict[str, Any] = {
                "id": sid,
                "name": title,
                "action": action,
                "depends_on": deps,
                "parallel_eligible": sid == "P4",
                "equipment": equip_names,
                "parameters": param_names if sid in {"P3", "P5"} else [],
                "duration_h": dur,
                "duration_source": dur_src,
                "output_artifact": f"logged_record_{sid.lower()}",
            }
            if selected_vid is not None and sid in {"P3", "P5"}:
                entry["plan_version"] = selected_vid
            steps.append(entry)
        return steps
