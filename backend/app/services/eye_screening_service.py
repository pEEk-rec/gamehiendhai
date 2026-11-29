from __future__ import annotations

"""
Pterygium screening for ASHA workers.

One screening = one eye photo + a short questionnaire. The pipeline:

    1. data quality      image resolution / exposure / blur / eye found; questionnaire ranges
    2. image models      classifier -> P(pterygium); segmenter -> cornea, pupil, lesion
    3. grade             extent toward the pupil + encroachment in mm (pterygium_grading)
    4. risk model        logistic regression trained on ICMR-EYE SEE data (exact contributions)
    5. progression       transparent points score from published progression factors and
                         measured growth since the person's previous screening
    6. severity          explicit rules -> none / low / moderate / high (or retake)
    7. explanation       every factor that moved the result, with direction and source
    8. referral          high severity -> report sent automatically to the nearest
                         ophthalmologist; moderate -> ASHA can send with one click

Models live in backend/app/ml_models (trained by ml/train_*.py). If the image models are
missing, the service still works on the questionnaire and says so in the report.
"""

import base64
import hashlib
import html
import io
import json
import logging
import math
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from PIL import Image, ImageDraw, ImageOps
from psycopg.rows import dict_row
from psycopg.types.json import Json

from app.core.config import BACKEND_ROOT, settings
from app.core.passwords import hash_password, verify_password
from app.services.pterygium_grading import REFERABLE_MM, grade_from_label_map

logger = logging.getLogger(__name__)

MODELS_DIR = Path(__file__).resolve().parents[1] / "ml_models"
UPLOAD_DIR = BACKEND_ROOT / "uploads" / "eye_screenings"
REPORT_DIR = BACKEND_ROOT / "uploads" / "eye_reports"
SESSION_TTL_HOURS = 24 * 7
MAX_IMAGE_BYTES = 12 * 1024 * 1024

SEVERITY_ORDER = ["retake", "none", "low", "moderate", "high"]


class AshaError(Exception):
    def __init__(self, status_code: int, code: str, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message
        self.field_errors = field_errors or {}

    def as_detail(self) -> dict[str, Any]:
        detail: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.field_errors:
            detail["field_errors"] = self.field_errors
        return detail


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------


def _conn():
    return psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row)


def _jsonable(v: Any) -> Any:
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_uuid(v: str) -> bool:
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# ASHA accounts + sessions
# ---------------------------------------------------------------------------


def _worker_public(w: dict[str, Any]) -> dict[str, Any]:
    return {
        "sub": str(w["id"]),
        "worker_id": str(w["id"]),
        "name": w["name"],
        "email": w["email"],
        "mobile": w.get("phone"),
        "role": "asha",
        "village": w.get("village"),
        "district": w.get("district"),
        "state": w.get("state"),
        "latitude": w.get("latitude"),
        "longitude": w.get("longitude"),
    }


def _new_session(cur, worker: dict[str, Any]) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    cur.execute(
        "INSERT INTO asha_sessions (token_hash, worker_id, expires_at) VALUES (%s, %s, %s)",
        (_hash_token(token), worker["id"], datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)),
    )
    return {"token": token, "user": _worker_public(worker)}


def register_worker(
    *, name: str, email: str, password: str, phone: str | None, village: str | None,
    district: str | None, state: str | None, latitude: float | None, longitude: float | None,
) -> dict[str, Any]:
    email = email.strip().lower()
    errors = {}
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors["email"] = "Enter a valid email address"
    if len(password) < 8:
        errors["password"] = "Use at least 8 characters"
    if not name.strip():
        errors["name"] = "Name is required"
    if errors:
        raise AshaError(422, "validation_error", "Please correct the highlighted fields", errors)
    if (latitude is None or longitude is None) and village:
        latitude, longitude = _geocode(", ".join(p for p in [village, district, state] if p))
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM asha_workers WHERE lower(email) = %s", (email,))
        if cur.fetchone():
            raise AshaError(409, "email_taken", "An ASHA account with this email already exists",
                            {"email": "Already registered"})
        cur.execute(
            """INSERT INTO asha_workers (name, email, phone, password_hash, village, district, state, latitude, longitude)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (name.strip(), email, phone, hash_password(password), village, district, state, latitude, longitude),
        )
        worker = cur.fetchone()
        return _jsonable(_new_session(cur, worker))


def login_worker(email: str, password: str) -> dict[str, Any]:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM asha_workers WHERE lower(email) = %s AND is_active", (email.strip().lower(),))
        worker = cur.fetchone()
        if not worker or not verify_password(password, worker["password_hash"]):
            raise AshaError(401, "invalid_credentials", "Invalid email or password")
        return _jsonable(_new_session(cur, worker))


def get_worker_by_token(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT w.* FROM asha_sessions s JOIN asha_workers w ON w.id = s.worker_id
               WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > now() AND w.is_active""",
            (_hash_token(token),),
        )
        return cur.fetchone()


def revoke_session(token: str) -> None:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE asha_sessions SET revoked_at = now() WHERE token_hash = %s", (_hash_token(token),))


# ---------------------------------------------------------------------------
# Patients registered by an ASHA worker
# ---------------------------------------------------------------------------

PATIENT_FIELDS = ("name", "phone", "age", "sex", "village", "occupation", "latitude", "longitude", "notes")


