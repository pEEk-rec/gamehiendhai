"""
Slide visuals for the judging deck (P1-P6), same style as make_figures.py (1920x1080, takeaway titles, colour-blind-safe palette).
Numbers come from docs/results/*.json and model configs; the galleries are REAL outputs of the analysis pipeline (analyze_bytes).
Run with the backend venv (it calls the pipeline):

  cd backend && FOLLOW_UP_CRON_ENABLED=false .venv/Scripts/python ../ml/v3/make_slide_visuals.py
Adds P1-P6 to docs/figures/ and to docs/figures/manifest.json (make_figures.py keeps them when it rewrites the manifest).
"""
from __future__ import annotations

import base64
import csv
import io
import json
import sys
import textwrap
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.api.demo_endpoints import analyze_bytes  # noqa: E402
from app.services import shadow_log  # noqa: E402

RES, OUT = ROOT / "docs/results", ROOT / "docs/figures"
BLUE, ORANGE, AQUA, MAGENTA, GRAY, INK, SUB, GRID = "#257de0", "#f47230", "#00b894", "#ee7fac", "#9c9c9c", "#191919", "#666666", "#ececec"
TIER_COL = {"refer": "#ec4647", "doctor_review": "#f2a600", "monitor": "#f2c94c", "monitor_3m": "#f2c94c", "rescreen_12m": "#00b894", "routine": "#00b894", "retake": GRAY}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15, "axes.spines.top": False, "axes.spines.right": False})
MAN: list[dict] = []


def j(n): return json.loads((RES / n).read_text())


def fig_t(title: str, sub: str = ""):
    fig = plt.figure(figsize=(19.2, 10.8), dpi=100, facecolor="white")
    w = textwrap.fill(title, 66); n = len(w.splitlines())
    fig.text(0.04, 0.965, w, fontsize=26, weight="bold", color=INK, va="top", linespacing=1.15)
    if sub: fig.text(0.04, 0.965 - 0.052 * n - 0.012, textwrap.fill(sub, 150), fontsize=15, color=SUB, va="top", linespacing=1.2)
    return fig


def save(fig, fid, title, caption, sources, credit=""):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.text(0.04, 0.02, "Sources: " + ", ".join(sources) + (("   |   " + credit) if credit else ""), fontsize=11, color=SUB)
    fig.savefig(OUT / f"{fid}.png", dpi=100, facecolor="white"); plt.close(fig)
    MAN.append({"id": fid, "file": f"{fid}.png", "title": title, "caption": caption, "sources": sources, "generated": time.strftime("%Y-%m-%d %H:%M")})
    print("wrote", fid, "-", title)


def box(ax, x, y, w, h, title, body, col, fc="white"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008", fc=fc, ec=col, lw=3))
    ax.text(x + 0.012, y + h - 0.03, title, fontsize=17, weight="bold", color=INK, va="top")
    ax.text(x + 0.012, y + h - 0.09, body, fontsize=15, color=SUB, va="top", linespacing=1.35)


def arrow(ax, a, b):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=24, color=GRAY, lw=2.2))


def uri_img(u: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(u.split(",", 1)[1]))).convert("RGB")


