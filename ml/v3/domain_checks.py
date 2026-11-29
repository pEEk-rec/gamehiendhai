"""
Why does model A fail on phone-style photos? Four checks on the audited external images (S3 kept, S4 kept), nothing tuned on them:
  1. eye crop (MediaPipe) then model A            -> AUC all (passthrough where no face), AUC on cropped-only subset, crop success %
  2. segmenter-based score (current segmenter)    -> AUC of 'pterygium px crossing the cornea' and 'pterygium area'
  3. per-class contact sheets for S3/S4           -> docs/results/contact_{S3,S4}_*.jpg (label sanity) ; shortcut probe is in sanity_suite.json
  4. trust gate: % of images above the energy threshold (threshold = 95th pct of energy on SLID fold-1 val images, same model)

  ml/.venv_mp/Scripts/python -I ml/v3/domain_checks.py   -> docs/results/domain_checks.json
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from scipy.special import logsumexp, softmax
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v3"))
from eye_crop import EyeCropper  # noqa: E402

EXT, SLID, MODELS = ROOT / "ml/data/external", ROOT / "ml/data/v2", ROOT / "backend/app/ml_models"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def prep(bgr: np.ndarray, w: int, h: int) -> np.ndarray:
    x = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def auc(y, s):
    y = np.asarray(y); s = np.asarray(s)
    return round(float(roc_auc_score(y, s)), 4) if len(set(y)) == 2 else None


def sheet(rows, path: Path, title: str, n=12):
    random.seed(3)
    sel = random.sample(rows, min(n, len(rows)))
    tiles = [cv2.resize(cv2.imread(str(EXT / r["file"])), (220, 220)) for r in sel]
    while len(tiles) % 6: tiles.append(np.zeros((220, 220, 3), np.uint8))
    img = np.vstack([np.hstack(tiles[i:i + 6]) for i in range(0, len(tiles), 6)])
    cv2.putText(img, title, (6, 22), 0, 0.7, (0, 0, 255), 2); cv2.imwrite(str(path), img)


def main() -> None:
    cls = ort.InferenceSession(str(MODELS / "pterygium_classifier.onnx"), providers=["CPUExecutionProvider"])
    seg = ort.InferenceSession(str(MODELS / "pterygium_segmenter.onnx"), providers=["CPUExecutionProvider"])
    crop = EyeCropper()
    logits = lambda bgr: cls.run(None, {"image": prep(bgr, 352, 264)})[0][0]  # noqa: E731

    # energy reference: SLID fold-1 (validation) images with the SAME model
    val = [r for r in csv.DictReader(open(SLID / "index.csv")) if r["fold"] == "1"]
    e_ref = np.array([-logsumexp(logits(cv2.imread(str(SLID / "images" / f"{r['id']}.jpg")))) for r in val])
    e_thr = float(np.percentile(e_ref, 95))

    rows = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["keep"] == "1" and r["source"] in ("S3", "S4")]
    out = {"energy_threshold_95pct_SLID_val": round(e_thr, 4)}
    per = {"S3": [], "S4": []}
    for r in rows:
        bgr = cv2.imread(str(EXT / r["file"]))
        z = logits(bgr)
        crops = crop.crop(bgr)
        zc = [logits(c["image"]) for c in crops]
        pc = [float(softmax(v)[2]) for v in zc]
        sp = seg.run(None, {"image": prep(bgr, 512, 384)})[0][0]
        lab = sp.argmax(0)
        cornea = ((lab == 1) | (lab == 3)).astype(np.uint8); pt = (lab == 2)
        found = cornea.sum() >= 0.02 * lab.size
        dil = cv2.dilate(cornea, np.ones((15, 15), np.uint8)).astype(bool)
        per[r["source"]].append({
            "y": int(r["label"] == "pterygium"), "label": r["label"], "p": float(softmax(z)[2]), "energy": float(-logsumexp(z)),
            "cropped": crops[0]["method"] == "mediapipe", "p_crop": max(pc), "energy_crop": float(min(-logsumexp(v) for v in zc)),
            "seg_area": float(pt.mean()), "seg_cross": float((pt & dil).sum() / max(1, cornea.sum())) if found else 0.0, "cornea_found": bool(found),
        })
    for s, L in per.items():
        y = [d["y"] for d in L]
        c = [d for d in L if d["cropped"]]
        ping = [d for d in L if d["label"] in ("pterygium", "pinguecula")]
        out[s] = {
            "n": len(L), "n_pterygium": int(sum(y)),
            "1_modelA_original_auc": auc(y, [d["p"] for d in L]),
            "1_crop_success_pct": round(100 * len(c) / len(L), 1),
            "1_modelA_crop_auc_all_with_passthrough": auc(y, [d["p_crop"] for d in L]),
            "1_modelA_original_auc_cropped_subset": auc([d["y"] for d in c], [d["p"] for d in c]) if c else None,
            "1_modelA_crop_auc_cropped_subset": auc([d["y"] for d in c], [d["p_crop"] for d in c]) if c else None,
            "1_cropped_subset_n_pos": int(sum(d["y"] for d in c)),
            "2_segmenter_cross_auc": auc(y, [d["seg_cross"] for d in L]),
            "2_segmenter_area_auc": auc(y, [d["seg_area"] for d in L]),
            "2_cornea_found_pct": round(100 * np.mean([d["cornea_found"] for d in L]), 1),
            "2_segmenter_cross_auc_pterygium_vs_pinguecula": auc([d["y"] for d in ping], [d["seg_cross"] for d in ping]) if s == "S3" else None,
            "4_pct_above_energy_threshold_original": round(100 * np.mean([d["energy"] > e_thr for d in L]), 1),
            "4_pct_above_energy_threshold_after_crop": round(100 * np.mean([d["energy_crop"] > e_thr for d in L]), 1),
            "4_mean_energy_vs_slid_val_mean": [round(float(np.mean([d["energy"] for d in L])), 3), round(float(e_ref.mean()), 3)],
        }
    (ROOT / "docs/results").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/results/domain_checks.json").write_text(json.dumps(out, indent=2))
    for s in ("S3", "S4"):
        for lab in sorted({r["label"] for r in rows if r["source"] == s}):
            sheet([r for r in rows if r["source"] == s and r["label"] == lab], ROOT / f"docs/results/contact_{s}_{lab}.jpg", f"{s} {lab}")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
