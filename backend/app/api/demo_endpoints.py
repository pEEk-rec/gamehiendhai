from __future__ import annotations

"""
Public, stateless live-demo endpoint for the pterygium image models.

    POST /api/demo/analyze   multipart "image" -> verdict, confidence, grade, overlays

No sign-in, no database, nothing is stored. It runs exactly the same quality gate, classifier,
segmenter, overlay drawing and grading as the ASHA screening flow (eye_screening_service), so what the
demo shows is what the app computes.
"""

import base64
import io
import json
import platform
import statistics
import time
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from app.services import eye_detector, eye_localize, limbus_scan, result_files, shadow_log, v3_decision
from app.services import eye_screening_service as svc

router = APIRouter(tags=["demo"])

MAX_BYTES = 12 * 1024 * 1024
_LATENCIES: deque[int] = deque(maxlen=200)  # end-to-end server time of recent analyses (ms)
LIKELY = 0.5  # at or above: "pterygium" (confident); between the flag threshold and this: "possible"


def _data_uri(img: Image.Image | None) -> str | None:
    if img is None:
        return None
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _verdict(p: float, thr: float) -> dict[str, Any]:
    """Final verdict + confidence. Flag threshold comes from the model metadata (chosen on validation)."""
    if p >= LIKELY:
        return {"code": "pterygium", "label": "Pterygium detected", "confidence": round(p, 4),
                "note": "The model is confident a pterygium is present."}
    if p >= thr:
        return {"code": "possible", "label": "Possible pterygium - refer for review", "confidence": round(p, 4),
                "note": "Above the screening flag threshold but not confident. Screening favours catching cases, so this is sent for a doctor's check."}
    return {"code": "none", "label": "No pterygium detected", "confidence": round(1 - p, 4),
            "note": "Below the screening flag threshold."}


