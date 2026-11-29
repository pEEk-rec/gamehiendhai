# CareSync Eye - model scores (v2)

Generated from `backend/app/ml_models/pterygium_image_models.json` and `pterygium_risk_model.json` (trained 2026-11-28). Nothing here is hand-typed.

All image-model numbers are on the **held-out test fold (fold 0)**, never used for training or for choosing the threshold/epoch. Data: SLID slit-lamp photos, not phone photos.

## 1. Data

| Item | Value |
|---|---|
| Images | 2617 |
| Class: other | 2084 |
| Class: pinguecula | 370 |
| Class: pterygium | 163 |
| Look-alike groups (kept whole in one fold) | 289 |
| Near-duplicate pairs found | 94 |
| Pterygium images with pixel mask (SAM pseudo-mask) | 129 of 163 |
| Images missing anatomy labels | 44 |

| Fold | other | pinguecula | pterygium | total | role |
|---|---|---|---|---|---|
| 0 | 415 | 74 | 32 | 521 | test |
| 1 | 413 | 74 | 33 | 520 | validation |
| 2 | 421 | 74 | 33 | 528 | train |
| 3 | 420 | 74 | 34 | 528 | train |
| 4 | 415 | 74 | 31 | 520 | train |

## 2. Classifier (EfficientNet-B2, 352x264) - pterygium screening

| Metric | Value |
|---|---|
| Test images (pterygium / pinguecula / total) | 32 / 74 / 521 |
| Validation AUC (best epoch, used for model selection) | 0.9625 |
| Test AUC, pterygium vs rest | 0.9804 |
| Test AUC 95% CI (bootstrap) | 0.9387 - 1.0 |
| Test AUC, pterygium vs pinguecula only | 0.9742 |
| Brier score (pterygium) | 0.0091 |
| Chosen threshold (highest with val sensitivity >= 0.90) | 0.05 |


### Operating points (test fold)

| Threshold | Sensitivity | Specificity | PPV | NPV | Pinguecula FP rate | TP | FP | TN | FN |
|---|---|---|---|---|---|---|---|---|---|
| **0.05** (chosen) | 96.9% | 86.7% | 32.3% | 99.8% | 20.3% | 31 | 65 | 424 | 1 |
| 0.1 | 96.9% | 94.1% | 51.7% | 99.8% | 8.1% | 31 | 29 | 460 | 1 |
| 0.2 | 96.9% | 97.5% | 72.1% | 99.8% | 1.4% | 31 | 12 | 477 | 1 |
| 0.3 | 96.9% | 99.4% | 91.2% | 99.8% | 0.0% | 31 | 3 | 486 | 1 |
| 0.4 | 96.9% | 99.6% | 93.9% | 99.8% | 0.0% | 31 | 2 | 487 | 1 |
| 0.5 | 93.8% | 99.6% | 93.8% | 99.6% | 0.0% | 30 | 2 | 487 | 2 |
| 0.6 | 90.6% | 99.8% | 96.7% | 99.4% | 0.0% | 29 | 1 | 488 | 3 |
| 0.7 | 81.2% | 99.8% | 96.3% | 98.8% | 0.0% | 26 | 1 | 488 | 6 |


### Confusion matrix (argmax, rows = true, columns = predicted)

| true \ predicted | other | pinguecula | pterygium |
|---|---|---|---|
| other | 384 | 28 | 3 |
| pinguecula | 22 | 52 | 0 |
| pterygium | 2 | 0 | 30 |


## 3. Segmenter (U-Net / EfficientNet-B3, 512x384) - cornea, pupil, pterygium

| Metric | Value |
|---|---|
| Train / val / test images | 1547 / 514 / 512 |
| IoU - cornea | 0.9177 |
| IoU - pupil | 0.9084 |
| IoU - pterygium | 0.6865 |
| IoU note | pterygium reference = SAM pseudo-masks inside expert boxes (SLID) + manual masks (Roboflow, if used) |


### Grading and mm vs reference (test fold)

| Metric | Value |
|---|---|
| Pterygium test images graded (n) | 25 |
| Exact grade agreement | 52.0% |
| Within one grade | 100.0% |
| Encroachment MAE (mm) | 0.635 |
| Referral-threshold (2.5 mm) agreement | 80.0% |
| Reference | SLID anatomy + SAM pseudo-mask (approximate reference) |


## 4. Questionnaire risk model (logistic regression, ICMR-EYE SEE)

| Metric | Value |
|---|---|
| Training rows | 9860 |
| Baseline prevalence | 0.132 |


## 5. Training curves

### Classifier (best val AUC chosen)

| Epoch | Train loss | Val AUC |
|---|---|---|
| 1 | 3.36 | 0.7638 |
| 2 | 1.8583 | 0.8476 |
| 3 | 1.0667 | 0.8682 |
| 4 | 0.815 | 0.9005 |
| 5 | 0.6665 | 0.827 |
| 6 | 0.539 | 0.8894 |
| 7 | 0.52 | 0.9273 |
| 8 | 0.4636 | 0.9357 |
| 9 | 0.3809 | 0.9217 |
| 10 | 0.3843 | 0.9428 |
| 11 | 0.36 | 0.9222 |
| 12 | 0.3659 | 0.9158 |
| 13 | 0.34 | 0.9284 |
| 14 | 0.3224 | 0.9141 |
| 15 | 0.2995 | 0.9253 |
| 16 | 0.3047 | 0.9411 |
| 17 | 0.2691 | 0.9271 |
| 18 | 0.2874 | 0.941 |
| 19 | 0.2783 | 0.9408 |
| 20 | 0.2759 | 0.9587 |
| 21 | 0.2714 | 0.9624 |
| 22 | 0.2681 | 0.9588 |
| 23 | 0.2621 | 0.9601 |
| 24 | 0.2685 | 0.9569 |
| 25 | 0.2654 | 0.9625 |


