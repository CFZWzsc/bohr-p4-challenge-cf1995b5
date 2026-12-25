# Evidence Grounding, Epistemic Boundaries, and Graceful Degradation Policy

## 1. Source-First Rule

- Treat `/input/case.json`, `/input/task.md`, and all sibling files (`.pdf`, `.docx`, `.xlsx`, `.csv`, `.tsv`, `.md`, `.txt`) as the sole factual ground truth.
- Never infer equipment models, pricing, or physical parameters from topic titles alone.
- Record SHA-256 digests and provenance paths (`goal_source`, `domain_source`, `plan_source`, `resource_source`) in `evidence_meta` / `evidence`.
- When citing source text, quote verbatim excerpts anchored by filename and line/page locator.

## 2. Prospective Planning Epistemic Guardrails

Experimental plans produced by this skill are **pre-execution prospective specifications**. Both `result.json` and Markdown reports must strictly observe four epistemic boundaries:

1. **No fabricated physical runs**: Never claim wet-lab experiments were executed or completed.
2. **No fabricated future data**: Never report measured experimental responses, yields, or p-values for unrun protocols.
3. **No fabricated live commercial quotes**: Clearly state that prices and booking windows originate from organizer prospective contracts and require procurement/facility confirmation.
4. **No fabricated institutional approvals**: Safety (EHS), chemical/electrical hazard clearance, and ethics (IRB/IACUC) must remain flagged under `confirmations` as requiring local institutional sign-off.

## 3. Three-State Input Degradation Semantics

| Input State | Declared `status` | Exit Code | Behavior |
|---|---|---|---|
| Valid case with complete goal, domains, resources | `success` | `0` | Full protocol, CSV ledgers, Markdown report, all verification checks pass |
| Valid case with missing prices, unbounded params, conflicts, or unreadable auxiliary files | `partial` | `0` | Solves all grounded parts; leaves missing facts `null`; logs exact gaps in `uncertainty` and `contract_notes` |
| Empty `{}` or missing research objective | `insufficient_input` | `0` | Emits honest skeleton preserving `case_id` and `output_contract` keys without inventing science |
| Missing or unparseable `case.json` | `failed` | `0` | Emits structured failure payload preserving exit code `0` so evaluation never crashes |