def _clean_patient(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    errors: dict[str, str] = {}
    name = (data.get("name") or "").strip()
    if not name:
        errors["name"] = "Name is required"
    out["name"] = name
    phone = (data.get("phone") or "").strip() or None
    if phone and len(re.sub(r"\D", "", phone)) < 10:
        errors["phone"] = "Enter a 10-digit mobile number"
    out["phone"] = phone
    age = _num(data.get("age"))
    if age is not None and not 1 <= age <= 110:
        errors["age"] = "Age must be 1-110"
    out["age"] = int(age) if age is not None else None
    sex = (data.get("sex") or "").strip().lower() or None
    if sex and sex not in ("male", "female", "other"):
        errors["sex"] = "Choose male, female or other"
    out["sex"] = sex
    for k in ("village", "occupation", "notes"):
        out[k] = (data.get(k) or "").strip() or None
    out["latitude"], out["longitude"] = _num(data.get("latitude")), _num(data.get("longitude"))
    if errors:
        raise AshaError(422, "validation_error", "Please correct the highlighted fields", errors)
    return out


def create_patient(worker: dict[str, Any], data: dict[str, Any], *, allow_duplicate: bool = False) -> dict[str, Any]:
    p = _clean_patient(data)
    key = _person_key(p["phone"], p["name"], p["village"])
    with _conn() as conn, conn.cursor() as cur:
        if not allow_duplicate:
            cur.execute("SELECT id, name FROM asha_patients WHERE worker_id = %s AND person_key = %s", (worker["id"], key))
            dup = cur.fetchone()
            if dup:
                raise AshaError(409, "duplicate", f"{dup['name']} is already registered with these details",
                                {"existing_patient_id": str(dup["id"])})
        cur.execute(
            """INSERT INTO asha_patients (worker_id, name, phone, age, sex, village, occupation, latitude, longitude, notes, person_key)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (worker["id"], p["name"], p["phone"], p["age"], p["sex"], p["village"], p["occupation"],
             p["latitude"], p["longitude"], p["notes"], key),
        )
        return _jsonable(cur.fetchone())


def update_patient(worker: dict[str, Any], patient_id: str, data: dict[str, Any]) -> dict[str, Any]:
    _get_patient_row(str(worker["id"]), patient_id)
    p = _clean_patient(data)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE asha_patients SET name=%s, phone=%s, age=%s, sex=%s, village=%s, occupation=%s,
                   latitude=COALESCE(%s, latitude), longitude=COALESCE(%s, longitude), notes=%s, updated_at=now()
               WHERE id=%s AND worker_id=%s RETURNING *""",
            (p["name"], p["phone"], p["age"], p["sex"], p["village"], p["occupation"], p["latitude"], p["longitude"],
             p["notes"], patient_id, worker["id"]),
        )
        return _jsonable(cur.fetchone())


def _get_patient_row(worker_id: str, patient_id: str) -> dict[str, Any]:
    if not _is_uuid(patient_id):
        raise AshaError(404, "not_found", "Patient not found")
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM asha_patients WHERE id = %s AND worker_id = %s", (patient_id, worker_id))
        row = cur.fetchone()
    if not row:
        raise AshaError(404, "not_found", "Patient not found")
    return row


def list_patients(worker_id: str, q: str | None = None, severity: str | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT p.*, COALESCE(st.n, 0) AS screening_count, st.last_at, st.last_severity, st.last_grade,
               st.last_screening_id, st.worst_severity,
               (SELECT r.status FROM eye_referrals r JOIN eye_screenings s ON s.id = r.screening_id
                WHERE s.patient_id = p.id ORDER BY r.created_at DESC LIMIT 1) AS referral_status
        FROM asha_patients p
        LEFT JOIN LATERAL (
            SELECT count(*) AS n,
                   max(s.created_at) AS last_at,
                   (array_agg(s.severity ORDER BY s.created_at DESC))[1] AS last_severity,
                   (array_agg(s.grade ORDER BY s.created_at DESC))[1] AS last_grade,
                   (array_agg(s.id ORDER BY s.created_at DESC))[1] AS last_screening_id,
                   (array_agg(s.severity ORDER BY array_position(ARRAY['high','moderate','low','none','retake'], s.severity)))[1] AS worst_severity
            FROM eye_screenings s WHERE s.patient_id = p.id
        ) st ON TRUE
        WHERE p.worker_id = %s"""
    params: list[Any] = [worker_id]
    if q:
        sql += " AND (p.name ILIKE %s OR p.village ILIKE %s OR p.phone ILIKE %s)"
        params += [f"%{q}%"] * 3
    if severity:
        sql += " AND st.last_severity = %s"
        params.append(severity)
    sql += """ ORDER BY array_position(ARRAY['high','moderate','low','none','retake'], st.last_severity) NULLS LAST,
                       COALESCE(st.last_at, p.created_at) DESC LIMIT 300"""
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return _jsonable(cur.fetchall())


@lru_cache(maxsize=512)
def _thumb(path: str | None, size: int = 720) -> str | None:
    """JPEG data URI of a stored photo, shrunk for list views. Files are write-once, so caching by path is safe."""
    full = BACKEND_ROOT / path if path else None
    if not full or not full.exists():
        return None
    try:
        img = ImageOps.contain(Image.open(full).convert("RGB"), (size, size))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        logger.warning("Could not make thumbnail for %s", path, exc_info=True)
        return None


def get_patient(worker_id: str, patient_id: str) -> dict[str, Any]:
    p = _get_patient_row(worker_id, patient_id)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT s.id, s.eye, s.created_at, s.severity, s.grade, s.encroachment_mm, s.pterygium_probability,
                      s.recommendation, s.image_path, s.overlay_path,
                      (SELECT r.status FROM eye_referrals r WHERE r.screening_id = s.id ORDER BY r.created_at DESC LIMIT 1) AS referral_status,
                      (SELECT d.name FROM eye_referrals r JOIN doctors d ON d.id = r.doctor_id
                       WHERE r.screening_id = s.id ORDER BY r.created_at DESC LIMIT 1) AS referred_to
               FROM eye_screenings s WHERE s.patient_id = %s ORDER BY s.created_at DESC""",
            (patient_id,),
        )
        screenings = cur.fetchall()
    for s in screenings:  # small photos for the growth timeline; full images stay on the report page
        s["thumb"] = _thumb(s.pop("image_path", None))
        s["overlay_thumb"] = _thumb(s.pop("overlay_path", None))
    out = _jsonable(p)
    out["screenings"] = _jsonable(screenings)
    latest: dict[str, Any] = {}
    for s in out["screenings"]:
        if s["severity"] != "retake":
            latest.setdefault(s["eye"], s)
    out["latest_by_eye"] = latest
    return out


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def risk_model() -> dict[str, Any] | None:
    path = MODELS_DIR / "pterygium_risk_model.json"
    return json.loads(path.read_text()) if path.exists() else None


@lru_cache(maxsize=1)
def image_models() -> dict[str, Any] | None:
    meta_path = MODELS_DIR / "pterygium_image_models.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text())
    try:
        import onnxruntime as ort
    except ImportError:
        logger.warning("onnxruntime not installed; image analysis disabled")
        return None
    out: dict[str, Any] = {"meta": meta}
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    for key in ("classifier", "segmenter"):
        info = meta.get(key)
        if info and (MODELS_DIR / info["file"]).exists():
            out[key] = ort.InferenceSession(str(MODELS_DIR / info["file"]), opts, providers=["CPUExecutionProvider"])
    return out if ("classifier" in out or "segmenter" in out) else None


def models_status() -> dict[str, Any]:
    im = image_models()
    rm = risk_model()
    meta = im["meta"] if im else {}
    return {
        "risk_model": bool(rm),
        "classifier": bool(im and "classifier" in im),
        "segmenter": bool(im and "segmenter" in im),
        "risk_metrics": (rm or {}).get("metrics"),
        "classifier_metrics": (meta.get("classifier") or {}).get("metrics"),
        "segmenter_metrics": (meta.get("segmenter") or {}).get("metrics"),
        "domain_note": meta.get("domain_note"),
    }


def _to_input(img: Image.Image, w: int, h: int, mean: list[float], std: list[float]) -> np.ndarray:
    arr = np.asarray(img.resize((w, h), Image.BILINEAR), dtype=np.float32) / 255.0
    arr = (arr - np.array(mean, dtype=np.float32)) / np.array(std, dtype=np.float32)
    return arr.transpose(2, 0, 1)[None].astype(np.float32)


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


# ---------------------------------------------------------------------------
# Data quality
# ---------------------------------------------------------------------------


def _laplacian_var(gray: np.ndarray) -> float:
    g = gray.astype(np.float32)
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(lap.var())


def image_quality(img: Image.Image, blur_fail_below: float = 12.0) -> dict[str, Any]:
    w, h = img.size
    small = ImageOps.contain(img, (640, 640))
    gray = np.asarray(small.convert("L"))
    brightness = float(gray.mean())
    contrast = float(gray.std())
    sharpness = _laplacian_var(gray)
    issues: list[dict[str, str]] = []
    if min(w, h) < 300:
        issues.append({"check": "resolution", "level": "fail", "message": f"Photo is too small ({w}x{h}). Move closer or use the rear camera."})
    if brightness < 45:
        issues.append({"check": "exposure", "level": "fail", "message": "Photo is too dark. Take it in daylight or switch on the torch."})
    elif brightness > 225:
        issues.append({"check": "exposure", "level": "fail", "message": "Photo is over-exposed. Avoid direct flash or sunlight on the eye."})
    if contrast < 18:
        issues.append({"check": "contrast", "level": "warn", "message": "Low contrast. Make sure the eye fills most of the frame."})
    if sharpness < blur_fail_below:
        issues.append({"check": "blur", "level": "fail", "message": "Photo is blurred. Hold the phone steady and tap to focus on the eye."})
    elif sharpness < 30:
        issues.append({"check": "blur", "level": "warn", "message": "Photo is slightly blurred; results may be less reliable."})
    return {
        "width": w, "height": h,
        "brightness": round(brightness, 1), "contrast": round(contrast, 1), "sharpness": round(sharpness, 1),
        "issues": issues,
    }


QUESTION_RANGES = {
    "age": (5, 110), "outdoor_years": (0, 80), "outdoor_hours_day": (0, 16),
    "height_cm": (100, 210), "weight_kg": (25, 200),
}


def answers_quality(answers: dict[str, Any]) -> list[dict[str, str]]:
    issues = []
    for key, (lo, hi) in QUESTION_RANGES.items():
        v = answers.get(key)
        if v in (None, ""):
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            issues.append({"check": key, "level": "warn", "message": f"'{key}' is not a number; ignored."})
            answers[key] = None
            continue
        if not lo <= f <= hi:
            issues.append({"check": key, "level": "warn", "message": f"'{key}' = {v} looks wrong (expected {lo}-{hi}); ignored."})
            answers[key] = None
    if answers.get("outdoor_years") not in (None, "") and answers.get("age") not in (None, ""):
        if float(answers["outdoor_years"]) > float(answers["age"]):
            issues.append({"check": "outdoor_years", "level": "warn", "message": "Years outdoors is more than age; ignored."})
            answers["outdoor_years"] = None
    return issues


# ---------------------------------------------------------------------------
# Image analysis
# ---------------------------------------------------------------------------


def analyze_image(img: Image.Image) -> dict[str, Any]:
    models = image_models()
    if not models:
        return {"available": False}
    meta = models["meta"]
    mean, std = meta["mean"], meta["std"]
    out: dict[str, Any] = {"available": True}

    if "classifier" in models:
        cw, ch = meta["classifier"]["input"]
        x = _to_input(img, cw, ch, mean, std)
        sess = models["classifier"]
        logits = sess.run(None, {"image": x})[0][0]
        probs = _softmax(logits)
        classes = meta["classifier"]["classes"]
        pi = classes.index("pterygium")
        out["probabilities"] = {c: round(float(p), 4) for c, p in zip(classes, probs)}
        out["raw_pterygium_score"] = float(probs[pi])
        out["raw_logits"] = [float(v) for v in logits]
        out["energy"] = float(-np.logaddexp.reduce(logits))  # lower = more like the training photos
        out["pterygium_probability"] = calibrate(float(probs[pi]), meta["classifier"].get("calibration"))
        out["threshold"] = float(meta["classifier"].get("metrics", {}).get("chosen_threshold", 0.5))
        out["heatmap"] = _occlusion_map(sess, x, pi, float(probs[pi]))

    if "segmenter" in models:
        sw, sh = meta["segmenter"]["input"]
        probs = models["segmenter"].run(None, {"image": _to_input(img, sw, sh, mean, std)})[0][0]
        labels = probs.argmax(0).astype(np.uint8)
        out["labels"] = labels
        out["grading"] = grade_from_label_map(labels)
    return out


PREVIEW_MAX_SIDE = 640


def _box(mask: np.ndarray) -> list[float] | None:
    """Bounding box [x0, y0, x1, y1] of a mask, as fractions of the frame."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    h, w = mask.shape
    return [round(xs.min() / w, 4), round(ys.min() / h, 4), round((xs.max() + 1) / w, 4), round((ys.max() + 1) / h, 4)]


def preview_frame(image_bytes: bytes) -> dict[str, Any]:
    """Fast check of one live camera frame, run while the ASHA worker aims the camera.

    Same quality checks and models as a full screening, minus the occlusion heatmap
    (49 extra classifier passes), so a frame takes well under a second on CPU.
    Nothing is stored.
    """
    if not image_bytes:
        raise AshaError(422, "validation_error", "A camera frame is required")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise AshaError(413, "too_large", "Frame is larger than 12 MB")
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:
        raise AshaError(422, "bad_image", "Could not read the camera frame") from exc

    quality = image_quality(img)  # resolution is judged on the frame as sent
    img = ImageOps.contain(img, (PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    out: dict[str, Any] = {"available": False, "cornea_found": None, "pterygium_probability": None,
                           "suspected": None, "grade": None, "encroachment_mm": None,
                           "cornea_box": None, "pterygium_box": None}
    models = image_models()
    if models:
        meta = models["meta"]
        mean, std = meta["mean"], meta["std"]
        out["available"] = True
        if "classifier" in models:
            cw, ch = meta["classifier"]["input"]
            probs = _softmax(models["classifier"].run(None, {"image": _to_input(img, cw, ch, mean, std)})[0][0])
            classes = meta["classifier"]["classes"]
            p = calibrate(float(probs[classes.index("pterygium")]), meta["classifier"].get("calibration"))
            thr = float(meta["classifier"].get("metrics", {}).get("chosen_threshold", 0.5))
            out.update(pterygium_probability=round(p, 4), threshold=thr, suspected=p >= thr,
                       top_class=classes[int(np.argmax(probs))])
        if "segmenter" in models:
            sw, sh = meta["segmenter"]["input"]
            labels = models["segmenter"].run(None, {"image": _to_input(img, sw, sh, mean, std)})[0][0].argmax(0)
            g = grade_from_label_map(labels.astype(np.uint8))
            out["cornea_found"] = g["cornea_found"]
            out["cornea_box"] = _box((labels == 1) | (labels == 3))
            if g["pterygium_found"]:
                out["pterygium_box"] = _box(labels == 2)
                out["grade"], out["encroachment_mm"] = g["grade"], g["encroachment_mm"]
                if out["suspected"] is False and out["pterygium_probability"] is not None:
                    out["suspected"] = out["pterygium_probability"] >= 0.5 * out.get("threshold", 0.5)
            if not g["cornea_found"]:
                quality["issues"].append({"check": "eye_found", "level": "fail",
                                          "message": "Eye not found. Fill the frame with one open eye, looking straight ahead."})
    fails = [i for i in quality["issues"] if i["level"] == "fail"]
    out["quality"] = {"status": "fail" if fails else "warn" if quality["issues"] else "ok",
                      "issues": quality["issues"], "brightness": quality["brightness"], "sharpness": quality["sharpness"]}
    out["ready"] = not fails
    return out


def calibrate(raw: float, cal: dict[str, Any] | None) -> float:
    """Platt-scaled probability (see ml/calibrate_threshold.py); raw score if not calibrated."""
    if not cal:
        return raw
    r = min(max(raw, 1e-6), 1 - 1e-6)
    return float(1 / (1 + math.exp(-(cal["a"] * math.log(r / (1 - r)) + cal["b"]))))


def _occlusion_map(sess, x: np.ndarray, cls: int, base: float, grid: int = 7) -> np.ndarray:
    """How much P(pterygium) drops when each patch is hidden (model-agnostic saliency)."""
    _, _, h, w = x.shape
    ph, pw = h // grid, w // grid
    heat = np.zeros((grid, grid), dtype=np.float32)
    for i in range(grid):
        for j in range(grid):
            xo = x.copy()
            y0, x0 = max(0, i * ph - ph // 2), max(0, j * pw - pw // 2)
            xo[:, :, y0:y0 + ph * 2, x0:x0 + pw * 2] = 0.0
            p = float(_softmax(sess.run(None, {"image": xo})[0][0])[cls])
            heat[i, j] = max(0.0, base - p)
    if heat.max() > 0:
        heat /= heat.max()
    return heat


def _overlay_images(img: Image.Image, analysis: dict[str, Any]) -> tuple[Image.Image | None, Image.Image | None]:
    view = ImageOps.contain(img, (900, 900)).convert("RGB")
    seg_img = heat_img = None
    labels = analysis.get("labels")
    if labels is not None:
        lab = np.asarray(Image.fromarray(labels).resize(view.size, Image.NEAREST))
        base = np.asarray(view).astype(np.float32)
        tint = base.copy()
        tint[lab == 2] = tint[lab == 2] * 0.45 + np.array([235, 40, 40]) * 0.55
        tint[lab == 3] = tint[lab == 3] * 0.6 + np.array([40, 120, 235]) * 0.4
        seg_img = Image.fromarray(tint.clip(0, 255).astype(np.uint8))
        d = ImageDraw.Draw(seg_img)
        g = analysis.get("grading") or {}
        sx, sy = view.size[0] / labels.shape[1], view.size[1] / labels.shape[0]
        if g.get("cornea_found") and g.get("r_cornea_px"):
            cx, cy = g["center_xy"][0] * sx, g["center_xy"][1] * sy
            rc, rp = g["r_cornea_px"] * sx, g["r_pupil_px"] * sx
            d.ellipse([cx - rc, cy - rc, cx + rc, cy + rc], outline=(60, 220, 120), width=3)
            d.ellipse([cx - rp, cy - rp, cx + rp, cy + rp], outline=(80, 160, 255), width=2)
            if g.get("apex_xy"):
                ax, ay = g["apex_xy"][0] * sx, g["apex_xy"][1] * sy
                d.line([cx, cy, ax, ay], fill=(255, 230, 0), width=2)
                d.ellipse([ax - 6, ay - 6, ax + 6, ay + 6], fill=(255, 230, 0))
    heat = analysis.get("heatmap")
    if heat is not None:
        hm = np.asarray(Image.fromarray((heat * 255).astype(np.uint8)).resize(view.size, Image.BICUBIC), dtype=np.float32) / 255.0
        color = np.stack([np.clip(1.5 - abs(4 * hm - 3), 0, 1), np.clip(1.5 - abs(4 * hm - 2), 0, 1), np.clip(1.5 - abs(4 * hm - 1), 0, 1)], -1)
        alpha = (0.15 + 0.5 * hm)[..., None]
        blend = np.asarray(view, dtype=np.float32) / 255.0 * (1 - alpha) + color * alpha
        heat_img = Image.fromarray((blend * 255).clip(0, 255).astype(np.uint8))
    return seg_img, heat_img


def marker_layers(analysis: dict[str, Any]) -> tuple[dict[str, Any], Image.Image | None, Image.Image | None]:
    """Geometry for interactive markers (fractions of image width/height) plus two
    transparent PNG layers: the detected growth and the model-attention heatmap.

    The segmenter sees the whole photo resized, so label-map fractions map straight
    back onto the original photo."""
    markers: dict[str, Any] = {}
    lesion_png = heat_png = None
    labels = analysis.get("labels")
    g = analysis.get("grading") or {}
    if labels is not None:
        h, w = labels.shape
        if g.get("cornea_found") and g.get("center_xy"):
            cx, cy = g["center_xy"]
            markers["cornea"] = {"cx": cx / w, "cy": cy / h, "rx": g["r_cornea_px"] / w, "ry": g["r_cornea_px"] / h}
            markers["pupil"] = {"cx": cx / w, "cy": cy / h, "rx": g["r_pupil_px"] / w, "ry": g["r_pupil_px"] / h}
        if g.get("apex_xy"):
            ax, ay = g["apex_xy"]
            markers["apex"] = {"x": ax / w, "y": ay / h}
            markers["measurement"] = {"mm": g.get("encroachment_mm"), "fraction_to_pupil": g.get("fraction_to_pupil"),
                                      "grade": g.get("grade"), "side": g.get("side")}
        lesion = labels == 2
        if lesion.sum() >= 30:
            ys, xs = np.nonzero(lesion)
            markers["lesion_box"] = {"x0": xs.min() / w, "y0": ys.min() / h, "x1": (xs.max() + 1) / w, "y1": (ys.max() + 1) / h}
            rgba = np.zeros((h, w, 4), dtype=np.uint8)
            rgba[lesion] = (235, 45, 45, 120)
            # Draw a solid edge so the outline reads clearly on top of the photo.
            edge = lesion & ~(np.roll(lesion, 1, 0) & np.roll(lesion, -1, 0) & np.roll(lesion, 1, 1) & np.roll(lesion, -1, 1))
            rgba[edge] = (255, 40, 40, 255)
            lesion_png = Image.fromarray(rgba, "RGBA")
    heat = analysis.get("heatmap")
    if heat is not None:
        hm = np.asarray(Image.fromarray((heat * 255).astype(np.uint8)).resize((224, 224), Image.BICUBIC), dtype=np.float32) / 255.0
        rgba = np.zeros((224, 224, 4), dtype=np.uint8)
        rgba[..., 0] = 255
        rgba[..., 1] = (200 * (1 - hm)).astype(np.uint8)
        rgba[..., 3] = (np.clip(hm - 0.15, 0, 1) * 200).astype(np.uint8)
        heat_png = Image.fromarray(rgba, "RGBA")
    return markers, lesion_png, heat_png


def _save_png(img: Image.Image, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG", optimize=True)
    return str(path.relative_to(BACKEND_ROOT))


# ---------------------------------------------------------------------------
# Plain-language guidance (what is going on / what is needed)
# ---------------------------------------------------------------------------


def _fmt_date(d: datetime) -> str:
    return d.strftime("%d %b %Y")


def build_guidance(s: dict[str, Any]) -> dict[str, Any]:
    """What the result means and what the ASHA worker should do next, in plain language."""
    sev = s["severity"]
    grade = s.get("grade") or 0
    mm = s.get("encroachment_mm")
    eye = s.get("eye") if s.get("eye") in ("left", "right") else "the"
    answers = s.get("answers") or {}
    prog = s.get("progression") or {}
    created = datetime.fromisoformat(str(s["created_at"]).replace("Z", "+00:00"))
    referred = bool(s.get("referrals"))
    refer_to = (s.get("referrals") or [{}])[-1].get("doctor_name") or ((s.get("nearby_doctors") or [{}])[0].get("name"))

    sun_advice = "Wear a wide-brim hat or cap and sunglasses (UV-protective) whenever outdoors, especially 10 am-4 pm and near water or sand."
    warning = [
        "Vision becomes blurred or doubled",
        "The growth gets bigger, redder or starts covering the black part of the eye",
        "Pain, discharge or a sudden very red eye",
    ]

    if sev == "retake":
        return {
            "tone": "neutral",
            "headline": "The photo could not be assessed",
            "happening": ["The AI could not see the eye clearly enough to judge it (see photo quality below)."],
            "needed": [
                {"action": "Retake the photo in daylight, eye wide open, filling the frame", "who": "ASHA", "when": "Now"},
            ],
            "follow_up": None,
            "warning_signs": [],
            "counselling": [],
        }

    if sev == "none":
        months = 6 if (s.get("risk_result") or {}).get("band") == "high" else 12
        return {
            "tone": "good",
            "headline": f"No pterygium seen in the {eye} eye",
            "happening": [
                "The surface of the eye looks clear: no growth from the white of the eye onto the cornea was found.",
                *(["This person's sun exposure and other answers put them at high risk, so check again sooner."]
                  if months == 6 else []),
            ],
            "needed": [
                {"action": "Explain sun protection to prevent pterygium", "who": "ASHA", "when": "Today"},
                {"action": f"Screen again at the next camp", "who": "ASHA", "when": f"In {months} months"},
            ],
            "follow_up": _fmt_date(created + timedelta(days=30 * months)),
            "warning_signs": warning[:2],
            "counselling": [sun_advice, "Rinse eyes with clean water after dusty or windy work."],
        }

    size = f"about {mm:.1f} mm onto the cornea" if mm else "onto the edge of the cornea"
    happening = [
        f"A pterygium (a fleshy growth from the white of the eye) is likely in the {eye} eye.",
        f"It has grown {size}" + (f", {round((s.get('image_result', {}).get('grading') or {}).get('fraction_to_pupil', 0) * 100)}% of the way to the pupil." if (s.get("image_result", {}).get("grading") or {}).get("fraction_to_pupil") is not None else "."),
        {1: "It is still at an early stage (grade 1) and is not affecting sight yet.",
         2: "It is past halfway to the pupil (grade 2). It can start to bend the cornea and blur vision.",
         3: "It has reached the pupil (grade 3) and can block vision. Surgery is usually needed."}.get(grade, ""),
    ]
    if prog.get("level") in ("moderate", "high"):
        happening.append(f"Chance of it growing further is {prog['level']} ({prog.get('score')}/100), mainly due to: "
                         + ", ".join(p["factor"].lower() for p in prog.get("points", [])[:3]) + ".")
    growth = prog.get("growth")
    if growth and growth.get("change_mm") is not None:
        happening.append(f"Since the last screening ({growth['days']} days ago) it changed by {growth['change_mm']:+.1f} mm.")
    happening = [h for h in happening if h]

    if sev == "high":
        needed = [
            {"action": f"Report sent to {refer_to}" if referred else f"Send the report to {refer_to or 'the nearest eye doctor'}",
             "who": "ASHA" if not referred else "Done automatically", "when": "Today", "done": referred},
            {"action": "Help the person book an eye-doctor visit and arrange travel", "who": "ASHA", "when": "Within 2 weeks"},
            {"action": "Ophthalmologist examination; surgery is likely to be discussed", "who": "Eye doctor", "when": "Within 2 weeks"},
            {"action": "Lubricating eye drops for irritation (no steroid drops without a doctor)", "who": "Patient", "when": "Until seen"},
            {"action": "Visit again to confirm the appointment happened", "who": "ASHA", "when": "In 2 weeks"},
        ]
        follow = created + timedelta(days=14)
        tone = "urgent"
        headline = f"Urgent: pterygium needing an eye doctor ({eye} eye)"
    elif sev == "moderate":
        needed = [
            {"action": f"Report sent to {refer_to}" if referred else f"Send the report to {refer_to or 'the nearest eye doctor'} (button below)",
             "who": "ASHA", "when": "This week", "done": referred},
            {"action": "Routine eye-doctor check to decide on treatment", "who": "Eye doctor", "when": "Within 1-3 months"},
            {"action": "Daily sun protection to slow the growth", "who": "Patient", "when": "From today"},
            {"action": "Lubricating eye drops if gritty or red", "who": "Patient", "when": "As needed"},
            {"action": "Re-screen to measure growth", "who": "ASHA", "when": "In 3 months"},
        ]
        follow = created + timedelta(days=90)
        tone = "warning"
        headline = f"Pterygium found: refer for an eye check ({eye} eye)"
    else:
        needed = [
            {"action": "Explain what pterygium is and that it is not cancer", "who": "ASHA", "when": "Today"},
            {"action": "Daily sun protection to stop it growing", "who": "Patient", "when": "From today"},
            {"action": "Lubricating eye drops if gritty or red", "who": "Patient", "when": "As needed"},
            {"action": "Re-screen the same eye to check for growth", "who": "ASHA", "when": "In 6 months"},
        ]
        follow = created + timedelta(days=180)
        tone = "info"
        headline = f"Early pterygium: monitor ({eye} eye)"

    counselling = [
        "Pterygium is caused mainly by years of sunlight (UV), wind and dust on the eye. It is not infectious and not cancer.",
        sun_advice,
    ]
    if _flag(answers.get("smoker")) == 1.0:
        counselling.append("Smoke and dust irritate the eye; avoiding them helps.")
    return {
        "tone": tone,
        "headline": headline,
        "happening": happening,
        "needed": needed,
        "follow_up": _fmt_date(follow),
        "warning_signs": warning,
        "counselling": counselling,
    }


def build_pipeline(s: dict[str, Any]) -> list[dict[str, Any]]:
    """The AI pipeline steps and their outcome, for the result page."""
    q = s.get("quality") or {}
    ir = s.get("image_result") or {}
    g = ir.get("grading") or {}
    risk = s.get("risk_result") or {}
    steps: list[dict[str, Any]] = []
    fails = [i for i in q.get("issues", []) if i["level"] == "fail"]
    warns = [i for i in q.get("issues", []) if i["level"] == "warn"]
    steps.append({"key": "quality", "label": "Photo quality check",
                  "status": "fail" if fails else "warn" if warns else "ok",
                  "detail": fails[0]["message"] if fails else warns[0]["message"] if warns else
                  f"Sharp and well lit ({q.get('width')}x{q.get('height')} px)"})
    if not ir.get("available"):
        steps.append({"key": "image", "label": "Image AI", "status": "skip", "detail": "Image models not installed - ASHA visual grade used"})
    else:
        if ir.get("grading") is not None:
            steps.append({"key": "eye", "label": "Find the eye (cornea and pupil)",
                          "status": "ok" if g.get("cornea_found") else "fail",
                          "detail": "Cornea and pupil located" if g.get("cornea_found") else "Could not find the cornea"})
        else:
            steps.append({"key": "eye", "label": "Find the eye (cornea and pupil)", "status": "skip",
                          "detail": "Measurement model not installed"})
        p = ir.get("pterygium_probability")
        if p is not None:
            steps.append({"key": "detect", "label": "Pterygium detection",
                          "status": "found" if ir.get("suspected") else "ok",
                          "detail": f"{p * 100:.0f}% likelihood (flag at {ir.get('threshold', 0.5) * 100:.0f}%)"
                          + (" - looks like pinguecula" if (ir.get("probabilities") or {}).get("pinguecula", 0) > 0.5 else "")})
        if ir.get("suspected"):
            steps.append({"key": "measure", "label": "Measure the growth",
                          "status": "ok" if g.get("pterygium_found") else "warn",
                          "detail": f"Grade {s.get('grade')}, ~{s.get('encroachment_mm')} mm onto the cornea" if g.get("pterygium_found")
                          else (f"Outline not measured; grade {s.get('grade')} from ASHA's visual check" if ir.get("asha_grade")
                                else "Outline not measured; ask ASHA to pick the matching grade picture")})
    if risk.get("available"):
        steps.append({"key": "risk", "label": "Risk questionnaire", "status": "ok",
                      "detail": f"{risk['band'].capitalize()} risk ({risk['relative_risk']}x average)"})
    steps.append({"key": "severity", "label": "Severity decision",
                  "status": {"high": "urgent", "moderate": "found", "low": "found"}.get(s["severity"], "ok" if s["severity"] == "none" else "fail"),
                  "detail": s["severity"].upper()})
    refs = s.get("referrals") or []
    if s["severity"] == "high":
        steps.append({"key": "referral", "label": "Referral to eye doctor", "status": "ok" if refs else "warn",
                      "detail": f"Sent to {refs[-1]['doctor_name']} ({refs[-1].get('distance_km')} km)" if refs else "Not sent - use 'Send report'"})
    elif s["severity"] == "moderate":
        steps.append({"key": "referral", "label": "Referral to eye doctor", "status": "ok" if refs else "pending",
                      "detail": f"Sent to {refs[-1]['doctor_name']}" if refs else "Recommended - send when ready"})
    return steps


# ---------------------------------------------------------------------------
# Risk model (questionnaire)
# ---------------------------------------------------------------------------


def _flag(v: Any) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    return 1.0 if str(v).strip().lower() in {"1", "yes", "true", "y"} else 0.0


def _num(v: Any) -> float | None:
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def score_risk(answers: dict[str, Any]) -> dict[str, Any]:
    model = risk_model()
    if not model:
        return {"available": False}
    region = (answers.get("region_type") or "").lower()
    bmi = None
    h, w = _num(answers.get("height_cm")), _num(answers.get("weight_kg"))
    if h and w:
        bmi = w / (h / 100) ** 2
    literate = _flag(answers.get("can_read_write"))
    age = _num(answers.get("age"))
    values = {
        "age_years": None if age is None else min(max(age, 40.0), 80.0),
        "male": None if not answers.get("sex") else (1.0 if str(answers["sex"]).lower().startswith("m") else 0.0),
        "coastal": None if not region else float(region == "coastal"),
        "hilly": None if not region else float(region == "hilly"),
        "illiterate": None if literate is None else 1.0 - literate,
        "outdoor_work": _flag(answers.get("outdoor_work")),
        "outdoor_years": _num(answers.get("outdoor_years")),
        "outdoor_hours_day": _num(answers.get("outdoor_hours_day")),
        "bmi_25_plus": None if bmi is None else float(bmi >= 25),
        "smoker": _flag(answers.get("smoker")),
        "kitchen_smoke": _flag(answers.get("kitchen_smoke")),
        "gritty_eyes": _flag(answers.get("gritty_eyes")),
        "blurred_vision": _flag(answers.get("blurred_vision")),
    }
    logit = model["intercept"]
    contributions, imputed = [], []
    for f in model["features"]:
        v = values.get(f["name"])
        if v is None:
            v = f["default"]
            imputed.append(f["label"])
        c = f["coef"] * (v - f["mean"]) / f["scale"]
        logit += c
        contributions.append({"feature": f["name"], "label": f["label"], "value": v, "contribution": round(c, 4)})
    p = 1 / (1 + math.exp(-logit))
    bands = model["risk_bands"]
    band = "high" if p >= bands["high"] else "moderate" if p >= bands["moderate"] else "low"
    contributions.sort(key=lambda c: -abs(c["contribution"]))
    notes = []
    if age is not None and age < 40:
        notes.append("Risk model was trained on adults aged 40+; age treated as 40.")
    return {
        "available": True,
        "probability": round(p, 4),
        "baseline": model["baseline_prevalence"],
        "relative_risk": round(p / model["baseline_prevalence"], 2),
        "band": band,
        "bmi": None if bmi is None else round(bmi, 1),
        "contributions": contributions,
        "imputed": imputed,
        "notes": notes,
        "model_auc": model["metrics"]["logistic_regression_cv"]["auc"],
    }


# ---------------------------------------------------------------------------
# Progression + severity
# ---------------------------------------------------------------------------


def progression_score(answers: dict[str, Any], grade: int, risk: dict[str, Any], previous: dict[str, Any] | None,
                      encroachment_mm: float | None) -> dict[str, Any]:
    """Points score from published progression factors. Heuristic, not a validated model."""
    pts: list[dict[str, Any]] = []

    def add(label: str, points: int) -> None:
        pts.append({"factor": label, "points": points})

    if grade >= 1:
        add(f"Current extent grade {grade}", {1: 10, 2: 25, 3: 35}[min(grade, 3)])
    look = (answers.get("lesion_appearance") or "").lower()
    if look == "fleshy":
        add("Thick, red, fleshy growth (active lesion)", 20)
    elif look == "moderate":
        add("Partly visible vessels (moderately active)", 10)
    age = _num(answers.get("age"))
    if age is not None and age < 50 and grade >= 1:
        add("Younger than 50 (lesions tend to be more active)", 10)
    hours = _num(answers.get("outdoor_hours_day"))
    if hours is not None and hours >= 5:
        add("5+ hours a day in the sun", 10)
    if (answers.get("region_type") or "").lower() == "coastal":
        add("Coastal area (sea glare, high UV)", 5)
    if _flag(answers.get("uses_sun_protection")) == 0.0:
        add("No hat / sunglasses outdoors", 10)
    if risk.get("available") and risk["relative_risk"] >= 1.5:
        add(f"Risk profile {risk['relative_risk']}x the population average", 10)
    growth = None
    if previous and previous.get("encroachment_mm") is not None and encroachment_mm is not None:
        days = max(1.0, (datetime.now(timezone.utc) - previous["created_at"]).total_seconds() / 86400)
        delta = encroachment_mm - float(previous["encroachment_mm"])
        growth = {"previous_mm": previous["encroachment_mm"], "change_mm": round(delta, 2), "days": int(days),
                  "mm_per_year": round(delta / days * 365, 2), "previous_screening_id": str(previous["id"])}
        if delta >= 0.5:
            add(f"Grew {delta:.1f} mm since last screening", 20)
    score = min(100, sum(p["points"] for p in pts))
    level = "high" if score >= 60 else "moderate" if score >= 35 else "low"
    return {"score": score, "level": level, "points": pts, "growth": growth,
            "note": "Heuristic from published progression risk factors; not a validated prediction model."}


def decide_severity(*, quality_fail: bool, suspected: bool, grade: int, mm: float | None, answers: dict[str, Any],
                    progression: dict[str, Any], risk: dict[str, Any]) -> tuple[str, str, list[str]]:
    reasons: list[str] = []
    if quality_fail:
        return "retake", "Photo quality is too low to assess. Retake the photo following the tips shown.", ["Image failed quality checks"]
    blurred = _flag(answers.get("blurred_vision")) == 1.0
    if not suspected:
        if risk.get("band") == "high":
            return ("none", "No pterygium seen. High UV-exposure risk profile: re-screen in 6 months and advise a wide-brim hat and sunglasses outdoors.",
                    ["No lesion detected", "High risk profile from questionnaire"])
        return "none", "No pterygium seen. Re-screen at the next annual camp; advise sun protection.", ["No lesion detected"]

    mm = mm or 0.0
    growth = (progression.get("growth") or {}).get("change_mm") or 0
    if grade >= 3:
        reasons.append("Growth reaches the pupil (grade 3) - can block vision")
    if mm >= 3.5:
        reasons.append(f"About {mm:.1f} mm onto the cornea (>= 3.5 mm)")
    if mm >= REFERABLE_MM and blurred:
        reasons.append(f"Referable size ({mm:.1f} mm > {REFERABLE_MM} mm) with blurred vision")
    if mm >= REFERABLE_MM and growth >= 0.5:
        reasons.append(f"Referable size and grew {growth:.1f} mm since last visit")
    if reasons:
        return "high", "URGENT: report sent to the nearest eye doctor. Help the person get an appointment within 2 weeks.", reasons

    if grade >= 2:
        reasons.append("Growth is past halfway to the pupil (grade 2)")
    if mm >= REFERABLE_MM:
        reasons.append(f"Referable size: about {mm:.1f} mm onto the cornea (> {REFERABLE_MM} mm, SEED definition)")
    if progression.get("level") == "high":
        reasons.append("High likelihood of progression")
    if reasons:
        return "moderate", "Refer to an eye doctor within 1-3 months (use 'Send to eye doctor'). Advise sunglasses and a hat; lubricating drops for irritation.", reasons

    return ("low", "Early pterygium. No referral needed now: advise sunglasses/hat, re-screen in 6 months to check for growth.",
            ["Early growth, outer half of the cornea only"])


# ---------------------------------------------------------------------------
# Location + doctors
# ---------------------------------------------------------------------------


def _geocode(place: str) -> tuple[float | None, float | None]:
    try:
        from app.services.outbreak_service import geocode_place

        hit = geocode_place(place)
        if hit:
            return float(hit["latitude"]), float(hit["longitude"])
    except Exception as exc:  # network / cache table issues must not block screening
        logger.warning("Geocoding %r failed: %s", place, exc)
    return None, None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_eye_doctors(lat: float | None, lon: float | None, limit: int = 3) -> list[dict[str, Any]]:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT d.id, d.name, d.city, d.clinic_name, d.address, d.latitude, d.longitude,
                      d.contact_phone, COALESCE(d.contact_email, ua.email) AS email, d.is_available
               FROM doctors d
               LEFT JOIN user_accounts ua ON ua.id::text = d.auth_user_id
               WHERE d.active AND d.specialty ILIKE '%%ophthalm%%' AND d.latitude IS NOT NULL"""
        )
        docs = cur.fetchall()
    for d in docs:
        d["distance_km"] = round(haversine_km(lat, lon, d["latitude"], d["longitude"]), 1) if lat is not None and lon is not None else None
    docs.sort(key=lambda d: (d["distance_km"] is None, d["distance_km"] or 0))
    return [_jsonable(d) for d in docs[:limit]]


