# CareSync Eye: final build plan (night of 28→29 Nov 2026)

Read fully before coding. Planning decisions are made; Claude Code sessions implement them.
Golden rules: the **laptop demo is primary**; the phone version is a secondary demo layer. **We (ML) own the backend
and the models; teammates own the frontend.** We change the backend only *additively* (new response fields, never
renamed/removed ones) and hand over models + JSON artifacts + a contract. The only training tonight is the
**GPU queue in §4b**, which runs in the background with fixed acceptance criteria; everything else is
pre-processing, post-processing, calibration, evaluation. Each task has an owner session, owned
files, an acceptance test and a kill rule. No output after its time box → drop it and keep the fallback.

---

## 0. The one-paragraph solution (what we say on stage)
An ASHA worker photographs the eye with a phone. **Capture assist** makes sure the photo is usable. The system
**finds and normalises the eye**, refuses inputs it can't trust, **detects pterygium vs look-alikes**,
**measures how far it has grown onto the cornea (mm)**, combines that with the person's **sun-exposure risk**,
compares with the **previous visit** to measure growth, and sorts the person into a clear action:
*Urgent referral / Refer / Monitor in 6 months / Routine re-screen / Retake*. Every decision comes with a
visual reason. Eye camps get a **data-quality report + ranked worklist**; district hospitals get a **referral
packet**. It runs on a laptop and, as the demo highlight, **offline on a phone**.

## 1. Final architecture (v3 = v2 models + robust pipeline around them)

| # | Stage | What it does | New tonight? |
|---|---|---|---|
| 0 | **Capture assist** | live checks: blur, brightness, glare, eye present & big enough; picture prompts ("closer", "use torch at the side", "look toward your ear") | NEW (frontend) |
| 1 | **Eye localisation & normalisation** | MediaPipe Face Landmarker (iris landmarks) → crop & rescale the eye to a SLID-like close-up; iris radius = second mm ruler. Fallback: image already a close-up → use as is | NEW |
| 2 | **Trust gate** | quality checks + out-of-distribution score (energy score from classifier logits) + ensemble disagreement + "cornea found" from segmenter → else *Retake / Cannot assess* | NEW (logic) |
| 3 | **Detection** | EfficientNet-B2 (frozen) + flip test-time augmentation → **temperature-calibrated** P(pterygium); two thresholds picked on **validation** fold | NEW (calibration) |
| 4 | **Measurement** | U-Net-B3 (frozen) → **robust cornea ellipse fit** (ignore contour points touching the lesion) → mm, grade; **borderline band** ±0.5 mm around 2.5 mm | improve `pterygium_grading.py` |
| 5 | **Consistency check** | classifier vs segmenter disagree (e.g. high score but nothing crosses the limbus) → *Uncertain → doctor review* | NEW (rule) |
| 6 | **Risk (separate role, not fused into diagnosis)** | risk model fixed with a single **sun-exposure score**. The photo decides *is it there and how big*; the questionnaire decides *how often to re-screen, how fast to follow up, who to screen first at a camp* | NEW |
| 7 | **Progression** | growth in mm vs last visit; "real change" only if > measured repeatability; early lesions → **Monitor (re-photo in 6 months)**, not hospital | NEW (logic) |
| 8 | **Priority & explanation** | rule table (below) → tier + top reasons + overlay; three audience views | update |
| E | **Edge** | INT8/FP16 ONNX + onnxruntime-web PWA, offline queue; same pipeline stages 0-5, 8 in browser | NEW (demo layer) |

**Why no probabilistic fusion:** no public dataset has an eye photo *and* the questionnaire for the same person,
and the risk model is weak (AUC 0.64). Mixing it into the diagnosis would blur a strong photo result with a weak
prior. So modalities get **separate jobs** (decision-level combination in the rule table): photo → diagnosis &
size; questionnaire → re-screen interval, follow-up speed, camp pre-screening queue. True multimodal fusion needs
paired field data, which the app will collect (roadmap).

