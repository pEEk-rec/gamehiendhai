# Handoff: what changed in the ML backend, and what to use now

Branch: `feat/v2-models-live-demo`. **Pull at or after commit `48620ea`.** Commit `9e91a15` had a bug where every `/api/demo/analyze`
call failed to serialise; it is fixed from `48620ea` on.

## TL;DR
- **No model files need to be sent.** Every production model is in the repo under `backend/app/ml_models/` and runs **on the server**
  (ONNX Runtime). `git pull` is enough. The frontend loads no ONNX model.
- **The backend decides everything.** The frontend sends the photo (+ a few form fields) and renders what comes back. Field reference:
  [`contracts.md`](contracts.md). Where to show what: [`FRONTEND_LIVE_DEMO.md`](FRONTEND_LIVE_DEMO.md). Real example responses:
  [`mock_response_v3.json`](mock_response_v3.json).
- **All changes are additive.** Old endpoints and fields are unchanged; new fields were added next to them.

## 1. Models in use right now (all in `backend/app/ml_models/`)
| File | What it does | Used for |
|---|---|---|
| `pterygium_classifier.onnx` | EfficientNet-B2 classifier ("model A"), P(pterygium) | **slit-lamp** photos (validated mode) |
| `pterygium_segmenter.onnx` | U-Net, cornea / pupil / lesion outline | measurement (mm, grade), LimbusScan, overlays |
| `eye_detector_640.onnx` | YOLO eye + lesion detector (round 2) | **eye gate** (refuses non-eye / too-small eye), **eye crop** for phone photos, and the **phone pterygium detector ("C3")** |
| `calibration.json` | temperature + review / refer thresholds for model A | tiers in validated mode (provisional) |
| `eye_gate.json` | eye-score threshold + minimum eye size per mode | trust gate |
| `phone_assisted.json` | C3 thresholds + its external validation | tiers in **assisted** mode (phones) |
| `pterygium_risk_model.json` | questionnaire risk model | risk band (unchanged) |
| `pterygium_image_models.json` | model metadata and metrics | performance panel |
| `mediapipe/face_landmarker.task` | old eye-crop fallback | only if the YOLO detector is missing (not needed) |

**Do not use** (experiments, kept out of the app): G2, G3 segmenter, C2 classifier, `eye_detector_320` (deleted). Their results are
in `docs/results/`, their weights stay on the ML laptop.

## 2. What changed (in order)
1. **v3 decision layer** on `POST /api/demo/analyze`: `tier` (refer / doctor review / monitor / routine / retake), `reasons`,
   `next_visit`, calibrated probability, trust gate, borderline band, consistency check.
2. **Deployment modes** (request field `mode`):
   - `validated`: slit-lamp / vision centre. AI decides the tier. Evidence: sealed test AUC 0.98.
   - **`assisted`**: phone photos, **ASHA default**. Promoted after the pre-registered external test (Brazilian phone set, AUC 0.85).
     The phone AI **flags** (`phone_ai.flag`: refer / review / not_flagged); a doctor confirms; **nobody is cleared by AI**.
   - `shadow`: AI runs silently, everything goes to a doctor (for new cameras / populations).
3. **Trust gate**: quality checks + YOLO eye gate (no eye -> retake; eye too small -> "move closer") + shape check + energy score.
   Refusals come with reasons in `trust.reasons`.
4. **LimbusScan** (`limbus_scan` field): clock-face overlay on the photo (`overlay_png`), unwrapped limbus strip (`strip_png`),
   clock position, nasal / temporal `side` (needs `eye_side`), angular extent, relative depth profile. **One mm value only** (`mm`).
5. **Context from the form**: `eye_side` (left / right), `symptoms` (redness, irritation, watering, growth_noticed),
   `exposure_band`, `previous_mm`, `blurred_vision`.
6. **Shadow / assisted logging + doctor feedback**: `case_id` in phone responses, `POST /api/demo/feedback`,
   `GET /api/demo/shadow-stats` (live agreement counter).
7. **ASHA flow**: `POST /asha/screenings` now also returns `v3` = the same object as above (assisted mode by default; send
   `"deployment_mode": "validated"` in the payload only at a slit-lamp clinic). If `v3` is `null`, show the old result screen.

## 3. Run it
```powershell
git pull
cd backend
.venv\Scripts\python -m pip install -r requirements.txt     # onnxruntime, numpy, pillow are already in here
$env:FOLLOW_UP_CRON_ENABLED="false"
.venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000
```
(`requirements-eyecrop.txt` / MediaPipe is optional and not needed while `eye_detector_640.onnx` is present.)

## 4. Check it works (2 minutes)
```bash
# slit-lamp, validated: expect "tier": "refer" and a "limbus_scan" object
curl -s -F image=@backend/app/demo_testset/images/slid_1640.jpg -F mode=validated -F eye_side=right http://localhost:8000/api/demo/analyze | head -c 600
# any non-eye photo: expect "tier": "retake" and "No eye found in the photo..."
curl -s -F image=@some_non_eye.jpg -F mode=validated http://localhost:8000/api/demo/analyze | head -c 400
# phone mode: expect "deployment_mode": "assisted", a "phone_ai" object and a "case_id"
curl -s -F image=@a_phone_eye_photo.jpg -F mode=assisted http://localhost:8000/api/demo/analyze | head -c 600
curl -s http://localhost:8000/api/demo/shadow-stats
```

## 5. Rules for frontend changes
- Render text from the API (`tier_label`, `reasons`, `next_visit`, `deployment_notice`, `trust.reasons`, `limbus_scan.legend`); colour by the
  `tier` value. Never compute tiers or thresholds in the frontend.
- Show `deployment_notice` whenever it is not null. On phone photos never present `ai_tier_estimate` or `pterygium_probability` as a diagnosis.
- Demo photos: pick them from `GET /api/demo/testset` (+ `/api/demo/testset/image/{id}`), not from files copied into the frontend.
- Model-card page / slides: `docs/figures/manifest.json` + `docs/figures/*.png` (titles and captions included).

## 6. Do not change by hand
Thresholds and model configs in `backend/app/ml_models/*.json` are produced by scripts in `ml/v3/` from held-out data
(`calibrate_prod.py`, `calibrate_eye_gate.py`, `calibrate_phone_c3.py`). Editing them by hand breaks the numbers on the slides.
Ask the ML side instead.

## 7. Prompt to give your Claude Code
> Pull `feat/v2-models-live-demo` (at or after `48620ea`). Read `docs/HANDOFF_FOR_TEAMMATES.md`, `docs/FRONTEND_LIVE_DEMO.md` and
> `docs/contracts.md`; use `docs/mock_response_v3.json` for real response shapes. Integrate the v3 fields into the demo page
> (`frontend/app/(marketing)/demo/page.tsx`) and the ASHA result screen (`frontend/components/asha/result.tsx`, reading `screening.v3`),
> following FRONTEND_LIVE_DEMO.md section 3: tier badge coloured by `tier`, reasons, `next_visit`, the `deployment_notice` banner, the LimbusScan
> overlay + strip + relative depth chart, the retake card from `trust.reasons`, doctor feedback buttons calling `POST /api/demo/feedback` with
> `case_id`, and the live counter from `GET /api/demo/shadow-stats`. Add `eye_side` and `symptoms` to the requests (and `mode=assisted` for phone
> photos). Do not hardcode any text, threshold or tier logic, and do not edit backend files or `backend/app/ml_models/*`.
