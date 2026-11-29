# API contract v3 (additive)

Frontend builds against this file and `docs/mock_response_v3.json`. **Nothing existing is renamed or removed**: every field
the current `/api/demo/analyze` returns is still returned with the same meaning. v3 only *adds* fields and *optional* request parameters.

Status of each number is marked: **provisional** = fitted on one validation fold, will be refreshed; the field names will not change.

## Endpoint

`POST /api/demo/analyze` (multipart/form-data, public, stateless, nothing stored)

| Field | Required | Values | Meaning |
|---|---|---|---|
| `image` | yes | JPG/PNG, <= 12 MB | the eye photo |
| `mode` | no | `validated` (default) \| `assisted` \| `shadow` | **Vision-centre / eye-camp / demo flow sends `validated`** (slit-lamp or anterior-segment camera). **ASHA phone flow sends `assisted`** (promoted by the pre-registered S4 rule: C3 lesion detector, S4 AUC 0.85). `shadow` remains available. The server never guesses the camera. |
| `exposure_band` | no | `low` \| `high` | from the questionnaire sun-exposure score (drives re-screen interval) |
| `previous_mm` | no | number | encroachment (mm) at the previous visit, to compute `growth_mm` |
| `blurred_vision` | no | `true` \| `false` | questionnaire answer, used by the priority rules |
| `eye_side` | no | `left` \| `right` | which eye was photographed: turns LimbusScan's clock position into nasal / temporal |
| `symptoms` | no | comma list: `redness,irritation,watering,growth_noticed` | a suspected early lesion with symptoms gets `monitor_3m` instead of `monitor` |

The ASHA screening response will carry the same block of new fields (same names, same meaning) once the frontend agrees where to read it;
until then they are on `/api/demo/analyze` only.

## Unchanged fields (still returned as today)
`ok`, `retake`, `quality{status, issues[]}`, `verdict{code,label,confidence,note}`, `pterygium_probability`, `flag_threshold`,
`probabilities`, `grading{grade, encroachment_mm, fraction_to_pupil, side, refer, referable_mm}`, `images{photo, segmentation, heatmap}`,
`model{test_auc, segmenter_iou, domain_note}`, `elapsed_ms`, `timings_ms`.

## New fields

| Field | Type | Meaning |
|---|---|---|
| `deployment_mode` | `"validated"` \| `"assisted"` \| `"shadow"` | echo of the request `mode` |
| `phone_ai` | object \| null | assisted mode only: `{detector: "C3", score, thresholds{review, refer}, flag: "refer" \| "review" \| "not_flagged", validation{external_set, auc, auc_ci95, s4_at_review, s4_at_refer}}` |
| `deployment_notice` | string \| null | text to show next to the result. `null` when validated. In shadow: **"AI estimate (not yet validated on phone photos), sent for doctor review."** |
| `trust` | `{passed: bool, reasons: string[], ood_score: number, ood_threshold: number, provisional: true}` | trust gate. `passed=false` means *cannot assess, retake*. `reasons` are human-readable. `ood_score` = energy of the classifier logits (higher = less like the training photos); fails above `ood_threshold` |
| `eye_crop` | `{method: "mediapipe" \| "passthrough", iris_radius_px: number \| null}` | whether the eye was localised and cropped before analysis. `passthrough` = used as is |
| `p_calibrated` | number 0-1 | temperature-scaled P(pterygium). **provisional** (one validation fold, slit-lamp photos only) |
| `thresholds` | `{review: number, refer: number, provisional: true}` | calibrated operating points: `p >= review` = suspected, `p >= refer` = confident |
| `mm` | number \| null | encroachment onto the cornea, mm (null if no lesion measured) |
| `mm_borderline` | bool | `|mm - 2.5| <= 0.5` (measurement cannot separate "refer" from "monitor" here) |
| `consistency` | `{status: "ok" \| "disagree", detail: string}` | classifier vs segmenter agreement |
| `growth_mm` | number \| null | `mm - previous_mm`; null without `previous_mm` |
| `growth_is_real` | bool \| null | growth above measurement repeatability (**provisional 0.5 mm** until `repeatability.json` exists) |
| `exposure_band` | `"low"` \| `"high"` \| null | echo of the request |
| `tier` | string (table below) | **the decision actually used.** In shadow mode: `retake` if the trust gate fails, otherwise `doctor_review` |
| `tier_label` | string | display text for `tier` |
| `next_visit` | string | follow-up interval for `tier` |
| `reasons` | string[] | top reasons for the tier, display as bullet points |
| `ai_tier_estimate` | string | the tier the rules give from the AI result alone. Equal to `tier` when validated. In shadow it is logged and compared with doctor labels, never acted on |

