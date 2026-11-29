"""
Numbered result files: every eye photo that goes through the models (live demo or ASHA screening) is written to
backend/results/res1.json, res2.json, ... with the photo beside it (res1.jpg, ...), so the raw backend scores can be shown
next to what the app displays. Images inside the response (overlays, heatmaps) are left out; only scores and decisions are kept.
Folder is git-ignored. Writing a file must never break an analysis, so callers wrap it.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RESULTS_DIR = Path(__file__).resolve().parents[2] / "results"
_lock = threading.Lock()
_NAME = re.compile(r"^res(\d+)\.json$")
# Screening fields worth keeping; patient name, phone and address are not written.
SCREENING_KEYS = ("id", "patient_id", "eye", "age", "sex", "occupation", "severity", "recommendation", "pterygium_probability", "grade",
                  "encroachment_mm", "answers", "quality", "risk_result", "progression", "explanation", "guidance", "referrals",
                  "image_result", "created_at")


def _strip(value: Any) -> Any:
    """Drop embedded images (data: URIs, *_png fields) so the file holds scores only."""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if not k.endswith("_png") and k not in {"images", "photo"}}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    if isinstance(value, str) and value.startswith("data:"):
        return None
    return value


def _summary(r: dict[str, Any]) -> dict[str, Any]:
    """The headline numbers each model produced, read from a /api/demo/analyze-shaped result."""
    grading = r.get("grading") or {}
    limbus = r.get("limbus_scan") or {}
    return {
        "classifier": {
            "pterygium_probability": r.get("pterygium_probability"),
            "p_calibrated": r.get("p_calibrated"),
            "flag_threshold": r.get("flag_threshold"),
            "class_probabilities": r.get("probabilities"),
            "verdict": r.get("verdict"),
        },
        "segmenter_grading": {
            "grade": grading.get("grade"),
            "encroachment_mm": grading.get("encroachment_mm"),
            "fraction_to_pupil": grading.get("fraction_to_pupil"),
            "side": grading.get("side"),
            "mm_used_for_tier": r.get("mm"),
            "mm_borderline": r.get("mm_borderline"),
        },
        "limbus_scan": {k: limbus.get(k) for k in ("clock_position", "side", "angular_extent_deg", "peak_deg")} if limbus else None,
        "phone_detector": r.get("phone_ai"),
        "eye_detection": r.get("eye_detection"),
        "eye_crop": r.get("eye_crop"),
        "trust_gate": r.get("trust"),
        "quality": r.get("quality"),
        "decision": {
            "deployment_mode": r.get("deployment_mode"),
            "tier": r.get("tier"),
            "tier_label": r.get("tier_label"),
            "reasons": r.get("reasons"),
            "next_visit": r.get("next_visit"),
            "retake": r.get("retake"),
        },
        "timings_ms": r.get("timings_ms"),
        "elapsed_ms": r.get("elapsed_ms"),
    }


def _pct(x: Any) -> str | None:
    return f"{round(float(x) * 100)}%" if isinstance(x, (int, float)) else None


def _website(source: str, r: dict[str, Any] | None, s: dict[str, Any] | None) -> dict[str, Any]:
    """The values the result page puts on screen for this photo, in the same words, so the file can be read next to the website."""
    r = r or {}
    grading = r.get("grading") or {}
    ls = r.get("limbus_scan") or {}
    out: dict[str, Any] = {
        "ai_decision": r.get("tier_label"),
        "next_visit": r.get("next_visit"),
        "reasons": r.get("reasons"),
        "deployment_notice": r.get("deployment_notice"),
        "growth_mm": r.get("mm"),
        "mm_borderline": r.get("mm_borderline"),
        "grade": grading.get("grade"),
        "phone_ai_flag": (r.get("phone_ai") or {}).get("flag"),
        "limbus_scan": f"{ls['clock_position']:.0f} o'clock {ls.get('side') or ''}".strip() if ls.get("clock_position") is not None else None,
        "retake_reasons": (r.get("trust") or {}).get("reasons") if r.get("retake") else None,
    }
    if source == "demo":
        out["verdict"] = (r.get("verdict") or {}).get("label")
        out["pterygium_probability"] = _pct(r.get("pterygium_probability"))
    if s:
        ir = s.get("image_result") or {}
        risk = s.get("risk_result") or {}
        ref = (s.get("referrals") or [None])[-1] or {}
        p = s.get("pterygium_probability")
        out.update({
            "severity": s.get("severity"),
            "recommendation": s.get("recommendation"),
            "grade": s.get("grade"),
            "growth_onto_cornea_mm": s.get("encroachment_mm"),
            "looks_like_pterygium": _pct(p),
            "photo_model_flag": None if p is None else ("flagged by the photo model" if p >= (ir.get("threshold") or 0.5) else "below the flag level"),
            "next_check": (s.get("guidance") or {}).get("follow_up"),
            "referred_to": ref.get("doctor_name"),
            "questionnaire_risk": None if not risk.get("available") else {
                "band": risk.get("band"), "relative_risk": risk.get("relative_risk"),
                "probability": _pct(risk.get("probability")), "baseline": _pct(risk.get("baseline")),
                "top_factors": [{"factor": c.get("label"), "contribution": c.get("contribution")} for c in (risk.get("contributions") or [])[:7]],
            },
        })
    return {k: v for k, v in out.items() if v is not None}


def _next_name() -> str:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    nums = [int(m.group(1)) for p in RESULTS_DIR.iterdir() if (m := _NAME.match(p.name))]
    return f"res{max(nums, default=0) + 1}"


def write(*, source: str, image_bytes: bytes | None, analysis: dict[str, Any] | None,
          options: dict[str, Any] | None = None, screening: dict[str, Any] | None = None) -> str:
    """Write the next resN.json (and resN.jpg); returns the name, e.g. "res3"."""
    with _lock:
        name = _next_name()
        photo = None
        if image_bytes:
            photo = f"{name}.jpg"
            (RESULTS_DIR / photo).write_bytes(image_bytes)
        doc = {
            "file": name,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": source,
            "photo": photo,
            "photo_bytes": len(image_bytes) if image_bytes else 0,
            "options": options or {},
            "website_shows": _website(source, analysis, screening),
            "model_scores": _summary(analysis) if analysis else None,
            "screening": _strip({k: screening[k] for k in SCREENING_KEYS if k in screening}) if screening else None,
            "full_response": _strip(analysis) if analysis else None,
        }
        (RESULTS_DIR / f"{name}.json").write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
        return name
