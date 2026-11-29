"""
YOLO round 2 data = round-1 data (SLID + S3) + audited phone pool + non-eye backgrounds.
  * pool images: the kept (audited, de-duplicated) groups only; split by group bucket (0 test, 1 val, 2-4 train), same as everywhere.
      - pterygium images: their pterygium boxes (tight lesion boxes, verified on the sample sheet)
      - 'normal' images: their normal boxes are the whole eye -> `eye` boxes
      - other-disease images (cataract / stye / conjunctivitis): clinical-style negatives, NO pterygium box
      - every pool image must carry an eye box; where the pool has none, the round-1 detector supplies it (conf >= 0.5), otherwise the image is skipped,
        so a missing eye label never teaches the detector to ignore eyes
  * per-class caps keep the pool from dominating (SLID 1,575 + S3 476 train images already)
  * non-eye backgrounds (empty label files): Flowers102 photos, so flowers / textures stop firing as eyes
S4 is never used. The two sklearn photos used for the non-eye check (flower, temple) are not in any training set.

  ml/.venv/Scripts/python -I ml/v3/build_yolo_r2.py   -> ml/data/v3_yolo_r2
"""
from __future__ import annotations

import csv
import json
import random
import shutil
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R1, R2, POOL = ROOT / "ml/data/v3_yolo", ROOT / "ml/data/v3_yolo_r2", ROOT / "ml/data/phone_pool/x"
FLOWERS = ROOT / "ml/data/neg_nonEye/flowers-102/jpg"
CAP_TRAIN = {"pterygium": 600, "normal": 350, "other": 700}
WEIGHTS = ROOT / "ml/v3/runs/YOLO/r1/weights/best.pt"


def line(cls: int, x0: float, y0: float, x1: float, y1: float) -> str | None:
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(1, x1), min(1, y1)
    if x1 - x0 < 0.02 or y1 - y0 < 0.02:
        return None
    return f"{cls} {(x0 + x1) / 2:.6f} {(y0 + y1) / 2:.6f} {x1 - x0:.6f} {y1 - y0:.6f}"


def save(split: str, name: str, img, lines: list[str]) -> None:
    (R2 / "images" / split).mkdir(parents=True, exist_ok=True); (R2 / "labels" / split).mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(R2 / "images" / split / f"{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    (R2 / "labels" / split / f"{name}.txt").write_text(chr(10).join(lines) + (chr(10) if lines else ""))


def main() -> None:
    if R2.exists():
        shutil.rmtree(R2)
    shutil.copytree(R1, R2)
    for f in R2.glob("*.txt"): f.unlink()
    from ultralytics import YOLO
    det = YOLO(str(WEIGHTS)); rng = random.Random(5); n = Counter()
    rows = [r for r in csv.DictReader(open(ROOT / "ml/data/phone_pool/clean_index_phone.csv", encoding="utf-8")) if r["keep"] == "1"]
    for r in rows: r["bucket"] = int(r["bucket"])
    rng.shuffle(rows)
    for r in rows:
        split = "test" if r["bucket"] == 0 else "val" if r["bucket"] == 1 else "train"
        cat = "pterygium" if r["label"] == "pterygium" else "normal" if r["label"] == "normal" else "other"
        if split == "train" and n[("pool_train", cat)] >= CAP_TRAIN[cat]:
            continue
        img = cv2.imread(str(POOL / r["file"]))
        boxes = json.loads(r["boxes"]); lines = []
        if cat == "normal":  # normal boxes = the whole visible eye
            lines = [l for c, x0, y0, x1, y1 in boxes if c == "normal" for l in [line(0, x0, y0, x1, y1)] if l]
        elif cat == "pterygium":
            lines = [l for c, x0, y0, x1, y1 in boxes if c == "pterygium" for l in [line(1, x0, y0, x1, y1)] if l]
        if not any(l.startswith("0 ") for l in lines):  # eye box from round 1 where the pool has none
            res = det.predict([img], conf=0.5, imgsz=640, verbose=False, device=0)[0]
            c, s, b = res.boxes.cls.cpu().numpy().astype(int), res.boxes.conf.cpu().numpy(), res.boxes.xyxyn.cpu().numpy()
            if not (c == 0).any():
                n[("skipped_no_eye", cat)] += 1; continue
            k = int(np.argmax(np.where(c == 0, s, -1))); e = line(0, *b[k])
            if not e: n[("skipped_no_eye", cat)] += 1; continue
            lines = [e] + lines
        if cat == "pterygium" and not any(l.startswith("1 ") for l in lines):
            n[("skipped_no_lesion_box", cat)] += 1; continue
        save(split, f"pool_{r['set']}_{Path(r['file']).stem[:50]}", img, lines)
        n[(f"pool_{split}", cat)] += 1
    # non-eye backgrounds
    fl = sorted(FLOWERS.glob("*.jpg")); rng.shuffle(fl)
    for i, p in enumerate(fl[:900]):
        img = cv2.imread(str(p)); h, w = img.shape[:2]; s = 640 / max(h, w); img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        save("val" if i < 100 else "train", f"bg_flower_{p.stem}", img, [])
        n[("background", "val" if i < 100 else "train")] += 1
    (R2 / "data.yaml").write_text(chr(10).join([f"path: {R2.as_posix()}", "train: images/train", "val: images/val", "test: images/test", "names:", "  0: eye", "  1: pterygium"]) + chr(10))
    for k, v in sorted(n.items()): print(k, v)
    print("train images:", len(list((R2 / "images/train").glob("*.jpg"))), "val:", len(list((R2 / "images/val").glob("*.jpg"))), "test:", len(list((R2 / "images/test").glob("*.jpg"))))


if __name__ == "__main__":
    main()
