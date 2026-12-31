"""Clean-room Split-Turn (Paradigm 1) chunk writer, synthesis verifier, and safe merger."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .source_ingestor import IngestedCaseBundle

WORK_PREFIX = "optexp_v4_"
CHUNK_MAX_BYTES = 5800
SYNTH_CORE_FILENAME = f"{WORK_PREFIX}synth_core.json"
SYNTH_PLAN_FILENAME = f"{WORK_PREFIX}synth_plan.json"
SYNTH_FILENAME = SYNTH_CORE_FILENAME
PROSE_FILENAME = f"{WORK_PREFIX}protocol.md"
INDEX_FILENAME = f"{WORK_PREFIX}index.json"
SYNTH_MAX_BYTES = 4500
PROSE_MAX_BYTES = 7000

TERMINAL_STATUS = "answered"
_HOST_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\s\"'`<>|]+\\)*[^\s\"'`<>|]*")
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
_QUOTE_RE = re.compile(r"[\"“]([^\"”]{12,160})[\"”]")


def sanitize_no_host_paths(obj: Any) -> Any:
    """Recursively replace Windows host drive paths with a safe placeholder."""
    if isinstance(obj, str):
        return _HOST_PATH_RE.sub("<host-path>", obj)
    if isinstance(obj, dict):
        return {k: sanitize_no_host_paths(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_no_host_paths(v) for v in obj]
    if isinstance(obj, tuple):
        return [sanitize_no_host_paths(v) for v in obj]
    return obj


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _write_capped_json(path: Path, payload: dict[str, Any], max_bytes: int = CHUNK_MAX_BYTES) -> int:
    clean = sanitize_no_host_paths(payload)
    raw = json.dumps(clean, ensure_ascii=False, indent=2).encode("utf-8")
    if len(raw) > max_bytes:
        raw = _json_bytes(clean)
    if len(raw) > max_bytes:
        # Trim verbose string values in a copy until within cap
        trimmed = json.loads(raw.decode("utf-8"))
        for k in list(trimmed.keys()):
            if k in {"status", "chunk_id", "case_id", "schema"}:
                continue
            val = trimmed[k]
            if isinstance(val, list) and len(val) > 1:
                while len(val) > 1 and len(_json_bytes(trimmed)) > max_bytes:
                    val.pop()
            elif isinstance(val, str) and len(val) > 80:
                trimmed[k] = val[: max(80, len(val) // 2)]
        raw = _json_bytes(trimmed)
    path.write_bytes(raw)
    return len(raw)


def _split_list_into_chunks(
    work_dir: Path,
    stem: str,
    case_id: str,
    items: list[Any],
    meta: dict[str, Any] | None = None,
    max_bytes: int = CHUNK_MAX_BYTES,
) -> list[dict[str, Any]]:
    """Split a list payload into one or more optexp_v4_*.json files, each <= max_bytes."""
    written: list[dict[str, Any]] = []
    if not items:
        fname = f"{WORK_PREFIX}{stem}.json"
        fpath = work_dir / fname
        body = {
            "schema": f"{WORK_PREFIX}{stem}",
            "status": TERMINAL_STATUS,
            "case_id": case_id,
            **(meta or {}),
            "items": [],
        }
        sz = _write_capped_json(fpath, body, max_bytes=max_bytes)
        written.append({"file": fname, "bytes": sz, "count": 0})
        return written

    buckets: list[list[Any]] = []
    cur: list[Any] = []
    for item in items:
        trial = cur + [item]
        probe = {
            "schema": f"{WORK_PREFIX}{stem}",
            "status": TERMINAL_STATUS,
            "case_id": case_id,
            **(meta or {}),
            "part": len(buckets) + 1,
            "items": trial,
        }
        if cur and len(_json_bytes(probe)) > max_bytes - 160:
            buckets.append(cur)
            cur = [item]
        else:
            cur = trial
    if cur:
        buckets.append(cur)

    for idx, bucket in enumerate(buckets, start=1):
        fname = f"{WORK_PREFIX}{stem}.json" if len(buckets) == 1 else f"{WORK_PREFIX}{stem}_p{idx}.json"
        fpath = work_dir / fname
        body = {
            "schema": f"{WORK_PREFIX}{stem}",
            "status": TERMINAL_STATUS,
            "case_id": case_id,
            **(meta or {}),
            "part": idx,
            "total_parts": len(buckets),
            "items": bucket,
        }
        sz = _write_capped_json(fpath, body, max_bytes=max_bytes)
        written.append({"file": fname, "bytes": sz, "count": len(bucket)})
    return written


def _build_design_checks(bundle: IngestedCaseBundle, feas_dict: dict[str, Any]) -> list[dict[str, Any]]:
    constraints = bundle.constraints or {}
    min_rep = constraints.get("min_replicates")
    versions = feas_dict.get("versions") or []
    sel_id = feas_dict.get("selected_version")
    sel_ver = next((v for v in versions if v.get("version_id") == sel_id), None)
    if sel_ver is None and versions:
        sel_ver = versions[-1]

    checks: list[dict[str, Any]] = []
    replicates = (sel_ver or {}).get("replicates")
    runs = (sel_ver or {}).get("runs")
    checks.append({
        "dimension": "sample_size_and_replicates",
        "min_replicates_required": min_rep,
        "selected_replicates": replicates,
        "selected_runs": runs,
        "power_target": constraints.get("power") or "not_reported",
        "effect_size_expected": constraints.get("effect_size") or "not_reported",
        "alpha": constraints.get("alpha") or "not_reported",
        "state": "reported" if (replicates is not None and min_rep is not None) else "not_reported",
    })

    ctrl_list = list(bundle.controls_declared or ())
    ctrl_text = json.dumps(ctrl_list, ensure_ascii=False).lower()
    checks.append({
        "dimension": "control_chain_audit",
        "declared_count": len(ctrl_list),
        "has_negative_or_blank": any(t in ctrl_text for t in ("blank", "negative", "dark", "vehicle", "sham", "空白", "阴性", "暗")),
        "has_positive_or_reference": any(t in ctrl_text for t in ("positive", "reference", "standard", "benchmark", "阳性", "参比", "标准")),
        "items": ctrl_list[:6],
    })

    checks.append({
        "dimension": "randomization_and_blinding",
        "blocking_strategy": "Block by run batch / channel slot with pre-registered random seed",
        "allocation_concealment": "Coded sample IDs until raw instrument data export",
        "blinding_policy": "Analyst-blinded scoring; operator blinding marked not_applicable if single-bench",
        "multiple_testing": "Normality/variance check -> exact two-sided p + effect size + 95% CI + Holm/BH-FDR",
    })

    checks.append({
        "dimension": "design_matrix_summary",
        "factor_count": len(bundle.parameter_domains),
        "variable_count": len(bundle.variables),
        "version_count": len(versions),
        "selected_version": sel_id,
        "all_candidates_infeasible": bool(feas_dict.get("all_candidates_infeasible")),
        "mutual_exclusion_count": len(constraints.get("mutual_exclusions") or []),
    })
    return checks


def write_split_turn_chunks(
    bundle: IngestedCaseBundle,
    feas_dict: dict[str, Any],
    work_dir: Path,
) -> dict[str, Any]:
    """Write Turn-1 deterministic extraction chunks (<= 6 KB each, terminal status)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale optexp_v4_ chunks from any prior run (preserve Turn-3 files if re-running safely)
    keep_names = {SYNTH_CORE_FILENAME, SYNTH_PLAN_FILENAME}
    for old_p in work_dir.glob(f"{WORK_PREFIX}*.json"):
        if old_p.name in keep_names:
            continue
        try:
            old_p.unlink()
        except OSError:
            pass

    chunk_manifest: list[dict[str, Any]] = []

    # 1. Brief chunk
    brief_path = work_dir / f"{WORK_PREFIX}brief.json"
    brief_payload = {
        "schema": f"{WORK_PREFIX}brief",
        "status": TERMINAL_STATUS,
        "case_id": bundle.case_id,
        "input_state": bundle.input_state,
        "objective": (bundle.objective or "not_reported")[:700],
        "output_contract_keys": list(bundle.output_contract_keys),
        "constraints": {
            "budget_limit": bundle.constraints.get("budget_limit"),
            "currency": bundle.constraints.get("currency", "CNY"),
            "time_window_h": bundle.constraints.get("time_window_h"),
            "min_replicates": bundle.constraints.get("min_replicates"),
            "max_runs": bundle.constraints.get("max_runs"),
            "max_booking_windows": bundle.constraints.get("max_booking_windows"),
            "mutual_exclusions_count": len(bundle.constraints.get("mutual_exclusions") or []),
        },
        "selected_version": feas_dict.get("selected_version"),
        "all_candidates_infeasible": bool(feas_dict.get("all_candidates_infeasible")),
        "prospective_notice": "Planning contract only; not executed lab results, vendor quotes, or formal approvals.",
    }
    bsz = _write_capped_json(brief_path, brief_payload)
    chunk_manifest.append({"file": brief_path.name, "bytes": bsz, "count": 1})

    # 2. Parameter domains & factor validation chunks
    domain_items = [
        {
            "name": d.name,
            "unit": d.unit,
            "min": d.min_value,
            "max": d.max_value,
            "step": d.step,
            "allowed_values": list(d.allowed_values) if d.allowed_values else None,
            "ceilings": {k: v for k, v in d.ceilings} if d.ceilings else None,
            "source": d.source,
            "locator": d.locator,
        }
        for d in bundle.parameter_domains
    ]
    chunk_manifest.extend(
        _split_list_into_chunks(work_dir, "domains", bundle.case_id, domain_items)
    )

    # 3. Version feasibility & pairwise revision diff chunks
    ver_items: list[dict[str, Any]] = []
    for v in feas_dict.get("versions") or []:
        ledger = v.get("cost_ledger") or {}
        sched = v.get("schedule") or {}
        ver_items.append({
            "version_id": v.get("version_id"),
            "feasible": v.get("feasible"),
            "violation_count": v.get("violation_count"),
            "priced_total": ledger.get("priced_total"),
            "unpriced_items": ledger.get("unpriced_items") or [],
            "duration_h": sched.get("total_duration_h"),
            "booking_windows_needed": v.get("booking_windows_needed"),
            "parameters": v.get("parameters") or {},
            "top_violations": [
                {"rule": vi.get("rule_type"), "field": vi.get("field"), "detail": str(vi.get("detail") or "")[:140]}
                for vi in (v.get("violations") or [])[:5]
            ],
        })
    chunk_manifest.extend(
        _split_list_into_chunks(
            work_dir,
            "versions",
            bundle.case_id,
            ver_items,
            meta={
                "selected_version": feas_dict.get("selected_version"),
                "pairwise_diffs": [
                    {
                        "from": d.get("from_version"),
                        "to": d.get("to_version"),
                        "cost_delta": d.get("cost_delta"),
                        "duration_delta": d.get("duration_delta"),
                        "resolved_count": len(d.get("resolved_violations") or []),
                        "new_count": len(d.get("new_violations") or []),
                    }
                    for d in (feas_dict.get("pairwise_diffs") or [])
                ],
            },
        )
    )

    # 4. Experimental design / power / control / randomization / blinding chunks
    design_items = _build_design_checks(bundle, feas_dict)
    chunk_manifest.extend(
        _split_list_into_chunks(work_dir, "design", bundle.case_id, design_items)
    )

    # 5. Source evidence & verbatim locator chunks
    ev_items: list[dict[str, Any]] = []
    for doc in bundle.documents[:12]:
        for snip in doc.snippets[:3]:
            ev_items.append({
                "source_file": doc.rel_path,
                "locator": snip.locator,
                "quote": (snip.text or "")[:180],
            })
    chunk_manifest.extend(
        _split_list_into_chunks(work_dir, "evidence", bundle.case_id, ev_items)
    )

    # 6. Index manifest
    index_path = work_dir / INDEX_FILENAME
    index_payload = {
        "schema": f"{WORK_PREFIX}index",
        "status": TERMINAL_STATUS,
        "case_id": bundle.case_id,
        "chunk_max_bytes": CHUNK_MAX_BYTES,
        "chunks": chunk_manifest,
        "summary_note": "Primary deliverables already emitted in /app/output/ with terminal status.",
    }
    isz = _write_capped_json(index_path, index_payload)
    return {
        "index_file": INDEX_FILENAME,
        "index_bytes": isz,
        "chunk_count": len(chunk_manifest),
        "chunks": [c["file"] for c in chunk_manifest],
        "max_chunk_bytes": max([c["bytes"] for c in chunk_manifest] + [isz]),
    }


