"""Segmenter-only figure: photo | reference mask | model prediction | agreement, with per-image IoU.

Uses the held-out test-fold (fold 0) pterygium images that have a reference mask (SAM pseudo-mask inside
the expert box). Cases are chosen across the IoU range (best ... worst) so the slide is not cherry-picked.
IoU ignores pixels marked 255 (ignore) in the reference, as in training/evaluation.

Usage (repo root):  ml\\.venv\\Scripts\\python ml\\v2\\make_seg_gallery.py
Output: docs/gallery/segmenter.png (1920 px wide)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_gallery as mg  # noqa: E402  (reuses backend import + fonts)

svc, font, fit, ROOT = mg.svc, mg.font, mg.fit, mg.ROOT
IGNORE = 255
COL = {1: (60, 220, 120), 2: (235, 40, 40), 3: (60, 130, 240)}  # cornea, pterygium, pupil


def paint(img: Image.Image, lab: np.ndarray) -> Image.Image:
    base = np.asarray(img.convert("RGB").resize((lab.shape[1], lab.shape[0])), dtype=np.float32)
    out = base.copy()
    for k, c in COL.items():
        a = 0.28 if k == 1 else 0.6
        m = lab == k
        out[m] = out[m] * (1 - a) + np.array(c, dtype=np.float32) * a
    ig = lab == IGNORE
    out[ig] = out[ig] * 0.45  # dim ignored (unlabelled) area
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))


def agreement(img: Image.Image, ref: np.ndarray, pred: np.ndarray) -> Image.Image:
    valid = ref != IGNORE
    r, p = (ref == 2) & valid, (pred == 2) & valid
    base = np.asarray(img.convert("RGB").resize((ref.shape[1], ref.shape[0])), dtype=np.float32) * 0.55
    for m, c in ((r & p, (60, 220, 120)), (p & ~r, (235, 60, 60)), (r & ~p, (70, 140, 255))):
        base[m] = base[m] * 0.25 + np.array(c, dtype=np.float32) * 0.75
    return Image.fromarray(base.clip(0, 255).astype(np.uint8))


def iou_pter(ref: np.ndarray, pred: np.ndarray) -> float:
    valid = ref != IGNORE
    r, p = (ref == 2) & valid, (pred == 2) & valid
    u = (r | p).sum()
    return float((r & p).sum() / u) if u else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "ml/data/v2"))
    ap.add_argument("--models", default=str(ROOT / "backend/app/ml_models"))
    ap.add_argument("--out", default=str(ROOT / "docs/gallery/segmenter.png"))
    ap.add_argument("--n", type=int, default=6)
    args = ap.parse_args()

    import onnxruntime as ort

    data, models = Path(args.data), Path(args.models)
    meta = json.loads((models / "pterygium_image_models.json").read_text())
    sess = ort.InferenceSession(str(models / meta["segmenter"]["file"]), providers=["CPUExecutionProvider"])
    sw, sh = meta["segmenter"]["input"]
    cls_sess = ort.InferenceSession(str(models / meta["classifier"]["file"]), providers=["CPUExecutionProvider"])
    cw, ch = meta["classifier"]["input"]
    thr = float(meta["classifier"]["metrics"]["chosen_threshold"])
    pi = meta["classifier"]["classes"].index("pterygium")
    idx = pd.read_csv(data / "index.csv")
    test = idx[(idx.fold == 0) & (idx.pterygium_mask != "none")]

    rows = []
    for _, r in test.iterrows():
        img = Image.open(data / "images" / f"{r.id}.jpg").convert("RGB")
        ref = np.array(Image.open(data / "masks" / f"{r.id}.png"))
        pred = sess.run(None, {"image": svc._to_input(img, sw, sh, meta["mean"], meta["std"])})[0][0].argmax(0).astype(np.uint8)
        p = float(svc._softmax(cls_sess.run(None, {"image": svc._to_input(img, cw, ch, meta["mean"], meta["std"])})[0][0])[pi])
        rows.append((iou_pter(ref, pred), r, img, ref, pred, p))
    rows.sort(key=lambda t: -t[0])
    ious = np.array([t[0] for t in rows])
    TRUE_N = len(rows)
    print(f"{len(rows)} images | mean pterygium IoU {np.nanmean(ious):.3f} | median {np.nanmedian(ious):.3f} | min {ious.min():.3f} | max {ious.max():.3f}")
    pick = [rows[int(round(q * (len(rows) - 1)))] for q in np.linspace(0, 1, args.n)]

    W, PW, PH = 1920, 1920 // 4, 1920 // 4 * 3 // 4
    head, rowh = 132, PH + 46
    canvas = Image.new("RGB", (W, head + len(pick) * rowh + 70), (16, 20, 28))
    d = ImageDraw.Draw(canvas)
    d.text((24, 14), "Segmenter on held-out test images: reference vs prediction", font=font(38, True), fill=(235, 238, 245))
    d.text((24, 64), f"Pterygium IoU across the {len(rows)} test images with a reference mask: mean {np.nanmean(ious):.2f}, median {np.nanmedian(ious):.2f}, range {ious.min():.2f}-{ious.max():.2f}.  "
                     f"Rows run best to worst (evenly spaced, not cherry-picked).", font=font(20), fill=(150, 160, 178))
    d.text((24, 94), "Reference = SAM pseudo-mask inside the expert box (approximate).  Dimmed area = unlabelled/ignored in training and scoring.", font=font(20), fill=(150, 160, 178))
    titles = ["Photo", "Reference mask", "Model prediction", "Agreement"]
    for i, (iou, r, img, ref, pred, pp) in enumerate(pick):
        y = head + i * rowh
        panels = [img, paint(img, ref), paint(img, pred), agreement(img, ref, pred)]
        for j, p in enumerate(panels):
            tile = fit(p, PW, PH)
            td = ImageDraw.Draw(tile)
            if i == 0:
                td.text((8, 6), titles[j], font=font(18, True), fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
            canvas.paste(tile, (j * PW, y))
        td = ImageDraw.Draw(canvas)
        flagged = pp >= thr
        band_y = y + PH
        td.rectangle([0, band_y, W, band_y + 40], fill=(24, 30, 42))
        td.text((16, band_y + 6), mg.verdict_text(pp, thr), font=font(24, True), fill=(250, 204, 21) if flagged else (125, 211, 252))
        td.text((W // 2 + 40, band_y + 10), f"Segmentation vs reference: IoU {iou:.2f}   |   P(pterygium) = {pp:.2f}, flag at >= {thr:.2f}", font=font(19), fill=(200, 205, 215))
        label = f"IoU {iou:.2f}"
        bw = td.textlength(label, font=font(24, True))
        td.rounded_rectangle([PW * 4 - bw - 28, y + PH - 40, PW * 4 - 8, y + PH - 8], radius=8, fill=(16, 20, 28))
        td.text((PW * 4 - bw - 18, y + PH - 38), label, font=font(24, True), fill=(74, 222, 128) if iou >= 0.6 else (250, 204, 21) if iou >= 0.4 else (248, 113, 113))
        td.text((PW * 3 + 8, y + PH - 30), r.orig, font=font(15), fill=(200, 205, 215))
    ly = head + len(pick) * rowh + 16
    x = 24
    for name, c in (("cornea", COL[1]), ("pterygium", COL[2]), ("pupil", COL[3])):
        d.rectangle([x, ly + 4, x + 22, ly + 26], fill=c)
        d.text((x + 30, ly), name, font=font(20), fill=(235, 238, 245))
        x += 190
    x += 40
    d.text((x, ly), "Agreement panel:", font=font(20, True), fill=(235, 238, 245))
    x += 190
    for name, c in (("both agree", (60, 220, 120)), ("model only (extra)", (235, 60, 60)), ("reference only (missed)", (70, 140, 255))):
        d.rectangle([x, ly + 4, x + 22, ly + 26], fill=c)
        d.text((x + 30, ly), name, font=font(20), fill=(235, 238, 245))
        x += 60 + d.textlength(name, font=font(20))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(args.out)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
