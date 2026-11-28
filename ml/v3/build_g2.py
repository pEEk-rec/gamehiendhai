"""
G2 dataset (model B classifier): SLID (unchanged folds) + audited S3, eye-cropped with the SAME function for every image
(ml/v3/eye_crop.py; photos with no detectable face pass through unchanged). Training images with two detected eyes keep the one
nearer the camera (larger iris) so a lesion in one eye cannot mislabel the other eye's crop.
Deliberately NOT included:  S4 (the fully held-out external test)  and  S2 (100% pterygium -> would teach a source shortcut;
S2 is used for the segmenter only, G3).

S3 fold assignment = stable hash of the duplicate CLUSTER (augmented copies never straddle splits):
   cluster % 5 == 0 -> fold -1 (held out: S3 external test, excluded from training/validation)
   else             -> folds 1..4 (fold 1 = early stopping, 2-4 = train; fold 0 stays SLID's sealed test)

  ml/.venv_mp/Scripts/python -I ml/v3/build_g2.py   -> ml/data/v3_g2/{index.csv,images/}
"""
from __future__ import annotations

import csv
import hashlib
import shutil
import sys
from collections import Counter
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v3"))
from eye_crop import EyeCropper  # noqa: E402

EXT, SLID, OUT = ROOT / "ml/data/external", ROOT / "ml/data/v2", ROOT / "ml/data/v3_g2"


def bucket(cluster: str) -> int:
    return int(hashlib.sha256(cluster.encode()).hexdigest(), 16) % 5


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "images").mkdir(parents=True)
    crop, rows, cropped = EyeCropper(), [], Counter()

    def save(i: str, bgr) -> str:
        c = crop.crop(bgr)
        best = max(c, key=lambda d: d["iris_radius_px"] or 0)
        cv2.imwrite(str(OUT / "images" / f"{i}.jpg"), best["image"], [cv2.IMWRITE_JPEG_QUALITY, 95])
        return best["method"]

    for r in csv.DictReader(open(SLID / "index.csv")):
        m = save(r["id"], cv2.imread(str(SLID / "images" / f"{r['id']}.jpg")))
        cropped[("slid", m)] += 1
        rows.append({"id": r["id"], "source": "slid", "label": r["label"], "fold": r["fold"], "has_anatomy": r["has_anatomy"],
                     "pterygium_px": r["pterygium_px"], "group": r["group"], "cluster": ""})
    n = 0
    for r in csv.DictReader(open(EXT / "clean_index.csv")):
        if r["keep"] != "1" or r["source"] != "S3":
            continue
        b = bucket(r["cluster"]); i = f"s3_{n}"; n += 1
        m = save(i, cv2.imread(str(EXT / r["file"])))
        cropped[("s3", m)] += 1
        rows.append({"id": i, "source": "S3", "label": r["label"], "fold": -1 if b == 0 else b, "has_anatomy": 0, "pterygium_px": 0,
                     "group": r["cluster"], "cluster": r["cluster"]})
    with open(OUT / "index.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("crop methods:", dict(cropped))
    c = Counter((r["source"], str(r["fold"]), r["label"]) for r in rows)
    for k in sorted(c): print(k, c[k])


if __name__ == "__main__":
    main()