# ---------------------------------------------------------------------------
# Screening
# ---------------------------------------------------------------------------


def _person_key(phone: str | None, name: str, village: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) >= 10:
        return f"ph:{digits[-10:]}"
    return "nv:" + re.sub(r"\s+", " ", f"{name} {village or ''}".strip().lower())


def _save_jpeg(img: Image.Image, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, "JPEG", quality=88)
    return str(path.relative_to(BACKEND_ROOT))


def _explanations(analysis: dict[str, Any], grading: dict[str, Any], risk: dict[str, Any], severity_reasons: list[str],
                  asha_grade: int | None, model_grade: int | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    p = analysis.get("pterygium_probability")
    if p is not None:
        items.append({"source": "image model", "factor": "Photo looks like pterygium",
                      "detail": f"{p * 100:.0f}% (flag at {analysis['threshold'] * 100:.0f}%)",
                      "effect": "raises" if p >= analysis["threshold"] else "lowers"})
        ping = (analysis.get("probabilities") or {}).get("pinguecula", 0)
        if ping > 0.4:
            items.append({"source": "image model", "factor": "Looks like pinguecula (a harmless look-alike that does not grow onto the cornea)",
                          "detail": f"{ping * 100:.0f}%", "effect": "lowers"})
    if grading.get("pterygium_found"):
        items.append({"source": "measurement", "factor": "Growth onto the cornea",
                      "detail": f"~{grading['encroachment_mm']} mm, {round((grading['fraction_to_pupil'] or 0) * 100)}% of the way to the pupil (grade {grading['grade']})",
                      "effect": "raises"})
    if asha_grade is not None and model_grade is not None and asha_grade != model_grade:
        items.append({"source": "ASHA check", "factor": "ASHA's grade differs from the model's",
                      "detail": f"ASHA {asha_grade} vs model {model_grade}; the higher grade is used (safety first)", "effect": "raises" if asha_grade > model_grade else "info"})
    if risk.get("available"):
        for c in risk["contributions"][:4]:
            if abs(c["contribution"]) < 0.03:
                continue
            items.append({"source": "risk model", "factor": c["label"], "detail": f"log-odds {c['contribution']:+.2f}",
                          "effect": "raises" if c["contribution"] > 0 else "lowers"})
    for r in severity_reasons:
        items.append({"source": "referral rule", "factor": r, "detail": "", "effect": "raises"})
    return items


def _resolve_patient(worker: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
    """The registered patient this screening belongs to: the given patient_id, or an existing
    patient with the same phone / name+village, or a newly registered one."""
    if form.get("patient_id"):
        return _jsonable(_get_patient_row(str(worker["id"]), str(form["patient_id"])))
    name = (form.get("person_name") or "").strip()
    if not name:
        raise AshaError(422, "validation_error", "Choose a registered patient or enter the person's name", {"person_name": "Required"})
    key = _person_key(form.get("person_phone"), name, form.get("village"))
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM asha_patients WHERE worker_id = %s AND person_key = %s ORDER BY created_at LIMIT 1",
                    (worker["id"], key))
        row = cur.fetchone()
    if row:
        return _jsonable(row)
    answers = form.get("answers") or {}
    return create_patient(worker, {
        "name": name, "phone": form.get("person_phone"), "age": form.get("age") or answers.get("age"),
        "sex": form.get("sex") or answers.get("sex"), "village": form.get("village"), "occupation": form.get("occupation"),
        "latitude": form.get("latitude"), "longitude": form.get("longitude"),
    }, allow_duplicate=True)


def run_screening(worker: dict[str, Any], form: dict[str, Any], image_bytes: bytes) -> dict[str, Any]:
    if not image_bytes:
        raise AshaError(422, "validation_error", "An eye photo is required", {"image": "Upload a photo"})
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise AshaError(413, "too_large", "Photo is larger than 12 MB")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    except Exception as exc:
        raise AshaError(422, "bad_image", "Could not read the photo. Use JPG or PNG.", {"image": "Unreadable"}) from exc

    patient = _resolve_patient(worker, form)
    form = {**form, "person_name": patient["name"], "person_phone": patient.get("phone"),
            "village": patient.get("village"), "occupation": form.get("occupation") or patient.get("occupation"),
            "age": form.get("age") or patient.get("age"), "sex": form.get("sex") or patient.get("sex")}
    if form.get("latitude") in (None, "") and patient.get("latitude") is not None:
        form["latitude"], form["longitude"] = patient["latitude"], patient["longitude"]
    name = patient["name"]
    answers = dict(form.get("answers") or {})
    answers.setdefault("age", form.get("age"))
    answers.setdefault("sex", form.get("sex"))
    data_issues = answers_quality(answers)

    quality = image_quality(img)
    analysis = analyze_image(img)
    grading = analysis.get("grading") or {}
    if analysis.get("available") and analysis.get("labels") is not None and not grading.get("cornea_found"):
        # The segmenter was trained on close-up slit-lamp photos and often misses the cornea in phone
        # shots. If the classifier still clearly sees a pterygium, keep the result (as a warning)
        # instead of throwing it away as a retake.
        confident = (analysis.get("pterygium_probability") or 0) >= analysis.get("threshold", 0.5)
        quality["issues"].append({
            "check": "eye_found", "level": "warn" if confident else "fail",
            "message": ("Could not outline the cornea, so the growth size is not measured. Pterygium was still detected."
                        if confident else
                        "Could not find the eye (cornea) in the photo. Fill the frame with one open eye, looking straight ahead."),
        })
    if analysis.get("available") and (analysis.get("pterygium_probability") or 0) >= analysis.get("threshold", 0.5):
        # A soft photo the classifier still clearly reads as pterygium is kept: flag it, don't hide it.
        for issue in quality["issues"]:
            if issue["check"] == "blur" and issue["level"] == "fail":
                issue["level"] = "warn"
                issue["message"] = "Photo is a little blurred, but a growth was still detected. Retake a sharper photo if you can."
    quality["issues"].extend(data_issues)
    quality_fail = any(i["level"] == "fail" for i in quality["issues"] if i["check"] in {"resolution", "exposure", "blur", "eye_found"})
    quality["status"] = "fail" if quality_fail else "warn" if quality["issues"] else "ok"
    logger.info("Screening analysed: models=%s p=%s thr=%s cornea=%s lesion=%s quality=%s",
                analysis.get("available"), analysis.get("pterygium_probability"), analysis.get("threshold"),
                grading.get("cornea_found"), grading.get("pterygium_found"), quality["status"])

    p = analysis.get("pterygium_probability")
    thr = analysis.get("threshold", 0.5)
    seg_found = bool(grading.get("pterygium_found"))
    asha_grade = _num(answers.get("asha_grade"))
    asha_grade = int(asha_grade) if asha_grade is not None else None
    if p is not None:
        suspected = p >= thr or (seg_found and p >= 0.5 * thr)
    else:  # no image model: rely on ASHA's visual check
        suspected = bool(asha_grade and asha_grade > 0)
    if asha_grade and asha_grade > 0 and not suspected:
        suspected = True  # ASHA saw a growth: never silently drop it

    model_grade = int(grading["grade"]) if seg_found and grading.get("grade") else (1 if suspected and p is not None else None)
    grade = max(model_grade or 0, asha_grade or 0) if suspected else 0
    mm = grading.get("encroachment_mm") if seg_found else None

    risk = score_risk(answers)
    person_key = _person_key(form.get("person_phone"), name, form.get("village"))
    eye = form.get("eye") if form.get("eye") in ("left", "right") else "unknown"
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, encroachment_mm, grade, created_at FROM eye_screenings
               WHERE (patient_id = %s OR (patient_id IS NULL AND person_key = %s)) AND eye = %s AND severity <> 'retake'
               ORDER BY created_at DESC LIMIT 1""",
            (patient["id"], person_key, eye),
        )
        previous = cur.fetchone()
    progression = progression_score(answers, grade, risk, previous, mm) if suspected else {"score": 0, "level": "low", "points": [], "growth": None}
    severity, recommendation, reasons = decide_severity(
        quality_fail=quality_fail, suspected=suspected, grade=grade, mm=mm, answers=answers, progression=progression, risk=risk,
    )
    explanation = _explanations(analysis, grading, risk, reasons, asha_grade, model_grade if suspected else None)

    lat, lon = _num(form.get("latitude")), _num(form.get("longitude"))
    location_source = "gps"
    if lat is None or lon is None:
        lat, lon = _geocode(", ".join(p for p in [form.get("village"), worker.get("district"), worker.get("state")] if p)) if form.get("village") else (None, None)
        location_source = "village"
    if lat is None or lon is None:
        lat, lon, location_source = worker.get("latitude"), worker.get("longitude"), "asha_worker"

    sid = uuid.uuid4()
    image_path = _save_jpeg(ImageOps.contain(img, (1600, 1600)), UPLOAD_DIR / f"{sid}.jpg")
    seg_img, heat_img = _overlay_images(img, analysis) if analysis.get("available") else (None, None)
    overlay_path = _save_jpeg(seg_img, UPLOAD_DIR / f"{sid}_seg.jpg") if seg_img else None
    heatmap_path = _save_jpeg(heat_img, UPLOAD_DIR / f"{sid}_heat.jpg") if heat_img else None
    markers, lesion_png, heat_png = marker_layers(analysis) if analysis.get("available") else ({}, None, None)
    if lesion_png is not None:
        markers["lesion_layer"] = _save_png(lesion_png, UPLOAD_DIR / f"{sid}_lesion.png")
    if heat_png is not None:
        markers["heat_layer"] = _save_png(heat_png, UPLOAD_DIR / f"{sid}_attn.png")

    image_result = {k: v for k, v in analysis.items() if k not in ("labels", "heatmap")}
    image_result["suspected"] = suspected
    image_result["model_grade"] = model_grade
    image_result["asha_grade"] = asha_grade
    image_result["location_source"] = location_source
    image_result["markers"] = markers

    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO eye_screenings (id, worker_id, person_name, person_phone, person_key, age, sex, village,
                   latitude, longitude, occupation, eye, answers, image_path, overlay_path, heatmap_path, quality,
                   image_result, risk_result, progression, explanation, pterygium_probability, grade, encroachment_mm,
                   severity, recommendation, patient_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                sid, worker["id"], name, form.get("person_phone"), person_key, _num(answers.get("age")) and int(_num(answers.get("age"))),
                answers.get("sex"), form.get("village"), lat, lon, form.get("occupation"), eye, Json(answers), image_path,
                overlay_path, heatmap_path, Json(quality), Json(_jsonable(image_result)), Json(risk),
                Json(_jsonable(progression)), Json(explanation), p, grade, mm, severity, recommendation, patient["id"],
            ),
        )

    referral = None
    if severity == "high":
        try:
            referral = send_referral(str(sid), worker, doctor_id=None, trigger="auto")
        except AshaError as exc:
            logger.warning("Auto referral failed for %s: %s", sid, exc.message)
    try:
        if not referral:  # send_referral already saved the report (with the doctor on it)
            save_screening_report(str(sid))
        save_growth_report(str(worker["id"]), str(patient["id"]))
    except Exception:  # a report problem must never lose the screening itself
        logger.exception("Saving reports failed for screening %s", sid)
    result = get_screening(str(sid), worker_id=str(worker["id"]))
    result["auto_referral"] = referral
    return result


def attach_v3(screening_id: str, block: dict[str, Any] | None) -> None:
    """Store the v3 decision block (tier, trust gate, LimbusScan) with the screening so it is there on reload."""
    if not block:
        return
    block = dict(block)
    if isinstance(block.get("limbus_scan"), dict):  # drop the large data-URI images; the screening keeps its own photo / overlay
        block["limbus_scan"] = {k: v for k, v in block["limbus_scan"].items() if k not in ("strip_png", "overlay_png")}
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE eye_screenings SET image_result = COALESCE(image_result, '{}'::jsonb) || jsonb_build_object('v3', %s::jsonb) WHERE id = %s",
            (Json(_jsonable(block)), screening_id),
        )


def _b64(path: str | None, mime: str = "image/jpeg") -> str | None:
    if not path:
        return None
    full = BACKEND_ROOT / path
    if not full.exists():
        return None
    return f"data:{mime};base64," + base64.b64encode(full.read_bytes()).decode()


def get_screening(screening_id: str, *, worker_id: str | None = None, doctor_id: str | None = None,
                  with_images: bool = True) -> dict[str, Any]:
    if not _is_uuid(screening_id):
        raise AshaError(404, "not_found", "Screening not found")
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT s.*, w.name AS worker_name, w.phone AS worker_phone, w.village AS worker_village,
                      w.district AS worker_district
               FROM eye_screenings s JOIN asha_workers w ON w.id = s.worker_id WHERE s.id = %s""",
            (screening_id,),
        )
        s = cur.fetchone()
        if not s:
            raise AshaError(404, "not_found", "Screening not found")
        cur.execute(
            """SELECT r.*, d.name AS doctor_name, d.clinic_name, d.address, d.city, d.contact_phone
               FROM eye_referrals r JOIN doctors d ON d.id = r.doctor_id WHERE r.screening_id = %s ORDER BY r.created_at""",
            (screening_id,),
        )
        referrals = cur.fetchall()
        cur.execute(
            """SELECT id, created_at, grade, encroachment_mm, severity, pterygium_probability FROM eye_screenings
               WHERE (patient_id = %s OR (%s::uuid IS NULL AND person_key = %s)) AND eye = %s AND severity <> 'retake'
               ORDER BY created_at""",
            (s["patient_id"], s["patient_id"], s["person_key"], s["eye"]),
        )
        history = cur.fetchall()
    if worker_id and str(s["worker_id"]) != str(worker_id):
        raise AshaError(404, "not_found", "Screening not found")
    if doctor_id and not any(str(r["doctor_id"]) == str(doctor_id) for r in referrals):
        raise AshaError(404, "not_found", "Screening not found")
    out = _jsonable(s)
    out["referrals"] = _jsonable(referrals)
    out["history"] = _jsonable(history)
    markers = (out.get("image_result") or {}).get("markers") or {}
    if with_images:
        out["images"] = {
            "photo": _b64(s["image_path"]), "segmentation": _b64(s["overlay_path"]), "heatmap": _b64(s["heatmap_path"]),
            "lesion_layer": _b64(markers.get("lesion_layer"), "image/png"),
            "attention_layer": _b64(markers.get("heat_layer"), "image/png"),
        }
    out["nearby_doctors"] = nearest_eye_doctors(s["latitude"], s["longitude"])
    out["models"] = models_status()
    out["guidance"] = build_guidance(out)
    out["pipeline"] = build_pipeline(out)
    return out


