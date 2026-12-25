# DoE Factor Operationalization, Controls, Randomization, and Replication Guide

## 1. Hypothesis Formulation Discipline

Every experimental hypothesis must bridge the stated research objective to measurable variables:

- **Independent factor(s)**: Manipulated conditions strictly bounded by case finite parameter domains.
- **Dependent readout(s)**: Quantitative endpoints paired with assay method, instrument/method provenance, and physical unit.
- **Null baseline**: Explicit statement of no systematic shift beyond matched control variance.
- **Falsification criterion**: Pre-registered threshold or confidence-interval overlap rule under which the hypothesis is rejected.

Never treat an anticipated direction of effect as an already observed experimental outcome.

## 2. Variable Taxonomy

Classify every extracted variable into one of four roles:

| Role | Operational Requirement |
|---|---|
| `independent` | Bounded by `min`/`max`, discrete `values`, or `step_size`; achieved level logged per run |
| `dependent` | Tied to an explicit assay, calibration basis, unit, and limit of quantification |
| `controlled` | Held invariant across treatment and control arms; tolerance recorded |
| `confounder` | Identified explicitly and neutralized via blocking, randomization, or dedicated control arm |

## 3. Multi-Arm Control Architecture

A single blank arm is never sufficient for an executable research protocol. Require at minimum:

1. **Blank / Negative Control (`CTRL-NEG`)**: Captures reagent background, matrix offset, and carry-over contamination.
2. **Positive Reference Control (`CTRL-POS`)**: Confirms dynamic sensitivity of the assay and prevents silent false-negative runs.
3. **Gradient / Center-Point Replicate (`CTRL-GRAD`)**: Separates genuine monotonic or threshold response from single-point noise and temporal instrument drift.

## 4. Blocking, Randomization, and Statistical Power

- Block experimental units by execution window, instrument channel, or reagent lot.
- Randomize run order inside each block using a logged deterministic seed.
- Keep **biological / independent experimental units** strictly separate from **technical repeats** (never inflate `N` with repeated instrument scans).
- Unless the input supplies validated effect-size and pilot variance numbers, mark formal power and sample-size sign-off as `requires_biostatistician_confirmation` rather than fabricating a power percentage.
