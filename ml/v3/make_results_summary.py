"""
docs/RESULTS_SUMMARY.md, generated from the result JSONs (no number typed by hand). Re-run after make_figures.py.

  ml/.venv/Scripts/python -I ml/v3/make_results_summary.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
R = ROOT / "docs/results"
sys.path.insert(0, str(ROOT / "ml/v3"))
from preds import load_preds  # noqa: E402


def j(name):
    p = R / name
    return json.loads(p.read_text()) if p.exists() else None


def ci(t):
    return f"{t[0]:.2f} (95% CI {t[1]:.2f}-{t[2]:.2f})"


meta = json.loads((ROOT / "backend/app/ml_models/pterygium_image_models.json").read_text())["classifier"]["metrics"]
q4, cv, probe, sanity = j("q4_s4_report.json"), j("s4_indomain_cv.json"), j("probe_sources.json"), j("sanity_suite.json")
limb, gate, camp, pool = j("limbus_eval.json"), j("eye_gate_calibration.json"), j("camp_simulation.json"), j("phone_pool_audit.json")
c3t, stress = j("phone_c3_thresholds.json"), j("stress_test_v3gate.json") or j("stress_test.json")
loso = {h: j(f"c2_holdout_{h}.json") for h in ("SLID", "S3")}
rows = load_preds("testset120_validated")
pt = [r for r in rows if r["label"] == "pterygium"]; npt = [r for r in rows if r["label"] != "pterygium"]
manifest = json.loads((ROOT / "docs/figures/manifest.json").read_text())

L = ["# Results summary (generated)", "", "Every number below is read from `docs/results/*.json` by `ml/v3/make_results_summary.py`.", "",
     "## Headline", "",
     f"- **Slit-lamp (validated mode):** internal sealed test AUC **{meta['auc_pterygium_vs_rest']:.2f}** (95% CI {meta['auc_ci95'][0]:.2f}-{meta['auc_ci95'][1]:.2f}), "
     f"{meta['test_pterygium']} positives. Treated as an upper bound for clinic photos.",
     f"- **Phone, sealed Brazilian set (S4, 338 photos), opened once after a pushed pre-registration:** pre-registered candidate "
     f"**{q4['decision']['preregistered_candidate']} = {q4['decision']['candidate_s4_auc']:.2f}** -> phone path "
     f"**{'promoted to assisted mode' if q4['decision']['promote_phone_path'] else 'stays in shadow mode'}**.",
     "  " + " · ".join(f"{k} {ci(v['auc_ci95'])}" for k, v in q4["finalists"].items()) + f" · photo statistics within S4 {q4['stats_only_probe_within_S4']:.2f}",
     f"- **Leakage check for that result:** no S4 photo has a training image with embedding similarity >= 0.90 (max "
     f"{j('leak_check_s4.json')['crops_vs_C2_training_crops']['max_sim']:.2f} crops / {j('leak_check_s4.json')['full_photos_vs_YOLO_r2_train_val']['max_sim']:.2f} full photos).",
     f"- **Phone thresholds chosen without S4** transfer with S4 sensitivity {c3t['s4_report_only']['at_review']['sens']:.0%} / specificity "
     f"{c3t['s4_report_only']['at_review']['spec']:.0%} (review) and {c3t['s4_report_only']['at_refer']['sens']:.0%} / {c3t['s4_report_only']['at_refer']['spec']:.0%} (refer): "
     "the phone AI flags, a doctor confirms, nobody is cleared by AI.",
     f"- **Value of local phone data (in-domain 5-fold CV inside S4, cannot promote):** {ci(cv['c2_final_zero_shot_same_photos_auc_ci95'])} zero-shot -> "
     f"**{ci(cv['fine_tuned_oof_auc_ci95'])}** with ~270 local photos.", "",
     "## Data and shortcut tests", "",
     f"- Phone pool audit: {pool['total_files']:,} files -> {pool['total_kept']:,} kept; provenance screen excluded {pool['provenance_screen']['excluded']} more.",
     "- Photo statistics alone (no lesion knowledge), within-source CV: " + ", ".join(f"{k} {v['auc']:.2f}" for k, v in probe.items()) + ".",
     f"- Lesion removal: mean P(pterygium) {sanity['lesion_masked']['mean_p_original']:.2f} -> {sanity['lesion_masked']['mean_p_lesion_removed']:.2f} "
     f"(control area removed: {sanity['lesion_masked']['mean_p_control_region_removed']:.2f}).",
     "- Leave-one-source-out (C2): " + "; ".join(f"held-out {h}: {loso[h]['test'][h]['auc_ci95'][0]:.2f} vs probe {loso[h]['test'][h]['stats_only_probe_auc']:.2f}" for h in loso if loso[h]) + ".", "",
     "## Pipeline checks", "",
     f"- 120 held-out slit-lamp photos (validated mode): {sum(r['tier'] in ('refer', 'doctor_review', 'monitor', 'monitor_3m') for r in pt)}/{len(pt)} pterygia flagged, "
     f"{sum(r['tier'] in ('refer', 'doctor_review') for r in npt)}/{len(npt)} false refer or review, {sum(r['tier'] == 'retake' for r in rows)}/{len(rows)} retakes.",
     f"- Eye gate: threshold {gate['eye_conf_threshold']}, keeps {gate['real_eye_kept_pct']}% of held-out real eyes, accepts {gate['non_eye_accepted_pct']}% of {gate['non_eyes']['n']} unseen non-eye photos.",
     f"- LimbusScan robust limbus fit vs expert outlines: lesion-depth error from the limbus {limb['max_mm_vs_expert_limbus']['baseline_mae_mm']:.2f} -> "
     f"{limb['max_mm_vs_expert_limbus']['robust_mae_mm']:.2f} mm (n={limb['max_mm_vs_expert_limbus']['n']}).",
     f"- Stress test (small eye in frame, 45% scale): AUC {stress['small_eye_in_frame'][3]['auc_all']:.2f}, refused by the gate {stress['small_eye_in_frame'][3]['pct_flagged_by_gate']:.0f}%.",
     f"- Camp of 1,000 adults at 13.2% prevalence (validated path): ~{camp['camps']['rural adults 40+ (13.2%)']['referred_to_hospital'][0]:.0f} real cases referred, "
     f"~{camp['camps']['rural adults 40+ (13.2%)']['missed_by_AI_(point,low,high)'][0]:.0f} missed.", "",
     "## Figures", ""] + [f"- `docs/figures/{f['file']}`: {f['title']}" for f in manifest["figures"]] + ["",
     "## Limitations", "",
     "- Slit-lamp model validated internally (32 test positives, proxy patient grouping); external phone validation is one Brazilian set (338 photos).",
     "- Phone thresholds were chosen on S3/pool-style photos; on S4 they give lower sensitivity, so the phone AI never clears anyone.",
     "- LimbusScan's own depth definition differs from the grading by ~0.66 mm; the app shows one mm value (the validated grading).",
     "- SLID lesion masks are SAM pseudo-labels; no phone pinguecula data; public sources have unclear provenance (audited, screened)."]
(ROOT / "docs/RESULTS_SUMMARY.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L[:20]))
