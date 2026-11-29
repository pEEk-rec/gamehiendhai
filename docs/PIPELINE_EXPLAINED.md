# CareSync Eye: what we are building and why

**DataNyx'26 · PS 1503: Early Screening for Pterygium in Outdoor Workers · Team BeyondMinus**
Status as of 28 Nov 2026, 15:20 IST

---

## 1. The problem in one paragraph

Pterygium is a wedge of tissue that grows from the white of the eye onto the cornea. UV exposure is the main cause, so outdoor workers (farmers, fishermen, labourers) are most at risk. In India, the ICMR-EYE SEE study found it in **13.2 %** of rural adults aged 40+, and in **20.3 %** in coastal areas. Early growths are mistaken for routine irritation, and villages rarely see an ophthalmologist, so it is caught late.

**Our answer:** an ASHA worker takes **one phone photo of the eye** and answers **a short questionnaire**. The system:
- checks the photo is usable
- detects pterygium and tells it apart from look-alikes
- measures how far it has grown onto the cornea
- estimates risk and progression
- refers the person to the nearest eye doctor when needed
- explains every decision.

It **supports** clinicians. It does not replace them.

---

## 2. The pipeline when a photo is uploaded (run time)

```
 ASHA worker: eye photo + questionnaire (age, outdoor work, hours in sun, region, symptoms...)
        │
        ▼
 ① DATA QUALITY GATE ............ rules: resolution, brightness, blur, contrast, eye found; answer range checks
        │  fail → "Retake photo" (the system refuses to guess)
        ▼
 ② DETECTION (classifier) ....... is this pterygium, pinguecula (look-alike) or other?
        │                          + heat-map showing which part of the photo drove the decision
        ▼
 ③ SEGMENTATION (segmenter) ..... outlines cornea, pupil and the pterygium, pixel by pixel
        ▼
 ④ GRADING (geometry) ........... how far the lesion tip has crossed the limbus toward the pupil
        │                          → Grade 1 / 2 / 3 and encroachment in mm (cornea ≈ 11.7 mm used as a ruler)
        ▼
 ⑤ RISK MODEL (questionnaire) ... ICMR-trained logistic regression → exposure risk + per-factor explanation
        ▼
 ⑥ PROGRESSION ................... transparent points score (size, age < 50, sun hours, coastal, no protection, risk)
        │                          + measured growth (mm) between visits of the same person
        ▼
 ⑦ SEVERITY + REFERRAL ........... Retake / Low / Moderate / High → auto-referral to the nearest eye doctor
                                   (distance from GPS), report to the doctor's "Eye Referrals" page
```

**Steps ①, ④, ⑤, ⑥ and ⑦ are already coded and working.** Steps ② and ③ are the empty boxes: the code to *run* them exists, but the **trained model files do not** yet. That is what we are doing now.

---

## 3. What already exists in the repo (teammate's work)

| Part | Where | Status |
|---|---|---|
| ASHA portal: screening form + photo, screenings list, dashboard | `frontend/app/(asha)/…` | ✅ built |
| Doctor "Eye Referrals" page | `frontend/app/(app)/eye-referrals` | ✅ built |
| Screening engine: quality gate, scoring, severity, referral, report | `backend/app/services/eye_screening_service.py` | ✅ built |
| Grading geometry (grade 1–3, mm) | `backend/app/services/pterygium_grading.py` | ✅ built |
| **Risk model** (questionnaire) | `backend/app/ml_models/pterygium_risk_model.json` | ✅ **trained** on real ICMR data |
| Image model training script (v1) | `ml/train_image_models.py` | ✅ code; ❌ never run |
| **Classifier + segmenter model files** (`.onnx`) | `backend/app/ml_models/` | ❌ **missing**, so the photo analysis is empty |
| Backend + DB + frontend run guide | `step.md` | ✅ (Docker Postgres, FastAPI, Next.js) |

---

## 4. Datasets: what, why, where, and how each feeds the pipeline

