# Synthetic Demo Task: NiFe-LDH OER Catalyst Screening & EIS Protocol Refinement

This is a synthetic demonstration fixture bundled solely to exercise the `exp-design-forge` workflow offline. It is not an official evaluation benchmark case.

## Goal

Convert the electrochemical screening objective in `case.json` into a schedulable, review-ready prospective protocol:

1. Formulate falsifiable hypotheses linking Fe/Ni molar ratio to OER overpotential at 10 mA cm^-2 and EIS charge-transfer resistance.
2. Audit all three candidate revisions (`rev1_unbounded_screen`, `rev2_clamped_intermediate`, `rev3_feasible_release`) against finite parameter domains, hardware/material/safety ceilings, mutual exclusion rule `MX-CAUSTIC-SEAL`, equipment readiness, and control completeness.
3. Verify exact Decimal arithmetic against the prospective 1850 USD budget ceiling, 14.0 h schedule window, and 3-window booking cap.
4. Emit `result.json` (<= 22 KB), `electrochem-protocol-report.md`, and `version_diff_matrix.csv`, clearly distinguishing prospective planning figures from unconfirmed institutional safety, booking, and procurement gates.