def list_screenings(worker_id: str, severity: str | None = None, q: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    sql = """SELECT s.id, s.person_name, s.person_phone, s.age, s.sex, s.village, s.eye, s.grade, s.encroachment_mm,
                    s.severity, s.pterygium_probability, s.created_at, s.patient_id,
                    (SELECT count(*) FROM eye_referrals r WHERE r.screening_id = s.id) AS referral_count,
                    (SELECT r.status FROM eye_referrals r WHERE r.screening_id = s.id ORDER BY r.created_at DESC LIMIT 1) AS referral_status
             FROM eye_screenings s WHERE s.worker_id = %s"""
    params: list[Any] = [worker_id]
    if severity:
        sql += " AND s.severity = %s"
        params.append(severity)
    if q:
        sql += " AND (s.person_name ILIKE %s OR s.village ILIKE %s OR s.person_phone ILIKE %s)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY s.created_at DESC LIMIT %s"
    params.append(limit)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return _jsonable(cur.fetchall())


def dashboard(worker_id: str) -> dict[str, Any]:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT severity, count(*) AS n FROM eye_screenings WHERE worker_id = %s GROUP BY severity", (worker_id,))
        by_sev = {r["severity"]: r["n"] for r in cur.fetchall()}
        cur.execute("SELECT count(*) AS n FROM asha_patients WHERE worker_id = %s", (worker_id,))
        patient_count = cur.fetchone()["n"]
        cur.execute(
            """SELECT COALESCE(NULLIF(village, ''), 'Unknown') AS village, count(*) AS screened,
                      count(*) FILTER (WHERE severity IN ('low','moderate','high')) AS suspected,
                      count(*) FILTER (WHERE severity = 'high') AS high
               FROM eye_screenings WHERE worker_id = %s AND severity <> 'retake'
               GROUP BY 1 ORDER BY suspected DESC, screened DESC LIMIT 12""",
            (worker_id,),
        )
        villages = cur.fetchall()
        cur.execute(
            """SELECT r.status, count(*) AS n FROM eye_referrals r JOIN eye_screenings s ON s.id = r.screening_id
               WHERE s.worker_id = %s GROUP BY r.status""",
            (worker_id,),
        )
        referrals = {r["status"]: r["n"] for r in cur.fetchall()}
        cur.execute(
            """SELECT s.id, s.patient_id, s.person_name, s.village, s.severity, s.grade, s.created_at FROM eye_screenings s
               WHERE s.worker_id = %s AND s.severity IN ('high','moderate')
                 AND NOT EXISTS (SELECT 1 FROM eye_referrals r WHERE r.screening_id = s.id AND r.status IN ('seen','closed'))
               ORDER BY CASE s.severity WHEN 'high' THEN 0 ELSE 1 END, s.created_at DESC LIMIT 10""",
            (worker_id,),
        )
        priority = cur.fetchall()
    total = sum(by_sev.values())
    return _jsonable({
        "total": total,
        "patients": patient_count,
        "by_severity": {k: by_sev.get(k, 0) for k in SEVERITY_ORDER},
        "villages": villages,
        "referrals": referrals,
        "priority": priority,
        "models": models_status(),
    })


# ---------------------------------------------------------------------------
# Referral + report
# ---------------------------------------------------------------------------


def send_referral(screening_id: str, worker: dict[str, Any], *, doctor_id: str | None, trigger: str = "manual") -> dict[str, Any]:
    s = get_screening(screening_id, worker_id=str(worker["id"]), with_images=False)
    if s["severity"] in ("retake", "none") and trigger == "auto":
        raise AshaError(400, "not_referable", "Nothing to refer")
    if doctor_id:
        doctors = [d for d in nearest_eye_doctors(s["latitude"], s["longitude"], limit=50) if d["id"] == doctor_id]
    else:
        doctors = nearest_eye_doctors(s["latitude"], s["longitude"], limit=1)
    if not doctors:
        raise AshaError(404, "no_doctor", "No eye doctor with a known location was found")
    doc = doctors[0]
    urgency = "urgent" if s["severity"] == "high" else "routine"

    report_html = render_report_html(get_screening(screening_id, worker_id=str(worker["id"])), doc, urgency)
    report_path = _store_screening_report(screening_id, report_html)
    subject = f"[{urgency.upper()}] Pterygium screening referral - {s['person_name']} ({s.get('village') or 'village n/a'})"
    delivery = _deliver(doc, subject, report_html,
                        f"{subject}\nSeverity: {s['severity']}. Open CareSync > Eye Referrals to view the full report.",
                        f"CareSync: {urgency} pterygium referral for {s['person_name']} "
                        f"({s.get('village') or ''}), grade {s['grade']}. See Eye Referrals in CareSync.")

    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO eye_referrals (screening_id, doctor_id, distance_km, urgency, trigger, delivery, kind, report_path)
               VALUES (%s,%s,%s,%s,%s,%s,'screening',%s)
               ON CONFLICT (screening_id, doctor_id) DO UPDATE SET urgency = EXCLUDED.urgency,
                   delivery = EXCLUDED.delivery, kind = EXCLUDED.kind, report_path = EXCLUDED.report_path, updated_at = now()
               RETURNING *""",
            (screening_id, doc["id"], doc.get("distance_km"), urgency, trigger, Json(delivery), report_path),
        )
        ref = cur.fetchone()
    out = _jsonable(ref)
    out["doctor"] = doc
    return out


def doctor_referrals(doctor_id: str) -> list[dict[str, Any]]:
    if not _is_uuid(doctor_id):
        return []
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT r.*, s.person_name, s.person_phone, s.age, s.sex, s.village, s.eye, s.grade, s.encroachment_mm,
                      s.severity, s.pterygium_probability, s.recommendation, s.created_at AS screened_at,
                      w.name AS worker_name, w.phone AS worker_phone
               FROM eye_referrals r JOIN eye_screenings s ON s.id = r.screening_id
               JOIN asha_workers w ON w.id = s.worker_id
               WHERE r.doctor_id = %s ORDER BY CASE r.urgency WHEN 'urgent' THEN 0 ELSE 1 END,
                     CASE r.status WHEN 'sent' THEN 0 ELSE 1 END, r.created_at DESC""",
            (doctor_id,),
        )
        return _jsonable(cur.fetchall())