### Priority rule table (Stage 8)
| Condition (first match wins) | Tier | Action |
|---|---|---|
| Trust gate fails | **Retake / Cannot assess** | retake with prompts; if still failing → refer for in-person check |
| mm ≥ 2.5 (outside borderline) OR measured growth > repeatability OR grade ≥ 2 OR blurred vision + suspected | **Refer (priority by calibrated score & mm)** | teleophthalmology / district hospital |
| Borderline band OR classifier–segmenter disagreement | **Doctor review** | send packet for remote review |
| Suspected, mm < 2.5, no growth | **Monitor** | re-photograph in 6 months; UV protection advice |
| Suspected, mm < 2.5, no growth, **high exposure** | **Monitor (3 months)** | shorter follow-up; side-shielded sunglasses advice |
| Not suspected, high exposure risk | **Re-screen 12 months** | protection advice |
| Not suspected, low risk | **Routine** | – |

## 2. Data plan

| Data | Use | Status |
|---|---|---|
| SLID (2,617 imgs, folds 0-4) | frozen models; fold 1 = calibration/thresholds; fold 0 = all test numbers | ready |
| SAM pseudo-masks (129) | segmentation reference | ready |
| ICMR CSV (9,860 adults 40+) | risk model + sun-exposure score + field-data-quality example | **teammate who trained risk model has the CSV** |
| **Phone field set (NEW, collect now)** | the only real phone evidence: retake rate, out-of-distribution rate, false-positive rate on healthy eyes, crop success | team collects, see protocol |
| Degraded SLID test fold ("phone-simulated") | stress test: AUC vs blur / low light / JPEG / glare / framing | generated by script |
| Demo held-out set (120 imgs) | live demo | ready |

### Phone field set protocol (humans, 01:30–02:30, parallel to coding)
- 5–6 consenting volunteers (team/friends), both eyes, **2 different phones** (one mid-range Android if possible).
- Per eye: (a) close-up with phone torch held at the side (~45°), (b) close-up indoor light, (c) half-face framing,
  (d) one deliberately bad photo (blurred or dark). ≈ 40–60 photos.
- Save to `ml/data/phone_field/<phone>_<person>_<eye>_<condition>.jpg` + `labels.csv`
  (person_id, eye, condition, phone, label = normal unless known otherwise).
- Never commit these photos; delete after the event. Honest limitation: **no phone pterygium positives**.

## 3. Evaluation suite (one script → one JSON → all result slides)
`ml/v3/evaluate.py` writes `backend/app/ml_models/eval/v3_results.json` + PNG figures in `docs/results/`:
1. Detection on test fold: AUC + CI, calibrated two-tier operating points (picked on val), Brier before/after calibration
2. Measurement: IoU, mm MAE, grade agreement, **robust-fit vs old fit**
3. **Repeatability**: same-eye SLID pairs (same group, both pterygium) → coefficient of repeatability (±mm) → defines "real growth"
4. **Stress test**: AUC vs severity for 5 phone-style corruptions; % of failing images caught by trust gate
5. **Selective prediction**: risk–coverage curve (abstain on least-trusted X%)
6. **Explanation check**: % of heat-map mass inside lesion mask (pointing score) on test pterygium
7. **Phone field set**: retake rate, OOD rate, false-positive rate, eye-crop success rate (normals only)
8. Risk model: AUC old vs new (sun-exposure score), dose-response by quintile
9. Edge: model size, latency (laptop/phone), INT8 vs FP32 AUC and parity diff

## 4. Parallel work: ML sessions + frontend team
**Before any session plans:** `git fetch --all`, read `git log --oneline -40 origin/main` and the current
`frontend/services/asha-api.ts`, `frontend/components/asha/result.tsx`, `frontend/app/(marketing)/demo/page.tsx`,
and write a 15-line summary of what the frontend already calls and renders into `docs/frontend_state.md`. Plans must
start from that file, not from assumptions.
Run each session in its **own git worktree/branch**; owned files only; integrate at 04:30.
**Frontend team (teammates):** builds against `docs/contracts.md` + `docs/mock_response_v3.json` (Session B writes
both by 02:00); owns capture-assist UI, result screen, camp view, model card page, referral packet (old Session C list).