| `case_id` | string (shadow mode only) | random id of the logged shadow case; send it back with the doctor's label (see Shadow endpoints). Absent in `validated` mode |

| `mm_method` | `"grading_circle"` \| null | which measurement `mm` comes from (the validated grading). There is ONE mm value in the response |
| `limbus_scan` | object \| null | LimbusScan (only when the eye passed the trust gate): `clock_position` (photo orientation, 12 = top, 3 = right), `side` (`nasal` \| `temporal` \| `superior` \| `inferior` \| null without `eye_side`), `angular_extent_deg`, `profile_relative_every_10deg` (36 values, 0..1: SHAPE of the lesion around the limbus, not mm), `strip_png` (unwrapped limbus), `overlay_png` (clock face on the photo with the lesion head and the one mm value; null if no lesion crosses the limbus), `legend`, `limbus` (fitted ellipse) |

**LimbusScan shows where and how wide, never a second mm number.** Its robust limbus fit halves the limbus error against expert outlines (0.42 -> 0.21 mm), but its own depth definition reads about 0.66 mm shallower than the validated grading that the 2.5 mm referral line uses, so the app shows and acts on the grading mm only. Depth-profile chart (frontend): plot `profile_relative_every_10deg` around the clock (shape only).

### Tiers (first matching rule wins; `ai_tier_estimate` always uses these rules)

| # | Condition | `tier` | `tier_label` | `next_visit` |
|---|---|---|---|---|
| 1 | trust gate fails | `retake` | Retake / cannot assess | now |
| 2 | `mm > 3.0` OR grade >= 2 OR `growth_is_real` OR (`blurred_vision` and suspected) | `refer` | Refer | per local referral pathway (teleophthalmology / district hospital) |
| 3 | `mm_borderline` OR `consistency.status == "disagree"` OR (suspected and LimbusScan `side == "temporal"`: pterygium is usually nasal) | `doctor_review` | Doctor review | after doctor review |
| 4 | suspected, `mm < 2.0`, and (`exposure_band == "high"` or any `symptoms`) | `monitor_3m` | Monitor (3 months) | 3 months |
| 5 | suspected, `mm < 2.0` | `monitor` | Monitor | 6 months |
| 6 | not suspected, `exposure_band == "high"` | `rescreen_12m` | Re-screen in 12 months | 12 months |
| 7 | not suspected | `routine` | Routine | routine |

"Suspected" = `p_calibrated >= thresholds.refer`, **or** `p_calibrated >= thresholds.review` **and** the segmenter outlined a growth on the cornea (a weak classifier signal alone is not enough: the review threshold flags about a third of healthy eyes).
Photo decides *is it there and how big*; the questionnaire only changes follow-up timing.

`consistency.status == "disagree"` when the classifier is confident (`>= refer`) but no growth was outlined, or when a growth >= 2.0 mm was outlined but the classifier is below `review`.

