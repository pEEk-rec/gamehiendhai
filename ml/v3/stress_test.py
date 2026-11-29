"""
Stress test (final plan section 3 item 4): production model A on the sealed SLID test fold under 5 phone-style corruptions x 4 severities.
Subset for speed: all 32 test pterygia + 150 random test negatives (seeded). For each (corruption, level): AUC on all photos, share of photos the
(classifier-side) trust gate would send to 'retake' (quality check + energy score), and AUC on the photos the gate lets through.
The segmenter's cornea-found / one-blob checks are NOT included here (classifier-side gate only).

  cd backend && FOLLOW_UP_CRON_ENABLED=false .venv/Scripts/python ../ml/v3/stress_test.py
-> ml/v3/preds/stress_A.csv, docs/results/stress_test.json
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "ml/v3"))
from app.services.eye_screening_service import image_quality  # noqa: E402
from app.services import eye_detector  # noqa: E402
from preds import save_preds  # noqa: E402

V2 = ROOT / "ml/data/v2"
CAL = json.loads((ROOT / "backend/app/ml_models/calibration.json").read_text())
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
LEVELS = 5  # 0 = clean


def blur(img, k): return img if k == 0 else cv2.GaussianBlur(img, (0, 0), [0, 1, 2, 4, 8][k])
def lowlight(img, k):
    f = [1.0, 0.6, 0.4, 0.25, 0.15][k]
    return np.clip((img.astype(np.float32) / 255.0) ** 1.4 * f * 255.0, 0, 255).astype(np.uint8)
def jpeg(img, k):
    q = [100, 50, 25, 12, 6][k]
    return img if k == 0 else cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1], 1)
def glare(img, k):
    if k == 0: return img
    h, w = img.shape[:2]; r = [0, 0.08, 0.15, 0.25, 0.35][k] * w
    yy, xx = np.mgrid[0:h, 0:w]; cx, cy = 0.62 * w, 0.40 * h
    m = np.clip(1 - np.hypot(xx - cx, (yy - cy) * 1.4) / r, 0, 1)[..., None] ** 0.7
    return np.clip(img.astype(np.float32) * (1 - m) + 255 * m, 0, 255).astype(np.uint8)
def framing(img, k):
    s = [1.0, 0.8, 0.6, 0.45, 0.3][k]
    if k == 0: return img
    h, w = img.shape[:2]; small = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    canvas = np.full_like(img, img.reshape(-1, 3).mean(0).astype(np.uint8))  # eye shrinks inside a skin-coloured frame
    y0, x0 = (h - small.shape[0]) // 2, (w - small.shape[1]) // 2
    canvas[y0:y0 + small.shape[0], x0:x0 + small.shape[1]] = small
    return canvas


CORR = {"blur": blur, "low_light": lowlight, "jpeg": jpeg, "glare": glare, "small_eye_in_frame": framing}


def auc(y, s):
    y, s = np.asarray(y), np.asarray(s)
    if len(set(y)) < 2: return None
    r = np.argsort(np.argsort(s)) + 1.0
    return float((r[y == 1].sum() - (y == 1).sum() * ((y == 1).sum() + 1) / 2) / ((y == 1).sum() * (y == 0).sum()))


def main() -> None:
    sess = ort.InferenceSession(str(ROOT / "backend/app/ml_models/pterygium_classifier.onnx"), providers=["CPUExecutionProvider"])
    T, E = CAL["temperature"], CAL["energy_threshold"]
    rows = [r for r in csv.DictReader(open(V2 / "index.csv")) if r["fold"] == "0"]
    pos = [r for r in rows if r["label"] == "pterygium"]; rng = np.random.default_rng(0)
    neg = [rows[i] for i in rng.choice([i for i, r in enumerate(rows) if r["label"] != "pterygium"], 150, replace=False)]
    sel = pos + neg; y = np.array([r["label"] == "pterygium" for r in sel]).astype(int)
    base = {r["id"]: cv2.imread(str(V2 / "images" / f"{r['id']}.jpg")) for r in sel}
    out, preds = {}, []
    for cname, fn in CORR.items():
        out[cname] = []
        for k in range(LEVELS):
            raw, pc, energy, flagged = [], [], [], []
            for r in sel:
                im = fn(base[r["id"]], k)
                x = ((cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2RGB), (352, 264), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
                z = sess.run(None, {"image": x})[0][0]; e = np.exp(z - z.max()); p = e / e.sum(); ez = np.exp(z / T - (z / T).max())
                raw.append(float(p[2])); pc.append(float(ez[2] / ez.sum())); energy.append(float(-np.logaddexp.reduce(z)))
                q = image_quality(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)), blur_fail_below=4.0)
                qfail = any(i["level"] == "fail" and i["check"] in {"resolution", "exposure", "blur"} for i in q["issues"])
                eye_fail = False
                if eye_detector.available():  # v3 gate: YOLO eye present + eye not too small (ml_models/eye_gate.json)
                    dt = eye_detector.detect(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))); g = eye_detector.gate_config()
                    mw = g["min_eye_width_frac"]["validated"] if isinstance(g.get("min_eye_width_frac"), dict) else g.get("min_eye_width_frac")
                    eye_fail = dt["eye"]["score"] < g["eye_conf_threshold"] or (mw and dt["eye_width_frac"] < mw)
                flagged.append(bool(qfail or energy[-1] > E or eye_fail))
                preds.append({"id": f"SLID:{r['id']}", "source": "SLID", "label": r["label"], "fold": "0", "variant": f"{cname}_{k}", "model": "A", "raw_score": raw[-1],
                              "p_cal": pc[-1], "energy": energy[-1], "trust_passed": not flagged[-1]})
            raw, flagged = np.array(raw), np.array(flagged); keep = ~flagged
            out[cname].append({"level": k, "auc_all": None if auc(y, raw) is None else round(auc(y, raw), 4), "pct_flagged_by_gate": round(100 * float(flagged.mean()), 1),
                               "auc_retained": None if keep.sum() < 10 else (None if auc(y[keep], raw[keep]) is None else round(auc(y[keep], raw[keep]), 4)),
                               "n_retained": int(keep.sum()), "pos_retained": int(y[keep].sum()), "sens_at_review_retained": None if y[keep].sum() == 0 else round(float(((np.array(pc)[keep] >= CAL["thresholds"]["review"]) & (y[keep] == 1)).sum() / y[keep].sum()), 3)})
            print(cname, k, out[cname][-1], flush=True)
    out["_meta"] = {"n": len(sel), "n_pos": int(y.sum()), "gate": "quality (blur<4 validated threshold, exposure, resolution) or energy > provisional threshold or YOLO eye gate (no eye / eye narrower than 35% of the photo); segmenter checks not included",
                    "levels": {"blur_sigma_px": [0, 1, 2, 4, 8], "low_light_factor": [1.0, 0.6, 0.4, 0.25, 0.15], "jpeg_quality": [100, 50, 25, 12, 6], "glare_radius_frac": [0, 0.08, 0.15, 0.25, 0.35], "eye_scale": [1.0, 0.8, 0.6, 0.45, 0.3]}}
    (ROOT / "docs/results/stress_test_v3gate.json").write_text(json.dumps(out, indent=2))
    save_preds("stress_A_v3gate", preds)


if __name__ == "__main__":
    main()
