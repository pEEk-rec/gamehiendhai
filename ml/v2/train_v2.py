"""
v2 image models for CareSync Eye (same ONNX contract as v1, stronger models + honest eval).

  classifier : timm EfficientNet-B2, 352x264, classes [other, pinguecula, pterygium]
  segmenter  : U-Net (EfficientNet-B3 encoder), 512x384, classes [background, cornea, pterygium, pupil]

Evaluation protocol (all folds come from build_dataset.py, grouped by near-duplicate +
patient-proxy blocks):
  fold 0 = TEST  (touched once, at the end)
  fold 1 = VAL   (early stopping, threshold choice)
  folds 2-4 = TRAIN
The screening threshold is chosen on VAL (highest threshold with sensitivity >= 0.90) and
then reported on TEST, with bootstrap 95 % CIs. Nothing is tuned on TEST.

Outputs (backend/app/ml_models/):
  pterygium_classifier.onnx, pterygium_segmenter.onnx, pterygium_image_models.json (backend meta)
  eval/v2_eval.json  (curves, confusion matrix, per-source numbers, for the Data & Model page)

Usage:
  python ml/v2/train_v2.py --data ml/data/v2 [--only cls|seg] [--cls-epochs 25] [--seg-epochs 40]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from datetime import date
from pathlib import Path

import albumentations as A
import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score, roc_curve, precision_recall_curve, confusion_matrix
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.pterygium_grading import grade_from_label_map  # noqa: E402

CLASSES = ["other", "pinguecula", "pterygium"]
SEG_CLASSES = ["background", "cornea", "pterygium", "pupil"]
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
CLS_W, CLS_H = 352, 264
SEG_W, SEG_H = 512, 384
OUT_DIR = ROOT / "backend/app/ml_models"
IGNORE = 255


def seed_all(s: int = 42) -> None:
    random.seed(s); np.random.seed(s); torch.manual_seed(s); torch.cuda.manual_seed_all(s)


def device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def read_index(data: Path) -> list[dict]:
    with open(data / "index.csv") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["fold"] = int(r["fold"]); r["has_anatomy"] = int(r["has_anatomy"]); r["pterygium_px"] = int(r["pterygium_px"])
    return rows


def phone_aug(w: int, h: int) -> A.Compose:
    """Slit-lamp -> phone-photo style degradation + geometry."""
    return A.Compose([
        A.HorizontalFlip(p=0.5),
        A.Affine(scale=(0.8, 1.25), translate_percent=(-0.08, 0.08), rotate=(-15, 15),
                 border_mode=cv2.BORDER_CONSTANT, fill=0, fill_mask=IGNORE, p=0.9),
        A.OneOf([A.MotionBlur(blur_limit=(3, 9)), A.GaussianBlur(blur_limit=(3, 7)), A.Defocus(radius=(1, 3))], p=0.4),
        A.ColorJitter(0.35, 0.35, 0.3, 0.04, p=0.8),
        A.RandomGamma(gamma_limit=(70, 140), p=0.4),
        A.OneOf([A.GaussNoise(std_range=(0.02, 0.08)), A.ISONoise()], p=0.3),
        A.Downscale(scale_range=(0.4, 0.8), p=0.25),
        A.ImageCompression(quality_range=(30, 90), p=0.5),
        A.CLAHE(p=0.1),
        A.Resize(h, w),
    ])


def to_tensor(img: np.ndarray) -> torch.Tensor:
    x = img.astype(np.float32) / 255.0
    x = (x - np.array(MEAN, np.float32)) / np.array(STD, np.float32)
    return torch.from_numpy(x.transpose(2, 0, 1))


def load_rgb(path: Path) -> np.ndarray:
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


# =============================================================== classifier
class ClsDS(Dataset):
    def __init__(self, data: Path, rows: list[dict], train: bool):
        self.data, self.rows = data, rows
        self.tf = phone_aug(CLS_W, CLS_H) if train else A.Compose([A.Resize(CLS_H, CLS_W)])

    def __len__(self): return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        img = self.tf(image=load_rgb(self.data / "images" / f"{r['id']}.jpg"))["image"]
        return to_tensor(img), CLASSES.index(r["label"])


PRETRAINED = True


def build_cls() -> nn.Module:
    import timm
    return timm.create_model("efficientnet_b2.ra_in1k", pretrained=PRETRAINED, num_classes=len(CLASSES), drop_rate=0.3)


@torch.no_grad()
def predict_cls(model, loader, dev) -> tuple[np.ndarray, np.ndarray]:
    model.eval(); ps, ys = [], []
    for x, y in loader:
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            ps.append(torch.softmax(model(x.to(dev)).float(), 1).cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(ps), np.concatenate(ys)


def bootstrap_ci(fn, y, p, n=1000, seed=0) -> list[float]:
    rng = np.random.default_rng(seed); vals = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        if len(np.unique(y[idx])) < 2: continue
        vals.append(fn(y[idx], p[idx]))
    return [round(float(np.percentile(vals, 2.5)), 4), round(float(np.percentile(vals, 97.5)), 4)] if vals else [None, None]


def op_point(y_pt, ys, p, t) -> dict:
    pred = p >= t
    tp = int((pred & (y_pt == 1)).sum()); fn = int((~pred & (y_pt == 1)).sum())
    tn = int((~pred & (y_pt == 0)).sum()); fp = int((pred & (y_pt == 0)).sum())
    return {
        "sensitivity": round(tp / max(1, tp + fn), 4), "specificity": round(tn / max(1, tn + fp), 4),
        "ppv": round(tp / max(1, tp + fp), 4), "npv": round(tn / max(1, tn + fn), 4),
        "pinguecula_false_positive_rate": round(float((pred & (ys == 1)).sum() / max(1, (ys == 1).sum())), 4),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def train_cls(data: Path, rows: list[dict], dev, epochs: int, bs: int, workers: int) -> tuple[nn.Module, dict]:
    tr = [r for r in rows if r["fold"] >= 2]; va = [r for r in rows if r["fold"] == 1]; te = [r for r in rows if r["fold"] == 0]
    cnt = {c: max(1, sum(r["label"] == c for r in tr)) for c in CLASSES}
    sampler = WeightedRandomSampler([1.0 / cnt[r["label"]] for r in tr], num_samples=len(tr), replacement=True)
    tl = DataLoader(ClsDS(data, tr, True), bs, sampler=sampler, num_workers=workers, persistent_workers=workers > 0, drop_last=True)
    vl = DataLoader(ClsDS(data, va, False), 64, num_workers=workers)
    el = DataLoader(ClsDS(data, te, False), 64, num_workers=workers)

    model = build_cls().to(dev)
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
        p, y = predict_cls(model, vl, dev)
        auc = roc_auc_score((y == 2).astype(int), p[:, 2]) if (y == 2).any() else 0.0
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "val_auc": round(float(auc), 4)})
        print(f"[cls] ep {ep + 1}/{epochs} loss={tot / len(tl):.3f} val AUC={auc:.4f} ({time.time() - t0:.0f}s)", flush=True)
        if auc >= best:
            best, best_state = auc, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)

    # threshold on VAL
    pv, yv = predict_cls(model, vl, dev)
    ypv = (yv == 2).astype(int)
    grid = [round(t, 2) for t in np.arange(0.05, 0.96, 0.05)]
    chosen = 0.5
    for t in grid:
        if op_point(ypv, yv, pv[:, 2], t)["sensitivity"] >= 0.90:
            chosen = t
    # report on TEST
    pt, yt = predict_cls(model, el, dev)
    ypt = (yt == 2).astype(int); s = pt[:, 2]
    fpr, tpr, _ = roc_curve(ypt, s); prec, rec, _ = precision_recall_curve(ypt, s)
    pred3 = pt.argmax(1)
    ping_mask = yt != 0
    metrics = {
        "protocol": "threshold chosen on validation fold (sens>=0.90), all numbers below on held-out test fold",
        "val_images": len(va), "test_images": len(te),
        "test_pterygium": int(ypt.sum()), "test_pinguecula": int((yt == 1).sum()),
        "val_auc_pterygium": round(float(roc_auc_score(ypv, pv[:, 2])), 4),
        "auc_pterygium_vs_rest": round(float(roc_auc_score(ypt, s)), 4),
        "auc_ci95": bootstrap_ci(roc_auc_score, ypt, s),
        "auc_pterygium_vs_pinguecula": round(float(roc_auc_score((yt[ping_mask] == 2).astype(int), s[ping_mask])), 4) if ping_mask.any() and (yt == 1).any() else None,
        "chosen_threshold": chosen,
        "at_chosen_threshold": op_point(ypt, yt, s, chosen),
        "operating_points": {str(t): op_point(ypt, yt, s, t) for t in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]},
        "confusion_matrix_argmax": {"classes": CLASSES, "matrix": confusion_matrix(yt, pred3, labels=[0, 1, 2]).tolist()},
        "brier_pterygium": round(float(np.mean((s - ypt) ** 2)), 4),
        "roc": {"fpr": [round(float(v), 4) for v in fpr[:: max(1, len(fpr) // 60)]], "tpr": [round(float(v), 4) for v in tpr[:: max(1, len(tpr) // 60)]]},
        "pr": {"precision": [round(float(v), 4) for v in prec[:: max(1, len(prec) // 60)]], "recall": [round(float(v), 4) for v in rec[:: max(1, len(rec) // 60)]]},
        "history": hist,
    }
    return model, metrics


# =============================================================== segmenter
class SegDS(Dataset):
    def __init__(self, data: Path, rows: list[dict], train: bool):
        self.data, self.rows = data, rows
        self.tf = phone_aug(SEG_W, SEG_H) if train else A.Compose([A.Resize(SEG_H, SEG_W)])

    def __len__(self): return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        img = load_rgb(self.data / "images" / f"{r['id']}.jpg")
        m = cv2.imread(str(self.data / "masks" / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE)
        o = self.tf(image=img, mask=m)
        return to_tensor(o["image"]), torch.from_numpy(o["mask"].astype(np.int64))


def build_seg() -> nn.Module:
    import segmentation_models_pytorch as smp
    return smp.Unet("efficientnet-b3", encoder_weights="imagenet" if PRETRAINED else None, classes=len(SEG_CLASSES))


def dice_loss(logits, y, classes=(1, 2, 3), eps=1.0):
    valid = (y != IGNORE).unsqueeze(1).float()
    prob = torch.softmax(logits.float(), 1)
    yc = y.clone(); yc[yc == IGNORE] = 0
    oh = F.one_hot(yc, len(SEG_CLASSES)).permute(0, 3, 1, 2).float()
    loss = 0.0
    for c in classes:
        p, t = prob[:, c:c + 1] * valid, oh[:, c:c + 1] * valid
        inter = (p * t).sum(); den = p.sum() + t.sum()
        loss = loss + 1 - (2 * inter + eps) / (den + eps)
    return loss / len(classes)


@torch.no_grad()
def seg_eval(model, loader, dev) -> np.ndarray:
    model.eval(); inter, union = np.zeros(4), np.zeros(4)
    for x, y in loader:
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            pred = model(x.to(dev)).argmax(1).cpu().numpy()
        y = y.numpy(); valid = y != IGNORE
        for c in range(4):
            p, t = (pred == c) & valid, (y == c) & valid
            inter[c] += (p & t).sum(); union[c] += (p | t).sum()
    return inter / np.maximum(union, 1)


@torch.no_grad()
def grading_agreement(model, data: Path, rows: list[dict], dev) -> dict:
    """Grade from (anatomy GT + SAM pseudo pterygium) vs grade from the predicted map."""
    model.eval(); ds = SegDS(data, rows, False); pairs = []
    for i, r in enumerate(rows):
        if not (r["has_anatomy"] and r["pterygium_px"] > 0):
            continue
        x, y = ds[i]
        with torch.autocast(dev.type, enabled=dev.type == "cuda"):
            pred = model(x[None].to(dev)).argmax(1)[0].cpu().numpy()
        gt = y.numpy().copy(); gt[gt == IGNORE] = 1  # unknown parts of the lesion box sit on cornea/conjunctiva
        g_t, g_p = grade_from_label_map(gt.astype(np.uint8)), grade_from_label_map(pred.astype(np.uint8))
        if g_t["grade"] is None:
            continue
        pairs.append((g_t["grade"], g_p["grade"] or 0, g_t["encroachment_mm"] or 0.0, g_p["encroachment_mm"] or 0.0))
    if not pairs:
        return {"n": 0}
    gt, gp, mt, mp = map(np.array, zip(*pairs))
    return {
        "n": len(pairs), "reference": "SLID anatomy + SAM pseudo-mask (approximate reference)",
        "exact_grade_agreement": round(float((gt == gp).mean()), 4),
        "within_one_grade": round(float((np.abs(gt - gp) <= 1).mean()), 4),
        "encroachment_mae_mm": round(float(np.abs(mt - mp).mean()), 3),
        "refer_threshold_agreement": round(float(((mt >= 2.5) == (mp >= 2.5)).mean()), 4),
    }


def train_seg(data: Path, rows: list[dict], dev, epochs: int, bs: int, workers: int) -> tuple[nn.Module, dict]:
    usable = [r for r in rows if r["has_anatomy"] or r["pterygium_px"] > 0]
    tr = [r for r in usable if r["fold"] >= 2]; va = [r for r in usable if r["fold"] == 1]; te = [r for r in usable if r["fold"] == 0]
    w = [6.0 if r["pterygium_px"] > 0 else 2.0 if r["label"] == "pinguecula" else 1.0 for r in tr]
    sampler = WeightedRandomSampler(w, num_samples=len(tr), replacement=True)
    tl = DataLoader(SegDS(data, tr, True), bs, sampler=sampler, num_workers=workers, persistent_workers=workers > 0, drop_last=True)
    vl = DataLoader(SegDS(data, va, False), bs, num_workers=workers)
    el = DataLoader(SegDS(data, te, False), bs, num_workers=workers)

    model = build_seg().to(dev)
    cw = torch.tensor([1.0, 1.0, 3.0, 1.5], device=dev)
    opt = torch.optim.AdamW(model.parameters(), lr=5e-4, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=5e-4, total_steps=epochs * len(tl), pct_start=0.1)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    best, best_state, hist = -1.0, None, []
    for ep in range(epochs):
        model.train(); t0 = time.time(); tot = 0.0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                out = model(x)
                loss = F.cross_entropy(out.float(), y, weight=cw, ignore_index=IGNORE) + dice_loss(out, y)
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += float(loss)
        iou = seg_eval(model, vl, dev)
        score = float(iou[1] + 2 * iou[2] + iou[3]) / 4  # pterygium counts double
        hist.append({"epoch": ep + 1, "loss": round(tot / len(tl), 4), "val_iou": [round(float(v), 4) for v in iou]})
        print(f"[seg] ep {ep + 1}/{epochs} loss={tot / len(tl):.3f} IoU cornea={iou[1]:.3f} ptery={iou[2]:.3f} pupil={iou[3]:.3f} ({time.time() - t0:.0f}s)", flush=True)
        if score >= best:
            best, best_state = score, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    iou_t = seg_eval(model, el, dev)
    metrics = {
        "protocol": "best epoch chosen on validation fold; IoU and grading on held-out test fold",
        "train_images": len(tr), "val_images": len(va), "test_images": len(te),
        "iou": {SEG_CLASSES[i]: round(float(iou_t[i]), 4) for i in range(1, 4)},
        "pterygium_iou_note": "pterygium reference = SAM pseudo-masks inside expert boxes (SLID) + manual masks (Roboflow, if used)",
        "grading": grading_agreement(model, data, te, dev),
        "history": hist,
    }
    return model, metrics


# =============================================================== export
class SegExport(nn.Module):
    def __init__(self, m): super().__init__(); self.m = m
    def forward(self, x): return torch.softmax(self.m(x), 1)


def export_onnx(model: nn.Module, path: Path, shape) -> None:
    model = model.cpu().eval().float()
    x = torch.randn(*shape)
    try:
        torch.onnx.export(model, x, str(path), input_names=["image"], output_names=["output"], opset_version=17, dynamo=False)
    except TypeError:
        torch.onnx.export(model, x, str(path), input_names=["image"], output_names=["output"], opset_version=17)
    import onnxruntime as ort
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    with torch.no_grad():
        ref = model(x).numpy()
    got = sess.run(None, {"image": x.numpy()})[0]
    print(f"exported {path.name} ({path.stat().st_size / 1e6:.1f} MB), max |torch-onnx| = {np.abs(ref - got).max():.2e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--only", choices=["cls", "seg"])
    ap.add_argument("--cls-epochs", type=int, default=25)
    ap.add_argument("--seg-epochs", type=int, default=40)
    ap.add_argument("--cls-bs", type=int, default=24)
    ap.add_argument("--seg-bs", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="smoke test: use N rows")
    ap.add_argument("--no-pretrained", action="store_true", help="smoke test without downloading weights")
    args = ap.parse_args()
    global PRETRAINED
    PRETRAINED = not args.no_pretrained
    seed_all(); dev = device(); print("device:", dev, torch.cuda.get_device_name(0) if dev.type == "cuda" else "")
    rows = read_index(args.data)
    if args.limit:
        random.shuffle(rows); rows = rows[: args.limit]
    OUT_DIR.mkdir(parents=True, exist_ok=True); (OUT_DIR / "eval").mkdir(exist_ok=True)
    meta_path = OUT_DIR / "pterygium_image_models.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    report = json.loads((args.data / "data_report.json").read_text()) if (args.data / "data_report.json").exists() else {}
    meta.update({
        "version": "v2", "trained_at": date.today().isoformat(),
        "dataset": "SLID slit-lamp dataset (Xu et al., Front. Digit. Health 2025) + SAM 2.1 pseudo-masks inside expert pterygium boxes",
        "dataset_counts": {c: sum(r["label"] == c for r in rows) for c in CLASSES},
        "data_report": report,
        "domain_note": "Trained on slit-lamp photos with phone-style augmentation; requires validation on local smartphone field images.",
        "mean": MEAN, "std": STD,
    })
    if args.only in (None, "cls"):
        cls, m = train_cls(args.data, rows, dev, args.cls_epochs, args.cls_bs, args.workers)
        export_onnx(cls, OUT_DIR / "pterygium_classifier.onnx", (1, 3, CLS_H, CLS_W))
        meta["classifier"] = {"file": "pterygium_classifier.onnx", "arch": "EfficientNet-B2 (timm)", "input": [CLS_W, CLS_H], "classes": CLASSES, "metrics": m}
        print(json.dumps({k: v for k, v in m.items() if k not in ("roc", "pr", "history", "operating_points")}, indent=2))
        meta_path.write_text(json.dumps(meta, indent=2))
    if args.only in (None, "seg"):
        seg, m = train_seg(args.data, rows, dev, args.seg_epochs, args.seg_bs, args.workers)
        export_onnx(SegExport(seg), OUT_DIR / "pterygium_segmenter.onnx", (1, 3, SEG_H, SEG_W))
        meta["segmenter"] = {"file": "pterygium_segmenter.onnx", "arch": "U-Net / EfficientNet-B3 (smp)", "input": [SEG_W, SEG_H], "classes": SEG_CLASSES, "metrics": m}
        print(json.dumps({k: v for k, v in m.items() if k != "history"}, indent=2))
    meta_path.write_text(json.dumps(meta, indent=2))
    print(f"wrote {meta_path}")


if __name__ == "__main__":
    main()
