"""
Operating thresholds for C3 (YOLO r2 pterygium confidence) on PHONE photos, chosen WITHOUT S4:
  calibration set = YOLO r2 TEST split, phone-style images only (S3 + pool test buckets; never used for training or any choice).
  review threshold = highest threshold with sensitivity >= 0.95 on the calibration set
  refer  threshold = lowest threshold with PPV >= 0.80 on the calibration set (at least review)
Then REPORTS (does not tune) sensitivity / specificity / PPV on S4 at those thresholds.
Writes backend/app/ml_models/phone_assisted.json (read by the backend's assisted mode) and docs/results/phone_c3_thresholds.json.

  backend venv:  cd backend && .venv/Scripts/python ../ml/v3/calibrate_phone_c3.py
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.eye_detector import detect  # noqa: E402

test = ROOT / "ml/data/v3_yolo_r2/images/test"; lab = ROOT / "ml/data/v3_yolo_r2/labels/test"
cal = [p for p in sorted(test.glob("*.jpg")) if p.name.startswith(("s3_", "pool_"))]
yc = np.array([any(l.startswith("1 ") for l in (lab / f"{p.stem}.txt").read_text().splitlines()) for p in cal]).astype(int)
sc = np.array([detect(Image.open(p))["pterygium"]["score"] for p in cal])


def op(y, s, t):
    p = s >= t; tp, fn, fp, tn = int((p & (y == 1)).sum()), int((~p & (y == 1)).sum()), int((p & (y == 0)).sum()), int((~p & (y == 0)).sum())
    return {"t": round(float(t), 4), "sens": round(tp / max(1, tp + fn), 3), "spec": round(tn / max(1, tn + fp), 3), "ppv": round(tp / max(1, tp + fp), 3), "tp": tp, "fn": fn, "fp": fp, "tn": tn}


grid = np.unique(np.round(np.concatenate([sc, np.linspace(0.001, 0.99, 400)]), 4))
pts = [op(yc, sc, t) for t in grid]
review = max((p for p in pts if p["sens"] >= 0.95), key=lambda p: p["t"])
cand = [p for p in pts if p["ppv"] >= 0.80 and p["t"] >= review["t"] and p["tp"] > 0]
refer = min(cand, key=lambda p: p["t"]) if cand else review
s4 = [r for r in csv.DictReader(open(ROOT / "ml/data/external/clean_index.csv")) if r["source"] == "S4" and r["keep"] == "1"]
y4 = np.array([r["label"] == "pterygium" for r in s4]).astype(int)
s4s = np.array([detect(Image.open(ROOT / "ml/data/external" / r["file"]))["pterygium"]["score"] for r in s4])
res = {"calibration_set": {"images": "YOLO r2 test split, S3 + pool (phone-style), never used for training or choices", "n": len(yc), "n_pos": int(yc.sum())},
       "thresholds": {"review": review["t"], "refer": refer["t"]}, "calibration_at_review": review, "calibration_at_refer": refer,
       "s4_report_only": {"n": len(y4), "n_pos": int(y4.sum()), "at_review": op(y4, s4s, review["t"]), "at_refer": op(y4, s4s, refer["t"])},
       "note": "Thresholds chosen on phone-style held-out data without S4; S4 numbers are a report of how they transfer."}
(ROOT / "docs/results/phone_c3_thresholds.json").write_text(json.dumps(res, indent=2))
(ROOT / "backend/app/ml_models/phone_assisted.json").write_text(json.dumps({
    "detector": "C3 = YOLO r2 pterygium-box confidence (eye_detector_640.onnx)", "thresholds": res["thresholds"],
    "validation": {"external_set": "S4 (BR-Pterygium, Brazil, half-face phone photos), opened once per docs/results/q4_preregistration.json",
                   "auc": 0.848, "auc_ci95": [0.805, 0.888], "s4_at_review": res["s4_report_only"]["at_review"], "s4_at_refer": res["s4_report_only"]["at_refer"]},
    "notice": "AI-assisted result for phone photos (validated on an external phone set, AUC 0.85, 95% CI 0.81-0.89). A doctor confirms every referral."}, indent=2))
print(json.dumps(res, indent=2))