### Step 0, everyone, 01:30–01:50: freeze contracts (Session B writes `docs/contracts.md`)
- `backend/app/ml_models/calibration.json`: `{temperature, val_prior, thresholds:{refer, review}, energy_threshold, ood_note}`
- `backend/app/ml_models/repeatability.json`: `{coef_repeatability_mm, n_pairs}`
- `/api/demo/analyze` and screening response additions: `trust:{passed, reasons[], ood_score}`, `eye_crop:{method, iris_radius_px}`,
  `p_calibrated`, `ensemble_spread`, `mm`, `mm_borderline`, `consistency`, `growth_mm`, `exposure_band`, `next_visit`, `tier`, `reasons[]`
- `v3_results.json` keys as in §3

### Session A: ML evaluation & calibration (`ml/v3/*`, `docs/results/*`, the two JSONs above)
1. Temperature scaling + two thresholds on fold 1 now; **switch to G1 out-of-fold predictions (folds 1-4) when G1 finishes**; energy-score threshold (95 % of in-distribution kept)
2. Repeatability pairs + coefficient
3. Stress test + risk–coverage + pointing score
4. Phone field set evaluation (after photos arrive)
5. `evaluate.py` producing §3
- Accept: re-running `evaluate.py` from scratch reproduces the JSON; no number uses fold 0 for tuning.
- Kill: pointing score and risk–coverage are optional; calibration + thresholds + stress test are mandatory.

### Session B: backend pipeline (`backend/app/services/*`, new `eye_localize.py`)
1. `eye_localize.py`: MediaPipe Face Landmarker iris → crop/rescale; fallback passthrough; returns method + iris radius
2. Trust gate (quality + energy + cornea found), flip test-time augmentation, calibrated tiers (read calibration.json)
3. Robust ellipse fit + borderline band in `pterygium_grading.py`
4. Consistency rule, growth vs repeatability, exposure band → follow-up interval, priority table (§1) → `tier` + `reasons`
5. Risk model: retrain with sun-exposure score (needs ICMR CSV; else keep current and drop the backwards coefficient from explanations)
- Accept: unit tests on 10 demo images (close-up, half-face phone photo, bad photo, non-eye image) give sensible tiers; old endpoints unchanged.
- Kill: MediaPipe crop not working by 03:30 → passthrough + capture assist enforces close-ups.

### Session C (teammates' list, not ours): frontend (`frontend/app/(asha)/*`, `components/asha/*`, new camp & model-card pages)
1. Capture assist in the camera component (in-browser blur/brightness/glare checks + picture prompts; shutter gated)
2. Result screen: tier colour, one-line reason, overlay, mm ± repeatability, uncertainty/"doctor review" state
3. **Camp view**: select a day/village → field data-quality report (missing/implausible answers, duplicate person, wrong-eye, retake rate per worker) + ranked worklist
4. **Model card page**: reads `v3_results.json` (detection, measurement, stress, phone set, limitations)
5. Referral packet in doctor inbox: photo, overlay, mm, growth, exposure, uncertainty
- Accept: full flow ASHA → camp → doctor works on laptop with seeded data. Kill: camp view falls back to a static report from a script.

### Session D: edge PWA (`frontend/app/(marketing)/demo/*` or new `/field`, `frontend/public/models/*`, `ml/v3/export_edge.py`)
1. Quantise (INT8 dynamic; FP16 fallback); measure AUC on test fold vs FP32
2. onnxruntime-web inference + JS preprocessing; **parity test on 20 images (max |Δp| < 1e-3)**
3. Stages 0, 2, 3, 4 (no occlusion heat-map; overlay instead) in browser; IndexedDB queue + sync
4. Service worker offline cache; HTTPS hosting (Vercel/Netlify static) for camera
- Accept: on a real phone in airplane mode, photo → tier in < 5 s; parity test passes.
- Kill at 03:30: if parity fails, phone uses the laptop server over Wi-Fi; show size/latency/AUC table as "edge-ready".

