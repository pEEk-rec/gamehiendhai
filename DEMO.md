# Live demo: pterygium screening

No database or sign-in needed. Two terminals, from the repo root.

**Terminal 1 - backend (port 8000)**
```powershell
cd backend
$env:FOLLOW_UP_CRON_ENABLED="false"
.venv\Scripts\python -m uvicorn main:app --port 8000
```
(First time only: `py -3.11 -m venv .venv`, `.venv\Scripts\python -m pip install -r requirements.txt`, and `copy .env.example .env`.)

**Terminal 2 - frontend (port 3000)**
```powershell
cd frontend
npm ci            # first time only
npm run dev
```
The look of every existing page is unchanged. Needs internet once for the Google fonts (Jost, Cormorant). If the page
returns a 500 and the log says `next/font/google ... exactly one entry`, the font download timed out: just restart
`npm run dev`. (`npx next dev --webpack` runs without the fonts but then the typography differs.)

Open **http://localhost:3000/demo**: pick a held-out sample, upload a photo, or use the live camera.

- API: `POST /api/demo/analyze` (public, stateless, nothing stored). Health: `GET /api/demo/health`.
- Live camera works on `http://localhost` (browsers block the camera on other plain-http hosts).
- Models: `backend/app/ml_models` (EfficientNet-B2 classifier + U-Net/EfficientNet-B3 segmenter). Scores in `scor.md`.
- Verdict: P(pterygium) >= 0.5 "Pterygium detected"; between the flag threshold (0.05) and 0.5 "Possible - refer for review";
  below that "No pterygium detected" (confidence = 1 - P).
- Known limits: trained on slit-lamp photos, so phone/webcam photos are untested. One sample (`hard-case-missed`) is a real
  miss on purpose.