def update_referral(referral_id: str, doctor_id: str, status: str | None, note: str | None) -> dict[str, Any]:
    if not (_is_uuid(referral_id) and _is_uuid(doctor_id)):
        raise AshaError(404, "not_found", "Referral not found")
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE eye_referrals SET status = COALESCE(%s, status), doctor_note = COALESCE(%s, doctor_note), updated_at = now()
               WHERE id = %s AND doctor_id = %s RETURNING *""",
            (status, note, referral_id, doctor_id),
        )
        row = cur.fetchone()
    if not row:
        raise AshaError(404, "not_found", "Referral not found")
    return _jsonable(row)


SEVERITY_COLORS = {"high": "#b42318", "moderate": "#b54708", "low": "#027a48", "none": "#344054", "retake": "#475467"}


def render_report_html(s: dict[str, Any], doctor: dict[str, Any] | None = None, urgency: str | None = None) -> str:
    e = lambda v: html.escape("" if v is None else str(v))  # noqa: E731
    sev = s["severity"]
    color = SEVERITY_COLORS.get(sev, "#344054")
    imgs = s.get("images") or {}
    risk = s.get("risk_result") or {}
    prog = s.get("progression") or {}
    img_tags = "".join(
        f'<figure style="margin:0;flex:1;min-width:200px"><img src="{src}" style="width:100%;border-radius:8px"/>'
        f'<figcaption style="font-size:12px;color:#667085">{e(cap)}</figcaption></figure>'
        for src, cap in [(imgs.get("photo"), "Photo"), (imgs.get("segmentation"), "Detected cornea (green), pupil (blue), growth (red), apex (yellow)"),
                         (imgs.get("heatmap"), "Where the model looked")]
        if src
    )
    expl = "".join(
        f"<tr><td>{e(x['source'])}</td><td>{e(x['factor'])}</td><td>{e(x['detail'])}</td><td>{e(x['effect'])}</td></tr>"
        for x in s.get("explanation") or []
    )
    q_issues = "".join(f"<li>{e(i['message'])}</li>" for i in (s.get("quality") or {}).get("issues", []))
    prog_rows = "".join(f"<li>{e(p['factor'])} (+{p['points']})</li>" for p in prog.get("points", []))
    doc_block = ""
    if doctor:
        doc_block = (f"<p><b>Referred to:</b> {e(doctor.get('name'))}, {e(doctor.get('clinic_name'))}, {e(doctor.get('address'))}"
                     f" ({e(doctor.get('distance_km'))} km) &middot; <b>Urgency:</b> {e(urgency)}</p>")
    prob = s.get("pterygium_probability")
    return f"""<!doctype html><html><body style="font-family:Arial,Helvetica,sans-serif;color:#101828;max-width:860px;margin:auto;padding:16px">