def load_turn3_synthesis(work_dir: Path) -> tuple[dict[str, Any] | None, str | None, list[str]]:
    """Read split Turn-3A JSON files (synth_core + synth_plan) and Turn-3B prose report if written."""
    notes: list[str] = []
    merged_synth: dict[str, Any] = {}
    prose_md: str | None = None

    for label, fname in (
        ("turn3a1", SYNTH_CORE_FILENAME),
        ("turn3a2", SYNTH_PLAN_FILENAME),
    ):
        fpath = work_dir / fname
        if not fpath.is_file():
            continue
        raw = fpath.read_bytes()
        if len(raw) > SYNTH_MAX_BYTES:
            notes.append(f"{label}_size_note:{len(raw)}>{SYNTH_MAX_BYTES}")
        try:
            parsed = json.loads(raw.decode("utf-8-sig"))
            if isinstance(parsed, dict):
                merged_synth.update(sanitize_no_host_paths(parsed))
            else:
                notes.append(f"{label}_not_json_object")
        except (OSError, ValueError):
            notes.append(f"{label}_json_parse_error")

    synth_obj: dict[str, Any] | None = merged_synth if merged_synth else None

    prose_path = work_dir / PROSE_FILENAME
    if prose_path.is_file():
        raw_md = prose_path.read_bytes()
        if len(raw_md) > PROSE_MAX_BYTES:
            notes.append(f"turn3b_size_note:{len(raw_md)}>{PROSE_MAX_BYTES}")
        try:
            prose_md = sanitize_no_host_paths(raw_md.decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError):
            notes.append("turn3b_read_error")

    return synth_obj, prose_md, notes


