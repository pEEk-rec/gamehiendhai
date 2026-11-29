"""
YOLO eye + pterygium detector, round 1 (data: build_yolo.py). Runs on the GPU only after G3 has finished.
Augmentation is tuned for the known gap (phone photos, small eyes in a larger frame): mosaic + wide scale range (zoom out), strong colour jitter,
rotation, blur-like HSV changes. Output: ml/v3/runs/YOLO/<name>/weights/best.pt

  ml/.venv/Scripts/python ml/v3/train_yolo.py [--name r1] [--epochs 40] [--model yolov8s.pt]
Do NOT `pip install -U ultralytics` in ml/.venv (it can replace the CUDA torch build).
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="r1")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--model", default="yolov8s.pt")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--data", default=str(ROOT / "ml/data/v3_yolo/data.yaml"))
    a = ap.parse_args()
    from ultralytics import YOLO
    m = YOLO(a.model)
    m.train(data=a.data, epochs=a.epochs, imgsz=640, batch=a.batch, workers=a.workers, device=0, patience=12, seed=7,
            project=str(ROOT / "ml/v3/runs/YOLO"), name=a.name, exist_ok=True, plots=False, amp=True,
            mosaic=1.0, close_mosaic=5, scale=0.7, translate=0.15, degrees=10, fliplr=0.5, flipud=0.0,
            hsv_h=0.03, hsv_s=0.6, hsv_v=0.5, erasing=0.2)


if __name__ == "__main__":
    main()
