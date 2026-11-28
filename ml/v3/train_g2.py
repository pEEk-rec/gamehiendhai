"""
G2 = model B: v2 recipe on eye-cropped SLID + S3 (ml/data/v3_g2, see build_g2.py) with stronger phone-style augmentation.
Differences from v2.train_cls: sampling is balanced by SOURCE (equal total weight per source, classes balanced inside each),
and every evaluation reports AUC PER SOURCE so a source shortcut cannot hide. Test = SLID fold 0 (sealed) + S3 held-out clusters
(fold -1). S4 is evaluated separately by external_eval.py. Writes only to ml/v3/runs/G2/.

  ml/.venv/Scripts/python ml/v3/train_g2.py [--epochs 25] [--workers 6]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import albumentations as A
import cv2
import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))
import train_v2 as v2  # noqa: E402

DATA = Path(__file__).resolve().parents[2] / "ml/data/v3_g2"
OUT = Path(__file__).resolve().parent / "runs" / "G2"


def strong_aug(w: int, h: int) -> A.Compose:
    return A.Compose([
        A.HorizontalFlip(p=0.5),
        A.Affine(scale=(0.7, 1.3), translate_percent=(-0.12, 0.12), rotate=(-20, 20),
                 border_mode=cv2.BORDER_CONSTANT, fill=0, fill_mask=v2.IGNORE, p=0.9),
        A.Perspective(scale=(0.02, 0.08), p=0.3),
        A.OneOf([A.MotionBlur(blur_limit=(3, 11)), A.GaussianBlur(blur_limit=(3, 9)), A.Defocus(radius=(1, 4))], p=0.5),
        A.ColorJitter(0.4, 0.4, 0.35, 0.05, p=0.8),
        A.RandomBrightnessContrast(brightness_limit=(-0.45, 0.25), contrast_limit=(-0.3, 0.3), p=0.5),
        A.RandomGamma(gamma_limit=(60, 150), p=0.4),
        A.RandomShadow(p=0.2),
        A.RandomSunFlare(flare_roi=(0.1, 0.1, 0.9, 0.9), src_radius=60, p=0.15),
        A.OneOf([A.GaussNoise(std_range=(0.02, 0.1)), A.ISONoise()], p=0.35),
        A.Downscale(scale_range=(0.3, 0.8), p=0.3),
        A.ImageCompression(quality_range=(20, 90), p=0.6),
        A.CLAHE(p=0.1),
        A.Resize(h, w),
    ])


@torch.no_grad()
def scores(model, loader, dev) -> tuple[np.ndarray, np.ndarray]:
    model.eval(); zs, ys = [], []
    for x, y in loader:
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            zs.append(model(x.to(dev)).float().cpu().numpy())
        ys.append(y.numpy())
    z = np.concatenate(zs)
    return torch.softmax(torch.from_numpy(z), 1)[:, 2].numpy(), np.concatenate(ys)


def per_source_auc(rows: list[dict], p: np.ndarray, y: np.ndarray) -> dict:
    out = {}
    for s in sorted({r["source"] for r in rows}):
        m = np.array([r["source"] == s for r in rows])
        yy = (y[m] == 2).astype(int)
        out[s] = {"n": int(m.sum()), "n_pos": int(yy.sum()), "auc": round(float(roc_auc_score(yy, p[m])), 4) if 0 < yy.sum() < len(yy) else None}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--bs", type=int, default=24)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    v2.phone_aug = strong_aug  # ClsDS reads this name at construction time
    v2.seed_all(7); dev = v2.device(); print("device:", dev, flush=True)
    rows = v2.read_index(DATA)
    tr = [r for r in rows if r["fold"] >= 2]; va = [r for r in rows if r["fold"] == 1]
    te = [r for r in rows if r["fold"] == 0 or (r["fold"] == -1 and r["source"] == "S3")]
    # equal total weight per source; classes balanced within a source
    cnt = {}
    for r in tr: cnt[(r["source"], r["label"])] = cnt.get((r["source"], r["label"]), 0) + 1
    nsrc = {s: len({c for (ss, c) in cnt if ss == s}) for s in {r["source"] for r in tr}}
    w = [1.0 / (cnt[(r["source"], r["label"])] * nsrc[r["source"]]) for r in tr]
    sampler = WeightedRandomSampler(w, num_samples=len(tr), replacement=True)
    tl = DataLoader(v2.ClsDS(DATA, tr, True), a.bs, sampler=sampler, num_workers=a.workers, persistent_workers=True, drop_last=True)
    vl = DataLoader(v2.ClsDS(DATA, va, False), 64, num_workers=a.workers)
    el = DataLoader(v2.ClsDS(DATA, te, False), 64, num_workers=a.workers)

    model = v2.build_cls().to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-2)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-4, total_steps=a.epochs * len(tl), pct_start=0.15)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    OUT.mkdir(parents=True, exist_ok=True)
    best, best_state, hist = -1.0, None, []
    for ep in range(a.epochs):
        model.train(); t0 = time.time(); tot = 0.0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                loss = F.cross_entropy(model(x), y, label_smoothing=0.05)
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += float(loss)
        p, y = scores(model, vl, dev)
        ps = per_source_auc(va, p, y)
        # model selection: the WORST source's AUC, so neither source is sacrificed
        sel = min(v["auc"] for v in ps.values() if v["auc"] is not None)
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "val_auc_per_source": {k: v["auc"] for k, v in ps.items()}})
        print(f"[G2] ep {ep + 1}/{a.epochs} loss={tot / len(tl):.3f} val AUC per source={ {k: v['auc'] for k, v in ps.items()} } ({time.time() - t0:.0f}s)", flush=True)
        if sel >= best:
            best, best_state = sel, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    pt, yt = scores(model, el, dev)
    res = {"selection": "best epoch by worst-source val AUC", "best_worst_source_val_auc": round(best, 4),
           "test_per_source": per_source_auc(te, pt, yt), "history": hist}
    v2.export_onnx(model, OUT / "classifier.onnx", (1, 3, v2.CLS_H, v2.CLS_W))
    (OUT / "metrics.json").write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "history"}, indent=2), flush=True)
    print("[G2] DONE", flush=True)


if __name__ == "__main__":
    main()
