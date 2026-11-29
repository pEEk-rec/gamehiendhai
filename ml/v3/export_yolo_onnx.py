"""
Export the YOLO eye + pterygium detector to ONNX at 320 px for the frontend capture assist (onnxruntime-web), and run a parity test that
mirrors what the browser will do: letterbox to 320x320 (grey 114 padding), RGB / 255, run ONNX Runtime, decode the raw output, take the best
`eye` box, and compare it with the PyTorch model's best eye box at the same size (IoU and confidence difference).
Also reports the eye-found rate at 320 px on labelled test images (S3 / SLID / pool test splits; S4 is not used) and CPU latency.

  ml/.venv/Scripts/python -I ml/v3/export_yolo_onnx.py [--weights ml/v3/runs/YOLO/r2/weights/best.pt]
-> frontend/public/models/eye_detector_320.onnx, docs/results/yolo_onnx_parity.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[2]
S = 320


def letterbox(bgr: np.ndarray) -> tuple[np.ndarray, float, int, int]:
    h, w = bgr.shape[:2]; r = S / max(h, w); nh, nw = int(round(h * r)), int(round(w * r))
    canvas = np.full((S, S, 3), 114, np.uint8); top, left = (S - nh) // 2, (S - nw) // 2
    canvas[top:top + nh, left:left + nw] = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    return x, r, left, top


def onnx_best_eye(sess, bgr: np.ndarray):
    """Reference decoder for the frontend: output (1, 4 + n_classes, N) = cx, cy, w, h (pixels in the 320 letterbox) + per-class scores."""
    x, r, left, top = letterbox(bgr)
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]  # (6, N)
    eye = out[4]; k = int(np.argmax(eye)); cx, cy, w, h = out[:4, k]
    H, W = bgr.shape[:2]
    x0, y0, x1, y1 = (cx - w / 2 - left) / r, (cy - h / 2 - top) / r, (cx + w / 2 - left) / r, (cy + h / 2 - top) / r
    return float(eye[k]), np.array([max(0, x0) / W, max(0, y0) / H, min(W, x1) / W, min(H, y1) / H])


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1])); inter = ix * iy
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--weights", default=str(ROOT / "ml/v3/runs/YOLO/r2/weights/best.pt")); a = ap.parse_args()
    from ultralytics import YOLO
    m = YOLO(a.weights)
    onnx_path = Path(m.export(format="onnx", imgsz=S, opset=17, simplify=False, dynamic=False, half=False))
    dst = ROOT / "frontend/public/models/eye_detector_320.onnx"; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy(onnx_path, dst)
    sess = ort.InferenceSession(str(dst), providers=["CPUExecutionProvider"])
    test = ROOT / "ml/data/v3_yolo_r2/images/test"
    imgs = sorted(test.glob("s3_*.jpg"))[:10] + sorted(test.glob("slid_*.jpg"))[:10] + sorted(test.glob("pool_*.jpg"))[:10]
    ious, dconf, lat = [], [], []
    for p in imgs:
        bgr = cv2.imread(str(p))
        t0 = time.perf_counter(); c_onnx, b_onnx = onnx_best_eye(sess, bgr); lat.append(1000 * (time.perf_counter() - t0))
        r = m.predict([bgr], imgsz=S, conf=0.01, verbose=False, device="cpu")[0]
        c, s, b = r.boxes.cls.cpu().numpy().astype(int), r.boxes.conf.cpu().numpy(), r.boxes.xyxyn.cpu().numpy()
        if (c == 0).any():
            k = int(np.argmax(np.where(c == 0, s, -1))); ious.append(iou(b[k], b_onnx)); dconf.append(abs(float(s[k]) - c_onnx))
    # eye-found at 320 px on labelled test images (every test image carries an eye box, except flower backgrounds)
    found = {}
    for pre in ("s3_", "slid_", "pool_"):
        ps = sorted(test.glob(pre + "*.jpg"))
        found[pre.rstrip("_")] = round(100 * float(np.mean([onnx_best_eye(sess, cv2.imread(str(p)))[0] >= 0.5 for p in ps])), 1)
    res = {"onnx": str(dst.relative_to(ROOT)).replace(chr(92), "/"), "size_mb": round(dst.stat().st_size / 1e6, 1), "input": [1, 3, S, S],
           "parity_n": len(ious), "iou_min": round(float(np.min(ious)), 4), "iou_median": round(float(np.median(ious)), 4),
           "conf_absdiff_max": round(float(np.max(dconf)), 4), "pass": bool(np.min(ious) >= 0.95 and np.max(dconf) <= 0.02),
           "eye_found_pct_at_320_conf_0.5": found, "cpu_latency_ms_median": round(float(np.median(lat)), 1)}
    (ROOT / "docs/results/yolo_onnx_parity.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
