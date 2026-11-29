"""
What it means in a village: a camp of 1,000 adults, at the app's own prevalence figures (13.2% rural adults 40+, 20.3% coastal; ICMR).

VALIDATED path (vision centre / eye camp with a slit-lamp or anterior-segment camera): per-class rates measured on the 120 held-out
slit-lamp photos (docs: ml/v3/testset_v3_run2.json, validated mode, after the gate fixes), with Wilson 95% intervals. These are the ONLY
numbers used for the AI path.
PHONE (shadow) path: NOT simulated with accuracy. Shadow mode sends every photo that passes the trust gate to doctor review; only the
resulting workload is shown, for assumed retake rates (the phone retake rate is unmeasured).

Caveats printed with the result: the 120-image set is a stratified sample (27% pterygium); the 88 non-pterygium photos are 60 'other' + 28
pinguecula from SLID, not a village mix; 32 positives => wide intervals.

  ml/.venv/Scripts/python -I ml/v3/camp_simulation.py -> docs/results/camp_simulation.{json,md}
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
rows = json.loads((ROOT / "ml/v3/testset_v3_run2.json").read_text())["rows"]
CAMP = 1000
PREV = {"rural adults 40+ (13.2%)": 0.132, "coastal (20.3%)": 0.203}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


pt = [r for r in rows if r["label"] == "pterygium"]
npt = [r for r in rows if r["label"] != "pterygium"]
tp = Counter(r["tier"] for r in pt); fp = Counter(r["tier"] for r in npt)
ESC = {"refer"}; REVIEW = {"doctor_review"}; FLAG = {"refer", "doctor_review", "monitor", "monitor_3m"}
rate = {
    "refer_given_pterygium": wilson(sum(tp[t] for t in ESC), len(pt)),
    "review_given_pterygium": wilson(sum(tp[t] for t in REVIEW), len(pt)),
    "any_flag_given_pterygium": wilson(sum(tp[t] for t in FLAG), len(pt)),
    "retake_given_pterygium": wilson(tp["retake"], len(pt)),
    "false_refer_given_not": wilson(sum(fp[t] for t in ESC), len(npt)),
    "false_review_given_not": wilson(sum(fp[t] for t in REVIEW), len(npt)),
    "retake_given_not": wilson(fp["retake"], len(npt)),
}
out = {"counts": {"pterygium": dict(tp), "not_pterygium": dict(fp)}, "rates_95ci": {k: [round(x, 4) for x in v] for k, v in rate.items()}, "camps": {}}
md = ["# Camp simulation (1,000 adults)", "",
      "**Validated path (slit-lamp / vision centre).** Rates from 120 held-out slit-lamp photos; intervals are 95% Wilson. Point estimate [low-high].", ""]
for name, prev in PREV.items():
    cases = CAMP * prev; healthy = CAMP - cases
    def n(key, base, i):  # i: 0 point, 1 low, 2 high
        return round(base * rate[key][i], 1)
    refer = [n("refer_given_pterygium", cases, i) for i in (0, 1, 2)]
    review = [n("review_given_pterygium", cases, i) for i in (0, 1, 2)]
    flagged = [n("any_flag_given_pterygium", cases, i) for i in (0, 1, 2)]
    missed = [round(cases - flagged[0], 1), round(cases - flagged[2], 1), round(cases - flagged[1], 1)]
    false_ref = [n("false_refer_given_not", healthy, i) for i in (0, 1, 2)]
    retakes = [round(cases * rate["retake_given_pterygium"][i] + healthy * rate["retake_given_not"][i], 1) for i in (0, 1, 2)]
    tp_ref, fp_ref_hi = refer[0], false_ref[2]
    ppv_low = tp_ref / (tp_ref + fp_ref_hi) if tp_ref + fp_ref_hi else None
    out["camps"][name] = {
        "expected_pterygium_cases": round(cases, 1), "referred_to_hospital": refer, "sent_to_remote_doctor_review": review,
        "flagged_in_any_tier": flagged, "missed_by_AI_(point,low,high)": missed, "false_hospital_referrals": false_ref,
        "photos_to_retake": retakes, "refer_tier_PPV_worst_case": None if ppv_low is None else round(ppv_low, 3),
        "baseline_refer_everyone": {"hospital_referrals": CAMP, "PPV": round(prev, 3)}, "baseline_no_screening": {"missed": round(cases, 1)},
    }
    md += [f"### {name}: {round(cases)} expected pterygium cases", "",
           "| | AI (validated path) | Refer everyone | No screening |", "|---|---|---|---|",
           f"| Hospital referrals | {refer[0]} cases [{refer[1]}-{refer[2]}] + {false_ref[0]} false [0-{false_ref[2]}] | {CAMP} | 0 |",
           f"| Remote doctor review | {review[0]} [{review[1]}-{review[2]}] | - | - |",
           f"| Pterygium not flagged (missed) | {missed[0]} [{missed[1]}-{missed[2]}] | 0 | {round(cases)} |",
           f"| Photos to retake | {retakes[0]} [{retakes[1]}-{retakes[2]}] | - | - |",
           f"| Share of hospital referrals that are real | worst case {ppv_low:.0%} | {prev:.0%} | - |", ""]
md += ["**Phone path (shadow mode): workload only, accuracy not claimed.** Every photo that passes the trust gate goes to doctor review; "
       "the phone retake rate is unmeasured, so three assumptions are shown.", "", "| Assumed phone retake rate | Photos sent to doctor review (of 1,000) |", "|---|---|"]
out["phone_shadow_workload"] = {}
for rr in (0.0, 0.10, 0.25):
    out["phone_shadow_workload"][f"{int(rr * 100)}%"] = round(CAMP * (1 - rr))
    md.append(f"| {int(rr * 100)}% | {round(CAMP * (1 - rr))} |")
md += ["", "**Caveats.** 120-photo stratified sample (27% pterygium, 32 positives): intervals are wide. The 88 non-pterygium photos are SLID 'other' and pinguecula "
       "images, not a village mix; false referrals in a real camp could differ. Calibration thresholds are provisional. Not a clinical claim."]
(ROOT / "docs/results").mkdir(exist_ok=True)
(ROOT / "docs/results/camp_simulation.json").write_text(json.dumps(out, indent=2))
(ROOT / "docs/results/camp_simulation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md))