def analyze_bytes(data: bytes, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = opts or {}
    mode = opts.get("mode") or "validated"
    t0 = time.perf_counter()
    if not data:
        return {"ok": False, "error": "No image received."}
    if len(data) > MAX_BYTES:
        return {"ok": False, "error": "Photo is larger than 12 MB."}
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:
        return {"ok": False, "error": "Could not read the photo. Use JPG or PNG."}

    t_q = time.perf_counter()
    # Quality is judged on the photo as taken. Slit-lamp photos are naturally soft (measured: sharpness never below 4.4 on 120 held-out
    # photos, 12 would reject 15%), so validated mode fails only on real blur; phone photos keep the stricter default.
    quality = svc.image_quality(img, blur_fail_below=4.0 if mode == "validated" else 12.0)
    # YOLO eye gate (ml_models/eye_gate.json, calibrated: keeps 98% of held-out real eyes, accepts 0.7% of unseen non-eye photos)
    det = eye_detector.detect(img) if eye_detector.available() else None
    gate_cfg = eye_detector.gate_config(); eye_reasons: list[str] = []
    if det is not None:
        if det["eye"]["score"] < gate_cfg["eye_conf_threshold"]:
            eye_reasons.append("No eye found in the photo. Fill the frame with one open eye, looking straight ahead.")
        elif (mw := (gate_cfg.get("min_eye_width_frac") or {}).get(mode) if isinstance(gate_cfg.get("min_eye_width_frac"), dict) else gate_cfg.get("min_eye_width_frac")) and det["eye_width_frac"] < mw:
            eye_reasons.append("The eye is too small in the photo: move closer so the eye fills more of the frame.")
    # Eye cropping is applied to phone (shadow) photos only: slit-lamp photos are already close-ups and cropping them lowered accuracy
    if mode in ("shadow", "assisted") and det is not None and not eye_reasons:
        cimg, cmethod = eye_detector.crop_eye(img, det)
        crop = {"image": cimg, "method": cmethod, "iris_radius_px": None}
    elif mode in ("shadow", "assisted") and det is None:
        crop = eye_localize.crop_eye(img)  # detector not installed: MediaPipe fallback
    else:
        crop = {"image": img, "method": "passthrough", "iris_radius_px": None}
    shown = crop["image"]
    t_m = time.perf_counter()
    analysis = svc.analyze_image(shown)
    t_o = time.perf_counter()
    if not analysis.get("available"):
        return {"ok": False, "error": "Image models are not installed on the server."}
    grading = analysis.get("grading") or {}
    if analysis.get("labels") is not None and not grading.get("cornea_found"):
        if mode in ("shadow", "assisted") and crop["method"] in ("mediapipe", "yolo_eye"):  # an eye WAS found by the localiser; only the size measurement is missing
            quality["issues"].append({"check": "eye_found", "level": "warn",
                                      "message": "Could not outline the cornea in this phone photo, so the growth size is not measured."})
        else:
            quality["issues"].append({"check": "eye_found", "level": "fail",
                                      "message": "Could not find the eye (cornea) in the photo. Fill the frame with one open eye, looking straight ahead."})
    fail = any(i["level"] == "fail" for i in quality["issues"] if i["check"] in {"resolution", "exposure", "blur", "eye_found"})
    # v3 trust gate: quality failures + "unlike the photos the model was built on" (energy score). Provisional threshold.
    trust = v3_decision.trust_gate(quality=quality, energy=analysis.get("energy"),
                                   geometry_reason=v3_decision.eye_geometry(analysis["labels"]) if analysis.get("labels") is not None else None,
                                   extra_reasons=eye_reasons)
    if not trust["passed"] and not fail:
        quality["issues"].append({"check": "unfamiliar_photo", "level": "fail", "message": trust["reasons"][-1]})
    fail = fail or not trust["passed"]
    quality["status"] = "fail" if fail else "warn" if quality["issues"] else "ok"

    p = float(analysis["pterygium_probability"])
    thr = float(analysis.get("threshold", 0.5))
    verdict = _verdict(p, thr)
    flagged = p >= thr
    seg, heat = svc._overlay_images(shown, analysis)
    t_e = time.perf_counter()
    probs = analysis.get("probabilities") or {}
    meta = (svc.image_models() or {}).get("meta", {})
    cm = (meta.get("classifier") or {}).get("metrics") or {}
    sm = (meta.get("segmenter") or {}).get("metrics") or {}

    result: dict[str, Any] = {
        "ok": True,
        "retake": fail,
        "quality": {"status": quality["status"], "issues": quality["issues"]},
        "verdict": None if fail else verdict,
        "pterygium_probability": round(p, 4),
        "flag_threshold": thr,
        "probabilities": probs,
        "grading": None,
        "images": {"photo": _data_uri(ImageOps.contain(shown, (900, 900))), "segmentation": _data_uri(seg), "heatmap": _data_uri(heat)},
        "model": {
            "test_auc": cm.get("auc_pterygium_vs_rest"),
            "segmenter_iou": sm.get("iou"),
            "domain_note": meta.get("domain_note"),
        },
        "elapsed_ms": 0,
    }
    if flagged and not fail and grading.get("pterygium_found"):
        g = grading
        result["grading"] = {
            "grade": g.get("grade"), "encroachment_mm": g.get("encroachment_mm"),
            "fraction_to_pupil": g.get("fraction_to_pupil"), "side": g.get("side"),
            "refer": bool(g.get("encroachment_mm") is not None and g["encroachment_mm"] >= svc.REFERABLE_MM),
            "referable_mm": svc.REFERABLE_MM,
        }
    classes = (meta.get("classifier") or {}).get("classes") or ["other", "pinguecula", "pterygium"]
    p_cal = v3_decision.p_calibrated(analysis["raw_logits"], classes) if analysis.get("raw_logits") else None
    # LimbusScan: robust limbus ellipse (fitted away from the lesion) + unwrapped strip + clock face. It supplies WHERE and HOW WIDE
    # (clock position, side, extent, profile shape), not a second mm number: its depth definition reads ~0.66 mm shallower than the validated
    # grading the 2.5 mm referral line was set on, so the ONE mm shown and used for tiers is the grading value. Its robust limbus fit halves
    # the limbus error vs the expert limbus (0.42 -> 0.21 mm, docs/results/limbus_eval.json).
    limbus, atypical = None, False
    mm_now = grading.get("encroachment_mm") if grading.get("pterygium_found") else None
    if analysis.get("labels") is not None and grading.get("cornea_found") and trust["passed"]:
        try:
            lab = analysis["labels"]
            limbus = limbus_scan.scan(np.asarray(shown.convert("RGB").resize((lab.shape[1], lab.shape[0]), Image.BILINEAR)), lab)
            if limbus is not None:
                crosses = limbus.pop("max_mm") > 0
                limbus.pop("profile_mm_every_10deg", None)
                side = limbus_scan.side_of(limbus["peak_deg"], opts.get("eye_side")) if crosses else None
                limbus["side"] = side
                atypical = side == "temporal"
                if crosses:
                    label = (f"{mm_now:.1f} mm  " if mm_now is not None else "") + f"{limbus['clock_position']:.0f} o'clock" + (f"  {side}" if side else "")
                    limbus["overlay_png"] = limbus_scan.overlay(ImageOps.contain(shown, (900, 900)), lab.shape, limbus, label)
                else:
                    limbus["overlay_png"] = None
                limbus.pop("_depth_frac", None)
        except Exception:  # an explanation must never break the analysis
            limbus = None
    result["limbus_scan"] = limbus
    prev = opts.get("previous_mm")
    growth = round(mm_now - prev, 2) if (prev is not None and mm_now is not None) else None
    result.update(v3_decision.decide(mode=mode, trust=trust, p_cal=p_cal, grading=grading, growth_mm=growth,
                                     blurred=opts.get("blurred_vision"), exposure_band=opts.get("exposure_band"),
                                     atypical_location=atypical, symptoms=opts.get("symptoms"),
                                     phone_score=det["pterygium"]["score"] if det is not None else None))
    result["mm_method"] = "grading_circle" if grading.get("pterygium_found") else None
    result["eye_crop"] = {"method": crop["method"], "iris_radius_px": crop["iris_radius_px"]}
    result["eye_detection"] = None if det is None else {"eye_score": det["eye"]["score"], "eye_width_frac": det["eye_width_frac"], "threshold": gate_cfg["eye_conf_threshold"]}
    if mode in ("shadow", "assisted"):  # phone modes: log the AI estimate (no image, no personal data) so it can be compared with the doctor's label
        try:
            result["case_id"] = shadow_log.log_prediction(ai_tier_estimate=result["ai_tier_estimate"], p_calibrated=result["p_calibrated"],
                                                          trust_passed=trust["passed"], eye_crop=crop["method"], mm=result["mm"])
        except Exception:  # logging must never break an analysis
            result["case_id"] = None
    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
    result["timings_ms"] = {
        "quality_check": round((t_m - t_q) * 1000),
        "models_and_heatmap": round((t_o - t_m) * 1000),  # classifier + segmenter + occlusion map (49 extra classifier runs)
        "overlays": round((t_e - t_o) * 1000),
    }
    _LATENCIES.append(result["elapsed_ms"])
    return result


def _opt_bool(v: str | None) -> bool | None:
    return None if v is None or v == "" else v.strip().lower() in {"1", "true", "yes", "y"}


@router.post("/demo/analyze")
async def demo_analyze(
    image: UploadFile = File(...),
    mode: str = Form("validated"),  # validated = slit-lamp / vision-centre flow, shadow = ASHA phone flow (docs/contracts.md)
    exposure_band: str | None = Form(None),
    previous_mm: float | None = Form(None),
    blurred_vision: str | None = Form(None),
    eye_side: str | None = Form(None),  # "left" | "right": turns LimbusScan's clock position into nasal / temporal
    symptoms: str | None = Form(None),  # comma list: redness, irritation, watering, growth_noticed
):
    if mode not in {"validated", "shadow", "assisted"}:
        raise HTTPException(status_code=422, detail="mode must be 'validated', 'assisted' or 'shadow'")
    if exposure_band not in {None, "", "low", "high"}:
        raise HTTPException(status_code=422, detail="exposure_band must be 'low' or 'high'")
    if eye_side not in {None, "", "left", "right"}:
        raise HTTPException(status_code=422, detail="eye_side must be 'left' or 'right'")
    data = await image.read()
    sym = [s.strip() for s in (symptoms or "").split(",") if s.strip()]
    opts = {"mode": mode, "exposure_band": exposure_band or None, "previous_mm": previous_mm, "blurred_vision": _opt_bool(blurred_vision),
            "eye_side": eye_side or None, "symptoms": sym}
    res = await run_in_threadpool(analyze_bytes, data, opts)
    try:  # numbered copy of the raw model scores (backend/results/resN.json)
        res["result_file"] = await run_in_threadpool(lambda: result_files.write(source="demo", image_bytes=data, analysis=res, options=opts))
    except Exception:
        res["result_file"] = None
    return JSONResponse(status_code=200 if res.get("ok") else 422, content=res)


@router.post("/demo/preview")
async def demo_preview(image: UploadFile = File(...)):
    """Live check of one camera frame for the public demo (same as /asha/preview; nothing is saved)."""
    data = await image.read()
    try:
        return await run_in_threadpool(svc.preview_frame, data)
    except svc.AshaError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.as_detail()})


