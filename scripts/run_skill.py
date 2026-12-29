#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Thin CLI entrypoint for DoE Experimental Protocol Optimization Studio."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
PKG_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from doe_protocol_studio.arrive_consort_auditor import ArriveConsortAuditor  # noqa: E402
from doe_protocol_studio.constraint_arithmetic import ConstraintArithmeticEngine  # noqa: E402
from doe_protocol_studio.contract_compiler import ContractCompiler  # noqa: E402
from doe_protocol_studio.selftest_runner import StudioSelftestSuite  # noqa: E402
from doe_protocol_studio.source_ingestor import ProtocolSourceIngestor, write_protocol_brief  # noqa: E402

MAX_STDOUT_BYTES = 2048
SUBCOMMANDS = frozenset({"intake", "audit", "finalize", "oneshot"})


def emit_compact_stdout(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    raw = text.encode("utf-8")
    if len(raw) > MAX_STDOUT_BYTES:
        trimmed = {
            "ok": payload.get("ok"),
            "mode": payload.get("mode"),
            "case_id": payload.get("case_id"),
            "status": payload.get("status"),
            "result_bytes": payload.get("result_bytes"),
            "audit_passed": payload.get("audit_passed"),
            "note": "stdout_capped_2KB",
        }
        text = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write(text + "\n")


def load_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError):
        return None


def resolve_input_target(input_arg: str | None, case_arg: str | None) -> Path:
    if case_arg:
        return Path(case_arg)
    if input_arg:
        return Path(input_arg)
    return Path("/input")


def execute_intake(input_target: Path, work_dir: Path) -> tuple[int, dict[str, Any]]:
    ingestor = ProtocolSourceIngestor()
    engine = ConstraintArithmeticEngine()
    bundle = ingestor.ingest(input_target)
    feas = engine.evaluate(bundle)
    facts_p, brief_p = write_protocol_brief(bundle, feas.to_dict(), work_dir)
    return 0, {
        "ok": True,
        "mode": "intake",
        "case_id": bundle.case_id,
        "input_state": bundle.input_state,
        "documents": len(bundle.documents),
        "domains": len(bundle.parameter_domains),
        "versions": len(feas.versions),
        "selected_version": feas.selected_version,
        "all_infeasible": feas.all_candidates_infeasible,
        "facts_file": facts_p.name,
        "brief_file": brief_p.name,
    }


def execute_audit(input_target: Path, result_path: Path) -> tuple[int, dict[str, Any]]:
    ingestor = ProtocolSourceIngestor()
    engine = ConstraintArithmeticEngine()
    auditor = ArriveConsortAuditor()
    bundle = ingestor.ingest(input_target)
    feas = engine.evaluate(bundle)
    existing = load_json_if_exists(result_path)
    if existing is None:
        return 0, {
            "ok": False,
            "mode": "audit",
            "case_id": bundle.case_id,
            "audit_passed": False,
            "error": f"result_json_unreadable:{result_path.name}",
        }
    report = auditor.audit(
        existing,
        bundle,
        feas,
        output_dir=result_path.parent,
        check_size=True,
    )
    return 0, {
        "ok": report.passed,
        "mode": "audit",
        "case_id": bundle.case_id,
        "audit_passed": report.passed,
        "hard_failures": report.hard_failures[:5],
        "honesty_violations": [h["code"] for h in report.honesty_violations[:5]],
        "result_bytes": result_path.stat().st_size if result_path.is_file() else 0,
    }


def execute_pipeline(
    mode: str,
    input_target: Path,
    work_dir: Path,
    output_target: Path,
    preserve_existing: bool,
) -> tuple[int, dict[str, Any]]:
    ingestor = ProtocolSourceIngestor()
    engine = ConstraintArithmeticEngine()
    compiler = ContractCompiler()

    bundle = ingestor.ingest(input_target)
    feas = engine.evaluate(bundle)
    write_protocol_brief(bundle, feas.to_dict(), work_dir)

    result_file = output_target if output_target.suffix.lower() == ".json" else (output_target / "result.json")
    existing = load_json_if_exists(result_file) if preserve_existing else None
    outcome = compiler.finalize_and_write(bundle, feas, output_target, existing_result=existing)
    return 0, {
        "ok": True,
        "mode": mode,
        "case_id": bundle.case_id,
        "status": outcome.status,
        "selected_version": feas.selected_version,
        "audit_passed": outcome.audit_passed,
        "result_bytes": outcome.result_bytes,
        "compaction_stage": outcome.compaction_stage,
        "artifacts": list(outcome.artifacts_written),
        "hard_failures": outcome.audit_report.hard_failures[:4],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DoE Experimental Protocol Optimization CLI")
    parser.add_argument("command", nargs="?", choices=sorted(SUBCOMMANDS), help="Optional subcommand")
    parser.add_argument("--selftest", action="store_true", help="Run adversarial offline self-test suite")
    parser.add_argument("--input", dest="input_dir", default=None, help="Input directory or case JSON path")
    parser.add_argument("--case", dest="case_path", default=None, help="Case JSON path (alias for --input)")
    parser.add_argument("--work", dest="work_dir", default=None, help="Working directory for brief & facts")
    parser.add_argument("--output", "--out", dest="output_target", default=None, help="Output directory or result.json")
    parser.add_argument("--result", dest="result_path", default=None, help="Result JSON path for audit mode")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.selftest:
        report = StudioSelftestSuite(PKG_ROOT).run_all()
        emit_compact_stdout(report)
        return 0 if report.get("selftest_ok") else 1

    input_target = resolve_input_target(args.input_dir, args.case_path)
    out_target = Path(args.output_target) if args.output_target else Path("/app/output")
    work_dir = Path(args.work_dir) if args.work_dir else (
        (out_target.parent if out_target.suffix.lower() == ".json" else out_target) / "_work"
    )

    cmd = args.command or "oneshot"
    if cmd == "intake":
        rc, summary = execute_intake(input_target, work_dir)
    elif cmd == "audit":
        res_p = Path(args.result_path) if args.result_path else (
            out_target if out_target.suffix.lower() == ".json" else (out_target / "result.json")
        )
        rc, summary = execute_audit(input_target, res_p)
    elif cmd == "finalize":
        rc, summary = execute_pipeline("finalize", input_target, work_dir, out_target, preserve_existing=True)
    else:
        rc, summary = execute_pipeline("oneshot", input_target, work_dir, out_target, preserve_existing=False)

    emit_compact_stdout(summary)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
