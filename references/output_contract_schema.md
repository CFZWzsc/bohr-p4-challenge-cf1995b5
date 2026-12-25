# Output Contract Binding & 22 KB Budget Specification

## 1. Mandatory Top-Level Contract Preservation

`/app/output/result.json` must always satisfy:

- Exact `case_id` copied from `/input/case.json` (`null` only when absent in input).
- Valid `status` in `{"success", "partial", "insufficient_input", "failed"}` plus aligned `case_status`.
- **100% of keys declared in `/input/case.json -> output_contract`** echoed at the top level of `result.json` (both flat scalar/array/object keys and nested object schemas).
- For any contract entry formatted as `{"type": "path", "value": "<relative_path>"}`, materialize the real UTF-8 artifact at `/app/output/<relative_path>` and bind the relative path string in `result.json`.
- Any unknown contract key that has no grounded mapping in the case is explicitly set to `null` and recorded in `contract_notes` as `unmapped_contract_field:<key>`.

## 2. Hard 22 KB (`22,528 B`) `result.json` Size Guard

Keep `/app/output/result.json` strictly `<= 22,528` UTF-8 bytes (`MAX_RESULT_BYTES = 22528`) so downstream evaluators and LLM verifiers never hit JSON truncation:

1. **Tier 0**: Pretty-printed (`indent=2`) if `<= 22,528 B`.
2. **Tier 1**: Lossless compact serialization (`separators=(",", ":")`) preserving every character of content.
3. **Tier 2**: Strip raw duplicate snapshots (`raw_snapshot`) and collapse redundant mirror subtrees inside `result.plan` when top-level contract keys already hold the full lists.
4. **Tier 3**: Cap secondary quote/list tails while keeping 100% of top-level contract keys, exact numeric totals, verdicts, `verification`, and `uncertainty` intact.

Full narrative detail belongs in `/app/output/protocol_report.md` (or the contract-declared Markdown report path) and companion CSV ledgers (`protocol_steps.csv`, `resource_ledger.csv`, `version_diff_matrix.csv`).

## 3. Machine-Verifiable Audit Checklist

`bin/protocol_forge.py audit --case /input/case.json --output /app/output/result.json --compact` checks:

1. `contract_keys_bound` (zero missing contract keys)
2. `case_id_preserved`
3. `declared_status_valid`
4. `evidence_traceable`
5. `uncertainty_list_present`
6. `substantive_protocol_body`
7. `finite_domain_enforced` (recommended version has zero hard domain/exclusion violations)
8. `prospective_boundary_clean` (no fabricated runs, quotes, approvals, or future data)
9. `result_size_within_22kb` (`<= 22,528 B`)
10. All declared path-typed files exist on disk under `/app/output/`.
