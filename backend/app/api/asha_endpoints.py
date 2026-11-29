from __future__ import annotations

"""
ASHA worker portal (pterygium screening) routes.

    /api/asha/...          ASHA worker session required (Authorization: Bearer <token>)
    /api/eye-referrals/... doctor-side inbox (same doctor_id convention as the rest of the doctor app)
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.services import eye_screening_service as svc
from app.services.eye_screening_service import AshaError

router = APIRouter(tags=["asha"])


def _err(exc: AshaError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.as_detail()})


def _token(authorization: str | None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


async def require_asha(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    worker = await run_in_threadpool(svc.get_worker_by_token, _token(authorization))
    if not worker:
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "ASHA sign-in required"})
    return worker


class AshaRegister(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    village: str | None = Field(default=None, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    latitude: float | None = None
    longitude: float | None = None


class AshaLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ReferRequest(BaseModel):
    doctor_id: str | None = None


class ReferralUpdate(BaseModel):
    doctor_id: str
    status: str | None = Field(default=None, pattern="^(sent|acknowledged|appointment_booked|seen|closed)$")
    doctor_note: str | None = Field(default=None, max_length=2000)


class VoiceSummaryRequest(BaseModel):
    language_code: str = "hi-IN"
    custom_api_key: str | None = None


# --- auth -------------------------------------------------------------------


@router.post("/asha/auth/register", status_code=201)
async def asha_register(body: AshaRegister):
    try:
        return await run_in_threadpool(lambda: svc.register_worker(**body.model_dump()))
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/auth/login")
async def asha_login(body: AshaLogin):
    try:
        return await run_in_threadpool(svc.login_worker, body.email, body.password)
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/auth/logout", status_code=204)
async def asha_logout(authorization: str | None = Header(default=None)):
    token = _token(authorization)
    if token:
        await run_in_threadpool(svc.revoke_session, token)


@router.get("/asha/me")
async def asha_me(worker=Depends(require_asha)):
    return svc._jsonable(svc._worker_public(worker))


# --- patients -----------------------------------------------------------------


class PatientIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    age: int | None = None
    sex: str | None = Field(default=None, max_length=10)
    village: str | None = Field(default=None, max_length=120)
    occupation: str | None = Field(default=None, max_length=120)
    latitude: float | None = None
    longitude: float | None = None
    notes: str | None = Field(default=None, max_length=1000)


@router.get("/asha/patients")
async def asha_patients(
    q: str | None = Query(default=None, max_length=100),
    severity: str | None = Query(default=None),
    worker=Depends(require_asha),
):
    return await run_in_threadpool(lambda: svc.list_patients(str(worker["id"]), q, severity))


@router.post("/asha/patients", status_code=201)
async def asha_create_patient(body: PatientIn, worker=Depends(require_asha)):
    try:
        return await run_in_threadpool(lambda: svc.create_patient(worker, body.model_dump()))
    except AshaError as exc:
        return _err(exc)


@router.get("/asha/patients/{patient_id}")
async def asha_get_patient(patient_id: str, worker=Depends(require_asha)):
    try:
        return await run_in_threadpool(lambda: svc.get_patient(str(worker["id"]), patient_id))
    except AshaError as exc:
        return _err(exc)


@router.put("/asha/patients/{patient_id}")
async def asha_update_patient(patient_id: str, body: PatientIn, worker=Depends(require_asha)):
    try:
        return await run_in_threadpool(lambda: svc.update_patient(worker, patient_id, body.model_dump()))
    except AshaError as exc:
        return _err(exc)


# --- screening ----------------------------------------------------------------


@router.get("/asha/models")
async def asha_models(worker=Depends(require_asha)):
    return await run_in_threadpool(svc.models_status)


@router.post("/asha/preview")
async def preview_frame(image: UploadFile = File(...), worker=Depends(require_asha)):
    """Live check of a camera frame while the worker aims; nothing is saved."""
    data = await image.read()
    try:
        return await run_in_threadpool(svc.preview_frame, data)
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/screenings", status_code=201)
async def create_screening(
    image: UploadFile = File(...),
    payload: str = Form(...),
    worker=Depends(require_asha),
):
    try:
        form = json.loads(payload)
        if not isinstance(form, dict):
            raise ValueError
    except ValueError:
        return _err(AshaError(422, "validation_error", "payload must be a JSON object"))
    data = await image.read()
    try:
        res = await run_in_threadpool(svc.run_screening, worker, form, data)
    except AshaError as exc:
        return _err(exc)
    # v3 block (ADDITIVE, docs/FRONTEND_LIVE_DEMO.md): the same models + decision layer as /api/demo/analyze, i.e. deployment mode, trust gate,
    # tier, reasons, LimbusScan. Phone screenings run in assisted mode (AI flags, a doctor confirms, nobody is cleared by AI) unless the form says otherwise.
    # Nothing stored or returned before changes; on any error the block is null and the screening is unaffected.
    if isinstance(res, dict):
        try:
            res["v3"] = await run_in_threadpool(_v3_block, form, data)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("v3 block failed", exc_info=True)
            res["v3"] = None
        try:  # numbered copy of the raw model scores (backend/results/resN.json); the name is stored with the v3 block
            from app.services import result_files
            res["result_file"] = await run_in_threadpool(lambda: result_files.write(
                source="asha_screening", image_bytes=data, analysis=res.get("v3"), screening=res,
                options={"eye": form.get("eye"), "deployment_mode": (res.get("v3") or {}).get("deployment_mode"), "symptoms": form.get("symptoms")}))
        except Exception:
            res["result_file"] = None
        if res["v3"]:
            res["v3"]["result_file"] = res["result_file"]
            try:
                if res.get("id"):
                    await run_in_threadpool(svc.attach_v3, str(res["id"]), res["v3"])
                res.setdefault("image_result", {})["v3"] = res["v3"]
            except Exception:
                import logging
                logging.getLogger(__name__).warning("storing the v3 block failed", exc_info=True)
    return res


def _v3_block(form: dict[str, Any], data: bytes) -> dict[str, Any] | None:
    from app.api.demo_endpoints import analyze_bytes
    answers = form.get("answers") or {}
    band = (svc.score_risk(answers) or {}).get("band")
    # phone default = "assisted" (promoted by the pre-registered S4 rule, docs/results/q4_s4_report.json); "shadow" and "validated" stay selectable
    mode = form.get("deployment_mode") if form.get("deployment_mode") in ("validated", "shadow", "assisted") else "assisted"
    sym = form.get("symptoms") if isinstance(form.get("symptoms"), list) else []
    r = analyze_bytes(data, {"mode": mode, "eye_side": form.get("eye") if form.get("eye") in ("left", "right") else None,
                             "symptoms": [str(s) for s in sym], "blurred_vision": svc._flag(answers.get("blurred_vision")) == 1.0,
                             "exposure_band": "high" if band == "high" else ("low" if band else None)})
    if not r.get("ok"):
        return None
    r.pop("images", None)  # the screening already returns its own photo / overlay images
    return r


@router.get("/asha/screenings")
async def list_screenings(
    severity: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    worker=Depends(require_asha),
):
    return await run_in_threadpool(lambda: svc.list_screenings(str(worker["id"]), severity, q))


@router.get("/asha/screenings/{screening_id}")
async def get_screening(screening_id: str, worker=Depends(require_asha)):
    try:
        return await run_in_threadpool(lambda: svc.get_screening(screening_id, worker_id=str(worker["id"])))
    except AshaError as exc:
        return _err(exc)


@router.get("/asha/screenings/{screening_id}/report", response_class=HTMLResponse)
async def screening_report(screening_id: str, worker=Depends(require_asha)):
    """The report saved when this screening's result came in."""
    try:
        return HTMLResponse(await run_in_threadpool(lambda: svc.screening_report_html(screening_id, worker_id=str(worker["id"]))))
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/screenings/{screening_id}/voice-summary")
async def get_screening_voice_summary(
    screening_id: str,
    body: VoiceSummaryRequest | None = None,
    language_code: str | None = Query(default=None),
    worker=Depends(require_asha),
):
    """
    Returns a compact voice briefing (Condition, Remedies, Next Stage) in any
    Indian state language, powered by Sarvam AI.
    """
    try:
        screening = await run_in_threadpool(lambda: svc.get_screening(screening_id, worker_id=str(worker["id"]), with_images=False))
        lang = (body and body.language_code) or language_code or "kn-IN"
        custom_key = body.custom_api_key if body else None
        from app.services.sarvam_voice_service import get_voice_summary
        return await run_in_threadpool(get_voice_summary, screening, lang, custom_key)
    except AshaError as exc:
        return _err(exc)


