# HANDOFF — CareSync Eye (DataNyx'26, PS 1503 Pterygium) — 28 Nov 2026, 14:30 IST

Read this first. Written by the cloud Claude session that set up the repo; local Claude Code continues from here.

## Machine
Windows, RTX 4050 6 GB (driver 596.56, CUDA 13.2), 16 GB RAM, Python 3.11 at `D:\Academics\softdowns\python.exe`
(`py -3.11`), git 2.54, Node 24, Docker 29.8. Internet is SLOW (~25 kB/s measured by pip) — avoid big downloads.

## Where things are
- Repo: `D:\Academics\7thSEM\H\datanyx\gamehiendhai` (shallow copy of github.com/pEEk-rec/gamehiendhai @ 4688a9a)
- Stage-1 setup script: `D:\Academics\7thSEM\H\datanyx\run\01_setup.bat`, log in `run\logs\01_setup.log`
  It creates `ml\.venv` (py 3.11), installs CUDA torch (cu128) + libs, downloads SLID labels, ICMR CSV,
  SLID images (720 MB zip -> `ml\data\slid_images`), then runs `ml\prepare_slid.py`.
  As of 14:28 it was downloading torch (2.75 GB). If it is too slow, change network (phone hotspot) and rerun the .bat — every step is skip-if-done.
- `_tmp\` and `run\00_diag.bat` next to the repo are leftovers; delete them.
- If `git status` shows every file modified: `git config core.fileMode false`.

## What already existed in the repo (teammate's commit)
- ASHA portal (/asha screen, screenings, dashboard) + doctor /eye-referrals; backend `app/services/eye_screening_service.py`
  (quality gate, risk score, image analysis via ONNX, grading, progression points heuristic, severity, nearest-doctor referral, report).
- Risk model TRAINED on real ICMR CSV (`backend/app/ml_models/pterygium_risk_model.json`, n=9,860, CV AUC 0.644).
- `pterygium_grading.py`: grade 1–3 + encroachment mm from a label map (0 bg,1 cornea,2 pterygium,3 pupil).
- v1 image trainer `ml/train_image_models.py` (MobileNetV3 classifier + LR-ASPP segmenter). **Image models were never trained** (no .onnx).

## What the cloud session changed / added
1. **Bug fix (`ml/prepare_slid.py`)**: SLID zip contains `__MACOSX/` with 2,617 junk files sharing real filenames; the
   name->path map could pick junk. Now filtered. Same filter in v2 scripts.
2. **New `ml/v2/` pipeline** (same backend ONNX contract: input name `image`, classifier -> logits, segmenter -> softmax probs (1,4,H,W), sizes in meta JSON):
   - `build_dataset.py` — SLID -> 512x384 images + masks. Pterygium BOXES become IGNORE (255) unless a pseudo-mask exists
     (v1 painted the whole box as pterygium -> rectangles -> grade/mm overshoot). Pinguecula pixels = hard negatives.
     Leak-aware folds: StratifiedGroupKFold(5) over groups = perceptual-hash near-duplicates (dist<=3) UNION 8-file
     filename blocks UNION look-alike neighbouring files (dist<=10). SLID files are sorted by disease, so v1's 40-file blocks
     put all 163 pterygium images in only 10 groups. v2: 289 groups, largest 40, ~32 pterygium / 74 pinguecula per fold.
     fold0 = TEST, fold1 = VAL, folds2-4 = TRAIN. Writes `data_report.json` (for the Data & Model page).
   - `sam_pseudo_masks.py` — SAM 2.1-b (ultralytics, `sam2.1_b.pt` 154 MB auto-download) turns SLID pterygium boxes into
     pseudo-masks (box prompt + negative point on pupil). Rejects masks covering <8% or >75% of box, hugging >=3 box edges,
     or >60% of cornea. On 40 images: 29 accepted. Visual check: lesion head on cornea plausible; outer edge still box-cut.
     The cloud session was generating masks for all 163 images; if they don't arrive in `ml\data\sam_masks`, run it locally (GPU, ~2 min).
   - `train_v2.py` — classifier timm EfficientNet-B2 @352x264 (3 classes other/pinguecula/pterygium), segmenter smp U-Net
     EfficientNet-B3 @512x384 (CE ignore=255 + Dice). AMP. Threshold chosen on VAL (highest with sens>=0.90), all metrics
     reported on TEST with bootstrap CI, pinguecula FP rate, 3x3 confusion, ROC/PR points, grading agreement + mm MAE.
     Exports ONNX + checks torch-vs-onnx diff, writes `backend/app/ml_models/pterygium_image_models.json` (backend-compatible + extra metrics).
     Smoke test (CPU, 200 rows) was in progress at handoff — run a 1-epoch smoke test first locally.

## Commands (after stage 1 finished)
```
cd D:\Academics\7thSEM\H\datanyx\gamehiendhai
ml\.venv\Scripts\pip install ultralytics
ml\.venv\Scripts\python ml\v2\sam_pseudo_masks.py --slid ml\data\SLID --images ml\data\slid_images --out ml\data\sam_masks
ml\.venv\Scripts\python ml\v2\build_dataset.py --slid ml\data\SLID --images ml\data\slid_images --sam ml\data\sam_masks --out ml\data\v2
ml\.venv\Scripts\python ml\v2\train_v2.py --data ml\data\v2 --cls-epochs 1 --seg-epochs 1 --limit 300   # smoke
ml\.venv\Scripts\python ml\v2\train_v2.py --data ml\data\v2                                             # full (~45-60 min)
```
If VRAM OOM: `--seg-bs 4`. If Windows dataloader issues: `--workers 0`.

## Next steps (priority)
- P0 Finish stage 1, SAM masks, v2 training; sanity-check metrics; start backend+frontend (`step.md`; bootstrap script is bash → run in Git Bash with Docker Desktop open).
- P1 "Data & Model" page for judges: ICMR EDA (prevalence by region/age/outdoor years), data_report.json audit, model card
  (AUC+CI, operating points, pinguecula FP, IoU, grade agreement, mm MAE), limitations. Backend already serves `/asha/models`.
- P1 Optional Roboflow masks (needs login): `master-fokss/pterygium_segmentation` (531 imgs), `test-sthhn/eye_segment-0vipb`
  (pterygium + pinguecula masks). `build_dataset.py --coco <path to _annotations.coco.json>` already supports COCO exports.
- P2 Test 10–20 real phone photos (retake/abstain rate, failure gallery); seed one person with 2 visits to demo measured growth;
  hide blood/teleconsult/workflow from nav + landing.
- Don't: auth hardening, voice calls, new architectures.

## Honest limitations to say in the pitch
Slit-lamp training data vs phone field photos; pterygium reference masks are SAM pseudo-labels inside expert boxes;
no patient IDs in SLID (grouped proxy split); risk model AUC 0.64 (questionnaire only shifts risk; photo carries signal);
progression = transparent heuristic + measured change between visits, not a validated predictive model.