### Humans
- 01:30–02:30 collect phone field set; 02:30 hand to Session A
- Teammate with ICMR CSV → Session B task 5
- 03:00 onward: slides skeleton (§6); 05:30 rehearse on the actual phone

## 4b. GPU training queue (runs in background on the RTX 4050 while sessions work)
| Job | What | Why it raises quality | Accept if | ≈ time |
|---|---|---|---|---|
| G1 | **Classifier 4-fold CV on folds 1-4** (same recipe as v2), fold 0 stays sealed | thresholds + temperature from **~130 out-of-fold positives instead of 33** (fixes the 0.05 threshold); **4-model ensemble** = better accuracy + disagreement = uncertainty signal | ensemble test AUC ≥ single model − 0.005 and OOF thresholds stable | ~2 h |
| G2 | Classifier fine-tune with **stronger phone augmentation** (glare spots, vignetting, perspective, low light, heavier JPEG) on G1 folds | robustness on stress test | stress-test AUC at medium severity improves ≥ 0.02 with clean AUC drop ≤ 0.005 | ~1 h (only if G1 done by 03:30) |
| G3 | Segmenter: none tonight | IoU gains are uncertain and slow; measurement improvements come from robust ellipse fit | – | – |
Rules: jobs write to `ml/v3/runs/<job>/`; nothing replaces production models unless its acceptance test passes in
`evaluate.py`. Laptop demo uses the ensemble; phone uses one model.

## 5. Timeline (adjust to final-presentation time)
| Time | Milestone |
|---|---|
| 01:30–01:50 | contracts frozen; worktrees created; photo collection starts |
| 01:50–04:30 | Sessions A–D build in parallel (checkpoints at 02:45 and 03:30: kill rules applied) |
| 04:30–05:15 | integrate B+C+D with A's JSONs; run `evaluate.py` once more |
| 05:15 | **code freeze**; only bug fixes after this |
| 05:15–06:30 | slides from `docs/results/*`; demo dry-run ×2 (laptop + phone in airplane mode) |

## 6. Demo & slide flow (natural end-to-end, ~6 min)
1. Problem (PS numbers) → who uses it (ASHA, eye camp, district hospital)
2. **Data quality**: SLID audit (duplicates, sorted-filename trap, SAM QC) + field data-quality checks
3. Architecture: Capture → Localise → Trust → Detect → Measure → Track → Prioritise → Explain
4. **Live, phone in airplane mode**: ASHA captures (capture assist), result tier + reason + overlay
5. Laptop: camp worklist with data-quality report → doctor referral packet with growth over two visits
6. Results: AUC + CI, calibrated tiers, mm ± repeatability, stress-test curve, phone field set numbers
7. Responsible AI: abstains when unsure, look-alike handled, supports clinicians, limitations stated
8. Impact + roadmap: every confirmed referral becomes Indian phone training data; native app; prospective validation

## 7. Kept from earlier discussion, parked on purpose (Q&A only)
- Kept: SAM weak supervision, grouped split, LimbusScan strip (as visual only), crossing score, two-tier thresholds,
  measure-don't-refer, referral barriers, Ji/Wan robust geometry ideas, honesty about limits.
- Parked for Q&A: Melbourne formula details, sun-angle physics / Prakasam paradox, CUVAF (no association in ICMR),
  DINOv2 comparison, synthetic early lesions, strip classifier, native Android app.

## 8. Honest limitations (slide)
Slit-lamp training data; phone evidence = healthy eyes only; pterygium masks are SAM pseudo-labels; no patient IDs
in SLID (grouped proxy split); photo and questionnaire are combined by rules, not a learned model (no paired data exists);
32 test positives → wide CI.