# ------------------------------------------------------------------ P1 architecture
def p1():
    gate, meta = j("eye_gate_calibration.json"), json.loads((ROOT / "backend/app/ml_models/pterygium_image_models.json").read_text())["classifier"]["metrics"]
    q4, limb, rows = j("q4_s4_report.json"), j("limbus_eval.json"), list(csv.DictReader(open(ROOT / "ml/v3/preds/testset120_validated.csv")))
    npt = [r for r in rows if r["label"] != "pterygium"]
    stages = [
        ("1  Capture", "phone or slit-lamp photo\nASHA app / vision centre", BLUE),
        ("2  Localise", f"YOLO eye detector\neye found in 97.6% of\nunseen phone photos", BLUE),
        ("3  Trust gate", f"quality + eye gate + shape\nkeeps {gate['real_eye_kept_pct']:.0f}% of real eyes,\nlets {gate['non_eye_accepted_pct']}% of non-eyes in", ORANGE),
        ("4  Detect", f"slit-lamp: AUC {meta['auc_pterygium_vs_rest']:.2f}\nphone (C3): AUC {q4['decision']['candidate_s4_auc']:.2f}\non a sealed external set", BLUE),
        ("5  Measure", f"segmenter + LimbusScan\nlimbus error halved vs\nexpert outlines ({limb['max_mm_vs_expert_limbus']['robust_mae_mm']:.2f} mm)", AQUA),
        ("6  Track", "growth vs previous visit\n(mm change, provisional\nrepeatability 0.5 mm)", AQUA),
        ("7  Prioritise", f"rule table -> one tier\n{sum(r['tier'] in ('refer', 'doctor_review') for r in npt)} of {len(npt)} healthy held-out\nphotos sent onward", MAGENTA),
        ("8  Explain", "clock-face overlay, strip,\nreasons in plain words,\ndoctor feedback loop", MAGENTA),
    ]
    title = "Eight stages from a photo to a referral decision, each with its own measured check"
    fig = fig_t(title, "Top row: is this a usable eye photo and is there a pterygium? Bottom row: how big, is it growing, what to do, and why. Every number is measured on held-out data.")
    ax = fig.add_axes([0.03, 0.06, 0.94, 0.76]); ax.axis("off"); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    W, H = 0.215, 0.30
    for i, (t, b, c) in enumerate(stages):
        row, col = divmod(i, 4); x = 0.01 + col * 0.25; y = 0.60 if row == 0 else 0.12
        box(ax, x, y, W, H, t, b, c)
        if col < 3: arrow(ax, (x + W, y + H / 2), (x + 0.25, y + H / 2))
    arrow(ax, (0.01 + 3 * 0.25 + W / 2, 0.60), (0.01 + W / 2, 0.12 + H))
    save(fig, "P1_architecture", title, "The pipeline with the measured check behind each stage.",
         ["docs/results/eye_gate_calibration.json", "pterygium_image_models.json", "q4_s4_report.json", "limbus_eval.json", "preds/testset120_validated.csv"])


# ------------------------------------------------------------------ P2 deployment modes
def p2():
    q4, c3, cv = j("q4_s4_report.json"), j("phone_c3_thresholds.json"), j("s4_indomain_cv.json")
    meta = json.loads((ROOT / "backend/app/ml_models/pterygium_image_models.json").read_text())["classifier"]["metrics"]
    a = c3["s4_report_only"]["at_review"]
    cols = [
        ("Validated", "vision centre · eye camp · district hospital\nslit-lamp / anterior-segment camera",
         f"AI decides the tier:\nrefer · doctor review · monitor · routine\n\nEvidence: sealed test AUC {meta['auc_pterygium_vs_rest']:.2f}\n(95% CI {meta['auc_ci95'][0]:.2f}-{meta['auc_ci95'][1]:.2f})", BLUE),
        ("Assisted (ASHA default)", "village · ASHA worker's phone",
         f"AI FLAGS, a doctor confirms:\nhigh score -> refer, else doctor review.\nAI never clears anyone.\n\nEvidence: sealed Brazilian phone set\nAUC {q4['decision']['candidate_s4_auc']:.2f}; at the chosen threshold\nsensitivity {a['sens']:.0%}, specificity {a['spec']:.0%}", ORANGE),
        ("Shadow (logging)", "any new camera or population",
         f"AI runs silently; every case goes\nto a doctor; the doctor's label is\nlogged next to the AI estimate.\n\nPromotion only after an external\ntest passes (0.80 line)", GRAY),
    ]
    title = "Three deployment modes: the AI only acts where it has been validated"
    fig = fig_t(title, "The mode is set by the camera and setting, never guessed by the model. The phone path was promoted from shadow to assisted after passing a pre-registered external test.")
    ax = fig.add_axes([0.03, 0.06, 0.94, 0.76]); ax.axis("off"); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    for i, (t, who, what, c) in enumerate(cols):
        x = 0.01 + i * 0.33
        ax.add_patch(FancyBboxPatch((x, 0.12), 0.31, 0.78, boxstyle="round,pad=0.008", fc="white", ec=c, lw=4))
        ax.text(x + 0.015, 0.86, t, fontsize=24, weight="bold", color=INK, va="top")
        ax.text(x + 0.015, 0.77, who, fontsize=15, color=SUB, va="top", linespacing=1.3)
        ax.text(x + 0.015, 0.62, what, fontsize=17, color=INK, va="top", linespacing=1.4)
    ax.text(0.5, 0.04, f"Next: every doctor-confirmed phone photo becomes local training data (in-domain experiment: {cv['c2_final_zero_shot_same_photos_auc_ci95'][0]:.2f} -> {cv['fine_tuned_oof_auc_ci95'][0]:.2f} with ~270 local photos).",
            ha="center", fontsize=14, color=SUB)
    save(fig, "P2_deployment_modes", title, "Validated, assisted and shadow modes: who uses each, what the AI may do, and the evidence behind it.",
         ["q4_s4_report.json", "phone_c3_thresholds.json", "s4_indomain_cv.json", "pterygium_image_models.json"])


