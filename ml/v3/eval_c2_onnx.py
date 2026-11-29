"""
Score a trained C2 model from its exported ONNX (CPU) with the same test definition and outputs as train_c2.py.
Used for holdout=SLID, whose in-process evaluation crashed after training (device bug, since fixed).

  ml/.venv/Scripts/python -I ml/v3/eval_c2_onnx.py --holdout SLID
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from scipy.special import softmax
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v3"))
from preds import save_preds  # noqa: E402

CROPS = ROOT / "ml/data/v3_crops"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def auc_ci(y, s, n=500):
    y, s = np.asarray(y), np.asarray(s)
    rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], s[i]))
    return [round(float(roc_auc_score(y, s)), 4), round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--holdout", required=True); a = ap.parse_args()
    name = f"holdout_{a.holdout}"
    sess = ort.InferenceSession(str(ROOT / "ml/v3/runs/C2" / name / "classifier.onnx"), providers=["CPUExecutionProvider"])
    test = [r for r in csv.DictReader(open(CROPS / "index.csv")) if r["source"] == a.holdout]
    p = []
    for r in test:
        img = cv2.cvtColor(cv2.imread(str(CROPS / "images" / r["source"] / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        x = ((cv2.resize(img, (384, 288), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        p.append(float(softmax(sess.run(None, {"image": x})[0][0])[2]))
    p = np.array(p); y = np.array([r["label"] == "pterygium" for r in test]).astype(int)
    probe = json.loads((ROOT / "docs/results/probe_sources.json").read_text())
    prev = ROOT / "docs/results" / f"c2_{name}.json"
    res = json.loads(prev.read_text()) if prev.exists() else {"holdout": a.holdout}
    res["test"] = {a.holdout: {"n": len(y), "n_pos": int(y.sum()), "auc_ci95": auc_ci(y, p), "stats_only_probe_auc": probe.get(a.holdout, {}).get("auc")}}
    res["scored_from"] = "exported ONNX on CPU (eval_c2_onnx.py)"
    prev.write_text(json.dumps(res, indent=2))
    save_preds(f"c2_{name}", [{"id": f"{r['source']}:{r['id']}", "source": r["source"], "label": r["label"], "fold": r["fold"], "variant": name, "model": "C2",
                               "raw_score": float(pp), "eye_crop": r["method"]} for r, pp in zip(test, p)])
    print(json.dumps(res["test"], indent=2))


if __name__ == "__main__":
    main()
