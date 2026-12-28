## 好任务

This Skill converts an experimental case description into an executable, auditable experiment plan. It targets research designs that must be justified on paper before any bench or field work: hypothesis formulation, control design, parameter-domain compliance, resource and budget arithmetic, risk triggers with downgrade paths, and versioned diffing of candidate plans.

Typical inputs live under `/input`: a `case.json` (or `input.json`) carrying `objective`/`research_goal`/`goal`, variables, candidate parameter ranges, candidate plans or versions, `budget_limit`, `time_window_h`, and a required `output_contract` listing top-level result keys. Supporting materials — `protocol.md`, `*.txt`, `*.csv`, `*.tsv`, `*.xlsx`, `*.docx`, `*.pdf` — are read from the case directory and surfaced in `material_documents` and `material_tables` so every quoted fact is traceable to a file and a locator.

Expected deliverables are `result.json` conforming to `output_contract` (top-level keys `plan`, `hypotheses`, `steps`, `risks`, `revision`, `budget` all present and correctly typed), plus `plan_steps.csv` with a fixed six-row step skeleton and `budget_ledger.csv` with per-line cost arithmetic. Multi-case inputs additionally produce `<out>/cases/<case_id>.json`.

Out of scope: the Skill is offline and deterministic. It does not fetch vendor quotes or current literature, does not perform statistical power analysis, and does not substitute for safety or ethics approval — those are emitted as pending confirmations only. Missing device durations, prices, sample sizes, or approvals are never invented; they stay `null` and are recorded in `uncertainty` and `contract_notes`.

The value is auditability: every number in the deliverable is recomputed by code and re-checkable against the case file, so a plan can be reviewed line by line before resources are committed.

## 好作品

`SKILL.md` defines the nine-stage pipeline, the output schema, the status enum, and the division of labour: the Agent runs entrypoints and reports in prose, and must never hand-write `result.json`.

The Python scripts carry the work:

- `scripts/run_skill__mb6b1f5.py` — preferred entrypoint. Probes the environment, guarantees writing outputs, and always exits 0.
- `scripts/run_skill.py` — equivalent driver supporting both `--case` and `--input`/`--work`/`--out` forms.
- `scripts/lib/case_shell_m0af5a0.py` — case discovery and normalization (single case, directory, or `environment/cases/<CASE>/input.json`), field-path tracking into `goal_source`.
- `scripts/lib/env_probe_m262605.py` — runtime environment detection and output-directory writability checks.
- `scripts/material_i_m65f6e1.py` — material ingestion for documents and tables, producing traceable locators.
- `scripts/sk_entry_m9096ae.py` — stage orchestration across the nine pipeline steps.
- `scripts/check_resu_m23ae70.py` — contract self-check: schema validation, enum validation, and `output_contract` key coverage.

`references` holds the rule definitions the scripts apply — the fixed six-step skeleton and ordering, parameter-domain normalization, and the risk/confirmation taxonomy.

Pipeline stages: locate the goal, normalize parameter domains and variables, diff candidate plan versions into `revision` (or set `no_prior_version`), derive falsifiable hypotheses and `readout_criteria`, emit the six fixed steps with `duration_source`, compute `line_cost = quantity × unit_price` and `total_cost = Σ line_cost`, compare to `budget_limit` and `time_window_h` for `within_budget`/`time_conflict`, attach trigger/stop-loss/downgrade risk records and confirmations, backfill `output_contract` keys, then run verification.

Runtime distinguishes three failure classes. Missing materials or unparseable fields yield `insufficient_input` or `partial`, with gaps written to `uncertainty`, `errors`, and `contract_notes`. Insufficient evidence for a specific claim keeps the value `null` and adds an `uncertainty` entry rather than guessing. Genuine execution failure — no usable output can be formed — sets `status=failed`; even then the process exits 0 and reports to stderr. Contract keys with no home are recorded as `unmapped_contract_field`.

Commands:

```bash
python3 /skills/weekly-skill/scripts/run_skill__mb6b1f5.py --case /input/case.json --output /app/output/result.json
python3 /skills/weekly-skill/scripts/run_skill.py --case /input/case.json --output /app/output/result.json
python3 /skills/weekly-skill/scripts/run_skill.py --input /input --work /app/work --out /app/output
python3 /skills/weekly-skill/scripts/check_resu_m23ae70.py --case /input/case.json --result /app/output/result.json
```

## 好效果

Quality is enforced mechanically rather than asserted. The checker validates `result.json` against the `output_contract` key set and types, rejects any `status` or `case_status` value outside `success / partial / insufficient_input / failed`, and confirms the step skeleton is exactly six rows with matching `plan_steps.csv` `line_count`.

Evidence claims are verified, not trusted: quotes and locators in `material_documents` and `material_tables` are matched back against the source text, so a citation that does not appear in the file fails verification. Numeric fields are recomputed — cost, totals, `within_budget`, `time_conflict`, and version diffs — and compared item by item rather than copied.

Output size is budgeted: `result.json` is kept compact under 21800 UTF-8 bytes and never above 22528, which also keeps the deliverable reviewable in one pass. Execution is deterministic and fully offline using only the standard library, and every stage degrades gracefully — an unwritable output directory, an absent material file, or an unparseable field still produces a well-formed, status-labelled result with the gap recorded.

Local verification is reproducible: the provided sample inputs can be replayed through the entrypoints and re-checked with the self-check command, and `verification_passed` reflects only checks that actually ran against that case's own data.

