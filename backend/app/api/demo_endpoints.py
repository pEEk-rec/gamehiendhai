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
import platform
import statistics
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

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


def analyze_bytes(data: bytes) -> dict[str, Any]:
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
    quality = svc.image_quality(img)
    t_m = time.perf_counter()
    analysis = svc.analyze_image(img)
    t_o = time.perf_counter()
    if not analysis.get("available"):
        return {"ok": False, "error": "Image models are not installed on the server."}
    grading = analysis.get("grading") or {}
    if analysis.get("labels") is not None and not grading.get("cornea_found"):
        quality["issues"].append({"check": "eye_found", "level": "fail",
                                  "message": "Could not find the eye (cornea) in the photo. Fill the frame with one open eye, looking straight ahead."})
    fail = any(i["level"] == "fail" for i in quality["issues"] if i["check"] in {"resolution", "exposure", "blur", "eye_found"})
    quality["status"] = "fail" if fail else "warn" if quality["issues"] else "ok"

    p = float(analysis["pterygium_probability"])
    thr = float(analysis.get("threshold", 0.5))
    verdict = _verdict(p, thr)
    flagged = p >= thr
    seg, heat = svc._overlay_images(img, analysis)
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
        "images": {"photo": _data_uri(ImageOps.contain(img, (900, 900))), "segmentation": _data_uri(seg), "heatmap": _data_uri(heat)},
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
    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
    result["timings_ms"] = {
        "quality_check": round((t_m - t_q) * 1000),
        "models_and_heatmap": round((t_o - t_m) * 1000),  # classifier + segmenter + occlusion map (49 extra classifier runs)
        "overlays": round((t_e - t_o) * 1000),
    }
    _LATENCIES.append(result["elapsed_ms"])
    return result


@router.post("/demo/analyze")
async def demo_analyze(image: UploadFile = File(...)):
    data = await image.read()
    res = await run_in_threadpool(analyze_bytes, data)
    return JSONResponse(status_code=200 if res.get("ok") else 422, content=res)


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


@router.get("/demo/health")
async def demo_health():
    models = svc.image_models()
    return {"models_loaded": bool(models), "has_segmenter": bool(models and "segmenter" in models)}
