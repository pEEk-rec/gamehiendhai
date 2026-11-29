# Frontend integration for the live demo (LimbusScan, tiers, shadow mode)

Everything below is **returned by the backend**. The frontend renders it and never recomputes it. Field reference:
[`contracts.md`](contracts.md). Real example responses (generated from the pipeline, not typed): [`mock_response_v3.json`](mock_response_v3.json).

## 0. Ground rules (nothing hardcoded)
1. **Text comes from the API:** `tier_label`, `reasons[]`, `next_visit`, `deployment_notice`, `trust.reasons[]`, `limbus_scan.legend`. Don't write your own wording for these.
2. **Logic stays on the server:** never compute tiers, thresholds or "refer / not refer" in the frontend. Thresholds (`thresholds`) are informational.
3. **Style by enum, not by text.** Colour badges from `tier`:
   `refer` = red · `doctor_review` = amber · `monitor`, `monitor_3m` = yellow · `rescreen_12m`, `routine` = green · `retake` = grey.
4. **One mm value:** show `mm` (with "borderline" when `mm_borderline` is true). LimbusScan never shows a second mm number.
5. **Phone modes:** whenever `deployment_notice` is not null, show it as a banner. In `assisted` mode (ASHA default) the decision is `tier`
   (refer / doctor review / retake) and `phone_ai.flag` gives the queue priority; in `shadow` mode `tier` is doctor review or retake. Never present
   `ai_tier_estimate` or `pterygium_probability` as a diagnosis on phone photos.
6. **Images are data URIs:** put them straight into `<img src>`. Any image field can be `null`; hide that panel when it is.
7. **Pick demo photos from the API** (`GET /api/demo/testset` + `GET /api/demo/testset/image/{id}`), not from files baked into the frontend.

## 1. Run it
- Backend: `cd backend && FOLLOW_UP_CRON_ENABLED=false .venv/Scripts/python -m uvicorn main:app --port 8000` (see `DEMO.md`).
- Optional, for phone photos: `pip install -r backend/requirements-eyecrop.txt` (eye localisation; without it photos pass through unchanged).

## 2. Endpoints
| Endpoint | Used by |
|---|---|
| `POST /api/demo/analyze` (multipart: `image`, `mode`, `eye_side`, `symptoms`, `exposure_band`, `previous_mm`, `blurred_vision`) | vision-centre / demo page |
| `POST /asha/screenings` (unchanged) | ASHA flow: the response now also has **`v3`** = the same object as above (without `images`) |
| `POST /api/demo/feedback` `{case_id, doctor_label: pterygium \| not_pterygium \| unsure, note?}` | doctor's label on a shadow case |
| `GET /api/demo/shadow-stats` | live "agreement so far" counter |
| `GET /api/demo/performance` | model numbers panel |
| `docs/figures/manifest.json` + `docs/figures/*.png` | model-card page (copy the folder into the frontend's public assets at build time) |

## 3. Where to show what

### A. Vision-centre / demo page (`frontend/app/(marketing)/demo/page.tsx`)
Request: `mode=validated` (slit-lamp / anterior-segment camera), `eye_side` (left / right select), `symptoms` (checkboxes:
`redness, irritation, watering, growth_noticed`, sent comma-separated), optional `exposure_band`.

Layout, top to bottom:
1. **Result card:** `tier` badge with `tier_label` · `next_visit` · `reasons[]` as bullets.
2. **Measurement row:** `mm` (+ "borderline" tag), `grading.grade` if present.
3. **LimbusScan panel (the demo moment):**
   - main image `limbus_scan.overlay_png`: clock face on the eye, arrow at the lesion head, label "2.6 mm 3 o'clock nasal" (built by the server)
   - below it `limbus_scan.strip_png`: the unwrapped limbus, read left to right as clock hours (caption = `limbus_scan.legend`)
   - **depth-profile chart:** a polar (clock-face) or line chart of `limbus_scan.profile_relative_every_10deg` (36 values, 0..1, starting
     at 12 o'clock, clockwise). It shows *shape and extent*, so label the axis "relative depth", not mm
   - chips: `clock_position` o'clock · `side` (nasal / temporal; hidden when null) · `angular_extent_deg`°
4. **Explanation tabs:** `images.segmentation` (lesion outline) and `images.heatmap` (where the model looked).
5. **Retake state:** if `retake` is true, replace 1–4 with a retake card listing `trust.reasons[]` and `quality.issues[].message`.

### B. ASHA flow (`frontend/app/(asha)/asha/screen/page.tsx`, `frontend/components/asha/result.tsx`)
- Add to the screening payload: `symptoms: string[]`, and optionally `deployment_mode` (`"assisted"` = phone default; `"validated"` only
  in a slit-lamp clinic; `"shadow"` to log silently). `eye` is already sent and becomes the nasal / temporal side.
- On the result screen read `screening.v3`:
  - banner: `v3.deployment_notice` (assisted / shadow mode)
  - queue priority: `v3.phone_ai.flag` (`refer` > `review` > `not_flagged`) for the doctor's worklist
  - decision: `v3.tier_label` + `v3.reasons[]` + `v3.next_visit`
  - LimbusScan: `v3.limbus_scan.overlay_png` / `strip_png` in the report going to the doctor
  - keep `v3.case_id`: the doctor's label is sent back with it
- If `v3` is `null` (analysis failed), show the existing result screen unchanged.

### C. Doctor inbox / referral packet
Show photo + `limbus_scan.overlay_png` + `strip_png` + `mm` + `side` + `reasons`. Three buttons:
**Pterygium · Not pterygium · Unsure**, each calls `POST /api/demo/feedback` with the case's `case_id`.

### D. Live agreement counter (demo moment 3)
Poll `GET /api/demo/shadow-stats` every few seconds:
- show `n_with_doctor_label` and `agreement.overall_agreement` (`value`, `low`..`high`, a 95% interval)
- while a value is `null`, show "not enough labelled cases yet"
- show `promotion_rule` as the small print: the phone path stays in shadow mode until validated.

### E. Model-card page
Render every entry of `docs/figures/manifest.json` (`title` as heading, `caption` underneath, then the image). Show `pending` items as
"in progress". Re-copy the folder after each `make_figures.py` run so slides and app show the same numbers.

## 4. Three live moments (demo script)
| Moment | What to do | What appears (all from the API) |
|---|---|---|
| 1. Vision centre | pick a held-out slit-lamp photo via `/api/demo/testset`, `mode=validated`, eye side set | tier badge + reasons + mm + LimbusScan overlay and strip |
| 2. Refuse | upload a non-eye or blurred photo | retake card with `trust.reasons` |
| 3. ASHA phone | screening in the ASHA flow (assisted) | assisted banner, AI flag (refer / priority review), doctor confirms with the feedback buttons, agreement counter updates |

## 5. Show these limitations (from the API, not hardcoded)
`deployment_notice` (phone not validated), `model.domain_note`, `thresholds.provisional`, `trust.provisional`.
LimbusScan's temporal-location rule only runs when the eye side is known, and it only routes the case to a doctor.
