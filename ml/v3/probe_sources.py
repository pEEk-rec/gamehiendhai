"""
Shortcut audit (figure H4): for each source, how well do photo STATISTICS ALONE (colour histograms, brightness, border brightness, black
and saturated fractions, sharpness) predict 'pterygium'? Within-source, group-aware CV (augmented copies / clusters stay together), so a
high AUC means the source's classes differ by how the photos were taken. Compared in the figure with the model's AUC on the same source.

  ml/.venv/Scripts/python -I ml/v3/probe_sources.py -> docs/results/probe_sources.json + preds/probe_stats_only.csv
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v3"))
from preds import save_preds  # noqa: E402

EXT, V2 = ROOT / "ml/data/external", ROOT / "ml/data/v2"


def stats(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY); h, w = g.shape
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    f = [np.histogram(img[..., c], bins=8, range=(0, 256))[0] / g.size for c in range(3)]
    f += [np.histogram(hsv[..., 0], bins=8, range=(0, 180))[0] / g.size, np.histogram(hsv[..., 1], bins=8, range=(0, 256))[0] / g.size]
    b = np.concatenate([g[:h // 10].ravel(), g[-h // 10:].ravel(), g[:, :w // 10].ravel(), g[:, -w // 10:].ravel()])
    return np.concatenate(f + [[g.mean() / 255, g.std() / 255, b.mean() / 255, (g < 12).mean(), np.log1p(cv2.Laplacian(g, cv2.CV_64F).var()), (g > 245).mean()]])


def probe(name: str, items: list[tuple[str, str, str, str]]) -> dict:
    """items: (id, label, group, path). Within-source 5-fold group CV, out-of-fold AUC of a stats-only logistic regression."""
    X = np.array([stats(cv2.imread(p)) for _, _, _, p in items]); y = np.array([int(l == "pterygium") for _, l, _, _ in items])
    groups = np.array([g for _, _, g, _ in items]); oof = np.zeros(len(y))
    for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=0).split(X, y, groups):
        sc = StandardScaler().fit(X[tr])
        oof[te] = LogisticRegression(max_iter=3000, class_weight="balanced").fit(sc.transform(X[tr]), y[tr]).predict_proba(sc.transform(X[te]))[:, 1]
    rng = np.random.default_rng(0); v = []
    for _ in range(500):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], oof[i]))
    auc = float(roc_auc_score(y, oof))
    rows = [{"id": f"{name}:{Path(p).name}", "source": name, "label": l, "variant": "stats_only_oof", "model": "stats_only", "raw_score": float(s)}
            for (i, l, g, p), s in zip(items, oof)]
    return {"n": len(y), "n_pos": int(y.sum()), "auc": round(auc, 4), "ci95": [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)], "_rows": rows}


def main() -> None:
    out, all_rows = {}, []
    slid = [(r["id"], r["label"], r["group"], str(V2 / "images" / f"{r['id']}.jpg")) for r in csv.DictReader(open(V2 / "index.csv")) if r["source"] == "slid"]
    ci = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["keep"] == "1"]
    sets = {"SLID": slid,
            "S3": [(r["file"], r["label"], r["cluster"], str(EXT / r["file"])) for r in ci if r["source"] == "S3"],
            "S4": [(r["file"], r["label"], r["cluster"], str(EXT / r["file"])) for r in ci if r["source"] == "S4"]}
    for name, items in sets.items():
        res = probe(name, items); all_rows += res.pop("_rows"); out[name] = res
        print(name, res, flush=True)
    (ROOT / "docs/results/probe_sources.json").write_text(json.dumps(out, indent=2))
    save_preds("probe_stats_only", all_rows)


if __name__ == "__main__":
    main()
