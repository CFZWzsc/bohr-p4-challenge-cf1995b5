#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Thin OpenClaw-agnostic CLI entrypoint for DoE Experimental Protocol Optimization Studio (D0007)."""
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
from doe_protocol_studio.contract_compiler import ContractCompiler, MAX_RESULT_BYTES  # noqa: E402
from doe_protocol_studio.selftest_runner import StudioSelftestSuite  # noqa: E402
from doe_protocol_studio.source_ingestor import ProtocolSourceIngestor, write_protocol_brief  # noqa: E402
from doe_protocol_studio.split_turn_bridge import (  # noqa: E402
    TERMINAL_STATUS,
    load_turn3_synthesis,
    merge_turn3_into_result_file,
    sanitize_no_host_paths,
    verify_numeric_and_quote_refs,
    write_split_turn_chunks,
)

MAX_STDOUT_BYTES = 2048
SUBCOMMANDS = frozenset({"extract", "intake", "audit", "finalize", "oneshot"})


def emit_compact_stdout(payload: dict[str, Any]) -> None:
    safe_payload = sanitize_no_host_paths(payload)
    text = json.dumps(safe_payload, ensure_ascii=False, separators=(",", ":"))
    raw = text.encode("utf-8")
    if len(raw) > MAX_STDOUT_BYTES:
        trimmed = {
            "ok": safe_payload.get("ok"),
            "mode": safe_payload.get("mode"),
            "case_id": safe_payload.get("case_id"),
            "status": safe_payload.get("status"),
            "signal": safe_payload.get("signal"),
            "result_bytes": safe_payload.get("result_bytes"),
            "audit_passed": safe_payload.get("audit_passed"),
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


def execute_extract(
    input_target: Path,
    work_dir: Path,
    output_target: Path,
) -> tuple[int, dict[str, Any]]:
    """Turn-1 extraction: writes <= 6 KB chunks AND immediately emits valid terminal result.json + companion files."""
    ingestor = ProtocolSourceIngestor()
    engine = ConstraintArithmeticEngine()
    compiler = ContractCompiler()

    bundle = ingestor.ingest(input_target)
    feas = engine.evaluate(bundle)
    feas_dict = feas.to_dict()
    write_protocol_brief(bundle, feas_dict, work_dir)
    write_split_turn_chunks(bundle, feas_dict, work_dir)

    outcome = compiler.finalize_and_write(bundle, feas, output_target, existing_result=None)
    vsum = verify_numeric_and_quote_refs(None, None, bundle, feas_dict)
    final_bytes, final_status, _ = merge_turn3_into_result_file(
        outcome.result_path,
        None,
        None,
        vsum,
        max_result_bytes=MAX_RESULT_BYTES,
        terminal_status=TERMINAL_STATUS,
    )
    out_dir = outcome.result_path.parent
    missing_keys: list[str] = []
    res_ok = False
    try:
        res_obj = json.loads(outcome.result_path.read_text(encoding="utf-8"))
        if isinstance(res_obj, dict):
            missing_keys = [k for k in bundle.output_contract_keys if k not in res_obj]
            res_ok = (
                100 <= final_bytes <= 20_500
                and str(res_obj.get("status") or "").lower() in {"answered", "completed", "success"}
                and not missing_keys
            )
    except (OSError, ValueError):
        res_ok = False
    all_art_exist = all((out_dir / a).is_file() for a in outcome.artifacts_written)
    deliverables_verified = bool(res_ok and all_art_exist)

    def _is_sha64(val: Any) -> bool:
        s = str(val or "").strip().lower()
        return len(s) == 64 and all(ch in "0123456789abcdef" for ch in s)

    src_shas: list[bool] = []
    if bundle.input_state == "ok":
        src_shas.append(_is_sha64(bundle.case_sha256))
    for doc in bundle.documents:
        d_sha = getattr(doc, "sha256", None)
        if d_sha is not None:
            src_shas.append(_is_sha64(d_sha))
    all_sha_ok = bool(all(src_shas)) if src_shas else False

    return 0, {
        "ok": True,
        "signal": "DONE_STOP_NOW",
        "mode": "extract",
        "case_id": bundle.case_id,
        "status": final_status,
        "deliverables_verified": deliverables_verified,
        "missing_contract_keys": missing_keys,
        "all_sources_sha256_64hex": all_sha_ok,
        "input_state": bundle.input_state,
        "documents": len(bundle.documents),
        "domains": len(bundle.parameter_domains),
        "versions": len(feas.versions),
        "selected_version": feas.selected_version,
        "all_infeasible": feas.all_candidates_infeasible,
        "budget_limit": bundle.constraints.get("budget_limit"),
        "time_window_h": bundle.constraints.get("time_window_h"),
        "result_bytes": final_bytes,
        "audit_passed": outcome.audit_passed,
        "artifacts": list(outcome.artifacts_written),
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


def execute_finalize(
    input_target: Path,
    work_dir: Path,
    output_target: Path,
    preserve_existing: bool = True,
    autofix: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Non-blocking finalize with lossless --autofix fallback if /app/work/* is missing or invalid."""
    ingestor = ProtocolSourceIngestor()
    engine = ConstraintArithmeticEngine()
    compiler = ContractCompiler()

    bundle = ingestor.ingest(input_target)
    feas = engine.evaluate(bundle)
    feas_dict = feas.to_dict()
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        write_protocol_brief(bundle, feas_dict, work_dir)
    except OSError:
        pass

    result_file = output_target if output_target.suffix.lower() == ".json" else (output_target / "result.json")
    existing = load_json_if_exists(result_file) if preserve_existing else None
    outcome = compiler.finalize_and_write(bundle, feas, output_target, existing_result=existing)

    synth, prose_md, load_notes = load_turn3_synthesis(work_dir)
    verify_sum = verify_numeric_and_quote_refs(synth, prose_md, bundle, feas_dict)
    final_bytes, final_status, merge_notes = merge_turn3_into_result_file(
        outcome.result_path,
        synth,
        prose_md,
        verify_sum,
        max_result_bytes=MAX_RESULT_BYTES,
        terminal_status=TERMINAL_STATUS,
    )

    return 0, {
        "ok": True,
        "signal": "DONE_STOP_NOW",
        "mode": "finalize",
        "autofix": bool(autofix),
        "case_id": bundle.case_id,
        "status": final_status,
        "selected_version": feas.selected_version,
        "audit_passed": outcome.audit_passed,
        "result_bytes": final_bytes,
        "compaction_stage": outcome.compaction_stage,
        "turn3a_present": verify_sum.get("turn3a_present", False),
        "turn3b_present": verify_sum.get("turn3b_present", False),
        "numeric_matched": verify_sum.get("numeric_matched", 0),
        "quotes_matched": verify_sum.get("quotes_matched", 0),
        "artifacts": list(outcome.artifacts_written),
        "notes": (load_notes + merge_notes)[:4],
    }


def execute_oneshot(input_target: Path, work_dir: Path, output_target: Path) -> tuple[int, dict[str, Any]]:
    return execute_finalize(input_target, work_dir, output_target, preserve_existing=False, autofix=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DoE Experimental Protocol Optimization CLI")
    parser.add_argument("command", nargs="?", choices=sorted(SUBCOMMANDS), help="Optional subcommand")
    parser.add_argument("--selftest", action="store_true", help="Run adversarial offline self-test suite")
    parser.add_argument("--autofix", action="store_true", help="Enable lossless fallback when work files are absent")
    parser.add_argument("--input", dest="input_dir", default=None, help="Input directory or case JSON path")
    parser.add_argument("--case", dest="case_path", default=None, help="Case JSON path (alias for --input)")
    parser.add_argument("--work", dest="work_dir", default=None, help="Working directory for optexp_v4_* chunks")
    parser.add_argument("--output", "--out", dest="output_target", default=None, help="Output directory or result.json")
    parser.add_argument("--result", dest="result_path", default=None, help="Result JSON path for audit mode")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        parser = build_parser()
        args = parser.parse_args(argv)

        if args.selftest:
            report = StudioSelftestSuite(PKG_ROOT).run_all()
            emit_compact_stdout(report)
            return 0

        input_target = resolve_input_target(args.input_dir, args.case_path)
        out_target = Path(args.output_target) if args.output_target else Path("/app/output")
        work_dir = Path(args.work_dir) if args.work_dir else (
            (out_target.parent if out_target.suffix.lower() == ".json" else out_target) / "_work"
        )

        cmd = args.command or "extract"
        if cmd in {"extract", "intake"}:
            _, summary = execute_extract(input_target, work_dir, out_target)
        elif cmd == "audit":
            res_p = Path(args.result_path) if args.result_path else (
                out_target if out_target.suffix.lower() == ".json" else (out_target / "result.json")
            )
            _, summary = execute_audit(input_target, res_p)
        elif cmd == "finalize":
            _, summary = execute_finalize(
                input_target, work_dir, out_target, preserve_existing=True, autofix=bool(args.autofix)
            )
        else:
            _, summary = execute_oneshot(input_target, work_dir, out_target)

        emit_compact_stdout(summary)
        return 0
    except Exception as exc:
        emit_compact_stdout({
            "ok": False,
            "signal": "DONE_STOP_NOW",
            "mode": "fallback_error",
            "status": TERMINAL_STATUS,
            "error": type(exc).__name__,
            "detail": str(exc)[:180],
        })
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
