"""
G3 acceptance test. Held-out lesion IoU (S2 / S3 clusters never used for training or epoch selection) and SLID sealed-test-fold IoU for the
cornea / pupil / lesion, for one segmenter ONNX. Run for production and for G3, then apply the rule:
   lesion IoU on S2/S3 held-out up >= 0.05  AND  SLID cornea IoU and pupil IoU each down <= 0.01.

  ml/.venv/Scripts/python -I ml/v3/eval_seg_external.py --seg <onnx> --name prod|g3  -> docs/results/seg_eval_<name>.json
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[2]
G3, V2 = ROOT / "ml/data/v3_g3", ROOT / "ml/data/v2"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def predict(sess, path: Path) -> np.ndarray:
    img = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
    x = ((cv2.resize(img, (512, 384), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
    return sess.run(None, {"image": x})[0][0].argmax(0)


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--seg", required=True); ap.add_argument("--name", required=True); a = ap.parse_args()
    sess = ort.InferenceSession(a.seg, providers=["CPUExecutionProvider"])
    out: dict = {"model": a.name, "seg": a.seg}
    # external held-out lesions (hand-drawn masks)
    per = {"S2": [0, 0, []], "S3": [0, 0, []]}
    for r in csv.DictReader(open(G3 / "index.csv")):
        if r["fold"] != "-1" or r["kind"] != "pos":
            continue
        pred = predict(sess, G3 / "images" / f"{r['id']}.jpg") == 2
        gt = cv2.imread(str(G3 / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE) == 2
        i, u = int((pred & gt).sum()), int((pred | gt).sum())
        per[r["source"]][0] += i; per[r["source"]][1] += u; per[r["source"]][2].append(i / max(1, u))
    for s, (i, u, ind) in per.items():
        out[f"heldout_lesion_{s}"] = {"n": len(ind), "iou_pooled": round(i / max(1, u), 4), "iou_mean_per_image": round(float(np.mean(ind)), 4)}
    allI = sum(v[0] for v in per.values()); allU = sum(v[1] for v in per.values())
    out["heldout_lesion_all"] = {"n": sum(len(v[2]) for v in per.values()), "iou_pooled": round(allI / max(1, allU), 4)}
    # SLID sealed test fold (anatomy + SAM lesion), same protocol as training
    inter, union = np.zeros(4), np.zeros(4)
    for r in csv.DictReader(open(V2 / "index.csv")):
        if r["fold"] != "0" or not (r["has_anatomy"] == "1" or int(r["pterygium_px"]) > 0):
            continue
        pred = predict(sess, V2 / "images" / f"{r['id']}.jpg")
        gt = cv2.resize(cv2.imread(str(V2 / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE), (512, 384), interpolation=cv2.INTER_NEAREST)
        valid = gt != 255
        for c in range(4):
            p, t = (pred == c) & valid, (gt == c) & valid
            inter[c] += (p & t).sum(); union[c] += (p | t).sum()
    iou = inter / np.maximum(union, 1)
    out["slid_test_iou"] = {"cornea": round(float(iou[1]), 4), "lesion": round(float(iou[2]), 4), "pupil": round(float(iou[3]), 4)}
    # false lesions: images WITHOUT pterygium where the segmenter still outlines a lesion (>= 60 px, the grading threshold) -- tier rules use 'lesion found'
    def false_rate(items):
        px = [int((predict(sess, p) == 2).sum()) for p in items]
        return {"n": len(px), "pct_with_lesion_ge_60px": round(100 * float(np.mean([v >= 60 for v in px])), 1), "median_lesion_px": int(np.median(px))}
    slid_neg = [V2 / "images" / f"{r['id']}.jpg" for r in csv.DictReader(open(V2 / "index.csv")) if r["fold"] == "0" and r["label"] != "pterygium"]
    s3_neg = [G3 / "images" / f"{r['id']}.jpg" for r in csv.DictReader(open(G3 / "index.csv")) if r["fold"] == "-1" and r["kind"] == "neg"]
    out["false_lesions_slid_test_non_pterygium"] = false_rate(slid_neg)
    out["false_lesions_s3_heldout_non_pterygium"] = false_rate(s3_neg)
    (ROOT / "docs/results" / f"seg_eval_{a.name}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
