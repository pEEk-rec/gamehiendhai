"""Prediction gallery + data overview for slides / mentoring.

Runs the exported ONNX classifier + segmenter on held-out test-fold (fold 0) images and renders
one tile per case: original | segmentation overlay | occlusion heat-map | caption.

Fidelity: preprocessing, occlusion map, overlay drawing and grading are IMPORTED from the backend
(eye_screening_service / pterygium_grading), not re-implemented, so the gallery shows exactly what
the app would show. Backend infrastructure modules that are not installed in the ML venv
(psycopg, passlib, ...) are stubbed - none of them are used by the functions we call.

Usage (from repo root):
  ml\\.venv\\Scripts\\python ml\\v2\\make_gallery.py
Outputs: docs/gallery/*.png, docs/gallery/gallery.png (1920 px wide), docs/gallery/data_overview.png
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def import_service():
    """Import the backend service, stubbing any missing infrastructure dependency."""
    for _ in range(15):
        try:
            return importlib.import_module("app.services.eye_screening_service")
        except ModuleNotFoundError as e:
            name = (e.name or "").split(".")[0]
            if not name or name == "app":
                raise
            print(f"[stub] {name} not installed in this venv - stubbing")
            stub = MagicMock(name=name)
            sys.modules[name] = stub
            # submodules imported as "from x.y import z"
            for sub in ("rows", "types", "types.json", "errors"):
                sys.modules[f"{name}.{sub}"] = MagicMock(name=f"{name}.{sub}")
    raise RuntimeError("could not import eye_screening_service")


svc = import_service()
from app.services.pterygium_grading import grade_from_label_map  # noqa: E402

CLASSES = ["other", "pinguecula", "pterygium"]
TILE_W, PANEL_H, CAP_H = 960, 300, 136
PANEL_W = TILE_W // 3


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Letterbox into w x h on a dark background."""
    img = img.copy()
    img.thumbnail((w, h))
    canvas = Image.new("RGB", (w, h), (24, 28, 36))
    canvas.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return canvas


def predict(sess_cls, sess_seg, meta, img: Image.Image) -> dict:
    mean, std = meta["mean"], meta["std"]
    cw, ch = meta["classifier"]["input"]
    x = svc._to_input(img, cw, ch, mean, std)
    probs = svc._softmax(sess_cls.run(None, {"image": x})[0][0])
    pi = CLASSES.index("pterygium")
    out = {"probs": probs, "p_pter": float(probs[pi]), "x": x}
    sw, sh = meta["segmenter"]["input"]
    sp = sess_seg.run(None, {"image": svc._to_input(img, sw, sh, mean, std)})[0][0]
    labels = sp.argmax(0).astype(np.uint8)
    out["labels"] = labels
    out["grading"] = grade_from_label_map(labels)
    return out


def with_heat_and_overlay(sess_cls, out: dict, img: Image.Image) -> tuple[Image.Image, Image.Image]:
    analysis = {
        "labels": out["labels"],
        "grading": out["grading"],
        "heatmap": svc._occlusion_map(sess_cls, out["x"], CLASSES.index("pterygium"), out["p_pter"]),
    }
    seg, heat = svc._overlay_images(img, analysis)
    return seg, heat


def pick_cases(df: pd.DataFrame, thr: float) -> list[tuple[str, pd.Series]]:
    """3 correct pterygium (small/medium/large), 2 pinguecula not flagged, 1 normal, miss, false alarm."""
    flagged = df.p_pter >= thr
    cases: list[tuple[str, pd.Series]] = []
    used: set[str] = set()

    def take(tag: str, row: pd.Series) -> None:
        used.add(row.orig)
        cases.append((tag, row))

    ok_p = df[(df.label == "pterygium") & flagged & (df.pterygium_mask != "none") & (df.p_pter >= 0.7)].sort_values("pterygium_px")
    if len(ok_p) >= 3:
        for tag, q in (("Pterygium - small lesion", 0.1), ("Pterygium - medium lesion", 0.5), ("Pterygium - large lesion", 0.9)):
            take(tag, ok_p.iloc[int(q * (len(ok_p) - 1))])
    else:
        for i, (_, r) in enumerate(ok_p.iterrows()):
            take(f"Pterygium - case {i + 1}", r)

    ping = df[(df.label == "pinguecula") & ~flagged & ~df.orig.isin(used)].sort_values("p_ping", ascending=False)
    for _, r in ping.head(2).iterrows():
        take("Pinguecula - correctly NOT flagged", r)

    norm = df[(df.label == "other") & ~flagged & ~df.orig.isin(used)].sort_values("p_other", ascending=False)
    if len(norm):
        take("Normal / other", norm.iloc[0])

    miss = df[(df.label == "pterygium") & ~flagged].sort_values("p_pter")
    if len(miss):
        take("ERROR - missed pterygium", miss.iloc[-1])  # nearest miss (highest score below threshold)
    fa = df[(df.label != "pterygium") & flagged & ~df.orig.isin(used)].sort_values("p_pter", ascending=False)
    if len(fa):
        take(f"ERROR - false alarm ({fa.iloc[0].label})", fa.iloc[0])
    return cases


