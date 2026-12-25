"""DoE control-arm auditing, failure-mode contingency synthesis, and prospective honesty linter."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from exp_design_forge import DECLARED_STATUSES, MAX_RESULT_BYTES
from exp_design_forge.factor_matrix_engine import EngineOutput
from exp_design_forge.intake_manifest import IntakeBundle

_FORBIDDEN_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "claimed_completed_physical_run",
        re.compile(
            r"(?:we\s+(?:already\s+)?(?:executed|ran|completed|measured)\s+the\s+(?:wet[- ]?lab|physical)\s+(?:experiment|assay|run)"
            r"|已完成实际开机实验|实测得到最终实验结果)",
            re.I,
        ),
    ),
    (
        "claimed_live_vendor_quote",
        re.compile(
            r"(?:confirmed\s+live\s+(?:vendor|supplier)\s+quote|已获得供应商实时商业报价)",
            re.I,
        ),
    ),
    (
        "claimed_approved_ehs_or_ethics",
        re.compile(
            r"(?:(?:ehs|irb|iacuc|ethics)\s+(?:approval|permit)\s+(?:has\s+been\s+)?(?:granted|approved)"
            r"|已通过(?:ehs|伦理|安全)委员会正式审批)",
            re.I,
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class SafetyControlBundle:
    controls: tuple[dict[str, Any], ...]
    risks: tuple[dict[str, Any], ...]
    confirmations: tuple[dict[str, Any], ...]
    validation_checklist: tuple[str, ...]
    randomization_and_power: dict[str, Any]


class ControlSafetyAuditor:
    """Constructs DoE control matrices, failure-mode playbooks, confirmation gates, and honesty checks."""

    def build_bundle(self, engine: EngineOutput, bundle: IntakeBundle) -> SafetyControlBundle:
        controls = self._design_controls(engine)
        risks = self._design_risks(engine)
        confirmations = self._design_confirmations(engine, bundle)
        checklist = self._design_checklist(engine)
        rand_power = self._design_randomization_power(engine)
        return SafetyControlBundle(
            controls=tuple(controls),
            risks=tuple(risks),
            confirmations=tuple(confirmations),
            validation_checklist=tuple(checklist),
            randomization_and_power=rand_power,
        )

    @staticmethod
    def _design_controls(engine: EngineOutput) -> list[dict[str, Any]]:
        primary_readout = engine.readout_criteria.get("primary") or "primary assay readout"
        selected = next(
            (p for p in engine.versioned_plans if p["version_id"] == engine.recommended_version_id),
            None,
        )
        declared = list(selected.get("controls_specified") or []) if selected else []
        arms: list[dict[str, Any]] = [
            {
                "id": "CTRL-NEG",
                "category": "blank_or_negative",
                "purpose": f"Quantify baseline background, reagent noise, and carry-over in {primary_readout}.",
                "confounder_excluded": "instrument zero-offset, matrix interference, cross-well contamination",
                "case_declared_matches": [c for c in declared if any(t in c.lower() for t in ("blank", "negative", "bare", "empty", "空白", "阴性"))],
            },
            {
                "id": "CTRL-POS",
                "category": "positive_reference",
                "purpose": f"Verify assay sensitivity and dynamic response using a known active reference standard for {primary_readout}.",
                "confounder_excluded": "dead reagent, detector miscalibration, false-negative failure",
                "case_declared_matches": [c for c in declared if any(t in c.lower() for t in ("positive", "benchmark", "standard", "reference", "阳性", "基准"))],
            },
            {
                "id": "CTRL-GRAD",
                "category": "factor_gradient_and_center_replicate",
                "purpose": "Distinguish genuine monotonic or threshold factor response from single-point outliers and batch drift.",
                "confounder_excluded": "non-monotonic noise, run-order temporal drift, single-point artifact",
                "case_declared_matches": [c for c in declared if any(t in c.lower() for t in ("gradient", "center", "duplicate", "replicate", "梯度", "重复", "中心"))],
            },
        ]
        return arms

    @staticmethod
    def _design_risks(engine: EngineOutput) -> list[dict[str, Any]]:
        param_summary = ", ".join(d.name for d in engine.domains[:3]) or "critical parameters"
        return [
            {
                "id": "RSK-01",
                "failure_mode": "contamination_or_carryover",
                "trigger_criterion": "Blank exceeds pre-set baseline or >3x noise floor.",
                "stop_rule": "Halt before next block; quarantine suspect batch.",
                "fallback_path": "Clean wetted path, re-run blank and positive reference.",
                "escalation_owner": "bench_lead",
            },
            {
                "id": "RSK-02",
                "failure_mode": "signal_floor_or_saturation",
                "trigger_criterion": "Readout below LOQ or clipped at detector ceiling.",
                "stop_rule": "Exclude clipped points; do not average saturation.",
                "fallback_path": "Dilute or adjust gain within calibrated window and log change.",
                "escalation_owner": "assay_specialist",
            },
            {
                "id": "RSK-03",
                "failure_mode": "excessive_replicate_variance",
                "trigger_criterion": "Replicate CV exceeds tolerance or positive reference drifts.",
                "stop_rule": "Pause effect claims until variance source is isolated.",
                "fallback_path": f"Audit {param_summary} setpoints, calibration, and add blocked replicates.",
                "escalation_owner": "pi_and_statistician",
            },
            {
                "id": "RSK-04",
                "failure_mode": "sample_shortage_or_booking_overrun",
                "trigger_criterion": "Units or booked hours fall below matrix requirement.",
                "stop_rule": "Never drop controls or silently cut biological replicates.",
                "fallback_path": "Split into balanced blocks across a second approved window.",
                "escalation_owner": "facility_scheduler",
            },
            {
                "id": "RSK-05",
                "failure_mode": "domain_ceiling_or_exclusion_trip",
                "trigger_criterion": f"Setpoint breaches ceiling or mutual exclusion in ({param_summary}).",
                "stop_rule": "Hard-block run; reject out-of-domain revision.",
                "fallback_path": "Clamp to nearest valid step-grid interior point and re-audit.",
                "escalation_owner": "lab_safety_officer",
            },
        ]

    @staticmethod
    def _design_confirmations(engine: EngineOutput, bundle: IntakeBundle) -> list[dict[str, Any]]:
        blob = json.dumps(bundle.raw_case, ensure_ascii=False).lower() + "\n" + bundle.task_brief.lower()
        ethics_hit = any(tok in blob for tok in ("human", "patient", "clinical", "animal", "mice", "irb", "iacuc", "伦理", "动物"))
        hazard_hit = any(tok in blob for tok in ("koh", "acid", "caustic", "high-voltage", "toxic", "flammable", "o2", "pressure", "腐蚀", "高压"))
        return [
            {
                "gate": "ehs_chemical_electrical_safety",
                "status": "requires_institutional_signoff",
                "triggered_by_input": hazard_hit,
                "owner": "EHS / Lab Safety Officer",
                "note": "Prospective plan only; local hazard, PPE, and waste sign-off unconfirmed.",
            },
            {
                "gate": "ethics_irb_iacuc_review",
                "status": "requires_institutional_signoff" if ethics_hit else "not_triggered_verify_locally",
                "triggered_by_input": ethics_hit,
                "owner": "Institutional Ethics Committee",
                "note": "No ethics approval claimed by this prospective plan.",
            },
            {
                "gate": "facility_booking_and_calibration",
                "status": "prospective_contract_only_confirm_live_slot",
                "triggered_by_input": True,
                "owner": "Core Facility Manager",
                "note": "Rates and slots come from prospective contract; live calendar lock needed.",
            },
            {
                "gate": "vendor_pricing_and_lead_time",
                "status": "prospective_contract_only_confirm_quote",
                "triggered_by_input": True,
                "owner": "Lab Procurement",
                "note": "Contract fee sheet only; not a live commercial supplier quotation.",
            },
            {
                "gate": "statistical_power_signoff",
                "status": "requires_biostatistician_confirmation",
                "triggered_by_input": True,
                "owner": "Statistician / PI",
                "note": "Power confirmation requires measured pilot variance and effect size.",
            },
        ]

    @staticmethod
    def _design_checklist(engine: EngineOutput) -> list[str]:
        checks = [
            "Every hypothesis specifies independent factor, dependent readout, null baseline, and falsification threshold.",
            "Control design pairs negative/blank, positive reference, and gradient/replicate arms with explicit confounder mapping.",
            "All recommended parameters stay strictly inside finite min/max, step_size, hardware/safety/material ceilings, and mutual exclusions.",
            "Protocol steps preserve explicit dependencies, equipment bindings, and honest duration provenance (null when absent).",
            "Budget and schedule totals are computed via exact Decimal arithmetic with unpriced items segregated.",
            "Failure modes include quantitative triggers, stop rules, fallbacks, and escalation owners.",
            "Prospective boundaries enforced: zero claims of executed physical runs, live quotes, approved EHS/ethics permits, or future measurements.",
        ]
        if engine.recommended_version_id:
            checks.append(f"Recommended revision '{engine.recommended_version_id}' passed all finite-domain, control, and resource gates.")
        return checks

    @staticmethod
    def _design_randomization_power(engine: EngineOutput) -> dict[str, Any]:
        selected = next(
            (p for p in engine.versioned_plans if p["version_id"] == engine.recommended_version_id),
            None,
        )
        n_units = selected.get("sample_count") if selected else None
        return {
            "randomization_scheme": "Stratified block randomization across booking windows with logged deterministic seed.",
            "blocking_factors": ["execution_window_or_batch", "instrument_channel_or_lot"],
            "planned_experimental_units": n_units,
            "biological_vs_technical_note": "Keep biological/independent sample replicates distinct from repeated technical scans; never pool technical repeats as independent N.",
            "power_analysis_status": "requires_pilot_variance_and_statistician_review",
        }

    @staticmethod
    def scan_prospective_honesty(text_blobs: list[str]) -> list[str]:
        hits: list[str] = []
        combined = "\n".join(text_blobs)
        for label, pattern in _FORBIDDEN_CLAIM_PATTERNS:
            if pattern.search(combined):
                hits.append(label)
        return hits

    @classmethod
    def run_verification(
        cls,
        result_obj: dict[str, Any],
        case_obj: dict[str, Any],
        bundle: IntakeBundle,
        report_text: str = "",
    ) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []

        def record(name: str, passed: bool, detail: str) -> None:
            checks.append({"check": name, "passed": bool(passed), "detail": detail})

        contract = case_obj.get("output_contract")
        if isinstance(contract, list):
            c_keys = [str(k) for k in contract if isinstance(k, str)]
        elif isinstance(contract, dict):
            c_keys = [str(k) for k in contract.keys()]
        else:
            c_keys = []
        missing = [k for k in c_keys if k not in result_obj]
        record("contract_keys_bound", not missing, f"missing={missing}" if missing else f"{len(c_keys)} keys bound")

        expected_cid = case_obj.get("case_id")
        cid_ok = (result_obj.get("case_id") == expected_cid) if expected_cid else True
        record("case_id_preserved", cid_ok, f"case_id={result_obj.get('case_id')}")

        st = result_obj.get("status")
        record("declared_status_valid", st in DECLARED_STATUSES, f"status={st}")

        ev = result_obj.get("evidence")
        record("evidence_traceable", bool(ev), f"evidence_type={type(ev).__name__}")

        unc = result_obj.get("uncertainty")
        record("uncertainty_list_present", isinstance(unc, list), f"count={len(unc) if isinstance(unc, list) else -1}")

        body_size = len(json.dumps(result_obj.get("result"), ensure_ascii=False))
        record("substantive_protocol_body", body_size >= 180 or st in {"failed", "insufficient_input"}, f"body_chars={body_size}")

        # Verify no infeasible candidate plan was marked recommended
        res_body = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
        raw_vp = result_obj.get("versioned_plans") if isinstance(result_obj.get("versioned_plans"), list) else res_body.get("versioned_plans")
        vplans = raw_vp if isinstance(raw_vp, list) else []
        rec_vid = (
            (result_obj.get("refinement_summary") or {}).get("recommended_version_id")
            if isinstance(result_obj.get("refinement_summary"), dict)
            else None
        ) or (
            (res_body.get("revision") or {}).get("recommended_version_id")
            if isinstance(res_body.get("revision"), dict)
            else None
        )
        domain_ok = True
        if rec_vid and vplans:
            matched = next((p for p in vplans if p.get("version_id") == rec_vid), None)
            if matched and (matched.get("domain_violations") or matched.get("exclusion_violations")):
                domain_ok = False
        record("finite_domain_enforced", domain_ok, f"recommended={rec_vid}")

        honesty_hits = cls.scan_prospective_honesty([json.dumps(result_obj, ensure_ascii=False), report_text])
        record("prospective_boundary_clean", not honesty_hits, "clean" if not honesty_hits else f"flags={honesty_hits}")

        raw_bytes = len(json.dumps(result_obj, ensure_ascii=False, indent=2).encode("utf-8"))
        compact_bytes = len(json.dumps(result_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        record(
            "result_size_within_22kb",
            min(raw_bytes, compact_bytes) <= MAX_RESULT_BYTES,
            f"pretty={raw_bytes}B compact={compact_bytes}B limit={MAX_RESULT_BYTES}B",
        )
        return checks
