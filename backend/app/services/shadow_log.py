"""
Shadow-mode log: the phone model runs silently, its estimate is logged next to the doctor's eventual label, and the agreement is tracked
before the phone path is ever promoted. Stores NO image and no personal data: only a random case id, the AI tier/score and the doctor's label.
File: backend/data/shadow_log.jsonl (git-ignored, append-only).
"""
from __future__ import annotations

import json
import math
import threading
import time
import uuid
from pathlib import Path
from typing import Any

LOG = Path(__file__).resolve().parents[2] / "data" / "shadow_log.jsonl"
_lock = threading.Lock()
SUSPECTED_TIERS = {"refer", "doctor_review", "monitor", "monitor_3m"}  # AI estimate says "pterygium may be present"
LABELS = {"pterygium", "not_pterygium", "unsure"}


def _append(rec: dict[str, Any]) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with _lock, open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def _read() -> list[dict[str, Any]]:
    if not LOG.exists():
        return []
    with _lock, open(LOG, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def log_prediction(*, ai_tier_estimate: str, p_calibrated: float | None, trust_passed: bool, eye_crop: str, mm: float | None) -> str:
    case_id = uuid.uuid4().hex[:12]
    _append({"type": "prediction", "case_id": case_id, "ts": round(time.time()), "ai_tier_estimate": ai_tier_estimate,
             "p_calibrated": p_calibrated, "trust_passed": trust_passed, "eye_crop": eye_crop, "mm": mm})
    return case_id


def has_case(case_id: str) -> bool:
    return any(r["type"] == "prediction" and r["case_id"] == case_id for r in _read())


def log_feedback(case_id: str, doctor_label: str, note: str | None) -> None:
    _append({"type": "feedback", "case_id": case_id, "ts": round(time.time()), "doctor_label": doctor_label, "note": (note or "")[:200]})


def _wilson(k: int, n: int, z: float = 1.96) -> dict[str, float | None]:
    if n == 0:
        return {"value": None, "low": None, "high": None}
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return {"value": round(p, 3), "low": round(max(0.0, c - h), 3), "high": round(min(1.0, c + h), 3)}


def stats() -> dict[str, Any]:
    recs = _read()
    pred = {r["case_id"]: r for r in recs if r["type"] == "prediction"}
    fb: dict[str, dict[str, Any]] = {}
    for r in recs:  # latest feedback per case wins
        if r["type"] == "feedback" and r["case_id"] in pred:
            fb[r["case_id"]] = r
    tp = fn = fp = tn = unsure = retake_with_label = 0
    for cid, f in fb.items():
        p = pred[cid]
        if f["doctor_label"] == "unsure":
            unsure += 1; continue
        if p["ai_tier_estimate"] == "retake":
            retake_with_label += 1; continue
        suspected, truth = p["ai_tier_estimate"] in SUSPECTED_TIERS, f["doctor_label"] == "pterygium"
        tp += suspected and truth; fn += (not suspected) and truth; fp += suspected and (not truth); tn += (not suspected) and (not truth)
    n_lab = tp + fn + fp + tn
    return {
        "mode": "shadow", "n_cases_logged": len(pred), "n_with_doctor_label": len(fb), "n_unsure": unsure, "n_retake_cases_labelled": retake_with_label,
        "agreement": {"n_scored": n_lab, "tp": tp, "fn": fn, "fp": fp, "tn": tn,
                      "sensitivity": _wilson(tp, tp + fn), "specificity": _wilson(tn, tn + fp), "ppv": _wilson(tp, tp + fp),
                      "overall_agreement": _wilson(tp + tn, n_lab)},
        "ai_suspected_means": sorted(SUSPECTED_TIERS),
        "promotion_rule": "Phone path stays in shadow mode until an external validation target is met (not before 150 labelled cases).",
        "promoted": False,
    }