@router.get("/asha/screenings/{screening_id}/voice-summary")
async def get_screening_voice_summary_get(
    screening_id: str,
    language_code: str = Query(default="kn-IN"),
    worker=Depends(require_asha),
):
    """GET variant of the voice summary endpoint."""
    try:
        screening = await run_in_threadpool(lambda: svc.get_screening(screening_id, worker_id=str(worker["id"]), with_images=False))
        from app.services.sarvam_voice_service import get_voice_summary
        return await run_in_threadpool(get_voice_summary, screening, language_code)
    except AshaError as exc:
        return _err(exc)


@router.get("/asha/patients/{patient_id}/report", response_class=HTMLResponse)
async def patient_growth_report(patient_id: str, worker=Depends(require_asha)):
    """The patient's saved growth report: every visit, both eyes, photos and mm over time."""
    try:
        return HTMLResponse(await run_in_threadpool(lambda: svc.growth_report_html(str(worker["id"]), patient_id)))
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/patients/{patient_id}/send-report")
async def send_patient_report(patient_id: str, body: ReferRequest, worker=Depends(require_asha)):
    """Send the growth report to an eye doctor (nearest unless doctor_id is given)."""
    try:
        return await run_in_threadpool(lambda: svc.send_growth_report(worker, patient_id, body.doctor_id))
    except AshaError as exc:
        return _err(exc)


