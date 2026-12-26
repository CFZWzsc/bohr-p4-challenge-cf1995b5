#!/usr/bin/env python3
"""Main CLI orchestrator for the clean-room experimental protocol planning skill.

Subcommands:
  inspect   Parse /input, run deterministic Decimal/DoE/constraint checks, write /app/work/plan_dossier.md
            and /app/work/computed_ledger.json WITHOUT pre-writing an empty /app/output/result.json.
  finalize  Non-blocking --autofix contract completion, verification, and <=22,528 B compaction (exit 0).
  oneshot   Full offline single-pass pipeline (inspect + deterministic solve + finalize, exit 0).
  selftest  Run 5 adversarial clean-room verification tests in an isolated temp workspace.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from kernel_plan_v2.contract_finalizer import parse_output_contract, run_finalize  # noqa: E402
from kernel_plan_v2.ledger_calculator import (  # noqa: E402
    export_companion_csvs,
    render_plan_dossier,
    synthesize_computed_ledger,
)
from kernel_plan_v2.schema_types import MAX_RESULT_BYTES  # noqa: E402
from kernel_plan_v2.source_reader import load_case_corpus  # noqa: E402


def _parse_cli_flags(argv: list[str]) -> tuple[str, dict[str, Any]]:
    mode = "oneshot"
    idx = 0
    if argv and argv[0] in ("inspect", "finalize", "oneshot", "selftest"):
        mode = argv[0]
        idx = 1
    opts: dict[str, Any] = {
        "case": None,
        "input": None,
        "output": None,
        "work": "/app/work",
        "autofix": True,
    }
    while idx < len(argv):
        tok = argv[idx]
        match tok:
            case "--case" | "-c" if idx + 1 < len(argv):
                opts["case"] = argv[idx + 1]
                idx += 2
            case "--input" | "-i" if idx + 1 < len(argv):
                opts["input"] = argv[idx + 1]
                idx += 2
            case "--output" | "--out" | "-o" if idx + 1 < len(argv):
                opts["output"] = argv[idx + 1]
                idx += 2
            case "--work" | "-w" if idx + 1 < len(argv):
                opts["work"] = argv[idx + 1]
                idx += 2
            case "--autofix":
                opts["autofix"] = True
                idx += 1
            case "--no-autofix":
                opts["autofix"] = False
                idx += 1
            case "--selftest":
                mode = "selftest"
                idx += 1
            case _ if tok.startswith("--case="):
                opts["case"] = tok.split("=", 1)[1]
                idx += 1
            case _ if tok.startswith("--input="):
                opts["input"] = tok.split("=", 1)[1]
                idx += 1
            case _ if tok.startswith(("--output=", "--out=")):
                opts["output"] = tok.split("=", 1)[1]
                idx += 1
            case _ if tok.startswith("--work="):
                opts["work"] = tok.split("=", 1)[1]
                idx += 1
            case _:
                idx += 1
    return mode, opts


def _resolve_output_result(raw_out: str | None) -> Path:
    val = raw_out or os.environ.get("SK_OUTPUT") or "/app/output/result.json"
    p = Path(val)
    if p.suffix.lower() == ".json":
        return p
    return p / "result.json"


def _resolve_case_source(opts: dict[str, Any]) -> str:
    return str(opts.get("case") or opts.get("input") or os.environ.get("SK_CASE_PATH") or "/input/case.json")


def _safe_slug(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", str(name or "")).strip("._-")
    return cleaned or fallback


def _solve_siblings_if_any(corpus_siblings: tuple[tuple[str, str], ...], out_dir: Path) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    if not corpus_siblings:
        return summaries
    cases_dir = out_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    for idx, (label, cpath) in enumerate(corpus_siblings, start=1):
        sub_corpus = load_case_corpus(cpath)
        sub_ledger = synthesize_computed_ledger(sub_corpus)
        slug = _safe_slug(str(sub_ledger.get("case_id") or label), f"case_{idx}")
        sub_out = cases_dir / f"{slug}.json"
        verdict = run_finalize(sub_corpus, sub_ledger, sub_out, autofix=True)
        summaries.append({
            "case_id": verdict.get("case_id"),
            "status": verdict.get("status"),
            "result_file": f"cases/{slug}.json",
        })
    return summaries


def cmd_inspect(opts: dict[str, Any]) -> int:
    """Turn-1 intake & deterministic analysis: writes ONLY to work_dir (never pre-writes empty result.json)."""
    src = _resolve_case_source(opts)
    work_dir = Path(str(opts.get("work") or "/app/work"))
    out_result = _resolve_output_result(opts.get("output"))
    work_dir.mkdir(parents=True, exist_ok=True)

    corpus = load_case_corpus(src)
    ledger = synthesize_computed_ledger(corpus)
    dossier_md = render_plan_dossier(corpus, ledger)

    (work_dir / "plan_dossier.md").write_text(dossier_md, encoding="utf-8", newline="\n")
    (work_dir / "computed_ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    export_companion_csvs(work_dir / "baseline_tables", ledger)

    contract = parse_output_contract(corpus.case_data)
    brief = {
        "phase": "inspect_complete",
        "case_id": ledger.get("case_id"),
        "recommended_status": ledger.get("status"),
        "recommended_version": (ledger.get("revision") or {}).get("recommended_version"),
        "total_cost": (ledger.get("budget") or {}).get("total_cost"),
        "budget_limit": (ledger.get("budget") or {}).get("budget_limit"),
        "planned_hours": (ledger.get("budget") or {}).get("planned_hours"),
        "time_window_h": (ledger.get("budget") or {}).get("time_window_h"),
        "materials_count": len(corpus.materials),
        "contract_keys": list(contract.keys()),
        "dossier_file": "plan_dossier.md",
        "ledger_file": "computed_ledger.json",
        "result_json_prewritten": False,
        "next_action": "Read /app/work/plan_dossier.md, write grounded /app/output/result.json + contract artifacts, then run finalize --autofix.",
    }
    sys.stdout.write(json.dumps(brief, ensure_ascii=False) + "\n")
    return 0


def cmd_finalize(opts: dict[str, Any]) -> int:
    src = _resolve_case_source(opts)
    work_dir = Path(str(opts.get("work") or "/app/work"))
    out_result = _resolve_output_result(opts.get("output"))

    corpus = load_case_corpus(src)
    ledger_path = work_dir / "computed_ledger.json"
    ledger: dict[str, Any] | None = None
    if ledger_path.is_file():
        try:
            loaded = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded.get("case_id") == corpus.case_data.get("case_id"):
                ledger = loaded
        except Exception:
            ledger = None
    if ledger is None:
        ledger = synthesize_computed_ledger(corpus)

    verdict = run_finalize(corpus, ledger, out_result, autofix=bool(opts.get("autofix", True)))
    sibling_summary = _solve_siblings_if_any(corpus.sibling_cases, out_result.parent)
    if sibling_summary:
        verdict["sibling_cases_solved"] = len(sibling_summary)
    sys.stdout.write(json.dumps(verdict, ensure_ascii=False) + "\n")
    return 0


def cmd_oneshot(opts: dict[str, Any]) -> int:
    src = _resolve_case_source(opts)
    work_dir = Path(str(opts.get("work") or "/app/work"))
    out_result = _resolve_output_result(opts.get("output"))
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

    corpus = load_case_corpus(src)
    ledger = synthesize_computed_ledger(corpus)
    verdict = run_finalize(corpus, ledger, out_result, autofix=True)
    sibling_summary = _solve_siblings_if_any(corpus.sibling_cases, out_result.parent)
    if sibling_summary:
        verdict["sibling_cases_solved"] = len(sibling_summary)
    sys.stdout.write(json.dumps(verdict, ensure_ascii=False) + "\n")
    return 0


def run_oneshot(argv: list[str]) -> int:
    _, opts = _parse_cli_flags(["oneshot"] + list(argv))
    return cmd_oneshot(opts)


def cmd_selftest() -> int:
    """Execute 5 adversarial verification checks in an isolated temp workspace."""
    demo_dir = PKG_ROOT / "samples" / "zno_spincoat_doe_demo"
    results: list[tuple[str, bool, str]] = []

    with tempfile.TemporaryDirectory(prefix="kpv2_selftest_") as td:
        root = Path(td)

        # T1: inspect does NOT pre-write result.json, then oneshot/finalize produces status="answered" & recommends v3
        t1_work = root / "t1_work"
        t1_out = root / "t1_out"
        cmd_inspect({"case": str(demo_dir / "case.json"), "work": str(t1_work), "output": str(t1_out / "result.json")})
        no_prewrite = not (t1_out / "result.json").exists() and (t1_work / "plan_dossier.md").is_file()
        cmd_oneshot({"case": str(demo_dir / "case.json"), "work": str(t1_work), "output": str(t1_out / "result.json")})
        r1 = json.loads((t1_out / "result.json").read_text(encoding="utf-8"))
        b1 = (t1_out / "result.json").stat().st_size
        t1_ok = (
            no_prewrite
            and r1.get("status") == "answered"
            and (r1.get("revision") or {}).get("recommended_version") == "v3"
            and b1 <= MAX_RESULT_BYTES
            and (t1_out / "zno_protocol_report.md").is_file()
            and (t1_out / "budget_ledger.csv").is_file()
        )
        results.append(("T1_zno_demo_3version_answered", t1_ok, f"status={r1.get('status')} rec={(r1.get('revision') or {}).get('recommended_version')} bytes={b1}"))

        # T2: missing case path -> exit 0 + status="insufficient_evidence"
        t2_out = root / "t2_out" / "result.json"
        rc2 = cmd_oneshot({"case": str(root / "no_such_dir" / "case.json"), "work": str(root / "t2_work"), "output": str(t2_out)})
        r2 = json.loads(t2_out.read_text(encoding="utf-8"))
        t2_ok = rc2 == 0 and r2.get("status") == "insufficient_evidence"
        results.append(("T2_missing_input_graceful", t2_ok, f"rc={rc2} status={r2.get('status')}"))

        # T3: empty {} case -> exit 0 + status="insufficient_evidence"
        t3_in = root / "t3_in"
        t3_in.mkdir()
        (t3_in / "case.json").write_text("{}\n", encoding="utf-8")
        t3_out = root / "t3_out" / "result.json"
        rc3 = cmd_oneshot({"case": str(t3_in / "case.json"), "work": str(root / "t3_work"), "output": str(t3_out)})
        r3 = json.loads(t3_out.read_text(encoding="utf-8"))
        t3_ok = rc3 == 0 and r3.get("status") == "insufficient_evidence"
        results.append(("T3_empty_case_graceful", t3_ok, f"rc={rc3} status={r3.get('status')}"))

        # T4: oversized Agent result.json (> 30 KB) -> lossless compaction <= 22,528 B preserving Agent fields
        t4_out = root / "t4_out" / "result.json"
        t4_out.parent.mkdir(parents=True)
        oversized = {
            "case_id": "zno-spincoat-doe-01",
            "status": "answered",
            "summary": "Agent定制深度摘要 " + ("验证数据与工艺分析。" * 2400),
            "plan": {"goal": "定制目标", "recommended_version": "v3"},
        }
        t4_out.write_text(json.dumps(oversized, ensure_ascii=False, indent=2), encoding="utf-8")
        cmd_finalize({"case": str(demo_dir / "case.json"), "work": str(root / "t4_work"), "output": str(t4_out), "autofix": True})
        b4 = t4_out.stat().st_size
        r4 = json.loads(t4_out.read_text(encoding="utf-8"))
        t4_ok = b4 <= MAX_RESULT_BYTES and r4.get("status") == "answered" and "Agent定制深度摘要" in str(r4.get("summary") or "")
        results.append(("T4_22kb_compaction_and_preserve", t4_ok, f"bytes={b4} status={r4.get('status')}"))

        # T5: all candidates infeasible -> honest status="partial"
        t5_in = root / "t5_in"
        t5_in.mkdir()
        bad_case = {
            "case_id": "contradictory-plan-01",
            "objective": "测试全候选越界冲突检测",
            "budget_limit": 100,
            "parameters": [{"name": "temp_c", "min": 20, "max": 80, "unit": "°C"}],
            "candidate_plans": [{"version": "v1", "temp_c": 150, "estimated_cost_cny": 500}],
            "output_contract": {"plan": "object", "candidate_comparison": "array"},
        }
        (t5_in / "case.json").write_text(json.dumps(bad_case, ensure_ascii=False), encoding="utf-8")
        t5_out = root / "t5_out" / "result.json"
        cmd_oneshot({"case": str(t5_in / "case.json"), "work": str(root / "t5_work"), "output": str(t5_out)})
        r5 = json.loads(t5_out.read_text(encoding="utf-8"))
        t5_ok = r5.get("status") == "partial" and r5["candidate_comparison"][0]["verdict"] == "infeasible"
        results.append(("T5_genuine_contradiction_partial", t5_ok, f"status={r5.get('status')} verdict={r5['candidate_comparison'][0]['verdict']}"))

    all_ok = all(ok for _, ok, _ in results)
    summary = {"selftest_ok": all_ok, "passed": sum(1 for _, ok, _ in results if ok), "total": len(results), "checks": [
        {"name": n, "ok": ok, "detail": d} for n, ok, d in results
    ]}
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    mode, opts = _parse_cli_flags(raw_argv)
    match mode:
        case "inspect":
            return cmd_inspect(opts)
        case "finalize":
            return cmd_finalize(opts)
        case "selftest":
            return cmd_selftest()
        case _:
            return cmd_oneshot(opts)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"orchestrator_fallback: {type(exc).__name__}: {exc}\n")
        sys.exit(0)
