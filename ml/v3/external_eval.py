"""
External validation (final-build-plan §3 item 10): run a classifier (or an ensemble of ONNX classifiers) on the audited
external images (clean_index.csv, keep=1). Nothing here was trained on or used for any choice.

  ml/.venv/Scripts/python -I ml/v3/external_eval.py [--models a.onnx b.onnx ...] [--temperature T] [--name A_v2]
Default = production v2 classifier. Ensemble = mean of logits. Writes docs/results/external_<name>.json
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from scipy.special import softmax
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "ml/data/external"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def prep(path: Path) -> np.ndarray:
    img = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
    x = cv2.resize(img, (352, 264), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def auc_ci(y, p, n=1000, seed=0):
    rng = np.random.default_rng(seed); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], p[i]))
    return [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]


def at(y, p, t):
    pr = p >= t
    tp, fn, fp, tn = int((pr & (y == 1)).sum()), int((~pr & (y == 1)).sum()), int((pr & (y == 0)).sum()), int((~pr & (y == 0)).sum())
    return {"t": t, "sens": round(tp / max(1, tp + fn), 4), "spec": round(tn / max(1, tn + fp), 4), "ppv": round(tp / max(1, tp + fp), 4), "tp": tp, "fn": fn, "fp": fp, "tn": tn}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="*", default=[str(ROOT / "backend/app/ml_models/pterygium_classifier.onnx")])
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--thresholds", type=float, nargs="*", default=[0.05, 0.26, 0.5])
    ap.add_argument("--name", default="A_v2")
    a = ap.parse_args()
    sess = [ort.InferenceSession(m, providers=["CPUExecutionProvider"]) for m in a.models]
    rows = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["keep"] == "1"]
    P = []
    for r in rows:
        x = prep(EXT / r["file"])
        z = np.mean([s.run(None, {"image": x})[0][0] for s in sess], axis=0)
        P.append(softmax(z / a.temperature))
    P = np.array(P)
    for r, p in zip(rows, P): r["p"] = float(p[2])
    out: dict = {"model": a.name, "files": a.models, "temperature": a.temperature}
    for s in ("S4", "S3", "S2"):
        rs = [r for r in rows if r["source"] == s]
        y = np.array([r["label"] == "pterygium" for r in rs]).astype(int); p = np.array([r["p"] for r in rs])
        d = {"n": len(rs), "n_pterygium": int(y.sum()), "mean_p_pterygium": round(float(p[y == 1].mean()), 4)}
        if y.min() != y.max():
            d["auc"] = round(float(roc_auc_score(y, p)), 4); d["auc_ci95"] = auc_ci(y, p)
        d["operating_points"] = [at(y, p, t) for t in a.thresholds]
        if s == "S3":
            ping = np.array([r["label"] == "pinguecula" for r in rs])
            m = (y == 1) | ping
            d["auc_pterygium_vs_pinguecula"] = round(float(roc_auc_score(y[m], p[m])), 4)
            d["pinguecula_false_alarm_rate"] = [{"t": t, "rate": round(float((p[ping] >= t).mean()), 4)} for t in a.thresholds]
        out[s] = d
    (ROOT / "docs/results").mkdir(parents=True, exist_ok=True)
    (ROOT / f"docs/results/external_{a.name}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
