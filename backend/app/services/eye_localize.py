"""
Optional eye localisation for phone photos (stage 1 of the v3 pipeline).

MediaPipe Face Landmarker -> iris landmarks -> crop to a close-up of the eye (iris ~ 1/5 of the crop width, 4:3).
Falls back to passthrough (photo returned unchanged) when mediapipe is not installed, no face is found, or the photo is already a
close-up. Never raises. With two eyes visible the one nearer the camera (larger iris) is used, matching how the G2 training set was built.

Install (optional): pip install -r requirements-eyecrop.txt
"""
from __future__ import annotations

import logging
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[1] / "ml_models" / "mediapipe" / "face_landmarker.task"
CROP_W_IN_IRIS_RADII = 5.0
MIN_IRIS_PX = 5.0
_lock = threading.Lock()  # the landmarker graph is not safe to call from several threads at once


@lru_cache(maxsize=1)
def _landmarker():
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        if not MODEL_PATH.exists():
            raise FileNotFoundError(MODEL_PATH)
        lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(MODEL_PATH)), running_mode=vision.RunningMode.IMAGE,
            num_faces=1, min_face_detection_confidence=0.25, min_face_presence_confidence=0.25))
        return mp, lm
    except Exception as exc:  # optional dependency
        logger.info("Eye localisation unavailable (%s); photos pass through unchanged.", exc)
        return None


def available() -> bool:
    return _landmarker() is not None


def crop_eye(img: Image.Image) -> dict[str, Any]:
    passthrough = {"image": img, "method": "passthrough", "iris_radius_px": None}
    lm = _landmarker()
    if lm is None:
        return passthrough
    mp, landmarker = lm
    try:
        rgb = np.ascontiguousarray(np.asarray(img.convert("RGB")))
        h, w = rgb.shape[:2]
        with _lock:
            res = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not res.face_landmarks:
            return passthrough
        face, best = res.face_landmarks[0], None
        for centre, ring in ((468, range(469, 473)), (473, range(474, 478))):
            c = np.array([face[centre].x * w, face[centre].y * h])
            r = float(np.mean([np.hypot(face[i].x * w - c[0], face[i].y * h - c[1]) for i in ring]))
            if r >= MIN_IRIS_PX and (best is None or r > best[1]):
                best = (c, r)
        if best is None:
            return passthrough
        c, r = best
        cw = CROP_W_IN_IRIS_RADII * r; ch = 0.75 * cw
        if cw >= 0.8 * w:  # already a close-up
            return passthrough
        x0 = int(round(min(max(c[0] - cw / 2, 0), max(w - cw, 0)))); y0 = int(round(min(max(c[1] - ch / 2, 0), max(h - ch, 0))))
        x1, y1 = min(w, int(round(x0 + cw))), min(h, int(round(y0 + ch)))
        if x1 - x0 < 16 or y1 - y0 < 12:
            return passthrough
        return {"image": img.crop((x0, y0, x1, y1)), "method": "mediapipe", "iris_radius_px": round(r, 1)}
    except Exception:
        logger.warning("Eye localisation failed; using the photo as is.", exc_info=True)
        return passthrough
