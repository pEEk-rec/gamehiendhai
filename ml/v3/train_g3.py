"""
G3: segmenter retrained on SLID (full anatomy + SAM masks, as v2) + S2/S3 hand-drawn pterygium masks.
Loss on S2/S3 images (we do NOT know their cornea/pupil/background):
   annotated lesion pixels      -> cross-entropy + dice with label 'pterygium'
   all other pixels             -> ONLY a 'not pterygium' penalty  -log(1 - p_pterygium)   (no forced background/cornea/pupil)
   padding from augmentation    -> ignored
S2/S3 negatives (no pterygium) get the penalty on every pixel. SLID rows use the v2 loss unchanged.
Model selection = mean of SLID cornea IoU, SLID pupil IoU, SLID lesion IoU and S2/S3 val lesion IoU (fold 1).
S4 never used. Writes only to ml/v3/runs/G3/ ; the production segmenter is untouched until the acceptance rule passes:
   S2/S3 held-out lesion IoU up >= 0.05 vs the production segmenter AND SLID cornea/pupil IoU drop <= 0.01.

  ml/.venv/Scripts/python ml/v3/train_g3.py [--epochs 30] [--workers 8]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import albumentations as A
import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import ConcatDataset, DataLoader, Dataset, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))
import train_v2 as v2  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SLID, G3 = ROOT / "ml/data/v2", ROOT / "ml/data/v3_g3"
OUT = Path(__file__).resolve().parent / "runs" / "G3"


class DS(Dataset):
    """Returns (image, mask, is_external). External mask: 2 = lesion, 0 = unknown/not-lesion, 255 = augmentation padding."""
    def __init__(self, root: Path, rows: list[dict], train: bool, external: bool):
        self.root, self.rows, self.ext = root, rows, external
        self.tf = v2.phone_aug(v2.SEG_W, v2.SEG_H) if train else A.Compose([A.Resize(v2.SEG_H, v2.SEG_W)])

    def __len__(self): return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        img = v2.load_rgb(self.root / "images" / f"{r['id']}.jpg")
        m = cv2.imread(str(self.root / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE)
        o = self.tf(image=img, mask=m)
        return v2.to_tensor(o["image"]), torch.from_numpy(o["mask"].astype(np.int64)), int(self.ext)


def ext_rows() -> list[dict]:
    rows = list(csv.DictReader(open(G3 / "index.csv")))
    for r in rows: r["fold"] = int(r["fold"])
    return rows


@torch.no_grad()
def lesion_iou(model, loader, dev) -> float:
    """IoU of class 'pterygium' on external pos images: lesion (2) vs predicted pterygium; 255 padding ignored."""
    model.eval(); inter = union = 0
    for x, y, _ in loader:
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            pred = model(x.to(dev)).argmax(1).cpu().numpy()
        y = y.numpy(); valid = y != v2.IGNORE
        p, t = (pred == 2) & valid, (y == 2) & valid
        inter += (p & t).sum(); union += (p | t).sum()
    return float(inter / max(1, union))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--bs", type=int, default=8)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    v2.seed_all(11); dev = v2.device(); print("device:", dev, flush=True)
    srows = [r for r in v2.read_index(SLID) if r["has_anatomy"] or r["pterygium_px"] > 0]
    s_tr = [r for r in srows if r["fold"] >= 2]; s_va = [r for r in srows if r["fold"] == 1]; s_te = [r for r in srows if r["fold"] == 0]
    erows = ext_rows()
    e_tr = [r for r in erows if r["fold"] >= 2]; e_va = [r for r in erows if r["fold"] == 1 and r["kind"] == "pos"]
    e_te = [r for r in erows if r["fold"] == -1 and r["kind"] == "pos"]

    w = [6.0 if r["pterygium_px"] > 0 else 2.0 if r["label"] == "pinguecula" else 1.0 for r in s_tr] + \
        [3.0 if r["kind"] == "pos" else 1.0 for r in e_tr]
    ds = ConcatDataset([DS(SLID, s_tr, True, False), DS(G3, e_tr, True, True)])
    tl = DataLoader(ds, a.bs, sampler=WeightedRandomSampler(w, len(ds), replacement=True), num_workers=a.workers, persistent_workers=True, drop_last=True)
    svl = DataLoader(v2.SegDS(SLID, s_va, False), a.bs, num_workers=a.workers)
    evl = DataLoader(DS(G3, e_va, False, True), a.bs, num_workers=a.workers)

    model = v2.build_seg().to(dev)
    cw = torch.tensor([1.0, 1.0, 3.0, 1.5], device=dev)
    opt = torch.optim.AdamW(model.parameters(), lr=5e-4, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=5e-4, total_steps=a.epochs * len(tl), pct_start=0.1)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    OUT.mkdir(parents=True, exist_ok=True)
    best, best_state, hist = -1.0, None, []
    for ep in range(a.epochs):
        model.train(); t0 = time.time(); tot = 0.0
        for x, y, ext in tl:
            x, y, ext = x.to(dev), y.to(dev), ext.to(dev).bool()
            e = ext[:, None, None]
            y_ce = torch.where(e & (y == 0), torch.full_like(y, v2.IGNORE), y)  # external: only lesion pixels get a class label
            pen = e & (y == 0)  # external, not lesion, not padding
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                out = model(x)
                loss = F.cross_entropy(out.float(), y_ce, weight=cw, ignore_index=v2.IGNORE) + v2.dice_loss(out, y_ce)
                p2 = torch.softmax(out.float(), 1)[:, 2]
                if pen.any():
                    loss = loss + (-torch.log((1 - p2[pen]).clamp_min(1e-4))).mean()
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += float(loss.detach())
        iou = v2.seg_eval(model, svl, dev); eiou = lesion_iou(model, evl, dev)
        score = float(iou[1] + iou[2] + iou[3] + eiou) / 4
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "slid_val_iou": [round(float(v), 4) for v in iou], "ext_val_lesion_iou": round(eiou, 4)})
        print(f"[G3] ep {ep + 1}/{a.epochs} loss={tot / len(tl):.3f} SLID IoU cornea={iou[1]:.3f} ptery={iou[2]:.3f} pupil={iou[3]:.3f} | S2/S3 val lesion IoU={eiou:.3f} ({time.time() - t0:.0f}s)", flush=True)
        if score >= best:
            best, best_state = score, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    sel = DataLoader(v2.SegDS(SLID, s_te, False), a.bs, num_workers=a.workers)
    iou_t = v2.seg_eval(model, sel, dev)
    by_src = {s: lesion_iou(model, DataLoader(DS(G3, [r for r in e_te if r["source"] == s], False, True), a.bs, num_workers=a.workers), dev) for s in ("S2", "S3")}
    res = {"slid_test_iou": {v2.SEG_CLASSES[i]: round(float(iou_t[i]), 4) for i in (1, 2, 3)},
           "heldout_lesion_iou": {k: round(v, 4) for k, v in by_src.items()}, "grading": v2.grading_agreement(model, SLID, s_te, dev), "history": hist}
    v2.export_onnx(v2.SegExport(model), OUT / "segmenter.onnx", (1, 3, v2.SEG_H, v2.SEG_W))
    (OUT / "metrics.json").write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "history"}, indent=2), flush=True)
    print("[G3] DONE", flush=True)


if __name__ == "__main__":
    main()
