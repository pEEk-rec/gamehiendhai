"""
Calibration of the PRODUCTION classifier from its own fold-1 (validation) logits. G1's calibration.json was fitted on a different
model (G1 fold-1 checkpoint), so it is not applied to production; both are reported side by side.

  ml/.venv_mp/Scripts/python -I ml/v3/calibrate_prod.py  -> backend/app/ml_models/calibration.json (provisional)
fold 1 = the production model's early-stopping fold (slight optimism); fold 0 is scored for REPORTING only.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp, softmax
from sklearn.metrics import roc_auc_score
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from preds import save_preds  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DATA, MODELS = ROOT / "ml/data/v2", ROOT / "backend/app/ml_models"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
CLASSES = ["other", "pinguecula", "pterygium"]


def logits(sess, rows):
    out = []
    for r in rows:
        im = cv2.cvtColor(cv2.imread(str(DATA / "images" / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        x = ((cv2.resize(im, (352, 264), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        out.append(sess.run(None, {"image": x})[0][0])
    return np.array(out), np.array([CLASSES.index(r["label"]) for r in rows])


def op(y, p, t):
    pr = p >= t
    tp, fn, fp, tn = int((pr & (y == 1)).sum()), int((~pr & (y == 1)).sum()), int((pr & (y == 0)).sum()), int((~pr & (y == 0)).sum())
    return {"t": round(float(t), 4), "sens": round(tp / max(1, tp + fn), 4), "spec": round(tn / max(1, tn + fp), 4), "ppv": round(tp / max(1, tp + fp), 4), "tp": tp, "fn": fn, "fp": fp, "tn": tn}


def main() -> None:
    sess = ort.InferenceSession(str(MODELS / "pterygium_classifier.onnx"), providers=["CPUExecutionProvider"])
    rows_all = list(csv.DictReader(open(DATA / "index.csv")))
    zv, yv = logits(sess, [r for r in rows_all if r["fold"] == "1"])
    zt, yt = logits(sess, [r for r in rows_all if r["fold"] == "0"])
    nll = lambda T: float(-np.mean(np.log(np.clip(softmax(zv / T, 1)[np.arange(len(yv)), yv], 1e-9, 1))))  # noqa: E731
    T = float(minimize_scalar(nll, bounds=(0.3, 5.0), method="bounded").x)
    pv, pt = softmax(zv / T, 1)[:, 2], softmax(zt / T, 1)[:, 2]
    ypv, ypt = (yv == 2).astype(int), (yt == 2).astype(int)
    pts = [op(ypv, pv, t) for t in np.round(np.arange(0.02, 0.98, 0.01), 2)]
    review = max((p for p in pts if p["sens"] >= 0.95), key=lambda p: (p["spec"], p["t"]))
    cand = [p for p in pts if p["ppv"] >= 0.80 and p["sens"] > 0]
    refer = min(cand, key=lambda p: p["t"]) if cand else max(pts, key=lambda p: p["sens"] + p["spec"])
    refer = dict(refer); refer["t"] = max(refer["t"], review["t"])
    ev = -logsumexp(zv, axis=1)
    g1 = json.loads((ROOT / "ml/v3/runs/G1/calibration.json").read_text())
    out = {
        "provisional": True,
        "model": "pterygium_classifier.onnx (production, v2)",
        "temperature": round(T, 4), "val_prior": round(float(ypv.mean()), 4),
        "thresholds": {"review": review["t"], "refer": refer["t"]},
        "energy_threshold": round(float(np.percentile(ev, 99)), 4),  # trust gate: keeps 99% of in-distribution validation photos
        "energy_threshold_p95": round(float(np.percentile(ev, 95)), 4),
        "ood_note": "energy = -logsumexp(raw logits); above energy_threshold (99th pct of SLID validation photos) = unlike the training photos",
        "fitted_on": {"split": "SLID fold 1 (the model's early-stopping fold)", "n": int(len(yv)), "n_pterygium": int(ypv.sum()),
                      "caveat": "slit-lamp photos only; the model chose its best epoch on this fold, so operating points are slightly optimistic"},
        "oof_at_review": review, "oof_at_refer": refer,
        "fold0_report_only": {"auc": round(float(roc_auc_score(ypt, pt)), 4), "at_review": op(ypt, pt, review["t"]), "at_refer": op(ypt, pt, refer["t"])},
        "compare_G1_fold1_model_not_used": {"temperature": g1["temperature"], "thresholds": g1["thresholds"], "energy_threshold_p95": g1["energy_threshold"]},
    }
    (MODELS / "calibration.json").write_text(json.dumps(out, indent=2))
    # per-image predictions (fold 1 = calibration/early-stopping fold, fold 0 = sealed test, report-only) for the figures
    rows = []
    for fold, Z, Y, ids in (("1", zv, yv, [r["id"] for r in rows_all if r["fold"] == "1"]), ("0", zt, yt, [r["id"] for r in rows_all if r["fold"] == "0"])):
        for i, z, y in zip(ids, Z, Y):
            rows.append({"id": f"SLID:{i}", "source": "SLID", "label": CLASSES[y], "fold": fold, "variant": "calibration_fold" if fold == "1" else "test_fold0",
                         "model": "A", "raw_score": float(softmax(z)[2]), "p_cal": float(softmax(z / T)[2]), "energy": float(-logsumexp(z))})
    save_preds("calibration_slid_A", rows)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
