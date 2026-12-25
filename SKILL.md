---
name: exp-design-forge
description: Prospective experimental protocol synthesis, finite-domain DoE auditing, and multi-version plan revision engine. Trigger when inputs provide a research objective, bounded parameter domains, resource/budget/schedule contracts, or versioned candidate plans and require a schedulable, peer-reviewable protocol with exact Decimal cost/time arithmetic, factor-control-randomization-safety rigor, pairwise revision diffs, and contract-bound /app/output/result.json (<= 22 KB) plus companion CSV/Markdown ledgers. Offline, deterministic, stdlib-first, exit-0 safe.
---

# ExpDesignForge — Prospective Experimental Protocol & Revision Workflow

## Purpose & Scope

Convert a grounded scientific objective, finite operating constraints, facility SOPs, and versioned candidate plans into a reproducible, pre-execution experimental protocol covering all six scientific design pillars:

1. **Hypotheses & Factors**: Falsifiable hypotheses with null baselines, operational definitions, measurement methods, units, and inherited finite parameter bounds.
2. **Controls & Randomization**: Multi-arm controls (blank/negative, positive benchmark, factor gradient / center-point replicate), confounder mapping, stratified blocking, seeded randomization, and biological-vs-technical replicate separation.
3. **Equipment & Materials**: Step-level bindings to stated instruments, consumables, availability flags, and substitutability notes without fabricating models.
4. **Schedule & Budget Arithmetic**: Auditable `Decimal` cost and booking-window math (`quantity * unit_price` or prospective per-sample contract formulas), explicit unpriced-item segregation, and hard budget/window conflict flagging.
5. **Finite Domains & Version Revisions**: Strict checking of `min`/`max`, `step_size`, `hardware_ceiling`, `safety_ceiling`, `material_ceiling`, and `mutual_exclusions`, plus pairwise before/after diffs (`v1 -> v2 -> v3`).
6. **Failure Modes & Confirmation Gates**: Trigger-threshold, hard stop-rule, fallback path, and escalation-owner matrices alongside institutional sign-off gates (EHS, ethics/IRB/IACUC, facility booking, procurement, statistical power).

## Trigger & Non-Trigger Boundaries

**Use this skill when**:
- The task asks to design, critique, compare, or iteratively revise an experimental protocol from `/input/case.json`, `/input/task.md`, and sibling scientific/SOP materials.
- Candidate revisions must be audited against finite parameter intervals, mutual exclusions, equipment readiness, control completeness, and budget or booking-window ceilings.
- Deliverables must bind 100% of `/input/case.json -> output_contract` keys (including path-typed `.md`/`.csv`/`.json` artifacts) while keeping `/app/output/result.json <= 22,528` bytes.

**Do NOT use this skill for**:
- Pure literature surveys, post-hoc statistical data modeling, manuscript polishing, or translation.
- Live internet searches for vendor pricing, chemical stock, or external databases (strictly offline).
- Replacing institutional EHS safety approval, ethics committee review, or biostatistician power sign-off.
- Fabricating missing instrument specifications, unit prices, executed wet-lab runs, or future measured responses.

## Supported Input Topologies

| Topology | Invocation | Handling |
|---|---|---|
| Single case JSON | `--case /input/case.json` | Reads case JSON plus sibling materials in the same directory |
| Input directory | `--input /input` or `--case /input` | Discovers `case.json`/`input.json`, `task.md`, and sibling `.md/.txt/.csv/.tsv/.xlsx/.docx/.pdf` |
| Multi-case environment | `environment/cases/<CASE>/input.json` (or `interface-example*`) | Solves every discovered case; primary target writes `result.json`, siblings write `cases/<case_id>.json` |

Optional non-stdlib parsers (`fitz`, `pypdf`, `openpyxl`, `docx`) are guarded via `try/except ImportError` with built-in stdlib fallbacks.

## Primary Commands

```bash
# 1. Fail-safe deterministic forge (preferred primary command; always exits 0)
python3 /skills/weekly-skill/scripts/run_skill_safe.py --case /input/case.json --output /app/output/result.json --work /app/work

# 2. Direct CLI equivalent (run / audit / selftest)
python3 /skills/weekly-skill/bin/protocol_forge.py run --case /input/case.json --output /app/output/result.json --work /app/work
python3 /skills/weekly-skill/bin/protocol_forge.py audit --case /input/case.json --output /app/output/result.json --compact
python3 /skills/weekly-skill/bin/protocol_forge.py selftest
```

