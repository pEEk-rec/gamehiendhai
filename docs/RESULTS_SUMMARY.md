# Results summary (generated)

Every number below is read from `docs/results/*.json` by `ml/v3/make_results_summary.py`.

## Headline

- **Slit-lamp (validated mode):** internal sealed test AUC **0.98** (95% CI 0.94-1.00), 32 positives. Treated as an upper bound for clinic photos.
- **Phone, sealed Brazilian set (S4, 338 photos), opened once after a pushed pre-registration:** pre-registered candidate **C3 = 0.85** -> phone path **promoted to assisted mode**.
  A 0.49 (95% CI 0.42-0.56) · G2 0.59 (95% CI 0.53-0.65) · C2-final 0.87 (95% CI 0.83-0.91) · C3 0.85 (95% CI 0.81-0.89) · photo statistics within S4 0.59
- **Leakage check for that result:** no S4 photo has a training image with embedding similarity >= 0.90 (max 0.88 crops / 0.89 full photos).
- **Phone thresholds chosen without S4** transfer with S4 sensitivity 69% / specificity 92% (review) and 55% / 96% (refer): the phone AI flags, a doctor confirms, nobody is cleared by AI.
- **Value of local phone data (in-domain 5-fold CV inside S4, cannot promote):** 0.87 (95% CI 0.83-0.91) zero-shot -> **0.96 (95% CI 0.93-0.97)** with ~270 local photos.

## Data and shortcut tests

- Phone pool audit: 20,765 files -> 3,681 kept; provenance screen excluded 98 more.
- Photo statistics alone (no lesion knowledge), within-source CV: SLID 0.74, S3 0.94, S4 0.59.
- Lesion removal: mean P(pterygium) 0.81 -> 0.30 (control area removed: 0.74).
- Leave-one-source-out (C2): held-out SLID: 0.74 vs probe 0.74; held-out S3: 0.94 vs probe 0.94.

## Pipeline checks

- 120 held-out slit-lamp photos (validated mode): 31/32 pterygia flagged, 0/88 false refer or review, 3/120 retakes.
- Eye gate: threshold 0.286, keeps 98.0% of held-out real eyes, accepts 0.7% of 422 unseen non-eye photos.
- LimbusScan robust limbus fit vs expert outlines: lesion-depth error from the limbus 0.42 -> 0.21 mm (n=30).
- Stress test (small eye in frame, 45% scale): AUC 0.73, refused by the gate 100%.
- Camp of 1,000 adults at 13.2% prevalence (validated path): ~99 real cases referred, ~4 missed.

## Figures

- `docs/figures/H1_data_map.png`: 6 sources, every image audited before it is used
- `docs/figures/H2_audit_waterfall.png`: 78% of the 24,057 public images we downloaded did not survive the audit: copies, duplicates, overlaps, no label
- `docs/figures/H3_roc_internal_vs_external.png`: 0.98 on slit-lamp photos, near chance on a new phone-style set
- `docs/figures/H4_shortcut_audit.png`: Photo statistics alone predict pterygium on S3 (AUC 0.94), far less on SLID (0.74): we test for shortcuts
- `docs/figures/H5_loso_heatmap.png`: On sources it never saw, C2 does not beat photo statistics: SLID 0.74 vs 0.74; S3 0.94 vs 0.94
- `docs/figures/H6_decision_chart.png`: Two thresholds, two actions: review at 0.04 catches 97% of pterygia; refer at 0.30 is 86% precise
- `docs/figures/H7_measurement_prod.png`: Lesion size agrees with the reference to within -1.8 to +1.0 mm (n=25, approximate reference)
- `docs/figures/H8_camp_funnel.png`: In a camp of 1,000 adults at 13% prevalence, the slit-lamp path refers ~99 real cases and misses ~4
- `docs/figures/H9_s4_finalists.png`: Sealed Brazilian phone set: the pre-registered candidate (C3) scores 0.85, so the phone path is promoted; with local photos (in-domain CV) 0.96
- `docs/figures/H10_limbus_accuracy.png`: LimbusScan's robust limbus fit halves the measurement error against expert outlines (0.42 -> 0.21 mm)
- `docs/figures/S1_stress_test.png`: Robust to blur, low light, JPEG and glare (AUC >= 0.97); when the eye is too small (AUC 0.73 at 45% scale) the new eye-size check refuses 100% of those photos (before: 1%)

## Limitations

- Slit-lamp model validated internally (32 test positives, proxy patient grouping); external phone validation is one Brazilian set (338 photos).
- Phone thresholds were chosen on S3/pool-style photos; on S4 they give lower sensitivity, so the phone AI never clears anyone.
- LimbusScan's own depth definition differs from the grading by ~0.66 mm; the app shows one mm value (the validated grading).
- SLID lesion masks are SAM pseudo-labels; no phone pinguecula data; public sources have unclear provenance (audited, screened).
