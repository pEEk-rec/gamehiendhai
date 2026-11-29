"""
Eye localisation & normalisation (final-build-plan stage 1). MediaPipe Face Landmarker -> iris landmarks -> crop each eye to a
SLID-like close-up (iris ~ 1/5 of crop width, 4:3). If no face/iris is found the photo is returned unchanged
(method="passthrough": it is presumably already a close-up). Same function for training, evaluation and (later) the backend.

    from eye_crop import EyeCropper
    crops = EyeCropper().crop(bgr)  -> [{"image": bgr_crop, "method": "mediapipe", "iris_radius_px": r, "side": "left"|"right"}]
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "backend/app/ml_models/mediapipe/face_landmarker.task"
CROP_W_IN_IRIS_RADII = 5.0  # crop width = 5 x iris radius (SLID close-ups show the iris at ~40% of the width)
MIN_IRIS_PX = 5.0


class EyeCropper:
    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        self._mp = mp
        self._lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(MODEL)), running_mode=vision.RunningMode.IMAGE,
            num_faces=1, min_face_detection_confidence=0.25, min_face_presence_confidence=0.25))

    def crop(self, bgr: np.ndarray) -> list[dict]:
        h, w = bgr.shape[:2]
        res = self._lm.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
        out = []
        for face in res.face_landmarks[:1]:
            for side, centre, ring in (("right", 468, range(469, 473)), ("left", 473, range(474, 478))):
                c = np.array([face[centre].x * w, face[centre].y * h])
                r = float(np.mean([np.hypot(face[i].x * w - c[0], face[i].y * h - c[1]) for i in ring]))
                if r < MIN_IRIS_PX:
                    continue
                cw = CROP_W_IN_IRIS_RADII * r; ch = 0.75 * cw
                if cw >= 0.8 * w:  # already a close-up: the crop would be (almost) the whole photo, leave it as is
                    continue
                x0 = int(round(min(max(c[0] - cw / 2, 0), max(w - cw, 0)))); y0 = int(round(min(max(c[1] - ch / 2, 0), max(h - ch, 0))))
                x1, y1 = min(w, int(round(x0 + cw))), min(h, int(round(y0 + ch)))
                if x1 - x0 >= 16 and y1 - y0 >= 12:
                    out.append({"image": bgr[y0:y1, x0:x1], "method": "mediapipe", "iris_radius_px": round(r, 1), "side": side})
        return out or [{"image": bgr, "method": "passthrough", "iris_radius_px": None, "side": None}]
