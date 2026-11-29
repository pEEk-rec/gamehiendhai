"""
YOLO eye + pterygium detector (round 2) for the server-side trust gate and eye cropping. ONNX Runtime + numpy only.
Model: ml_models/eye_detector_640.onnx, classes 0 = eye (visible eye opening), 1 = pterygium. Output (1, 6, 8400): cx, cy, w, h in letterbox
pixels + per-class scores. Threshold and size rule come from ml_models/eye_gate.json (calibrated on held-out real eyes vs unseen non-eye photos,
ml/v3/calibrate_eye_gate.py), never hard-coded here.
"""
from __future__ import annotations

import json
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

MODELS = Path(__file__).resolve().parents[1] / "ml_models"
S = 640
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _session():
    p = MODELS / "eye_detector_640.onnx"
    if not p.exists():
        return None
    import onnxruntime as ort
    return ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])


@lru_cache(maxsize=1)
def gate_config() -> dict[str, Any]:
    p = MODELS / "eye_gate.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"eye_conf_threshold": 0.25, "min_eye_width_frac": None}


def available() -> bool:
    return _session() is not None


def detect(img: Image.Image) -> dict[str, Any] | None:
    """Best eye box and best pterygium box (normalised xyxy on the input photo) with their scores, or None if the model is missing."""
    sess = _session()
    if sess is None:
        return None
    rgb = img.convert("RGB"); w, h = rgb.size; r = S / max(w, h); nw, nh = int(round(w * r)), int(round(h * r))
    canvas = Image.new("RGB", (S, S), (114, 114, 114)); left, top = (S - nw) // 2, (S - nh) // 2
    canvas.paste(rgb.resize((nw, nh), Image.BILINEAR), (left, top))
    x = (np.asarray(canvas, dtype=np.float32) / 255.0).transpose(2, 0, 1)[None]
    with _lock:
        out = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]  # (6, N)
    res: dict[str, Any] = {}
    for name, row in (("eye", 4), ("pterygium", 5)):
        k = int(np.argmax(out[row])); cx, cy, bw, bh = out[:4, k]
        cx, cy, bw, bh = float(cx), float(cy), float(bw), float(bh)  # plain floats: numpy float32 is not JSON-serialisable
        box = [max(0.0, (cx - bw / 2 - left) / r / w), max(0.0, (cy - bh / 2 - top) / r / h), min(1.0, (cx + bw / 2 - left) / r / w), min(1.0, (cy + bh / 2 - top) / r / h)]
        res[name] = {"score": round(float(out[row][k]), 4), "box": [round(float(v), 4) for v in box]}
    res["eye_width_frac"] = round(float(res["eye"]["box"][2] - res["eye"]["box"][0]), 4)
    return res


def crop_eye(img: Image.Image, det: dict[str, Any], margin: float = 1.3, closeup: float = 0.8) -> tuple[Image.Image, str]:
    """Crop to the eye box (width x margin, 4:3), same rule as the C2 training crops; close-ups pass through."""
    w, h = img.size; x0, y0, x1, y1 = det["eye"]["box"]; bw = (x1 - x0) * w
    if bw >= closeup * w:
        return img, "passthrough_closeup"
    cw = max(margin * bw, 64.0); ch = 0.75 * cw
    if cw > w: cw, ch = float(w), 0.75 * w
    if ch > h: ch, cw = float(h), min(float(w), h / 0.75)
    cx, cy = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h
    xa = int(round(min(max(cx - cw / 2, 0), w - cw))); ya = int(round(min(max(cy - ch / 2, 0), h - ch)))
    return img.crop((xa, ya, int(round(xa + cw)), int(round(ya + ch)))), "yolo_eye"
