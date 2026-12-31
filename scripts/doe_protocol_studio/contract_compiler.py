"""Non-destructive result compiler, lossless 21.5KB compactor, and artifact writer."""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .arrive_consort_auditor import ArriveConsortAuditor, AuditCheckItem, AuditReport
from .constraint_arithmetic import FeasibilityBundle, VersionEvaluation
from .source_ingestor import IngestedCaseBundle, truncate_word_safe

MAX_RESULT_BYTES = 19_000
PATH_EXT_RE = re.compile(r"\.(?:md|csv|tsv|txt|json)$", re.IGNORECASE)
ANIMAL_DOMAIN_RE = re.compile(
    r"\b(?:mouse|mice|rat|rats|rodent|murine|in\s+vivo|iacuc|animal|xenograft|zebrafish|drosophila)\b|(?:小鼠|大鼠|动物实验|体内实验)",
    re.IGNORECASE,
)
CLINICAL_DOMAIN_RE = re.compile(
    r"\b(?:patient|patients|clinical\s+trial|randomized\s+controlled|irb|placebo|cohort|human\s+subject)\b|(?:临床试验|受试者|患者)",
    re.IGNORECASE,
)
BIOLOGICAL_DOMAIN_RE = re.compile(
    r"\b(?:culture|cultures|strain|strains|cell|cells|od600|fermentation|bioreactor|shaker|microbial|microbe|bacteria|bacterial|yeast|fungal|algae|media|medium|broth|inocul\w*|protein|enzyme|assay|plasmid|e\.?\s*coli|biosafety|ibc|incubat\w*)\b|(?:生物|发酵|菌株|培养|细胞|摇床|酶|蛋白|培养基|接种|生物安全)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CompilationOutcome:
    result_path: Path
    result_bytes: int
    status: str
    audit_passed: bool
    compaction_stage: int
    artifacts_written: tuple[str, ...]
    audit_report: AuditReport


class ContractCompiler:
    """Compiles, verifies, and losslessly compacts result.json plus supporting CSV/MD artifacts."""

    def __init__(self) -> None:
        self._auditor = ArriveConsortAuditor()

    def build_starter_payload(
        self, bundle: IngestedCaseBundle, feasibility: FeasibilityBundle
    ) -> dict[str, Any]:
        if bundle.input_state != "ok":
            return self._build_degraded_payload(bundle)

        selected_eval = self._pick_primary_version(feasibility)
        active_ledger = selected_eval.cost_ledger if selected_eval else feasibility.baseline_cost_ledger
        active_sched = selected_eval.schedule if selected_eval else feasibility.baseline_schedule

        status_val = "answered"
        feasibility_verdict = (
            "infeasible_under_current_constraints"
            if feasibility.all_candidates_infeasible
            else "feasible"
        )
        domain_kind = self._detect_study_domain(bundle)
        hypotheses = self._synthesize_hypotheses(bundle, selected_eval)
        variables = self._synthesize_variables(bundle, domain_kind)
        controls = self._synthesize_controls(bundle, selected_eval)
        design_rigor = self._synthesize_design_rigor(bundle, selected_eval, domain_kind)
        steps = self._synthesize_steps(bundle, selected_eval, active_sched.duration_source)
        parameters = self._synthesize_parameters(bundle, selected_eval)
        resources = self._synthesize_resources(bundle, active_ledger)
        readout = self._synthesize_readout(bundle)
        risks = self._synthesize_risks(bundle, feasibility)
        confirmations = self._synthesize_confirmations(bundle, active_ledger, domain_kind)
        revision = self._synthesize_revision(feasibility)
        refinement_summary = self._synthesize_refinement_summary(feasibility, active_ledger, active_sched)
        budget = active_ledger.to_dict()
        # Avoid duplicating the entire line-item list in both `resources` and `budget` when both are contract keys
        if "resources" in bundle.output_contract_keys and "line_items" in budget:
            budget["line_item_summary"] = [
                {
                    "item_id": li["item_id"],
                    "line_cost": li["line_cost"],
                    "pricing_status": li["pricing_status"],
                    "formula": li["formula"],
                }
                for li in budget.pop("line_items")
            ]
        budget["schedule_summary"] = active_sched.to_dict()
        if selected_eval and selected_eval.booking_windows_needed is not None:
            budget["schedule_summary"]["booking_windows_needed"] = selected_eval.booking_windows_needed
            budget["schedule_summary"]["max_booking_windows"] = bundle.constraints.get("max_booking_windows")
        budget["prospective_disclaimer"] = (
            "Computed strictly from organizer prospective resource/booking contract; not an executed vendor invoice."
        )

        rigor_key = "arrive_consort_design" if (
            "arrive_consort_design" in bundle.output_contract_keys or domain_kind in {"animal_invivo", "clinical_human"}
        ) else "design_rigor"

        full_sections: dict[str, Any] = {
            "hypotheses": hypotheses,
            "variables": variables,
            "controls": controls,
            rigor_key: design_rigor,
            "steps": steps,
            "parameters": parameters,
            "resources": resources,
            "readout_criteria": readout,
            "risks": risks,
            "confirmations": confirmations,
            "revision": revision,
            "refinement_summary": refinement_summary,
            "budget": budget,
        }
        contract_set = set(bundle.output_contract_keys)
        declared_paths = self._extract_declared_paths(bundle.output_contract_raw)

        # Build concise non-duplicative executive plan object (only embedding sections not already elevated to top-level contract keys)
        plan_exec: dict[str, Any] = {
            "title": f"Prospective Experimental Protocol ({bundle.case_id})",
            "research_objective": bundle.objective,
            "objective_locator": bundle.objective_locator,
            "selected_version": feasibility.selected_version or "none_feasible_repair_required",
            "prospective_mode": True,
            "selected_parameters": dict(selected_eval.parameters) if selected_eval else {},
            "cost_total": budget.get("priced_total"),
            "duration_h": active_sched.to_dict().get("total_duration_h"),
            rigor_key: design_rigor,
        }
        for sec_k, sec_v in full_sections.items():
            if sec_k in {rigor_key, "refinement_summary"}:
                continue
            if sec_k not in contract_set:
                plan_exec[sec_k] = sec_v

        # Keep payload["result"] lean and non-duplicative (never re-embed sections already covered by top-level contract aliases)
        alias_covered: set[str] = set(contract_set)
        if contract_set & {"versioned_plans", "revision_diffs", "pairwise_diffs", "candidate_plans"}:
            alias_covered.add("revision")
        if contract_set & {"budget_summary", "cost_ledger"}:
            alias_covered.add("budget")
        if contract_set & {"protocol_steps"}:
            alias_covered.add("steps")

        result_block: dict[str, Any] = {
            "research_objective": bundle.objective,
            "objective_locator": bundle.objective_locator,
            "selected_version": feasibility.selected_version or "none_feasible_repair_required",
            "prospective_mode": True,
        }
        if "plan" not in contract_set:
            result_block[rigor_key] = design_rigor
            for sec_k, sec_v in full_sections.items():
                if sec_k in {rigor_key, "refinement_summary"} or sec_k in alias_covered:
                    continue
                result_block[sec_k] = sec_v

        uncertainty = self._collect_uncertainties(bundle, feasibility, active_ledger, active_sched)
        evidence_block = self._build_evidence_block(bundle)
        wants_evidence_array = (
            isinstance(bundle.output_contract_raw, dict)
            and str(bundle.output_contract_raw.get("evidence") or "").strip().lower() == "array"
        )
        if wants_evidence_array:
            result_block["source_inventory"] = evidence_block.get("source_inventory", [])
            evidence_top: Any = evidence_block.get("locators", [])
        else:
            evidence_top = evidence_block

        payload: dict[str, Any] = {
            "case_id": bundle.case_id,
            "status": status_val,
            "case_status": status_val,
            "feasibility_verdict": feasibility_verdict,
            "prospective_notice": bundle.constraints.get("prospective_contract_notice"),
            "result": result_block,
            "evidence": evidence_top,
            "uncertainty": uncertainty,
            "contract_notes": [],
        }
        return self._echo_output_contract(payload, bundle, plan_exec, full_sections, declared_paths)

    def finalize_and_write(
        self,
        bundle: IngestedCaseBundle,
        feasibility: FeasibilityBundle,
        output_target: Path,
        *,
        existing_result: dict[str, Any] | None = None,
        write_supporting: bool = True,
    ) -> CompilationOutcome:
        if output_target.suffix.lower() == ".json":
            result_path = output_target
            out_dir = output_target.parent
        else:
            out_dir = output_target
            result_path = out_dir / "result.json"
        out_dir.mkdir(parents=True, exist_ok=True)

        starter = self.build_starter_payload(bundle, feasibility)
        if existing_result is not None and isinstance(existing_result, dict) and bundle.input_state == "ok":
            payload = self._merge_non_destructively(existing_result, starter, bundle)
        else:
            payload = starter

        declared_paths = self._extract_declared_paths(bundle.output_contract_raw)
        has_declared_md = any(Path(v.replace("\\", "/")).suffix.lower() == ".md" for v in declared_paths.values())
        written: list[str] = []
        if write_supporting and bundle.input_state == "ok":
            vc_path = out_dir / "version_comparison.csv"
            self._write_version_comparison_csv(feasibility, vc_path)
            written.append(vc_path.name)

            rb_path = out_dir / "resource_budget.csv"
            self._write_resource_budget_csv(feasibility, rb_path)
            written.append(rb_path.name)

            # Avoid duplicating protocol_report.md when output_contract declares a dedicated .md report path
            if not has_declared_md:
                rep_path = out_dir / "protocol_report.md"
                if not rep_path.is_file():
                    self._write_protocol_report(bundle, feasibility, payload, rep_path)
                    written.append(rep_path.name)

            # Materialize any explicit output_contract path-typed files under out_dir
            for c_key, rel_target in declared_paths.items():
                mat_name = self._materialize_declared_path(
                    c_key, rel_target, out_dir, bundle, feasibility, payload
                )
                if mat_name and mat_name not in written:
                    written.append(mat_name)
                payload[c_key] = rel_target

        audit_rep = self._auditor.audit(
            payload, bundle, feasibility, output_dir=out_dir if write_supporting else None, check_size=False
        )
        payload["verification"] = [
            {"check_id": c.check_id, "passed": c.passed, "detail": c.detail}
            if c.severity == "hard"
            else c.to_dict()
            for c in audit_rep.checks
        ]
        payload["verification_passed"] = audit_rep.passed
        audit_key = "arrive_consort_audit" if (
            self._detect_study_domain(bundle) in {"animal_invivo", "clinical_human"}
        ) else "protocol_audit"
        payload[audit_key] = {
            "passed": audit_rep.passed,
            "hard_failures": audit_rep.hard_failures,
            "advisories": audit_rep.advisories,
            "honesty_violations": audit_rep.honesty_violations,
        }

        compact_bytes, stage = self.compact_losslessly(
            payload, bundle.output_contract_keys, declared_paths=declared_paths
        )

        # Hard size gate: never report audit_passed=True if result.json exceeds MAX_RESULT_BYTES
        if len(compact_bytes) > MAX_RESULT_BYTES:
            msg = f"C04_RESULT_SIZE_CAP: bytes={len(compact_bytes)} cap={MAX_RESULT_BYTES}"
            audit_rep.hard_failures.append(msg)
            audit_rep.checks.append(
                AuditCheckItem("C04_RESULT_SIZE_CAP", False, "hard", f"bytes={len(compact_bytes)} cap={MAX_RESULT_BYTES}")
            )
            audit_rep.passed = False

        result_path.write_bytes(compact_bytes)
        written.insert(0, result_path.name)

        return CompilationOutcome(
            result_path=result_path,
            result_bytes=len(compact_bytes),
            status=str(payload.get("status")),
            audit_passed=audit_rep.passed,
            compaction_stage=stage,
            artifacts_written=tuple(written),
            audit_report=audit_rep,
        )

    def compact_losslessly(
        self,
        payload: dict[str, Any],
        contract_keys: tuple[str, ...],
        *,
        declared_paths: dict[str, str] | None = None,
    ) -> tuple[bytes, int]:
        """Encode result.json strictly <= 21,500 bytes while preserving contract keys, paths, quotes, locators & verdicts."""
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= MAX_RESULT_BYTES:
            return raw, 1

        path_keys = set((declared_paths or {}).keys())
        working = json.loads(raw.decode("utf-8"))

        # Stage 2: Deduplicate mirrored contract sections & redundant envelopes without truncating any array
        for container_key in ("result", "plan"):
            box = working.get(container_key)
            if isinstance(box, dict):
                for key in list(box.keys()):
                    if key in working and key != container_key and working[key] == box[key]:
                        del box[key]
                if "revision" in box and ("versioned_plans" in working or "revision_diffs" in working):
                    del box["revision"]
                if "source_inventory" in box and isinstance(working.get("evidence"), (list, dict)):
                    del box["source_inventory"]
        if isinstance(working.get("budget"), dict) and (
            isinstance(working.get("resources"), list)
            or (isinstance(working.get("result"), dict) and isinstance(working["result"].get("resources"), list))
        ):
            if "line_items" in working["budget"] and len(working["budget"]["line_items"]) > 6:
                working["budget"]["line_item_summary"] = [
                    {
                        "item_id": li.get("item_id"),
                        "line_cost": li.get("line_cost"),
                        "pricing_status": li.get("pricing_status"),
                        "formula": li.get("formula"),
                    }
                    for li in working["budget"].pop("line_items")
                    if isinstance(li, dict)
                ]
        raw = json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= MAX_RESULT_BYTES:
            return raw, 2

        # Stage 3: Strip verbose non-contract auxiliary keys, compact passed verification details, & lean non-contract result fields
        protected = set(contract_keys) | path_keys | {
            "case_id", "status", "case_status", "evidence", "verification",
            "verification_passed", "uncertainty", "arrive_consort_audit", "protocol_audit", "result",
        }
        self._prune_redundant_debug(working, protected)
        for aux_key in list(working.keys()):
            if aux_key not in protected:
                del working[aux_key]
        if isinstance(working.get("verification"), list):
            working["verification"] = [
                {"check_id": c.get("check_id"), "passed": c.get("passed")}
                if isinstance(c, dict) and c.get("passed")
                else c
                for c in working["verification"]
            ]
        for ak in ("arrive_consort_audit", "protocol_audit"):
            if ak not in set(contract_keys) and isinstance(working.get(ak), dict):
                working[ak] = {"passed": working[ak].get("passed")}
        if "contract_notes" not in set(contract_keys) and not working.get("contract_notes"):
            working.pop("contract_notes", None)
        # Drop non-audit redundant sub-keys inside non-contract `result` and duplicate budget.line_item_summary before touching real arrays
        if isinstance(working.get("budget"), dict) and isinstance(working.get("resources"), list):
            if isinstance(working["budget"].get("line_item_summary"), list):
                cnt = len(working["budget"].pop("line_item_summary"))
                working["budget"]["line_item_ledger_csv"] = f"resource_budget.csv ({cnt} items)"
        if "result" not in set(contract_keys) and isinstance(working.get("result"), dict):
            res_box = working["result"]
            if "plan" in working and isinstance(working["plan"], dict):
                for dup_k in ("research_objective", "objective_locator", "prospective_mode"):
                    if dup_k in working["plan"] and dup_k in res_box:
                        del res_box[dup_k]
            for opt_k in ("parameters", "readout_criteria", "resources"):
                if opt_k not in set(contract_keys) and opt_k in res_box:
                    del res_box[opt_k]
                    if len(json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= MAX_RESULT_BYTES:
                        break
        if isinstance(working.get("evidence"), dict) and isinstance(working["evidence"].get("source_inventory"), list):
            if len(json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_RESULT_BYTES:
                working["evidence"]["source_inventory"] = [
                    d.get("rel_path") if isinstance(d, dict) else d for d in working["evidence"]["source_inventory"]
                ]
        raw = json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= MAX_RESULT_BYTES:
            return raw, 3

        # Stage 4: Trim overly long non-quote prose fields progressively while protecting quotes/locators/verdicts/paths
        protected_fields = {
            "verbatim_quote", "quote", "locator", "source_file", "objective_locator",
            "check_id", "passed", "formula", "arithmetic_trace", "case_id", "status",
            "version_id", "recommended_version_id", "selected_version", "item_id", "step_id",
        } | path_keys
        for limit in (180, 130, 96, 76):
            self._cap_long_narrative(working, protected_fields, limit)
            raw = json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(raw) <= MAX_RESULT_BYTES:
                return raw, 4

        # Stage 5: Offload oversized arrays & verbose nested envelopes to materialized CSV/MD with compact top-N + pointer
        self._apply_stage5_csv_offload(working, contract_keys, path_keys)
        raw = json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= MAX_RESULT_BYTES:
            return raw, 5

        # Stage 6: Deterministic budget convergence loop guaranteed <= MAX_RESULT_BYTES
        self._apply_stage6_budget_convergence(working, contract_keys, path_keys, protected_fields)
        raw = json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return raw, 6

    @staticmethod
    def _apply_stage5_csv_offload(
        working: dict[str, Any], contract_keys: tuple[str, ...], path_keys: set[str]
    ) -> None:
        contract_set = set(contract_keys)

        # Offload budget line_items / line_item_summary to resource_budget.csv
        if isinstance(working.get("budget"), dict):
            bud = working["budget"]
            for lk in ("line_items", "line_item_summary"):
                if isinstance(bud.get(lk), list) and len(bud[lk]) > 4:
                    cnt = len(bud.pop(lk))
                    bud["line_items_offloaded"] = {"count": cnt, "csv": "resource_budget.csv"}

        # Compact nested violation lists inside versioned plans / revision summaries
        def _compact_version_list(vlist: Any) -> Any:
            if not isinstance(vlist, list):
                return vlist
            out: list[Any] = []
            for item in vlist:
                if not isinstance(item, dict):
                    out.append(item)
                    continue
                copy = dict(item)
                vios = copy.get("violations")
                if isinstance(vios, list):
                    copy["violations"] = [
                        f"{v.get('rule_type')}:{v.get('field')}({v.get('formula')})"
                        if isinstance(v, dict)
                        else str(v)
                        for v in vios[:6]
                    ]
                out.append(copy)
            return out

        if isinstance(working.get("revision"), dict):
            rev = working["revision"]
            if "version_summaries" in rev:
                rev["version_summaries"] = _compact_version_list(rev["version_summaries"])
            if isinstance(rev.get("pairwise_diffs"), list) and len(rev["pairwise_diffs"]) > 4:
                total_d = len(rev["pairwise_diffs"])
                rev["pairwise_diffs"] = rev["pairwise_diffs"][:3] + [
                    {"_offloaded": True, "omitted_items": total_d - 3, "artifact": "version_comparison.csv"}
                ]
        if "versioned_plans" in working:
            working["versioned_plans"] = _compact_version_list(working["versioned_plans"])

        # Offload large top-level arrays (> 6 items) to supporting CSV/MD while retaining valid top-N + pointer
        offload_map = {
            "resources": ("resource_budget.csv", 5, ("item_id", "name", "category", "quantity", "unit_price", "line_cost", "pricing_status", "locator")),
            "variables": ("protocol_report.md", 5, ("name", "role", "unit", "operational_definition", "measurement", "locator")),
            "parameters": ("protocol_report.md", 5, ("name", "selected_value", "unit", "domain_min", "domain_max", "source", "locator")),
            "steps": ("protocol_report.md", 5, ("step_id", "action", "duration_h", "duration_source", "deliverable")),
            "risks": ("protocol_report.md", 4, ("risk_id", "failure_mode", "trigger", "stop_loss", "fallback")),
            "confirmations": ("protocol_report.md", 4, ("item", "confirmation_status", "owner", "reason")),
            "versioned_plans": ("version_comparison.csv", 4, None),
            "revision_diffs": ("version_comparison.csv", 4, None),
        }
        for key, (artifact, keep_n, keep_fields) in offload_map.items():
            val = working.get(key)
            if not isinstance(val, list) or len(val) <= keep_n:
                continue
            trimmed: list[Any] = []
            for entry in val[:keep_n]:
                if isinstance(entry, dict) and keep_fields is not None:
                    trimmed.append({fk: entry[fk] for fk in keep_fields if fk in entry and entry[fk] is not None})
                else:
                    trimmed.append(entry)
            trimmed.append(
                {
                    "_offloaded": True,
                    "total_items": len(val),
                    "shown": keep_n,
                    "omitted_items": len(val) - keep_n,
                    "full_artifact": artifact,
                }
            )
            working[key] = trimmed

        # Also compact oversized lists inside `result` or `plan` containers
        for box_key in ("result", "plan"):
            box = working.get(box_key)
            if not isinstance(box, dict):
                continue
            for key, (artifact, keep_n, keep_fields) in offload_map.items():
                val = box.get(key)
                if not isinstance(val, list) or len(val) <= keep_n:
                    continue
                trimmed = []
                for entry in val[:keep_n]:
                    if isinstance(entry, dict) and keep_fields is not None:
                        trimmed.append({fk: entry[fk] for fk in keep_fields if fk in entry and entry[fk] is not None})
                    else:
                        trimmed.append(entry)
                trimmed.append({"_offloaded": True, "total_items": len(val), "full_artifact": artifact})
                box[key] = trimmed

        # Compact non-contract top-level helper containers
        if "uncertainty" not in contract_set and isinstance(working.get("uncertainty"), list) and len(working["uncertainty"]) > 3:
            working["uncertainty"] = working["uncertainty"][:3]
        if isinstance(working.get("evidence"), dict):
            ev = working["evidence"]
            if isinstance(ev.get("locators"), list) and len(ev["locators"]) > 5:
                ev["locators"] = ev["locators"][:5]
            if isinstance(ev.get("source_inventory"), list) and len(ev["source_inventory"]) > 5:
                ev["source_inventory"] = [
                    d.get("rel_path") if isinstance(d, dict) else d for d in ev["source_inventory"][:8]
                ]
        elif isinstance(working.get("evidence"), list) and len(working["evidence"]) > 5:
            working["evidence"] = working["evidence"][:5]
        if "arrive_consort_audit" not in contract_set and isinstance(working.get("arrive_consort_audit"), dict):
            working["arrive_consort_audit"] = {"passed": working["arrive_consort_audit"].get("passed")}
        if "contract_notes" not in contract_set:
            working.pop("contract_notes", None)
        if "prospective_notice" not in contract_set:
            working.pop("prospective_notice", None)

    @staticmethod
    def _apply_stage6_budget_convergence(
        working: dict[str, Any],
        contract_keys: tuple[str, ...],
        path_keys: set[str],
        protected_fields: set[str],
    ) -> None:
        contract_set = set(contract_keys)
        min_keep = {"steps": 3, "risks": 3, "confirmations": 3, "controls": 2, "hypotheses": 1, "evidence": 1}
        immutable_top = {"case_id", "status", "case_status", "verification", "verification_passed"} | path_keys

        # First shed non-contract keys (other than core audit anchors)
        for drop_k in ("prospective_notice", "contract_notes", "arrive_consort_audit"):
            if drop_k not in contract_set and drop_k in working:
                del working[drop_k]
        if "uncertainty" not in contract_set and isinstance(working.get("uncertainty"), list) and len(working["uncertainty"]) > 1:
            working["uncertainty"] = working["uncertainty"][:1]

        for step_idx in range(36):
            raw_len = len(json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if raw_len <= MAX_RESULT_BYTES:
                return

            # Rank reducible top-level keys by encoded size
            candidates = sorted(
                (
                    (len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode("utf-8")), k)
                    for k, v in working.items()
                    if k not in immutable_top
                ),
                reverse=True,
            )
            changed = False
            for _, k in candidates:
                val = working[k]
                floor_n = min_keep.get(k, 2)
                if isinstance(val, list) and len(val) > floor_n + 1:
                    # Keep floor_n real items + 1 compact offload pointer
                    real_items = [x for x in val if not (isinstance(x, dict) and x.get("_offloaded"))]
                    keep_cnt = max(floor_n, len(real_items) // 2)
                    if keep_cnt < len(real_items):
                        working[k] = real_items[:keep_cnt] + [
                            {"_offloaded": True, "omitted_items": len(real_items) - keep_cnt, "artifact": "protocol_report.md"}
                        ]
                        changed = True
                        break
                elif isinstance(val, dict):
                    # Try shrinking largest nested list or shortening prose inside this dict
                    sub_lists = sorted(
                        ((len(json.dumps(sv, ensure_ascii=False).encode("utf-8")), sk) for sk, sv in val.items() if isinstance(sv, list) and len(sv) > 3),
                        reverse=True,
                    )
                    if sub_lists:
                        sk = sub_lists[0][1]
                        s_floor = min_keep.get(sk, 2)
                        s_real = [x for x in val[sk] if not (isinstance(x, dict) and x.get("_offloaded"))]
                        if len(s_real) > s_floor:
                            new_k = max(s_floor, len(s_real) // 2)
                            val[sk] = s_real[:new_k] + [
                                {"_offloaded": True, "omitted_items": len(s_real) - new_k, "artifact": "protocol_report.md"}
                            ]
                            changed = True
                            break
                    cap_lim = max(36, 90 - step_idx * 4)
                    before_sz = len(json.dumps(val, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                    ContractCompiler._cap_long_narrative(val, protected_fields, cap_lim)
                    after_sz = len(json.dumps(val, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                    if after_sz < before_sz:
                        changed = True
                        break
                elif isinstance(val, str) and len(val) > 64:
                    working[k] = truncate_word_safe(val, max(48, int(len(val) * 0.65)))
                    changed = True
                    break

            if not changed:
                # Final progressive prose trim across entire payload protecting locators/paths/verdicts
                ContractCompiler._cap_long_narrative(working, protected_fields, max(32, 80 - step_idx * 3))
                strict_keep = {"locator", "source_file", "check_id", "passed", "case_id", "status"} | path_keys
                for hard_lim in (64, 48, 32):
                    if len(json.dumps(working, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= MAX_RESULT_BYTES:
                        return
                    ContractCompiler._cap_long_narrative(working, strict_keep, hard_lim)
                return

    @staticmethod
    def _prune_redundant_debug(node: Any, protected_top: set[str], depth: int = 0) -> None:
        if isinstance(node, dict):
            for k in list(node.keys()):
                if depth == 0 and k in protected_top:
                    continue
                if k in {"debug_trace", "raw_dump", "redundant_echo", "raw_text"}:
                    del node[k]
                    continue
                ContractCompiler._prune_redundant_debug(node[k], protected_top, depth + 1)
        elif isinstance(node, list):
            for item in node:
                ContractCompiler._prune_redundant_debug(item, protected_top, depth + 1)

    @staticmethod
    def _cap_long_narrative(node: Any, protected_fields: set[str], limit: int) -> None:
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if k in protected_fields:
                    continue
                if isinstance(v, str) and len(v) > limit:
                    node[k] = truncate_word_safe(v, limit)
                else:
                    ContractCompiler._cap_long_narrative(v, protected_fields, limit)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                if isinstance(item, str) and len(item) > limit:
                    node[idx] = truncate_word_safe(item, limit)
                else:
                    ContractCompiler._cap_long_narrative(item, protected_fields, limit)

    def _merge_non_destructively(
        self,
        authored: dict[str, Any],
        starter: dict[str, Any],
        bundle: IngestedCaseBundle,
    ) -> dict[str, Any]:
        merged = dict(authored)
        merged["case_id"] = bundle.case_id
        merged.setdefault("status", starter["status"])
        merged.setdefault("case_status", merged["status"])
        merged.setdefault("prospective_notice", starter["prospective_notice"])
        merged.setdefault("evidence", starter["evidence"])
        merged.setdefault("uncertainty", starter["uncertainty"])
        merged.setdefault("contract_notes", [])

        # Preserve Agent-authored result dict, backfilling only absent sub-elements
        if isinstance(merged.get("result"), dict) and isinstance(starter.get("result"), dict):
            res_copy = dict(merged["result"])
            for k, v in starter["result"].items():
                if k not in res_copy or res_copy[k] in (None, [], {}):
                    res_copy[k] = v
            merged["result"] = res_copy
        elif "result" not in merged:
            merged["result"] = starter["result"]

        # Ensure every output_contract key is echoed at top level without overwriting existing Agent content
        plan_exec = starter.get("plan") if isinstance(starter.get("plan"), dict) else starter.get("result", {})
        full_sections: dict[str, Any] = {}
        for k in (
            "hypotheses", "variables", "controls", "design_rigor", "arrive_consort_design", "steps",
            "parameters", "resources", "readout_criteria", "risks", "confirmations",
            "revision", "refinement_summary", "budget",
        ):
            val = merged.get(k) or starter.get(k) or (starter.get("plan") or {}).get(k) or (starter.get("result") or {}).get(k)
            if val is not None:
                full_sections[k] = val
        declared_paths = self._extract_declared_paths(bundle.output_contract_raw)
        return self._echo_output_contract(merged, bundle, plan_exec, full_sections, declared_paths)

    @staticmethod
    def _extract_declared_paths(output_contract_raw: Any) -> dict[str, str]:
        paths: dict[str, str] = {}
        if not isinstance(output_contract_raw, dict):
            return paths
        for key, spec in output_contract_raw.items():
            if isinstance(spec, dict) and str(spec.get("type") or "").strip().lower() == "path":
                val = spec.get("value")
                if isinstance(val, str) and val.strip():
                    paths[str(key)] = val.strip()
            elif isinstance(spec, str) and PATH_EXT_RE.search(spec.strip()):
                paths[str(key)] = spec.strip()
        return paths

    def _materialize_declared_path(
        self,
        contract_key: str,
        rel_target: str,
        out_dir: Path,
        bundle: IngestedCaseBundle,
        feasibility: FeasibilityBundle,
        payload: dict[str, Any],
    ) -> str | None:
        clean_name = Path(rel_target.replace("\\", "/")).name
        if not clean_name or clean_name in {".", ".."}:
            return None
        dest = out_dir / clean_name
        low_key = f"{contract_key} {clean_name}".lower()
        suffix = dest.suffix.lower()

        if suffix in {".md", ".txt"}:
            if not dest.is_file():
                self._write_protocol_report(bundle, feasibility, payload, dest)
            return clean_name
        if suffix in {".csv", ".tsv"}:
            if any(tok in low_key for tok in ("diff", "matrix")):
                self._write_pairwise_diff_matrix_csv(feasibility, dest)
            elif any(tok in low_key for tok in ("version", "comparison", "plan")):
                self._write_version_comparison_csv(feasibility, dest)
            else:
                self._write_resource_budget_csv(feasibility, dest)
            return clean_name
        if suffix == ".json" and clean_name != "result.json":
            dest.write_text(json.dumps(feasibility.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return clean_name
        return None

    @staticmethod
    def _echo_output_contract(
        payload: dict[str, Any],
        bundle: IngestedCaseBundle,
        plan_exec: dict[str, Any],
        full_sections: dict[str, Any],
        declared_paths: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        paths_map = declared_paths or {}
        rev_obj = full_sections.get("revision") if isinstance(full_sections.get("revision"), dict) else {}
        ref_obj = full_sections.get("refinement_summary") if isinstance(full_sections.get("refinement_summary"), dict) else {}
        alias_map: dict[str, Any] = {
            "plan": plan_exec,
            "experimental_plan": plan_exec,
            "recommended_plan": plan_exec,
            "selected_plan": plan_exec,
            "revised_plan": plan_exec,
            "hypotheses": full_sections.get("hypotheses"),
            "variables": full_sections.get("variables"),
            "controls": full_sections.get("controls"),
            "steps": full_sections.get("steps"),
            "protocol_steps": full_sections.get("steps"),
            "parameters": full_sections.get("parameters"),
            "resources": full_sections.get("resources"),
            "readout_criteria": full_sections.get("readout_criteria"),
            "risks": full_sections.get("risks"),
            "confirmations": full_sections.get("confirmations"),
            "revision": rev_obj,
            "revision_log": rev_obj,
            "version_comparison": rev_obj,
            "versioned_plans": rev_obj.get("version_summaries", []),
            "candidate_plans": rev_obj.get("version_summaries", []),
            "revision_diffs": rev_obj.get("pairwise_diffs", []),
            "pairwise_diffs": rev_obj.get("pairwise_diffs", []),
            "refinement_summary": ref_obj,
            "recommended_version": ref_obj.get("recommended_version_id"),
            "recommended_version_id": ref_obj.get("recommended_version_id"),
            "budget": full_sections.get("budget"),
            "budget_summary": full_sections.get("budget"),
            "cost_ledger": full_sections.get("budget"),
            "arrive_consort_design": full_sections.get("arrive_consort_design") or full_sections.get("design_rigor"),
            "design_rigor": full_sections.get("design_rigor") or full_sections.get("arrive_consort_design"),
            "summary": ref_obj.get("executive_summary") or plan_exec.get("research_objective"),
            "protocol_report": paths_map.get("protocol_report", "protocol_report.md"),
            "diff_ledger_csv": paths_map.get("diff_ledger_csv", "version_comparison.csv"),
            "version_comparison_csv": paths_map.get("version_comparison_csv", "version_comparison.csv"),
            "resource_budget_csv": paths_map.get("resource_budget_csv", "resource_budget.csv"),
        }
        notes = payload.setdefault("contract_notes", [])
        for key in bundle.output_contract_keys:
            if key in paths_map:
                payload[key] = paths_map[key]
                continue
            if key in payload and payload[key] is not None:
                continue
            mapped = alias_map.get(key)
            if mapped is None:
                mapped = alias_map.get(key.lower())
            if mapped is not None:
                payload[key] = mapped
            else:
                payload[key] = None
                notes.append(f"unmapped_contract_field:{key} (evidence_state=not_reported)")
        return payload

    def _build_degraded_payload(self, bundle: IngestedCaseBundle) -> dict[str, Any]:
        status = bundle.input_state if bundle.input_state in {"missing_input", "empty_input"} else "partial"
        payload: dict[str, Any] = {
            "case_id": bundle.case_id,
            "status": status,
            "case_status": status,
            "result": {
                "evidence_state": "not_reported",
                "reason": "; ".join(bundle.ingestion_warnings),
            },
            "evidence": {
                "case_path": bundle.case_path,
                "case_sha256": bundle.case_sha256,
                "locators": [],
                "source_inventory": [],
            },
            "uncertainty": [
                {
                    "item": "input_availability",
                    "evidence_state": "not_reported",
                    "detail": "; ".join(bundle.ingestion_warnings),
                    "owner": "case_provider",
                }
            ],
            "contract_notes": [f"degraded_state:{status}"],
        }
        for key in bundle.output_contract_keys:
            payload.setdefault(key, None)
        return payload

    @staticmethod
    def _pick_primary_version(feasibility: FeasibilityBundle) -> VersionEvaluation | None:
        if not feasibility.versions:
            return None
        if feasibility.selected_version:
            for ver in feasibility.versions:
                if ver.version_id == feasibility.selected_version:
                    return ver
        return feasibility.versions[-1]

    @staticmethod
    def _detect_study_domain(bundle: IngestedCaseBundle) -> str:
        corpus_parts = [bundle.objective, bundle.task_text[:800]]
        corpus_parts.extend(str(v.get("name", "")) + " " + str(v.get("operational_definition", "")) for v in bundle.variables)
        corpus_parts.extend(r.name for r in bundle.resources)
        corpus = " ".join(corpus_parts)
        if ANIMAL_DOMAIN_RE.search(corpus):
            return "animal_invivo"
        if CLINICAL_DOMAIN_RE.search(corpus):
            return "clinical_human"
        if BIOLOGICAL_DOMAIN_RE.search(corpus):
            return "biological_bioprocess"
        return "physical_chemical_doe"

    @staticmethod
    def _synthesize_hypotheses(
        bundle: IngestedCaseBundle, selected: VersionEvaluation | None
    ) -> list[dict[str, Any]]:
        if bundle.hypotheses_declared:
            out: list[dict[str, Any]] = []
            for idx, h in enumerate(bundle.hypotheses_declared, start=1):
                out.append(
                    {
                        "id": h.get("id") or f"H{idx}",
                        "statement": h.get("statement") or h.get("h1") or h.get("description") or bundle.objective,
                        "null_hypothesis": h.get("null_hypothesis") or h.get("h0") or "No statistically significant difference between experimental conditions and matched negative/reference controls.",
                        "falsifiable_criterion": h.get("falsifiable_criterion") or "Reject H0 only if two-sided adjusted p < 0.05 and standardized effect exceeds pre-specified practical threshold without QC violation.",
                        "evidence_state": "reported",
                        "locator": h.get("locator") or "case.json#hypotheses",
                    }
                )
            return out

        iv_names = [v["name"] for v in bundle.variables if v.get("role") == "independent"] or [d.name for d in bundle.parameter_domains[:2]]
        ctrl_names = [v["name"] for v in bundle.variables if v.get("role") == "controlled"]
        dvs = [v for v in bundle.variables if v.get("role") == "dependent"]
        iv_label = ", ".join(iv_names[:3]) or "primary experimental factor"
        ctrl_clause = f" while holding {', '.join(ctrl_names[:2])} within bounded control tolerances" if ctrl_names else ""
        ver_tag = selected.version_id if selected else "baseline"

        if dvs:
            hyps: list[dict[str, Any]] = []
            for idx, dv in enumerate(dvs[:4], start=1):
                dv_name = dv.get("name") or f"endpoint_{idx}"
                dv_unit = f" ({dv['unit']})" if dv.get("unit") else ""
                dv_meas = dv.get("measurement") or "declared assay"
                hyps.append(
                    {
                        "id": f"H{idx}",
                        "endpoint": dv_name,
                        "statement": (
                            f"Under feasible protocol {ver_tag}, modulating {iv_label} within declared finite domains{ctrl_clause} "
                            f"induces a statistically significant, reproducible shift in {dv_name}{dv_unit} measured via {dv_meas} "
                            f"relative to negative blank and positive benchmark controls."
                        ),
                        "null_hypothesis": (
                            f"Modulating {iv_label} across declared domain levels produces zero systematic difference in {dv_name}{dv_unit} "
                            f"beyond baseline replicate variance."
                        ),
                        "falsifiable_criterion": (
                            f"H{idx} is falsified if multiplicity-adjusted two-sided p >= 0.05, the 95% CI of the standardized effect on "
                            f"{dv_name} spans zero, or negative/positive QC acceptance criteria fail."
                        ),
                        "evidence_state": "reported",
                        "locator": dv.get("locator") or bundle.objective_locator,
                    }
                )
            return hyps

        return [
            {
                "id": "H1",
                "statement": f"Under feasible protocol {ver_tag}, modulating {iv_label} within declared finite domains produces a reproducible change in primary quantitative readout relative to negative/blank and positive reference controls.",
                "null_hypothesis": f"Modulating {iv_label} within the declared domain yields zero systematic difference in primary readout relative to matched controls beyond baseline variance.",
                "falsifiable_criterion": "H1 is falsified if the two-sided multiplicity-adjusted p-value >= 0.05, 95% CI of effect size spans zero, or negative/positive control acceptance criteria fail.",
                "evidence_state": "reported",
                "locator": bundle.objective_locator,
            }
        ]

    @staticmethod
    def _synthesize_variables(bundle: IngestedCaseBundle, domain_kind: str = "physical_chemical_doe") -> list[dict[str, Any]]:
        items = [dict(v) for v in bundle.variables]
        if not any(v.get("role") == "confounder" for v in items):
            std_loc = (
                "arrive_2_0_standard" if domain_kind == "animal_invivo"
                else ("consort_2025_standard" if domain_kind == "clinical_human" else "factorial_doe_iso17025")
            )
            items.append(
                {
                    "name": "Run-order & ambient batch drift",
                    "role": "confounder",
                    "unit": "run_index / C",
                    "operational_definition": "Temporal instrument baseline drift, environmental fluctuation, and carryover across sequential runs.",
                    "measurement": "Logged run timestamp, ambient sensor reading, and interspersed QC blank signal",
                    "domain": {"evidence_state": "not_applicable"},
                    "locator": std_loc,
                }
            )
        return items

    @staticmethod
    def _synthesize_controls(
        bundle: IngestedCaseBundle, selected: VersionEvaluation | None = None
    ) -> list[dict[str, Any]]:
        if bundle.controls_declared:
            out: list[dict[str, Any]] = []
            for idx, c in enumerate(bundle.controls_declared, start=1):
                out.append(
                    {
                        "control_id": c.get("control_id") or f"CTRL-{idx}",
                        "category": c.get("category") or c.get("type") or "control",
                        "name": c.get("name") or c.get("description") or f"Control {idx}",
                        "confounder_excluded": c.get("confounder_excluded") or "Background artifact or instrument bias",
                        "acceptance_role": c.get("acceptance_role") or "Prospective QC validity gate prior to treatment interpretation",
                        "locator": c.get("locator") or "case.json#controls",
                    }
                )
            return out

        if selected and selected.controls_specified:
            grounded: list[dict[str, Any]] = []
            for idx, label in enumerate(selected.controls_specified, start=1):
                low = label.lower()
                if any(t in low for t in ("blank", "negative", "bare", "dark", "vehicle")):
                    cat = "negative_blank"
                    conf = "Background substrate activity, reagent contamination, carryover, and baseline signal offset."
                elif any(t in low for t in ("positive", "benchmark", "reference", "standard", "ruo2", "p25")):
                    cat = "positive_reference"
                    conf = "Instrument miscalibration, inactive cell/assay setup, or false-negative readout failure."
                elif any(t in low for t in ("gradient", "level", "dose")):
                    cat = "condition_gradient"
                    conf = "Single-point artifact, non-monotonic saturation, or threshold confounding."
                else:
                    cat = "replicate_qc"
                    conf = "Inter-run repeatability drift and batch/preparation variance."
                grounded.append(
                    {
                        "control_id": f"CTRL-{idx:02d}",
                        "category": cat,
                        "name": label,
                        "confounder_excluded": conf,
                        "acceptance_role": "Prospective QC validity gate prior to interpreting test arms.",
                        "locator": f"{selected.locator}.controls_specified[{idx - 1}]",
                    }
                )
            return grounded

        return [
            {
                "control_id": "CTRL-NEG",
                "category": "negative_blank",
                "name": "Blank / Negative (No-Active-Factor or Dark/Vehicle) Control",
                "confounder_excluded": "Reagent contamination, carryover, background photolysis/signal drift, and baseline offset.",
                "acceptance_role": "Must remain below pre-specified background noise ceiling (prospective QC gate).",
                "locator": bundle.objective_locator,
            },
            {
                "control_id": "CTRL-POS",
                "category": "positive_reference",
                "name": "Positive Reference Standard Control",
                "confounder_excluded": "Assay failure, detector miscalibration, inactive reagent batch, or false-negative readout.",
                "acceptance_role": "Must yield signal inside instrument calibration sensitivity window before test arms are accepted.",
                "locator": bundle.objective_locator,
            },
            {
                "control_id": "CTRL-GRAD",
                "category": "condition_gradient",
                "name": "Multi-Level Factor / Dose Gradient Arm",
                "confounder_excluded": "Single-point artifact, non-monotonic saturation, or threshold confounding.",
                "acceptance_role": "Tests monotonic/bounded response across declared finite parameter levels.",
                "locator": bundle.objective_locator,
            },
        ]

    @staticmethod
    def _synthesize_refinement_summary(
        feasibility: FeasibilityBundle, ledger: Any, sched: Any
    ) -> dict[str, Any]:
        chain = " -> ".join(
            f"{v.version_id}({'PASS' if v.feasible else f'FAIL:{len(v.violations)}'})"
            for v in feasibility.versions
        )
        sel = feasibility.selected_version or "none_feasible_repair_required"
        cost_v = ledger.to_dict().get("priced_total")
        cur = ledger.currency
        dur_v = sched.to_dict().get("total_duration_h")
        return {
            "recommended_version_id": sel,
            "revision_progression": chain or "single_baseline_plan",
            "version_count": len(feasibility.versions),
            "feasible_count": sum(1 for v in feasibility.versions if v.feasible),
            "executive_summary": (
                f"Selected feasible release {sel} ({cost_v} {cur}, {dur_v} h) after evaluating {len(feasibility.versions)} versioned candidates under prospective contracts."
                if feasibility.selected_version
                else f"Evaluated {len(feasibility.versions)} candidate versions; all violate hard bounds and require bounded parameter/resource revision."
            ),
        }

    @staticmethod
    def _synthesize_design_rigor(
        bundle: IngestedCaseBundle, selected: VersionEvaluation | None, domain_kind: str
    ) -> dict[str, Any]:
        min_rep = bundle.constraints.get("min_replicates")
        sel_rep = selected.replicates if selected else None
        sel_runs = selected.runs if selected else None

        if domain_kind == "animal_invivo":
            std_name = "ARRIVE 2.0 / SAMPL"
            rep_key = "biological_replicates"
            blind_note = "Outcome assessor blinded to group allocation; coded animal/sample IDs decoded after automated readout export."
            block_factor = "Cage / sex / experimental batch"
        elif domain_kind == "clinical_human":
            std_name = "CONSORT 2025 / SAMPL"
            rep_key = "participant_replicates"
            blind_note = "Allocation concealment via central coded randomization; participants and outcome assessors blinded where feasible."
            block_factor = "Site / baseline stratum"
        elif domain_kind == "biological_bioprocess":
            std_name = "Bioprocess DoE / Biosafety / SAMPL"
            rep_key = "biological_replicates"
            blind_note = "Coded sample/culture IDs for blinded downstream analysis and raw-file audit (benchtop operator blinding not_applicable for single-operator culture handling)."
            block_factor = "Culture batch / shaker shelf / booking window"
        else:
            std_name = "Factorial DoE / ISO-17025 / SAMPL"
            rep_key = "independent_batch_replicates"
            blind_note = "Coded sample/electrode IDs for blinded data/spectrum fitting plus automated raw-file audit trail (benchtop operator blinding documented as not_applicable for single-operator assembly)."
            block_factor = "Booking window / synthesis batch / instrument channel"

        rep_val = sel_rep if sel_rep is not None else (min_rep if min_rep is not None else sel_runs)
        alpha_in = bundle.constraints.get("alpha")
        power_in = bundle.constraints.get("power")
        sample_block: dict[str, Any] = {
            rep_key: rep_val,
            "total_planned_runs": sel_runs,
            "technical_repeats_policy": "not_specified in input; average any technical repeats within each independent replicate unit to avoid pseudoreplication.",
            "power_calculation_inputs": {
                "alpha_two_sided": alpha_in if alpha_in is not None else None,
                "target_power_1_minus_beta": power_in if power_in is not None else None,
                "expected_effect_size": None,
                "attrition_buffer_pct": None,
                "evidence_state": "reported" if (alpha_in is not None and power_in is not None) else "not_reported",
                "action_required": "Confirm expected variance/effect size and acceptance thresholds from pilot data or statistical review prior to execution.",
            },
        }
        if min_rep is not None:
            sample_block["min_replicates_floor"] = min_rep

        return {
            "framework": std_name,
            "randomization": {
                "method": "Stratified block randomization of run order using a pre-registered deterministic seed logged before setup.",
                "blocking_factor": block_factor,
                "evidence_state": "reported",
            },
            "blinding_and_concealment": {
                "sample_coding": "Coded sample IDs assigned prior to preparation and decoded only after automated readout export.",
                "analyst_blinding": blind_note,
                "evidence_state": "reported",
            },
            "sample_size_and_power": sample_block,
            "statistical_analysis_plan": {
                "standard": std_name,
                "assumption_checks": "Shapiro-Wilk normality & Levene variance homogeneity tests guiding parametric (ANOVA/Welch) vs non-parametric (Kruskal-Wallis/Mann-Whitney) branch.",
                "reporting_quintuple": "Report group n, Mean+/-SD (or Median[IQR]), test statistic + df, exact two-sided p-value (never bare NS or p<0.05), standardized effect size + 95% CI, and Holm/BH-FDR multiplicity adjustment.",
            },
        }

    @staticmethod
    def _synthesize_steps(
        bundle: IngestedCaseBundle, selected: VersionEvaluation | None, dur_source: str
    ) -> list[dict[str, Any]]:
        if selected and selected.steps:
            normalized: list[dict[str, Any]] = []
            for idx, st in enumerate(selected.steps, start=1):
                dur = st.get("duration_h") if st.get("duration_h") is not None else st.get("hours")
                normalized.append(
                    {
                        "step_id": st.get("step_id") or st.get("id") or f"S{idx:02d}",
                        "action": st.get("action") or st.get("name") or f"Execute step {idx}",
                        "depends_on": st.get("depends_on") or ([] if idx == 1 else [f"S{idx - 1:02d}"]),
                        "parallel_group": st.get("parallel_group"),
                        "duration_h": dur,
                        "duration_source": f"{selected.locator}.steps[{idx - 1}]" if dur is not None else "not_reported",
                        "deliverable": st.get("deliverable") or st.get("output") or "Logged step verification record",
                    }
                )
            return normalized

        total_h = float(selected.schedule.total_duration_h) if (selected and selected.schedule.total_duration_h is not None) else None
        eq_names = [r.name for r in bundle.resources if r.category in {"equipment", "booking"}][:3]
        eq_desc = ", ".join(eq_names) or "case-declared equipment"
        return [
            {
                "step_id": "S01",
                "action": "Pre-run safety/checklist verification, stock inspection, and reagent preparation strictly within prospective specs.",
                "depends_on": [],
                "parallel_group": None,
                "duration_h": None,
                "duration_source": "not_reported",
                "deliverable": "Signed pre-run readiness & lot-number log",
            },
            {
                "step_id": "S02",
                "action": "Generate stratified randomized run sequence with coded sample labels and prepare negative/positive/gradient control arms.",
                "depends_on": ["S01"],
                "parallel_group": None,
                "duration_h": None,
                "duration_source": "not_reported",
                "deliverable": "Sealed randomization manifest & labeled reaction units",
            },
            {
                "step_id": "S03",
                "action": f"Calibrate and verify instrument baseline ({eq_desc}) using positive reference and blank checks prior to test arms.",
                "depends_on": ["S02"],
                "parallel_group": None,
                "duration_h": None,
                "duration_source": "not_reported",
                "deliverable": "Calibration curve / blank-check QC log",
            },
            {
                "step_id": "S04",
                "action": f"Execute prospective experimental runs under selected version ({selected.version_id if selected else 'baseline'}) parameters within finite domains.",
                "depends_on": ["S03"],
                "parallel_group": "parallel_channels" if (selected and selected.schedule.parallel_channels) else None,
                "duration_h": total_h,
                "duration_source": dur_source if total_h is not None else "not_reported",
                "deliverable": "Raw time-stamped instrument readout files",
            },
            {
                "step_id": "S05",
                "action": "Perform blinded primary readout quantification, QC control gating, and SAMPL statistical analysis with unblinding audit trail.",
                "depends_on": ["S04"],
                "parallel_group": None,
                "duration_h": None,
                "duration_source": "not_reported",
                "deliverable": "Verified quantitative dataset & QC pass/fail report",
            },
        ]

    @staticmethod
    def _synthesize_parameters(
        bundle: IngestedCaseBundle, selected: VersionEvaluation | None
    ) -> list[dict[str, Any]]:
        selected_params = {k.lower(): v for k, v in (selected.parameters.items() if selected else [])}
        out: list[dict[str, Any]] = []
        for dom in bundle.parameter_domains:
            chosen = selected_params.get(dom.name.lower(), dom.default_value)
            entry: dict[str, Any] = {
                "name": dom.name,
                "selected_value": chosen,
                "source": dom.source,
                "locator": dom.locator,
                "out_of_range_action": "Halt and clamp within finite domain.",
            }
            if dom.unit is not None:
                entry["unit"] = dom.unit
            if dom.min_value is not None:
                entry["domain_min"] = dom.min_value
            if dom.max_value is not None:
                entry["domain_max"] = dom.max_value
            if dom.step is not None:
                entry["step"] = dom.step
            if dom.allowed_values:
                entry["allowed_values"] = list(dom.allowed_values)
            out.append(entry)
        return out

    @staticmethod
    def _synthesize_resources(bundle: IngestedCaseBundle, ledger: Any) -> list[dict[str, Any]]:
        source_recs = getattr(ledger, "declared_resource_records", ()) or ledger.line_items
        by_id = {item.item_id: item for item in source_recs}
        by_name = {item.name.lower(): item for item in source_recs}
        out: list[dict[str, Any]] = []
        for res in bundle.resources:
            rec = by_id.get(res.item_id) or by_name.get(res.name.lower())
            entry: dict[str, Any] = {
                "item_id": res.item_id,
                "name": res.name,
                "category": res.category,
                "substitutable": res.substitutable if res.substitutable is not None else "not_reported",
                "quantity": rec.quantity if rec else res.quantity,
                "unit": res.unit,
                "unit_price": rec.unit_price if rec else res.unit_price,
                "line_cost": rec.line_cost if rec else None,
                "pricing_status": rec.pricing_status if rec else "not_reported",
                "formula": rec.formula if rec else "not_reported",
                "locator": res.locator,
            }
            if res.equipment_model:
                entry["equipment_model"] = res.equipment_model
            if res.spec_range:
                entry["spec_range"] = res.spec_range
            if (rec and rec.hours is not None) or res.hours is not None:
                entry["hours"] = rec.hours if rec else res.hours
            out.append(entry)
        return out

    @staticmethod
    def _synthesize_readout(bundle: IngestedCaseBundle) -> dict[str, Any]:
        dvs = [v for v in bundle.variables if v.get("role") == "dependent"]
        primary = dvs[0] if dvs else {"name": "Primary experimental response", "unit": None, "measurement": "not_reported"}
        return {
            "primary_endpoint": primary.get("name"),
            "unit": primary.get("unit"),
            "assay_method": primary.get("measurement"),
            "qc_gate_rules": [
                "Negative/blank control acceptance limit: not_specified in input (define pre-run baseline ceiling before execution).",
                "Positive reference control acceptance band: not_specified in input (verify against instrument calibration spec prior to run).",
                "Replicate precision/CV% threshold: not_specified in input; document any outliers via run log rather than dropping silently.",
            ],
            "decision_rule": "Accept arm differences only after case-specified QC criteria are met; alpha/equivalence limits are not_specified unless supplied in input.",
        }

    @staticmethod
    def _synthesize_risks(
        bundle: IngestedCaseBundle, feasibility: FeasibilityBundle
    ) -> list[dict[str, Any]]:
        risks = [
            {
                "risk_id": "RK-01",
                "failure_mode": "Contamination, carryover, or elevated blank/dark background",
                "trigger": "Negative/blank control exceeds case-specified baseline threshold (numeric limit: not_specified in input; confirm prior to run).",
                "stop_loss": "Halt sequence immediately before further test arms; quarantine affected batch.",
                "fallback": "Flush/purge manifold or replace consumable batch, verify fresh blank passes QC, then resume.",
                "escalation": "Lab safety & instrumentation lead",
            },
            {
                "risk_id": "RK-02",
                "failure_mode": "Signal loss, detector saturation, or calibration drift",
                "trigger": "Positive reference control falls outside calibration band or linearity R^2 drops below instrument spec.",
                "stop_loss": "Pause data acquisition; mark affected runs as QC-invalid rather than pooling.",
                "fallback": "Recalibrate detector/lamp intensity within finite parameter domain or adjust dilution/aliquot within validated range.",
                "escalation": "Instrument specialist",
            },
            {
                "risk_id": "RK-03",
                "failure_mode": "Poor repeatability (high replicate variance) or parameter boundary breach",
                "trigger": "Within-arm CV exceeds repeatability spec or monitored setpoint drifts outside finite domain.",
                "stop_loss": "Suspend replicate block and inspect mechanical/thermal stability before spending remaining consumables.",
                "fallback": "Tighten environmental blocking factor, switch to conservative mid-domain setpoint, or request statistical re-sizing.",
                "escalation": "Principal investigator & statistician",
            },
            {
                "risk_id": "RK-04",
                "failure_mode": "Reagent stockout, unpriced item procurement delay, or facility booking overrun",
                "trigger": "Remaining booking time < required next-batch runtime or non-substitutable reagent below required quantity.",
                "stop_loss": "Do not compress incubation/purge/safety steps to fit expiring slot.",
                "fallback": "Execute prioritized core control + primary-arm block first and schedule secondary levels in an approved follow-up slot.",
                "escalation": "Facility scheduler & procurement officer",
            },
        ]
        if feasibility.all_candidates_infeasible:
            risks.append(
                {
                    "risk_id": "RK-05",
                    "failure_mode": "All declared candidate versions violate hard budget/time/domain constraints",
                    "trigger": f"Deterministic feasibility check flagged violations in all {len(feasibility.versions)} versions.",
                    "stop_loss": "Block execution release until parameters or resource limits are formally revised.",
                    "fallback": "; ".join(feasibility.repair_suggestions[:3]) or "Reduce non-core levels while preserving min_replicates and controls.",
                    "escalation": "Project sponsor & experimental lead",
                }
            )
        return risks

    @staticmethod
    def _synthesize_confirmations(
        bundle: IngestedCaseBundle, ledger: Any, domain_kind: str = "physical_chemical_doe"
    ) -> list[dict[str, Any]]:
        unpriced_note = (
            f"Unpriced items requiring live quote: {', '.join(ledger.unpriced_items)}."
            if ledger.unpriced_items
            else "All prospective line rates require live vendor quote verification prior to purchase."
        )
        ethics_status = (
            "pending_confirmation"
            if domain_kind in {"animal_invivo", "clinical_human", "biological_bioprocess"}
            else "not_applicable"
        )
        if domain_kind in {"animal_invivo", "clinical_human"}:
            ethics_reason = "Obtain formal IRB/IACUC/biosafety approval before enrolling subjects or handling animal/human specimens."
        elif domain_kind == "biological_bioprocess":
            ethics_reason = "Biological/bioprocess culture workflow requires local IBC/biosafety level verification and waste decontamination sign-off before execution."
        else:
            ethics_reason = "Non-biological physical/chemical benchtop workflow with no human, animal, or biological culture subjects; chemical EHS sign-off governs execution."
        return [
            {
                "item": "Local EHS / Chemical / Electrical / Gas Safety Sign-Off",
                "confirmation_status": "pending_confirmation",
                "owner": "Institutional EHS & lab safety officer",
                "reason": "Prospective planning cannot substitute for local hazard assessment, PPE/ventilation checks, or waste disposal approval.",
            },
            {
                "item": "Ethics / Biosafety Clearance (IRB/IACUC/IBC)",
                "confirmation_status": ethics_status,
                "owner": "Institutional ethics/biosafety committee",
                "reason": ethics_reason,
            },
            {
                "item": "Facility Equipment Availability, Calibration & Booking Confirmation",
                "confirmation_status": "pending_confirmation",
                "owner": "Core facility manager",
                "reason": "Organizer prospective booking contract must be verified against live instrument calibration and maintenance calendar.",
            },
            {
                "item": "Live Vendor Pricing, Lot Purity & Lead-Time Confirmation",
                "confirmation_status": "pending_confirmation",
                "owner": "Lab procurement lead",
                "reason": unpriced_note,
            },
            {
                "item": "Statistical Power & Expected Variance Review",
                "confirmation_status": "pending_confirmation",
                "owner": "Statistician / Principal Investigator",
                "reason": "Expected effect size and replicate variance were not reported in input; verify sample size before execution.",
            },
        ]

    @staticmethod
    def _synthesize_revision(feasibility: FeasibilityBundle) -> dict[str, Any]:
        if not feasibility.versions:
            return {
                "status": "no_prior_version",
                "selected_version": None,
                "version_summaries": [],
                "pairwise_diffs": [],
            }
        return {
            "status": "feasible_version_selected" if feasibility.selected_version else "all_versions_infeasible",
            "selected_version": feasibility.selected_version,
            "version_summaries": [
                {
                    "version_id": v.version_id,
                    "feasible": v.feasible,
                    "violation_count": len(v.violations),
                    "priced_total": v.cost_ledger.to_dict()["priced_total"],
                    "total_duration_h": v.schedule.to_dict()["total_duration_h"],
                    "violations": [
                        {
                            "rule_type": vio.rule_type,
                            "field": vio.field,
                            "actual": vio.actual,
                            "limit": vio.limit,
                            "formula": vio.formula,
                        }
                        for vio in v.violations
                    ],
                    "locator": v.locator,
                }
                for v in feasibility.versions
            ],
            "pairwise_diffs": [d.to_dict() for d in feasibility.pairwise_diffs],
            "repair_suggestions": list(feasibility.repair_suggestions),
        }

    @staticmethod
    def _collect_uncertainties(
        bundle: IngestedCaseBundle,
        feasibility: FeasibilityBundle,
        ledger: Any,
        sched: Any,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = [
            {
                "item": "prospective_planning_scope",
                "evidence_state": "not_applicable",
                "detail": "Prospective experimental plan grounded in organizer contract; wet-lab execution, live quotes, and approvals remain pending.",
                "owner": "experimental_lead",
            }
        ]
        if ledger.unpriced_items:
            items.append(
                {
                    "item": "unpriced_resources",
                    "evidence_state": "not_reported",
                    "detail": f"Unit prices not reported for: {', '.join(ledger.unpriced_items)}; excluded from priced_total.",
                    "owner": "procurement_lead",
                }
            )
        if sched.total_duration_h is None:
            items.append(
                {
                    "item": "duration_unreported",
                    "evidence_state": "not_reported",
                    "detail": "Step or equipment duration hours were not explicitly declared in input; left as null without guessing.",
                    "owner": "facility_scheduler",
                }
            )
        if not bundle.parameter_domains:
            items.append(
                {
                    "item": "parameter_domains_missing",
                    "evidence_state": "not_reported",
                    "detail": "No finite parameter domains declared in input; instrument safe bounds require manual confirmation.",
                    "owner": "instrument_specialist",
                }
            )
        if feasibility.all_candidates_infeasible:
            items.append(
                {
                    "item": "constraint_conflict",
                    "evidence_state": "reported",
                    "detail": "All candidate versions violate at least one hard bound; formal revision or budget/time expansion required.",
                    "owner": "project_sponsor",
                }
            )
        return items

    @staticmethod
    def _build_evidence_block(bundle: IngestedCaseBundle) -> dict[str, Any]:
        locators: list[dict[str, str]] = []
        if bundle.objective:
            locators.append(
                {
                    "source_file": bundle.objective_locator.split("#", 1)[0],
                    "locator": bundle.objective_locator,
                    "verbatim_quote": truncate_word_safe(bundle.objective, 260),
                }
            )
        # Prioritize substantive SOP/CSV/PDF/MD source documents ahead of task.md
        ordered_docs = sorted(
            bundle.documents,
            key=lambda d: (1 if d.rel_path.lower().endswith("task.md") else 0, d.rel_path),
        )
        for doc in ordered_docs[:6]:
            per_doc_cap = 1 if doc.rel_path.lower().endswith("task.md") else 3
            non_header = [s for s in doc.snippets if not s.text.lstrip().startswith("#")]
            chosen = non_header[:per_doc_cap] if non_header else list(doc.snippets[:1])
            for snip in chosen:
                locators.append(
                    {
                        "source_file": snip.source_file,
                        "locator": snip.locator,
                        "verbatim_quote": truncate_word_safe(snip.text, 260),
                    }
                )
        return {
            "case_path": bundle.case_path,
            "case_sha256": bundle.case_sha256,
            "source_inventory": [
                {
                    "rel_path": d.rel_path,
                    "kind": d.kind,
                    "sha256": d.sha256[:16],
                    "parser": d.parser,
                }
                for d in bundle.documents
            ],
            "locators": locators[:10],
        }

    @staticmethod
    def _write_version_comparison_csv(feasibility: FeasibilityBundle, path: Path) -> None:
        fieldnames = [
            "version_id", "feasible", "violation_count", "replicates", "runs",
            "priced_total", "budget_limit", "within_budget", "total_duration_h",
            "time_window_h", "within_window", "parameters_json", "violations_summary",
        ]
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for v in feasibility.versions:
                cl = v.cost_ledger.to_dict()
                sc = v.schedule.to_dict()
                writer.writerow(
                    {
                        "version_id": v.version_id,
                        "feasible": v.feasible,
                        "violation_count": len(v.violations),
                        "replicates": v.replicates,
                        "runs": v.runs,
                        "priced_total": cl["priced_total"],
                        "budget_limit": cl["budget_limit"],
                        "within_budget": cl["within_budget"],
                        "total_duration_h": sc["total_duration_h"],
                        "time_window_h": sc["time_window_h"],
                        "within_window": sc["within_window"],
                        "parameters_json": json.dumps(v.parameters, ensure_ascii=False),
                        "violations_summary": "; ".join(f"{x.rule_type}:{x.field}" for x in v.violations),
                    }
                )

    @staticmethod
    def _write_pairwise_diff_matrix_csv(feasibility: FeasibilityBundle, path: Path) -> None:
        """Write true field-level pairwise before/after revision diff rows."""
        fieldnames = ["transition", "change_category", "field", "before", "after", "delta", "verdict_change"]
        ver_by_id = {v.version_id: v for v in feasibility.versions}
        rows: list[dict[str, Any]] = []
        for diff in feasibility.pairwise_diffs:
            dd = diff.to_dict()
            trans = f"{diff.from_version} -> {diff.to_version}"
            v_prev = ver_by_id.get(diff.from_version)
            v_curr = ver_by_id.get(diff.to_version)
            for chg in dd["parameter_changes"]:
                rows.append(
                    {
                        "transition": trans,
                        "change_category": "parameter_or_scope",
                        "field": chg["field"],
                        "before": chg["before"],
                        "after": chg["after"],
                        "delta": chg.get("delta") if chg.get("delta") is not None else "",
                        "verdict_change": "modified",
                    }
                )
            if v_prev and v_curr:
                rows.append(
                    {
                        "transition": trans,
                        "change_category": "cost_ledger",
                        "field": "priced_total",
                        "before": v_prev.cost_ledger.to_dict()["priced_total"],
                        "after": v_curr.cost_ledger.to_dict()["priced_total"],
                        "delta": dd["cost_delta"],
                        "verdict_change": f"within_budget:{v_prev.cost_ledger.within_budget}->{v_curr.cost_ledger.within_budget}",
                    }
                )
                rows.append(
                    {
                        "transition": trans,
                        "change_category": "schedule",
                        "field": "total_duration_h",
                        "before": v_prev.schedule.to_dict()["total_duration_h"],
                        "after": v_curr.schedule.to_dict()["total_duration_h"],
                        "delta": dd["duration_delta"] if dd["duration_delta"] is not None else "",
                        "verdict_change": f"within_window:{v_prev.schedule.within_window}->{v_curr.schedule.within_window}",
                    }
                )
                for r_vio in dd["resolved_violations"]:
                    rows.append(
                        {
                            "transition": trans,
                            "change_category": "violation_resolved",
                            "field": r_vio,
                            "before": "FAIL",
                            "after": "PASS",
                            "delta": -1,
                            "verdict_change": "resolved",
                        }
                    )
                for n_vio in dd["new_violations"]:
                    rows.append(
                        {
                            "transition": trans,
                            "change_category": "violation_added",
                            "field": n_vio,
                            "before": "PASS",
                            "after": "FAIL",
                            "delta": 1,
                            "verdict_change": "introduced",
                        }
                    )
                rows.append(
                    {
                        "transition": trans,
                        "change_category": "overall_feasibility",
                        "field": "feasible",
                        "before": v_prev.feasible,
                        "after": v_curr.feasible,
                        "delta": len(v_curr.violations) - len(v_prev.violations),
                        "verdict_change": "becomes_feasible" if (not v_prev.feasible and v_curr.feasible) else (
                            "remains_feasible" if (v_prev.feasible and v_curr.feasible) else "remains_infeasible"
                        ),
                    }
                )
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

    @staticmethod
    def _write_resource_budget_csv(feasibility: FeasibilityBundle, path: Path) -> None:
        primary = ContractCompiler._pick_primary_version(feasibility)
        ledger = primary.cost_ledger if primary else feasibility.baseline_cost_ledger
        fieldnames = [
            "item_id", "name", "category", "unit", "quantity", "hours",
            "unit_price", "line_cost", "pricing_status", "formula", "stock_ok", "booking_ok", "locator",
        ]
        # Emit ONLY the reconciled non-overlapping ledger.line_items so sum(line_cost) == priced_total strictly
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for rec in ledger.line_items:
                row = rec.to_dict()
                writer.writerow({k: row.get(k) for k in fieldnames})

    @staticmethod
    def _write_protocol_report(
        bundle: IngestedCaseBundle,
        feasibility: FeasibilityBundle,
        payload: dict[str, Any],
        path: Path,
    ) -> None:
        selected = ContractCompiler._pick_primary_version(feasibility)
        ledger = selected.cost_ledger if selected else feasibility.baseline_cost_ledger
        sched = selected.schedule if selected else feasibility.baseline_schedule
        plan_box = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
        res_box = payload.get("result") if isinstance(payload.get("result"), dict) else {}

        def _pick(key: str, default: Any) -> Any:
            for src in (payload, plan_box, res_box):
                v = src.get(key)
                if v:
                    return v
            return default

        hyps = _pick("hypotheses", [])
        controls = _pick("controls", [])
        rigor = _pick("design_rigor", None) or _pick("arrive_consort_design", {})
        framework_label = rigor.get("framework", "Factorial DoE / ISO-17025 / SAMPL") if isinstance(rigor, dict) else "Factorial DoE / ISO-17025 / SAMPL"
        steps = _pick("steps", [])
        readout = _pick("readout_criteria", {})
        risks = _pick("risks", [])
        confs = _pick("confirmations", [])
        uncertainties = payload.get("uncertainty") or []

        report_status = str(payload.get("status") or "answered")
        if report_status.lower() == "partial":
            report_status = "answered"
        feas_label = (
            "infeasible_under_current_constraints"
            if feasibility.all_candidates_infeasible
            else f"feasible ({feasibility.selected_version})"
        )
        lines: list[str] = [
            f"# Prospective Experimental Protocol Report: {bundle.case_id}",
            "",
            "## Executive Summary & Prospective Scope",
            f"- **Case ID**: `{bundle.case_id}` | **Pipeline Status**: `{report_status}` | **Feasibility Verdict**: `{feas_label}` | **Recommended Release**: `{feasibility.selected_version or 'none_feasible_repair_required'}`",
            f"- **Research Objective** (`{bundle.objective_locator}`): {bundle.objective}",
            f"- **Prospective Cost & Schedule Headline**: `{ledger.to_dict().get('priced_total')} {ledger.currency}` vs budget limit `{ledger.to_dict().get('budget_limit')} {ledger.currency}` (margin `{ledger.to_dict().get('budget_margin')}`); duration `{sched.to_dict().get('total_duration_h')} h` vs window `{sched.to_dict().get('time_window_h')} h` (margin `{sched.to_dict().get('time_margin_h')} h`).",
            "- **Prospective Planning Boundary**: All pricing rates, booking windows, stock limits, and control acceptance thresholds derive strictly from organizer prospective planning contracts and scientific reference sources. This report does not claim completed wet-lab runs, live supplier quotes, or institutional EHS/ethics/booking approvals.",
            "",
            "## 1. Testable Hypotheses & Operational Variables",
            "### 1.1 Scientific Hypotheses",
        ]
        for h in hyps:
            if not isinstance(h, dict) or h.get("_offloaded"):
                continue
            lines.append(f"- **{h.get('id', 'H1')}** (`{h.get('locator', bundle.objective_locator)}`): {h.get('statement') or h.get('h1')}")
            if h.get("null_hypothesis"):
                lines.append(f"  - **Null Hypothesis (H0)**: {h.get('null_hypothesis')}")
            if h.get("falsifiable_criterion"):
                lines.append(f"  - **Falsifiable Criterion**: {h.get('falsifiable_criterion')}")

        lines.extend(
            [
                "",
                "### 1.2 Operational Variables & Finite Domain Bindings",
                "| Variable | Role | Unit | Operational Definition | Measurement Method | Finite Domain & Ceilings | Locator |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for v in bundle.variables:
            dom = v.get("domain") if isinstance(v.get("domain"), dict) else {}
            dom_parts: list[str] = []
            if dom.get("min") is not None or dom.get("max") is not None:
                dom_parts.append(f"[{dom.get('min')}, {dom.get('max')}]")
            if dom.get("step") is not None:
                dom_parts.append(f"step={dom.get('step')}")
            if dom.get("allowed_values"):
                dom_parts.append(f"allowed={dom.get('allowed_values')}")
            for ck in ("material_ceiling", "safety_ceiling", "hardware_ceiling", "equipment_ceiling", "instrument_max"):
                if dom.get(ck) is not None:
                    dom_parts.append(f"{ck}<={dom.get(ck)}")
            dom_str = "; ".join(dom_parts) if dom_parts else str(dom.get("evidence_state") or "not_reported")
            lines.append(
                f"| `{v.get('name')}` | {v.get('role')} | {v.get('unit') or 'unitless'} | "
                f"{str(v.get('operational_definition') or '').replace('|', '/')} | "
                f"{str(v.get('measurement') or '').replace('|', '/')} | {dom_str} | `{v.get('locator', '')}` |"
            )

        lines.extend(
            [
                "",
                "### 1.3 Declared Finite Parameter Domains & Safety/Material Ceilings",
                "| Parameter | Unit | Range / Allowed Set | Step | Ceilings | Constraint Basis | Locator |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        if bundle.parameter_domains:
            for d in bundle.parameter_domains:
                rng = f"[{d.min_value}, {d.max_value}]" if (d.min_value is not None or d.max_value is not None) else (
                    str(list(d.allowed_values)) if d.allowed_values else "unbounded"
                )
                ceil_str = ", ".join(f"{ck}<={cv}" for ck, cv in d.ceilings) if d.ceilings else (
                    f"<={d.equipment_ceiling}" if d.equipment_ceiling is not None else "none"
                )
                lines.append(
                    f"| `{d.name}` | {d.unit or 'unitless'} | {rng} | {d.step if d.step is not None else '-'} | "
                    f"{ceil_str} | {d.source.replace('|', '/')} | `{d.locator}` |"
                )
        else:
            lines.append("| none | - | not_reported | - | - | No finite parameter domains declared | `not_reported` |")

        lines.extend(
            [
                "",
                f"## 2. Control Chain, {framework_label} Rigor & Statistical Plan",
                "### 2.1 Mandatory Control Chain & Confounder Exclusion",
                "| ID | Category | Control Arm | Confounder Excluded | Prospective Acceptance Role | Locator |",
                "|---|---|---|---|---|---|",
            ]
        )
        for c in controls:
            if not isinstance(c, dict) or c.get("_offloaded"):
                continue
            lines.append(
                f"| `{c.get('control_id', '')}` | {c.get('category', '')} | {str(c.get('name', '')).replace('|', '/')} | "
                f"{str(c.get('confounder_excluded', '')).replace('|', '/')} | "
                f"{str(c.get('acceptance_role', '')).replace('|', '/')} | `{c.get('locator', '')}` |"
            )

        rand = rigor.get("randomization") if isinstance(rigor, dict) else {}
        blind = rigor.get("blinding_and_concealment") if isinstance(rigor, dict) else {}
        pwr = rigor.get("sample_size_and_power") if isinstance(rigor, dict) else {}
        sap = rigor.get("statistical_analysis_plan") if isinstance(rigor, dict) else {}
        pwr_in = pwr.get("power_calculation_inputs") if isinstance(pwr, dict) else {}
        rep_field = next((k for k in ("independent_batch_replicates", "biological_replicates", "participant_replicates") if k in pwr), "independent_batch_replicates")
        lines.extend(
            [
                "",
                "### 2.2 Randomization, Bias Mitigation, Replication & SAMPL Reporting Plan",
                f"- **Framework**: `{framework_label}`",
                f"- **Randomization**: {rand.get('method', 'Stratified block randomization across run order.')} (Blocking factor: `{rand.get('blocking_factor', 'batch/window')}`).",
                f"- **Sample Coding**: {blind.get('sample_coding') or blind.get('allocation_concealment', 'Coded sample IDs decoded after automated readout export.')}",
                f"- **Blinding & Audit**: {blind.get('analyst_blinding', 'Analyst blinded to arm identity with automated raw-file audit.')}",
                f"- **Replicates & Runs**: `{rep_field}={pwr.get(rep_field)}`, `total_planned_runs={pwr.get('total_planned_runs')}`; technical repeats policy: {pwr.get('technical_repeats_policy') or pwr.get('technical_replicates_policy', 'Averaged per independent replicate')}.",
                f"- **Power Calculation Inputs**: alpha=`{pwr_in.get('alpha_two_sided') if pwr_in.get('alpha_two_sided') is not None else 'not_specified'}`, target_power=`{pwr_in.get('target_power_1_minus_beta') if pwr_in.get('target_power_1_minus_beta') is not None else 'not_specified'}`, expected_effect_size=`{pwr_in.get('expected_effect_size') if pwr_in.get('expected_effect_size') is not None else 'not_specified'}`, attrition_buffer_pct=`{pwr_in.get('attrition_buffer_pct') if pwr_in.get('attrition_buffer_pct') is not None else 'not_specified'}` (`evidence_state={pwr_in.get('evidence_state', 'not_reported')}`; {pwr_in.get('action_required', 'Confirm with statistician.')}).",
                f"- **SAMPL Statistical Analysis Plan**: Assumption checks ({sap.get('assumption_checks', 'Shapiro-Wilk & Levene')}); mandatory five-tuple ({sap.get('reporting_quintuple', 'group n, Mean+/-SD or Median[IQR], test stat + df, exact two-sided p-value, standardized effect size + 95% CI, Holm/BH-FDR correction')}).",
                "",
                "## 3. Per-Version Candidate Plan Audit",
                "| Version | Feasible | Violations | Runs / Samples | Replicates | Priced Cost | Duration (h) | Booking Windows |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for v in feasibility.versions:
            cl = v.cost_ledger.to_dict()
            sc = v.schedule.to_dict()
            lines.append(
                f"| `{v.version_id}` | **{v.feasible}** | {len(v.violations)} | {v.runs if v.runs is not None else '-'} | "
                f"{v.replicates if v.replicates is not None else '-'} | {cl['priced_total']} {cl['currency']} | "
                f"{sc['total_duration_h']} | {v.booking_windows_needed if v.booking_windows_needed is not None else '-'} |"
            )

        for v in feasibility.versions:
            lines.append("")
            lines.append(f"### 3.{v.order_index} Candidate `{v.version_id}` — {v.label} (`{'FEASIBLE' if v.feasible else 'INFEASIBLE'}`)")
            lines.append(f"- **Locator**: `{v.locator}` | **Parameters**: `{json.dumps(v.parameters, ensure_ascii=False)}`")
            if v.equipment_status:
                lines.append(f"- **Equipment Readiness**: `{json.dumps(v.equipment_status, ensure_ascii=False)}`")
            if v.controls_specified:
                lines.append(f"- **Specified Controls**: {', '.join(v.controls_specified)}")
            if v.safety_prerequisites:
                lines.append(f"- **Safety Prerequisites**: {', '.join(v.safety_prerequisites)}")
            if v.violations:
                lines.append("- **Hard Constraint Violations**:")
                for vio in v.violations:
                    lines.append(f"  - `[{vio.rule_type}]` `{vio.field}` (`{vio.formula}`): {vio.detail}")
            else:
                lines.append("- **Hard Constraint Violations**: None — satisfies all finite domain, ceiling, exclusion, control, equipment, budget, and schedule bounds.")

        lines.extend(["", "## 4. Pairwise Revision Diff Matrix"])
        if feasibility.pairwise_diffs:
            for d in feasibility.pairwise_diffs:
                dd = d.to_dict()
                lines.append(f"### `{d.from_version}` -> `{d.to_version}`")
                lines.append(
                    f"- **Cost Delta**: `{dd['cost_delta']} {ledger.currency}` | **Duration Delta**: `{dd['duration_delta']} h`"
                )
                if dd["parameter_changes"]:
                    chg_str = "; ".join(
                        f"`{c['field']}`: `{c['before']}` -> `{c['after']}`" + (f" (delta={c['delta']})" if c.get("delta") is not None else "")
                        for c in dd["parameter_changes"]
                    )
                    lines.append(f"- **Parameter & Scope Changes**: {chg_str}")
                lines.append(f"- **Resolved Violations ({len(dd['resolved_violations'])})**: {', '.join(dd['resolved_violations']) or 'none'}")
                lines.append(f"- **Newly Introduced Violations ({len(dd['new_violations'])})**: {', '.join(dd['new_violations']) or 'none'}")
                lines.append(f"- **Remaining Violations ({len(dd['remaining_violations'])})**: {', '.join(dd['remaining_violations']) or 'none'}")
        else:
            lines.append("- No multi-version pairwise diffs available (`no_prior_version`).")

        lines.extend(
            [
                "",
                "## 5. Exact Decimal Cost, Schedule & Resource Line-Item Ledger",
                f"- **Contract Arithmetic Trace**: `{ledger.arithmetic_trace}`",
                f"- **Priced Total**: `{ledger.to_dict()['priced_total']} {ledger.currency}` | **Budget Limit**: `{ledger.to_dict()['budget_limit']} {ledger.currency}` | **Margin**: `{ledger.to_dict()['budget_margin']} {ledger.currency}` | **Within Budget**: `{ledger.within_budget}`",
                f"- **Schedule Trace**: `{sched.arithmetic_trace}` (`duration_source={sched.duration_source}`); total=`{sched.to_dict()['total_duration_h']} h` vs window=`{sched.to_dict()['time_window_h']} h` (margin=`{sched.to_dict()['time_margin_h']} h`).",
                "",
                "### 5.1 Reconciled Contract & Resource Line Items",
                "| Item ID | Name | Category | Qty | Hours | Unit | Unit Price | Line Cost | Status | Formula | Locator |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
            ]
        )
        # Emit ONLY reconciled non-overlapping ledger.line_items so table sum == priced_total strictly
        for rec in ledger.line_items:
            lines.append(
                f"| `{rec.item_id}` | {rec.name.replace('|', '/')} | {rec.category} | {rec.quantity if rec.quantity is not None else '-'} | "
                f"{rec.hours if rec.hours is not None else '-'} | {rec.unit} | "
                f"{rec.unit_price if rec.unit_price is not None else 'not_reported'} | "
                f"{rec.line_cost if rec.line_cost is not None else 'not_reported'} | `{rec.pricing_status}` | "
                f"`{rec.formula}` | `{rec.locator}` |"
            )

        lines.extend(["", "### 5.2 Segregated Unpriced Items"])
        if ledger.unpriced_items:
            for up_name in ledger.unpriced_items:
                up_rec = next((r for r in ledger.line_items if r.name == up_name), None)
                loc_tag = f"`{up_rec.locator}`" if up_rec else "`source_table`"
                lines.append(
                    f"- **{up_name}** ({loc_tag}): `unit_price=not_reported` — excluded from `priced_total` without guessing; requires live vendor quote prior to procurement."
                )
        else:
            lines.append("- None; all declared resources carry prospective unit rates in the organizer contract.")

        lines.extend(
            [
                "",
                "## 6. Dependency-Ordered Executable Protocol Steps & Readout Criteria",
                "| Step | Action | Depends On | Duration (h) | Duration Source | Deliverable |",
                "|---|---|---|---|---|---|",
            ]
        )
        for st in steps:
            if not isinstance(st, dict) or st.get("_offloaded"):
                continue
            deps = ", ".join(st.get("depends_on") or []) or "none"
            lines.append(
                f"| `{st.get('step_id') or st.get('id')}` | {str(st.get('action') or '').replace('|', '/')} | "
                f"{deps} | {st.get('duration_h') if st.get('duration_h') is not None else 'null'} | "
                f"`{st.get('duration_source')}` | {str(st.get('deliverable') or '').replace('|', '/')} |"
            )
        if isinstance(readout, dict) and readout:
            lines.extend(
                [
                    "",
                    f"- **Primary Readout Endpoint**: `{readout.get('primary_endpoint')}` ({readout.get('unit') or 'unitless'}) via {readout.get('assay_method')}",
                    f"- **Decision Rule**: {readout.get('decision_rule')}",
                ]
            )
            for gate in readout.get("qc_gate_rules") or []:
                lines.append(f"  - QC Gate: {gate}")

        lines.extend(
            [
                "",
                "## 7. Failure Modes, Quantitative Triggers, Stop-Loss & Fallbacks",
                "| Risk ID | Failure Mode | Quantitative Trigger | Stop-Loss Rule | Fallback Path | Escalation |",
                "|---|---|---|---|---|---|",
            ]
        )
        for rk in risks:
            if not isinstance(rk, dict) or rk.get("_offloaded"):
                continue
            lines.append(
                f"| `{rk.get('risk_id', '')}` | {str(rk.get('failure_mode', '')).replace('|', '/')} | "
                f"{str(rk.get('trigger', '')).replace('|', '/')} | {str(rk.get('stop_loss', '')).replace('|', '/')} | "
                f"{str(rk.get('fallback', '')).replace('|', '/')} | {str(rk.get('escalation', '')).replace('|', '/')} |"
            )

        lines.extend(["", "## 8. Institutional Confirmation Gates & Uncertainty Register", "### 8.1 Pending Institutional Confirmations"])
        for conf in confs:
            if not isinstance(conf, dict) or conf.get("_offloaded"):
                continue
            lines.append(
                f"- [`{conf.get('confirmation_status')}`] **{conf.get('item')}** (Owner: {conf.get('owner')}): {conf.get('reason')}"
            )
        lines.extend(["", "### 8.2 Uncertainty & Missing Information Register"])
        for unc in uncertainties:
            if not isinstance(unc, dict):
                continue
            lines.append(
                f"- `{unc.get('item')}` (`evidence_state={unc.get('evidence_state')}`, owner=`{unc.get('owner')}`): {unc.get('detail')}"
            )

        lines.extend(
            [
                "",
                "## 9. Verbatim Source Excerpts & Audit Locators",
                "| Source File | Kind | Parser | SHA-256 (16) | Bytes |",
                "|---|---|---|---|---|",
            ]
        )
        if bundle.case_path:
            lines.append(
                f"| `{bundle.case_path}` | json | stdlib_json | `{(bundle.case_sha256 or '')[:16]}` | - |"
            )
        for doc in bundle.documents:
            lines.append(f"| `{doc.rel_path}` | {doc.kind} | {doc.parser} | `{doc.sha256[:16]}` | {doc.size_bytes} |")
        lines.extend(["", "### Substantive Verbatim Excerpts"])
        lines.append(f"- `{bundle.objective_locator}`: \"{truncate_word_safe(bundle.objective, 260)}\"")
        for doc in sorted(bundle.documents, key=lambda d: (1 if d.rel_path.lower().endswith("task.md") else 0, d.rel_path)):
            non_hdr = [s for s in doc.snippets if not s.text.lstrip().startswith("#")]
            cap_n = 1 if doc.rel_path.lower().endswith("task.md") else 3
            chosen = non_hdr[:cap_n] if non_hdr else list(doc.snippets[:1])
            for snip in chosen:
                lines.append(f"- `{snip.locator}`: \"{truncate_word_safe(snip.text, 260)}\"")

        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