## Agent Execution Workflow (4 Deterministic Steps)

Execute these four steps directly—**strictly forbidden: inspecting `/skills/weekly-skill/*.py` source files, calling `ls`/`mkdir`/`python3 -c`, or writing scratch scripts in `/app/work`** (always use `read_file` / `list_dir` directly):

1. **Forge Baseline & Brief**: Run `python3 /skills/weekly-skill/scripts/run_skill_safe.py --case /input/case.json --output /app/output/result.json --work /app/work`. This deterministically ingests all input documents/tables, computes exact `Decimal` resource/schedule ledgers, audits every candidate plan against finite domains and mutual exclusions, binds 100% of `output_contract` keys and path artifacts, guarantees `result.json <= 22,528 B`, and writes `/app/work/forge_brief.md` (`<= 6 KB`).
2. **Inspect Grounded Evidence via `read_file`**: In one parallel turn, call `read_file` on `/app/work/forge_brief.md` and key `/input/` SOP/source files (plus `list_dir` on `/app/output`). Verify numerical ceilings, cost formulas, control arms, `verification_passed: true`, and revision diffs.
3. **Domain Refinement (Optional, Single Pass)**: Only if the case requires richer bilingual or domain-specific explanation, use `write_file` once to enrich the Markdown report (`/app/output/protocol_report.md` and any contract-declared `.md` path) without altering verified `Decimal` arithmetic or exceeding `22,528 B` on `result.json`.
4. **Final Audit & Mandatory Immediate Stop**: Run `python3 /skills/weekly-skill/bin/protocol_forge.py audit --case /input/case.json --output /app/output/result.json --compact`. The moment stdout returns `"audit_ok": true` (`missing_keys: []`, `missing_paths: []`, `within_22kb: true`), **DO NOT call any further tools**—immediately deliver a concise summary of the recommended revision, arithmetic ledger, and open confirmation gates.

## Experimental Design Rigor Matrix

| Dimension | Minimum Mandatory Standard | Rejection / Escalation Rule |
|---|---|---|
| Hypotheses | Independent factor, dependent endpoint, null baseline, falsification threshold | Reject directional speculation phrased as measured outcome |
| Controls | Negative/blank + positive benchmark + gradient or center-point replicate | Flag single-blank-only plans as `conditional_needs_revision` or `infeasible` |
| Randomization | Stratified blocking across booking windows with logged deterministic RNG seed | Never pool repeated technical scans as independent biological replicates |
| Replication & Power | Separate biological units from technical repeats; cite input `sample_count` | Flag formal power calculation to biostatistician unless pilot variance is given |
| Finite Domains | Check `[min, max]`, `step_size`, hardware/safety/material ceilings, `mutual_exclusions` | Hard-block any breach; never label breached revision `feasible` |
| Arithmetic & Booking | Exact `Decimal` totals for cost, hours, and `ceil(n / samples_per_window)` | Segregate unpriced items; flag budget or window overruns explicitly |
| Safety & Ethics | Trigger/stop/fallback/owner playbooks + local EHS/IRB/booking confirmation gates | Never assert approved permits, live quotes, or executed physical runs |

## Hard Scientific & Epistemic Rules

- **Finite Domain Supremacy**: Never mark a candidate plan `feasible` or `recommended` if any parameter breaches `[min, max]`, `step_size`, `hardware_ceiling`, `safety_ceiling`, `material_ceiling`, or a `mutual_exclusions` rule, or if required equipment is unavailable/uncalibrated.
- **Multi-Control Requirement**: Single-blank-only plans must be flagged as inadequate; recommended protocols require negative/blank, positive benchmark, and gradient/replicate controls with explicit confounder mapping.
- **No Guessing Missing Facts**: Unstated durations stay `null` (`duration_source="not_provided"`), unpriced items are isolated in `unpriced_items`, and formal statistical power stays flagged for biostatistician review unless pilot variance and effect size are provided.
- **Prospective Boundary Guard**: Never claim wet-lab execution occurred, future experimental metrics were measured, commercial quotes were confirmed live, or EHS/IRB/IACUC permits were granted. Record all open prerequisites in `confirmations` and `uncertainty`.
- **22 KB JSON Budget Guard**: `/app/output/result.json` MUST remain `<= 22,528` UTF-8 bytes; place extended prose in the Markdown report and tabular details in `protocol_steps.csv`, `resource_ledger.csv`, and `version_diff_matrix.csv`.