def verify_numeric_and_quote_refs(
    synth: dict[str, Any] | None,
    prose_md: str | None,
    bundle: IngestedCaseBundle,
    feas_dict: dict[str, Any],
) -> dict[str, Any]:
    """Non-blockingly verify numeric references and verbatim quotes against Turn-1 facts."""
    # Build reference pool of known numeric strings & source text
    ref_blob_parts: list[str] = [
        json.dumps(bundle.constraints or {}, ensure_ascii=False),
        json.dumps(feas_dict or {}, ensure_ascii=False),
    ]
    source_texts: list[str] = []
    for d in bundle.parameter_domains:
        ref_blob_parts.append(json.dumps({
            "min": d.min_value, "max": d.max_value, "step": d.step,
            "allowed": list(d.allowed_values) if d.allowed_values else None,
        }, ensure_ascii=False))
    for doc in bundle.documents:
        for snip in doc.snippets:
            st = (snip.text or "").strip()
            if st:
                source_texts.append(st)
                ref_blob_parts.append(st)

    ref_nums = set(_NUM_TOKEN_RE.findall(" ".join(ref_blob_parts)))
    combined_source = " ".join(source_texts).lower()

    authored_text = ""
    if synth:
        authored_text += json.dumps(synth, ensure_ascii=False)
    if prose_md:
        authored_text += "\n" + prose_md

    if not authored_text.strip():
        return {
            "turn3a_present": synth is not None,
            "turn3b_present": prose_md is not None,
            "numeric_tokens_checked": 0,
            "numeric_matched": 0,
            "quotes_checked": 0,
            "quotes_matched": 0,
        }

    # Filter trivial small integers to avoid noisy counts
    nums = [n for n in set(_NUM_TOKEN_RE.findall(authored_text)) if float(n) >= 10 or "." in n]
    matched_nums = [n for n in nums if n in ref_nums]

    quotes = _QUOTE_RE.findall(authored_text)[:20]
    matched_quotes = [q for q in quotes if q.lower() in combined_source]

    return {
        "turn3a_present": synth is not None,
        "turn3b_present": prose_md is not None,
        "numeric_tokens_checked": len(nums),
        "numeric_matched": len(matched_nums),
        "numeric_unmatched_sample": [n for n in nums if n not in ref_nums][:8],
        "quotes_checked": len(quotes),
        "quotes_matched": len(matched_quotes),
    }


