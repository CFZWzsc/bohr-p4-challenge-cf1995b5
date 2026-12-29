# Photocatalytic H2 Evolution Reactor Technical Notes (Synthetic Demo Reference)

## Sec 1. Prospective Planning Disclaimer
All pricing rates, stock ceilings, and reactor slot limits in `reactor_booking_contract.csv` represent an organizer-style prospective planning scenario rather than live vendor invoices, confirmed facility reservations, or executed wet-lab measurements.

## Sec 2. Instrument Envelope and Finite Parameter Domains
- Quartz flow cell optical thickness limits dry catalyst loading to 10-50 mg (step 5 mg); above 50 mg severe light shielding invalidates kinetic comparisons.
- SolarLED-DualQ2 dual-channel LED simulator operates over 50-150 mW/cm2 (step 25 mW/cm2) with Pt100 chiller stabilization at 20.0 +/- 0.5 C.
- Pre-synthesized g-C3N4/Ni2P stock batches exist only at discrete loadings of 0.5, 1.0, 2.0, and 4.0 wt%.
- Online GC-TCD (5A molecular sieve, Ar carrier) requires 30 min pre-run baseline purge and 1 h sampling intervals over 2-6 h irradiation runs.

## Sec 3. Mandatory Controls and Safety Boundaries
- **Dark Control (Lamp Off, Catalyst + Scavenger)**: Excludes thermal or catalytic dark H2 release and valve leakage.
- **Catalyst-Free Photolysis Blank (Lamp On, Scavenger Only)**: Excludes direct photochemical decomposition of TEOA or lactic acid.
- **Positive Reference (0.5 wt% Pt/TiO2 P25 Benchmark)**: Verifies LED flux calibration and GC-TCD sensitivity before accepting test arms.
- **Sec 3.2 Mutual Exclusion**: TEOA 10 vol% combined with 150 mW/cm2 LED irradiance induces persistent foaming and quartz window fouling; cap TEOA runs at <= 125 mW/cm2.
- **Gas Safety Gate**: Purge dead volume with 99.999% Ar for 30 min prior to illumination and keep headspace H2 below 25% of the 4.0% vol lower explosive limit (LEL) with active exhaust interlock verification by local EHS.
