"""
Prepare the SLID slit-lamp dataset for training.

SLID: Xu et al., "SLID: a slit-lamp image dataset for deep learning-based anterior eye
anatomical segmentation and multi-lesion detection", Frontiers in Digital Health 2025,
doi:10.3389/fdgth.2025.1716501, https://github.com/xumingyu-hub/SLID
2,617 images / 1,119 patients. Cornea + pupil outlines; lesions (incl. 163 pterygium,
~420 pinguecula) as bounding boxes.

Outputs (in --out):
    images/<n>.jpg        resized to 448x336
    masks/<n>.png         0=background 1=cornea 2=pterygium(box) 3=pupil   (255 = unknown)
    index.csv             filename,label,fold,has_anatomy
label: pterygium | pinguecula | other
fold:  0-4, assigned by contiguous blocks of 40 filenames (consecutive images tend to come
       from the same patient; SLID does not publish patient IDs, so this limits leakage).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

W, H = 448, 336
BG, CORNEA, PTERYGIUM, PUPIL, IGNORE = 0, 1, 2, 3, 255


def draw_shape(draw: ImageDraw.ImageDraw, s: dict, sx: float, sy: float, value: int) -> None:
    name = s["name"]
    if name == "circle":
        cx, cy, r = s["cx"] * sx, s["cy"] * sy, s["r"]
        draw.ellipse([cx - r * sx, cy - r * sy, cx + r * sx, cy + r * sy], fill=value)
    elif name == "ellipse":
        cx, cy, rx, ry, th = s["cx"], s["cy"], s["rx"], s["ry"], s.get("theta", 0) or 0
        pts = []
        for k in range(72):
            a = 2 * math.pi * k / 72
            x = rx * math.cos(a)
            y = ry * math.sin(a)
            pts.append(((cx + x * math.cos(th) - y * math.sin(th)) * sx, (cy + x * math.sin(th) + y * math.cos(th)) * sy))
        draw.polygon(pts, fill=value)
    elif name == "polygon":
        pts = [(x * sx, y * sy) for x, y in zip(s["all_points_x"], s["all_points_y"])]
        if len(pts) >= 3:
            draw.polygon(pts, fill=value)
    elif name == "rect":
        x, y, w, h = s["x"] * sx, s["y"] * sy, s["width"] * sx, s["height"] * sy
        draw.rectangle([x, y, x + w, y + h], fill=value)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slid", type=Path, required=True, help="folder with Annotations.csv")
    parser.add_argument("--images", type=Path, required=True, help="folder containing the n.png files")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    ann = defaultdict(list)
    with open(args.slid / "Annotations.csv", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            ann[row["filename"]].append((json.loads(row["attributes"]), json.loads(row["shape_coordinates"])))

    pngs = {p.name: p for p in args.images.rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}
    (args.out / "images").mkdir(parents=True, exist_ok=True)
    (args.out / "masks").mkdir(parents=True, exist_ok=True)

    rows, skipped = [], 0
    for fname in sorted(ann, key=lambda f: int(Path(f).stem) if Path(f).stem.isdigit() else 0):
        src = pngs.get(fname)
        if src is None:
            skipped += 1
            continue
        img = Image.open(src).convert("RGB")
        sx, sy = W / img.width, H / img.height
        shapes = ann[fname]
        lesions = {a["lesion"] for a, _ in shapes}
        regions = {a["region"] for a, _ in shapes}
        label = "pterygium" if "Pterygium" in lesions else "pinguecula" if "Pinguecula" in lesions else "other"
        has_anatomy = "Cornea" in regions and "Pupil" in regions

        mask = Image.new("L", (W, H), BG if has_anatomy else IGNORE)
        d = ImageDraw.Draw(mask)
        if has_anatomy:
            for a, s in shapes:
                if a["region"] == "Cornea":
                    draw_shape(d, s, sx, sy, CORNEA)
            for a, s in shapes:
                if a["lesion"] == "Pterygium":
                    draw_shape(d, s, sx, sy, PTERYGIUM)
            for a, s in shapes:
                if a["region"] == "Pupil":
                    draw_shape(d, s, sx, sy, PUPIL)

        stem = Path(fname).stem
        img.resize((W, H), Image.BILINEAR).save(args.out / "images" / f"{stem}.jpg", quality=93)
        mask.save(args.out / "masks" / f"{stem}.png")
        n = int(stem) if stem.isdigit() else 0
        rows.append({"filename": stem, "label": label, "fold": (n // 40) % 5, "has_anatomy": int(has_anatomy)})

    with open(args.out / "index.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["filename", "label", "fold", "has_anatomy"])
        w.writeheader()
        w.writerows(rows)

    counts = defaultdict(int)
    for r in rows:
        counts[r["label"]] += 1
    print(f"prepared {len(rows)} images (skipped {skipped}); labels={dict(counts)}; "
          f"with anatomy masks={sum(r['has_anatomy'] for r in rows)}")


if __name__ == "__main__":
    main()