<h2 style="margin:0">Pterygium screening report</h2>
<p style="color:#667085;margin:4px 0 12px">CareSync AI &middot; community eye screening &middot; {e(s['created_at'][:16].replace('T', ' '))} UTC</p>
<div style="border-left:6px solid {color};background:#f9fafb;padding:12px 16px;border-radius:6px">
<b style="color:{color};font-size:18px">Severity: {e(sev.upper())}</b><br/>{e(s.get('recommendation'))}</div>
{doc_block}
<h3>Person</h3>
<p>{e(s['person_name'])}, {e(s.get('age'))} y, {e(s.get('sex'))} &middot; {e(s.get('village'))} &middot; phone {e(s.get('person_phone'))}<br/>
Eye: {e(s.get('eye'))} &middot; Occupation: {e(s.get('occupation'))}<br/>
Screened by ASHA worker {e(s.get('worker_name'))} ({e(s.get('worker_phone'))})</p>
<h3>Findings</h3>
<ul>
<li>Pterygium probability (image model): {'n/a' if prob is None else f'{prob * 100:.0f}%'}</li>
<li>Extent grade: {e(s.get('grade'))} (1 = outer half of cornea, 2 = past halfway, 3 = reaches pupil)</li>
<li>Estimated growth onto cornea: {e(s.get('encroachment_mm'))} mm (referable if &gt; 2.5 mm)</li>
<li>Questionnaire risk: {e(risk.get('band'))} ({e(risk.get('relative_risk'))}&times; population average)</li>
<li>Progression likelihood: {e(prog.get('level'))} ({e(prog.get('score'))}/100)</li>
</ul>
<div style="display:flex;gap:8px;flex-wrap:wrap">{img_tags}</div>
<h3>Why this result</h3>
<table cellpadding="6" style="border-collapse:collapse;width:100%;font-size:13px" border="1">
<tr style="background:#f2f4f7"><th>Source</th><th>Factor</th><th>Detail</th><th>Effect</th></tr>{expl}</table>
<h4>Progression factors</h4><ul>{prog_rows or '<li>None</li>'}</ul>
<h4>Data quality</h4><ul>{q_issues or '<li>All checks passed</li>'}</ul>
<p style="font-size:12px;color:#667085;margin-top:20px">Decision support only &mdash; not a diagnosis. Image models were trained on public slit-lamp
datasets and need validation on local field photos; the risk model is trained on ICMR-EYE SEE data (rural India, 40+).
Final assessment must be made by an ophthalmologist.</p>
</body></html>"""



# ---------------------------------------------------------------------------
# Saved reports
# ---------------------------------------------------------------------------
# Every screening's report is written to disk when the result comes in, and the
# patient's growth report (all visits, both eyes) is rebuilt after each new
# screening, so both are ready to open, download or send at any time. A report
# sent to a doctor is also kept as the exact copy they received.


def _write_report(name: str, content: str) -> str:
    path = REPORT_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)  # atomic: a reader never sees a half-written report
    return str(path.relative_to(BACKEND_ROOT))


def _read_report(rel: str | None) -> str | None:
    if not rel:
        return None
    full = BACKEND_ROOT / rel
    return full.read_text(encoding="utf-8") if full.exists() else None


def _deliver(doc: dict[str, Any], subject: str, html_body: str, text_body: str, sms_text: str) -> dict[str, Any]:
    """Send a report to a doctor by email and SMS where configured. It is always in the in-app inbox."""
    delivery: dict[str, Any] = {"in_app": True}
    if doc.get("email") and settings.smtp_username and settings.smtp_password:
        try:
            from app.services.smtp_service import _send_email_sync

            _send_email_sync(doc["email"], subject, html_body, text_body)
            delivery["email"] = "sent"
        except Exception as exc:
            logger.warning("Referral email failed: %s", exc)
            delivery["email"] = f"failed: {exc}"
    else:
        delivery["email"] = "not configured (set SMTP_* in backend/.env)"
    try:
        from app.services.sms_service import send_sms_sync, sms_configured

        if sms_configured() and doc.get("contact_phone"):
            send_sms_sync(doc["contact_phone"], sms_text)
            delivery["sms"] = "sent"
    except Exception as exc:
        delivery["sms"] = f"failed: {exc}"
    return delivery


def _store_screening_report(screening_id: str, report_html: str) -> str:
    rel = _write_report(f"screening_{screening_id}.html", report_html)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE eye_screenings SET report_path = %s WHERE id = %s", (rel, screening_id))
    return rel


def save_screening_report(screening_id: str) -> str:
    s = get_screening(screening_id)
    ref = (s.get("referrals") or [None])[-1]
    doctor = None
    if ref:
        doctor = {"name": ref["doctor_name"], "clinic_name": ref["clinic_name"], "address": ref["address"],
                  "distance_km": ref["distance_km"]}
    return _store_screening_report(screening_id, render_report_html(s, doctor, ref["urgency"] if ref else None))


def screening_report_html(screening_id: str, *, worker_id: str | None = None, doctor_id: str | None = None) -> str:
    """The saved report (access-checked). Screenings from before reports were saved get one now."""
    s = get_screening(screening_id, worker_id=worker_id, doctor_id=doctor_id, with_images=False)
    saved = _read_report(s.get("report_path"))
    if saved is None:
        saved = _read_report(save_screening_report(screening_id))
    return saved or ""


def _thumb_b64(rel: str | None, max_side: int = 560) -> str | None:
    """Smaller copy of a saved photo for the growth report, so many visits stay a reasonable size."""
    if not rel or not (BACKEND_ROOT / rel).exists():
        return None
    img = Image.open(BACKEND_ROOT / rel).convert("RGB")
    img = ImageOps.contain(img, (max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _patient_visits(patient_id: str) -> list[dict[str, Any]]:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT s.id, s.eye, s.created_at, s.severity, s.grade, s.encroachment_mm, s.pterygium_probability,
                      s.recommendation, s.image_path, s.overlay_path, s.progression, w.name AS worker_name
               FROM eye_screenings s JOIN asha_workers w ON w.id = s.worker_id
               WHERE s.patient_id = %s ORDER BY s.created_at""",
            (patient_id,),
        )
        return cur.fetchall()


