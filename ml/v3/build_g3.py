"""
G3 dataset: hand-drawn pterygium masks from S2 (426 labelled, 105 unlabelled dropped) and S3 (pterygium images), plus S3 images
WITHOUT pterygium (pinguecula/other) as negatives. Resized to the segmenter input (512x384, same squash as inference).
mask value: 2 = annotated lesion, 0 = everything else (NOT claimed to be background/cornea/pupil; training only applies a
'not pterygium' penalty there). Same cluster -> fold hashing as build_g2 (fold -1 = held out for external IoU).
S4 is never used.

  ml/.venv/Scripts/python -I ml/v3/build_g3.py -> ml/data/v3_g3/{index.csv,images,masks}
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXT, OUT = ROOT / "ml/data/external", ROOT / "ml/data/v3_g3"
SRC = {"S2": EXT / "S2/x/Pterygium_Segmentation.v3i.coco-segmentation", "S3": EXT / "S3/x/eye_segment.v2i.coco-segmentation"}
W, H = 512, 384


def bucket(cluster: str) -> int:
    return int(hashlib.sha256(cluster.encode()).hexdigest(), 16) % 5


def annotations() -> dict[str, list]:
    out: dict[str, list] = defaultdict(list)  # relative file -> polygons of 'pterygium'
    for s, base in SRC.items():
        for sp in ("train", "valid", "test"):
            f = base / sp / "_annotations.coco.json"
            if not f.exists(): continue
            d = json.loads(f.read_text()); cn = {c["id"]: c["name"] for c in d["categories"]}
            fn = {i["id"]: i["file_name"] for i in d["images"]}
            for i in fn.values(): out.setdefault(f"{s}/x/{base.name}/{sp}/{i}", [])
            for a in d["annotations"]:
                if cn[a["category_id"]] == "pterygium":
                    out[f"{s}/x/{base.name}/{sp}/{fn[a['image_id']]}"].extend(a["segmentation"])
    return out


def main() -> None:
    if OUT.exists(): shutil.rmtree(OUT)
    (OUT / "images").mkdir(parents=True); (OUT / "masks").mkdir()
    polys, rows, n = annotations(), [], 0
    for r in csv.DictReader(open(EXT / "clean_index.csv")):
        if r["keep"] != "1" or r["source"] not in ("S2", "S3"): continue
        polygons = polys.get(r["file"], [])
        pos = r["label"] == "pterygium" and polygons
        if r["label"] == "pterygium" and not polygons: continue
        im = cv2.imread(str(EXT / r["file"])); h, w = im.shape[:2]
        m = np.zeros((H, W), np.uint8)
        for p in polygons:
            pts = (np.array(p, np.float32).reshape(-1, 2) * [W / w, H / h]).astype(np.int32)
            cv2.fillPoly(m, [pts], 2)
        i = f"{r['source'].lower()}_{n}"; n += 1
        cv2.imwrite(str(OUT / "images" / f"{i}.jpg"), cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])
        cv2.imwrite(str(OUT / "masks" / f"{i}.png"), m)
        b = bucket(r["cluster"])
        rows.append({"id": i, "source": r["source"], "label": r["label"], "kind": "pos" if pos else "neg", "fold": -1 if b == 0 else b,
                     "lesion_px": int((m == 2).sum())})
    with open(OUT / "index.csv", "w", newline="") as fh:
        w_ = csv.DictWriter(fh, fieldnames=list(rows[0])); w_.writeheader(); w_.writerows(rows)
    for k, v in sorted(Counter((r["source"], r["kind"], str(r["fold"])) for r in rows).items()): print(k, v)


if __name__ == "__main__":
    main()
