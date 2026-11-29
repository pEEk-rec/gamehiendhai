"""
YOLO round-1 evaluation. Reports:
  * eye-found rate (>=1 'eye' box with conf >= 0.25) on S4 (338, never trained on), S3 held-out test split, SLID test split
  * eye-box size on S4 (width as a fraction of the photo): how small the eye is in the frame, and the share below 35% (the framing risk)
  * a visual QA sheet of S4 detections (eye-found can be inflated by false boxes, so boxes are shown, not only counted)
  * internal pterygium-box quality on the S3 / SLID test splits (image-level AUC of max pterygium confidence)
S4 LABELS ARE NOT USED HERE: S4 pterygium AUC stays sealed until the pre-registered final selection step.

  ml/.venv/Scripts/python -I ml/v3/eval_yolo.py [--weights ml/v3/runs/YOLO/r1/weights/best.pt] -> docs/results/yolo_eval_r1.json
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
EXT, Y = ROOT / "ml/data/external", ROOT / "ml/data/v3_yolo"
EYE, PT = 0, 1


def detect(model, paths: list[Path], conf: float = 0.25):
    out = []
    for i in range(0, len(paths), 32):
        for r in model.predict([str(p) for p in paths[i:i + 32]], conf=conf, imgsz=640, verbose=False, device=0):
            b = r.boxes
            out.append((b.cls.cpu().numpy().astype(int), b.conf.cpu().numpy(), b.xyxyn.cpu().numpy()))
    return out


def eye_stats(dets):
    found = [bool((c == EYE).any()) for c, _, _ in dets]
    widths = []
    for c, s, b in dets:
        e = b[c == EYE]
        if len(e):
            k = int(np.argmax(s[c == EYE])); widths.append(float(e[k][2] - e[k][0]))
    return found, widths


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--weights", default=str(ROOT / "ml/v3/runs/YOLO/r1/weights/best.pt")); ap.add_argument("--name", default="r1"); a = ap.parse_args()
    from ultralytics import YOLO
    m = YOLO(a.weights); out: dict = {"weights": a.weights}
    s4 = [r for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["source"] == "S4" and r["keep"] == "1"]
    s4p = [EXT / r["file"] for r in s4]
    d4 = detect(m, s4p); f4, w4 = eye_stats(d4)
    out["S4_eye_found"] = {"n": len(f4), "pct": round(100 * float(np.mean(f4)), 1), "eye_width_frac_median": round(float(np.median(w4)), 3),
                           "eye_width_frac_p10": round(float(np.percentile(w4, 10)), 3), "pct_eye_below_35pct_width": round(100 * float(np.mean(np.array(w4) < 0.35)), 1),
                           "note": "no S4 boxes exist; rate counts detections, see QA sheet for box correctness"}
    for split in ("test",):
        imgs = sorted((Y / "images" / split).glob("*.jpg"))
        for src, pre in (("S3", "s3_"), ("SLID", "slid_")):
            ps = [p for p in imgs if p.name.startswith(pre)]
            d = detect(m, ps); f, w = eye_stats(d)
            ys = np.array([any(ln.startswith("1 ") for ln in (Y / "labels" / split / f"{p.stem}.txt").read_text().splitlines()) for p in ps]).astype(int)
            score = np.array([float(s[c == PT].max()) if (c == PT).any() else 0.0 for c, s, _ in d])
            out[f"{src}_test_split"] = {"n": len(ps), "eye_found_pct": round(100 * float(np.mean(f)), 1), "eye_width_frac_median": round(float(np.median(w)), 3),
                                        "n_with_pterygium_box": int(ys.sum()), "pterygium_image_auc_max_conf": None if len(set(ys)) < 2 else round(float(roc_auc_score(ys, score)), 4)}
    # per-source box AP (ultralytics val on per-source test lists)
    for src, pre in (("S3", "s3_"), ("SLID", "slid_")):
        NL = chr(10)
        lst = Y / f"test_{src}.txt"; lst.write_text(NL.join(str(p) for p in sorted((Y / "images" / "test").glob(pre + "*.jpg"))))
        (Y / f"data_{src}.yaml").write_text(NL.join([f"path: {Y.as_posix()}", "train: images/train", f"val: {lst.as_posix()}", f"test: {lst.as_posix()}",
                                                     "names:", "  0: eye", "  1: pterygium"]) + NL)
        v = m.val(data=str(Y / f"data_{src}.yaml"), split="test", imgsz=640, verbose=False, plots=False, device=0)
        names = {int(k): n for k, n in zip(v.box.ap_class_index, [m.names[int(i)] for i in v.box.ap_class_index])}
        out[f"{src}_box_AP"] = {n: {"AP50": round(float(v.box.ap50[i]), 4), "AP50_95": round(float(v.box.ap[i]), 4)} for i, n in enumerate(names.values())}
    # shortcut gate for C3: stats-only probe vs YOLO pterygium confidence on the SAME held-out test images (probe = out-of-fold within source)
    probe = {}
    pp = ROOT / "ml/v3/preds/probe_stats_only.csv"
    if pp.exists():
        for r in csv.DictReader(open(pp)):
            probe[(r["source"], Path(r["id"].split(":", 1)[1]).stem[:60])] = float(r["raw_score"])
    imgs = sorted((Y / "images" / "test").glob("*.jpg"))
    for src, pre, key in (("S3", "s3_", "S3"), ("SLID", "slid_", "SLID")):
        ps = [p for p in imgs if p.name.startswith(pre)]
        d = detect(m, ps)
        ys = np.array([any(ln.startswith("1 ") for ln in (Y / "labels" / "test" / f"{p.stem}.txt").read_text().splitlines()) for p in ps]).astype(int)
        sc = np.array([float(s_[c == PT].max()) if (c == PT).any() else 0.0 for c, s_, _ in d])
        pk = [probe.get((key, (p.stem[3:] if pre == "s3_" else p.stem)[:60])) for p in ps]
        ok = np.array([v is not None for v in pk])
        out[f"shortcut_gate_{src}_test"] = {"n_matched_to_probe": int(ok.sum()), "n_pos": int(ys[ok].sum()),
            "yolo_pterygium_conf_auc": round(float(roc_auc_score(ys[ok], sc[ok])), 4) if ok.sum() and len(set(ys[ok])) == 2 else None,
            "stats_only_probe_auc": round(float(roc_auc_score(ys[ok], np.array([v for v in pk if v is not None]))), 4) if ok.sum() and len(set(ys[ok])) == 2 else None,
            "note": "probe scores are out-of-fold within the source (group CV); a candidate must beat them on each phone-style source"}
    # non-eye rejection: the sklearn flower/temple photos plus 10 random patches of each: any 'eye' box at conf >= 0.25 is a false eye
    sk = ROOT / "ml/.venv_mp/Lib/site-packages/sklearn/datasets/images"; rng2 = np.random.default_rng(3); non = {}
    for nm in ("china.jpg", "flower.jpg"):
        im = cv2.imread(str(sk / nm)); h, w = im.shape[:2]; pieces = [im]
        for _ in range(10):
            ch, cw = int(h * rng2.uniform(0.4, 0.7)), int(w * rng2.uniform(0.4, 0.7)); y0, x0 = rng2.integers(0, h - ch), rng2.integers(0, w - cw); pieces.append(im[y0:y0 + ch, x0:x0 + cw])
        res = m.predict(pieces, conf=0.25, imgsz=640, verbose=False, device=0)
        eyes = [(r.boxes.cls.cpu().numpy() == EYE) for r in res]
        non[nm] = {"whole_photo_eye_boxes": int(eyes[0].sum()), "patches_with_eye_box": int(sum(bool(e.any()) for e in eyes[1:])), "patches": 10}
    out["non_eye_rejection"] = non
    # QA sheet: 15 random S4 detections (eye = green, pterygium = red)
    rng = np.random.default_rng(1); tiles = []
    for i in rng.choice(len(s4p), 15, replace=False):
        im = cv2.imread(str(s4p[i])); h, w = im.shape[:2]; c, s, b = d4[i]
        for cc, ss, bb in zip(c, s, b):
            col = (0, 200, 0) if cc == EYE else (0, 0, 255)
            cv2.rectangle(im, (int(bb[0] * w), int(bb[1] * h)), (int(bb[2] * w), int(bb[3] * h)), col, 3)
            cv2.putText(im, f"{'eye' if cc == EYE else 'pter'} {ss:.2f}", (int(bb[0] * w) + 4, int(bb[1] * h) + 22), 0, 0.7, col, 2)
        tiles.append(cv2.resize(im, (256, 256)))
    cv2.imwrite(str(ROOT / "docs/results" / f"yolo_s4_detections_{a.name}.jpg"), np.vstack([np.hstack(tiles[k:k + 5]) for k in (0, 5, 10)]))
    (ROOT / "docs/results" / f"yolo_eval_{a.name}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