@router.post("/asha/screenings/{screening_id}/refer")
async def refer_screening(screening_id: str, body: ReferRequest, worker=Depends(require_asha)):
    try:
        return await run_in_threadpool(lambda: svc.send_referral(screening_id, worker, doctor_id=body.doctor_id, trigger="manual"))
    except AshaError as exc:
        return _err(exc)


@router.get("/asha/dashboard")
async def asha_dashboard(worker=Depends(require_asha)):
    return await run_in_threadpool(svc.dashboard, str(worker["id"]))


@router.get("/asha/eye-doctors")
async def asha_eye_doctors(
    lat: float | None = None, lon: float | None = None, worker=Depends(require_asha),
):
    lat = lat if lat is not None else worker.get("latitude")
    lon = lon if lon is not None else worker.get("longitude")
    return await run_in_threadpool(lambda: svc.nearest_eye_doctors(lat, lon, limit=5))


# --- doctor inbox -------------------------------------------------------------


@router.get("/eye-referrals")
async def eye_referrals(doctor_id: str):
    return await run_in_threadpool(svc.doctor_referrals, doctor_id)


@router.get("/eye-referrals/{referral_id}/screening")
async def eye_referral_screening(referral_id: str, doctor_id: str):
    rows = await run_in_threadpool(svc.doctor_referrals, doctor_id)
    ref = next((r for r in rows if r["id"] == referral_id), None)
    if not ref:
        raise HTTPException(status_code=404, detail="Referral not found")
    try:
        s = await run_in_threadpool(lambda: svc.get_screening(ref["screening_id"], doctor_id=doctor_id))
    except AshaError as exc:
        return _err(exc)
    s["referral"] = ref
    return s


@router.get("/eye-referrals/{referral_id}/report", response_class=HTMLResponse)
async def eye_referral_report(referral_id: str, doctor_id: str):
    """Exactly the report this doctor was sent (growth report or single screening)."""
    try:
        return HTMLResponse(await run_in_threadpool(lambda: svc.referral_report_html(referral_id, doctor_id)))
    except AshaError as exc:
        return _err(exc)


@router.put("/eye-referrals/{referral_id}")
async def eye_referral_update(referral_id: str, body: ReferralUpdate):
    try:
        return await run_in_threadpool(lambda: svc.update_referral(referral_id, body.doctor_id, body.status, body.doctor_note))
    except AshaError as exc:
        return _err(exc)
