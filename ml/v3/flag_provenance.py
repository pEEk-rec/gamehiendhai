"""
Questionable-provenance screen (paper figures, captions, text overlays, watermarks) for the images C2 can train on: S3 kept + pool kept.
No OCR is available, so candidates are found with a heuristic and then CHECKED BY EYE on a contact sheet before anything is dropped:
  * a near-white band (>= 55% of pixels >= 235) in the top or bottom 22% of the photo that also has dense thin dark strokes (caption text), or
  * a large near-white page area (>= 45% of the photo) with text-like stroke density (figure on a page), or
  * dense text-like strokes in a bottom/top corner strip (watermark / credit line, e.g. '(c)ECN').
Writes ml/data/provenance_candidates.csv and docs/results/provenance_candidates.jpg. The confirmed list (after review) is
ml/data/provenance_exclude.csv, read by make_eye_crops.py.

  ml/.venv/Scripts/python -I ml/v3/flag_provenance.py
"""
from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def text_density(gray: np.ndarray) -> float:
    """Fraction of pixels on thin dark-on-light strokes (black-hat transform), a cheap proxy for printed text."""
    bh = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
    return float((bh > 40).mean())


def score(path: Path) -> dict:
    img = cv2.imread(str(path)); g = cv2.cvtColor(cv2.resize(img, (384, 384), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h = g.shape[0]; band = int(0.22 * h)
    out = {}
    for name, sl in (("top", g[:band]), ("bottom", g[-band:])):
        out[f"{name}_white"] = float((sl >= 235).mean()); out[f"{name}_text"] = text_density(sl)
    out["page_white"] = float((g >= 235).mean()); out["page_text"] = text_density(g)
    strip = np.concatenate([g[-int(0.12 * h):, :int(0.45 * h)].ravel(), g[-int(0.12 * h):, -int(0.45 * h):].ravel()])
    out["corner_text"] = text_density(np.vstack([g[-int(0.12 * h):, :int(0.45 * h)], g[-int(0.12 * h):, -int(0.45 * h):]]))
    caption = any(out[f"{b}_white"] >= 0.55 and out[f"{b}_text"] >= 0.02 for b in ("top", "bottom"))
    page = out["page_white"] >= 0.45 and out["page_text"] >= 0.015
    mark = out["corner_text"] >= 0.06
    out["flag"] = "caption" if caption else "page" if page else "watermark" if mark else ""
    return out


def main() -> None:
    items = []
    for r in csv.DictReader(open(ROOT / "ml/data/external/clean_index.csv")):
        if r["keep"] == "1" and r["source"] == "S3": items.append(("S3", r["file"], ROOT / "ml/data/external" / r["file"]))
    for r in csv.DictReader(open(ROOT / "ml/data/phone_pool/clean_index_phone.csv", encoding="utf-8")):
        if r["keep"] == "1": items.append(("POOL", r["file"], ROOT / "ml/data/phone_pool/x" / r["file"]))
    rows = []
    for src, f, p in items:
        s = score(p)
        if s["flag"]: rows.append({"source": src, "file": f, "flag": s["flag"], **{k: round(v, 3) for k, v in s.items() if k != "flag"}})
    with open(ROOT / "ml/data/provenance_candidates.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["source", "file", "flag", "top_white", "top_text", "bottom_white", "bottom_text", "page_white", "page_text", "corner_text"]); w.writeheader(); w.writerows(rows)
    print("screened", len(items), "flagged", len(rows), {k: sum(r["flag"] == k for r in rows) for k in ("caption", "page", "watermark")})
    tiles = []
    for i, r in enumerate(rows[:60]):
        p = (ROOT / "ml/data/external" / r["file"]) if r["source"] == "S3" else (ROOT / "ml/data/phone_pool/x" / r["file"])
        t = cv2.resize(cv2.imread(str(p)), (190, 190)); cv2.putText(t, f"{i} {r['flag'][:4]}", (4, 18), 0, 0.55, (0, 0, 255), 2); tiles.append(t)
    while len(tiles) % 10: tiles.append(np.zeros((190, 190, 3), np.uint8))
    if tiles: cv2.imwrite(str(ROOT / "docs/results/provenance_candidates.jpg"), np.vstack([np.hstack(tiles[k:k + 10]) for k in range(0, len(tiles), 10)]))


if __name__ == "__main__":
    main()