@router.get("/demo/performance")
async def demo_performance():
    """Held-out test metrics (from training) + measured inference latency of the analyses run on this server."""
    meta = (svc.image_models() or {}).get("meta", {})
    cm = (meta.get("classifier") or {}).get("metrics") or {}
    sm = (meta.get("segmenter") or {}).get("metrics") or {}
    at = cm.get("at_chosen_threshold") or {}
    lat = sorted(_LATENCIES)
    latency = None
    if lat:
        latency = {"n": len(lat), "median_ms": round(statistics.median(lat)),
                   "p95_ms": lat[min(len(lat) - 1, int(0.95 * len(lat)))], "max_ms": lat[-1]}
    return {
        "classifier": {"auc": cm.get("auc_pterygium_vs_rest"), "auc_ci95": cm.get("auc_ci95"),
                       "sensitivity": at.get("sensitivity"), "specificity": at.get("specificity"), "ppv": at.get("ppv"),
                       "threshold": cm.get("chosen_threshold"), "test_pterygium": cm.get("test_pterygium"), "test_images": cm.get("test_images")},
        "segmenter": {"iou": sm.get("iou"), "grade_within_one": (sm.get("grading") or {}).get("within_one_grade"),
                      "mm_mae": (sm.get("grading") or {}).get("encroachment_mae_mm"), "test_images": sm.get("test_images")},
        "latency": latency,
        "runtime": {"device": "CPU (ONNX Runtime)", "cpu": platform.processor() or platform.machine(), "python": platform.python_version()},
    }