| Dataset | What it contains | Why we use it | Feeds which step | Where |
|---|---|---|---|---|
| **ICMR-EYE SEE / SURE RISK** (figshare 10.6084/m9.figshare.19626003, CC BY 4.0) | Real Indian population data, the *same study the problem statement quotes*: age, sex, region (plains / hilly / coastal), outdoor work years and hours, head-gear, smoking, cooking smoke, eye symptoms, visual acuity, **pterygium yes/no per eye** | Indian, rural, outdoor-exposure variables: exactly our target users | ⑤ Risk model, plus the EDA charts on the Data & Model page | `ml/data/icmr/icmr.csv` |
| **SLID** (Zhejiang Univ., Front. Digit. Health 2025; github.com/xumingyu-hub/SLID) | 2,617 slit-lamp eye photos from 1,119 patients. Labels: **cornea and pupil outlines** (~2,500 images), lesions as **boxes**: 163 pterygium, ~370 pinguecula images, other diseases | The only open dataset with pterygium, pinguecula *and* eye anatomy together | ② Classifier (labels) and ③ Segmenter (cornea / pupil outlines, lesion location) | `ml/data/SLID` (labels), `ml/data/slid_images` (720 MB) |
| **SAM 2.1 pseudo-masks** (we generate them) | SLID gives pterygium only as a *box*. SAM (Meta's "segment anything" model) is prompted with each box to outline the actual lesion inside it | Without real outlines the segmenter learns rectangles, and the grade and mm overshoot | ③ Segmenter's pterygium class | `ml/data/sam_masks` |
| *Optional:* **Roboflow** sets (`pterygium_segmentation` 531 images, `eye_segment` with pterygium + pinguecula outlines) | Hand-drawn lesion outlines | More and better lesion outlines | ③ Segmenter | needs a free Roboflow login to export |

**Rejected, and why (judges may ask):**
- **Mendeley "Eye Disease" dataset:** pterygium is mixed with *retina (fundus)* photos, so a model would learn "front-of-eye photo = pterygium", a shortcut.
- **EyeHealer:** good labels, but access is **by request only**.
- **Synthetic data:** not needed, because the real ICMR data exists.

---

## 5. Models: what, why, where, and how each contributes

### ⑤ Risk model (DONE)
- **What:** logistic regression on 13 field-collectable factors (age, region, outdoor work / years / hours, smoking, cooking smoke, gritty eyes, blurred vision…).
- **Why logistic regression:** each person's score breaks down *exactly* into per-factor contributions, which makes it explainable to an ASHA worker. Gradient boosting was tried and was not better (AUC 0.618 vs 0.644).
- **Trained on:** 9,860 ICMR participants. **CV AUC 0.644.** We say this is modest: the questionnaire only *shifts* risk, and the photo carries most of the signal.
- **Output:** risk band and the top reasons, which feed severity and progression.

### ② Classifier: "what is it?" (IN PROGRESS)
- **What:** EfficientNet-B2 (ImageNet-pretrained), 3 classes: **other / pinguecula / pterygium**.
- **Why a separate pinguecula class:** pinguecula is the commonest look-alike, and telling the two apart is the "mistaken for irritation" problem from the problem statement.
- **Trained on:** SLID images with heavy **phone-style augmentation** (blur, JPEG compression, colour shifts, noise, downscaling) to narrow the slit-lamp-vs-phone gap.
- **Screening threshold:** set for **≥ 90 % sensitivity**. Missing a case is worse than an extra referral.
- **Explainability:** occlusion heat-map (which part of the eye raised the probability).
- **File:** `backend/app/ml_models/pterygium_classifier.onnx`

### ③ Segmenter: "where is it and how big?" (IN PROGRESS)
- **What:** U-Net with an EfficientNet-B3 encoder. Every pixel is labelled **background / cornea / pterygium / pupil**.
- **Why:** grading needs the *lesion tip relative to the cornea and pupil*, not just a yes/no.
- **Trained on:** SLID cornea and pupil outlines plus SAM pterygium pseudo-masks. Pixels we are unsure about are marked **"ignore"** so the model is never taught wrong shapes.
- **Output:** feeds ④ Grading (grade 1–3, mm encroachment, referable if > 2.5 mm) and the overlay image the doctor sees.
- **File:** `backend/app/ml_models/pterygium_segmenter.onnx`

### SAM 2.1: helper only, not in the app
- Used **once, offline**, to turn SLID's boxes into lesion outlines for training.
- **Quality control:** outlines that fill the whole box, cover too little or too much of it, or swallow the cornea are **rejected**, and that box stays "ignore". In a 40-image check, 29 were accepted; the lesion head on the cornea looked right in most.

---

## 6. Why we changed the original training plan (v1 → v2)

| Issue found in v1 | Effect | v2 fix |
|---|---|---|
| The SLID zip has 2,617 junk `__MACOSX` files with the **same names** as the real images | Training could read junk files | Filtered out |
| SLID files are **sorted by disease**; v1 split them into 40-file blocks | All 163 pterygium images sat in only **10 groups**, so the test scores were unstable and optimistic | Groups = near-duplicate photos + 8-file blocks + look-alike neighbours → **289 groups**, about 32 pterygium and 74 pinguecula per fold |
| v1 painted the whole pterygium **box** as lesion | Segmenter learns rectangles, so grade and mm overshoot | Box = "ignore", except SAM's outline |
| The threshold was chosen and reported on the **same** data | Inflated numbers | Threshold chosen on the **validation** fold, numbers reported on an untouched **test** fold, with 95 % confidence intervals |
| Small models (MobileNetV3-small / LR-ASPP) | Lower accuracy | EfficientNet-B2 / U-Net-B3, still fast enough on CPU in the backend |

**Same plug:** v2 exports the exact file format the backend already expects, so no app code changes are needed.

---

## 7. How we measure (what judges will see)

- **Data quality report:** image counts per source and label, near-duplicates found, images missing anatomy labels, group sizes, class balance per fold.
- **Detection:** AUC with 95 % CI, sensitivity / specificity / PPV / NPV at the chosen threshold, **pinguecula false-alarm rate**, 3×3 confusion matrix, ROC and PR curves.
- **Segmentation:** IoU (overlap) for cornea, pupil and pterygium.
- **Grading:** exact-grade agreement, within-one-grade agreement, mm error, and agreement on the "> 2.5 mm, refer" decision.
- **Risk model:** AUC, Brier score, and how well the top-20 % flagged group captures cases.
- **Field realism:** retake / abstain rate on real phone photos, plus a gallery of failure cases.

---

## 8. Where we are right now

| Task | State |
|---|---|
| Repo cloned to `D:\Academics\7thSEM\H\datanyx\gamehiendhai` | ✅ |
| Datasets verified (ICMR real, SLID real, others checked or rejected) | ✅ |
| v2 data builder, SAM pseudo-mask script, v2 trainer written | ✅ (`ml/v2/`) |
| Split fixed and checked on the full SLID set (289 groups, balanced folds) | ✅ |
| SAM checked visually on 40 images | ✅ |
| Laptop setup `run\01_setup.bat` (Python env, CUDA PyTorch, data download) | ⏳ **slowed by internet (~25 kB/s); PyTorch is 2.75 GB** |
| SAM masks for all 163 images, smoke test, full training (RTX 4050) | ⏳ next, run by local Claude Code |
| Backend + frontend running end to end | ⏳ |
| Data & Model page | ⏳ |

---

## 9. The full plan from here

**Phase A: working demo first (about 1–2 h after PyTorch is installed)**
1. Start Postgres (Docker), the backend and the frontend; check the ASHA flow works with the questionnaire only.
2. Run SAM on all 163 images (~2 min on GPU), then build the v2 dataset.
3. Quick 1–2 epoch training → plug in → **a photo now goes through all steps end to end**.

**Phase B: real models (~1 h of GPU time)**
4. Full v2 training (classifier ~25 epochs, segmenter ~40 epochs) → replace the quick models.
5. Sanity-check the metrics and look at segmentation overlays.

**Phase C: what wins the data-science marks**
6. **Data & Model page:** ICMR charts (prevalence by region, age, outdoor years), the data quality report, the model scorecard, limitations.
7. **Phone-photo test:** 10–20 real phone photos → retake rate and a failure gallery.
8. **Progression demo:** one person seeded with 2 visits showing measured growth in mm.

**Phase D: polish and pitch**
9. Hide unrelated modules (blood, teleconsult, workflow builder) from the menu and landing page.
10. Demo script and deck; rehearse.

**Not doing:** auth hardening, voice calls, new model families.

---

## 10. Honest limitations (say these before the judges do)

1. **Camera gap:** trained on slit-lamp photos, used with phones. Augmentation narrows the gap but doesn't close it, so field validation is needed before clinical use.
2. **Pseudo-labels:** pterygium outlines come from SAM inside expert boxes, not hand-drawn by doctors, so grading accuracy is approximate.
3. **No patient IDs in SLID:** we use a grouped proxy split, so the numbers may still be slightly optimistic.
4. **Clinic data skews advanced:** very early lesions are under-represented, which is exactly where screening matters most.
5. **Risk model AUC 0.64:** the questionnaire alone is a weak predictor; it adjusts risk, it doesn't diagnose.
6. **Progression is not a validated predictive model:** it is a transparent points score plus *measured* change between visits. A real progression model needs longitudinal data; our visit tracking is how that data would be collected.

---

## 11. Likely mentor questions: short answers

- **"Why not just a classifier?"** Referral depends on *how far* the lesion has grown onto the cornea (> 2.5 mm), so we need segmentation and geometry.
- **"How do you avoid data leakage?"** Near-duplicate grouping, patient-proxy blocks, and an untouched test fold; the threshold is never tuned on the test fold.
- **"What happens with a bad photo?"** The quality gate says "retake" instead of guessing, and we report how often that happens.
- **"Why is your data Chinese slit-lamp and not Indian phone photos?"** It's the only open, labelled source. The risk model *is* Indian (ICMR). Each confirmed referral becomes a new labelled field photo for re-training.
- **"Who uses it, and who pays?"** ASHA workers and eye camps use it; district NHM or NGO outreach programmes pay; referrals go to district hospitals and teleophthalmology.
