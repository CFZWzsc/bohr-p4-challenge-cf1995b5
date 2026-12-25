#!/usr/bin/env python3
"""Fail-safe Harbor entrypoint delegating to bin/protocol_forge.py with guaranteed exit 0."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from bin import protocol_forge  # noqa: E402
from exp_design_forge import FORGE_VERSION, MAX_RESULT_BYTES  # noqa: E402
from exp_design_forge.contract_binder import ContractBinder  # noqa: E402
from exp_design_forge.intake_manifest import read_json_lenient  # noqa: E402


def _extract_flag(argv: list[str], flags: tuple[str, ...], default: str) -> str:
    for idx, token in enumerate(argv):
        for fl in flags:
            if token == fl and idx + 1 < len(argv):
                return argv[idx + 1]
            if token.startswith(f"{fl}="):
                return token.split("=", 1)[1]
    return default


def _emit_emergency_fallback(result_path: Path, case_path: str, error_msg: str) -> None:
    parsed_case, _ = read_json_lenient(Path(case_path)) if case_path else (None, None)
    case_dict: dict[str, Any] = parsed_case if isinstance(parsed_case, dict) else {}
    contract = case_dict.get("output_contract")
    c_keys: list[str] = (
        [str(k) for k in contract.keys()]
        if isinstance(contract, dict)
        else ([str(k) for k in contract if isinstance(k, str)] if isinstance(contract, list) else [])
    )
    fallback: dict[str, Any] = {
        "case_id": case_dict.get("case_id"),
        "status": "failed",
        "case_status": "input_error",
        "status_reason": error_msg,
        "result": None,
        "evidence": {"case_file": None, "forge_version": FORGE_VERSION, "source_basis": "fallback_guard"},
        "uncertainty": [f"{error_msg}; no scientific protocol content fabricated."],
        "errors": [error_msg],
        "stats": {},
        "contract_notes": ["emergency_safe_wrapper_invoked"],
        "verification": [{"check": "fallback_result_written", "passed": True, "detail": error_msg}],
        "verification_passed": False,
    }
    for key in c_keys:
        fallback.setdefault(key, None)
    try:
        ContractBinder.write_bounded_json(result_path, fallback, MAX_RESULT_BYTES)
    except OSError as exc:
        sys.stderr.write(f"fallback_write_error: {exc}\n")


def main(argv: list[str] | None = None) -> int:
    cli_args = list(sys.argv[1:] if argv is None else argv)
    case_arg = _extract_flag(cli_args, ("--case",), os.environ.get("SK_CASE_PATH", "/input/case.json"))
    out_arg = _extract_flag(cli_args, ("--output", "--out"), os.environ.get("SK_OUTPUT", "/app/output/result.json"))
    out_path = Path(out_arg)
    result_path = out_path.resolve() if out_path.suffix.lower() == ".json" else (out_path.resolve() / "result.json")

    err_note = ""
    try:
        protocol_forge.main(cli_args)
    except SystemExit:
        pass
    except Exception as exc:
        err_note = f"pipeline_exception:{type(exc).__name__}:{exc}"

    loaded, _ = read_json_lenient(result_path) if result_path.is_file() else (None, "missing")
    if isinstance(loaded, dict) and loaded.get("status"):
        return 0

    _emit_emergency_fallback(result_path, case_arg, err_note or "pipeline_produced_no_result_json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"safe_wrapper_fatal: {type(exc).__name__}: {exc}\n")
        raise SystemExit(0)
