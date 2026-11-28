"""
G1: classifier 4-fold CV on SLID folds 1-4 (v2 recipe). Fold 0 stays sealed (only scored, never used for any choice).

For each k in {1,2,3,4}: train on folds {1..4}\{k}, early-stop on fold k, save
  - oof logits for fold k   (-> temperature + thresholds from ~130 positives instead of 33)
  - fold-0 logits            (-> ensemble test score)
  - ONNX model
to ml/v3/runs/G1/fold{k}/. Production models in backend/app/ml_models are NOT touched.

  ml/.venv/Scripts/python ml/v3/train_cv.py --data ml/data/v2 [--folds 1 2 3 4] [--epochs 25]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))
import train_v2 as v2  # noqa: E402

RUNS = Path(__file__).resolve().parent / "runs" / "G1"


@torch.no_grad()
def logits_of(model, loader, dev) -> tuple[np.ndarray, np.ndarray]:
    model.eval(); zs, ys = [], []
    for x, y in loader:
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            zs.append(model(x.to(dev)).float().cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(zs), np.concatenate(ys)


def run_fold(k: int, data: Path, rows: list[dict], dev, epochs: int, bs: int, workers: int) -> dict:
    out = RUNS / f"fold{k}"; out.mkdir(parents=True, exist_ok=True)
    tr = [r for r in rows if r["fold"] >= 1 and r["fold"] != k]
    va = [r for r in rows if r["fold"] == k]
    te = [r for r in rows if r["fold"] == 0]
    cnt = {c: max(1, sum(r["label"] == c for r in tr)) for c in v2.CLASSES}
    sampler = WeightedRandomSampler([1.0 / cnt[r["label"]] for r in tr], num_samples=len(tr), replacement=True)
    tl = DataLoader(v2.ClsDS(data, tr, True), bs, sampler=sampler, num_workers=workers, persistent_workers=workers > 0, drop_last=True)
    vl = DataLoader(v2.ClsDS(data, va, False), 64, num_workers=workers)
    el = DataLoader(v2.ClsDS(data, te, False), 64, num_workers=workers)

    v2.seed_all(42 + k)
    model = v2.build_cls().to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-2)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-4, total_steps=epochs * len(tl), pct_start=0.15)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    best, best_state, hist = -1.0, None, []
    for ep in range(epochs):
        model.train(); t0 = time.time(); tot = 0.0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                loss = F.cross_entropy(model(x), y, label_smoothing=0.05)
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += float(loss)
        z, y = logits_of(model, vl, dev)
        auc = float(roc_auc_score((y == 2).astype(int), torch.softmax(torch.from_numpy(z), 1)[:, 2].numpy()))
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "val_auc": round(auc, 4)})
        print(f"[G1 fold{k}] ep {ep + 1}/{epochs} loss={tot / len(tl):.3f} val AUC={auc:.4f} ({time.time() - t0:.0f}s)", flush=True)
        if auc >= best:
            best, best_state = auc, {kk: v.detach().cpu().clone() for kk, v in model.state_dict().items()}
    model.load_state_dict(best_state)

    zv, yv = logits_of(model, vl, dev)
    zt, yt = logits_of(model, el, dev)
    np.savez(out / "logits.npz", val_ids=np.array([r["id"] for r in va]), val_logits=zv, val_y=yv,
             test_ids=np.array([r["id"] for r in te]), test_logits=zt, test_y=yt)
    v2.export_onnx(model, out / "classifier.onnx", (1, 3, v2.CLS_H, v2.CLS_W))
    pt = torch.softmax(torch.from_numpy(zt), 1)[:, 2].numpy()
    summ = {"fold": k, "train": len(tr), "val": len(va), "val_pterygium": int((yv == 2).sum()),
            "best_val_auc": round(best, 4), "test_auc_single": round(float(roc_auc_score((yt == 2).astype(int), pt)), 4),
            "history": hist}
    (out / "summary.json").write_text(json.dumps(summ, indent=2))
    print(json.dumps({kk: v for kk, v in summ.items() if kk != "history"}), flush=True)
    return summ


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--folds", type=int, nargs="+", default=[1, 2, 3, 4])
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--bs", type=int, default=24)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    dev = v2.device(); print("device:", dev, flush=True)
    rows = v2.read_index(args.data)
    for k in args.folds:
        if (RUNS / f"fold{k}" / "summary.json").exists():
            print(f"[G1] fold{k} already done, skipping", flush=True); continue
        run_fold(k, args.data, rows, dev, args.epochs, args.bs, args.workers)
    print("[G1] DONE", flush=True)


if __name__ == "__main__":
    main()
