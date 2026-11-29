"""
Calibrate the server eye gate (backend/app/services/eye_detector.py) on data the detector never trained on:
  real eyes  : YOLO r2 TEST split (S3, SLID, pool test buckets; flowers are only in train/val)
  non-eyes   : 400 Flowers102 photos NOT used as YOLO backgrounds + the sklearn flower / temple photos and 10 patches of each
Threshold = the highest eye-score threshold that keeps >= 98% of real eyes; report the non-eye acceptance at that threshold.
Writes backend/app/ml_models/eye_gate.json (read by the backend) and docs/results/eye_gate_calibration.json.

  backend venv:  cd backend && .venv/Scripts/python ../ml/v3/calibrate_eye_gate.py
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.eye_detector import detect  # noqa: E402

real = sorted((ROOT / "ml/data/v3_yolo_r2/images/test").glob("*.jpg"))
used = {p.name.replace("bg_flower_", "") for p in (ROOT / "ml/data/v3_yolo_r2/images").rglob("bg_flower_*.jpg")}
fl = [p for p in sorted((ROOT / "ml/data/neg_nonEye/flowers-102/jpg").glob("*.jpg")) if p.name not in used]
random.Random(0).shuffle(fl); fl = fl[:400]
sk = ROOT / "ml/.venv_mp/Lib/site-packages/sklearn/datasets/images"
non = [Image.open(p).convert("RGB") for p in fl]
rng = np.random.default_rng(3)
for nm in ("china.jpg", "flower.jpg"):
    im = Image.open(sk / nm).convert("RGB"); w, h = im.size; non.append(im)
    for _ in range(10):
        cw, ch = int(w * rng.uniform(0.4, 0.7)), int(h * rng.uniform(0.4, 0.7)); x0, y0 = int(rng.integers(0, w - cw)), int(rng.integers(0, h - ch))
        non.append(im.crop((x0, y0, x0 + cw, y0 + ch)))
s_real = np.array([detect(Image.open(p))["eye"]["score"] for p in real])
s_non = np.array([detect(im)["eye"]["score"] for im in non])
t = float(np.quantile(s_real, 0.02))  # keeps 98% of real eyes
res = {"real_eyes": {"n": len(s_real), "p1": round(float(np.quantile(s_real, 0.01)), 3), "p2": round(t, 3), "median": round(float(np.median(s_real)), 3)},
       "non_eyes": {"n": len(s_non), "median": round(float(np.median(s_non)), 3), "p95": round(float(np.quantile(s_non, 0.95)), 3), "max": round(float(s_non.max()), 3)},
       "eye_conf_threshold": round(t, 3), "real_eye_kept_pct": round(100 * float((s_real >= t).mean()), 1),
       "non_eye_accepted_pct": round(100 * float((s_non >= t).mean()), 1),
       "sklearn_flower_and_temple_accepted": int((s_non[-22:] >= t).sum()),
       "min_eye_width_frac": 0.35,
       "min_eye_width_note": "Eye box narrower than 35% of the photo -> 'move closer' (stress test: accuracy collapses when the eye is small; 15% of S4 photos fall below). PROVISIONAL."}
(ROOT / "backend/app/ml_models/eye_gate.json").write_text(json.dumps({k: res[k] for k in ("eye_conf_threshold", "min_eye_width_frac", "min_eye_width_note")} | {"calibration": "docs/results/eye_gate_calibration.json"}, indent=2))
(ROOT / "docs/results/eye_gate_calibration.json").write_text(json.dumps(res, indent=2))
print(json.dumps(res, indent=2))