### Segmenter (val IoU per class; epoch with best val pterygium IoU = 28)

| Epoch | Train loss | Val IoU background | Val IoU cornea | Val IoU pterygium | Val IoU pupil |
|---|---|---|---|---|---|
| 1 | 2.1848 | 0.8745 | 0.7085 | 0.0509 | 0.4917 |
| 2 | 0.8716 | 0.9567 | 0.8898 | 0.4404 | 0.8468 |
| 3 | 0.48 | 0.9577 | 0.8866 | 0.4179 | 0.8121 |
| 4 | 0.3802 | 0.9199 | 0.8494 | 0.1439 | 0.7981 |
| 5 | 0.3587 | 0.9593 | 0.8904 | 0.4381 | 0.833 |
| 6 | 0.2948 | 0.964 | 0.9032 | 0.6347 | 0.8642 |
| 7 | 0.276 | 0.9661 | 0.9108 | 0.4818 | 0.8829 |
| 8 | 0.2564 | 0.9658 | 0.9077 | 0.6316 | 0.8671 |
| 9 | 0.2256 | 0.9646 | 0.9123 | 0.5337 | 0.8865 |
| 10 | 0.2228 | 0.951 | 0.9073 | 0.2088 | 0.8817 |
| 11 | 0.2247 | 0.9572 | 0.8988 | 0.4449 | 0.8877 |
| 12 | 0.2028 | 0.9658 | 0.9128 | 0.5395 | 0.8822 |
| 13 | 0.1744 | 0.9662 | 0.9133 | 0.6597 | 0.8836 |
| 14 | 0.1875 | 0.968 | 0.9146 | 0.5856 | 0.8771 |
| 15 | 0.2112 | 0.9592 | 0.8894 | 0.5556 | 0.8459 |
| 16 | 0.21 | 0.9668 | 0.9117 | 0.4553 | 0.8761 |
| 17 | 0.1854 | 0.9685 | 0.9177 | 0.6068 | 0.8889 |
| 18 | 0.1868 | 0.9679 | 0.917 | 0.6331 | 0.8868 |
| 19 | 0.1856 | 0.968 | 0.9187 | 0.5625 | 0.8907 |
| 20 | 0.1673 | 0.9685 | 0.9198 | 0.5473 | 0.8917 |
| 21 | 0.1626 | 0.9692 | 0.9193 | 0.5978 | 0.8876 |
| 22 | 0.1626 | 0.9643 | 0.9108 | 0.5497 | 0.8857 |
| 23 | 0.1618 | 0.9665 | 0.9184 | 0.4388 | 0.8936 |
| 24 | 0.1941 | 0.9673 | 0.9139 | 0.5216 | 0.8786 |
| 25 | 0.1926 | 0.9677 | 0.919 | 0.4685 | 0.8866 |
| 26 | 0.1476 | 0.9686 | 0.9197 | 0.5938 | 0.8918 |
| 27 | 0.1212 | 0.9685 | 0.9186 | 0.6018 | 0.8887 |
| 28 | 0.1259 | 0.9695 | 0.9202 | 0.6958 | 0.8936 |
| 29 | 0.1256 | 0.9695 | 0.921 | 0.6153 | 0.8951 |
| 30 | 0.1124 | 0.9699 | 0.9212 | 0.6377 | 0.8929 |
| 31 | 0.1068 | 0.9702 | 0.921 | 0.6814 | 0.8911 |
| 32 | 0.1109 | 0.9699 | 0.9213 | 0.6351 | 0.8932 |
| 33 | 0.1048 | 0.9698 | 0.9221 | 0.6013 | 0.8967 |
| 34 | 0.1026 | 0.9698 | 0.922 | 0.6237 | 0.8963 |
| 35 | 0.1032 | 0.97 | 0.9219 | 0.6228 | 0.8949 |
| 36 | 0.1062 | 0.9697 | 0.9221 | 0.6222 | 0.8965 |
| 37 | 0.1026 | 0.9699 | 0.9219 | 0.6138 | 0.8955 |
| 38 | 0.1015 | 0.9699 | 0.922 | 0.6166 | 0.8952 |
| 39 | 0.1004 | 0.9696 | 0.9216 | 0.6127 | 0.8956 |
| 40 | 0.0978 | 0.9697 | 0.9217 | 0.6215 | 0.8957 |


## 6. Limitations (say these out loud)

- Trained on slit-lamp photos; field use is phone photos, so these numbers are an upper bound until validated on phone images.

- Only 32 pterygium test images: the sensitivity estimate is coarse (1 miss = 3 points). Use the CI, not the point value.

- Pterygium reference masks are SAM pseudo-masks inside expert boxes; grading/mm agreement is against this approximate reference, on only n=25 images.

- PPV is low (32%) at the chosen 0.05 threshold; it rises with the threshold (see operating points) at some cost in sensitivity.

- SLID has no patient IDs; leakage is controlled by a grouped proxy split, not a true patient split.