## Output Contract Binding & Companion Artifacts

Every run emits `/app/output/result.json` plus companion artifacts in `/app/output/`:

| Artifact | Purpose |
|---|---|
| `result.json` | Machine-readable contract payload (`<= 22,528 B`) with exact `case_id`, `status`, all `output_contract` keys, `result`, `evidence`, `uncertainty`, `stats`, and `verification` |
| `protocol_report.md` | Full human-reviewable scientific narrative, DoE tables, revision arguments, risks, and confirmation gates (also mirrored to any custom `.md` path in `output_contract`) |
| `protocol_steps.csv` | Dependency-ordered step ledger (`P1`–`P6`) with duration provenance and equipment bindings |
| `resource_ledger.csv` | Auditable `Decimal` line-item cost and machine-hour ledger with unpriced items isolated |
| `version_diff_matrix.csv` | Pairwise field-level before/after diffs (`v1 -> v2 -> v3`) with verdict transitions and cost deltas |

Unmappable `output_contract` keys are explicitly set to `null` and recorded in `contract_notes`. Sample files under `samples/electrochem_doe_demo/` are synthetic offline fixtures solely for interface validation—never official evaluation cases.

## Degradation & Exception Matrix

| Condition | Status | Exit | Deterministic Recovery |
|---|---|---|---|
| Missing or malformed `case.json` | `failed` | `0` | Writes structured fallback `result.json` preserving contract keys |
| Empty `{}` or missing objective | `insufficient_input` | `0` | Emits honest skeleton without inventing hypotheses or numbers |
| Missing prices, unbounded domains, or unreadable PDF/DOCX | `partial` | `0` | Solves all grounded inputs; logs missing facts in `uncertainty` |
| Budget overrun or booking-window conflict | `partial` | `0` | Reports exact Decimal deficit/hours and blocks infeasible candidate |
| `result.json` exceeds `22,528 B` | unchanged | `0` | Lossless staged compaction preserves all contract keys & figures |

## Self-Verification & Synthetic Offline Fixture

Before finalizing any deliverable, verify these seven invariants:

1. `/app/output/result.json` parses cleanly and stays strictly `<= 22,528` UTF-8 bytes (`within_22kb: true`).
2. Top-level `case_id` matches `/input/case.json`, and 100% of `output_contract` keys exist at the top level.
3. Every path-typed contract deliverable (`.md`, `.csv`, `.json`) exists on disk under `/app/output/`.
4. Every recommended revision satisfies all finite domains, step grids, ceilings, mutual exclusions, and multi-control gates.
5. All budget and booking-window totals are reproducible via exact `Decimal` arithmetic with unpriced items listed separately.
6. All failure modes specify trigger criterion, stop rule, fallback path, and escalation owner; safety/ethics/booking items remain flagged as pending confirmation.
7. Zero claims of executed wet-lab runs, live commercial quotes, approved permits, or measured future responses appear anywhere in JSON or Markdown.

Offline fixture smoke command (synthetic electrochemistry OER/EIS demo only — not an official test case):

```bash
python3 /skills/weekly-skill/scripts/run_skill_safe.py \
  --case /skills/weekly-skill/samples/electrochem_doe_demo/case.json \
  --output /app/output/result.json --work /app/work
```

## Reference Modules

Consult bundled reference specifications when nuanced judgment is required:
- `references/doe_factor_control_guide.md` — Factor taxonomy, hypotheses, multi-arm controls, blocking, randomization, and power boundaries.
- `references/revision_safety_constraints.md` — Finite domain ceilings, mutual exclusions, `Decimal` ledger math, version diffs, and risk playbooks.
- `references/evidence_honesty_policy.md` — Source provenance, verbatim citations, prospective epistemic guardrails, and three-state degradation.
- `references/output_contract_schema.md` — Contract binding rules, path-artifact rendering, `22,528 B` compaction tiers, and verification checks.