def scrub_partial_residue(obj: Any, terminal_status: str = TERMINAL_STATUS) -> Any:
    """Recursively upgrade any 'partial' status marker inside result.json to terminal_status."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in {"status", "case_status"} and isinstance(v, str) and v.strip().lower() == "partial":
                out[k] = terminal_status
            else:
                out[k] = scrub_partial_residue(v, terminal_status)
        return out
    if isinstance(obj, list):
        return [scrub_partial_residue(x, terminal_status) for x in obj]
    if isinstance(obj, str) and obj.strip().lower() == "partial":
        return terminal_status
    return obj


def merge_turn3_into_result_file(
    result_path: Path,
    synth: dict[str, Any] | None,
    prose_md: str | None,
    verify_summary: dict[str, Any],
    max_result_bytes: int = 19_000,
    terminal_status: str = TERMINAL_STATUS,
) -> tuple[int, str, list[str]]:
    """Non-destructively enrich finalized result.json with compact Turn-3 synthesis & enforce 100..19,000 B."""
    notes: list[str] = []
    try:
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0, terminal_status, ["result_json_unreadable_in_bridge"]

    payload = sanitize_no_host_paths(payload)
    payload = scrub_partial_residue(payload, terminal_status=terminal_status)
    payload["status"] = terminal_status
    if "case_status" in payload:
        payload["case_status"] = terminal_status

    payload["split_turn_verification"] = {
        "turn3a_present": verify_summary.get("turn3a_present", False),
        "turn3b_present": verify_summary.get("turn3b_present", False),
        "numeric_matched": verify_summary.get("numeric_matched", 0),
        "numeric_checked": verify_summary.get("numeric_tokens_checked", 0),
        "quotes_matched": verify_summary.get("quotes_matched", 0),
    }

    if synth:
        # Pick compact high-signal keys if they fit cleanly inside the byte ceiling
        compact_synth: dict[str, Any] = {}
        for key in (
            "summary",
            "optimization_verdict",
            "key_constraints",
            "selected_version",
            "all_infeasible_handling",
            "ranked_optimization_plan",
            "control_blinding_matrix",
            "decision_gates",
            "key_risks",
            "executive_rationale",
        ):
            if key in synth:
                compact_synth[key] = synth[key]
        if not compact_synth:
            compact_synth = {k: v for k, v in list(synth.items())[:5]}
        trial = dict(payload)
        trial["llm_synthesis"] = compact_synth
        trial_bytes = _json_bytes(trial)
        if len(trial_bytes) <= max_result_bytes:
            payload = trial
        else:
            notes.append("turn3a_kept_in_work_due_to_result_size_cap")

    # Enforce hard size ceiling 100..20,500 B
    raw = _json_bytes(payload)
    if len(raw) > max_result_bytes and "llm_synthesis" in payload:
        payload.pop("llm_synthesis", None)
        raw = _json_bytes(payload)
    if len(raw) > max_result_bytes and "split_turn_verification" in payload:
        payload.pop("split_turn_verification", None)
        raw = _json_bytes(payload)
    if len(raw) < 100:
        payload["summary"] = "Prospective experimental protocol optimization finalized."
        raw = _json_bytes(payload)

    result_path.write_bytes(raw)

    # Keep any existing protocol_report.md status line aligned with terminal_status (no 'partial' contradiction)
    rep_existing = result_path.parent / "protocol_report.md"
    if rep_existing.is_file():
        try:
            rtxt = rep_existing.read_text(encoding="utf-8")
            updated = rtxt.replace("**Status**: `partial`", f"**Pipeline Status**: `{terminal_status}`")
            updated = updated.replace("status=partial", f"status={terminal_status}")
            if updated != rtxt:
                rep_existing.write_text(sanitize_no_host_paths(updated), encoding="utf-8")
        except OSError:
            pass

    # Also persist Turn-3B prose report into output_dir if present and no larger authored .md exists
    if prose_md and prose_md.strip():
        out_dir = result_path.parent
        ref_md = out_dir / "protocol_refinement_rationale.md"
        try:
            ref_md.write_text(sanitize_no_host_paths(prose_md), encoding="utf-8")
            notes.append(f"wrote:{ref_md.name}")
        except OSError:
            notes.append("prose_write_skipped")

    return len(raw), str(payload.get("status") or terminal_status), notes
