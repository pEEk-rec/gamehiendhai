"""
Turn SLID pterygium BOXES into pixel PSEUDO-MASKS with SAM 2.1 (box prompt + a negative
point on the pupil centre so SAM does not grab the whole cornea).

Quality gates (a mask is rejected, i.e. the box stays "ignore" in training, when):
  * mask covers < 8 % or > 75 % of its box
  * mask hugs 3 or more box edges (took the whole region, not the wedge)
  * mask covers more than 60 % of the annotated cornea (it grabbed the cornea)
Writes:
  <out>/<n>.png          binary mask at original resolution (only accepted masks)
  <out>/sam_report.json  accepted / rejected counts and reasons
  <out>/contact_sheet.jpg  first 24 overlays for a visual check

Usage: python ml/v2/sam_pseudo_masks.py --slid ml/data/SLID --images ml/data/slid_images --out ml/data/sam_masks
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


def ellipse_mask(s: dict, w: int, h: int) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    if s["name"] in ("circle", "ellipse"):
        cx, cy = s["cx"], s["cy"]
        rx, ry = (s["r"], s["r"]) if s["name"] == "circle" else (s["rx"], s["ry"])
        th = s.get("theta", 0) or 0
        pts = [(cx + rx * math.cos(a) * math.cos(th) - ry * math.sin(a) * math.sin(th),
                cy + rx * math.cos(a) * math.sin(th) + ry * math.sin(a) * math.cos(th))
               for a in np.linspace(0, 2 * math.pi, 96)]
        d.polygon(pts, fill=1)
    elif s["name"] == "polygon":
        d.polygon(list(zip(s["all_points_x"], s["all_points_y"])), fill=1)
    return np.array(m, dtype=bool)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slid", type=Path, required=True)
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", default="sam2.1_b.pt")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    from ultralytics import SAM

    args.out.mkdir(parents=True, exist_ok=True)
    ann = defaultdict(list)
    with open(args.slid / "Annotations.csv", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            ann[row["filename"]].append((json.loads(row["attributes"]), json.loads(row["shape_coordinates"])))
    pngs = {p.name: p for p in args.images.rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}
    targets = [f for f, sh in ann.items() if any(a.get("lesion") == "Pterygium" for a, _ in sh) and f in pngs]
    targets.sort(key=lambda f: int(Path(f).stem))
    if args.limit:
        targets = targets[: args.limit]
    sam = SAM(args.model)

    report = {"images": len(targets), "accepted": 0, "rejected": defaultdict(int), "items": []}
    sheet = []
    for fname in targets:
        img = Image.open(pngs[fname]).convert("RGB")
        w, h = img.size
        shapes = ann[fname]
        cornea = next((s for a, s in shapes if a.get("region") == "Cornea"), None)
        pupil = next((s for a, s in shapes if a.get("region") == "Pupil" and s["name"] in ("circle", "ellipse")), None)
        cornea_m = ellipse_mask(cornea, w, h) if cornea else None
        full = np.zeros((h, w), dtype=bool)
        reasons = []
        for a, s in shapes:
            if a.get("lesion") != "Pterygium":
                continue
            x0, y0, x1, y1 = s["x"], s["y"], s["x"] + s["width"], s["y"] + s["height"]
            kwargs = {"bboxes": [[x0, y0, x1, y1]]}
            if pupil is not None and not (x0 <= pupil["cx"] <= x1 and y0 <= pupil["cy"] <= y1):
                kwargs = {"bboxes": [[x0, y0, x1, y1]], "points": [[pupil["cx"], pupil["cy"]]], "labels": [0]}
            try:
                res = sam(np.array(img), verbose=False, **kwargs)
            except Exception:  # some versions refuse box+point together
                res = sam(np.array(img), verbose=False, bboxes=[[x0, y0, x1, y1]])
            if res[0].masks is None or len(res[0].masks.data) == 0:
                reasons.append("no_mask")
                continue
            m = res[0].masks.data[0].cpu().numpy().astype(bool)
            if m.shape != (h, w):
                m = np.array(Image.fromarray(m.astype(np.uint8) * 255).resize((w, h), Image.NEAREST)) > 127
            box = np.zeros((h, w), dtype=bool)
            box[int(y0):int(y1), int(x0):int(x1)] = True
            m &= box
            frac = m.sum() / max(1, box.sum())
            if frac < 0.08 or frac > 0.75:
                reasons.append(f"box_fraction_{frac:.2f}")
                continue
            bi = m[int(y0):int(y1), int(x0):int(x1)]
            sides = [bi[0, :].mean(), bi[-1, :].mean(), bi[:, 0].mean(), bi[:, -1].mean()] if bi.size else [0, 0, 0, 0]
            if sum(v > 0.5 for v in sides) >= 3:
                reasons.append("box_filled")  # mask hugs 3+ box edges: SAM took the region, not the wedge
                continue
            if cornea_m is not None and (m & cornea_m).sum() > 0.6 * cornea_m.sum():
                reasons.append("grabbed_cornea")
                continue
            full |= m
        stem = Path(fname).stem
        if full.any():
            Image.fromarray(full.astype(np.uint8) * 255).save(args.out / f"{stem}.png")
            report["accepted"] += 1
            if len(sheet) < 24:
                v = np.array(img.resize((320, 240)), dtype=np.float32)
                mm = np.array(Image.fromarray(full.astype(np.uint8) * 255).resize((320, 240))) > 127
                v[mm] = v[mm] * 0.45 + np.array([255, 40, 40]) * 0.55
                sheet.append(Image.fromarray(v.astype(np.uint8)))
        for r in reasons:
            report["rejected"][r.split("_0")[0].split("_1")[0]] += 1
        report["items"].append({"file": fname, "accepted": bool(full.any()), "reasons": reasons})
        print(f"{fname}: {'ok' if full.any() else 'rejected'} {reasons}", flush=True)

    if sheet:
        cols = 6
        rows = math.ceil(len(sheet) / cols)
        cs = Image.new("RGB", (cols * 320, rows * 240))
        for k, t in enumerate(sheet):
            cs.paste(t, ((k % cols) * 320, (k // cols) * 240))
        cs.save(args.out / "contact_sheet.jpg", quality=85)
    report["rejected"] = dict(report["rejected"])
    (args.out / "sam_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "items"}, indent=2))


if __name__ == "__main__":
    main()
