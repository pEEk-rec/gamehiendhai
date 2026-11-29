"""
Leak check for the Q4 result: are any S4 photos (or crops / zooms of them) inside the training data of C2 or YOLO r2?
The audit's whole-photo dHash would miss crops and zooms, so this compares ImageNet CNN embeddings (EfficientNet-B2, global pool), cosine similarity:
  * S4 eye crops vs every training eye crop (SLID / S3 / POOL in ml/data/v3_crops)
  * S4 full photos vs every YOLO r2 train/val image
Writes docs/results/leak_check_s4.json and a sheet of the 16 closest S4-train pairs (docs/results/leak_check_s4_pairs.jpg) for visual review.

  ml/.venv/Scripts/python -I ml/v3/leak_check_s4.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import timm
import torch

ROOT = Path(__file__).resolve().parents[2]
CROPS, EXT, Y2 = ROOT / "ml/data/v3_crops", ROOT / "ml/data/external", ROOT / "ml/data/v3_yolo_r2/images"
dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model = timm.create_model("efficientnet_b2.ra_in1k", pretrained=True, num_classes=0).to(dev).eval()
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


@torch.no_grad()
def embed(paths: list[Path]) -> np.ndarray:
    out = []
    for i in range(0, len(paths), 64):
        xs = []
        for p in paths[i:i + 64]:
            im = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
            xs.append(((cv2.resize(im, (288, 288)).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1))
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            f = model(torch.from_numpy(np.stack(xs)).to(dev)).float()
        out.append(torch.nn.functional.normalize(f, dim=1).cpu().numpy())
    return np.concatenate(out)


def nearest(q: np.ndarray, db: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    sims = q @ db.T
    return sims.max(1), sims.argmax(1)


def main() -> None:
    rows = list(csv.DictReader(open(CROPS / "index.csv")))
    s4c = [CROPS / "images" / "S4" / f"{r['id']}.jpg" for r in rows if r["source"] == "S4"]
    trc = [CROPS / "images" / r["source"] / f"{r['id']}.jpg" for r in rows if r["source"] in ("SLID", "S3", "POOL")]
    s4f = [EXT / r["file"] for r in csv.DictReader(open(EXT / "clean_index.csv")) if r["source"] == "S4" and r["keep"] == "1"]
    yt = sorted((Y2 / "train").glob("*.jpg")) + sorted((Y2 / "val").glob("*.jpg"))
    yt = [p for p in yt if not p.name.startswith("bg_flower_")]
    res = {}
    pairs = []
    for name, q, db in (("crops_vs_C2_training_crops", s4c, trc), ("full_photos_vs_YOLO_r2_train_val", s4f, yt)):
        eq, ed = embed(q), embed(db)
        best, idx = nearest(eq, ed)
        # reference: how similar are S4 photos to EACH OTHER's nearest neighbour (same-dataset baseline)
        self_s = eq @ eq.T; np.fill_diagonal(self_s, -1); s4_self = self_s.max(1)
        res[name] = {"n_query": len(q), "n_train": len(db), "max_sim": round(float(best.max()), 4), "p99_sim": round(float(np.percentile(best, 99)), 4),
                     "median_sim": round(float(np.median(best)), 4), "n_ge_0.95": int((best >= 0.95).sum()), "n_ge_0.90": int((best >= 0.90).sum()),
                     "s4_to_s4_median_nearest_sim": round(float(np.median(s4_self)), 4)}
        for i in np.argsort(-best)[:8]:
            pairs.append((q[i], db[idx[i]], float(best[i]), name.split("_")[0]))
    tiles = []
    for a, b, s, kind in pairs:
        A = cv2.resize(cv2.imread(str(a)), (200, 200)); B = cv2.resize(cv2.imread(str(b)), (200, 200))
        cv2.putText(A, f"S4 {kind} {s:.3f}", (4, 18), 0, 0.5, (0, 0, 255), 2); cv2.putText(B, b.parent.name[:12], (4, 18), 0, 0.5, (0, 255, 255), 2)
        tiles.append(np.hstack([A, B]))
    sheet = np.vstack([np.hstack(tiles[k:k + 4]) for k in range(0, 16, 4)])
    cv2.imwrite(str(ROOT / "docs/results/leak_check_s4_pairs.jpg"), sheet)
    (ROOT / "docs/results/leak_check_s4.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
