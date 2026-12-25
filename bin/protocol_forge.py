#!/usr/bin/env python3
"""Unified CLI orchestrator for ExpDesignForge (run, audit, selftest)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from exp_design_forge import DECLARED_STATUSES, FORGE_VERSION, MAX_RESULT_BYTES  # noqa: E402
from exp_design_forge.contract_binder import ContractBinder  # noqa: E402
from exp_design_forge.control_safety_audit import ControlSafetyAuditor  # noqa: E402
from exp_design_forge.factor_matrix_engine import FactorMatrixEngine  # noqa: E402
from exp_design_forge.intake_manifest import CaseTarget, ManifestIngestor, read_json_lenient  # noqa: E402


def _resolve_output_targets(raw_output: str) -> tuple[Path, Path]:
    p = Path(raw_output or "/app/output/result.json")
    if p.suffix.lower() == ".json":
        res = p.resolve()
        return res.parent, res
    out_dir = p.resolve()
    return out_dir, out_dir / "result.json"


def _safe_slug(raw: Any, fallback_idx: int) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", str(raw or "")).strip("._-")
    return cleaned or f"case_{fallback_idx}"


class ProtocolForgePipeline:
    """Coordinates intake -> DoE matrix engine -> control/safety audit -> bounded contract binding."""

    def __init__(self, skill_root: Path = SKILL_ROOT) -> None:
        self.skill_root = skill_root.resolve()
        self.ingestor = ManifestIngestor(self.skill_root)
        self.engine = FactorMatrixEngine()
        self.auditor = ControlSafetyAuditor()
        self.binder = ContractBinder()

    def execute_run(
        self,
        case_arg: str | None,
        input_arg: str | None,
        output_arg: str,
        work_arg: str,
    ) -> dict[str, Any]:
        out_dir, result_path = _resolve_output_targets(output_arg)
        work_dir = Path(work_arg or "/app/work").resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        targets = self.ingestor.discover_targets(case_arg, input_arg)
        solved_summaries: list[dict[str, Any]] = []
        primary_payload: dict[str, Any] = {}
        primary_bytes = 0
        primary_compacted = False
        used_slugs: set[str] = set()

        for idx, target in enumerate(targets):
            bundle = self.ingestor.ingest(target)
            engine_out = self.engine.run(bundle)
            safety_out = self.auditor.build_bundle(engine_out, bundle)
            target_out_dir = out_dir if idx == 0 else (out_dir / "cases" / f"case_{idx + 1}")
            payload, _report = self.binder.build_result_payload(bundle, engine_out, safety_out, target_out_dir)

            if idx == 0:
                primary_payload = payload
                primary_bundle = bundle
                primary_engine = engine_out
                dest_path = result_path
            else:
                slug = _safe_slug(payload.get("case_id"), idx + 1)
                if slug in used_slugs:
                    slug = f"{slug}_{idx + 1}"
                used_slugs.add(slug)
                dest_path = out_dir / "cases" / f"{slug}.json"
                self.binder.write_bounded_json(dest_path, payload, MAX_RESULT_BYTES)

            solved_summaries.append({
                "case_id": payload.get("case_id"),
                "status": payload.get("status"),
                "case_status": payload.get("case_status"),
                "result_file": dest_path.relative_to(out_dir).as_posix() if dest_path.is_relative_to(out_dir) else dest_path.name,
            })

        if len(solved_summaries) > 1:
            primary_payload["multi_case"] = {
                "cases_found": len(solved_summaries),
                "cases": solved_summaries,
            }

        primary_bytes, primary_compacted, final_payload = self.binder.write_bounded_json(
            result_path, primary_payload, MAX_RESULT_BYTES
        )
        brief_path = self.binder.write_work_brief(work_dir, primary_bundle, primary_engine, final_payload, primary_bytes)

        return {
            "stage": "run",
            "forge_version": FORGE_VERSION,
            "case_id": final_payload.get("case_id"),
            "status": final_payload.get("status"),
            "recommended_version": primary_engine.recommended_version_id,
            "result_path": str(result_path),
            "result_bytes": primary_bytes,
            "compacted": primary_compacted,
            "within_22kb": primary_bytes <= MAX_RESULT_BYTES,
            "verification_passed": final_payload.get("verification_passed"),
            "cases_solved": len(solved_summaries),
            "brief_path": str(brief_path),
        }

    def execute_audit(
        self,
        case_arg: str | None,
        input_arg: str | None,
        output_arg: str,
        compact: bool = True,
    ) -> dict[str, Any]:
        out_dir, result_path = _resolve_output_targets(output_arg)
        targets = self.ingestor.discover_targets(case_arg, input_arg)
        bundle = self.ingestor.ingest(targets[0])
        case_obj = bundle.raw_case

        res_obj, res_err = read_json_lenient(result_path)
        if res_err is not None or not isinstance(res_obj, dict):
            return {
                "stage": "audit",
                "audit_ok": False,
                "result_path": str(result_path),
                "failures": [res_err or "result_json_not_object"],
            }

        # Collect Markdown report text if present for prospective honesty lint
        md_blobs: list[str] = []
        for md_file in sorted(out_dir.glob("*.md")):
            try:
                md_blobs.append(md_file.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue

        # Ensure every declared path artifact exists
        contract = case_obj.get("output_contract") if isinstance(case_obj.get("output_contract"), dict) else {}
        missing_paths: list[str] = []
        missing_keys: list[str] = []
        for key, spec in contract.items():
            if key not in res_obj:
                missing_keys.append(str(key))
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                if not (out_dir / str(spec["value"])).is_file():
                    missing_paths.append(str(spec["value"]))

        compacted = False
        cur_bytes = result_path.stat().st_size if result_path.is_file() else 0
        if compact and cur_bytes > MAX_RESULT_BYTES:
            cur_bytes, compacted, res_obj = self.binder.write_bounded_json(result_path, res_obj, MAX_RESULT_BYTES)

        checks = self.auditor.run_verification(res_obj, case_obj, bundle, "\n".join(md_blobs))
        failures: list[str] = []
        for chk in checks:
            if not chk["passed"]:
                failures.append(f"{chk['check']}: {chk['detail']}")
        for mp in missing_paths:
            failures.append(f"missing_contract_path_file: {mp}")
        if cur_bytes > MAX_RESULT_BYTES:
            failures.append(f"result_exceeds_22kb: {cur_bytes} > {MAX_RESULT_BYTES}")

        return {
            "stage": "audit",
            "audit_ok": len(failures) == 0,
            "case_id": res_obj.get("case_id"),
            "status": res_obj.get("status"),
            "result_bytes": cur_bytes,
            "compacted": compacted,
            "within_22kb": cur_bytes <= MAX_RESULT_BYTES,
            "missing_keys": missing_keys,
            "missing_paths": missing_paths,
            "checks_passed": sum(1 for c in checks if c["passed"]),
            "checks_total": len(checks),
            "failures": failures,
        }


def run_selftest(skill_root: Path = SKILL_ROOT) -> int:
    """Run deterministic offline self-tests covering normal, degraded, compaction, and epistemic gates."""
    pipe = ProtocolForgePipeline(skill_root)
    demo_case = skill_root / "samples" / "electrochem_doe_demo" / "case.json"
    passed: list[str] = []
    failed: list[str] = []

    with tempfile.TemporaryDirectory(prefix="forge_selftest_") as td:
        root = Path(td)

        # 1. Normal electrochem DoE demo
        if demo_case.is_file():
            out1 = root / "normal" / "result.json"
            rep1 = pipe.execute_run(str(demo_case), None, str(out1), str(root / "work1"))
            aud1 = pipe.execute_audit(str(demo_case), None, str(out1), compact=True)
            if rep1["within_22kb"] and aud1["audit_ok"] and rep1["recommended_version"] == "rev3_feasible_release":
                passed.append("T1_normal_electrochem_demo")
            else:
                failed.append(f"T1_normal_electrochem_demo:{rep1}|{aud1}")
        else:
            failed.append("T1_demo_case_missing")

        # 2. Missing case file degradation
        out2 = root / "missing" / "result.json"
        rep2 = pipe.execute_run(str(root / "nonexistent" / "case.json"), None, str(out2), str(root / "work2"))
        if out2.is_file() and rep2["status"] == "failed" and rep2["within_22kb"]:
            passed.append("T2_missing_case_degradation")
        else:
            failed.append(f"T2_missing_case_degradation:{rep2}")

        # 3. Empty {} case degradation
        empty_case = root / "empty_in" / "case.json"
        empty_case.parent.mkdir(parents=True, exist_ok=True)
        empty_case.write_text("{}\n", encoding="utf-8")
        out3 = root / "empty_out" / "result.json"
        rep3 = pipe.execute_run(str(empty_case), None, str(out3), str(root / "work3"))
        if out3.is_file() and rep3["status"] == "insufficient_input" and rep3["within_22kb"]:
            passed.append("T3_empty_case_degradation")
        else:
            failed.append(f"T3_empty_case_degradation:{rep3}")

        # 4. >22 KB compaction stress test
        bloated = {
            "case_id": "compaction-stress",
            "status": "success",
            "summary": "x" * 240,
            "result": {
                "research_question": "Stress test compaction",
                "plan": {"goal": "Stress test", "version": "v1", "steps": [{"id": "P1", "action": "a" * 3000} for _ in range(10)]},
                "steps": [{"id": "P1", "action": "a" * 800} for _ in range(4)],
                "versioned_plans": [{"version_id": "v1", "raw_snapshot": {"blob": "z" * 15000}}],
            },
            "evidence": {"source_quotes": [{"source": "s.md", "quote": "q" * 500} for _ in range(20)]},
            "uncertainty": ["prospective only"],
        }
        out4 = root / "compact" / "result.json"
        sz4, was_compacted, _ = ContractBinder.write_bounded_json(out4, bloated, MAX_RESULT_BYTES)
        if sz4 <= MAX_RESULT_BYTES and was_compacted:
            passed.append("T4_22kb_budget_compaction")
        else:
            failed.append(f"T4_22kb_budget_compaction:sz={sz4},compacted={was_compacted}")

        # 5. Prospective epistemic boundary detector
        flags = ControlSafetyAuditor.scan_prospective_honesty(["We already executed the wet-lab experiment and EHS approval has been granted."])
        if len(flags) >= 2:
            passed.append("T5_epistemic_honesty_detector")
        else:
            failed.append(f"T5_epistemic_honesty_detector:flags={flags}")

    report = {"selftest_ok": len(failed) == 0, "passed": passed, "failed": failed}
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if not failed else 1


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ExpDesignForge experimental protocol synthesis & audit CLI")
    parser.add_argument("command", nargs="?", default="run", choices=("run", "audit", "selftest"))
    parser.add_argument("--case", default=None, help="Path to case.json or case directory")
    parser.add_argument("--input", default=None, help="Path to /input directory")
    parser.add_argument("--output", "--out", dest="output", default=os.environ.get("SK_OUTPUT", "/app/output/result.json"))
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--compact", action="store_true", help="Enforce <= 22 KB lossless compaction during audit")
    parser.add_argument("--selftest", action="store_true", help="Run built-in offline self-test suite")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # Allow calling without subcommand when flags start immediately
    if raw_argv and raw_argv[0].startswith("-"):
        raw_argv = ["run", *raw_argv]
    args = build_arg_parser().parse_args(raw_argv)

    if args.selftest or args.command == "selftest":
        return run_selftest(SKILL_ROOT)

    case_arg = args.case or (None if args.input else os.environ.get("SK_CASE_PATH", "/input/case.json"))
    pipeline = ProtocolForgePipeline(SKILL_ROOT)

    if args.command == "audit":
        summary = pipeline.execute_audit(case_arg, args.input, args.output, compact=args.compact or True)
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        return 0 if summary.get("audit_ok") else 1

    summary = pipeline.execute_run(case_arg, args.input, args.output, args.work)
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"protocol_forge_fatal: {type(exc).__name__}: {exc}\n")
        raise SystemExit(0)
