"""
C2: EfficientNet-B2 at 384x288 on YOLO eye crops (ml/data/v3_crops, from make_eye_crops.py). Sources with pterygium positives that can be
trained on: SLID, S3, POOL (S4 is sealed and is NOT read here; S2 has no negatives and is segmenter-only).

Leave-one-source-out (--holdout SLID|S3|POOL): train on the other sources' train buckets (folds 2-4), early-stop on their validation bucket (fold 1)
using the WORST source's AUC, then test on the ENTIRE held-out source (never seen). --holdout none = the final all-source model
(internal tests only: SLID fold 0, S3 / POOL bucket 0). Sampling: equal weight per source, classes balanced within a source.
Style-shortcut countermeasures: random grayscale, strong colour/brightness jitter, blur, downscale, JPEG. Every result is paired with the
stats-only probe AUC on the same source (docs/results/probe_sources.json) = the shortcut gate: a candidate must beat it.

  ml/.venv/Scripts/python ml/v3/train_c2.py --holdout SLID [--epochs 14] -> ml/v3/runs/C2/<name>/, ml/v3/preds/c2_<name>.csv, docs/results/c2_<name>.json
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
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v2")); sys.path.insert(0, str(ROOT / "ml/v3"))
import train_v2 as v2  # noqa: E402
from preds import save_preds  # noqa: E402

CROPS = ROOT / "ml/data/v3_crops"
W, H = 384, 288
CLASSES = ["other", "pinguecula", "pterygium"]


def aug(train: bool) -> A.Compose:
    if not train:
        return A.Compose([A.Resize(H, W)])
    return A.Compose([
        A.HorizontalFlip(p=0.5),
        A.Affine(scale=(0.8, 1.2), translate_percent=(-0.08, 0.08), rotate=(-15, 15), border_mode=cv2.BORDER_REFLECT_101, p=0.8),
        A.ToGray(p=0.25), A.ColorJitter(0.45, 0.45, 0.45, 0.08, p=0.9), A.RandomGamma(gamma_limit=(60, 150), p=0.4),
        A.OneOf([A.MotionBlur(blur_limit=(3, 9)), A.GaussianBlur(blur_limit=(3, 7)), A.Defocus(radius=(1, 3))], p=0.35),
        A.OneOf([A.GaussNoise(std_range=(0.02, 0.08)), A.ISONoise()], p=0.3), A.Downscale(scale_range=(0.4, 0.8), p=0.25),
        A.ImageCompression(quality_range=(25, 90), p=0.5), A.Resize(H, W)])


class DS(Dataset):
    def __init__(self, rows: list[dict], train: bool):
        self.rows, self.tf = rows, aug(train)
    def __len__(self): return len(self.rows)
    def __getitem__(self, i):
        r = self.rows[i]
        img = cv2.cvtColor(cv2.imread(str(CROPS / "images" / r["source"] / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        return v2.to_tensor(self.tf(image=img)["image"]), CLASSES.index(r["label"])


@torch.no_grad()
def logits_of(model, rows, dev, bs=48):
    model.eval(); zs = []
    for x, _ in DataLoader(DS(rows, False), bs, num_workers=6):
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            zs.append(model(x.to(dev)).float().cpu().numpy())
    return np.concatenate(zs) if zs else np.zeros((0, 3))


def auc_ci(y, s, n=500):
    y, s = np.asarray(y), np.asarray(s)
    if len(set(y)) < 2: return None
    rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], s[i]))
    return [round(float(roc_auc_score(y, s)), 4), round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", default="none", choices=["SLID", "S3", "POOL", "none"])
    ap.add_argument("--epochs", type=int, default=14); ap.add_argument("--bs", type=int, default=24); ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    name = f"holdout_{a.holdout}"
    rows = [r for r in csv.DictReader(open(CROPS / "index.csv")) if r["source"] in ("SLID", "S3", "POOL")]  # S4 rows are never read
    train_src = [s for s in ("SLID", "S3", "POOL") if s != a.holdout]
    tr = [r for r in rows if r["source"] in train_src and r["fold"] in ("2", "3", "4")]
    va = [r for r in rows if r["source"] in train_src and r["fold"] == "1"]
    v2.seed_all(11); dev = v2.device(); print("device:", dev, "train sources:", train_src, "n_train", len(tr), flush=True)
    cnt = {}
    for r in tr: cnt[(r["source"], r["label"])] = cnt.get((r["source"], r["label"]), 0) + 1
    ncls = {s: len({l for (ss, l) in cnt if ss == s}) for s in train_src}
    w = [1.0 / (cnt[(r["source"], r["label"])] * ncls[r["source"]]) for r in tr]
    tl = DataLoader(DS(tr, True), a.bs, sampler=WeightedRandomSampler(w, len(tr), replacement=True), num_workers=a.workers, persistent_workers=True, drop_last=True)
    model = v2.build_cls().to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-2)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-4, total_steps=a.epochs * len(tl), pct_start=0.15)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    out_dir = ROOT / "ml/v3/runs/C2" / name; out_dir.mkdir(parents=True, exist_ok=True)
    best, best_state, hist = -1.0, None, []
    for ep in range(a.epochs):
        model.train(); t0 = time.time(); tot = 0.0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                loss = F.cross_entropy(model(x), y, label_smoothing=0.05)
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step(); tot += float(loss.detach())
        z = logits_of(model, va, dev); p = torch.softmax(torch.from_numpy(z), 1)[:, 2].numpy()
        per = {}
        for s in train_src:
            m = np.array([r["source"] == s for r in va]); yy = np.array([r["label"] == "pterygium" for r in va])[m].astype(int)
            per[s] = round(float(roc_auc_score(yy, p[m])), 4) if 0 < yy.sum() < len(yy) else None
        sel = min(v for v in per.values() if v is not None)
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "val_auc": per})
        print(f"[C2 {name}] ep {ep + 1}/{a.epochs} loss={tot / len(tl):.3f} val AUC per source={per} ({time.time() - t0:.0f}s)", flush=True)
        if sel >= best: best, best_state = sel, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    torch.save(best_state, out_dir / "model.pt")  # torch weights: the S4 in-domain fine-tuning experiment starts from these
    v2.export_onnx(model, out_dir / "classifier.onnx", (1, 3, H, W))
    model = model.to(dev).float()  # export_onnx moved it to the CPU
    # test: the whole held-out source, or (final model) the internal test buckets
    if a.holdout != "none":
        test = [r for r in rows if r["source"] == a.holdout]
    else:
        test = [r for r in rows if (r["source"] == "SLID" and r["fold"] == "0") or (r["source"] in ("S3", "POOL") and r["fold"] == "-1")]
    z = logits_of(model, test, dev); p = torch.softmax(torch.from_numpy(z), 1)[:, 2].numpy()
    res = {"holdout": a.holdout, "train_sources": train_src, "best_worst_source_val_auc": round(best, 4), "test": {}}
    probe = json.loads((ROOT / "docs/results/probe_sources.json").read_text())
    for s in sorted({r["source"] for r in test}):
        m = np.array([r["source"] == s for r in test]); yy = np.array([r["label"] == "pterygium" for r in test])[m].astype(int)
        res["test"][s] = {"n": int(m.sum()), "n_pos": int(yy.sum()), "auc_ci95": auc_ci(yy, p[m]), "stats_only_probe_auc": probe.get(s, {}).get("auc") if s != "POOL" else None}
    res["history"] = hist
    (ROOT / "docs/results" / f"c2_{name}.json").write_text(json.dumps(res, indent=2))
    save_preds(f"c2_{name}", [{"id": f"{r['source']}:{r['id']}", "source": r["source"], "label": r["label"], "fold": r["fold"], "variant": f"holdout_{a.holdout}", "model": "C2",
                               "raw_score": float(pp), "eye_crop": r["method"]} for r, pp in zip(test, p)])
    print(json.dumps({k: v for k, v in res.items() if k != "history"}, indent=1), flush=True)
    print(f"[C2 {name}] DONE", flush=True)


if __name__ == "__main__":
    main()
