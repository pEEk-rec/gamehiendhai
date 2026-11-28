"""
Pre-registered comparison (final-build-plan §4b decision rule): production model A vs candidate(s), judged on S4 (never trained on).
Reported side by side: S4 (judge), S4 with MediaPipe crop (max over detected eyes), S3 held-out clusters (G2's own source, images
already cropped by build_g2), S2 pterygium sensitivity (slit-lamp, never trained on).

  ml/.venv_mp/Scripts/python -I ml/v3/eval_models.py --models A=<onnx> G2=<onnx> ...  -> docs/results/model_comparison.json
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
from eye_crop import EyeCropper  # noqa: E402

EXT, G2 = ROOT / "ml/data/external", ROOT / "ml/data/v3_g2"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def prep(bgr):
    x = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (352, 264), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def ci(y, p, n=1000):
    rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], p[i]))
    return [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--models", nargs="+", required=True); a = ap.parse_args()
    models = {m.split("=")[0]: ort.InferenceSession(m.split("=", 1)[1], providers=["CPUExecutionProvider"]) for m in a.models}
    crop = EyeCropper()
    ext = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["keep"] == "1"]
    s4 = [r for r in ext if r["source"] == "S4"]; s2 = [r for r in ext if r["source"] == "S2"]
    s3h = [r for r in csv.DictReader(open(G2 / "index.csv")) if r["source"] == "S3" and r["fold"] == "-1"]
    sl0 = [r for r in csv.DictReader(open(G2 / "index.csv")) if r["source"] == "slid" and r["fold"] == "0"]
    P = lambda s, bgr: float(softmax(s.run(None, {"image": prep(bgr)})[0][0])[2])  # noqa: E731
    out: dict = {}
    for name, s in models.items():
        res = {}
        y4 = np.array([r["label"] == "pterygium" for r in s4]).astype(int)
        imgs4 = [cv2.imread(str(EXT / r["file"])) for r in s4]
        p_orig = np.array([P(s, im) for im in imgs4])
        crops = [crop.crop(im) for im in imgs4]
        p_crop = np.array([max(P(s, c["image"]) for c in cs) for cs in crops])
        is_c = np.array([cs[0]["method"] == "mediapipe" for cs in crops])
        res["S4_judge_original"] = {"auc": round(float(roc_auc_score(y4, p_orig)), 4), "ci95": ci(y4, p_orig)}
        res["S4_with_eye_crop"] = {"auc": round(float(roc_auc_score(y4, p_crop)), 4), "ci95": ci(y4, p_crop), "cropped_images": int(is_c.sum())}
        res["S4_cropped_subset"] = {"n": int(is_c.sum()), "n_pos": int(y4[is_c].sum()),
                                    "auc_original": round(float(roc_auc_score(y4[is_c], p_orig[is_c])), 4),
                                    "auc_crop": round(float(roc_auc_score(y4[is_c], p_crop[is_c])), 4)}
        y3 = np.array([r["label"] == "pterygium" for r in s3h]).astype(int)
        p3 = np.array([P(s, cv2.imread(str(G2 / "images" / f"{r['id']}.jpg"))) for r in s3h])
        res["S3_heldout_clusters"] = {"n": len(s3h), "n_pos": int(y3.sum()), "auc": round(float(roc_auc_score(y3, p3)), 4), "ci95": ci(y3, p3)}
        ping = np.array([r["label"] == "pinguecula" for r in s3h]); m = (y3 == 1) | ping
        res["S3_heldout_clusters"]["auc_vs_pinguecula"] = round(float(roc_auc_score(y3[m], p3[m])), 4)
        y0 = np.array([r["label"] == "pterygium" for r in sl0]).astype(int)
        p0 = np.array([P(s, cv2.imread(str(G2 / "images" / f"{r['id']}.jpg"))) for r in sl0])
        res["SLID_test_fold0"] = {"auc": round(float(roc_auc_score(y0, p0)), 4), "ci95": ci(y0, p0)}
        p2 = np.array([P(s, cv2.imread(str(EXT / r["file"]))) for r in s2])
        res["S2_slit_lamp_pterygium"] = {"n": len(s2), "mean_p": round(float(p2.mean()), 4), "frac_p_ge_0.5": round(float((p2 >= 0.5).mean()), 4),
                                         "frac_p_ge_0.26": round(float((p2 >= 0.26).mean()), 4)}
        out[name] = res
        print(name, json.dumps(res, indent=1), flush=True)
    (ROOT / "docs/results/model_comparison.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