def caption(tag: str, row: pd.Series, out: dict, thr: float) -> Image.Image:
    g = out["grading"]
    flagged = out["p_pter"] >= thr
    truth_pos = row.label == "pterygium"
    correct = flagged == truth_pos
    pred_cls = CLASSES[int(np.argmax(out["probs"]))]
    cap = Image.new("RGB", (TILE_W, CAP_H), (16, 20, 28))
    d = ImageDraw.Draw(cap)
    good, bad, txt, dim = (74, 222, 128), (248, 113, 113), (235, 238, 245), (150, 160, 178)
    d.text((14, 8), tag, font=font(24, True), fill=txt)
    badge = "CORRECT" if correct else "WRONG"
    bw = d.textlength(badge, font=font(22, True))
    d.rounded_rectangle([TILE_W - bw - 34, 8, TILE_W - 12, 40], radius=8, fill=(good if correct else bad))
    d.text((TILE_W - bw - 23, 11), badge, font=font(22, True), fill=(10, 14, 20))
    if not flagged:
        grade = "not graded (below flag threshold)"
    elif not g.get("cornea_found"):
        grade = "cornea not found (retake)"
    elif not g.get("pterygium_found"):
        grade = "flagged, but no lesion outlined"
    else:
        grade = f"Grade {g['grade']}  |  {g['encroachment_mm']} mm onto cornea"
    d.text((14, 46), verdict_text(out["p_pter"], thr), font=font(24, True), fill=(250, 204, 21) if flagged else (125, 211, 252))
    d.text((14, 82), f"True label: {row.label}      Model class: {pred_cls}      {grade}", font=font(19), fill=txt)
    d.text((14, 110), f"P(pterygium) = {out['p_pter']:.2f}, flag at >= {thr:.2f}   |   {row.orig}  |  test fold (never trained on)", font=font(15), fill=dim)
    return cap


def verdict_text(p: float, thr: float) -> str:
    """Final per-case verdict with a confidence percentage.
    flagged  -> PTERYGIUM, confidence = P(pterygium); below 50% it is labelled low confidence / review
    unflagged-> NO PTERYGIUM, confidence = 1 - P(pterygium)"""
    if p >= thr:
        low = "  - low confidence, flagged for review" if p < 0.5 else ""
        return f"VERDICT: PTERYGIUM - {p * 100:.0f}% confidence{low}"
    return f"VERDICT: NO PTERYGIUM - {(1 - p) * 100:.0f}% confidence"


