"""
Session A step 1: temperature scaling + two thresholds + energy (OOD) threshold, from G1 out-of-fold logits.

Uses ONLY the early-stopping folds (1-4) for every choice. Fold 0 is scored at the end for reporting, never tuned on.
Works with however many G1 folds have finished (>=1), so it can run on fold 1 now and be re-run when G1 is done.

  ml/.venv/Scripts/python ml/v3/calibrate.py            -> ml/v3/runs/G1/calibration.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp, softmax
from sklearn.metrics import roc_auc_score

G1 = Path(__file__).resolve().parent / "runs" / "G1"
PT = 2  # pterygium class index (other, pinguecula, pterygium)


def nll(T: float, z: np.ndarray, y: np.ndarray) -> float:
    p = softmax(z / T, axis=1)
    return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-9, 1))))


def op(y_pt: np.ndarray, p: np.ndarray, t: float) -> dict:
    pred = p >= t
    tp, fn = int((pred & (y_pt == 1)).sum()), int((~pred & (y_pt == 1)).sum())
    fp, tn = int((pred & (y_pt == 0)).sum()), int((~pred & (y_pt == 0)).sum())
    return {"t": round(float(t), 4), "sens": round(tp / max(1, tp + fn), 4), "spec": round(tn / max(1, tn + fp), 4),
            "ppv": round(tp / max(1, tp + fp), 4), "tp": tp, "fn": fn, "fp": fp, "tn": tn}


def main() -> None:
    folds = sorted(int(d.name[4:]) for d in G1.glob("fold*") if (d / "logits.npz").exists())
    assert folds, "no finished G1 folds yet"
    L = [np.load(G1 / f"fold{k}" / "logits.npz") for k in folds]
    zo = np.concatenate([l["val_logits"] for l in L]); yo = np.concatenate([l["val_y"] for l in L])
    zt = np.mean([l["test_logits"] for l in L], axis=0); yt = L[0]["test_y"]  # ensemble of finished folds

    T = float(minimize_scalar(lambda t: nll(t, zo, yo), bounds=(0.3, 5.0), method="bounded").x)
    po, pt = softmax(zo / T, 1)[:, PT], softmax(zt / T, 1)[:, PT]
    ypo, ypt = (yo == PT).astype(int), (yt == PT).astype(int)

    grid = np.round(np.arange(0.02, 0.98, 0.01), 2)
    pts = [op(ypo, po, t) for t in grid]
    # review: most specific threshold that still catches >=95% of OOF pterygium
    review = max((p for p in pts if p["sens"] >= 0.95), key=lambda p: (p["spec"], p["t"]))
    # refer: lowest threshold whose OOF PPV is >=0.80 (confident enough to act on)
    cand = [p for p in pts if p["ppv"] >= 0.80 and p["sens"] > 0]
    refer = min(cand, key=lambda p: p["t"]) if cand else max(pts, key=lambda p: p["sens"] + p["spec"])
    refer["t"] = max(refer["t"], review["t"])

    energy_o = -logsumexp(zo, axis=1)  # lower = more in-distribution
    energy_thr = float(np.percentile(energy_o, 95))  # keep 95% of in-distribution images

    out = {
        "temperature": round(T, 4), "val_prior": round(float(ypo.mean()), 4),
        "thresholds": {"review": review["t"], "refer": refer["t"]},
        "energy_threshold": round(energy_thr, 4),
        "ood_note": "energy = -logsumexp(raw logits); above threshold = less like the SLID training photos (95% of OOF images below it)",
        "source": {"folds": folds, "n_oof": int(len(yo)), "n_oof_pterygium": int(ypo.sum())},
        "oof_at_review": review, "oof_at_refer": refer,
        "brier_oof_before": round(float(np.mean((softmax(zo, 1)[:, PT] - ypo) ** 2)), 4),
        "brier_oof_after": round(float(np.mean((po - ypo) ** 2)), 4),
        "fold0_report_only": {
            "ensemble_of_folds": folds, "auc": round(float(roc_auc_score(ypt, pt)), 4),
            "at_review": op(ypt, pt, review["t"]), "at_refer": op(ypt, pt, refer["t"]),
            "brier_after": round(float(np.mean((pt - ypt) ** 2)), 4),
        },
    }
    (G1 / "calibration.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
