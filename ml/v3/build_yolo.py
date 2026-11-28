"""
YOLO data, round 1: classes {0: eye, 1: pterygium}. CPU only. Output: ml/data/v3_yolo/{images,labels}/{train,val,test} + data.yaml.

 eye       = the VISIBLE EYE OPENING, defined the same way in every source:
             SLID: bounding box of Cornea + Conjunctiva region annotations (not cornea alone)
             S3:   the annotated 'eye' boxes
 pterygium = SLID expert rectangles; S3 pterygium boxes
 Style-matched negatives: S3 images with pinguecula / cataract (clinical style) carry an eye box and no pterygium box.
Splits: SLID by its existing folds (0 test, 1 val, 2-4 train). S3 by duplicate CLUSTER (augmented copies stay together; clean_index keeps
one image per cluster): bucket 0 test, 1 val, 2-4 train, same hashing as build_g2/build_g3.
Not used in round 1: S2 (pterygium masks only, no eye boxes: missing labels would teach 'eye absent'), phone pool (needs A2's audit and a
cluster-grouped index; stock-style 'normal' boxes may be added for the eye class only), S4 (sealed external test, never used).

  ml/.venv/Scripts/python -I ml/v3/build_yolo.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v2"))
from build_dataset import H, W, shape_polygon  # noqa: E402

OUT = ROOT / "ml/data/v3_yolo"
EXT = ROOT / "ml/data/external"
S3_BASE = EXT / "S3/x/eye_segment.v2i.coco-segmentation"


def bucket(cluster: str) -> int:
    return int(hashlib.sha256(cluster.encode()).hexdigest(), 16) % 5


def yolo_line(cls: int, x0: float, y0: float, x1: float, y1: float, w: int, h: int) -> str | None:
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    return f"{cls} {(x0 + x1) / 2 / w:.6f} {(y0 + y1) / 2 / h:.6f} {(x1 - x0) / w:.6f} {(y1 - y0) / h:.6f}"


def write(split: str, name: str, img_path: Path, lines: list[str]) -> None:
    (OUT / "images" / split).mkdir(parents=True, exist_ok=True); (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
    shutil.copy(img_path, OUT / "images" / split / f"{name}.jpg")
    (OUT / "labels" / split / f"{name}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    n = Counter()

    # ---- SLID
    ann: dict[str, list] = {}
    with open(ROOT / "ml/data/SLID/Annotations.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            ann.setdefault(r["filename"], []).append((json.loads(r["attributes"]), json.loads(r["shape_coordinates"])))
    pngs = {p.name: p for p in (ROOT / "ml/data/slid_images").rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}
    from PIL import Image
    for r in csv.DictReader(open(ROOT / "ml/data/v2/index.csv")):
        if r["source"] != "slid" or r["orig"] not in ann or r["orig"] not in pngs:
            continue
        ow, oh = Image.open(pngs[r["orig"]]).size
        sx, sy = W / ow, H / oh
        pts, lines = [], []
        for a, s in ann[r["orig"]]:
            if a.get("region") in ("Cornea", "Conjunctiva"):
                pts += shape_polygon(s, sx, sy)
            if a.get("lesion") == "Pterygium":
                p = shape_polygon(s, sx, sy)
                if p:
                    xs, ys = [q[0] for q in p], [q[1] for q in p]
                    ln = yolo_line(1, min(xs), min(ys), max(xs), max(ys), W, H)
                    lines += [ln] if ln else []
        if not pts:
            continue  # no eye-opening annotation
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        eye = yolo_line(0, min(xs), min(ys), max(xs), max(ys), W, H)
        if not eye:
            continue
        split = {"0": "test", "1": "val"}.get(r["fold"], "train")
        write(split, r["id"], ROOT / "ml/data/v2/images" / f"{r['id']}.jpg", [eye] + lines)
        n[("slid", split)] += 1; n[("slid", "pterygium boxes")] += len(lines)

    # ---- S3 (one image per duplicate cluster)
    coco: dict[str, tuple[dict, dict]] = {}
    for sp in ("train", "valid", "test"):
        f = S3_BASE / sp / "_annotations.coco.json"
        if f.exists():
            d = json.loads(f.read_text()); cn = {c["id"]: c["name"] for c in d["categories"]}
            per = {}
            for a in d["annotations"]:
                per.setdefault(a["image_id"], []).append((cn[a["category_id"]], a["bbox"]))
            for im in d["images"]:
                coco[f"S3/x/{S3_BASE.name}/{sp}/{im['file_name']}"] = (im, per.get(im["id"], []))
    for r in csv.DictReader(open(EXT / "clean_index.csv")):
        if r["source"] != "S3" or r["keep"] != "1" or r["file"] not in coco:
            continue
        im, boxes = coco[r["file"]]
        lines = []
        for name, (x, y, w, h) in boxes:
            cls = 0 if name == "eye" else 1 if name == "pterygium" else None
            ln = yolo_line(cls, x, y, x + w, y + h, im["width"], im["height"]) if cls is not None else None
            if ln: lines.append(ln)
        if not any(ln.startswith("0 ") for ln in lines):
            continue  # every image must carry an eye box
        b = bucket(r["cluster"]); split = "test" if b == 0 else "val" if b == 1 else "train"
        write(split, f"s3_{Path(r['file']).stem[:60]}", EXT / r["file"], lines)
        n[("s3", split)] += 1; n[("s3", "pterygium boxes")] += sum(ln.startswith("1 ") for ln in lines)

    (OUT / "data.yaml").write_text(f"path: {OUT.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames:\n  0: eye\n  1: pterygium\n")
    for k, v in sorted(n.items()):
        print(k, v)


if __name__ == "__main__":
    main()
