# Work queue (single ordered list). Source plans: final-build-plan.md + phone-gap plan. Updated 29 Nov ~04:25.

S4 stays sealed: reported once, at the end. Production models change only if their acceptance rule passes.
`REPORT` = stop and send the numbers before continuing.

| # | Item | Resource | Depends on | Done when | Report |
|---|---|---|---|---|---|
| 1 | Backend v3 wiring (modes, trust gate, calibrated tiers, borderline, crop) | CPU | - | 6 acceptance images sensible; **gate fixes pending**: non-eye photo passed, tiny phone crops -> retake | REPORT: 6 outputs + 120-image tier table |
| 2 | G3 segmenter (12 epochs, S2/S3 masks) | GPU | - | ends ~05:03; hard stop 05:15 | REPORT: held-out lesion IoU vs production, cornea/pupil drop; swap only if rule passes |
| 3 | Phone-pool audit (4 Roboflow sets) | CPU | zips in `ml/data/external/phone_pool/` | `clean_index_phone.csv` + `docs/results/phone_pool_audit.md`, deduped within, across and vs S4 | REPORT: counts per source and class, overlaps removed |
| 4 | YOLO eye + pterygium detector | GPU (after #2), **own venv** (ultralytics replaced CUDA torch last time) | #2, #3 | eye found on >= 90% of S3 and S4 | REPORT: eye-found rate on S3/S4 |
| 5 | Label cleaning on the pool (out-of-fold predictions, drop top ~5%) | CPU | #3 | counts dropped per source logged | REPORT: counts |
| 6 | Candidates C1 (DINOv2 + LR), C2 (EfficientNet-B2 @384 on YOLO eye crops, SLID+S3+cleaned pool, per-source balanced), C3 (YOLO pterygium conf), C4 (ensemble if it helps) | CPU / GPU | #3-#5 | each scored by leave-one-source-out AUC | REPORT: LOSO table |
| 7 | Select by mean leave-one-source-out AUC; **S4 once** | CPU | #6 | one S4 number per finalist | REPORT: S4 table + promote / stay-in-shadow call |
| 8 | Promote winner into shadow phone path; backend contract unchanged | CPU | #7 passes (S4 >= 0.80 to switch to assisted screening) | model files swapped, acceptance re-run | REPORT |

## Added 04:35 (phone-pool findings)
- Pool zips are at `ml/data/phone_pool/` (NOT `external/phone_pool/`): allwithouttestTow, Eye Disease Detection, SE_Mongta. `kyudi/eye-condision` has NOT landed. Tell A2 the real path.
- Pool = boxes (not masks), 5 classes {pterygium, cataract, stye, conjunctivitis, normal}, heavily augmented (SE_Mongta: 13.7k train files from ~3.6k originals). Pterygium boxes are tight lesion boxes; `normal` boxes are whole-eye boxes (usable as YOLO `eye` boxes).
- **Style confound:** `normal` images are mostly stock-style beauty close-ups, pterygium ones are clinical phone close-ups (finger on eyelid). Stats-only probe on S3 = AUC 0.90 (SLID 0.64), so G2's S3 0.986 is largely style. Rules for #6: negatives must be style-matched (cataract/stye/conjunctivitis from the same sources, not stock normals), train on tight eye crops, and **every candidate must beat the stats-only baseline on each held-out source** (shortcut gate) as well as leave-one-source-out AUC.
- Extras (cheap, no GPU): shortcut-audit slide; camp operational-impact simulation (prevalence 13.2% / 20.3%); ICMR gains chart; shadow-mode doctor-feedback endpoint + live shadow-accuracy counter; stress test (mandatory in final plan).

### Rules added 04:40 (user review)
- **YOLO `eye` = the visible eye opening, everywhere**: pool `normal` boxes, S3 `eye` masks, and for SLID the bbox of cornea + conjunctiva annotations (not cornea alone). Crop from the eye box with a fixed margin.
- **Group augmented copies with their original before any split** (SE_Mongta: 13.7k files from ~3.6k originals).
- **Style matching in YOLO too**: stock-beauty `normal` images are used for the `eye` class only; the pterygium class must see clinical-style negatives (cataract, stye, conjunctivitis from the same sources). Run the stats-only probe on YOLO's pterygium confidence.
- **Retry `kyudi/eye-condision` (Folder Structure)**: the only pool source with pinguecula (human task).
- **Camp simulation guard**: slit-lamp numbers apply to the validated path only; the phone path is simulated as shadow mode (everyone goes to doctor review) and shows the workload.
- Next numbers wanted: G3 lesion IoU vs production, YOLO eye-found rate on S3/S4, pool audit counts after grouping copies.

### Finding 05:00 (stress test)
Model A is robust to blur / low light / JPEG / glare (AUC >= 0.97 up to strong) but collapses when the eye is small in the frame (0.93 at 60% scale, 0.73 at 45%, 0.55 at 30%), and the trust gate flags only 0-3% of those photos (it flags 100% of blurred/dark ones the model could still read). => add an **eye-size check** to the trust gate once YOLO gives an eye box ("eye too small: move closer" below a measured fraction of the frame) and re-run the stress test; revisit the blur threshold (conservative).

Parked (not forgotten): stress test (mandatory in the final plan), repeatability, risk-model retrain, edge/PWA, G1 folds 2-4, fold-1 calibration refresh.