# ------------------------------------------------------------------ P3 LimbusScan gallery (real pipeline outputs)
def p3():
    T = ROOT / "backend/app/demo_testset/images"
    ids = ["slid_1640", "slid_1646", "slid_2599"]
    res = [(i, analyze_bytes((T / f"{i}.jpg").read_bytes(), {"mode": "validated"})) for i in ids]
    res = [(i, r) for i, r in res if r.get("limbus_scan") and r["limbus_scan"].get("overlay_png")]
    title = "LimbusScan: where the growth crosses the limbus, how far, and at which clock position"
    fig = fig_t(title, "Real outputs of the analysis pipeline on held-out slit-lamp photos. Top: clock-face overlay with the one validated mm value. Bottom: the limbus unwrapped from 12 o'clock clockwise (red = lesion).")
    n = len(res)
    for k, (i, r) in enumerate(res):
        x0 = 0.03 + k * (0.94 / n); w = 0.94 / n - 0.02
        a1 = fig.add_axes([x0, 0.36, w, 0.44]); a1.imshow(uri_img(r["limbus_scan"]["overlay_png"])); a1.axis("off")
        a2 = fig.add_axes([x0, 0.17, w, 0.17]); a2.imshow(uri_img(r["limbus_scan"]["strip_png"])); a2.axis("off")
        fig.text(x0, 0.13, f"{r['tier_label']}", fontsize=17, weight="bold", color=TIER_COL.get(r["tier"], INK))
        fig.text(x0, 0.085, textwrap.fill(r["reasons"][0], 58), fontsize=12, color=SUB, va="top")
    save(fig, "P3_limbusscan_gallery", title, "LimbusScan overlays and unwrapped strips on held-out slit-lamp photos, with the tier the pipeline gave.",
         ["/api/demo/analyze on backend/app/demo_testset (held-out SLID)", "limbus_eval.json"], credit="Photos: SLID dataset (held-out test fold)")


