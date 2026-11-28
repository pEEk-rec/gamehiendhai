# Pterygium screening models

Models behind the ASHA portal (`/asha`). Trained artifacts are written to
`backend/app/ml_models/`; the backend only needs `onnxruntime`, `numpy` and `pillow`.

| Model | File | Trained on | Used for |
|---|---|---|---|
| Risk model (logistic regression) | `pterygium_risk_model.json` | ICMR-EYE SEE study, 9,869 rural adults 40+ | Questionnaire risk + exact per-factor explanation |
| Image classifier (MobileNetV3-small) | `pterygium_classifier.onnx` | SLID slit-lamp images (pterygium / pinguecula / other) | P(pterygium) + occlusion heatmap |
| Segmenter (LR-ASPP MobileNetV3) | `pterygium_segmenter.onnx` | SLID cornea, pupil and pterygium annotations | Grade 1-3 and encroachment in mm |

Metrics for each model are stored next to it in `pterygium_*.json` and shown in the app.

## Datasets

| Dataset | Licence | Status |
|---|---|---|
| ICMR pterygium study CSV, figshare [10.6084/m9.figshare.19626003](https://doi.org/10.6084/m9.figshare.19626003.v1) | CC BY 4.0 | Used. Same study as the 13.2% figure in the problem statement. |
| SLID, [github.com/xumingyu-hub/SLID](https://github.com/xumingyu-hub/SLID) (Front. Digit. Health 2025) | Not stated in the repo; confirm before redistribution | Used. 2,617 slit-lamp images, 163 with pterygium, ~420 pinguecula, cornea/pupil outlines. |
| Mendeley Eye Disease Image Dataset [s9bfhswzjb](https://data.mendeley.com/datasets/s9bfhswzjb/1) | CC BY 4.0 | **Not used.** Only 17 pterygium images, and its "Healthy" class is retinal fundus photos, so a model would learn "fundus vs. external eye". |
| Roboflow pterygium detection / segmentation | CC BY 4.0 | Not downloaded (needs a Roboflow API key). Good extra data for fine-tuning. |

## Reproduce

```bash
python3 -m venv ml/.venv
ml/.venv/bin/pip install pandas scikit-learn torch torchvision onnx onnxruntime pillow remotezip

# 1. risk model
curl -L -o ml/data/icmr.csv https://ndownloader.figshare.com/files/34859655
ml/.venv/bin/python ml/train_risk_model.py --csv ml/data/icmr.csv

# 2. image models (SLID images are a 720 MB Git LFS zip)
git clone https://github.com/xumingyu-hub/SLID ml/data/SLID   # Annotations.csv
curl -L -o ml/data/slid.zip https://media.githubusercontent.com/media/xumingyu-hub/SLID/main/Original_Slit-lamp_Images.zip
unzip -q ml/data/slid.zip -d ml/data/slid_images
ml/.venv/bin/python ml/prepare_slid.py --slid ml/data/SLID --images ml/data/slid_images --out ml/data/slid_prepared
ml/.venv/bin/python ml/train_image_models.py --data ml/data/slid_prepared
```

## How a screening is scored

1. **Data quality**: resolution, exposure, blur (Laplacian variance) and whether a cornea was found. Questionnaire values are range-checked, and missing answers are imputed with the population median, which the report states.
2. **Detection**: the classifier gives P(pterygium). Pinguecula is its own class because it's the commonest look-alike.
3. **Grade and size**: from the segmenter, the lesion tip's distance from the limbus toward the pupil gives Grade 1 (outer half), Grade 2 (past halfway) or Grade 3 (reaches the pupil). mm = depth / corneal radius × 5.85 mm (average corneal diameter 11.7 mm). The ASHA worker's own visual grade is also recorded, and the higher of the two is used.
4. **Severity**:
   - **high** (auto-referral): grade 3, or 3.5 mm or more, or more than 2.5 mm with blurred vision or measured growth.
   - **moderate**: grade 2, or more than 2.5 mm (SEED referable definition), or high progression likelihood.
   - **low**: an early lesion.
5. **Progression likelihood**: a transparent points score from published factors: extent, fleshy/active appearance, age under 50, sun hours, coastal residence, no sun protection, risk-model profile, and measured growth since the last screening of the same person and eye. It's a heuristic, not a validated model.
6. **Referral**: on high severity, the report is sent automatically to the nearest ophthalmologist (haversine distance from GPS, else the geocoded village, else the ASHA worker's location). It goes in-app (doctor dashboard → Eye Referrals), plus email and SMS when SMTP and Twilio are configured.

## Limitations (say this in the pitch)

- The image models are trained on **slit-lamp** photos with phone-style augmentation. They need validation on local smartphone field photos before clinical use.
- SLID pterygium labels are bounding boxes, so mm estimates are approximate (the box edge nearest the pupil is taken as the tip).
- SLID has no patient IDs. Folds are contiguous filename blocks to limit same-patient leakage, so treat the reported numbers as optimistic.
- The risk model's AUC is modest (~0.64). Questionnaire factors only shift risk; the photo carries most of the signal.
