# PLAN_FINAL.md: the only plan (supersedes PLAN.md, QUEUE.md and all chat instructions) · 29 Nov, 07:10

**Rules for Claude Code:** work the queue in order, one item at a time. GPU = one job at a time. Stop at every
`REPORT` and send a 3-line report (done + numbers / next / blocked). Additive backend changes only. Never touch S4
labels except in Q4. Set `T` = final presentation time (ask the user if unknown); freeze at **T − 90 min**.

## 0. Where we are (facts)
- Slit-lamp (SLID): internal test AUC 0.98 → **validated mode** for vision centres / eye camps / district hospitals.
- Phone: S4 (Brazil, sealed) 0.49 (model A), 0.59 with crop (G2). Style shortcut proven (stats-only probe 0.90 on S3).
  → **phone path = shadow mode** unless a model passes S4 ≥ 0.80.
- Backend v3 pushed: modes, trust gate, calibrated tiers, priority table. 120-image check: 2.5 % retake, 0 false refers, 31/32 caught.
- YOLO r1 eye found on 98.8 % of S4; r2 (flowers as non-eye) training. G3 segmenter better (S3 lesion IoU 0.08 → 0.70), waiting for the gate.
- Audit: 78 % of 24,057 public images rejected; phone pool ≈ S3 copies (58 independent pterygium), useful as negatives.

## 1. Frozen decisions
- S4 is opened **once** (Q4). Promotion threshold for phone: S4 AUC ≥ 0.80.
- Edge = **capture assist only** (quality checks + YOLO eye detector). Diagnosis stays server/doctor side.
- Photo and questionnaire combine by **rules** (tier table), not a fused model.
- **Dropped:** DINOv2 (C1), nasal–temporal asymmetry (tested, AUC ≈ 0.5), kyudi set (0 images), any new architecture.
- Beauty-stock pool normals: YOLO `eye` class only, never classifier negatives.

## 2. Queue (main session owns ML + backend; Session A2 does Q8 figures only)
| # | Item | Done when | |
|---|---|---|---|
| Q1 | YOLO r2 evaluation | flower + temple get no eye box; eye found ≥ 90 % on S4 and S3 | REPORT |
| Q2 | Export YOLO r2 → `frontend/public/models/eye_detector.onnx` (320 px), JS pre/post reference, parity on 20 imgs (box IoU ≥ 0.95), `docs/capture_assist_contract.md` (checks, thresholds, prompt keys) | pushed; frontend notified | REPORT |
| Q3 | Eye crops (r2) for all sources → C2 (EfficientNet-B2 @384, SLID + S3 + clean pool; clinical negatives; no beauty normals): leave-one-source-out (SLID / S3 / pool) + final all-source model; stats-only probe on its training data | LOSO table; C2 beats probe on each held-out source | REPORT |
| Q4 | **S4 once** for finalists A, G2, C2, C3 (YOLO conf) | one table; promote (≥ 0.80) or stay shadow | REPORT |
| Q5 | Integration: YOLO eye gate + crop; eye-size check in trust gate; G3 behind guards (mm only if classifier ≥ review AND YOLO lesion box overlaps; false-lesion rate on SLID + pool normals ≤ production); promoted model if Q4 passed | 6-image acceptance + 120-image table unchanged or better; pushed | REPORT |
| Q6 | **LimbusScan in the report** (from segmenter cornea + lesion mask): unwrapped strip image + d(θ) profile + max mm; crossing score as a *consistency* signal (disagreement → doctor review), evaluated on SLID test + S3/pool held-out | strip in API response + report; crossing AUC logged | REPORT |
| Q7 | **Sun-exposure score** (needs ICMR CSV at `ml/data/icmr/ICMR_Pterygium_Study_Data.csv`): protection-adjusted lifetime exposure per ICMR "Melbourne" formula (3 life periods; hours with headgear × 0.53, sunglasses × 0.21; check codebook), retrain risk LR, coefficient must rise with exposure; used only for `exposure_band` → follow-up interval | quintile odds-ratio table + new CV AUC; backward coefficient gone | REPORT |
| Q8 | **Evaluation + figures** (A2 builds figures in parallel from `preds/*.csv`): stress test re-run with the new gate; repeatability (same-eye SLID pairs → ±mm); camp-of-1,000 simulation (validated vs shadow); hero figures H1–H8 + `docs/figures/manifest.json` | figures pushed | REPORT |
| Q9 | **Freeze at T − 90 min**: bug fixes only; final `make_figures.py` run | | REPORT |

**If CSV is missing at T − 3 h:** skip Q7, keep current risk model, hide the outdoor-years factor from explanations.

## 3. Cut order if behind (cut from the top)
1. Q6 crossing-score evaluation (keep the strip image)
2. Q7
3. Repeatability (Q8)
4. G3 inside Q5 (keep production segmenter)
5. C2 in Q3 (A/G2 remain shadow models)
**Never cut:** Q1, Q2, Q4, the gate part of Q5, hero figures, demo rehearsal.

## 4. Frontend team (not Claude Code's files)
Capture assist UI (oval red/amber/green, brightness/blur/glare now, eye detector when Q2 lands, recorded voice clips
Hindi/Telugu/English, auto-capture, torch toggle) · result screen with `deployment_mode` + tier + reasons + LimbusScan
strip · camp view (field data-quality report + ranked worklist) · doctor referral packet · model-card page from `manifest.json`.

## 5. Demo (≈ 6 min) and slides
**Three live moments:** (1) vision-centre slit-lamp photo → Refer with overlay + LimbusScan strip + mm; (2) bad/non-eye
photo → "can't judge, retake" with capture prompts; (3) ASHA phone photo → shadow mode → sent to doctor, agreement counter.
**Slides:** problem → users → data (6 sources, 78 % rejected) → domain-shift finding + shortcut tests ("we don't trust our
own AUC") → architecture (Capture → Localise → Trust → Detect → Measure → Track → Prioritise → Explain) → results
(internal vs external, calibrated tiers, mm agreement, stress, camp simulation) → validated vs shadow deployment →
limitations → roadmap (field data flywheel, phone validation, native app).

## 6. Limitations (slide)
Slit-lamp training; phone accuracy not validated (shadow mode); no phone pinguecula data; SAM pseudo-masks for SLID
lesions; no patient IDs in SLID (proxy grouping); public sources of unclear provenance (audited); 32 internal test positives.