# ------------------------------------------------------------------ P4 what the system refuses (real pipeline outputs)
def p4():
    T = ROOT / "backend/app/demo_testset/images"
    good = Image.open(T / "slid_1640.jpg").convert("RGB")
    blur = good.filter(ImageFilter.GaussianBlur(6))
    small = Image.new("RGB", good.size, tuple(int(v) for v in np.asarray(good).reshape(-1, 3).mean(0))); sm = good.resize((int(good.width * 0.4), int(good.height * 0.4)))
    small.paste(sm, ((good.width - sm.width) // 2, (good.height - sm.height) // 2))
    flower = Image.open(ROOT / "ml/.venv_mp/Lib/site-packages/sklearn/datasets/images/flower.jpg").convert("RGB")
    pool = [r for r in csv.DictReader(open(ROOT / "ml/data/phone_pool/clean_index_phone.csv", encoding="utf-8")) if r["keep"] == "1" and r["label"] == "pterygium" and r["set"] == "mongta"]
    phone = Image.open(ROOT / "ml/data/phone_pool/x" / pool[0]["file"]).convert("RGB")
    cases = [("Not an eye", flower, "validated"), ("Blurred", blur, "validated"), ("Eye too small in the frame", small, "validated"),
             ("Good slit-lamp photo", good, "validated"), ("ASHA phone photo", phone, "assisted")]
    title = "It refuses what it cannot judge, and says why: refusals come with a reason the ASHA worker can act on"
    fig = fig_t(title, "Real pipeline outputs. The eye gate keeps 98% of real eyes and accepts 0.7% of unseen non-eye photos; the eye-size check refuses the small-eye photos the stress test showed the model misreads.")
    for k, (lab, im, mode) in enumerate(cases):
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=92)
        r = analyze_bytes(buf.getvalue(), {"mode": mode})
        x0 = 0.03 + k * 0.19
        a = fig.add_axes([x0, 0.36, 0.175, 0.42]); a.imshow(im); a.axis("off")
        a.set_title(lab, fontsize=15, color=INK, loc="left")
        fig.text(x0, 0.32, r["tier_label"], fontsize=17, weight="bold", color=TIER_COL.get(r["tier"], INK), va="top")
        why = (r["trust"]["reasons"] or r["reasons"])[0]
        fig.text(x0, 0.27, textwrap.fill(why, 30), fontsize=12, color=SUB, va="top")
        if mode == "assisted":
            fig.text(x0, 0.12, f"assisted mode · AI flag: {(r.get('phone_ai') or {}).get('flag')}", fontsize=12, color=ORANGE, va="top")
    if shadow_log.LOG.exists(): shadow_log.LOG.unlink()
    save(fig, "P4_trust_gate_gallery", title, "What the trust gate refuses and accepts, with the reason returned to the user.",
         ["/api/demo/analyze", "eye_gate_calibration.json", "stress_test_v3gate.json"],
         credit="Phone photo: SE_Mongta (Roboflow, kmutt-ajmwi), CC BY 4.0. Flower: scikit-learn sample image. Slit-lamp: SLID held-out")


# ------------------------------------------------------------------ P5 data flywheel
def p5():
    cv, q4 = j("s4_indomain_cv.json"), j("q4_s4_report.json")
    title = f"The data flywheel: ~270 local phone photos lifted accuracy from {cv['c2_final_zero_shot_same_photos_auc_ci95'][0]:.2f} to {cv['fine_tuned_oof_auc_ci95'][0]:.2f}"
    fig = fig_t(title, "Every phone screening a doctor confirms becomes a labelled local photo. The in-domain experiment (5-fold CV inside the Brazilian set) shows what that data is worth; it is not an external result.")
    ax = fig.add_axes([0.03, 0.08, 0.52, 0.72]); ax.axis("off"); ax.set_xlim(-1.6, 1.6); ax.set_ylim(-1.3, 1.3); ax.set_aspect("equal")
    nodes = [("ASHA photographs\nthe eye", 90), ("AI flags\n(assisted mode)", 0), ("Doctor confirms\n(feedback button)", -90), ("Labelled local data\n-> retrain, re-test", 180)]
    cols = [BLUE, ORANGE, MAGENTA, AQUA]; pts = []
    for (t, a), c in zip(nodes, cols):
        x, y = np.cos(np.radians(a)), np.sin(np.radians(a)); pts.append((x, y))
        ax.add_patch(FancyBboxPatch((x - 0.42, y - 0.17), 0.84, 0.34, boxstyle="round,pad=0.02", fc="white", ec=c, lw=3))
        ax.text(x, y, t, ha="center", va="center", fontsize=15, color=INK)
    for i in range(4):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % 4]
        ax.add_patch(FancyArrowPatch((x1 * 0.7 + x2 * 0.3, y1 * 0.7 + y2 * 0.3), (x1 * 0.3 + x2 * 0.7, y1 * 0.3 + y2 * 0.7), connectionstyle="arc3,rad=-0.25", arrowstyle="-|>", mutation_scale=26, color=GRAY, lw=2.5))
    a2 = fig.add_axes([0.62, 0.14, 0.34, 0.62])
    bars = [("photo statistics\nonly", q4["stats_only_probe_within_S4"], None, GRAY), ("no local data\n(C2 zero-shot)", *cv["c2_final_zero_shot_same_photos_auc_ci95"][:1], cv["c2_final_zero_shot_same_photos_auc_ci95"], BLUE),
            ("+ ~270 local\nphone photos", cv["fine_tuned_oof_auc_ci95"][0], cv["fine_tuned_oof_auc_ci95"], AQUA)]
    for k, (lab, v, c95, col) in enumerate(bars):
        a2.bar(k, v, color=col, width=0.6)
        if c95: a2.plot([k, k], [c95[1], c95[2]], color=INK, lw=1.5, marker="_", ms=14)
        a2.text(k, (c95[2] if c95 else v) + 0.015, f"{v:.2f}", ha="center", fontsize=16, color=INK)
    a2.set_xticks(range(3), [b[0] for b in bars], fontsize=13); a2.set_ylim(0.4, 1.05); a2.set_ylabel(f"AUC on the Brazilian phone set (n={cv['n']}, {cv['n_pos']} pterygium)")
    a2.axhline(0.5, color=SUB, ls=(0, (4, 3)), lw=1.2); a2.grid(axis="y", color=GRID); a2.set_axisbelow(True)
    save(fig, "P5_data_flywheel", title, "How doctor-confirmed phone photos feed back into the model, with the measured value of local data.", ["s4_indomain_cv.json", "q4_s4_report.json"])