def make_tile(sess_cls, sess_seg, meta, img: Image.Image, tag: str, row: pd.Series, out: dict, thr: float) -> Image.Image:
    seg, heat = with_heat_and_overlay(sess_cls, out, img)
    tile = Image.new("RGB", (TILE_W, PANEL_H + CAP_H), (16, 20, 28))
    for i, (im, title) in enumerate(((img.convert("RGB"), "Photo"), (seg, "Segmentation"), (heat, "Why (occlusion)"))):
        panel = fit(im, PANEL_W, PANEL_H)
        ImageDraw.Draw(panel).text((8, 6), title, font=font(16, True), fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
        tile.paste(panel, (i * PANEL_W, 0))
    tile.paste(caption(tag, row, out, thr), (0, PANEL_H))
    return tile


def combined(tiles: list[Image.Image], title: str, sub: str, width: int = 1920) -> Image.Image:
    cols, gap, pad, head = 2, 0, 0, 120
    th = tiles[0].height
    rows = (len(tiles) + cols - 1) // cols
    canvas = Image.new("RGB", (width, head + rows * th), (16, 20, 28))
    d = ImageDraw.Draw(canvas)
    d.text((24, 16), title, font=font(40, True), fill=(235, 238, 245))
    d.text((24, 70), sub, font=font(22), fill=(150, 160, 178))
    for i, t in enumerate(tiles):
        canvas.paste(t, ((i % cols) * (width // cols), head + (i // cols) * th))
    return canvas


def data_overview(df_all: pd.DataFrame, report: dict, images_dir: Path, out_png: Path, seed: int = 7) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    bg, fg, dim = "#10141c", "#ebeef5", "#96a0b2"
    rng = np.random.default_rng(seed)
    fig = plt.figure(figsize=(19.2, 10.8), facecolor=bg)
    gs = fig.add_gridspec(4, 8, height_ratios=[1.25, 1, 1, 1], hspace=0.3, wspace=0.04, left=0.03, right=0.97, top=0.8, bottom=0.03)
    fig.suptitle("SLID training data: 2,617 slit-lamp images, leak-aware 5-fold split", color=fg, fontsize=26, fontweight="bold", x=0.03, ha="left", y=0.97)

    # class counts
    ax = fig.add_subplot(gs[0, 0:3], facecolor=bg)
    counts = report["by_label"]
    names = ["other", "pinguecula", "pterygium"]
    cols = ["#5b8def", "#e7b84a", "#e05252"]
    bars = ax.bar(names, [counts[n] for n in names], color=cols)
    for b, n in zip(bars, names):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 25, f"{counts[n]:,}", ha="center", color=fg, fontsize=15)
    ax.set_ylim(0, max(counts.values()) * 1.15)
    ax.set_title("Images per class", color=fg, fontsize=16, loc="left", pad=14)
    ax.tick_params(colors=dim, labelsize=13)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_yticks([])

    # fold balance table
    ax = fig.add_subplot(gs[0, 3:8], facecolor=bg)
    ax.axis("off")
    ax.set_title("Fold balance (fold 0 = test, fold 1 = validation, folds 2-4 = train)", color=fg, fontsize=16, loc="left", pad=14)
    bl = report["by_label_and_fold"]
    rows = [[f"fold {f}" + (" (test)" if f == "0" else " (val)" if f == "1" else ""), *[bl[f][n] for n in names], sum(bl[f][n] for n in names)] for f in sorted(bl)]
    tbl = ax.table(cellText=rows, colLabels=["", *names, "total"], loc="center", cellLoc="center")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(14)
    tbl.scale(1, 1.8)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_facecolor("#1a2030" if r else "#232b40")
        cell.set_edgecolor(bg)
        cell.get_text().set_color(fg)
    fig.text(0.03, 0.91, f"{report.get('groups', '?')} look-alike groups kept whole inside one fold; pterygium masks: {report['pterygium_with_pixel_mask']}/{counts['pterygium']} SAM-assisted pseudo-masks",
             color=dim, fontsize=13)

    # 8 examples per class
    for r, (n, c) in enumerate(zip(names, cols), start=1):
        pool = df_all[df_all.label == n].orig.tolist()
        pick = rng.choice(len(pool), size=8, replace=False)
        for k, idx in enumerate(sorted(pick)):
            ax = fig.add_subplot(gs[r, k])
            p = images_dir / pool[idx]
            if p.exists():
                ax.imshow(Image.open(p).convert("RGB"))
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_edgecolor(c)
                s.set_linewidth(3)
            if k == 0:
                ax.set_ylabel(n, color=c, fontsize=17, fontweight="bold")
    fig.savefig(out_png, dpi=100, facecolor=bg)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "ml/data/v2"))
    ap.add_argument("--images", default=str(ROOT / "ml/data/slid_images/Original_Slit-lamp_Images"))
    ap.add_argument("--models", default=str(ROOT / "backend/app/ml_models"))
    ap.add_argument("--out", default=str(ROOT / "docs/gallery"))
    ap.add_argument("--fold", type=int, default=0)
    args = ap.parse_args()

    import onnxruntime as ort

    models, out_dir, images = Path(args.models), Path(args.out), Path(args.images)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads((models / "pterygium_image_models.json").read_text())
    thr = float(meta["classifier"]["metrics"]["chosen_threshold"])
    prov = ["CPUExecutionProvider"]
    sess_cls = ort.InferenceSession(str(models / meta["classifier"]["file"]), providers=prov)
    sess_seg = ort.InferenceSession(str(models / meta["segmenter"]["file"]), providers=prov)

    index = pd.read_csv(Path(args.data) / "index.csv")
    test = index[index.fold == args.fold].reset_index(drop=True)
    print(f"scoring {len(test)} fold-{args.fold} images (threshold {thr}) ...")
    rows = []
    for _, r in test.iterrows():
        img = Image.open(images / r.orig).convert("RGB")
        s = svc._softmax(sess_cls.run(None, {"image": svc._to_input(img, *meta["classifier"]["input"], meta["mean"], meta["std"])})[0][0])
        rows.append({**r.to_dict(), "p_other": float(s[0]), "p_ping": float(s[1]), "p_pter": float(s[2])})
    df = pd.DataFrame(rows).rename(columns={"pterygium_mask": "pterygium_mask"})
    cases = pick_cases(df, thr)

    tiles = []
    for i, (tag, row) in enumerate(cases, start=1):
        img = Image.open(images / row.orig).convert("RGB")
        out = predict(sess_cls, sess_seg, meta, img)
        tile = make_tile(sess_cls, sess_seg, meta, img, tag, row, out, thr)
        slug = "".join(ch if ch.isalnum() else "_" for ch in tag.lower()).strip("_")
        tile.save(out_dir / f"{i:02d}_{slug}_{Path(row.orig).stem}.png")
        tiles.append(tile)
        print(f"  {i:02d} {tag:<40} {row.orig:<10} true={row.label:<11} P(pter)={out['p_pter']:.2f}")

    seg_m = (meta.get("segmenter") or {}).get("metrics", {})
    iou = seg_m.get("iou", {})
    sub = f"Held-out test fold (never trained on). Flag threshold {thr:.2f} chosen on validation. " + (
        f"Segmentation IoU: cornea {iou.get('cornea', '?')}, pterygium {iou.get('pterygium', '?')}, pupil {iou.get('pupil', '?')}." if iou else "")
    combined(tiles, "CareSync Eye - what the model sees, including where it fails", sub).save(out_dir / "gallery.png")
    report = json.loads((Path(args.data) / "data_report.json").read_text())
    data_overview(index, report, images, out_dir / "data_overview.png")
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main()
