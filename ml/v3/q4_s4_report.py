"""
Q4: S4 (Brazil, sealed) opened ONCE for the finalists, following docs/results/q4_preregistration.json.
A and G2 are read from their earlier S4 predictions (ml/v3/preds/eval_A.csv, eval_G2.csv); C2-final and C3 are scored here for the first time.
  C2-final: ml/v3/runs/C2/holdout_none/classifier.onnx on the YOLO r2 eye crops of S4 (ml/data/v3_crops/images/S4)
  C3:       YOLO r2 best.pt, max pterygium-box confidence per full photo (0 if no box)
Writes docs/results/q4_s4_report.json and ml/v3/preds/q4_s4.csv.

  ml/.venv/Scripts/python -I ml/v3/q4_s4_report.py
"""
from __future__ import annotations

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
from preds import load_preds, save_preds  # noqa: E402

EXT, CROPS = ROOT / "ml/data/external", ROOT / "ml/data/v3_crops"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def auc_ci(y, s, n=1000):
    y, s = np.asarray(y), np.asarray(s); rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], s[i]))
    return [round(float(roc_auc_score(y, s)), 4), round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def main() -> None:
    pre = json.loads((ROOT / "docs/results/q4_preregistration.json").read_text())
    s4 = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["source"] == "S4" and r["keep"] == "1"]
    key = {Path(r["file"]).name: r for r in s4}
    y_by = {Path(r["file"]).name: int(r["label"] == "pterygium") for r in s4}
    res: dict = {"preregistration_commit": "5963f4c", "n": len(s4), "n_pos": int(sum(y_by.values())), "finalists": {}}
    # A and G2: earlier S4 predictions, reused
    for name, fname, variant in (("A", "eval_A", "original"), ("G2", "eval_G2", "eye_crop")):
        rows = [r for r in load_preds(fname) if r["source"] == "S4" and r["variant"] == variant]
        y = [y_by[r["id"].split(":", 1)[1]] for r in rows]; s = [r["raw_score"] for r in rows]
        res["finalists"][name] = {"auc_ci95": auc_ci(y, s), "input": variant, "scored": "earlier (reused)"}
    # C2-final on YOLO eye crops
    sess = ort.InferenceSession(str(ROOT / "ml/v3/runs/C2/holdout_none/classifier.onnx"), providers=["CPUExecutionProvider"])
    crop_rows = [r for r in csv.DictReader(open(CROPS / "index.csv")) if r["source"] == "S4"]
    out_rows, yc, sc = [], [], []
    for r in crop_rows:
        img = cv2.cvtColor(cv2.imread(str(CROPS / "images" / "S4" / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        x = ((cv2.resize(img, (384, 288)).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        p = float(softmax(sess.run(None, {"image": x})[0][0])[2]); yc.append(int(r["label"] == "pterygium")); sc.append(p)
        out_rows.append({"id": f"S4:{r['id']}", "source": "S4", "label": r["label"], "variant": "q4", "model": "C2-final", "raw_score": p, "eye_crop": r["method"]})
    res["finalists"]["C2-final"] = {"auc_ci95": auc_ci(yc, sc), "input": "YOLO r2 eye crop", "scored": "Q4 (first opening)"}
    # C3: YOLO r2 pterygium confidence on the full photo
    from ultralytics import YOLO
    m = YOLO(str(ROOT / "ml/v3/runs/YOLO/r2/weights/best.pt")); y3, s3 = [], []
    paths = [EXT / r["file"] for r in s4]
    for i in range(0, len(paths), 32):
        for r, pth in zip(m.predict([str(p) for p in paths[i:i + 32]], conf=0.01, imgsz=640, verbose=False, device=0), paths[i:i + 32]):
            c, s = r.boxes.cls.cpu().numpy().astype(int), r.boxes.conf.cpu().numpy()
            sc3 = float(s[c == 1].max()) if (c == 1).any() else 0.0
            y3.append(y_by[pth.name]); s3.append(sc3)
            out_rows.append({"id": f"S4:{pth.name}", "source": "S4", "label": key[pth.name]["label"], "variant": "q4", "model": "C3", "raw_score": sc3})
    res["finalists"]["C3"] = {"auc_ci95": auc_ci(y3, s3), "input": "full photo", "scored": "Q4 (first opening)"}
    res["stats_only_probe_within_S4"] = json.loads((ROOT / "docs/results/probe_sources.json").read_text())["S4"]["auc"]
    # pre-registered decision
    loso = {h: json.loads((ROOT / "docs/results" / f"c2_holdout_{h}.json").read_text())["test"][h] for h in ("SLID", "S3")}
    c2_beats = all(v["auc_ci95"][0] > v["stats_only_probe_auc"] for v in loso.values())
    cand = "C2-final" if c2_beats else "C3"
    auc = res["finalists"][cand]["auc_ci95"][0]
    res["decision"] = {"loso": {h: {"c2_auc": v["auc_ci95"][0], "probe_auc": v["stats_only_probe_auc"]} for h, v in loso.items()},
                       "c2_beats_probe_on_both_loso_folds": c2_beats, "preregistered_candidate": cand, "candidate_s4_auc": auc,
                       "promote_phone_path": bool(auc >= 0.80), "rule": pre["promotion_threshold"]}
    (ROOT / "docs/results/q4_s4_report.json").write_text(json.dumps(res, indent=2))
    save_preds("q4_s4", out_rows)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
