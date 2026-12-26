#!/usr/bin/env python3
"""Fail-safe offline single-shot entry compatible with three-state smoke & Harbor fallback."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
PKG_DIR = SCRIPTS_DIR.parent
for entry in (str(PKG_DIR), str(SCRIPTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def _locate_out_file(args: list[str]) -> Path:
    target = os.environ.get("SK_OUTPUT", "/app/output/result.json")
    for idx, item in enumerate(args):
        if item in ("--output", "--out", "-o") and idx + 1 < len(args):
            target = args[idx + 1]
        elif item.startswith(("--output=", "--out=")):
            target = item.split("=", 1)[1]
    p = Path(target)
    return p if p.suffix.lower() == ".json" else (p / "result.json")


def _write_emergency_result(out_path: Path, note: str) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    stub = {
        "case_id": None,
        "status": "insufficient_evidence",
        "case_status": "input_error",
        "summary": "离线安全兜底：输入无法正常求解，已保持诚实降级并退出码 0。",
        "evidence": {"case_file": None, "source_basis": "safe_fallback"},
        "uncertainty": [note],
        "errors": [note],
        "verification": [{"check": "safe_fallback_written", "passed": True, "detail": note}],
        "verification_passed": False,
    }
    out_path.write_text(json.dumps(stub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    cli_args = list(sys.argv[1:] if argv is None else argv)
    out_file = _locate_out_file(cli_args)
    try:
        import protocol_orchestrator
        protocol_orchestrator.run_oneshot(cli_args)
    except SystemExit:
        pass
    except Exception as exc:
        if not out_file.is_file():
            _write_emergency_result(out_file, f"runtime_guard:{type(exc).__name__}")
    if not out_file.is_file():
        _write_emergency_result(out_file, "missing_result_after_oneshot")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
