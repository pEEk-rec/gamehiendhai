"""
The 120 held-out slit-lamp demo photos through the REAL pipeline (analyze_bytes, validated mode) -> ml/v3/preds/testset120_validated.csv
with tier, trust result + reasons, energy, calibrated score, mm and grade. Run with the backend venv:

  cd backend && FOLLOW_UP_CRON_ENABLED=false .venv/Scripts/python ../ml/v3/run_testset.py [mode]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "ml/v3"))
from PIL import Image  # noqa: E402

from app.api.demo_endpoints import analyze_bytes  # noqa: E402
from app.services import eye_screening_service as svc  # noqa: E402
from app.services import v3_decision  # noqa: E402
from preds import save_preds  # noqa: E402

mode = sys.argv[1] if len(sys.argv) > 1 else "validated"
T = ROOT / "backend/app/demo_testset"
rows = []
for it in json.loads((T / "manifest.json").read_text())["items"]:
    data = (T / "images" / f"{it['id']}.jpg").read_bytes()
    r = analyze_bytes(data, {"mode": mode})
    a = svc.analyze_image(Image.open(T / "images" / f"{it['id']}.jpg").convert("RGB"))  # raw logits even when the gate says retake
    g = a.get("grading") or {}
    classes = ["other", "pinguecula", "pterygium"]
    rows.append({"id": f"SLID:{it['id']}", "source": "SLID", "label": it["label"], "fold": it["fold"], "variant": f"demo_testset_{mode}", "model": "A",
                 "raw_score": r.get("pterygium_probability"), "p_cal": v3_decision.p_calibrated(a["raw_logits"], classes), "tier": r["tier"],
                 "trust_passed": r["trust"]["passed"], "trust_reasons": " | ".join(r["trust"]["reasons"]), "energy": a.get("energy"),
                 "mm": g.get("encroachment_mm") if g.get("pterygium_found") else None, "grade": g.get("grade"), "eye_crop": r["eye_crop"]["method"],
                 "extra": r["ai_tier_estimate"]})
print(save_preds(f"testset120_{mode}", rows), len(rows))
