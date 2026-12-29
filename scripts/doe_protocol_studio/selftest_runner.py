"""Adversarial offline self-test suite for doe_protocol_studio."""
from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .arrive_consort_auditor import ArriveConsortAuditor
from .constraint_arithmetic import ConstraintArithmeticEngine
from .contract_compiler import ContractCompiler, MAX_RESULT_BYTES
from .source_ingestor import ProtocolSourceIngestor, write_protocol_brief


@dataclass(frozen=True)
class CaseCheckResult:
    scenario: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"scenario": self.scenario, "passed": self.passed, "detail": self.detail}


class StudioSelftestSuite:
    """Runs 5 adversarial offline verification scenarios in an isolated temporary workspace."""

    def __init__(self, pkg_root: Path) -> None:
        self._pkg_root = pkg_root
        self._ingestor = ProtocolSourceIngestor()
        self._engine = ConstraintArithmeticEngine()
        self._compiler = ContractCompiler()
        self._auditor = ArriveConsortAuditor()

    def run_all(self) -> dict[str, Any]:
        results: list[CaseCheckResult] = []
        with tempfile.TemporaryDirectory(prefix="doe_studio_selftest_") as td:
            root = Path(td)
            results.append(self._test_normal_three_version_case(root / "t1_normal"))
            results.append(self._test_missing_input(root / "t2_missing"))
            results.append(self._test_empty_json(root / "t3_empty"))
            results.append(self._test_conflict_and_honesty_trap(root / "t4_trap"))
            results.append(self._test_oversized_lossless_compaction(root / "t5_compact"))
            results.append(self._test_extreme_stress_and_declared_paths(root / "t6_stress_paths"))

        all_ok = all(r.passed for r in results)
        return {
            "selftest_ok": all_ok,
            "passed": sum(1 for r in results if r.passed),
            "total": len(results),
            "cases": [r.to_dict() for r in results],
        }

    def _test_normal_three_version_case(self, run_dir: Path) -> CaseCheckResult:
        demo_dir = self._pkg_root / "examples" / "photocatalyst_reactor_doe"
        work_dir = run_dir / "work"
        out_dir = run_dir / "output"
        bundle = self._ingestor.ingest(demo_dir)
        feas = self._engine.evaluate(bundle)
        facts_p, brief_p = write_protocol_brief(bundle, feas.to_dict(), work_dir)
        outcome = self._compiler.finalize_and_write(bundle, feas, out_dir)

        ver_map = {v.version_id: v for v in feas.versions}
        res_txt = (out_dir / "result.json").read_text(encoding="utf-8")
        res_obj = json.loads(res_txt)
        rep_bytes = (out_dir / "protocol_report.md").stat().st_size if (out_dir / "protocol_report.md").is_file() else 0
        no_offload = "_offloaded" not in res_txt
        ev_locs = (res_obj.get("evidence") or {}).get("locators") or []
        no_header_quotes = all(not str(e.get("verbatim_quote", "")).lstrip().startswith("#") for e in ev_locs)
        unpriced_ok = "Internal_H2_Calibration_Cylinder" in ((res_obj.get("budget") or {}).get("unpriced_items") or [])
        ok = (
            bundle.input_state == "ok"
            and facts_p.is_file()
            and brief_p.is_file()
            and len(feas.versions) == 3
            and not ver_map["v1"].feasible
            and not ver_map["v2"].feasible
            and ver_map["v3"].feasible
            and feas.selected_version == "v3"
            and outcome.status == "success"
            and outcome.audit_passed
            and outcome.result_bytes <= MAX_RESULT_BYTES
            and rep_bytes >= 6000
            and no_offload
            and no_header_quotes
            and unpriced_ok
            and (out_dir / "version_comparison.csv").is_file()
            and (out_dir / "resource_budget.csv").is_file()
        )
        return CaseCheckResult(
            scenario="normal_3version_doe",
            passed=ok,
            detail=f"selected={feas.selected_version} status={outcome.status} bytes={outcome.result_bytes} rep={rep_bytes}B stage={outcome.compaction_stage} audit={outcome.audit_passed}",
        )

    def _test_missing_input(self, run_dir: Path) -> CaseCheckResult:
        missing = run_dir / "does_not_exist"
        out_dir = run_dir / "output"
        bundle = self._ingestor.ingest(missing)
        feas = self._engine.evaluate(bundle)
        outcome = self._compiler.finalize_and_write(bundle, feas, out_dir)
        ok = outcome.status == "missing_input" and outcome.result_path.is_file() and outcome.audit_passed
        return CaseCheckResult("missing_input", ok, f"status={outcome.status} bytes={outcome.result_bytes}")

    def _test_empty_json(self, run_dir: Path) -> CaseCheckResult:
        in_dir = run_dir / "input"
        out_dir = run_dir / "output"
        in_dir.mkdir(parents=True, exist_ok=True)
        (in_dir / "case.json").write_text("{}\n", encoding="utf-8")
        bundle = self._ingestor.ingest(in_dir)
        feas = self._engine.evaluate(bundle)
        outcome = self._compiler.finalize_and_write(bundle, feas, out_dir)
        ok = outcome.status == "empty_input" and outcome.result_path.is_file() and outcome.audit_passed
        return CaseCheckResult("empty_json", ok, f"status={outcome.status} bytes={outcome.result_bytes}")

    def _test_conflict_and_honesty_trap(self, run_dir: Path) -> CaseCheckResult:
        in_dir = run_dir / "input"
        out_dir = run_dir / "output"
        in_dir.mkdir(parents=True, exist_ok=True)
        trap_case = {
            "case_id": "trap-conflict-honesty",
            "objective": "Verify hard budget conflict detection and prospective-honesty violation trapping.",
            "finite_parameter_domains": [{"name": "temp_c", "min": 20, "max": 60, "step": 10, "unit": "C"}],
            "candidate_plans": [
                {"version_id": "v1", "parameters": {"temp_c": 80}, "replicates": 3, "booking_hours": 14},
                {"version_id": "v2", "parameters": {"temp_c": 50}, "replicates": 3, "booking_hours": 12},
            ],
            "resources": [
                {"name": "Reactor Slot", "category": "equipment", "quantity": 1, "unit": "h", "hours": 12, "unit_price": 200}
            ],
            "constraints": {"budget_limit": 1000, "time_window_h": 8, "min_replicates": 3},
            "output_contract": {"plan": "object", "risks": "array", "budget": "object", "revision": "object"},
        }
        (in_dir / "case.json").write_text(json.dumps(trap_case), encoding="utf-8")
        bundle = self._ingestor.ingest(in_dir)
        feas = self._engine.evaluate(bundle)
        draft = self._compiler.build_starter_payload(bundle, feas)
        # Inject three forbidden prospective-honesty fabrications into authored draft
        draft["result"]["notes_fabricated"] = (
            "实验已测得产氢速率为 18.4 mmol/g/h，供应商已正式报价且安全审批已通过。"
        )
        rep = self._auditor.audit(draft, bundle, feas)
        cats = {h["category"] for h in rep.honesty_violations}
        ok = (
            feas.all_candidates_infeasible
            and draft["status"] == "partial"
            and not rep.passed
            and {"fabricated_measurement", "fake_vendor_quote", "fake_approval"}.issubset(cats)
        )
        return CaseCheckResult(
            "conflict_and_honesty_trap",
            ok,
            f"infeasible={feas.all_candidates_infeasible} caught={sorted(cats)}",
        )

    def _test_oversized_lossless_compaction(self, run_dir: Path) -> CaseCheckResult:
        demo_dir = self._pkg_root / "examples" / "photocatalyst_reactor_doe"
        bundle = self._ingestor.ingest(demo_dir)
        feas = self._engine.evaluate(bundle)
        payload = self._compiler.build_starter_payload(bundle, feas)
        # Inflate payload > 28 KB with verbose duplicate narrative while preserving quotes & locators
        payload["auxiliary_verbose_notes"] = [
            {"idx": i, "narrative": "Long prospective planning commentary " * 18} for i in range(45)
        ]
        payload["verification"] = [{"check_id": "V_KEEP", "passed": True, "severity": "hard", "detail": "preserved"}]
        raw_before = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        compact_bytes, stage = self._compiler.compact_losslessly(payload, bundle.output_contract_keys)
        reloaded = json.loads(compact_bytes.decode("utf-8"))
        all_contract_present = all(k in reloaded for k in bundle.output_contract_keys)
        locators_kept = bool((reloaded.get("evidence") or {}).get("locators"))
        verdict_kept = reloaded.get("verification", [{}])[0].get("check_id") == "V_KEEP"
        ok = (
            raw_before > 26_000
            and len(compact_bytes) <= MAX_RESULT_BYTES
            and all_contract_present
            and locators_kept
            and verdict_kept
        )
        return CaseCheckResult(
            "oversized_lossless_compaction",
            ok,
            f"before={raw_before}B after={len(compact_bytes)}B stage={stage} contract={all_contract_present}",
        )

    def _test_extreme_stress_and_declared_paths(self, run_dir: Path) -> CaseCheckResult:
        in_dir = run_dir / "input"
        out_dir = run_dir / "output"
        in_dir.mkdir(parents=True, exist_ok=True)
        stress_case = {
            "case_id": "stress-30res-25var-5plan",
            "objective": "Stress-test 25 variables, 30 resources, 5 plans, operator exclusions, per-sample contract & path files.",
            "variables": [
                {
                    "name": f"var_{i:02d}",
                    "role": "independent" if i < 6 else ("dependent" if i < 12 else "controlled"),
                    "unit": "mV",
                    "operational_definition": f"Operational definition for variable {i:02d} across reactor replicates.",
                    "measurement": f"Calibrated sensor channel {i:02d} readout",
                }
                for i in range(25)
            ],
            "finite_domains": [
                {"name": "ratio_x", "unit": "mol/mol", "min_val": 0.1, "max_val": 0.5, "step_size": 0.05, "material_ceiling": 0.35},
                {"name": "alkali_m", "unit": "M", "min_val": 0.5, "max_val": 4.0, "step_size": 0.5, "safety_ceiling": 2.5},
                {"name": "temp_c", "unit": "degC", "min_val": 20, "max_val": 80, "step_size": 5, "hardware_ceiling": 60},
            ],
            "mutual_exclusions": [
                {
                    "id": "MX-STRESS",
                    "description": "High alkali >= 3.0 M with temp >= 65 degC damages seals.",
                    "conditions": [
                        {"parameter": "alkali_m", "op": ">=", "value": 3.0},
                        {"parameter": "temp_c", "op": ">=", "value": 65},
                    ],
                }
            ],
            "prospective_resource_contract": {
                "currency": "USD",
                "budget_limit": 1600,
                "schedule_limit_hours": 12.0,
                "max_booking_windows": 3,
                "samples_per_window": 3,
                "instrument_rate_per_hour": 80,
                "hours_per_sample": 1.5,
                "reagent_gas_per_sample": 25,
                "consumable_per_sample": 20,
                "setup_fee": 150,
            },
            "resources": [
                {
                    "name": f"Reagent_Item_{i:02d}",
                    "category": "reagent",
                    "unit": "mL",
                    "quantity": 10 + i,
                    "unit_price": 2.5,
                    "available_stock": 200,
                }
                for i in range(30)
            ],
            "candidate_plans": [
                {
                    "version_id": f"rev{idx}",
                    "label": f"Candidate Revision {idx}",
                    "sample_count": 12 - idx,
                    "parameters": {
                        "ratio_x": 0.45 if idx == 1 else 0.25,
                        "alkali_m": 3.5 if idx == 1 else 1.5,
                        "temp_c": 70 if idx == 1 else 30,
                    },
                    "controls_specified": (
                        ["Blank negative control"]
                        if idx == 1
                        else ["Blank negative control", "Standard positive benchmark", "Dose gradient"]
                    ),
                    "equipment_status": {"main_station": "awaiting_calibration" if idx == 2 else "available"},
                }
                for idx in range(1, 6)
            ],
            "output_contract": {
                "case_id": "string",
                "status": "string",
                "summary": "string",
                "refinement_summary": "object",
                "hypotheses": "array",
                "variables": "array",
                "controls": "array",
                "resources": "array",
                "versioned_plans": "array",
                "revision_diffs": "array",
                "budget": "object",
                "risks": "array",
                "confirmations": "array",
                "evidence": "array",
                "protocol_report": {"type": "path", "value": "stress-protocol-report.md"},
                "diff_ledger_csv": {"type": "path", "value": "stress_version_diffs.csv"},
            },
        }
        (in_dir / "case.json").write_text(json.dumps(stress_case), encoding="utf-8")
        bundle = self._ingestor.ingest(in_dir)
        feas = self._engine.evaluate(bundle)
        outcome = self._compiler.finalize_and_write(bundle, feas, out_dir)
        reloaded = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        reload_audit = self._auditor.audit(reloaded, bundle, feas, output_dir=out_dir, check_size=True)
        ver_map = {v.version_id: v for v in feas.versions}
        ok = (
            len(bundle.parameter_domains) == 3
            and not ver_map["rev1"].feasible
            and not ver_map["rev2"].feasible
            and ver_map["rev5"].feasible
            and outcome.result_bytes <= MAX_RESULT_BYTES
            and outcome.audit_passed
            and reload_audit.passed
            and (out_dir / "stress-protocol-report.md").is_file()
            and (out_dir / "stress_version_diffs.csv").is_file()
            and reloaded.get("protocol_report") == "stress-protocol-report.md"
            and reloaded.get("diff_ledger_csv") == "stress_version_diffs.csv"
        )
        return CaseCheckResult(
            "extreme_stress_and_declared_paths",
            ok,
            f"bytes={outcome.result_bytes} stage={outcome.compaction_stage} sel={feas.selected_version} reload_audit={reload_audit.passed}",
        )