# ------------------------------------------------------------------ P6 key numbers
def p6():
    meta = json.loads((ROOT / "backend/app/ml_models/pterygium_image_models.json").read_text())["classifier"]["metrics"]
    q4, cv, gate, limb, camp, pool = j("q4_s4_report.json"), j("s4_indomain_cv.json"), j("eye_gate_calibration.json"), j("limbus_eval.json"), j("camp_simulation.json"), j("phone_pool_audit.json")
    cr = camp["camps"]["rural adults 40+ (13.2%)"]
    ext = list(csv.DictReader(open(ROOT / "ml/data/external/clean_index.csv"))); pl = list(csv.DictReader(open(ROOT / "ml/data/phone_pool/clean_index_phone.csv", encoding="utf-8")))
    tot = len(ext) + len(pl); rej = sum(r["keep"] != "1" for r in ext) + sum(r["keep"] != "1" for r in pl)  # same count as figure H2
    tiles = [(f"{meta['auc_pterygium_vs_rest']:.2f}", "AUC on held-out slit-lamp photos", f"95% CI {meta['auc_ci95'][0]:.2f}-{meta['auc_ci95'][1]:.2f}, {meta['test_pterygium']} positives", BLUE),
             (f"{q4['decision']['candidate_s4_auc']:.2f}", "AUC on a sealed external phone set", "pre-registered, opened once; leak-checked", ORANGE),
             (f"{cv['fine_tuned_oof_auc_ci95'][0]:.2f}", "with ~270 local phone photos", f"in-domain CV; {cv['c2_final_zero_shot_same_photos_auc_ci95'][0]:.2f} without them", AQUA),
             (f"{gate['real_eye_kept_pct']:.0f}% / {gate['non_eye_accepted_pct']}%", "real eyes kept / non-eyes let in", f"eye gate on {gate['non_eyes']['n']} unseen non-eye photos", MAGENTA),
             (f"{limb['max_mm_vs_expert_limbus']['robust_mae_mm']:.2f} mm", "limbus error vs expert outlines", f"was {limb['max_mm_vs_expert_limbus']['baseline_mae_mm']:.2f} mm before LimbusScan's fit", AQUA),
             (f"~{cr['referred_to_hospital'][0]:.0f} / ~{cr['missed_by_AI_(point,low,high)'][0]:.0f}", "real cases referred / missed", "per 1,000 adults at 13% prevalence (slit-lamp path)", BLUE),
             (f"{100 * rej / tot:.0f}%", f"of {tot:,} public images rejected", "copies, duplicates, overlaps, no label (audit)", GRAY),
             ("0", "photo cleared by the phone AI alone", "assisted mode flags; a doctor confirms", ORANGE)]
    title = "The numbers behind CareSync Eye"
    fig = fig_t(title, "Model results are measured on data the model never trained on: slit-lamp = internal sealed test (upper bound for clinic photos); phone = external and pre-registered; local data = in-domain experiment.")
    for k, (big, lab, small, col) in enumerate(tiles):
        r_, c_ = divmod(k, 4); x = 0.04 + c_ * 0.235; y = 0.47 - r_ * 0.38
        ax = fig.add_axes([x, y, 0.215, 0.32]); ax.axis("off"); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
        ax.add_patch(FancyBboxPatch((0.01, 0.01), 0.98, 0.98, boxstyle="round,pad=0.01", fc="white", ec=col, lw=3))
        ax.text(0.07, 0.72, big, fontsize=38, weight="bold", color=INK, va="center")
        ax.text(0.07, 0.40, textwrap.fill(lab, 26), fontsize=15, color=INK, va="center")
        ax.text(0.07, 0.15, textwrap.fill(small, 34), fontsize=12, color=SUB, va="center")
    save(fig, "P6_key_numbers", title, "Key results on one slide.", ["pterygium_image_models.json", "q4_s4_report.json", "s4_indomain_cv.json", "eye_gate_calibration.json", "limbus_eval.json", "camp_simulation.json", "phone_pool_audit.json"])


def main():
    for fn in (p1, p2, p3, p4, p5, p6):
        try: fn()
        except Exception as e: print("FAILED", fn.__name__, type(e).__name__, e)
    mp = OUT / "manifest.json"; m = json.loads(mp.read_text())
    m["figures"] = [f for f in m["figures"] if not f["id"].startswith("P")] + MAN
    mp.write_text(json.dumps(m, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