def _mm_chart_svg(points: list[tuple[datetime, float]]) -> str:
    """mm onto the cornea over time, with the 2.5 mm referable line. Inline SVG so it works in email."""
    w, h, pl, pr, pt, pb = 560, 170, 40, 14, 14, 28
    t0 = points[0][0].timestamp()
    t1 = max(t0 + 86400, points[-1][0].timestamp())
    top = max(3.5, max(mm for _, mm in points)) * 1.1
    x = lambda t: pl + (t - t0) / (t1 - t0) * (w - pl - pr)  # noqa: E731
    y = lambda mm: h - pb - mm / top * (h - pt - pb)  # noqa: E731
    pts = [(x(d.timestamp()), y(mm)) for d, mm in points]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    dots = "".join(
        f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4" fill="#1d4ed8"/>'
        f'<text x="{a:.1f}" y="{b - 8:.1f}" font-size="11" text-anchor="middle" fill="#101828">{mm:.1f}</text>'
        for (a, b), (_, mm) in zip(pts, points)
    )
    return (
        f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" style="max-width:100%;font-family:Arial">'
        f'<line x1="{pl}" x2="{w - pr}" y1="{h - pb}" y2="{h - pb}" stroke="#d0d5dd"/>'
        f'<line x1="{pl}" x2="{w - pr}" y1="{y(REFERABLE_MM):.1f}" y2="{y(REFERABLE_MM):.1f}" stroke="#b42318" stroke-dasharray="4 4"/>'
        f'<text x="{pl + 4}" y="{y(REFERABLE_MM) - 4:.1f}" font-size="10" fill="#b42318">2.5 mm referable</text>'
        f'<text x="{pl - 6}" y="{y(0) + 4:.1f}" font-size="10" text-anchor="end" fill="#667085">0</text>'
        f'<text x="{pl - 6}" y="{y(REFERABLE_MM) + 4:.1f}" font-size="10" text-anchor="end" fill="#667085">2.5</text>'
        f'<text x="{pl}" y="{h - 8}" font-size="10" fill="#667085">{points[0][0]:%d %b %Y}</text>'
        f'<text x="{w - pr}" y="{h - 8}" font-size="10" text-anchor="end" fill="#667085">{points[-1][0]:%d %b %Y}</text>'
        f'<polyline points="{line}" fill="none" stroke="#1d4ed8" stroke-width="2.5"/>{dots}</svg>'
    )