TESTSET_DIR = Path(__file__).resolve().parents[1] / "demo_testset"


@lru_cache(maxsize=1)
def _testset() -> dict[str, Any]:
    """Audited sample of the held-out test fold (see ml/v2/make_demo_testset.py). Truth labels are the SLID annotations."""
    return json.loads((TESTSET_DIR / "manifest.json").read_text(encoding="utf-8"))


@router.get("/demo/testset")
async def demo_testset():
    m = _testset()
    return {
        "description": m["description"], "split": m["split"], "seed": m["seed"], "counts": m["counts"],
        "test_fold_size": m["test_fold_size"], "audit": m["audit"],
        "items": [{"id": i["id"], "label": i["label"], "slid_file": i["slid_file"]} for i in m["items"]],
    }


@router.get("/demo/testset/image/{image_id}")
async def demo_testset_image(image_id: str):
    if not any(i["id"] == image_id for i in _testset()["items"]):  # only manifest ids: no path traversal
        raise HTTPException(status_code=404, detail="Unknown test image")
    return FileResponse(TESTSET_DIR / "images" / f"{image_id}.jpg", media_type="image/jpeg")


def _evaluate_testset() -> dict[str, Any]:
    """Run the classifier LIVE on every stored held-out image and tally against the true labels (nothing precomputed)."""
    models = svc.image_models()
    if not models or "classifier" not in models:
        return {"ok": False, "error": "Classifier is not loaded."}
    meta, sess = models["meta"], models["classifier"]
    cw, ch = meta["classifier"]["input"]
    classes = meta["classifier"]["classes"]
    pi = classes.index("pterygium")
    thr = float(meta["classifier"]["metrics"].get("chosen_threshold", 0.5))
    rows, t0 = [], time.perf_counter()
    for it in _testset()["items"]:
        img = Image.open(TESTSET_DIR / "images" / f"{it['id']}.jpg").convert("RGB")
        probs = svc._softmax(sess.run(None, {"image": svc._to_input(img, cw, ch, meta["mean"], meta["std"])})[0][0])
        rows.append({"id": it["id"], "label": it["label"], "p": round(float(probs[pi]), 4), "pred": classes[int(np.argmax(probs))]})
    total = time.perf_counter() - t0
    tp = sum(r["label"] == "pterygium" and r["p"] >= thr for r in rows)
    fn = sum(r["label"] == "pterygium" and r["p"] < thr for r in rows)
    fp = sum(r["label"] != "pterygium" and r["p"] >= thr for r in rows)
    tn = sum(r["label"] != "pterygium" and r["p"] < thr for r in rows)
    ping = [r for r in rows if r["label"] == "pinguecula"]
    div = lambda a, b: round(a / b, 4) if b else None  # noqa: E731
    return {
        "ok": True, "threshold": thr, "n": len(rows),
        "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "sensitivity": div(tp, tp + fn), "specificity": div(tn, tn + fp), "ppv": div(tp, tp + fp),
        "pinguecula_flagged": sum(r["p"] >= thr for r in ping), "pinguecula_total": len(ping),
        "ms_per_image": round(total * 1000 / max(1, len(rows))), "total_s": round(total, 1),
        "errors": [r for r in rows if (r["label"] == "pterygium") != (r["p"] >= thr)],
        "note": "Detector only (no outline/heat-map), run live on a stratified sample of the held-out test fold.",
    }


