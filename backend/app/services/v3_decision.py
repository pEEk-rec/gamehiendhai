"""
v3 decision layer (additive to the existing demo / screening flow): calibrated probability, trust gate, borderline band,
classifier-vs-segmenter consistency and the priority tier. Contract: docs/contracts.md. Pure functions + one JSON file
(ml_models/calibration.json, PROVISIONAL: fitted on one slit-lamp validation fold).
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.pterygium_grading import REFERABLE_MM, is_borderline

MODELS_DIR = Path(__file__).resolve().parents[1] / "ml_models"
REPEATABILITY_MM_PROVISIONAL = 0.5  # until ml_models/repeatability.json exists: growth above this counts as real
SHADOW_NOTICE = "AI estimate (not yet validated on phone photos), sent for doctor review."

TIERS: dict[str, tuple[str, str]] = {  # tier -> (label, next_visit)
    "retake": ("Retake / cannot assess", "now (if the retake also fails: refer for an in-person check)"),
    "refer": ("Refer", "per local referral pathway"),
    "doctor_review": ("Doctor review", "after doctor review"),
    "monitor_3m": ("Monitor (3 months)", "3 months"),
    "monitor": ("Monitor", "6 months"),
    "rescreen_12m": ("Re-screen in 12 months", "12 months"),
    "routine": ("Routine", "routine"),
}


@lru_cache(maxsize=1)
def phone_config() -> dict[str, Any]:
    """Assisted phone mode: C3 thresholds chosen without S4 (ml/v3/calibrate_phone_c3.py)."""
    return json.loads((MODELS_DIR / "phone_assisted.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def calibration() -> dict[str, Any]:
    p = MODELS_DIR / "calibration.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"provisional": True, "temperature": 1.0, "thresholds": {"review": 0.05, "refer": 0.5}, "energy_threshold": None}


def p_calibrated(logits: list[float], classes: list[str]) -> float:
    T = float(calibration().get("temperature") or 1.0)
    z = [v / T for v in logits]
    m = max(z); e = [math.exp(v - m) for v in z]
    return e[classes.index("pterygium")] / sum(e)


def eye_geometry(labels) -> str | None:
    """Reason string if the segmenter's cornea outline does not look like ONE round eye (non-eye photos), else None.
    Measured on 99 accepted held-out slit-lamp photos: cornea was a single blob (largest part = 100%) and aspect <= 2.14;
    a flower photo split into two blobs (50%) and a landscape had almost no cornea."""
    import numpy as np
    cl = ((labels == 1) | (labels == 3))[::4, ::4]
    ys, xs = np.nonzero(cl)
    if len(ys) < 30:
        return None  # 'cornea not found' is handled by the quality check
    seen = np.zeros_like(cl, dtype=bool); biggest = 0
    for y0, x0 in zip(ys, xs):
        if seen[y0, x0]:
            continue
        stack, n = [(y0, x0)], 0; seen[y0, x0] = True
        while stack:
            y, x = stack.pop(); n += 1
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < cl.shape[0] and 0 <= xx < cl.shape[1] and cl[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True; stack.append((yy, xx))
        biggest = max(biggest, n)
    ev = np.linalg.eigvalsh(np.cov(np.vstack([xs, ys]).astype(float)))
    aspect = float(np.sqrt(ev[1] / max(ev[0], 1e-9)))
    if biggest / len(ys) < 0.85 or aspect > 2.6:
        return "The photo does not look like a single eye (the cornea outline is not one round shape)."
    return None


def trust_gate(*, quality: dict[str, Any], energy: float | None, geometry_reason: str | None = None,
               extra_reasons: list[str] | None = None) -> dict[str, Any]:
    reasons: list[str] = list(extra_reasons or [])  # YOLO eye gate: no eye / eye too small
    for i in quality.get("issues", []):
        if i["level"] == "fail" and i["check"] in {"resolution", "exposure", "blur", "eye_found"}:
            reasons.append(i["message"])
    thr = calibration().get("energy_threshold")
    if energy is not None and thr is not None and energy > thr:
        reasons.append("Photo looks unlike the images the model was built on, so it cannot be judged reliably.")
    if geometry_reason:
        reasons.append(geometry_reason)
    return {"passed": not reasons, "reasons": reasons, "ood_score": None if energy is None else round(float(energy), 3),
            "ood_threshold": thr, "provisional": True}


def consistency(*, p_cal: float, lesion: bool, mm: float | None) -> dict[str, str]:
    th = calibration()["thresholds"]
    if p_cal >= th["refer"] and not lesion:
        return {"status": "disagree", "detail": "The classifier sees a pterygium but no growth could be outlined on the cornea."}
    if p_cal < th["review"] and lesion and (mm or 0) >= REFERABLE_MM - 0.5:
        return {"status": "disagree", "detail": "A growth was outlined on the cornea but the classifier does not flag a pterygium."}
    return {"status": "ok", "detail": "Classifier and segmenter agree."}


SYMPTOMS = {"redness": "redness", "irritation": "irritation / foreign-body feeling", "watering": "watering", "growth_noticed": "growth noticed by the person"}


def _rules(*, trust: dict[str, Any], p_cal: float | None, grading: dict[str, Any], growth_mm: float | None,
           blurred: bool | None, exposure_band: str | None, atypical_location: bool = False,
           symptoms: list[str] | None = None) -> tuple[str, list[str], dict[str, Any]]:
    """First matching rule wins (docs/contracts.md). Returns (tier, reasons, derived fields)."""
    th = calibration()["thresholds"]
    lesion = bool(grading.get("pterygium_found"))
    mm = grading.get("encroachment_mm") if lesion else None
    border = is_borderline(mm)
    cons = consistency(p_cal=p_cal if p_cal is not None else 0.0, lesion=lesion, mm=mm)
    growth_real = None if growth_mm is None else growth_mm > REPEATABILITY_MM_PROVISIONAL
    derived = {"mm": mm, "mm_borderline": border, "consistency": cons, "growth_is_real": growth_real}
    if not trust["passed"]:
        return "retake", list(trust["reasons"]) + ["Retake: fill the frame with one open eye, looking straight ahead."], derived
    p = p_cal or 0.0
    # 'suspected' = confident classifier, or a weaker classifier signal that the segmenter corroborates (a growth outlined on the cornea)
    suspected = p >= th["refer"] or (p >= th["review"] and lesion)
    grade = grading.get("grade") or 0

    reasons: list[str] = []
    if suspected and mm is not None and mm > REFERABLE_MM + 0.5:
        reasons.append(f"About {mm:.1f} mm onto the cornea (> {REFERABLE_MM + 0.5:.1f} mm)")
    if suspected and grade >= 2:
        reasons.append(f"Growth is past halfway to the pupil (grade {grade})")
    if suspected and growth_real:
        reasons.append(f"Grew {growth_mm:.1f} mm since the last visit")
    if suspected and blurred:
        reasons.append("Blurred vision reported with a suspected pterygium")
    if reasons:
        return "refer", reasons, derived

    if suspected and border:
        return "doctor_review", [f"About {mm:.1f} mm onto the cornea: too close to the {REFERABLE_MM} mm referral line to call"], derived
    if cons["status"] == "disagree":
        return "doctor_review", [cons["detail"]], derived
    if suspected and atypical_location:  # eye side known + LimbusScan places the lesion on the temporal side
        return "doctor_review", ["Lesion is on the temporal side of the eye; pterygium is usually nasal, so a doctor should look"], derived

    high = exposure_band == "high"
    sym = [SYMPTOMS[s] for s in (symptoms or []) if s in SYMPTOMS]
    if suspected:
        size = "no measurable growth onto the cornea" if mm is None else f"about {mm:.1f} mm onto the cornea"
        first = f"Suspected early pterygium ({size}); under the referral size"
        if sym:  # symptomatic early lesion: shorter follow-up (small extension of the blurred-vision rule)
            return "monitor_3m", [first, "Symptoms reported (" + ", ".join(sym) + "): shorter follow-up; advise lubricating drops and UV protection"], derived
        return ("monitor_3m" if high else "monitor"), [first,
                                                      "High sun exposure: shorter follow-up; advise side-shielded sunglasses" if high else "Re-photograph to check for growth; advise UV protection"], derived
    if high:
        return "rescreen_12m", ["No pterygium seen", "High sun-exposure profile: re-screen in 12 months, advise protection"], derived
    return "routine", ["No pterygium seen"], derived


def decide(*, mode: str, trust: dict[str, Any], p_cal: float | None, grading: dict[str, Any], growth_mm: float | None = None,
           blurred: bool | None = None, exposure_band: str | None = None, atypical_location: bool = False,
           symptoms: list[str] | None = None, phone_score: float | None = None) -> dict[str, Any]:
    ai_tier, ai_reasons, derived = _rules(trust=trust, p_cal=p_cal, grading=grading, growth_mm=growth_mm, blurred=blurred, exposure_band=exposure_band,
                                          atypical_location=atypical_location, symptoms=symptoms)
    phone_ai, notice = None, SHADOW_NOTICE if mode == "shadow" else None
    if mode == "assisted":
        # Phone path PROMOTED by the pre-registered rule (C3 = YOLO lesion confidence, S4 AUC 0.85). Thresholds were chosen without S4, and at them
        # S4 sensitivity is 69% (review) / 55% (refer), so the phone AI FLAGS but never clears anyone: a low score still goes to a doctor.
        cfg = phone_config(); th = cfg["thresholds"]; notice = cfg["notice"]
        s = phone_score if phone_score is not None else 0.0
        flag = "refer" if s >= th["refer"] else "review" if s >= th["review"] else "not_flagged"
        phone_ai = {"detector": "C3", "score": round(float(s), 4), "thresholds": th, "flag": flag, "validation": cfg["validation"]}
        if ai_tier == "retake":
            tier, reasons = ai_tier, ai_reasons
        elif flag == "refer":
            tier, reasons = "refer", ["AI flags a likely pterygium on this phone photo (high-confidence lesion detection); a doctor confirms the referral"]
        elif flag == "review":
            tier, reasons = "doctor_review", ["AI sees a possible pterygium: priority doctor review"]
        else:
            tier, reasons = "doctor_review", ["AI did not flag a pterygium, but phone results never clear anyone (69% sensitivity on the external phone set): routine doctor review"]
    elif mode == "shadow" and ai_tier != "retake":
        tier = "doctor_review"
        reasons = ["Phone photo: the AI estimate is not yet validated, so a doctor reviews it",
                   f"AI estimate alone would be: {TIERS[ai_tier][0]}"]
    else:
        tier, reasons = ai_tier, ai_reasons
    return {
        "deployment_mode": mode,
        "deployment_notice": notice,
        "phone_ai": phone_ai,
        "trust": trust,
        "p_calibrated": None if p_cal is None or not trust["passed"] else round(p_cal, 4),
        "thresholds": {**calibration()["thresholds"], "provisional": True},
        "mm": derived["mm"], "mm_borderline": derived["mm_borderline"], "consistency": derived["consistency"],
        "growth_mm": growth_mm, "growth_is_real": derived["growth_is_real"], "exposure_band": exposure_band,
        "tier": tier, "tier_label": TIERS[tier][0], "next_visit": TIERS[tier][1], "reasons": reasons,
        "ai_tier_estimate": ai_tier,
    }
