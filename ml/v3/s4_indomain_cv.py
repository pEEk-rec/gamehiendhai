"""
S4 in-domain experiment (after Q4; it CANNOT promote anything): how much do local phone photos help?
5-fold cross-validation inside S4, folds stratified by label and grouped by duplicate cluster. For each fold: start from C2-final, fine-tune on the
other 4/5 of S4 (YOLO r2 eye crops) plus a replay sample of C2's own training data (so the model does not forget slit-lamp / S3), test on the
held-out fifth. Out-of-fold predictions -> one pooled AUC with a bootstrap CI, compared on the SAME photos with C2-final zero-shot (Q4) and the
stats-only probe within S4.

  ml/.venv/Scripts/python ml/v3/s4_indomain_cv.py [--epochs 4] -> docs/results/s4_indomain_cv.json, ml/v3/preds/s4_indomain_cv.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v2")); sys.path.insert(0, str(ROOT / "ml/v3"))
import train_v2 as v2  # noqa: E402
from preds import load_preds, save_preds  # noqa: E402
from train_c2 import CROPS, DS, logits_of  # noqa: E402


def auc_ci(y, s, n=1000):
    y, s = np.asarray(y), np.asarray(s); rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], s[i]))
    return [round(float(roc_auc_score(y, s)), 4), round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--epochs", type=int, default=4); ap.add_argument("--replay", type=int, default=600); a = ap.parse_args()
    dev = v2.device(); v2.seed_all(21)
    rows = list(csv.DictReader(open(CROPS / "index.csv")))
    s4 = [r for r in rows if r["source"] == "S4"]
    pool = [r for r in rows if r["source"] in ("SLID", "S3", "POOL") and r["fold"] in ("2", "3", "4")]
    y = np.array([int(r["label"] == "pterygium") for r in s4]); groups = np.array([r["cluster"] for r in s4])
    base = torch.load(ROOT / "ml/v3/runs/C2/holdout_none/model.pt", map_location="cpu")
    oof = np.zeros(len(s4)); fold_auc = []
    for k, (tr, te) in enumerate(StratifiedGroupKFold(5, shuffle=True, random_state=0).split(np.zeros(len(y)), y, groups)):
        model = v2.build_cls(); model.load_state_dict(base); model = model.to(dev)
        train_rows = [s4[i] for i in tr] + random.Random(k).sample(pool, min(a.replay, len(pool)))
        tl = DataLoader(DS(train_rows, True), 24, shuffle=True, num_workers=6, drop_last=True)
        opt = torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=1e-2)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs * len(tl))
        scaler = torch.amp.GradScaler(enabled=dev.type == "cuda"); t0 = time.time()
        for ep in range(a.epochs):
            model.train()
            for xb, yb in tl:
                xb, yb = xb.to(dev), yb.to(dev)
                with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                    loss = F.cross_entropy(model(xb), yb, label_smoothing=0.05)
                opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
        z = logits_of(model, [s4[i] for i in te], dev); p = torch.softmax(torch.from_numpy(z), 1)[:, 2].numpy()
        oof[te] = p; fold_auc.append(round(float(roc_auc_score(y[te], p)), 4))
        print(f"[S4-CV] fold {k + 1}/5 n_train_s4={len(tr)} n_test={len(te)} AUC={fold_auc[-1]} ({time.time() - t0:.0f}s)", flush=True)
    zs = {r["id"].split(":", 1)[1]: r["raw_score"] for r in load_preds("q4_s4") if r["model"] == "C2-final"}
    z = np.array([zs[r["id"]] for r in s4])
    res = {"n": len(s4), "n_pos": int(y.sum()), "folds": 5, "epochs_per_fold": a.epochs, "replay_images": a.replay,
           "fine_tuned_oof_auc_ci95": auc_ci(y, oof), "per_fold_auc": fold_auc,
           "c2_final_zero_shot_same_photos_auc_ci95": auc_ci(y, z),
           "stats_only_probe_within_S4": json.loads((ROOT / "docs/results/probe_sources.json").read_text())["S4"]["auc"],
           "note": "In-domain estimate only: S4 is no longer an external test after this. It measures the value of ~270 local phone photos; it cannot promote the phone path."}
    (ROOT / "docs/results/s4_indomain_cv.json").write_text(json.dumps(res, indent=2))
    save_preds("s4_indomain_cv", [{"id": f"S4:{r['id']}", "source": "S4", "label": r["label"], "variant": "s4_indomain_oof", "model": "C2-final+S4", "raw_score": float(p)} for r, p in zip(s4, oof)])
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