@router.post("/demo/testset/evaluate")
async def demo_testset_evaluate():
    return await run_in_threadpool(_evaluate_testset)


@router.get("/demo/health")
async def demo_health():
    models = svc.image_models()
    return {"models_loaded": bool(models), "has_segmenter": bool(models and "segmenter" in models)}


class FeedbackIn(BaseModel):
    case_id: str = Field(min_length=6, max_length=32)
    doctor_label: str = Field(pattern="^(pterygium|not_pterygium|unsure)$")
    note: str | None = Field(default=None, max_length=200)


@router.post("/demo/feedback")
async def demo_feedback(body: FeedbackIn):
    """Doctor's label for a shadow-mode case (docs/contracts.md). The latest label per case wins."""
    if not await run_in_threadpool(shadow_log.has_case, body.case_id):
        raise HTTPException(status_code=404, detail="Unknown case_id (only shadow-mode analyses are logged)")
    await run_in_threadpool(shadow_log.log_feedback, body.case_id, body.doctor_label, body.note)
    return {"ok": True}


@router.get("/demo/shadow-stats")
async def demo_shadow_stats():
    """Live agreement between the phone AI estimate and doctor labels (shadow mode). Drives the 'agreement so far' counter."""
    return await run_in_threadpool(shadow_log.stats)
