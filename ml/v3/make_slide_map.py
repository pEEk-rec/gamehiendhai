"""
docs/SLIDE_VISUALS.md: which figure goes on which slide, in presentation order. Takeaways are the figures' own titles from
docs/figures/manifest.json (computed from the result files), so the slide text cannot drift from the numbers.

  python ml/v3/make_slide_map.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
man = {f["id"]: f for f in json.loads((ROOT / "docs/figures/manifest.json").read_text(encoding="utf-8"))["figures"]}
SLIDES = [
    ("What we built", ["P1_architecture"], "Walk the eight stages left to right; each box carries the check that makes it trustworthy."),
    ("Data: six sources, audited before use", ["H1_data_map", "H2_audit_waterfall"], "Most public eye data was copies or duplicates; we removed them before any split, so no score leaks."),
    ("We don't trust our own AUC", ["H3_roc_internal_vs_external", "H4_shortcut_audit", "H5_loso_heatmap"],
     "Show the internal score next to the external drop, then the photo-statistics probe: a model can learn the camera instead of the disease, and we test for it."),
    ("Two thresholds, two actions", ["H6_decision_chart"], "Review catches almost everything; refer is precise. Thresholds are calibrated and provisional."),
    ("LimbusScan: measure, locate, explain", ["H10_limbus_accuracy", "P3_limbusscan_gallery", "H7_measurement_prod"],
     "Demo moment 1: a slit-lamp photo becomes a tier, the clock-face overlay and the unwrapped limbus. One mm value only."),
    ("It refuses what it cannot judge", ["P4_trust_gate_gallery", "S1_stress_test"],
     "Demo moment 2: a non-eye or blurred photo is refused with an actionable reason. The stress test shows the eye-size check now catches the framing failure."),
    ("Phones: validated, then promoted", ["H9_s4_finalists", "P2_deployment_modes"],
     "The decision rule was pushed before the sealed Brazilian set was opened; the pre-registered candidate passed. Demo moment 3: an ASHA phone photo in assisted mode, the doctor confirms, the agreement counter moves."),
    ("What it means in a village", ["H8_camp_funnel", "P6_key_numbers"], "Translate the rates into referrals and misses per 1,000 adults; then the key numbers on one slide."),
    ("Roadmap: the data flywheel", ["P5_data_flywheel"], "Every doctor-confirmed phone photo becomes local data; the in-domain experiment shows how much it is worth."),
]
L = ["# Slide visuals (generated)", "", "Figures live in `docs/figures/` (1920x1080 PNG). Takeaways below are the figures' own titles, computed from the result files.",
     "Limitations slide: use the 'Limitations' section of `docs/RESULTS_SUMMARY.md`.", ""]
for k, (name, ids, note) in enumerate(SLIDES, 1):
    L += [f"## {k}. {name}", ""]
    for i in ids:
        f = man.get(i)
        L.append(f"- `docs/figures/{i}.png`: **{f['title']}**" if f else f"- `{i}`: (missing, re-run the figure scripts)")
    L += ["", f"Say: {note}", ""]
(ROOT / "docs/SLIDE_VISUALS.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
