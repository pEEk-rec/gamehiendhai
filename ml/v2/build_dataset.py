"""
v2 dataset builder: SLID (+ optional SAM pseudo-masks, + optional Roboflow COCO masks)
into one leak-aware training set.

Why v2 (vs ml/prepare_slid.py):
  * SLID pterygium labels are BOXES. v1 painted the whole box as "pterygium", so the
    segmenter learned rectangles and the grade / mm estimate overshoots.
    v2 marks the box as IGNORE (255) unless a real/pseudo mask exists inside it, so the
    model never learns box corners. Everything outside the box is a true negative.
  * Pinguecula regions are explicit "not pterygium" pixels (hard negatives).
  * Leakage: SLID has no patient IDs. v2 groups images by perceptual hash
    (near-duplicates) UNION 8-file blocks UNION look-alike neighbouring files, then assigns folds per group,
    stratified by label (StratifiedGroupKFold). Fold 0 = test, fold 1 = validation.
  * Data-quality report (counts, duplicates, missing anatomy, group sizes) is written
    to data_report.json for the Data & Model page.

Mask values: 0 background, 1 cornea, 2 pterygium, 3 pupil, 255 ignore.

Usage:
  python ml/v2/build_dataset.py --slid ml/data/SLID --images ml/data/slid_images \
      [--sam ml/data/sam_masks] [--coco ml/data/roboflow/<export>/train/_annotations.coco.json ...] \
      --out ml/data/v2
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

W, H = 512, 384
BG, CORNEA, PTERYGIUM, PUPIL, IGNORE = 0, 1, 2, 3, 255
BLOCK = 8            # contiguous filename block (SLID ~2.3 images/patient, stored consecutively)
ADJ_MAX_DIST = 10    # neighbouring filenames: random pairs are <=10 only 0.2% of the time, neighbours 12%
PHASH_MAX_DIST = 3   # global near-exact duplicates only (slit-lamp photos all look alike; looser chains unrelated images)


# ---------------------------------------------------------------- geometry
def shape_polygon(s: dict, sx: float, sy: float) -> list[tuple[float, float]]:
    n = s["name"]
    if n == "circle":
        s = {"name": "ellipse", "cx": s["cx"], "cy": s["cy"], "rx": s["r"], "ry": s["r"], "theta": 0}
        n = "ellipse"
    if n == "ellipse":
        cx, cy, rx, ry, th = s["cx"], s["cy"], s["rx"], s["ry"], s.get("theta", 0) or 0
        pts = []
        for k in range(96):
            a = 2 * math.pi * k / 96
            x, y = rx * math.cos(a), ry * math.sin(a)
            pts.append(((cx + x * math.cos(th) - y * math.sin(th)) * sx, (cy + x * math.sin(th) + y * math.cos(th)) * sy))
        return pts
    if n == "polygon":
        return [(x * sx, y * sy) for x, y in zip(s["all_points_x"], s["all_points_y"])]
    if n == "rect":
        x, y, w, h = s["x"] * sx, s["y"] * sy, s["width"] * sx, s["height"] * sy
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return []


def fill(mask: Image.Image, pts, value: int) -> None:
    if len(pts) >= 3:
        ImageDraw.Draw(mask).polygon(pts, fill=value)


# ---------------------------------------------------------------- grouping
class UF:
    def __init__(self, n): self.p = list(range(n))
    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a
    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb: self.p[rb] = ra


def phash_groups(paths: list[Path], extra_links: list[tuple[int, int]]) -> tuple[list[int], int]:
    import imagehash
    hashes = [imagehash.phash(Image.open(p).convert("L").resize((256, 192)), hash_size=8) for p in paths]
    uf = UF(len(paths))
    dup_pairs = 0
    # O(n^2) on 64-bit ints is fine for a few thousand images
    ints = np.array([int(str(h), 16) for h in hashes], dtype=np.uint64)
    for i in range(len(ints)):
        x = np.bitwise_xor(ints[i + 1:], ints[i])
        d = np.array([bin(int(v)).count("1") for v in x]) if len(x) else np.array([])
        for j in np.nonzero(d <= PHASH_MAX_DIST)[0]:
            uf.union(i, i + 1 + int(j))
            dup_pairs += 1
    for a, b in extra_links:
        uf.union(a, b)
    for i in range(len(ints) - 1):  # neighbouring files (same source) that look alike
        if paths[i].name.split("_")[0] == paths[i + 1].name.split("_")[0] and bin(int(ints[i] ^ ints[i + 1])).count("1") <= ADJ_MAX_DIST:
            uf.union(i, i + 1)
    roots = [uf.find(i) for i in range(len(paths))]
    remap = {r: k for k, r in enumerate(dict.fromkeys(roots))}
    return [remap[r] for r in roots], dup_pairs


def assign_folds(labels: list[str], groups: list[int], k: int = 5, seed: int = 42) -> list[int]:
    from sklearn.model_selection import StratifiedGroupKFold
    sgk = StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed)
    folds = [0] * len(labels)
    for f, (_, idx) in enumerate(sgk.split(np.zeros(len(labels)), labels, groups)):
        for i in idx:
            folds[i] = f
    return folds


# ---------------------------------------------------------------- sources
def load_slid(slid: Path, images: Path, sam_dir: Path | None, out: Path) -> list[dict]:
    ann = defaultdict(list)
    with open(slid / "Annotations.csv", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            ann[row["filename"]].append((json.loads(row["attributes"]), json.loads(row["shape_coordinates"])))
    pngs = {p.name: p for p in images.rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}
    rows = []
    for fname in sorted(ann, key=lambda f: int(Path(f).stem) if Path(f).stem.isdigit() else 0):
        src = pngs.get(fname)
        if src is None:
            continue
        img = Image.open(src).convert("RGB")
        sx, sy = W / img.width, H / img.height
        shapes = ann[fname]
        lesions = {a.get("lesion", "") for a, _ in shapes}
        regions = {a.get("region", "") for a, _ in shapes}
        label = "pterygium" if "Pterygium" in lesions else "pinguecula" if "Pinguecula" in lesions else "other"
        has_cornea = "Cornea" in regions
        stem = f"slid_{Path(fname).stem}"

        mask = Image.new("L", (W, H), BG if has_cornea else IGNORE)
        if has_cornea:
            for a, s in shapes:
                if a.get("region") == "Cornea":
                    fill(mask, shape_polygon(s, sx, sy), CORNEA)
            for a, s in shapes:
                if a.get("region") == "Pupil":
                    fill(mask, shape_polygon(s, sx, sy), PUPIL)
        n_ptery_px = 0
        mask_source = "none"
        for a, s in shapes:
            if a.get("lesion") != "Pterygium":
                continue
            fill(mask, shape_polygon(s, sx, sy), IGNORE)          # box = unknown ...
        sam_path = (sam_dir / f"{Path(fname).stem}.png") if sam_dir else None
        if sam_path is not None and sam_path.exists() and label == "pterygium":
            sm = np.array(Image.open(sam_path).convert("L").resize((W, H), Image.NEAREST)) > 127
            m = np.array(mask)
            inside_box = m == IGNORE
            m[sm & inside_box] = PTERYGIUM                          # ... except the pseudo-mask
            mask = Image.fromarray(m)
            n_ptery_px = int((sm & inside_box).sum())
            mask_source = "sam_pseudo"
        img.resize((W, H), Image.BILINEAR).save(out / "images" / f"{stem}.jpg", quality=93)
        mask.save(out / "masks" / f"{stem}.png")
        rows.append({
            "id": stem, "source": "slid", "orig": fname, "label": label,
            "has_anatomy": int(has_cornea), "pterygium_mask": mask_source, "pterygium_px": n_ptery_px,
            "block": f"slid_{(int(Path(fname).stem) if Path(fname).stem.isdigit() else 0) // BLOCK}",
        })
    return rows


def load_coco(coco_json: Path, out: Path, tag: str) -> list[dict]:
    """Roboflow COCO-segmentation export. Pterygium polygons -> 2; everything else ignore
    (we do not know cornea/pupil there). Pinguecula-only images become classifier data."""
    data = json.loads(coco_json.read_text())
    cats = {c["id"]: c["name"].strip().lower() for c in data["categories"]}
    by_img = defaultdict(list)
    for a in data["annotations"]:
        by_img[a["image_id"]].append(a)
    rows = []
    for im in data["images"]:
        p = coco_json.parent / im["file_name"]
        if not p.exists():
            continue
        img = Image.open(p).convert("RGB")
        sx, sy = W / img.width, H / img.height
        mask = Image.new("L", (W, H), IGNORE)
        names = set()
        npx = 0
        for a in by_img[im["id"]]:
            name = cats.get(a["category_id"], "")
            names.add(name)
            if "pteryg" in name and isinstance(a.get("segmentation"), list):
                for poly in a["segmentation"]:
                    pts = [(poly[i] * sx, poly[i + 1] * sy) for i in range(0, len(poly) - 1, 2)]
                    fill(mask, pts, PTERYGIUM)
        npx = int((np.array(mask) == PTERYGIUM).sum())
        label = "pterygium" if any("pteryg" in n for n in names) else "pinguecula" if any(n.startswith("ping") for n in names) else "other"
        stem = f"{tag}_{im['id']}"
        img.resize((W, H), Image.BILINEAR).save(out / "images" / f"{stem}.jpg", quality=93)
        mask.save(out / "masks" / f"{stem}.png")
        rows.append({"id": stem, "source": tag, "orig": im["file_name"], "label": label, "has_anatomy": 0,
                     "pterygium_mask": "manual" if npx else "none", "pterygium_px": npx, "block": f"{tag}_{im['id']}"})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slid", type=Path, required=True)
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--sam", type=Path, default=None)
    ap.add_argument("--coco", type=Path, nargs="*", default=[])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    (args.out / "images").mkdir(parents=True, exist_ok=True)
    (args.out / "masks").mkdir(parents=True, exist_ok=True)

    rows = load_slid(args.slid, args.images, args.sam, args.out)
    for k, cj in enumerate(args.coco):
        rows += load_coco(cj, args.out, f"rf{k}")

    # groups: near-duplicate (phash) UNION same contiguous block
    block_first: dict[str, int] = {}
    links = []
    for i, r in enumerate(rows):
        if r["block"] in block_first:
            links.append((block_first[r["block"]], i))
        else:
            block_first[r["block"]] = i
    groups, dup_pairs = phash_groups([args.out / "images" / f"{r['id']}.jpg" for r in rows], links)
    folds = assign_folds([r["label"] for r in rows], groups)
    for r, g, f in zip(rows, groups, folds):
        r["group"], r["fold"] = g, f

    fields = ["id", "source", "orig", "label", "has_anatomy", "pterygium_mask", "pterygium_px", "block", "group", "fold"]
    with open(args.out / "index.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    gsize = Counter(groups)
    report = {
        "images": len(rows),
        "by_source": dict(Counter(r["source"] for r in rows)),
        "by_label": dict(Counter(r["label"] for r in rows)),
        "by_label_and_fold": {f: dict(Counter(r["label"] for r in rows if r["fold"] == f)) for f in range(5)},
        "missing_anatomy": sum(1 for r in rows if not r["has_anatomy"]),
        "pterygium_with_pixel_mask": sum(1 for r in rows if r["pterygium_px"] > 0),
        "pterygium_mask_sources": dict(Counter(r["pterygium_mask"] for r in rows if r["label"] == "pterygium")),
        "near_duplicate_pairs": dup_pairs,
        "groups": len(gsize),
        "largest_group": max(gsize.values()),
        "group_size_hist": dict(sorted(Counter(gsize.values()).items())),
        "split": "StratifiedGroupKFold(5) on phash-near-duplicate UNION 8-file blocks UNION look-alike neighbours; fold0=test, fold1=val",
    }
    (args.out / "data_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
