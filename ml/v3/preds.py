"""
Per-image predictions for every evaluation: ml/v3/preds/<eval_name>.csv. All figures are drawn from these files (make_figures.py), never from
typed numbers. Contains dataset image IDs only (no file paths, no phone photos of team members); the folder is git-ignored anyway.
"""
from __future__ import annotations

import csv
from pathlib import Path

PREDS = Path(__file__).resolve().parent / "preds"
COLS = ["id", "source", "label", "fold", "variant", "model", "raw_score", "p_cal", "tier", "trust_passed", "trust_reasons", "energy",
        "mm", "grade", "eye_crop", "extra"]


def save_preds(name: str, rows: list[dict]) -> Path:
    PREDS.mkdir(exist_ok=True)
    p = PREDS / f"{name}.csv"
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in COLS})
    return p


def load_preds(name: str) -> list[dict]:
    p = PREDS / f"{name}.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k in ("raw_score", "p_cal", "energy", "mm"):
            r[k] = float(r[k]) if r.get(k) not in ("", None) else None
    return rows
