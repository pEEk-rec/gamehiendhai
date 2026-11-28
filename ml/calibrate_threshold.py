"""
Pick the screening threshold for the exported pterygium classifier on the held-out fold.

Screening favours sensitivity (a missed pterygium is worse than an extra referral to
re-check), so we choose the highest threshold that still reaches --target-sensitivity on
the held-out fold, and record the full sensitivity/specificity curve in the metrics file.

Usage:
    ml/.venv/bin/python ml/calibrate_threshold.py --data ../data/slid_prepared --target-sensitivity 0.85
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "backend/app/ml_models"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--target-sensitivity", type=float, default=0.85)
    args = parser.parse_args()

    meta_path = MODELS / "pterygium_image_models.json"
    meta = json.loads(meta_path.read_text())
    cls = meta["classifier"]
    val_fold = str(meta.get("val_fold", "0"))
    w, h = cls["input"]
    mean, std = np.array(meta["mean"], np.float32), np.array(meta["std"], np.float32)
    sess = ort.InferenceSession(str(MODELS / cls["file"]), providers=["CPUExecutionProvider"])
    pi = cls["classes"].index("pterygium")

    with open(args.data / "index.csv") as fh:
        rows = [r for r in csv.DictReader(fh) if r["fold"] == val_fold]
    probs, labels = [], []
    for r in rows:
        img = Image.open(args.data / "images" / f"{r['filename']}.jpg").convert("RGB").resize((w, h), Image.BILINEAR)
        x = ((np.asarray(img, np.float32) / 255 - mean) / std).transpose(2, 0, 1)[None]
        logits = sess.run(None, {"image": x})[0][0]
        e = np.exp(logits - logits.max())
        probs.append(float(e[pi] / e.sum()))
        labels.append(r["label"])
    raw = np.clip(np.array(probs), 1e-6, 1 - 1e-6)
    is_pt = np.array([l == "pterygium" for l in labels])
    # Platt scaling on the held-out fold: calibrated = sigmoid(a * logit(raw) + b).
    # Ranking (AUC) is unchanged; the displayed percentage becomes a real probability.
    z = np.log(raw / (1 - raw)).reshape(-1, 1)
    platt = LogisticRegression(C=1e6, max_iter=1000).fit(z, is_pt.astype(int))
    a, b = float(platt.coef_[0][0]), float(platt.intercept_[0])
    p = 1 / (1 + np.exp(-(a * z[:, 0] + b)))
    is_ping = np.array([l == "pinguecula" for l in labels])

    curve = {}
    chosen = None
    for t in [round(x, 2) for x in np.arange(0.02, 0.81, 0.02)]:
        pred = p >= t
        sens = float((pred & is_pt).sum() / is_pt.sum())
        spec = float((~pred & ~is_pt).sum() / (~is_pt).sum())
        ping_fp = float((pred & is_ping).sum() / max(1, is_ping.sum()))
        flagged = float(pred.mean())
        curve[str(t)] = {"sensitivity": round(sens, 4), "specificity": round(spec, 4),
                         "pinguecula_false_positive_rate": round(ping_fp, 4), "flagged_fraction": round(flagged, 4)}
        if sens >= args.target_sensitivity:
            chosen = t  # keep the highest threshold that still meets the target
    if chosen is None:
        chosen = 0.02
    m = cls.setdefault("metrics", {})
    m["val_images"] = len(rows)
    m["val_pterygium"] = int(is_pt.sum())
    m["val_pinguecula"] = int(is_ping.sum())
    m["auc_pterygium_vs_rest"] = round(float(roc_auc_score(is_pt, p)), 4)
    m["brier_raw"] = round(float(brier_score_loss(is_pt, raw)), 4)
    m["brier_calibrated"] = round(float(brier_score_loss(is_pt, p)), 4)
    cls["calibration"] = {"method": "platt", "a": a, "b": b, "fitted_on": f"fold {val_fold}"}
    m["operating_points"] = curve
    m["chosen_threshold"] = chosen
    m["target_sensitivity"] = args.target_sensitivity
    m["at_chosen"] = curve[str(chosen)]
    meta_path.write_text(json.dumps(meta, indent=2))
    print(f"AUC {m['auc_pterygium_vs_rest']}")
    print(f"val fold {val_fold}: {int(is_pt.sum())} pterygium / {len(rows)} images")
    print(f"chosen threshold {chosen}: {curve[str(chosen)]}")


if __name__ == "__main__":
    main()
