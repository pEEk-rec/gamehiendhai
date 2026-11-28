"""Build the held-out demo set served by the backend (backend/app/demo_testset).

Draws a seeded, class-stratified sample from the TEST fold (fold 0) of ml/data/v2/index.csv - the images the models
never trained on and never used for epoch/threshold selection - and copies the 512x384 images the evaluation used.
Writes manifest.json (id, original SLID file, true label, fold, sha256) and asserts the sample is disjoint from
the train (folds 2-4) and validation (fold 1) images.

Usage (repo root):  ml\\.venv\\Scripts\\python ml\\v2\\make_demo_testset.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TEST_FOLD, VAL_FOLD = 0, 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "ml/data/v2"))
    ap.add_argument("--out", default=str(ROOT / "backend/app/demo_testset"))
    ap.add_argument("--per-class", default="pterygium=32,pinguecula=28,other=60", help="images drawn per class (pterygium=32 is ALL test pterygium)")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    data, out = Path(args.data), Path(args.out)
    idx = pd.read_csv(data / "index.csv")
    want = {k: int(v) for k, v in (kv.split("=") for kv in args.per_class.split(","))}

    test = idx[idx.fold == TEST_FOLD]
    picked = []
    for label, n in want.items():
        pool = test[test.label == label]
        picked.append(pool.sample(n=min(n, len(pool)), random_state=args.seed))
    sel = pd.concat(picked).sort_values("id").reset_index(drop=True)

    # --- leakage audit: the sample must be disjoint from every non-test image (by id AND by file content)
    others = idx[idx.fold != TEST_FOLD]
    assert not set(sel.id) & set(others.id), "demo set overlaps train/val ids"
    assert (sel.fold == TEST_FOLD).all(), "non-test image selected"
    other_hash = {hashlib.sha256((data / "images" / f"{i}.jpg").read_bytes()).hexdigest() for i in others.id}

    (out / "images").mkdir(parents=True, exist_ok=True)
    for old in (out / "images").glob("*.jpg"):
        old.unlink()
    items = []
    for _, r in sel.iterrows():
        src = data / "images" / f"{r.id}.jpg"
        h = hashlib.sha256(src.read_bytes()).hexdigest()
        assert h not in other_hash, f"{r.id}: identical file content also present in train/val"
        shutil.copyfile(src, out / "images" / f"{r.id}.jpg")
        items.append({"id": r.id, "slid_file": r.orig, "label": r.label, "fold": int(r.fold), "sha256": h})

    manifest = {
        "description": "Seeded, class-stratified sample of the held-out TEST fold (fold 0) of SLID. Never used for training, epoch selection or threshold selection.",
        "split": "StratifiedGroupKFold(5) over near-duplicate groups; fold0=test, fold1=validation, folds2-4=train",
        "seed": args.seed,
        "test_fold_size": int(len(test)),
        "counts": {k: int((sel.label == k).sum()) for k in want},
        "audit": {"disjoint_from_train_val_ids": True, "no_identical_file_in_train_val": True, "checked_against_images": int(len(others))},
        "items": items,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    size = sum(p.stat().st_size for p in (out / "images").glob("*.jpg")) / 1e6
    print(f"wrote {len(items)} images ({size:.1f} MB) -> {out}")
    print("counts", manifest["counts"], "| audit vs", len(others), "non-test images: disjoint by id and by file hash")


if __name__ == "__main__":
    main()
