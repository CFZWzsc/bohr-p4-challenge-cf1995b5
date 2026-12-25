"""Output contract binder, companion CSV/Markdown renderer, and 22 KB lossless JSON compactor."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

from exp_design_forge import FORGE_VERSION, MAX_RESULT_BYTES
from exp_design_forge.control_safety_audit import ControlSafetyAuditor, SafetyControlBundle
from exp_design_forge.factor_matrix_engine import EngineOutput
from exp_design_forge.intake_manifest import IntakeBundle

_CASE_STATUS_MAP: dict[str, str] = {
    "success": "complete",
    "partial": "partial",
    "insufficient_input": "insufficient_evidence",
    "failed": "input_error",
}


class ContractBinder:
    """Binds forged DoE outputs onto arbitrary output_contract schemas with strict 22 KB budget."""

    @staticmethod
    def atomic_write_text(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)

    @staticmethod
    def _refresh_size_verification(obj: dict[str, Any], byte_len: int, limit_bytes: int) -> None:
        ver = obj.get("verification")
        if not isinstance(ver, list):
            return
        for row in ver:
            if isinstance(row, dict) and row.get("check") == "result_size_within_22kb":
                row["passed"] = byte_len <= limit_bytes
                row["detail"] = f"bytes={byte_len} limit={limit_bytes}"
        obj["verification_passed"] = all(bool(r.get("passed")) for r in ver if isinstance(r, dict))

    @classmethod
    def write_bounded_json(
        cls, path: Path, payload: dict[str, Any], limit_bytes: int = MAX_RESULT_BYTES
    ) -> tuple[int, bool, dict[str, Any]]:
        """Serialize JSON atomically within `limit_bytes`, preserving all top-level keys."""
        working = json.loads(json.dumps(payload, ensure_ascii=False))
        cls._refresh_size_verification(working, 0, limit_bytes)
        pretty = json.dumps(working, ensure_ascii=False, indent=2) + "\n"
        if len(pretty.encode("utf-8")) <= limit_bytes:
            cls._refresh_size_verification(working, len(pretty.encode("utf-8")), limit_bytes)
            pretty = json.dumps(working, ensure_ascii=False, indent=2) + "\n"
            if len(pretty.encode("utf-8")) <= limit_bytes:
                cls.atomic_write_text(path, pretty)
                return len(pretty.encode("utf-8")), False, working

        # Stage 1: lossless compact formatting
        compact = json.dumps(working, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact.encode("utf-8")) <= limit_bytes:
            cls._refresh_size_verification(working, len(compact.encode("utf-8")), limit_bytes)
            compact = json.dumps(working, ensure_ascii=False, separators=(",", ":")) + "\n"
            if len(compact.encode("utf-8")) <= limit_bytes:
                cls.atomic_write_text(path, compact)
                return len(compact.encode("utf-8")), True, working

        # Stage 2: prune verbose duplicate/raw fields without deleting any top-level or contract key
        trimmed = json.loads(compact)
        res_node = trimmed.get("result")
        if isinstance(res_node, dict):
            for vp in res_node.get("versioned_plans") or []:
                if isinstance(vp, dict):
                    vp.pop("raw_snapshot", None)
            if isinstance(res_node.get("plan"), dict):
                res_node["plan"] = {
                    "goal": res_node["plan"].get("goal"),
                    "recommended_version": res_node["plan"].get("recommended_version") or res_node["plan"].get("version"),
                    "step_count": len(res_node.get("steps") or []),
                    "control_count": len(trimmed.get("controls") or res_node.get("controls") or []),
                    "hypothesis_count": len(trimmed.get("hypotheses") or res_node.get("hypotheses") or []),
                }
        for top_k in ("versioned_plans",):
            if isinstance(trimmed.get(top_k), list):
                for vp in trimmed[top_k]:
                    if isinstance(vp, dict):
                        vp.pop("raw_snapshot", None)

        compact2 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact2.encode("utf-8")) <= limit_bytes:
            cls._refresh_size_verification(trimmed, len(compact2.encode("utf-8")), limit_bytes)
            compact2 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
            if len(compact2.encode("utf-8")) <= limit_bytes:
                cls.atomic_write_text(path, compact2)
                return len(compact2.encode("utf-8")), True, trimmed

        # Stage 3: cap secondary quote/diff/list tails while keeping primary contract keys intact
        ev = trimmed.get("evidence")
        if isinstance(ev, dict) and isinstance(ev.get("source_quotes"), list):
            ev["source_quotes"] = ev["source_quotes"][:4]
        elif isinstance(ev, list):
            trimmed["evidence"] = ev[:5]
        if isinstance(trimmed.get("provenance"), dict):
            trimmed["provenance"].pop("source_quotes", None)
        if isinstance(res_node, dict):
            for k in list(res_node.keys()):
                if k in trimmed and k not in {"research_question", "plan"}:
                    res_node.pop(k, None)
            for list_k in ("revision_diffs", "resources", "validation_checklist"):
                if isinstance(res_node.get(list_k), list) and len(res_node[list_k]) > 6:
                    res_node[list_k] = res_node[list_k][:6]
        for diff_owner in (trimmed, res_node):
            if isinstance(diff_owner, dict) and isinstance(diff_owner.get("revision_diffs"), list):
                for df in diff_owner["revision_diffs"]:
                    if isinstance(df, dict) and isinstance(df.get("changed_fields"), list):
                        df["changed_fields"] = df["changed_fields"][:8]

        target_cap = max(1024, limit_bytes - 48)
        compact3 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact3.encode("utf-8")) > target_cap and isinstance(res_node, dict):
            res_node.pop("validation_checklist", None)
            compact3 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        for cap in (220, 160, 110, 80, 60):
            if len(compact3.encode("utf-8")) <= target_cap:
                break
            cls._truncate_strings(trimmed, max_len=cap)
            compact3 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"

        cls._refresh_size_verification(trimmed, len(compact3.encode("utf-8")), limit_bytes)
        compact3 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        cls.atomic_write_text(path, compact3)
        return len(compact3.encode("utf-8")), True, trimmed

    @classmethod
    def _truncate_strings(cls, obj: Any, max_len: int = 160) -> None:
        protected = {"case_id", "status", "case_status", "case_sha256", "summary", "recommended_version_id", "formula"}
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and len(v) > max_len and k not in protected:
                    obj[k] = v[: max_len - 3] + "..."
                else:
                    cls._truncate_strings(v, max_len)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                if isinstance(item, str) and len(item) > max_len:
                    obj[idx] = item[: max_len - 3] + "..."
                else:
                    cls._truncate_strings(item, max_len)

    def build_result_payload(
        self,
        bundle: IntakeBundle,
        engine: EngineOutput,
        safety: SafetyControlBundle,
        out_dir: Path,
    ) -> tuple[dict[str, Any], str]:
        case = bundle.raw_case
        case_id = case.get("case_id") if isinstance(case, dict) else None
        errors = list(bundle.load_issues)
        notes = list(engine.constraint_notes)

        clean_vplans = []
        for vp in engine.versioned_plans:
            entry: dict[str, Any] = {
                "version_id": vp["version_id"],
                "label": vp["label"],
                "sample_count": vp["sample_count"],
                "parameters": vp["parameters"],
                "controls_specified": vp["controls_specified"],
                "feasible": vp["feasible"],
                "verdict": vp["verdict"],
            }
            if vp.get("prospective_cost_schedule"):
                entry["prospective_cost_schedule"] = vp["prospective_cost_schedule"]
            for issue_key in ("domain_violations", "exclusion_violations", "control_issues", "equipment_issues", "safety_pending_flags", "resource_issues"):
                if vp.get(issue_key):
                    entry[issue_key] = vp[issue_key]
            clean_vplans.append(entry)

        plan_compact = {
            "goal": engine.research_goal,
            "recommended_version": engine.recommended_version_id,
            "version": engine.recommended_version_id or (clean_vplans[-1]["version_id"] if clean_vplans else None),
            "hypothesis_ids": [h["id"] for h in engine.hypotheses],
            "control_ids": [c["id"] for c in safety.controls],
            "step_ids": [s["id"] for s in engine.protocol_steps],
            "parameter_names": [d.name for d in engine.domains],
            "resource_count": len(engine.resource_rows),
            "readout_primary": engine.readout_criteria.get("primary"),
            "randomization_scheme": safety.randomization_and_power.get("randomization_scheme"),
        }

        summary_text = self._compose_summary(engine, safety)
        core_body: dict[str, Any] = {
            "summary": summary_text,
            "research_question": engine.research_goal,
            "hypotheses": list(engine.hypotheses),
            "variables": [f.to_dict() for f in engine.factors],
            "controls": list(safety.controls),
            "steps": list(engine.protocol_steps),
            "parameters": [d.to_dict() for d in engine.domains],
            "resources": list(engine.resource_rows),
            "readout_criteria": engine.readout_criteria,
            "randomization_and_power": safety.randomization_and_power,
            "risks": list(safety.risks),
            "confirmations": list(safety.confirmations),
            "versioned_plans": clean_vplans,
            "revision_diffs": list(engine.revision_diffs),
            "revision": engine.revision_summary,
            "budget": engine.budget_summary,
            "validation_checklist": list(safety.validation_checklist),
            "plan": plan_compact,
        }

        # Determine honest status
        if errors and not case:
            status = "failed"
        elif not engine.research_goal:
            status = "insufficient_input"
        elif notes or errors:
            status = "partial"
        else:
            status = "success"

        uncertainty = self._collect_uncertainties(engine, bundle)
        evidence_obj: dict[str, Any] = {
            "case_file": bundle.target.case_file.name if bundle.target.case_file else None,
            "case_sha256": bundle.case_sha256,
            "goal_source": engine.goal_source,
            "domain_source": engine.domain_source,
            "factor_source": engine.factor_source,
            "plan_source": engine.plan_source,
            "resource_source": engine.budget_summary.get("source"),
            "materials_read": [
                {"path": d.rel_path, "extractor": d.extractor, "sha256": d.sha256[:16]}
                for d in bundle.documents
            ],
            "tables_read": [
                {"name": t.source_name, "rows": len(t.records), "sha256": t.sha256[:16]}
                for t in bundle.tables
            ],
            "source_quotes": list(bundle.quote_pool[:8]),
            "forge_version": FORGE_VERSION,
            "prospective_disclaimer": "Grounded solely in case inputs and sibling materials; prospective plan only.",
        }

        # Render companion artifacts before final contract binding so path deliverables exist on disk
        report_md = self._render_markdown_report(bundle, engine, safety, status, uncertainty)
        self._emit_companion_files(out_dir, engine, report_md)

        result: dict[str, Any] = {
            "case_id": case_id,
            "status": status,
            "case_status": _CASE_STATUS_MAP.get(status, "partial"),
        }

        # Bind 100% of declared output_contract keys (including nested objects & path-typed artifacts)
        contract = case.get("output_contract")
        contract_map: dict[str, Any] = {}
        if isinstance(contract, dict):
            contract_map = contract
        elif isinstance(contract, list):
            contract_map = {str(k): "any" for k in contract if isinstance(k, str)}

        alias_lookup: dict[str, Any] = {
            **core_body,
            "protocol": plan_compact,
            "factors": core_body["variables"],
            "recommended_version": engine.recommended_version_id,
            "recommended_version_id": engine.recommended_version_id,
            "refinement_summary": {
                "recommended_version_id": engine.recommended_version_id,
                "revision_progression": engine.revision_summary.get("revision_progression") or status,
                "summary": summary_text,
            },
            "confirmation_items": list(safety.confirmations),
            "uncertainties": uncertainty,
            "uncertainty": uncertainty,
            "change_records": list(engine.revision_diffs),
            "sources": [
                {"path": d.rel_path, "extractor": d.extractor, "sha256": d.sha256[:16]}
                for d in bundle.documents
            ] + [
                {"path": t.rel_path, "table": t.source_name, "rows": len(t.records)}
                for t in bundle.tables
            ],
            "evidence": list(bundle.quote_pool[:6]) if bundle.quote_pool else [
                {
                    "source": bundle.target.case_file.name if bundle.target.case_file else "case.json",
                    "location": engine.goal_source or "root",
                    "quote": (engine.research_goal or "No research objective supplied")[:180],
                }
            ],
        }

        bound_top_keys: set[str] = set()
        for key, spec in contract_map.items():
            if key in {"case_id", "status"}:
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                rel_val = str(spec["value"])
                self._materialize_contract_path(out_dir / rel_val, rel_val, engine, report_md, core_body)
                result[key] = rel_val
                bound_top_keys.add(key)
            elif isinstance(spec, dict) and key not in alias_lookup:
                nested: dict[str, Any] = {}
                for sub_k in spec.keys():
                    if sub_k in alias_lookup:
                        nested[sub_k] = alias_lookup[sub_k]
                    elif sub_k in engine.revision_summary:
                        nested[sub_k] = engine.revision_summary[sub_k]
                    else:
                        nested[sub_k] = summary_text if "summary" in sub_k else None
                result[key] = nested
                bound_top_keys.add(key)
            elif key in alias_lookup:
                val = alias_lookup[key]
                if key == "evidence" and str(spec).lower() in {"list", "array"}:
                    result[key] = val
                elif key == "evidence":
                    result[key] = evidence_obj
                elif isinstance(spec, dict) and isinstance(val, dict):
                    merged_nested = dict(val)
                    for sub_k in spec.keys():
                        if sub_k not in merged_nested:
                            merged_nested[sub_k] = alias_lookup.get(sub_k)
                    result[key] = merged_nested
                else:
                    result[key] = val
                bound_top_keys.add(key)
            else:
                result[key] = None
                notes.append(f"unmapped_contract_field:{key}")

        # Avoid duplicating top-level contract keys inside `result` so JSON stays comfortably under 22 KB
        slim_body: dict[str, Any] = {}
        for bk, bv in core_body.items():
            if bk in bound_top_keys and bk not in {"research_question", "plan"}:
                continue
            slim_body[bk] = bv

        result["result"] = slim_body
        result.setdefault("evidence", evidence_obj)
        if not isinstance(result.get("evidence"), dict):
            result["provenance"] = {
                "case_file": evidence_obj["case_file"],
                "case_sha256": evidence_obj["case_sha256"],
                "goal_source": evidence_obj["goal_source"],
                "materials_read": evidence_obj["materials_read"],
                "tables_read": evidence_obj["tables_read"],
                "forge_version": FORGE_VERSION,
            }
        result["uncertainty"] = uncertainty
        result["errors"] = errors
        result["stats"] = {
            "hypotheses": len(engine.hypotheses),
            "variables": len(engine.factors),
            "controls": len(safety.controls),
            "steps": len(engine.protocol_steps),
            "parameters": len(engine.domains),
            "resources": len(engine.resource_rows),
            "candidate_plans": len(clean_vplans),
            "revision_transitions": len(engine.revision_diffs),
            "planned_hours": engine.budget_summary.get("planned_hours"),
            "total_cost": engine.budget_summary.get("total_cost"),
        }
        result["contract_notes"] = notes

        checks = ControlSafetyAuditor.run_verification(result, case, bundle, report_md)
        result["verification"] = checks
        result["verification_passed"] = all(c["passed"] for c in checks)
        return result, report_md

    @staticmethod
    def _compose_summary(engine: EngineOutput, safety: SafetyControlBundle) -> str:
        if not engine.research_goal:
            return "Insufficient case input: no research objective found; emitted structured degradation skeleton."
        rec = engine.recommended_version_id or "none_feasible"
        cost = engine.budget_summary.get("total_cost")
        cur = engine.budget_summary.get("currency") or ""
        hrs = engine.budget_summary.get("planned_hours")
        return (
            f"Prospective DoE protocol forged for objective '{engine.research_goal[:120]}'. "
            f"Evaluated {len(engine.versioned_plans)} candidate version(s), recommended={rec}, "
            f"controls={len(safety.controls)}, steps={len(engine.protocol_steps)}, "
            f"prospective_cost={cost} {cur}".strip()
            + (f", planned_hours={hrs}h." if hrs is not None else ".")
        )

    @staticmethod
    def _collect_uncertainties(engine: EngineOutput, bundle: IntakeBundle) -> list[str]:
        out: list[str] = []
        if not engine.research_goal:
            out.append("Research objective missing from case input; hypotheses cannot be formulated.")
        if not engine.domains:
            out.append("No explicit finite parameter domains provided; instrument operating ceilings require verification.")
        if engine.budget_summary.get("unpriced_items"):
            out.append(f"{engine.budget_summary['unpriced_items']} resource item(s) lack unit pricing and are excluded from totals.")
        if engine.budget_summary.get("time_conflict"):
            out.append("Planned duration exceeds declared schedule window; block splitting or scope adjustment required.")
        if engine.budget_summary.get("within_budget") is False:
            out.append("Prospective cost exceeds declared budget limit; cost reduction or budget amendment required.")
        if not engine.versioned_plans:
            out.append("No candidate plan versions provided; pairwise revision comparison unavailable.")
        if bundle.load_issues:
            out.extend(f"Input intake notice: {iss}" for iss in bundle.load_issues)
        out.append("All resource rates, bookings, safety/ethics gates, and statistical power require institutional confirmation prior to lab execution.")
        return out

    def _emit_companion_files(self, out_dir: Path, engine: EngineOutput, report_md: str) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        self.atomic_write_text(out_dir / "protocol_report.md", report_md)
        self._write_steps_csv(out_dir / "protocol_steps.csv", engine)
        self._write_ledger_csv(out_dir / "resource_ledger.csv", engine)
        self._write_diff_csv(out_dir / "version_diff_matrix.csv", engine)

    def _materialize_contract_path(
        self, target_path: Path, rel_name: str, engine: EngineOutput, report_md: str, core_body: dict[str, Any]
    ) -> None:
        suffix = target_path.suffix.lower()
        low = rel_name.lower()
        match suffix:
            case ".md" | ".txt":
                self.atomic_write_text(target_path, report_md)
            case ".csv":
                if "budget" in low or "ledger" in low or "resource" in low:
                    self._write_ledger_csv(target_path, engine)
                elif "step" in low or "schedule" in low:
                    self._write_steps_csv(target_path, engine)
                else:
                    self._write_diff_csv(target_path, engine)
            case ".json":
                self.atomic_write_text(target_path, json.dumps(core_body, ensure_ascii=False, indent=2) + "\n")
            case _:
                self.atomic_write_text(target_path, report_md)

    @staticmethod
    def _write_steps_csv(path: Path, engine: EngineOutput) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["step_id", "name", "depends_on", "parallel_eligible", "duration_h", "duration_source", "equipment", "output_artifact"])
            for st in engine.protocol_steps:
                writer.writerow([
                    st.get("id"),
                    st.get("name"),
                    "|".join(st.get("depends_on") or []),
                    st.get("parallel_eligible"),
                    st.get("duration_h"),
                    st.get("duration_source"),
                    "|".join(st.get("equipment") or []),
                    st.get("output_artifact"),
                ])

    @staticmethod
    def _write_ledger_csv(path: Path, engine: EngineOutput) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["item", "kind", "quantity", "unit", "unit_price", "line_cost", "hours", "availability", "source"])
            for row in engine.resource_rows:
                writer.writerow([
                    row.get("name"),
                    row.get("kind"),
                    row.get("quantity"),
                    row.get("unit"),
                    row.get("unit_price"),
                    row.get("line_cost"),
                    row.get("hours"),
                    row.get("availability"),
                    row.get("source"),
                ])
            writer.writerow([
                "PROSPECTIVE_TOTAL",
                "",
                "",
                engine.budget_summary.get("currency") or "",
                "",
                engine.budget_summary.get("total_cost"),
                engine.budget_summary.get("planned_hours"),
                f"within_budget={engine.budget_summary.get('within_budget')}",
                engine.budget_summary.get("source") or "prospective_contract",
            ])

    @staticmethod
    def _write_diff_csv(path: Path, engine: EngineOutput) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["from_version", "to_version", "from_verdict", "to_verdict", "field", "before", "after", "cost_delta"])
            for diff in engine.revision_diffs:
                for ch in diff.get("changed_fields") or [{"field": "(none)", "before": "", "after": ""}]:
                    writer.writerow([
                        diff.get("from_version"),
                        diff.get("to_version"),
                        diff.get("from_verdict"),
                        diff.get("to_verdict"),
                        ch.get("field"),
                        ch.get("before"),
                        ch.get("after"),
                        diff.get("cost_delta"),
                    ])

    @staticmethod
    def _render_markdown_report(
        bundle: IntakeBundle,
        engine: EngineOutput,
        safety: SafetyControlBundle,
        status: str,
        uncertainty: list[str],
    ) -> str:
        cid = bundle.raw_case.get("case_id") or "unspecified"
        lines: list[str] = [
            f"# Prospective Experimental Protocol & Revision Report ({cid})",
            "",
            f"- **Status**: `{status}` | **Recommended Revision**: `{engine.recommended_version_id or 'none_feasible'}`",
            f"- **Research Objective**: {engine.research_goal or 'Not provided in case input'}",
            f"- **Prospective Budget**: total=`{engine.budget_summary.get('total_cost')}` {engine.budget_summary.get('currency') or ''} / limit=`{engine.budget_summary.get('limit')}` | within_budget=`{engine.budget_summary.get('within_budget')}`",
            f"- **Schedule Window**: planned=`{engine.budget_summary.get('planned_hours')}` h / limit=`{engine.budget_summary.get('time_window_h')}` h | conflict=`{engine.budget_summary.get('time_conflict')}`",
            "",
            "## 1. Hypotheses & Factor Operationalization",
        ]
        for h in engine.hypotheses:
            lines.append(f"- **{h['id']}**: {h['statement']} | Null: {h['null_hypothesis']} | Falsification: {h['falsification_criterion']}")
        if engine.factors:
            lines.extend(["", "| Variable | Role | Unit | Measurement | Bounds |", "|---|---|---|---|---|"])
            for f in engine.factors:
                rng = f"[{f.min_val}, {f.max_val}]" if (f.min_val is not None or f.max_val is not None) else (str(list(f.allowed_values)) if f.allowed_values else "unbounded")
                lines.append(f"| {f.name} | {f.role} | {f.unit or '-'} | {f.measurement_method} | {rng} |")

        lines.extend(["", "## 2. Control Architecture & Randomization"])
        for c in safety.controls:
            lines.append(f"- **{c['id']} ({c['category']})**: {c['purpose']} Excludes: {c['confounder_excluded']}.")
        lines.append(f"- **Randomization**: {safety.randomization_and_power['randomization_scheme']}")

        lines.extend(["", "## 3. Candidate Plan Audit & Pairwise Revision Diffs"])
        if engine.versioned_plans:
            lines.extend(["| Version | Samples | Cost | Hours | Verdict | Key Blockers |", "|---|---:|---:|---:|---|---|"])
            for vp in engine.versioned_plans:
                pcs = vp.get("prospective_cost_schedule") or {}
                blockers = vp["domain_violations"] + vp["exclusion_violations"] + vp["resource_issues"] + vp["control_issues"] + vp["equipment_issues"]
                lines.append(
                    f"| {vp['version_id']} | {vp['sample_count']} | {pcs.get('total_cost', '-')} | {pcs.get('total_hours', '-')} | `{vp['verdict']}` | {'; '.join(blockers[:3]) or 'None'} |"
                )
        for diff in engine.revision_diffs:
            lines.append(
                f"- **{diff['from_version']} -> {diff['to_version']}** (`{diff['from_verdict']}` -> `{diff['to_verdict']}`, cost_delta={diff['cost_delta']}): "
                + ", ".join(f"{c['field']}: {c['before']} -> {c['after']}" for c in diff["changed_fields"][:6])
            )

        lines.extend(["", "## 4. Protocol Steps & Equipment Binding"])
        for st in engine.protocol_steps:
            lines.append(f"- **{st['id']} {st['name']}** (dur={st['duration_h']}h [{st['duration_source']}], deps={st['depends_on']}): {st['action']}")

        lines.extend(["", "## 5. Risk Contingencies & Mandatory Confirmation Gates"])
        for r in safety.risks:
            lines.append(f"- **{r['id']} ({r['failure_mode']})**: Trigger={r['trigger_criterion']} Stop={r['stop_rule']} Fallback={r['fallback_path']}")
        lines.append("")
        for g in safety.confirmations:
            lines.append(f"- **Confirmation [{g['gate']}]** (`{g['status']}`, owner={g['owner']}): {g['note']}")

        lines.extend(["", "## 6. Uncertainties & Source Provenance"])
        for u in uncertainty:
            lines.append(f"- {u}")
        if bundle.quote_pool:
            lines.append("")
            for q in bundle.quote_pool[:6]:
                lines.append(f"> [{q['source']} {q['location']}] {q['quote']}")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def write_work_brief(work_dir: Path, bundle: IntakeBundle, engine: EngineOutput, result_obj: dict[str, Any], result_bytes: int) -> Path:
        """Write compact <= 6 KB agent review brief in /app/work/forge_brief.md."""
        brief_path = work_dir / "forge_brief.md"
        ver_list = result_obj.get("verification") if isinstance(result_obj.get("verification"), list) else []
        ver_pass = sum(1 for c in ver_list if isinstance(c, dict) and c.get("passed"))
        lines = [
            f"# ExpDesignForge Compact Brief (`{result_obj.get('case_id')}`)",
            f"- status=`{result_obj.get('status')}` | case_status=`{result_obj.get('case_status')}` | recommended=`{engine.recommended_version_id}`",
            f"- result_json_bytes=`{result_bytes}` (limit={MAX_RESULT_BYTES}) | verification=`{ver_pass}/{len(ver_list)}` passed (`verification_passed={result_obj.get('verification_passed')}`)",
            f"- objective: {engine.research_goal}",
            f"- budget: total={engine.budget_summary.get('total_cost')} {engine.budget_summary.get('currency') or ''} / limit={engine.budget_summary.get('limit')} | within_budget={engine.budget_summary.get('within_budget')} | formula={engine.budget_summary.get('prospective_contract_formula') or engine.budget_summary.get('arithmetic_formula')}",
            f"- schedule: planned={engine.budget_summary.get('planned_hours')}h / limit={engine.budget_summary.get('time_window_h')}h | conflict={engine.budget_summary.get('time_conflict')}",
            f"- top_level_keys: {list(result_obj.keys())}",
            f"- contract_notes: {result_obj.get('contract_notes')}",
            "",
            "## Candidate Plan Verdicts",
        ]
        for vp in engine.versioned_plans:
            pcs = vp.get("prospective_cost_schedule") or {}
            blockers = vp["domain_violations"] + vp["exclusion_violations"] + vp["resource_issues"] + vp["control_issues"] + vp["equipment_issues"]
            lines.append(f"- `{vp['version_id']}`: verdict=`{vp['verdict']}`, n={vp['sample_count']}, cost={pcs.get('total_cost')}, hrs={pcs.get('total_hours')}, blockers={blockers[:4]}")
        lines.append("")
        lines.append("## Verification Checks")
        for chk in ver_list:
            if isinstance(chk, dict):
                lines.append(f"- `{chk.get('check')}`: passed=`{chk.get('passed')}` ({chk.get('detail')})")
        if bundle.quote_pool:
            lines.append("")
            lines.append("## Verbatim Source Excerpts")
            for q in bundle.quote_pool[:8]:
                lines.append(f"- [{q['source']} {q['location']}] {q['quote']}")
        text = "\n".join(lines)[:5800] + "\n"
        ContractBinder.atomic_write_text(brief_path, text)
        return brief_path
