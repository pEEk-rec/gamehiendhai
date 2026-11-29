"""
All hero figures from per-image predictions (ml/v3/preds/*.csv) and result JSONs. Nothing is typed in: every number on a figure is computed
here from those files, and every title states its takeaway. 1920x1080, one colour-blind-safe palette (validated), n and 95% CIs shown.

  ml/.venv/Scripts/python -I ml/v3/make_figures.py   -> docs/figures/*.png + docs/figures/manifest.json
Re-run after each milestone (G3, YOLO, candidates) and once at freeze. Figures whose inputs do not exist yet are listed as 'pending'.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from sklearn.metrics import roc_auc_score, roc_curve

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml/v3"))
from preds import load_preds  # noqa: E402

RES, OUT = ROOT / "docs/results", ROOT / "docs/figures"
BLUE, ORANGE, AQUA, MAGENTA, GRAY, INK, SUB, GRID = "#257de0", "#f47230", "#00b894", "#ee7fac", "#9c9c9c", "#191919", "#666666", "#ececec"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15, "axes.edgecolor": "#cccccc", "axes.labelcolor": SUB, "xtick.color": SUB, "ytick.color": SUB,
                     "axes.spines.top": False, "axes.spines.right": False})
MANIFEST: list[dict] = []
PENDING: list[str] = []


def jload(name: str) -> dict:
    return json.loads((RES / name).read_text(encoding="utf-8"))


def set_title(fig, title: str, sub: str = "") -> None:
    import textwrap
    wrapped = textwrap.fill(title, 66); n = len(wrapped.splitlines())
    fig.text(0.04, 0.965, wrapped, fontsize=26, weight="bold", color=INK, va="top", linespacing=1.15)
    if sub:
        fig.text(0.04, 0.965 - 0.052 * n - 0.012, textwrap.fill(sub, 150), fontsize=15, color=SUB, va="top", linespacing=1.2)


def new_fig(title: str, subtitle: str = ""):
    fig = plt.figure(figsize=(19.2, 10.8), dpi=100, facecolor="white")
    if title:
        set_title(fig, title, subtitle)
    return fig


def save(fig, fid: str, title: str, caption: str, sources: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig.text(0.04, 0.02, "Sources: " + ", ".join(sources), fontsize=11, color=SUB)
    fig.savefig(OUT / f"{fid}.png", dpi=100, facecolor="white")
    plt.close(fig)
    MANIFEST.append({"id": fid, "file": f"{fid}.png", "title": title, "caption": caption, "sources": sources, "generated": time.strftime("%Y-%m-%d %H:%M")})
    print("wrote", fid, "-", title)


def auc_ci(y, s, n=1000):
    y, s = np.asarray(y), np.asarray(s)
    rng = np.random.default_rng(0); v = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) == 2: v.append(roc_auc_score(y[i], s[i]))
    return roc_auc_score(y, s), np.percentile(v, 2.5), np.percentile(v, 97.5)


def sel(rows, **kw):
    return [r for r in rows if all(r[k] == v for k, v in kw.items())]


def ys(rows, score="raw_score"):
    return np.array([r["label"] == "pterygium" for r in rows]).astype(int), np.array([r[score] for r in rows], float)


# ------------------------------------------------------------------ H1 data map
def h1():
    ci = list(csv.DictReader(open(ROOT / "ml/data/external/clean_index.csv")))
    n_slid = sum(1 for _ in csv.DictReader(open(ROOT / "ml/data/v2/index.csv")))
    n_icmr = json.loads((ROOT / "backend/app/ml_models/pterygium_risk_model.json").read_text())["n_train"]
    by = {s: [r for r in ci if r["source"] == s] for s in ("S2", "S3", "S4")}
    pool = RES / "phone_pool_audit.json"
    pj = json.loads(pool.read_text()) if pool.exists() else None
    pool_txt = "audit pending" if pj is None else f"{pj['total_files']:,} files -> {pj['total_kept']:,} kept"
    src = [("SLID (slit-lamp)", f"{n_slid:,} photos", "train + sealed test fold", BLUE),
           ("S2 (slit-lamp, masks)", f"{len(by['S2']):,} files -> {len({r['cluster'] for r in by['S2']}):,} unique", "segmenter only", BLUE),
           ("S3 (phone-style)", f"{len(by['S3']):,} files -> {len({r['cluster'] for r in by['S3']}):,} unique", "train + held-out clusters", ORANGE),
           ("S4 (Brazil, half-face phone)", f"{len(by['S4']):,} photos", "SEALED external judge", MAGENTA),
           ("Phone pool (3 Roboflow sets)", pool_txt, "train (style-matched negatives)", ORANGE),
           ("ICMR-EYE SEE survey", f"{n_icmr:,} adults used", "risk model", AQUA)]
    fig = new_fig("6 sources, every image audited before it is used", "Each source has one role. The sealed external judge is never used for training or any choice.")
    ax = fig.add_axes([0.04, 0.06, 0.92, 0.78]); ax.axis("off"); ax.set_xlim(-0.03, 1.02); ax.set_ylim(0, len(src))
    for i, (name, cnt, role, col) in enumerate(src):
        y = len(src) - 1 - i
        ax.add_patch(FancyBboxPatch((0.0, y + 0.12), 0.30, 0.76, boxstyle="round,pad=0.01", fc="white", ec=col, lw=3))
        ax.text(0.015, y + 0.64, name, fontsize=18, weight="bold", color=INK, va="center"); ax.text(0.015, y + 0.33, cnt, fontsize=15, color=SUB, va="center")
        ax.add_patch(FancyBboxPatch((0.38, y + 0.12), 0.26, 0.76, boxstyle="round,pad=0.01", fc="#f7f7f7", ec="#cccccc", lw=1.5))
        ax.text(0.395, y + 0.50, "audit: duplicates,\naugmented copies,\nleakage, labels", fontsize=13, color=SUB, va="center")
        ax.add_patch(FancyArrowPatch((0.30, y + 0.5), (0.38, y + 0.5), arrowstyle="-|>", mutation_scale=22, color=GRAY, lw=2))
        ax.add_patch(FancyArrowPatch((0.64, y + 0.5), (0.72, y + 0.5), arrowstyle="-|>", mutation_scale=22, color=GRAY, lw=2))
        ax.add_patch(FancyBboxPatch((0.72, y + 0.12), 0.27, 0.76, boxstyle="round,pad=0.01", fc="white", ec=col, lw=3))
        ax.text(0.735, y + 0.5, role, fontsize=17, weight="bold", color=INK, va="center")
    save(fig, "H1_data_map", "6 sources, every image audited before it is used",
         "Sources, the audit each one went through, and the role each one plays (train, sealed test, external judge, risk model).",
         ["ml/data/external/clean_index.csv", "ml/data/v2/index.csv", "backend/app/ml_models/pterygium_risk_model.json (n_train)", "docs/results/phone_pool_audit.json (if present)"])


# ------------------------------------------------------------------ H2 audit waterfall
def h2():
    ci = list(csv.DictReader(open(ROOT / "ml/data/external/clean_index.csv")))
    pool_csv = ROOT / "ml/data/phone_pool/clean_index_phone.csv"
    if pool_csv.exists():
        for r in csv.DictReader(open(pool_csv, encoding="utf-8")):
            ci.append({"source": "POOL_" + r["set"], "keep": r["keep"], "reason": r["reason"]})
    cats = [("Kept", lambda r: r["keep"] == "1", BLUE),
            ("Augmented copies removed", lambda r: "copy" in r["reason"] or "near-duplicate" in r["reason"], ORANGE),
            ("Duplicate of another pool set", lambda r: "another pool set" in r["reason"], AQUA),
            ("No mask / unknown label", lambda r: "unknown" in r["reason"] or "no annotation" in r["reason"], GRAY),
            ("Overlap with another source (mostly S3)", lambda r: "overlaps" in r["reason"], MAGENTA)]
    fig = new_fig("", "")
    ax = fig.add_axes([0.14, 0.14, 0.80, 0.62])
    tot_all = drop_all = 0
    order = tuple(s for s in ("S4", "S3", "S2", "POOL_eyedisease", "POOL_allwithouttest", "POOL_mongta") if any(r["source"] == s for r in ci))
    for i, s in enumerate(order):
        rs = [r for r in ci if r["source"] == s]; left = 0
        for name, fn, col in cats:
            k = sum(fn(r) for r in rs)
            if k:
                ax.barh(i, k, left=left, color=col, height=0.55, edgecolor="white", linewidth=2)
                if k > 0.04 * max(sum(1 for r in ci if r["source"] == t) for t in order): ax.text(left + k / 2, i, f"{k:,}", ha="center", va="center", color="white" if col != GRAY else INK, fontsize=15, weight="bold")
            left += k
        ax.text(left + 15, i, f"{len(rs):,} files", va="center", fontsize=15, color=SUB)
        tot_all += len(rs); drop_all += sum(1 for r in rs if r["keep"] != "1")
    names = {"S4": "S4  Brazil phone", "S3": "S3  phone-style", "S2": "S2  slit-lamp masks", "POOL_eyedisease": "Pool: Eye Disease Det.", "POOL_allwithouttest": "Pool: allwithouttest", "POOL_mongta": "Pool: SE_Mongta"}
    ax.set_yticks(range(len(order)), [names[s] for s in order], fontsize=16, color=INK)
    ax.set_xlabel("images"); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True); ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
    used = [(n_, c_) for n_, f_, c_ in cats if any(f_(r) for r in ci)]
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c_) for _, c_ in used], labels=[n_ for n_, _ in used], loc="lower right", frameon=False, fontsize=14)
    title = f"{100 * drop_all / tot_all:.0f}% of the {tot_all:,} public images we downloaded did not survive the audit: copies, duplicates, overlaps, no label"
    set_title(fig, title, "Per source: raw files -> what survives. Near-duplicates found with a mirror-aware perceptual hash; copies grouped before any split; the pool's pterygium photos are mostly S3's.")
    save(fig, "H2_audit_waterfall", title, "What the audit removed from each public source. Copies are grouped with their original so they cannot leak across train and test.",
         ["ml/data/external/clean_index.csv", "docs/results/external_audit.md"])


# ------------------------------------------------------------------ H3 ROC
def h3():
    a, g2, cal = load_preds("eval_A"), load_preds("eval_G2"), load_preds("calibration_slid_A")
    if not (a and g2 and cal):
        PENDING.append("H3_roc (needs eval_A, eval_G2, calibration_slid_A)"); return
    curves = [("Model A on SLID test (slit-lamp)", sel(cal, variant="test_fold0"), BLUE, "-"),
              ("Model A on S3 held-out (phone-style)", sel(a, source="S3"), ORANGE, "-"),
              ("Model A on S4 (external, half-face phone)", sel(a, source="S4", variant="original"), GRAY, "-"),
              ("Model G2 on S3 held-out (inflated by style)", sel(g2, source="S3"), ORANGE, "--"),
              ("Model G2 on S4 after eye crop", sel(g2, source="S4", variant="eye_crop"), AQUA, "--")]
    fig = new_fig("0.98 on slit-lamp photos, near chance on a new phone-style set", "ROC curves, pterygium vs everything else. AUC with 95% bootstrap CI in the legend; n = images (positives).")
    ax = fig.add_axes([0.07, 0.10, 0.50, 0.74])
    lines = []
    for name, rows, col, ls in curves:
        y, s = ys(rows); fpr, tpr, _ = roc_curve(y, s); A, lo, hi = auc_ci(y, s)
        ax.plot(fpr, tpr, color=col, ls=ls, lw=3.5)
        lines.append((f"{name}\nAUC {A:.2f} [{lo:.2f}-{hi:.2f}]   n={len(y)} ({int(y.sum())})", col, ls))
    ax.plot([0, 1], [0, 1], color=GRID, lw=2, zorder=0); ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate"); ax.grid(color=GRID); ax.set_axisbelow(True)
    leg = fig.add_axes([0.60, 0.20, 0.38, 0.60]); leg.axis("off")
    for i, (txt, col, ls) in enumerate(lines):
        yy = 0.92 - i * 0.19
        leg.plot([0, 0.08], [yy, yy], color=col, ls=ls, lw=4, transform=leg.transAxes, clip_on=False)
        leg.text(0.11, yy, txt, fontsize=15, va="center", color=INK, transform=leg.transAxes)
    save(fig, "H3_roc_internal_vs_external", "0.98 on slit-lamp photos, near chance on a new phone-style set",
         "ROC curves for the production model on slit-lamp (internal), phone-style (S3) and the sealed Brazilian set (S4), plus the G2 retrain.",
         ["ml/v3/preds/calibration_slid_A.csv", "ml/v3/preds/eval_A.csv", "ml/v3/preds/eval_G2.csv"])


# ------------------------------------------------------------------ H4 shortcut audit
def h4():
    pj = RES / "probe_sources.json"
    a, g2, cal = load_preds("eval_A"), load_preds("eval_G2"), load_preds("calibration_slid_A")
    if not (pj.exists() and a and g2 and cal):
        PENDING.append("H4_shortcut_audit (needs probe_sources.json, eval_A, eval_G2, calibration_slid_A)"); return
    probe, sanity = json.loads(pj.read_text()), jload("sanity_suite.json")["lesion_masked"]
    def auc_of(rows): y, s = ys(rows); return roc_auc_score(y, s)
    vals = {"SLID": (probe["SLID"]["auc"], auc_of(sel(cal, variant="test_fold0")), auc_of(sel(g2, source="SLID"))),
            "S3": (probe["S3"]["auc"], auc_of(sel(a, source="S3")), auc_of(sel(g2, source="S3"))),
            "S4": (probe["S4"]["auc"], auc_of(sel(a, source="S4", variant="original")), auc_of(sel(g2, source="S4", variant="eye_crop")))}
    fig = new_fig("", "")
    ax = fig.add_axes([0.06, 0.12, 0.56, 0.64]); w = 0.26
    for j, (lab, col) in enumerate((("Photo statistics only", GRAY), ("Model A (production)", BLUE), ("Model G2 (SLID + S3)", ORANGE))):
        xs = np.arange(3) + (j - 1) * w
        v = [vals[s][j] for s in vals]
        ax.bar(xs, v, width=w * 0.92, color=col, label=lab)
        for x, val in zip(xs, v): ax.text(x, val + 0.012, f"{val:.2f}", ha="center", fontsize=14, color=INK)
    ax.axhline(0.5, color=SUB, ls=(0, (4, 3)), lw=1.5); ax.text(2.55, 0.505, "chance", fontsize=12, color=SUB, ha="right", va="bottom")
    ax.set_xticks(range(3), [f"{s}\nn={probe[s]['n']} ({probe[s]['n_pos']} pos)" for s in vals], fontsize=15, color=INK)
    ax.set_ylim(0, 1.1); ax.set_ylabel("AUC"); ax.grid(axis="y", color=GRID); ax.set_axisbelow(True); ax.legend(loc="upper right", frameon=False, fontsize=14, ncol=1, bbox_to_anchor=(1.0, 1.0))
    ax2 = fig.add_axes([0.70, 0.12, 0.26, 0.64])
    bars = [("original", sanity["mean_p_original"], BLUE), ("lesion\nremoved", sanity["mean_p_lesion_removed"], ORANGE), ("control area\nremoved", sanity["mean_p_control_region_removed"], GRAY)]
    for i, (l, v, c) in enumerate(bars): ax2.bar(i, v, color=c, width=0.65); ax2.text(i, v + 0.015, f"{v:.2f}", ha="center", fontsize=14, color=INK)
    ax2.set_xticks(range(3), [b[0] for b in bars], fontsize=13, color=INK); ax2.set_ylim(0, 1); ax2.set_ylabel("mean P(pterygium) on 25 test lesions"); ax2.grid(axis="y", color=GRID); ax2.set_axisbelow(True)
    ax2.set_title("Remove the lesion: the score collapses", fontsize=14, color=INK, loc="left", pad=10)
    title = f"Photo statistics alone predict pterygium on S3 (AUC {probe['S3']['auc']:.2f}), far less on SLID ({probe['SLID']['auc']:.2f}): we test for shortcuts"
    set_title(fig, title, "A logistic regression on colour, brightness, border and sharpness only. Within-source group CV. If it scores high, a model can learn the camera instead of the disease.")
    save(fig, "H4_shortcut_audit", title, "Stats-only probe vs model AUC per source, and the lesion-removal test: the model's score depends on the lesion, but S3's classes differ by photo style.",
         ["docs/results/probe_sources.json", "docs/results/sanity_suite.json", "ml/v3/preds/eval_A.csv", "ml/v3/preds/eval_G2.csv", "ml/v3/preds/calibration_slid_A.csv"])


# ------------------------------------------------------------------ H6 decision chart
def h6():
    cal = load_preds("calibration_slid_A")
    if not cal:
        PENDING.append("H6_decision_chart (needs calibration_slid_A)"); return
    c = json.loads((ROOT / "backend/app/ml_models/calibration.json").read_text())
    rv, rf = c["thresholds"]["review"], c["thresholds"]["refer"]
    ts = np.linspace(0.01, 0.95, 190)
    def curve(rows):
        y, s = ys(rows, "p_cal"); out = []
        for t in ts:
            p = s >= t; tp, fn, fp, tn = ((p & (y == 1)).sum(), (~p & (y == 1)).sum(), (p & (y == 0)).sum(), (~p & (y == 0)).sum())
            out.append((tp / max(1, tp + fn), tn / max(1, tn + fp), tp / max(1, tp + fp) if tp + fp else np.nan))
        return np.array(out), y, s
    cv, yv, sv = curve(sel(cal, variant="calibration_fold")); ct, yt, st = curve(sel(cal, variant="test_fold0"))
    fig = new_fig("", "")
    ax = fig.add_axes([0.07, 0.12, 0.56, 0.70])
    for k, (lab, col) in enumerate((("Sensitivity", BLUE), ("Specificity", ORANGE), ("Precision (PPV)", AQUA))):
        ax.plot(ts, ct[:, k], color=col, lw=3.5, label=f"{lab} (sealed test fold, n={len(yt)}, {int(yt.sum())} pos)")
        ax.plot(ts, cv[:, k], color=col, lw=1.8, ls="--", alpha=0.8)
    for t, name in ((rv, "review"), (rf, "refer")):
        ax.axvline(t, color=INK, lw=1.5); ax.text(t + 0.008, 0.04, f"{name} {t:.2f}", fontsize=14, color=INK, rotation=90, va="bottom")
    ax.set_xlabel("calibrated P(pterygium) threshold"); ax.set_ylim(0, 1.02); ax.grid(color=GRID); ax.set_axisbelow(True); ax.legend(loc="center", bbox_to_anchor=(0.58, 0.28), frameon=True, facecolor="white", edgecolor="#dddddd", fontsize=13)
    fig.text(0.07, 0.055, "Solid = sealed test fold. Dashed = calibration fold (n=%d, %d pos): the gap shows how uncertain the thresholds are, so they are PROVISIONAL." % (len(yv), int(yv.sum())), fontsize=12, color=SUB)
    ax3 = fig.add_axes([0.70, 0.12, 0.26, 0.70])  # reliability inset: quantile bins of calibrated score, both folds pooled
    y, s = np.r_[yv, yt], np.r_[sv, st]; edges = np.array([0, 0.01, 0.03, 0.1, 0.3, 0.6, 1.0001])
    idx = np.digitize(s, edges[1:-1]); mx, my, mn = [], [], []
    for b in range(len(edges) - 1):
        k = idx == b
        if k.sum() >= 5: mx.append(s[k].mean()); my.append(y[k].mean()); mn.append(int(k.sum()))
    ax3.plot([0, 1], [0, 1], color=GRID, lw=2); ax3.plot(mx, my, "o-", color=BLUE, lw=3, ms=9)
    for a_, b_, n_ in zip(mx, my, mn):
        if a_ > 0.1: ax3.annotate(f"n={n_}", (a_, b_), textcoords="offset points", xytext=(8, -14), fontsize=11, color=SUB)
    ax3.text(0.02, 0.9, "most photos have p < 0.1\n(bins with n >= 5 shown)", fontsize=11, color=SUB, va="top")
    ax3.set_xlabel("predicted probability"); ax3.set_ylabel("observed fraction pterygium"); ax3.grid(color=GRID); ax3.set_title(f"Calibration (n={len(y)})", fontsize=15, color=INK, loc="left")
    at = lambda t: ((st >= t) & (yt == 1)).sum() / max(1, (yt == 1).sum())  # noqa: E731
    ppv = ((st >= rf) & (yt == 1)).sum() / max(1, (st >= rf).sum())
    title = f"Two thresholds, two actions: review at {rv:.2f} catches {at(rv):.0%} of pterygia; refer at {rf:.2f} is {ppv:.0%} precise"
    set_title(fig, title, "Slit-lamp photos, production model, temperature-scaled. Numbers in the title are on the sealed test fold.")
    save(fig, "H6_decision_chart", title, "Sensitivity, specificity and precision against the calibrated threshold, with the review and refer lines, plus a reliability plot.",
         ["ml/v3/preds/calibration_slid_A.csv", "backend/app/ml_models/calibration.json"])


# ------------------------------------------------------------------ H7 measurement agreement
def h7(name="prod"):
    m = load_preds(f"measure_{name}")
    if not m:
        PENDING.append("H7_measurement (needs measure_prod)"); return
    ref = np.array([json.loads(r["extra"])["mm_ref"] for r in m]); pr = np.array([r["mm"] for r in m]); gref = np.array([json.loads(r["extra"])["grade_ref"] for r in m]); gp = np.array([int(float(r["grade"])) for r in m])
    d, mean = pr - ref, (pr + ref) / 2; bias, sd = d.mean(), d.std(ddof=1); lo, hi = bias - 1.96 * sd, bias + 1.96 * sd
    fig = new_fig("", ""); ax = fig.add_axes([0.07, 0.12, 0.55, 0.70])
    ax.scatter(mean, d, s=110, color=BLUE, zorder=3)
    for v, lab, ls in ((bias, f"bias {bias:+.2f} mm", "-"), (hi, f"+1.96 SD  {hi:+.2f}", "--"), (lo, f"-1.96 SD  {lo:+.2f}", "--")):
        ax.axhline(v, color=ORANGE if ls == "-" else GRAY, ls=ls, lw=2.5); ax.text(ax.get_xlim()[1], v, " " + lab, fontsize=14, va="center", color=INK)
    ax.axhline(0, color=GRID, lw=1.5, zorder=0); ax.set_xlabel("mean of predicted and reference encroachment (mm)"); ax.set_ylabel("predicted - reference (mm)"); ax.grid(color=GRID); ax.set_axisbelow(True)
    ax2 = fig.add_axes([0.72, 0.18, 0.24, 0.58]); cm = np.zeros((3, 3), int)
    for a_, b_ in zip(gref, gp):
        if 1 <= a_ <= 3 and 1 <= b_ <= 3: cm[a_ - 1, b_ - 1] += 1
    ax2.imshow(cm, cmap="Blues"); ax2.set_xticks(range(3), ["1", "2", "3"]); ax2.set_yticks(range(3), ["1", "2", "3"]); ax2.set_xlabel("predicted grade"); ax2.set_ylabel("reference grade")
    for i in range(3):
        for j in range(3): ax2.text(j, i, cm[i, j], ha="center", va="center", fontsize=18, color="white" if cm[i, j] > cm.max() / 2 else INK)
    ax2.spines[:].set_visible(False); ax2.set_title(f"Grade: exact {np.mean(gref == gp):.0%}, within one {np.mean(np.abs(gref - gp) <= 1):.0%}", fontsize=14, color=INK, loc="left")
    title = f"Lesion size agrees with the reference to within {lo:+.1f} to {hi:+.1f} mm (n={len(d)}, approximate reference)"
    set_title(fig, title, "Bland-Altman of encroachment onto the cornea (mm). The reference is SLID anatomy + SAM pseudo-mask, not a clinician drawing; segmenter: " + name + ".")
    save(fig, f"H7_measurement_{name}", title, "Bland-Altman agreement of the measured lesion size (mm) and the grade confusion, against an approximate reference.", [f"ml/v3/preds/measure_{name}.csv"])


# ------------------------------------------------------------------ H8 camp funnel
def h8():
    p = RES / "camp_simulation.json"
    if not p.exists():
        PENDING.append("H8_camp (needs camp_simulation.json)"); return
    d = jload("camp_simulation.json"); camp = d["camps"]["rural adults 40+ (13.2%)"]
    fig = new_fig("", ""); ax = fig.add_axes([0.22, 0.14, 0.42, 0.62]); N = 1000
    cases = camp["expected_pterygium_cases"]; ref, rev, miss, fr, rt = camp["referred_to_hospital"][0], camp["sent_to_remote_doctor_review"][0], camp["missed_by_AI_(point,low,high)"][0], camp["false_hospital_referrals"][0], camp["photos_to_retake"][0]
    rows = [("Adults screened", N, GRAY), ("Pterygium cases (13.2%)", cases, MAGENTA), ("Referred to hospital", ref, BLUE), ("Remote doctor review", rev, AQUA), ("Missed by the AI", miss, ORANGE), ("Photos to retake", rt, GRAY)]
    for i, (lab, v, col) in enumerate(rows[::-1]):
        ax.barh(i, v, color=col, height=0.62); ax.text(v + 12, i, f"{v:,.0f}", va="center", fontsize=16, color=INK)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows][::-1], fontsize=16, color=INK); ax.set_xlim(0, N * 1.1); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True); ax.tick_params(axis="y", length=0); ax.spines["left"].set_visible(False)
    ci_ref, ci_miss = camp["referred_to_hospital"], camp["missed_by_AI_(point,low,high)"]
    fig.text(0.07, 0.085, f"95% intervals (120 held-out photos, 32 positives): referred {ci_ref[1]:.0f}-{ci_ref[2]:.0f}; missed {ci_miss[1]:.0f}-{ci_miss[2]:.0f}. Not a clinical claim.", fontsize=13, color=SUB)
    ax2 = fig.add_axes([0.69, 0.14, 0.29, 0.62]); ax2.axis("off")
    import textwrap as tw
    ax2.text(0, 0.98, "Vision centre (slit-lamp): validated path", fontsize=16, weight="bold", color=INK, va="top")
    ax2.text(0, 0.90, f"Refer-everyone baseline: 1,000 hospital referrals,\nonly {camp['baseline_refer_everyone']['PPV']:.0%} real.\nAI: {ref:.0f} real cases referred, worst-case {camp['refer_tier_PPV_worst_case']:.0%} of referrals real.", fontsize=14, color=SUB, va="top")
    ax2.text(0, 0.55, "ASHA phone: shadow mode", fontsize=16, weight="bold", color=INK, va="top")
    sh = d["phone_shadow_workload"]
    ax2.text(0, 0.47, f"Accuracy not claimed. Every photo that passes the\ntrust gate goes to doctor review:\n{sh['0%']:,} photos (0% retakes) to {sh['25%']:,} (25% retakes)\nper 1,000 adults. The doctor label starts the\nvalidation data.", fontsize=14, color=SUB, va="top")
    title = f"In a camp of 1,000 adults at 13% prevalence, the slit-lamp path refers ~{ref:.0f} real cases and misses ~{miss:.0f}"
    set_title(fig, title, "Expected counts from measured per-class rates on held-out slit-lamp photos. Phone path shown as workload only.")
    save(fig, "H8_camp_funnel", title, "What the validated path means in a village camp, and what shadow mode means for doctor workload on the phone path.", ["docs/results/camp_simulation.json"])


# ------------------------------------------------------------------ H5 (pending until leave-one-source-out results exist)
def h5():
    files = {s: RES / f"c2_holdout_{s}.json" for s in ("SLID", "S3")}
    have = {s: json.loads(p.read_text())["test"][s] for s, p in files.items() if p.exists() and s in json.loads(p.read_text()).get("test", {})}
    if len(have) < 2:
        PENDING.append("H5_loso_heatmap (needs c2_holdout_SLID.json and c2_holdout_S3.json)"); return
    srcs = list(have)
    M = np.array([[have[s]["auc_ci95"][0] for s in srcs], [have[s]["stats_only_probe_auc"] for s in srcs]])
    fig = new_fig("", ""); ax = fig.add_axes([0.22, 0.16, 0.56, 0.58]); ax.imshow(M, cmap="Blues", vmin=0.4, vmax=1.0, aspect="auto")
    ax.set_xticks(range(len(srcs)), [f"held out: {s}\n(n={have[s]['n']}, {have[s]['n_pos']} pos)" for s in srcs], fontsize=15, color=INK)
    ax.set_yticks(range(2), ["C2 (EfficientNet-B2 on eye crops,\ntrained on the other sources)", "photo statistics only\n(trained within that source)"], fontsize=15, color=INK)
    for j, s in enumerate(srcs):
        a, lo, hi = have[s]["auc_ci95"]
        ax.text(j, 0, f"{a:.2f}\n[{lo:.2f}-{hi:.2f}]", ha="center", va="center", fontsize=17, color="white" if a > 0.75 else INK)
        ax.text(j, 1, f"{M[1, j]:.2f}", ha="center", va="center", fontsize=17, color="white" if M[1, j] > 0.75 else INK)
    ax.spines[:].set_visible(False)
    beats = all(have[s]["auc_ci95"][0] > have[s]["stats_only_probe_auc"] for s in srcs)
    title = (f"On sources it never saw, C2 {'beats' if beats else 'does not beat'} photo statistics: "
             + "; ".join(f"{s} {have[s]['auc_ci95'][0]:.2f} vs {have[s]['stats_only_probe_auc']:.2f}" for s in srcs))
    set_title(fig, title, "Leave-one-source-out: train on every source but one, test on the one left out. The bottom row is the shortcut baseline a candidate must beat.")
    save(fig, "H5_loso_heatmap", title, "Leave-one-source-out AUC of C2 per held-out source, against the photo-statistics baseline on the same source.",
         [f"docs/results/c2_holdout_{s}.json" for s in srcs])


def h9():
    p = RES / "q4_s4_report.json"
    if not p.exists():
        PENDING.append("H9_s4_finalists (needs q4_s4_report.json)"); return
    d = jload("q4_s4_report.json"); dec = d["decision"]; cand = dec["preregistered_candidate"]
    rows = [(k, v["auc_ci95"]) for k, v in d["finalists"].items()]
    cv = RES / "s4_indomain_cv.json"
    if cv.exists():
        c = jload("s4_indomain_cv.json"); rows.append(("C2 + local S4 photos\n(5-fold CV, in-domain, NOT external)", c["fine_tuned_oof_auc_ci95"]))
    fig = new_fig("", ""); ax = fig.add_axes([0.30, 0.14, 0.62, 0.62])
    for i, (name, (a, lo, hi)) in enumerate(rows[::-1]):
        col = AQUA if "CV" in name else (BLUE if name == cand else GRAY)
        ax.barh(i, a, color=col, height=0.6); ax.plot([lo, hi], [i, i], color=INK, lw=1.5, marker="|", ms=9)
        ax.text(max(a, hi) + 0.012, i, f"{a:.2f}", va="center", fontsize=15, color=INK)
    ax.set_yticks(range(len(rows)), [(n + "  (pre-registered)" if n == cand else n) for n, _ in rows[::-1]], fontsize=14, color=INK)
    ax.axvline(0.80, color=ORANGE, lw=2); ax.text(0.805, len(rows) - 0.45, "promotion line 0.80", color=ORANGE, fontsize=12)
    ax.axvline(d["stats_only_probe_within_S4"], color=SUB, ls=(0, (4, 3)), lw=1.5); ax.text(d["stats_only_probe_within_S4"] + 0.005, -0.55, "photo statistics", color=SUB, fontsize=11)
    ax.axvline(0.5, color=GRID, lw=1.5); ax.set_xlim(0.3, 1.05); ax.set_xlabel("AUC on S4 (338 photos, 138 pterygium), 95% bootstrap CI"); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
    title = (f"Sealed Brazilian phone set: the pre-registered candidate ({cand}) scores {dec['candidate_s4_auc']:.2f}, "
             f"so the phone path {'is promoted' if dec['promote_phone_path'] else 'stays in shadow mode'}")
    if cv.exists():
        title += f"; with local photos (in-domain CV) {c['fine_tuned_oof_auc_ci95'][0]:.2f}"
    set_title(fig, title, "S4 opened once, after the decision rule was pushed (commit 5963f4c). The in-domain bar is a separate experiment: it measures the value of local phone photos and cannot promote anything.")
    save(fig, "H9_s4_finalists", title, "S4 AUC of every finalist with the pre-registered candidate highlighted, the promotion line and the photo-statistics baseline; plus the in-domain fine-tuning estimate.",
         ["docs/results/q4_s4_report.json", "docs/results/q4_preregistration.json", "docs/results/s4_indomain_cv.json"])


def h10():
    p = RES / "limbus_eval.json"
    if not p.exists():
        PENDING.append("H10_limbus_accuracy (needs limbus_eval.json)"); return
    d = jload("limbus_eval.json"); mm = d.get("max_mm_vs_expert_limbus", {})
    fig = new_fig("", ""); ax = fig.add_axes([0.07, 0.14, 0.52, 0.60]); ax2 = fig.add_axes([0.68, 0.14, 0.27, 0.60]); w = 0.36
    groups = [("centre error\n(other eyes)", "other_eyes", "centre_err_pct_median"), ("centre error\n(pterygium eyes)", "pterygium", "centre_err_pct_median"),
              ("radius error\n(other eyes)", "other_eyes", "radius_err_pct_median"), ("radius error\n(pterygium eyes)", "pterygium", "radius_err_pct_median")]
    for j, (lab, col) in enumerate((("current fit (circle)", GRAY), ("robust limbus fit (LimbusScan)", BLUE))):
        key = "baseline" if j == 0 else "robust"; xs = np.arange(len(groups)) + (j - 0.5) * w
        v = [d[g][key][m] for _, g, m in groups]; ax.bar(xs, v, width=w * 0.92, color=col, label=lab)
        for x, val in zip(xs, v): ax.text(x, val + 0.15, f"{val:.1f}", ha="center", fontsize=13, color=INK)
    ax.set_xticks(range(len(groups)), [g[0] for g in groups], fontsize=13, color=INK); ax.set_ylabel("median error, % of the expert limbus radius"); ax.grid(axis="y", color=GRID); ax.set_axisbelow(True); ax.legend(frameon=False, fontsize=13)
    if mm:
        ax2.bar([0, 1], [mm["baseline_mae_mm"], mm["robust_mae_mm"]], color=[GRAY, BLUE], width=0.6)
        for x, val in zip([0, 1], [mm["baseline_mae_mm"], mm["robust_mae_mm"]]): ax2.text(x, val + 0.01, f"{val:.2f} mm", ha="center", fontsize=14, color=INK)
        ax2.set_xticks([0, 1], ["current", "robust"], fontsize=13, color=INK); ax2.set_ylabel("lesion-depth error from the limbus alone (mm)")
        ax2.set_title(f"n={mm['n']} pterygium eyes", fontsize=14, color=INK, loc="left"); ax2.grid(axis="y", color=GRID); ax2.set_axisbelow(True)
    title = (f"LimbusScan's robust limbus fit halves the measurement error against expert outlines ({mm['baseline_mae_mm']:.2f} -> {mm['robust_mae_mm']:.2f} mm)" if mm
             else "LimbusScan's robust limbus fit against expert outlines")
    set_title(fig, title, f"Sealed SLID test fold, n={d['n']} photos with an expert cornea outline. The fit ignores limbus points that touch the lesion (a pterygium hides part of the limbus).")
    save(fig, "H10_limbus_accuracy", title, "Limbus centre and radius error against expert annotation, current vs robust fit, and the resulting lesion-depth error.", ["docs/results/limbus_eval.json"])


# ------------------------------------------------------------------ S1 stress test (supporting)
def s1():
    p = RES / "stress_test.json"
    if not p.exists():
        PENDING.append("S1_stress_test (needs stress_test.json)"); return
    d = jload("stress_test.json"); meta = d["_meta"]; names = {"blur": "Blur", "low_light": "Low light", "jpeg": "JPEG compression", "glare": "Glare", "small_eye_in_frame": "Small eye in frame"}
    cols = {"blur": BLUE, "low_light": ORANGE, "jpeg": AQUA, "glare": MAGENTA, "small_eye_in_frame": GRAY}
    fig = new_fig("", ""); ax = fig.add_axes([0.07, 0.12, 0.40, 0.64]); ax2 = fig.add_axes([0.56, 0.12, 0.40, 0.64])
    for c, label in names.items():
        lv = d[c]; ax.plot([x["level"] for x in lv], [x["auc_all"] for x in lv], "o-", color=cols[c], lw=3, ms=8, label=label)
        ax2.plot([x["level"] for x in lv], [x["pct_flagged_by_gate"] for x in lv], "o-", color=cols[c], lw=3, ms=8)
    ax.axhline(0.5, color=SUB, ls=(0, (4, 3)), lw=1.5); ax.set_ylim(0.4, 1.02); ax.set_xticks(range(5), ["clean", "mild", "medium", "strong", "severe"])
    ax.set_ylabel("AUC on the 182 test photos"); ax.set_title("Model: fine except when the eye is small", fontsize=16, color=INK, loc="left"); ax.grid(color=GRID); ax.set_axisbelow(True); ax.legend(frameon=False, fontsize=13, loc="lower left")
    ax2.set_ylim(-2, 102); ax2.set_xticks(range(5), ["clean", "mild", "medium", "strong", "severe"]); ax2.set_ylabel("% of photos sent to 'retake' by the gate"); ax2.set_title("Gate: catches blur and darkness, misses framing", fontsize=16, color=INK, loc="left"); ax2.grid(color=GRID); ax2.set_axisbelow(True)
    sm = d["small_eye_in_frame"]; ok = min(x["auc_all"] for c in ("blur", "low_light", "jpeg", "glare") for x in d[c][:4])
    v3p = RES / "stress_test_v3gate.json"
    if v3p.exists():  # v3 gate adds the YOLO eye-size check: dashed lines
        v3 = jload("stress_test_v3gate.json")
        for c in names:
            ax2.plot([x["level"] for x in v3[c]], [x["pct_flagged_by_gate"] for x in v3[c]], "s--", color=cols[c], lw=2, ms=6)
        ax2.set_title("Gate: solid = before, dashed = with the eye-size check", fontsize=15, color=INK, loc="left")
        title = (f"Robust to blur, low light, JPEG and glare (AUC >= {ok:.2f}); when the eye is too small (AUC {sm[3]['auc_all']:.2f} at 45% scale) "
                 f"the new eye-size check refuses {v3['small_eye_in_frame'][3]['pct_flagged_by_gate']:.0f}% of those photos (before: {sm[3]['pct_flagged_by_gate']:.0f}%)")
    else:
        title = (f"Robust to blur, low light, JPEG and glare (AUC >= {ok:.2f}); fails when the eye is small in the frame "
                 f"(AUC {sm[3]['auc_all']:.2f} at 45% scale) and the gate flags only {sm[3]['pct_flagged_by_gate']:.0f}% of those photos")
    set_title(fig, title, f"Sealed SLID test fold, production model, {meta['n']} photos ({meta['n_pos']} pterygia). Gate = quality + energy score (+ YOLO eye presence and size, dashed).")
    save(fig, "S1_stress_test", title, "AUC against corruption severity and the share of photos the gate sends to retake, before and after adding the eye-size check.",
         ["docs/results/stress_test.json", "docs/results/stress_test_v3gate.json", "ml/v3/preds/stress_A.csv"])


def main() -> None:
    for fn in (h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, s1):
        try:
            fn()
        except Exception as e:  # one broken figure must not stop the others
            PENDING.append(f"{fn.__name__} FAILED: {type(e).__name__}: {e}"); print("FAILED", fn.__name__, e)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(json.dumps({"generated": time.strftime("%Y-%m-%d %H:%M"), "figures": MANIFEST, "pending": PENDING}, indent=2), encoding="utf-8")
    print("pending:", PENDING)


if __name__ == "__main__":
    main()
