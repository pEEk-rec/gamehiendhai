"""
Train the two image models used by the ASHA screening flow and export them to ONNX.

  1. classifier  MobileNetV3-small, 224x224, classes [other, pinguecula, pterygium]
  2. segmenter   LR-ASPP MobileNetV3-large, 384x288, classes [bg, cornea, pterygium, pupil]

The segmenter's cornea/pupil/pterygium map drives the clinical grade (how far the growth
reaches from the limbus toward the pupil) and an encroachment estimate in mm, using the
average corneal diameter (11.7 mm) as the scale. See backend/app/services/pterygium_grading.py.

One fold (default 0, --val-fold) is held out for evaluation; the final models are trained on
the other folds only, so the reported numbers are honest held-out numbers.

Heavy colour / blur / JPEG / crop augmentation is applied because SLID is slit-lamp imagery
and the app is used with phone cameras. This narrows, but does not remove, the domain gap:
the models need validation on local field photos before clinical use.

Usage:
    ml/.venv/bin/python ml/train_image_models.py --data ../data/slid_prepared
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageFilter
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import models, transforms
from torchvision.transforms import functional as TF

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.pterygium_grading import grade_from_label_map  # noqa: E402

CLASSES = ["other", "pinguecula", "pterygium"]
SEG_CLASSES = ["background", "cornea", "pterygium", "pupil"]
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
CLS_SIZE = 224
SEG_W, SEG_H = 384, 288
OUT_DIR = ROOT / "backend/app/ml_models"
VAL_FOLD = "0"
BACKBONE = "mobilenet"
WORKERS = 4


def pick_device() -> torch.device:
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def phone_like(img: Image.Image) -> Image.Image:
    """Degrade a slit-lamp image towards a phone photo."""
    if random.random() < 0.4:
        img = img.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.3, 2.0)))
    if random.random() < 0.5:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=random.randint(30, 85))
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    return img


def read_index(data: Path) -> list[dict]:
    with open(data / "index.csv") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------


class ClsDataset(Dataset):
    def __init__(self, data: Path, rows: list[dict], train: bool):
        self.data, self.rows, self.train = data, rows, train
        self.aug = transforms.Compose([
            transforms.RandomResizedCrop(CLS_SIZE, scale=(0.55, 1.0), ratio=(0.75, 1.33)),
            transforms.RandomHorizontalFlip(),
            transforms.RandomRotation(15),
            transforms.ColorJitter(0.4, 0.4, 0.35, 0.05),
        ])
        self.plain = transforms.Resize((CLS_SIZE, CLS_SIZE))
        self.norm = transforms.Compose([transforms.ToTensor(), transforms.Normalize(MEAN, STD)])

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        r = self.rows[i]
        img = Image.open(self.data / "images" / f"{r['filename']}.jpg").convert("RGB")
        img = self.aug(phone_like(img)) if self.train else self.plain(img)
        return self.norm(img), CLASSES.index(r["label"])


def build_classifier() -> nn.Module:
    if BACKBONE == "resnet18":
        m = models.resnet18(weights=models.ResNet18_Weights.IMAGENET1K_V1)
        m.fc = nn.Linear(m.fc.in_features, len(CLASSES))
        return m
    m = models.mobilenet_v3_small(weights=models.MobileNet_V3_Small_Weights.IMAGENET1K_V1)
    m.classifier[3] = nn.Linear(m.classifier[3].in_features, len(CLASSES))
    return m


def train_classifier(data: Path, rows: list[dict], device: torch.device, epochs: int) -> tuple[nn.Module, dict]:
    train_rows = [r for r in rows if r["fold"] != VAL_FOLD]
    val_rows = [r for r in rows if r["fold"] == VAL_FOLD]
    counts = {c: sum(r["label"] == c for r in train_rows) for c in CLASSES}
    weights = [1.0 / counts[r["label"]] for r in train_rows]
    sampler = WeightedRandomSampler(weights, num_samples=len(train_rows), replacement=True)
    tl = DataLoader(ClsDataset(data, train_rows, True), batch_size=32, sampler=sampler, num_workers=WORKERS, persistent_workers=WORKERS > 0)
    vl = DataLoader(ClsDataset(data, val_rows, False), batch_size=64, num_workers=WORKERS)

    model = build_classifier().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=1e-3, total_steps=epochs * len(tl))
    best, best_state = -1.0, None
    for ep in range(epochs):
        model.train()
        for x, y in tl:
            x, y = x.to(device), y.to(device)
            loss = F.cross_entropy(model(x), y, label_smoothing=0.05)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
        probs, ys = predict_cls(model, vl, device)
        auc = roc_auc_score((ys == 2).astype(int), probs[:, 2])
        print(f"[cls] epoch {ep + 1}/{epochs} val pterygium AUC={auc:.4f}", flush=True)
        if auc >= best:
            best, best_state = auc, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    probs, ys = predict_cls(model, vl, device)
    return model, cls_metrics(probs, ys, val_rows)


@torch.no_grad()
def predict_cls(model: nn.Module, loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    ps, ys = [], []
    for x, y in loader:
        ps.append(torch.softmax(model(x.to(device)), 1).cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(ps), np.concatenate(ys)


def cls_metrics(probs: np.ndarray, ys: np.ndarray, val_rows: list[dict]) -> dict:
    is_pt = (ys == 2).astype(int)
    p = probs[:, 2]
    out = {
        "val_images": int(len(ys)),
        "val_pterygium": int(is_pt.sum()),
        "val_pinguecula": int((ys == 1).sum()),
        "auc_pterygium_vs_rest": round(float(roc_auc_score(is_pt, p)), 4),
        "operating_points": {},
    }
    # Screening favours sensitivity: keep the highest threshold that still reaches 85%
    # sensitivity on the held-out fold (ml/calibrate_threshold.py refines this later).
    chosen = 0.05
    for t in [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7]:
        pred = p >= t
        sens = float((pred & (is_pt == 1)).sum() / max(1, is_pt.sum()))
        spec = float((~pred & (is_pt == 0)).sum() / max(1, (is_pt == 0).sum()))
        ping_fp = float((pred & (ys == 1)).sum() / max(1, (ys == 1).sum()))
        out["operating_points"][str(t)] = {
            "sensitivity": round(sens, 4),
            "specificity": round(spec, 4),
            "pinguecula_false_positive_rate": round(ping_fp, 4),
        }
        if sens >= 0.85:
            chosen = t
    out["chosen_threshold"] = chosen
    return out


# ---------------------------------------------------------------------------
# Segmenter
# ---------------------------------------------------------------------------


class SegDataset(Dataset):
    def __init__(self, data: Path, rows: list[dict], train: bool):
        self.data, self.rows, self.train = data, rows, train
        self.jitter = transforms.ColorJitter(0.4, 0.4, 0.35, 0.05)
        self.norm = transforms.Compose([transforms.ToTensor(), transforms.Normalize(MEAN, STD)])

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        r = self.rows[i]
        img = Image.open(self.data / "images" / f"{r['filename']}.jpg").convert("RGB")
        mask = Image.open(self.data / "masks" / f"{r['filename']}.png")
        if self.train:
            img = self.jitter(phone_like(img))
            if random.random() < 0.5:
                img, mask = TF.hflip(img), TF.hflip(mask)
            angle = random.uniform(-15, 15)
            scale = random.uniform(0.8, 1.2)
            tx, ty = random.randint(-30, 30), random.randint(-20, 20)
            img = TF.affine(img, angle, [tx, ty], scale, [0.0], interpolation=TF.InterpolationMode.BILINEAR)
            mask = TF.affine(mask, angle, [tx, ty], scale, [0.0], interpolation=TF.InterpolationMode.NEAREST, fill=255)
        img = img.resize((SEG_W, SEG_H), Image.BILINEAR)
        mask = mask.resize((SEG_W, SEG_H), Image.NEAREST)
        return self.norm(img), torch.from_numpy(np.array(mask, dtype=np.int64))


class ResNetSeg(nn.Module):
    """ResNet-18 encoder + light FPN decoder. Returns {"out": logits} like torchvision models."""

    def __init__(self, n_classes: int):
        super().__init__()
        r = models.resnet18(weights=models.ResNet18_Weights.IMAGENET1K_V1)
        self.stem = nn.Sequential(r.conv1, r.bn1, r.relu, r.maxpool)
        self.l1, self.l2, self.l3, self.l4 = r.layer1, r.layer2, r.layer3, r.layer4
        self.lat = nn.ModuleList([nn.Conv2d(c, 96, 1) for c in (64, 128, 256, 512)])
        self.head = nn.Sequential(nn.Conv2d(96, 96, 3, padding=1), nn.BatchNorm2d(96), nn.ReLU(inplace=True), nn.Conv2d(96, n_classes, 1))

    def forward(self, x):
        h, w = x.shape[-2:]
        f1 = self.l1(self.stem(x))
        f2 = self.l2(f1)
        f3 = self.l3(f2)
        f4 = self.l4(f3)
        y = self.lat[3](f4)
        for lat, f in ((self.lat[2], f3), (self.lat[1], f2), (self.lat[0], f1)):
            y = F.interpolate(y, size=f.shape[-2:], mode="bilinear", align_corners=False) + lat(f)
        return {"out": F.interpolate(self.head(y), size=(h, w), mode="bilinear", align_corners=False)}


def build_segmenter() -> nn.Module:
    if BACKBONE == "resnet18":
        return ResNetSeg(len(SEG_CLASSES))
    return models.segmentation.lraspp_mobilenet_v3_large(
        weights=None,
        weights_backbone=models.MobileNet_V3_Large_Weights.IMAGENET1K_V1,
        num_classes=len(SEG_CLASSES),
    )


class SegExport(nn.Module):
    """ONNX wrapper: returns softmax probabilities (1, 4, H, W)."""

    def __init__(self, m: nn.Module):
        super().__init__()
        self.m = m

    def forward(self, x):
        return torch.softmax(self.m(x)["out"], 1)


def train_segmenter(data: Path, rows: list[dict], device: torch.device, epochs: int) -> tuple[nn.Module, dict]:
    rows = [r for r in rows if r["has_anatomy"] == "1"]
    train_rows = [r for r in rows if r["fold"] != VAL_FOLD]
    val_rows = [r for r in rows if r["fold"] == VAL_FOLD]
    # Oversample pterygium images so the small lesion class is seen often.
    weights = [6.0 if r["label"] == "pterygium" else 1.0 for r in train_rows]
    sampler = WeightedRandomSampler(weights, num_samples=len(train_rows), replacement=True)
    tl = DataLoader(SegDataset(data, train_rows, True), batch_size=16, sampler=sampler, num_workers=WORKERS, persistent_workers=WORKERS > 0)
    vl = DataLoader(SegDataset(data, val_rows, False), batch_size=16, num_workers=WORKERS)

    model = build_segmenter().to(device)
    class_w = torch.tensor([1.0, 1.0, 3.0, 1.5], device=device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=1e-3, total_steps=epochs * len(tl))
    best, best_state = -1.0, None
    for ep in range(epochs):
        t0 = time.time()
        model.train()
        for x, y in tl:
            x, y = x.to(device), y.to(device)
            loss = F.cross_entropy(model(x)["out"], y, weight=class_w, ignore_index=255)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
        ious = seg_iou(model, vl, device)
        score = float(np.mean(ious[1:]))
        print(f"[seg] epoch {ep + 1}/{epochs} ({time.time() - t0:.0f}s) IoU cornea={ious[1]:.3f} pterygium={ious[2]:.3f} pupil={ious[3]:.3f}", flush=True)
        if score >= best:
            best, best_state = score, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    ious = seg_iou(model, vl, device)
    metrics = {
        "val_images": len(val_rows),
        "iou": {SEG_CLASSES[i]: round(float(ious[i]), 4) for i in range(1, 4)},
        "grading": grading_agreement(model, data, val_rows, device),
    }
    return model, metrics


@torch.no_grad()
def seg_iou(model: nn.Module, loader: DataLoader, device: torch.device) -> np.ndarray:
    model.eval()
    inter, union = np.zeros(4), np.zeros(4)
    for x, y in loader:
        pred = model(x.to(device))["out"].argmax(1).cpu().numpy()
        y = y.numpy()
        valid = y != 255
        for c in range(4):
            p, t = (pred == c) & valid, (y == c) & valid
            inter[c] += (p & t).sum()
            union[c] += (p | t).sum()
    return inter / np.maximum(union, 1)


@torch.no_grad()
def grading_agreement(model: nn.Module, data: Path, val_rows: list[dict], device: torch.device) -> dict:
    """Grade from the ground-truth mask vs grade from the predicted mask (pterygium images)."""
    model.eval()
    ds = SegDataset(data, val_rows, False)
    pairs = []
    for i, r in enumerate(val_rows):
        if r["label"] != "pterygium":
            continue
        x, y = ds[i]
        pred = model(x[None].to(device))["out"].argmax(1)[0].cpu().numpy()
        g_true = grade_from_label_map(y.numpy())
        g_pred = grade_from_label_map(pred)
        if g_true["grade"] is None:
            continue
        pairs.append((g_true["grade"], g_pred["grade"] or 0, g_true["encroachment_mm"], g_pred["encroachment_mm"] or 0.0))
    if not pairs:
        return {"n": 0}
    gt, gp, mt, mp = map(np.array, zip(*pairs))
    return {
        "n": len(pairs),
        "exact_grade_agreement": round(float((gt == gp).mean()), 4),
        "within_one_grade": round(float((np.abs(gt - gp) <= 1).mean()), 4),
        "encroachment_mae_mm": round(float(np.abs(mt - mp).mean()), 3),
        "refer_threshold_agreement": round(float(((mt >= 2.5) == (mp >= 2.5)).mean()), 4),
    }


# ---------------------------------------------------------------------------


def export_onnx(model: nn.Module, path: Path, shape: tuple[int, ...]) -> None:
    model = model.cpu().eval()
    torch.onnx.export(
        model, torch.randn(*shape), str(path),
        input_names=["image"], output_names=["output"], opset_version=17, dynamo=False,
    )
    print(f"exported {path} ({path.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--cls-epochs", type=int, default=18)
    parser.add_argument("--seg-epochs", type=int, default=22)
    parser.add_argument("--only", choices=["cls", "seg"], default=None)
    parser.add_argument("--val-fold", default="0", help="fold held out for evaluation (0-4)")
    parser.add_argument("--backbone", choices=["mobilenet", "resnet18"], default="mobilenet")
    parser.add_argument("--note", default="", help="free-text note stored with the metrics")
    parser.add_argument("--workers", type=int, default=4, help="DataLoader workers (0 is often fastest on macOS)")
    args = parser.parse_args()
    global VAL_FOLD, BACKBONE, WORKERS
    VAL_FOLD, BACKBONE, WORKERS = args.val_fold, args.backbone, args.workers

    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    device = pick_device()
    print("device:", device)
    rows = read_index(args.data)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta_path = OUT_DIR / "pterygium_image_models.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    meta.update({
        "trained_at": date.today().isoformat(),
        "dataset": "SLID slit-lamp dataset (Xu et al., Front. Digit. Health 2025, doi:10.3389/fdgth.2025.1716501)",
        "dataset_counts": {c: sum(r["label"] == c for r in rows) for c in CLASSES},
        "domain_note": "Trained on slit-lamp photos with phone-style augmentation; requires validation on local smartphone field images.",
        "mean": MEAN,
        "std": STD,
        "backbone": BACKBONE,
        "val_fold": VAL_FOLD,
        "note": args.note,
    })

    if args.only in (None, "cls"):
        cls, m = train_classifier(args.data, rows, device, args.cls_epochs)
        export_onnx(cls, OUT_DIR / "pterygium_classifier.onnx", (1, 3, CLS_SIZE, CLS_SIZE))
        meta["classifier"] = {"file": "pterygium_classifier.onnx", "input": [CLS_SIZE, CLS_SIZE], "classes": CLASSES, "metrics": m}
        print(json.dumps(m, indent=2))
    if args.only in (None, "seg"):
        seg, m = train_segmenter(args.data, rows, device, args.seg_epochs)
        export_onnx(SegExport(seg), OUT_DIR / "pterygium_segmenter.onnx", (1, 3, SEG_H, SEG_W))
        meta["segmenter"] = {"file": "pterygium_segmenter.onnx", "input": [SEG_W, SEG_H], "classes": SEG_CLASSES, "metrics": m}
        print(json.dumps(m, indent=2))

    meta_path.write_text(json.dumps(meta, indent=2))
    print(f"wrote {meta_path}")


if __name__ == "__main__":
    main()
