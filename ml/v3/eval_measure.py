"""
Measurement check (figure H7): lesion size in mm and grade from a segmenter vs the reference, on the SLID test-fold photos that have
anatomy + a pterygium mask. Reference = SLID anatomy + SAM pseudo-mask through the same grading geometry (an APPROXIMATE reference:
SAM masks are not clinician drawings). Writes ml/v3/preds/measure_<name>.csv (mm = predicted, extra = reference as JSON).

  ml/.venv/Scripts/python -I ml/v3/eval_measure.py [--seg backend/app/ml_models/pterygium_segmenter.onnx] [--name prod]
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "ml/v3"))
from app.services.pterygium_grading import grade_from_label_map  # noqa: E402
from preds import save_preds  # noqa: E402

V2 = ROOT / "ml/data/v2"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seg", default=str(ROOT / "backend/app/ml_models/pterygium_segmenter.onnx"))
    ap.add_argument("--name", default="prod")
    a = ap.parse_args()
    sess = ort.InferenceSession(a.seg, providers=["CPUExecutionProvider"])
    rows, stats = [], []
    for r in csv.DictReader(open(V2 / "index.csv")):
        if r["fold"] != "0" or r["has_anatomy"] != "1" or int(r["pterygium_px"]) <= 0:
            continue
        img = cv2.cvtColor(cv2.imread(str(V2 / "images" / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        x = ((cv2.resize(img, (512, 384)).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        pred = sess.run(None, {"image": x})[0][0].argmax(0).astype(np.uint8)
        gt = cv2.imread(str(V2 / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE)
        gt = cv2.resize(gt, (512, 384), interpolation=cv2.INTER_NEAREST); gt[gt == 255] = 1
        gt_g, pr_g = grade_from_label_map(gt), grade_from_label_map(pred)
        if gt_g["grade"] is None:
            continue
        mm_ref, mm_pred = gt_g["encroachment_mm"] or 0.0, pr_g["encroachment_mm"] or 0.0
        rows.append({"id": f"SLID:{r['id']}", "source": "SLID", "label": r["label"], "fold": "0", "variant": "measurement_vs_reference", "model": a.name,
                     "mm": mm_pred, "grade": pr_g["grade"] or 0, "extra": json.dumps({"mm_ref": mm_ref, "grade_ref": gt_g["grade"]})})
        stats.append((mm_ref, mm_pred, gt_g["grade"], pr_g["grade"] or 0))
    ref, pr, gr, gp = map(np.array, zip(*stats))
    d = pr - ref
    print(f"{a.name}: n={len(d)} bias={d.mean():+.2f} mm, 95% limits of agreement [{d.mean() - 1.96 * d.std(ddof=1):+.2f}, {d.mean() + 1.96 * d.std(ddof=1):+.2f}] mm, "
          f"MAE={np.abs(d).mean():.2f} mm, exact grade={np.mean(gr == gp):.2f}, within one={np.mean(np.abs(gr - gp) <= 1):.2f}")
    print(save_preds(f"measure_{a.name}", rows))


if __name__ == "__main__":
    main()
