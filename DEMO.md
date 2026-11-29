# Live demo: pterygium screening

No database or sign-in needed. Two terminals, from the repo root.

**Terminal 1 - backend (port 8000)**
```powershell
cd backend
$env:FOLLOW_UP_CRON_ENABLED="false"
.venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000
```
(First time only: `py -3.11 -m venv .venv`, `.venv\Scripts\python -m pip install -r requirements.txt`, and `copy .env.example .env`.)

**Terminal 2 - frontend (port 3000)**
```powershell
cd frontend
npm ci            # first time only
npm run dev -- -H 0.0.0.0
```
The look of every existing page is unchanged. Needs internet once for the Google fonts (Jost, Cormorant). If the page
returns a 500 and the log says `next/font/google ... exactly one entry`, the font download timed out: just restart
`npm run dev`. (`npx next dev --webpack` runs without the fonts but then the typography differs.)

Open **http://localhost:3000/demo** (also linked from the landing page: nav "Live demo" and the hero link).

Three ways in: a random image from the **held-out test set**, an upload, or a camera.

### Held-out test set (nothing hardcoded)
`backend/app/demo_testset/` holds 120 images drawn (seeded, stratified) from the **test fold** only. Rebuild/audit with
`ml\.venv\Scripts\python ml2\make_demo_testset.py`: it asserts no shared ids and no identical files with the
2,096 train/validation images. The page draws one at random, runs the models live, and reveals the true label only after
the answer. "Run on 120 held-out images" runs the detector over all of them and tallies against the labels at request time.

### Phone
- **Same Wi-Fi:** on the phone open `http://<laptop-LAN-IP>:3000/demo` (find it with `ipconfig`; allow Node/Python through the
  Windows firewall when asked). The page calls the backend on the same host automatically.
- **Camera tab -> "Take photo with phone camera"** opens the phone's rear camera (works over plain http).
  "Use webcam or iPhone as camera" is the live-camera view: it needs http://localhost or HTTPS, and on a Mac a nearby
  iPhone shows up in its camera list (Continuity Camera).

- API: `POST /api/demo/analyze` (public, stateless, nothing stored). Health: `GET /api/demo/health`.
- Live camera works on `http://localhost` (browsers block the camera on other plain-http hosts).
- Models: `backend/app/ml_models` (EfficientNet-B2 classifier + U-Net/EfficientNet-B3 segmenter). Scores in `scor.md`.
- Verdict: P(pterygium) >= 0.5 "Pterygium detected"; between the flag threshold (0.05) and 0.5 "Possible - refer for review";
  below that "No pterygium detected" (confidence = 1 - P).
- Known limits: trained on slit-lamp photos, so phone/webcam photos are untested. One sample (`hard-case-missed`) is a real
  miss on purpose.
