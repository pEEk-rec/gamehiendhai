# Slide visuals (generated)

Figures live in `docs/figures/` (1920x1080 PNG). Takeaways below are the figures' own titles, computed from the result files.
Limitations slide: use the 'Limitations' section of `docs/RESULTS_SUMMARY.md`.

## 1. What we built

- `docs/figures/P1_architecture.png`: **Eight stages from a photo to a referral decision, each with its own measured check**

Say: Walk the eight stages left to right; each box carries the check that makes it trustworthy.

## 2. Data: six sources, audited before use

- `docs/figures/H1_data_map.png`: **6 sources, every image audited before it is used**
- `docs/figures/H2_audit_waterfall.png`: **78% of the 24,057 public images we downloaded did not survive the audit: copies, duplicates, overlaps, no label**

Say: Most public eye data was copies or duplicates; we removed them before any split, so no score leaks.

## 3. We don't trust our own AUC

- `docs/figures/H3_roc_internal_vs_external.png`: **0.98 on slit-lamp photos, near chance on a new phone-style set**
- `docs/figures/H4_shortcut_audit.png`: **Photo statistics alone predict pterygium on S3 (AUC 0.94), far less on SLID (0.74): we test for shortcuts**
- `docs/figures/H5_loso_heatmap.png`: **On sources it never saw, C2 does not beat photo statistics: SLID 0.74 vs 0.74; S3 0.94 vs 0.94**

Say: Show the internal score next to the external drop, then the photo-statistics probe: a model can learn the camera instead of the disease, and we test for it.

## 4. Two thresholds, two actions

- `docs/figures/H6_decision_chart.png`: **Two thresholds, two actions: review at 0.04 catches 97% of pterygia; refer at 0.30 is 86% precise**

Say: Review catches almost everything; refer is precise. Thresholds are calibrated and provisional.

## 5. LimbusScan: measure, locate, explain

- `docs/figures/H10_limbus_accuracy.png`: **LimbusScan's robust limbus fit halves the measurement error against expert outlines (0.42 -> 0.21 mm)**
- `docs/figures/P3_limbusscan_gallery.png`: **LimbusScan: where the growth crosses the limbus, how far, and at which clock position**
- `docs/figures/H7_measurement_prod.png`: **Lesion size agrees with the reference to within -1.8 to +1.0 mm (n=25, approximate reference)**

Say: Demo moment 1: a slit-lamp photo becomes a tier, the clock-face overlay and the unwrapped limbus. One mm value only.

## 6. It refuses what it cannot judge

- `docs/figures/P4_trust_gate_gallery.png`: **It refuses what it cannot judge, and says why: refusals come with a reason the ASHA worker can act on**
- `docs/figures/S1_stress_test.png`: **Robust to blur, low light, JPEG and glare (AUC >= 0.97); when the eye is too small (AUC 0.73 at 45% scale) the new eye-size check refuses 100% of those photos (before: 1%)**

Say: Demo moment 2: a non-eye or blurred photo is refused with an actionable reason. The stress test shows the eye-size check now catches the framing failure.

## 7. Phones: validated, then promoted

- `docs/figures/H9_s4_finalists.png`: **Sealed Brazilian phone set: the pre-registered candidate (C3) scores 0.85, so the phone path is promoted; with local photos (in-domain CV) 0.96**
- `docs/figures/P2_deployment_modes.png`: **Three deployment modes: the AI only acts where it has been validated**

Say: The decision rule was pushed before the sealed Brazilian set was opened; the pre-registered candidate passed. Demo moment 3: an ASHA phone photo in assisted mode, the doctor confirms, the agreement counter moves.

## 8. What it means in a village

- `docs/figures/H8_camp_funnel.png`: **In a camp of 1,000 adults at 13% prevalence, the slit-lamp path refers ~99 real cases and misses ~4**
- `docs/figures/P6_key_numbers.png`: **The numbers behind CareSync Eye**

Say: Translate the rates into referrals and misses per 1,000 adults; then the key numbers on one slide.

## 9. Roadmap: the data flywheel

- `docs/figures/P5_data_flywheel.png`: **The data flywheel: ~270 local phone photos lifted accuracy from 0.87 to 0.96**

Say: Every doctor-confirmed phone photo becomes local data; the in-domain experiment shows how much it is worth.