def render_growth_report_html(patient: dict[str, Any], visits: list[dict[str, Any]],
                              doctor: dict[str, Any] | None = None, urgency: str | None = None) -> str:
    e = lambda v: html.escape("" if v is None else str(v))  # noqa: E731
    now = datetime.now(timezone.utc)
    doc_block = ""
    if doctor:
        distance = f" ({e(doctor['distance_km'])} km)" if doctor.get("distance_km") is not None else ""
        doc_block = (f"<p><b>Sent to:</b> {e(doctor.get('name'))}, {e(doctor.get('clinic_name'))}, {e(doctor.get('address'))}"
                     f"{distance} &middot; <b>Urgency:</b> {e(urgency)}</p>")
    sections = []
    for eye in ("right", "left", "unknown"):
        rows = [v for v in visits if v["eye"] == eye]
        if not rows:
            continue
        measured = [v for v in rows if v["severity"] != "retake" and v["encroachment_mm"] is not None]
        latest = next((v for v in reversed(rows) if v["severity"] != "retake"), rows[-1])
        color = SEVERITY_COLORS.get(latest["severity"], "#344054")

        summary = f"Latest: <b style='color:{color}'>{e(latest['severity'].upper())}</b>"
        summary += f", grade {e(latest['grade'])}" if latest.get("grade") else ", no growth seen"
        if latest.get("encroachment_mm") is not None:
            summary += f", {float(latest['encroachment_mm']):.1f} mm onto the cornea"
        if len(measured) >= 2:
            first, last = measured[0], measured[-1]
            change = float(last["encroachment_mm"]) - float(first["encroachment_mm"])
            days = max(1.0, (last["created_at"] - first["created_at"]).total_seconds() / 86400)
            rate = f", {change / days * 365:+.1f} mm/year" if days >= 30 else ""
            summary += (f"<br/>Change since first measured visit ({first['created_at']:%d %b %Y}): "
                        f"<b>{change:+.1f} mm</b> over {int(days)} days{rate}")
        chart = _mm_chart_svg([(v["created_at"], float(v["encroachment_mm"])) for v in measured]) if len(measured) >= 2 else ""

        # First vs latest, side by side: the quickest way to see growth.
        compare = ""
        shown = [v for v in rows if v["severity"] != "retake"]
        if len(shown) >= 2:
            figs = []
            for label, v in (("First visit", shown[0]), ("Latest visit", shown[-1])):
                src = _thumb_b64(v["overlay_path"]) or _thumb_b64(v["image_path"])
                if src:
                    mm = f" &middot; {float(v['encroachment_mm']):.1f} mm" if v.get("encroachment_mm") is not None else ""
                    figs.append(f'<figure style="margin:0;flex:1;min-width:220px"><img src="{src}" style="width:100%;border-radius:8px"/>'
                                f'<figcaption style="font-size:12px;color:#667085">{label}, {v["created_at"]:%d %b %Y}{mm}</figcaption></figure>')
            if figs:
                compare = f'<h4>First and latest photo</h4><div style="display:flex;gap:8px;flex-wrap:wrap">{"".join(figs)}</div>'

        table, prev_mm = [], None
        for v in rows:
            mm = v.get("encroachment_mm")
            delta = ""
            if v["severity"] != "retake" and mm is not None:
                if prev_mm is not None:
                    delta = f"{float(mm) - prev_mm:+.1f}"
                prev_mm = float(mm)
            prob = v.get("pterygium_probability")
            table.append(
                f"<tr><td>{v['created_at']:%d %b %Y}</td>"
                f"<td>{'photo not usable' if v['severity'] == 'retake' else (e(v['grade']) if v.get('grade') else 'none')}</td>"
                f"<td>{'-' if mm is None else f'{float(mm):.1f}'}</td><td>{delta or '-'}</td>"
                f"<td>{'-' if prob is None else f'{float(prob) * 100:.0f}%'}</td>"
                f"<td style='color:{SEVERITY_COLORS.get(v['severity'], '#344054')}'>{e(v['severity'])}</td>"
                f"<td>{e(v.get('worker_name'))}</td></tr>"
            )
        gallery = "".join(
            f'<figure style="margin:0;width:170px"><img src="{src}" style="width:100%;border-radius:6px"/>'
            f'<figcaption style="font-size:11px;color:#667085">{v["created_at"]:%d %b %Y}</figcaption></figure>'
            for v in shown if (src := _thumb_b64(v["image_path"], 360))
        )
        title = "Eye not recorded" if eye == "unknown" else f"{eye.capitalize()} eye"
        sections.append(f"""
<h3 style="border-bottom:2px solid #eaecf0;padding-bottom:4px">{title} &middot; {len(rows)} visit{'s' if len(rows) != 1 else ''}</h3>
<p>{summary}</p>{chart}{compare}
<h4>All visits</h4>
<table cellpadding="6" style="border-collapse:collapse;width:100%;font-size:13px" border="1">
<tr style="background:#f2f4f7"><th>Date</th><th>Grade</th><th>mm</th><th>Change</th><th>P(pterygium)</th><th>Severity</th><th>Screened by</th></tr>
{''.join(table)}</table>
{f'<h4>Photos at each visit</h4><div style="display:flex;gap:8px;flex-wrap:wrap">{gallery}</div>' if gallery else ''}""")

    return f"""<!doctype html><html><head><meta charset="utf-8"/><title>Eye growth report - {e(patient['name'])}</title></head>
<body style="font-family:Arial,Helvetica,sans-serif;color:#101828;max-width:860px;margin:auto;padding:16px">
<h2 style="margin:0">Pterygium growth report</h2>
<p style="color:#667085;margin:4px 0 12px">CareSync AI &middot; community eye screening &middot; generated {now:%d %b %Y %H:%M} UTC</p>
{doc_block}
<p><b>{e(patient['name'])}</b>, {e(patient.get('age'))} y, {e(patient.get('sex'))} &middot; {e(patient.get('village'))}
&middot; phone {e(patient.get('phone'))}<br/>Occupation: {e(patient.get('occupation'))} &middot; {len(visits)} screening(s) in total</p>
{''.join(sections) or '<p>No screenings yet.</p>'}
<p style="font-size:12px;color:#667085;margin-top:20px">mm = estimated growth onto the cornea from the limbus (referable if &gt; 2.5 mm).
Measurements from phone photos vary by a few tenths of a mm between visits; look at the trend, not one change.
Decision support only &mdash; not a diagnosis. Final assessment must be made by an ophthalmologist.</p>
</body></html>"""


def save_growth_report(worker_id: str, patient_id: str) -> str:
    patient = _get_patient_row(worker_id, patient_id)
    rel = _write_report(f"patient_{patient_id}.html", render_growth_report_html(patient, _patient_visits(patient_id)))
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE asha_patients SET growth_report_path = %s, growth_report_at = now() WHERE id = %s", (rel, patient_id))
    return rel


def growth_report_html(worker_id: str, patient_id: str) -> str:
    """The saved growth report; rebuilt if it is missing or older than the latest screening."""
    patient = _get_patient_row(worker_id, patient_id)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT max(created_at) AS latest FROM eye_screenings WHERE patient_id = %s", (patient_id,))
        latest = cur.fetchone()["latest"]
    saved = _read_report(patient.get("growth_report_path"))
    stale = latest is not None and (patient.get("growth_report_at") is None or patient["growth_report_at"] < latest)
    if saved is None or stale:
        saved = _read_report(save_growth_report(worker_id, patient_id))
    return saved or ""


def send_growth_report(worker: dict[str, Any], patient_id: str, doctor_id: str | None) -> dict[str, Any]:
    """Send the patient's growth report to an eye doctor (the nearest one unless chosen)."""
    patient = _get_patient_row(str(worker["id"]), patient_id)
    visits = _patient_visits(patient_id)
    usable = [v for v in visits if v["severity"] != "retake"]
    if not usable:
        raise AshaError(400, "not_referable", "Screen at least one eye with a usable photo first")
    anchor = max(usable, key=lambda v: (SEVERITY_ORDER.index(v["severity"]), v["created_at"]))  # worst, then newest
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT latitude, longitude FROM eye_screenings WHERE id = %s", (anchor["id"],))
        loc = cur.fetchone()
    lat = loc["latitude"] if loc["latitude"] is not None else patient.get("latitude")
    lon = loc["longitude"] if loc["longitude"] is not None else patient.get("longitude")
    if doctor_id:
        doctors = [d for d in nearest_eye_doctors(lat, lon, limit=50) if d["id"] == doctor_id]
    else:
        doctors = nearest_eye_doctors(lat, lon, limit=1)
    if not doctors:
        raise AshaError(404, "no_doctor", "No eye doctor with a known location was found")
    doc = doctors[0]
    urgency = "urgent" if anchor["severity"] == "high" else "routine"

    report = render_growth_report_html(patient, visits, doc, urgency)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    sent_copy = _write_report(f"sent/patient_{patient_id}_{doc['id']}_{stamp}.html", report)
    subject = f"[{urgency.upper()}] Pterygium growth report - {patient['name']} ({patient.get('village') or 'village n/a'})"
    delivery = _deliver(doc, subject, report,
                        f"{subject}\n{len(visits)} screening(s). Open CareSync > Eye Referrals to view the growth report.",
                        f"CareSync: {urgency} pterygium growth report for {patient['name']} "
                        f"({patient.get('village') or ''}), {len(visits)} visit(s). See Eye Referrals in CareSync.")
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO eye_referrals (screening_id, doctor_id, distance_km, urgency, trigger, delivery, kind, report_path)
               VALUES (%s,%s,%s,%s,'manual',%s,'growth',%s)
               ON CONFLICT (screening_id, doctor_id) DO UPDATE SET urgency = EXCLUDED.urgency, delivery = EXCLUDED.delivery,
                   kind = 'growth', report_path = EXCLUDED.report_path, status = 'sent', updated_at = now()
               RETURNING *""",
            (anchor["id"], doc["id"], doc.get("distance_km"), urgency, Json(delivery), sent_copy),
        )
        ref = cur.fetchone()
    out = _jsonable(ref)
    out["doctor"] = doc
    return out


def referral_report_html(referral_id: str, doctor_id: str) -> str:
    """Exactly the report the doctor was sent (growth or single screening)."""
    if not (_is_uuid(referral_id) and _is_uuid(doctor_id)):
        raise AshaError(404, "not_found", "Referral not found")
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT screening_id, report_path FROM eye_referrals WHERE id = %s AND doctor_id = %s", (referral_id, doctor_id))
        ref = cur.fetchone()
    if not ref:
        raise AshaError(404, "not_found", "Referral not found")
    saved = _read_report(ref["report_path"])
    return saved if saved is not None else screening_report_html(str(ref["screening_id"]), doctor_id=doctor_id)
