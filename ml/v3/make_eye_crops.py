"""
Eye crops for every image, from the YOLO `eye` box (the visible eye opening, same definition in every source):
  crop = top-confidence eye box (conf >= 0.25) expanded to width = 1.3 x box width, 4:3, centred on the box, shifted inside the photo.
  Photos that are already close-ups (eye box >= 80% of the width) and photos with no eye box pass through unchanged (method = passthrough).
Sources: SLID (all), S3 (kept, one image per cluster), S4 (own folder: evaluation ONLY, never training). The phone pool joins once its audit
(clean_index_phone.csv) exists.
Writes ml/data/v3_crops/{images/<source>/<id>.jpg, index.csv}: id, source, label, fold, cluster, eye_conf, eye_w_frac, method.

  ml/.venv/Scripts/python -I ml/v3/make_eye_crops.py [--weights ml/v3/runs/YOLO/r1/weights/best.pt]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXT, V2, OUT = ROOT / "ml/data/external", ROOT / "ml/data/v2", ROOT / "ml/data/v3_crops"
MARGIN, CLOSEUP = 1.3, 0.8


def bucket(cluster: str) -> int:
    return int(hashlib.sha256(cluster.encode()).hexdigest(), 16) % 5


def crop_from_box(img: np.ndarray, box) -> tuple[np.ndarray, str]:
    h, w = img.shape[:2]; x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    bw = x1 - x0
    if bw >= CLOSEUP * w:
        return img, "passthrough_closeup"
    cw = max(MARGIN * bw, 64.0); ch = 0.75 * cw
    if cw > w: cw, ch = float(w), 0.75 * w
    if ch > h: ch, cw = float(h), min(float(w), h / 0.75)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    xa = int(round(min(max(cx - cw / 2, 0), w - cw))); ya = int(round(min(max(cy - ch / 2, 0), h - ch)))
    return img[ya:int(round(ya + ch)), xa:int(round(xa + cw))], "yolo_eye"


def main() -> None:
    r2 = ROOT / "ml/v3/runs/YOLO/r2/weights/best.pt"
    ap = argparse.ArgumentParser(); ap.add_argument("--weights", default=str(r2 if r2.exists() else ROOT / "ml/v3/runs/YOLO/r1/weights/best.pt")); a = ap.parse_args()
    from ultralytics import YOLO
    m = YOLO(a.weights)
    items = []  # (source, id, path, label, fold, cluster)
    for r in csv.DictReader(open(V2 / "index.csv")):
        if r["source"] == "slid":
            items.append(("SLID", r["id"], V2 / "images" / f"{r['id']}.jpg", r["label"], r["fold"], ""))
    for r in csv.DictReader(open(EXT / "clean_index.csv")):
        if r["keep"] == "1" and r["source"] in ("S3", "S4"):
            b = bucket(r["cluster"])
            fold = "-1" if (r["source"] == "S3" and b == 0) else str(b) if r["source"] == "S3" else "S4_SEALED"
            items.append((r["source"], f"{r['source'].lower()}_{Path(r['file']).stem[:60]}", EXT / r["file"], r["label"], fold, r["cluster"]))
    excl = set()
    ex_p = ROOT / "ml/data/provenance_exclude.csv"
    if ex_p.exists():  # questionable provenance (captions, figure pages, watermarks): out of classifier training
        excl = {(r["source"], r["file"]) for r in csv.DictReader(open(ex_p, encoding="utf-8"))}
        items = [it for it in items if not (it[0] == "S3" and ("S3", str(it[2].relative_to(EXT)).replace(chr(92), "/")) in excl)]
    pool_idx = ROOT / "ml/data/phone_pool/clean_index_phone.csv"
    if pool_idx.exists():  # audited, de-duplicated phone pool; classes: pterygium vs other (normal and the other diseases); no pinguecula exists in these sets
        for r in csv.DictReader(open(pool_idx, encoding="utf-8")):
            # stock-style 'normal' pool photos are kept OUT of the classifier (style shortcut risk); they are used only for YOLO's eye class
            if r["keep"] == "1" and r["label"] != "normal" and ("POOL", r["file"]) not in excl:
                b = int(r["bucket"]); fold = "-1" if b == 0 else str(b)
                items.append(("POOL", f"pool_{r['set']}_{Path(r['file']).stem[:50]}", ROOT / "ml/data/phone_pool/x" / r["file"],
                              "pterygium" if r["label"] == "pterygium" else "other", fold, r["group"]))
    if OUT.exists(): shutil.rmtree(OUT)
    rows = []
    for i in range(0, len(items), 32):
        chunk = items[i:i + 32]
        res = m.predict([str(p) for _, _, p, _, _, _ in chunk], conf=0.25, imgsz=640, verbose=False, device=0)
        for (src, iid, path, label, fold, cluster), r in zip(chunk, res):
            img = cv2.imread(str(path)); c = r.boxes.cls.cpu().numpy().astype(int); s = r.boxes.conf.cpu().numpy(); b = r.boxes.xyxyn.cpu().numpy()
            if (c == 0).any():
                k = int(np.argmax(np.where(c == 0, s, -1))); out, method = crop_from_box(img, b[k]); conf, wfrac = float(s[k]), float(b[k][2] - b[k][0])
            else:
                out, method, conf, wfrac = img, "passthrough_no_eye", 0.0, 1.0
            d = OUT / "images" / src; d.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(d / f"{iid}.jpg"), out, [cv2.IMWRITE_JPEG_QUALITY, 95])
            rows.append({"id": iid, "source": src, "label": label, "fold": fold, "cluster": cluster, "eye_conf": round(conf, 3), "eye_w_frac": round(wfrac, 3), "method": method})
    with open(OUT / "index.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    from collections import Counter
    for k, v in sorted(Counter((r["source"], r["method"]) for r in rows).items()):
        print(k, v)


if __name__ == "__main__":
    main()
