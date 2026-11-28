"""
Pterygium extent grading from a segmentation label map.

Label map classes: 0 background, 1 cornea, 2 pterygium, 3 pupil.

Grading follows the common clinical "extent" scheme used in field screening:
    Grade 1  growth crosses the limbus but stays in the outer half of the distance
             between limbus and pupil margin
    Grade 2  growth reaches the inner half, but not the pupil margin
    Grade 3  growth reaches or crosses the pupil margin (visual axis threatened)

Encroachment onto the cornea is also estimated in millimetres, using the average adult
horizontal corneal diameter (11.7 mm) as the scale. The referral rule uses the SEED study
definition of a referable pterygium: > 2.5 mm onto the cornea from the limbus.

Pure numpy so it runs in the backend without torch and is shared with the training eval.
"""
from __future__ import annotations

from typing import Any

import numpy as np

CORNEA, PTERYGIUM, PUPIL = 1, 2, 3
CORNEA_DIAMETER_MM = 11.7
REFERABLE_MM = 2.5
MIN_PTERYGIUM_PIXELS = 60
BORDERLINE_MM = 0.5  # +/- band around REFERABLE_MM where the measurement cannot separate 'refer' from 'monitor'


def is_borderline(mm: float | None) -> bool:
    return mm is not None and abs(mm - REFERABLE_MM) <= BORDERLINE_MM


def grade_from_label_map(labels: np.ndarray) -> dict[str, Any]:
    h, w = labels.shape
    pupil = labels == PUPIL
    eye = (labels == CORNEA) | pupil | (labels == PTERYGIUM)
    ptery = labels == PTERYGIUM
    result: dict[str, Any] = {
        "cornea_found": False,
        "pterygium_found": False,
        "grade": None,
        "encroachment_mm": None,
        "fraction_to_pupil": None,
        "side": None,
        "pterygium_area_fraction": round(float(ptery.mean()), 5),
        "cornea_area_fraction": round(float(((labels == CORNEA) | pupil).mean()), 5),
    }

    cornea_like = (labels == CORNEA) | pupil
    if cornea_like.sum() < 0.02 * h * w:
        return result
    result["cornea_found"] = True

    ys, xs = np.nonzero(pupil if pupil.sum() > 30 else cornea_like)
    cy, cx = float(ys.mean()), float(xs.mean())
    yy, xx = np.nonzero(cornea_like)
    dist = np.hypot(yy - cy, xx - cx)
    r_cornea = float(np.percentile(dist, 97))
    r_pupil = float(np.sqrt(pupil.sum() / np.pi)) if pupil.sum() > 30 else 0.35 * r_cornea
    if r_cornea <= r_pupil + 2:
        return result

    if ptery.sum() < MIN_PTERYGIUM_PIXELS:
        result["grade"] = 0
        result["encroachment_mm"] = 0.0
        return result
    result["pterygium_found"] = True

    py, px = np.nonzero(ptery & eye)
    if len(py) == 0:
        py, px = np.nonzero(ptery)
    d = np.hypot(py - cy, px - cx)
    k = int(np.argmin(d))
    d_min = float(d[k])
    depth = r_cornea - d_min
    mm = max(0.0, depth) / r_cornea * (CORNEA_DIAMETER_MM / 2)
    frac = max(0.0, depth) / (r_cornea - r_pupil)

    if d_min <= r_pupil * 1.05:
        grade = 3
    elif frac >= 0.5:
        grade = 2
    else:
        grade = 1

    result.update(
        {
            "grade": grade,
            "encroachment_mm": round(float(mm), 2),
            "fraction_to_pupil": round(float(min(frac, 1.0)), 3),
            "side": "left of image" if px[k] < cx else "right of image",
            "apex_xy": [int(px[k]), int(py[k])],
            "center_xy": [int(cx), int(cy)],
            "r_cornea_px": round(r_cornea, 1),
            "r_pupil_px": round(r_pupil, 1),
        }
    )
    return result