## Assisted mode (phone path, default for ASHA)
C3 (YOLO lesion confidence) passed the pre-registered external test (S4 AUC 0.85, CI 0.81-0.89; docs/results/q4_s4_report.json). Its thresholds were
chosen WITHOUT S4 (held-out phone-style photos) and at them S4 sensitivity is 69% (review) / 55% (refer), so the phone AI **flags but never clears**:
`flag == "refer"` -> `tier: refer` (a doctor confirms) · `flag == "review"` -> priority `doctor_review` · `not_flagged` -> routine `doctor_review`.
Show `deployment_notice` (it states the validation and that a doctor confirms). Retake rules are the same as everywhere.

## Shadow endpoints (phone path)
Shadow mode logs the AI estimate silently (no image, no personal data, only `case_id`, tier, score) so it can be compared with the doctor's label.

`POST /api/demo/feedback` JSON `{"case_id": "...", "doctor_label": "pterygium" | "not_pterygium" | "unsure", "note": "optional, max 200 chars"}`
-> `{"ok": true}`. 404 for an unknown `case_id`, 422 for a bad label. The latest label per case wins.

`GET /api/demo/shadow-stats` -> `{mode, n_cases_logged, n_with_doctor_label, n_unsure, agreement: {n_scored, tp, fn, fp, tn, sensitivity|specificity|ppv|overall_agreement: {value, low, high}}, ai_suspected_means: [tiers], promotion_rule, promoted: false}`
(`value/low/high` are a point estimate and 95% Wilson interval, `null` until there are cases). Use it for a live "agreement so far" counter. "AI suspected" means the AI-alone tier was `refer`, `doctor_review`, `monitor` or `monitor_3m`; cases whose AI-alone tier was `retake` are not scored.

## Frontend rules
1. Show `deployment_notice` whenever it is not null (shadow badge).
2. Show `tier_label` + `reasons` + `next_visit` as the main result. Keep showing the existing overlays.
3. `trust.passed == false` -> show the retake screen with `trust.reasons`; do not show a verdict.
4. In shadow mode never present the AI result as a diagnosis; `tier` is already `doctor_review` or `retake`.
5. Do not hard-code thresholds or tier names beyond the enum above; read `thresholds` and `tier_label` from the response.

## Behaviour notes (as implemented)
- `retake` is now also `true` when the trust gate fails for any reason (including "unlike the training photos" and "not a single round eye"), not only for quality failures. `verdict` is `null` then, as before.
- Eye cropping runs **only in `shadow` mode** (phone). In `validated` mode `eye_crop.method` is always `passthrough`: cropping slit-lamp photos lowered accuracy.
- When a crop was made, `images.photo`, `images.segmentation` and `images.heatmap` show the cropped eye, so the overlays line up.
- Blur: `validated` fails only on real blur (sharpness < 4; slit-lamp photos never measured below 4.4). `shadow` keeps the stricter phone threshold (< 12).
- Shadow mode, eye found by the localiser but cornea not outlined by the segmenter: a warning (`eye_found`, level `warn`), size not measured, `tier` stays `doctor_review`.

## Known issues (as of this push)
- Calibration, `thresholds` and the trust-gate threshold are **provisional** (one slit-lamp validation fold; the sealed test fold was report-only).
- The non-eye check is a geometry rule (cornea outline must be one round blob), tested on **two** non-eye photos plus the held-out eyes. It will be replaced by a trained eye detector.
- A subtle early pterygium can be missed (1 of 32 on the held-out set scored 0.009 and got `routine`).
- Small lesions (< 2.0 mm) get `monitor`, by design.
- Phone photos: see the limits below.

## Provisional / known limits (do not hide these in the UI copy)
- Calibration and the trust-gate threshold come from one validation fold of slit-lamp photos.
- Detection is validated on slit-lamp photographs only. On phone-style photos external AUC was about 0.5-0.6 (see `docs/results/domain_shift.png`), which is why phone input runs in shadow mode.
- Eye localisation finds a face in only some phone photos; otherwise the photo passes through unchanged.
