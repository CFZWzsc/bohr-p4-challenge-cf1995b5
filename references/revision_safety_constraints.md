# Finite Parameter Domains, Version Diffs, Resource Arithmetic, and Risk Contingencies

## 1. Finite Domain & Mutual-Exclusion Enforcement

Each candidate plan revision must be validated deterministically against every input constraint:

- Numeric interval checks: `min_val <= x <= max_val`.
- Layered hard ceilings: `hardware_ceiling`, `safety_ceiling`, and `material_ceiling`; the effective upper bound is `min(max_val, hardware_ceiling, safety_ceiling, material_ceiling)`.
- Discrete grids: if `step_size` is provided, verify `(x - min_val) % step_size == 0` using exact `Decimal` arithmetic.
- Discrete sets: if `values` / `allowed` is given, reject out-of-set entries.
- Multi-parameter `mutual_exclusions`: evaluate compound predicates (`>=`, `<=`, `>`, `<`, `==`, `!=`); any triggered rule immediately classifies the revision as `infeasible_hard_violation`.

Never recommend a revision with an active domain violation, exclusion trigger, unavailable/uncalibrated required instrument, or single-blank-only control design.

## 2. Exact `Decimal` Budget & Schedule Ledger

All arithmetic uses `decimal.Decimal` rounded with `ROUND_HALF_UP`:

- **Line-item resources**: `line_cost = quantity * unit_price` (or `hours * rate`), `total_cost = sum(line_cost)`. Items lacking unit price are segregated in `unpriced_items` and never estimated.
- **Prospective resource contracts**:
  `total_hours = sample_count * hours_per_sample`
  `total_cost = setup_fee + total_hours * instrument_rate_per_hour + sample_count * (reagent_gas_per_sample + consumable_per_sample)`
  `booking_windows_needed = ceil(sample_count / samples_per_window)`
- Compare `total_cost <= budget_limit`, `total_hours <= schedule_limit_hours`, and `booking_windows_needed <= max_booking_windows`. Any breach is reported explicitly with exact margin/deficit.

## 3. Pairwise Version Progression (`v1 -> v2 -> v3`)

Sort candidate plans by version identifier and emit consecutive before/after diffs (`from_version -> to_version`) tracking:

- Changed parameter values, sample counts, controls, equipment states, and safety prerequisites.
- Exact `cost_delta` and transition of feasibility verdict.
- Which hard violations or resource conflicts were resolved at each step.

## 4. Actionable Failure-Mode Playbook

Generic warnings ("be careful") are unacceptable. Every risk entry must pair five fields:
1. `failure_mode` (contamination, floor/saturation, replicate drift, booking/sample shortage, ceiling trip)
2. `trigger_criterion` (observable threshold)
3. `stop_rule` (when to halt or quarantine data)
4. `fallback_path` (validated remediation without silent protocol distortion)
5. `escalation_owner` (role responsible for sign-off)
