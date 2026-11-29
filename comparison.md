# Model scores: what each model got, and what the numbers mean

All numbers come from the files the app actually loads:
`backend/app/ml_models/pterygium_image_models.json` (image models) and
`backend/app/ml_models/pterygium_risk_model.json` (questionnaire model).
v1 numbers are from the same file before the v2 merge (commit `cf02870`).

**Contents:** [The three models](#the-three-models) · [v1 vs v2 at a glance](#v1-vs-v2-at-a-glance) · [Data](#1-data) · [Classifier](#2-classifier-is-there-a-pterygium) · [Segmenter](#3-segmenter-where-is-it-and-how-far-has-it-grown) · [Risk model](#4-risk-model-questionnaire) · [Glossary](#5-glossary-what-every-metric-means) · [Caveats](#6-caveats-read-before-quoting-a-number)

---

## The three models

| Model | Job in the app | Architecture | Trained on |
|---|---|---|---|
| **Classifier** | "Is there a pterygium in this photo?" (gives a probability) | EfficientNet-B2, 352×264 input | SLID slit-lamp photos |
| **Segmenter** | Draws cornea, pupil and growth; turns that into grade 1–3 and mm | U-Net with EfficientNet-B3 encoder, 512×384 input | SLID photos + SAM pseudo-masks |
| **Risk model** | Questionnaire risk (sun, age, area...) used in progression score | Logistic regression, 13 inputs | ICMR-EYE SEE study, 9,860 adults 40+ |

---

## v1 vs v2 at a glance

| | v1 (before merge) | v2 (in the app now) |
|---|---|---|
| Classifier architecture | MobileNetV3-small | EfficientNet-B2 |
| Classifier AUC, pterygium vs rest | 0.9446 | **0.9804** (95% CI 0.939–1.0) |
| AUC, pterygium vs pinguecula only | not measured | **0.9742** |
| Sensitivity at the chosen threshold | 0.893 (threshold 0.04) | **0.969** (threshold 0.05) |
| Specificity at the chosen threshold | 0.866 | **0.867** |
| Pinguecula wrongly flagged | 28% | **20%** |
| Segmenter | **missing** (training stopped at epoch 2, pterygium IoU ~0.18) | **trained**: pterygium IoU 0.687, cornea 0.918, pupil 0.908 |
| Grade / mm measurement | not available | available (see grading table) |
| How it was scored | validation fold, the same images used to choose the threshold | **held-out test fold**, never used for training, threshold or epoch choice |
| Data split | contiguous filename blocks | grouped by near-duplicate photos and look-alikes (stricter, less leakage) |

**In one line:** v2 catches more pterygium (31 of 32 test cases vs about 25 of 28 for v1) at the same false-alarm rate, adds the missing segmenter, and was scored more honestly.

> v1 and v2 were scored on different image sets, and v1's set was also used to tune it. That makes v1 look *better* than it would on a clean test, so the real improvement is at least as large as the table shows.

---

## 1. Data

**SLID slit-lamp dataset** (Xu et al., *Front. Digit. Health* 2025): 2,617 close-up eye photos.

| Class | Images | Share |
|---|---|---|
| other (normal / other conditions) | 2,084 | 79.6% |
| pinguecula (the common look-alike) | 370 | 14.1% |
| pterygium | 163 | **6.2%** |

Pterygium is rare in the data, which is why accuracy alone would be misleading (a model saying "no" every time is 94% accurate). That is why the metrics below are AUC, sensitivity and specificity.

**How the 5 folds were used (v2)**

| Fold | other | pinguecula | pterygium | total | used for |
|---|---|---|---|---|---|
| 0 | 415 | 74 | 32 | 521 | **test** (final scores) |
| 1 | 413 | 74 | 33 | 520 | validation (pick best epoch and threshold) |
| 2 | 421 | 74 | 33 | 528 | training |
| 3 | 420 | 74 | 34 | 528 | training |
| 4 | 415 | 74 | 31 | 520 | training |

**Data checks done before training**

| Check | Result | Why it matters |
|---|---|---|
| Near-duplicate photo pairs found | 94 | Kept in the same fold, so the model is never tested on a near-copy of a training photo |
| Groups kept whole in one fold | 289 (largest 40 photos) | Stops "same patient / same session" leaking between train and test |
| Pterygium photos with a pixel mask | 129 of 163 | Masks made by SAM 2.1 inside the experts' boxes; the other 34 have no mask |
| Photos missing anatomy (cornea/pupil) labels | 44 | Left out of segmenter training |

---

## 2. Classifier: is there a pterygium?

Scored on the **test fold**: 521 photos, of which 32 pterygium and 74 pinguecula.

### Headline scores

| Metric | Value | Plain meaning |
|---|---|---|
| AUC, pterygium vs rest | **0.9804** | Pick one pterygium photo and one non-pterygium photo at random: 98% of the time the model gives the pterygium photo the higher score |
| AUC 95% confidence interval | 0.939 – 1.0 | With only 32 positive cases, the true AUC could plausibly be anywhere in this range |
| AUC, pterygium vs pinguecula | **0.9742** | Same, but only against the hardest look-alike |
| Validation AUC (best epoch) | 0.9625 | Score on the validation fold; used only to pick which epoch to keep |
| Brier score | **0.0091** | Average squared error of the probabilities; 0 is perfect. Low = probabilities are well calibrated |
| Chosen threshold | **0.05** | Photos scoring ≥ 5% are flagged. Chosen on validation as the highest threshold still catching ≥ 90% of pterygium |

### At the chosen threshold (0.05), test fold

| | Model says pterygium | Model says no |
|---|---|---|
| **Really pterygium (32)** | 31 (true positive) | 1 (false negative) |
| **Really not (489)** | 65 (false positive) | 424 (true negative) |

| Metric | Value | Plain meaning |
|---|---|---|
| Sensitivity (recall) | **0.969** | Of real pterygium cases, 97% are caught (31 of 32) |
| Specificity | **0.867** | Of eyes without pterygium, 87% are correctly cleared |
| PPV (precision) | 0.323 | Of flagged photos, 32% really are pterygium. Low because the condition is rare and the threshold is set to catch nearly everything |
| NPV | **0.998** | If the model says "no", it is right 99.8% of the time |
| Pinguecula false-positive rate | 0.203 | 20% of pinguecula photos are wrongly flagged |

For a **screening** tool this trade is deliberate: missing a case (false negative) is worse than an extra referral the doctor dismisses (false positive).

### Other thresholds (test fold)

| Threshold | Sensitivity | Specificity | PPV | Pinguecula flagged | Missed cases |
|---|---|---|---|---|---|
| **0.05 (in use)** | 0.969 | 0.867 | 0.32 | 20.3% | 1 |
| 0.1 | 0.969 | 0.941 | 0.52 | 8.1% | 1 |
| 0.2 | 0.969 | 0.976 | 0.72 | 1.4% | 1 |
| 0.3 | 0.969 | 0.994 | 0.91 | 0% | 1 |
| 0.4 | 0.969 | 0.996 | 0.94 | 0% | 1 |
| 0.5 | 0.938 | 0.996 | 0.94 | 0% | 2 |
| 0.6 | 0.906 | 0.998 | 0.97 | 0% | 3 |
| 0.7 | 0.813 | 0.998 | 0.96 | 0% | 6 |

> **Worth knowing:** on the test fold, thresholds from 0.1 to 0.4 catch the same 31 of 32 cases with far fewer false alarms. But the threshold must be chosen on the validation fold, not the test fold, or the test score stops being honest. With only 33 pterygium in validation, it is worth re-checking the threshold choice on more data before changing it.

### Confusion matrix when the model just picks its top class

Rows = real class, columns = model's top guess.

| real ↓ / predicted → | other | pinguecula | pterygium |
|---|---|---|---|
| **other** (415) | 384 | 28 | 3 |
| **pinguecula** (74) | 22 | 52 | 0 |
| **pterygium** (32) | 2 | 0 | 30 |

Pterygium is rarely confused with anything. The main confusion is between "other" and pinguecula, which does not affect the referral decision.

### Training

25 epochs; validation AUC went from 0.764 (epoch 1) to 0.9625 (epoch 25, the kept epoch).

---

## 3. Segmenter: where is it, and how far has it grown?

Scored on the test fold (512 photos with anatomy labels).

### Pixel overlap (IoU)

| Region | IoU | Plain meaning |
|---|---|---|
| Cornea | **0.918** | The outline the model draws overlaps the reference outline by 92% |
| Pupil | **0.908** | 91% overlap |
| Pterygium | **0.687** | 69% overlap. Lower because the growth is small, has soft edges, and its reference outline is itself approximate (SAM pseudo-mask) |

Best validation epoch was 28 of 40 (validation IoU: cornea 0.920, pterygium 0.696, pupil 0.894).

### Grading (turning the outline into a grade and mm)

Only **25** test photos had enough labels to check grading, so treat these as rough.

| Metric | Value | Plain meaning |
|---|---|---|
| Exact grade agreement | 0.52 | Grade 1/2/3 matches the reference in 52% of cases |
| Within one grade | **1.00** | Never off by more than one grade |
| Encroachment error (MAE) | **0.635 mm** | On average the mm estimate is off by about 0.6 mm |
| Referral agreement (> 2.5 mm) | 0.80 | Agrees with the reference on "referable or not" in 80% of cases |

The reference itself is approximate (SLID anatomy + SAM masks), so part of this error belongs to the reference, not the model. This is also why the growth report says to read the **trend across visits**, not one change.

---

## 4. Risk model (questionnaire)

Logistic regression on the ICMR-EYE SEE study: 9,860 rural adults aged 40+, of whom **13.2%** had pterygium (20.2% coastal, 11.2% plains, 9.1% hilly). Scores are 5-fold cross-validated.

| Metric | Logistic regression (used) | Gradient boosting (compared) | Plain meaning |
|---|---|---|---|
| AUC | **0.644** | 0.618 | Only modestly better than chance (0.5). Questionnaire answers shift risk; the photo carries most of the signal |
| Brier score | 0.111 | 0.113 | Probability error; similar for both |
| Sensitivity, top 20% riskiest | 0.369 | 0.342 | Flagging the riskiest 20% of people catches 37% of cases |
| PPV, top 20% riskiest | 0.244 | 0.226 | 24% of that top-20% group has pterygium (vs 13.2% overall, so about 1.8× enrichment) |

The simpler logistic regression scored better *and* gives an exact, explainable effect per answer, so it is the one used.

**Risk bands used in the app:** moderate from 12.7%, high from 17.9% predicted risk.

**Effect of each answer** (odds ratio per 1 standard deviation; above 1 raises risk, below 1 lowers it):

| Factor | Odds ratio | Direction |
|---|---|---|
| Lives in a coastal area | 1.28 | ↑ |
| Age | 1.23 | ↑ |
| Hours outdoors per day | 1.19 | ↑ |
| Works mainly outdoors | 1.18 | ↑ |
| Cannot read or write | 1.18 | ↑ |
| Male | 1.15 | ↑ |
| Cooks with wood/biomass smoke | 1.10 | ↑ |
| Gritty / sandy feeling in eyes | 1.08 | ↑ |
| Blurred vision | 0.96 | ≈ |
| Smokes | 0.94 | ≈ |
| BMI 25 or more | 0.93 | ↓ |
| Years of outdoor work | 0.90 | ↓ (overlaps with age and outdoor work) |
| Lives in a hilly area | 0.82 | ↓ |

---

## 5. Glossary: what every metric means

| Metric | What it measures | Good value | Watch out for |
|---|---|---|---|
| **Sensitivity** (recall, true positive rate) | Of the people who really have it, how many the model catches | Close to 1. Most important for screening | Can always be pushed to 1 by flagging everyone, so read it with specificity |
| **Specificity** (true negative rate) | Of the people who don't have it, how many are correctly cleared | Close to 1 | Low specificity means many unnecessary referrals |
| **PPV** (precision) | Of the people flagged, how many really have it | Higher is better | Falls when a condition is rare, even for a good model |
| **NPV** | Of the people cleared, how many really are clear | Close to 1 | Rises when a condition is rare |
| **False positive / false negative** | Healthy eye flagged / real case missed | Few of both | In screening, a false negative is the costlier mistake |
| **Threshold** | The probability above which a photo is flagged | Depends on the goal | Lower = catch more cases but more false alarms |
| **AUC** (ROC AUC) | How well the model ranks positives above negatives, across *all* thresholds | 0.5 = coin flip, 0.7 fair, 0.8 good, 0.9+ excellent | Says nothing about which threshold to use |
| **95% confidence interval** | The range the true value probably lies in, given the sample size | Narrow | Wide when there are few positive cases (here, 32) |
| **Brier score** | Average squared gap between predicted probability and what happened | 0 is perfect | Low partly because most photos are easy negatives |
| **Calibration** | Whether "80%" really means right 80% of the time | Brier low, curve near diagonal | Uncalibrated scores still rank well (good AUC) but mislead as probabilities |
| **Confusion matrix** | Table of real class vs predicted class | Big numbers on the diagonal | Read the off-diagonal cells: they are the mistakes |
| **IoU** (intersection over union) | Overlap between the model's outline and the reference outline, divided by their combined area | 1 = perfect; above 0.5 is usually useful, above 0.8 very good | Harsh on small regions: a few pixels off matters more on a small growth |
| **MAE** (mean absolute error) | Average size of the error, in the measurement's own unit (mm here) | Close to 0 | One number; does not show whether the model over- or under-estimates |
| **Odds ratio** | How much one factor multiplies the odds of the condition | 1 = no effect | Adjusted for the other factors; not the same as "risk doubles" |
| **Cross-validation** | Train and test several times on different splits, then average | Stable across folds | Only as honest as the split (near-duplicates must stay together) |
| **Validation vs test fold** | Validation picks the epoch and threshold; test is touched once at the end | Report test numbers | A number measured on validation is optimistic |

---

## 6. Caveats (read before quoting a number)

1. **Slit-lamp photos, not phone photos.** All image models were trained and tested on clinic slit-lamp images (with phone-style augmentation). Field accuracy on ASHA smartphone photos is not yet measured and is likely lower. Validate on local phone photos before clinical use.
2. **Small numbers of positive cases.** 32 pterygium in test, 33 in validation, 25 grading checks. One case changes sensitivity by about 3 points.
3. **Approximate references.** Pterygium outlines are SAM pseudo-masks inside expert boxes, not hand-drawn masks, so IoU and mm errors partly reflect the reference.
4. **The risk model is weak (AUC 0.64).** It adjusts the progression score; it should never decide a referral on its own.
5. **Decision support, not diagnosis.** Final assessment is always by an ophthalmologist.
