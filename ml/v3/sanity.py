"""
AUC sanity suite (final-build-plan §3 item 0): is the classifier's 0.98 real, or a shortcut?
CPU only (does not compete with G1 for the GPU).

  1. Shortcut probe: logistic regression on simple image statistics only (no lesion knowledge), same folds.
  2. Lesion-masked test: inpaint the SAM lesion mask on fold-0 positives; compare with a same-shape control mask
     placed elsewhere on the photo. Real signal => big drop for the lesion, small drop for the control.
  3. Stratified AUC by lesion-size tercile.
Not run here (need retraining / heat-maps): grouping stress test, pointing score.

  ml/.venv/Scripts/python ml/v3/sanity.py  -> docs/results/sanity_suite.json
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "ml/data/v2"
MODELS = ROOT / "backend/app/ml_models"
OUT = ROOT / "docs/results/sanity_suite.json"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def rgb(i: str) -> np.ndarray:
    return cv2.cvtColor(cv2.imread(str(DATA / "images" / f"{i}.jpg")), cv2.COLOR_BGR2RGB)


def stats(img: np.ndarray) -> np.ndarray:
    """Acquisition-style cues only: colour histograms, brightness, border brightness, black fraction, sharpness."""
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    h, w = g.shape
    f = [np.histogram(img[..., c], bins=8, range=(0, 256))[0] / g.size for c in range(3)]
    b = np.concatenate([g[: h // 10].ravel(), g[-h // 10:].ravel(), g[:, : w // 10].ravel(), g[:, -w // 10:].ravel()])
    return np.concatenate(f + [[g.mean() / 255, g.std() / 255, b.mean() / 255, (g < 12).mean(),
                                np.log1p(cv2.Laplacian(g, cv2.CV_64F).var())]])


def pterygium_prob(sess, img: np.ndarray) -> float:
    x = cv2.resize(img, (352, 264), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    x = ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
    z = sess.run(None, {"image": x})[0][0]
    e = np.exp(z - z.max())
    return float((e / e.sum())[2])


def main() -> None:
    rows = list(csv.DictReader(open(DATA / "index.csv")))
    for r in rows:
        r["fold"], r["px"] = int(r["fold"]), int(r["pterygium_px"])
        r["y"] = int(r["label"] == "pterygium")
    tr = [r for r in rows if r["fold"] >= 2]; te = [r for r in rows if r["fold"] == 0]
    out: dict = {}

    # 1. shortcut probe
    X = lambda rs: np.array([stats(rgb(r["id"])) for r in rs])  # noqa: E731
    Xtr, Xte = X(tr), X(te)
    sc = StandardScaler().fit(Xtr)
    clf = LogisticRegression(max_iter=2000, class_weight="balanced").fit(sc.transform(Xtr), [r["y"] for r in tr])
    yte = np.array([r["y"] for r in te])
    auc_stats = float(roc_auc_score(yte, clf.predict_proba(sc.transform(Xte))[:, 1]))
    out["shortcut_probe"] = {"auc_image_statistics_only": round(auc_stats, 4), "n_features": int(Xtr.shape[1]),
                             "reading": "chance = 0.5; a high value would mean photos differ by acquisition cues, not lesion"}

    # 2. lesion-masked test (fold-0 positives that have a SAM mask)
    sess = ort.InferenceSession(str(MODELS / "pterygium_classifier.onnx"), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(0)
    base, masked, control = [], [], []
    for r in te:
        if not (r["y"] and r["px"] > 0):
            continue
        img = rgb(r["id"])
        m = (cv2.imread(str(DATA / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE) == 2).astype(np.uint8)
        m = cv2.dilate(m, np.ones((9, 9), np.uint8))
        ys, xs = np.nonzero(m)
        dy, dx = int(rng.integers(-img.shape[0] // 3, img.shape[0] // 3)), int(rng.integers(-img.shape[1] // 3, img.shape[1] // 3))
        yy, xx = np.clip(ys + dy, 0, img.shape[0] - 1), np.clip(xs + dx, 0, img.shape[1] - 1)
        mc = np.zeros_like(m); mc[yy, xx] = 1
        mc[m > 0] = 0  # control must not overlap the real lesion
        base.append(pterygium_prob(sess, img))
        masked.append(pterygium_prob(sess, cv2.inpaint(img, m * 255, 5, cv2.INPAINT_TELEA)))
        control.append(pterygium_prob(sess, cv2.inpaint(img, mc * 255, 5, cv2.INPAINT_TELEA)))
    b, m_, c_ = map(np.array, (base, masked, control))
    out["lesion_masked"] = {
        "n": len(b), "mean_p_original": round(float(b.mean()), 4),
        "mean_p_lesion_removed": round(float(m_.mean()), 4), "mean_p_control_region_removed": round(float(c_.mean()), 4),
        "frac_still_positive_at_0.5_original": round(float((b >= 0.5).mean()), 4),
        "frac_still_positive_at_0.5_lesion_removed": round(float((m_ >= 0.5).mean()), 4),
        "frac_still_positive_at_0.5_control_removed": round(float((c_ >= 0.5).mean()), 4),
        "reading": "if the score collapses only when the lesion is removed (not the control), the model is looking at the lesion",
    }

    # 3. AUC by lesion-size tercile (positives with mask vs all negatives in fold 0)
    p_te = np.array([pterygium_prob(sess, rgb(r["id"])) for r in te])
    pos = [(i, r["px"]) for i, r in enumerate(te) if r["y"] and r["px"] > 0]
    neg = [i for i, r in enumerate(te) if not r["y"]]
    px = np.array([v for _, v in pos]); cuts = np.percentile(px, [33.3, 66.7])
    strata = {}
    for name, sel in (("small", px <= cuts[0]), ("medium", (px > cuts[0]) & (px <= cuts[1])), ("large", px > cuts[1])):
        idx = [pos[k][0] for k in np.nonzero(sel)[0]]
        yy = np.r_[np.ones(len(idx)), np.zeros(len(neg))]
        strata[name] = {"n_pos": len(idx), "auc": round(float(roc_auc_score(yy, np.r_[p_te[idx], p_te[neg]])), 4)} if idx else None
    out["auc_by_lesion_size"] = strata
    out["auc_all_fold0_for_reference"] = round(float(roc_auc_score(yte, p_te)), 4)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
