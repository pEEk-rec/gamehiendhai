"""
Domain-shift slide: internal vs external AUC (model A vs G2) + sample strip of the three photo styles.
Numbers come from docs/results/model_comparison.json and ml/v3 earlier runs; nothing is typed in except the SLID model-A CI.
  ml/.venv/Scripts/python -I ml/v3/make_domain_shift_slide.py -> docs/results/domain_shift.png
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
mc = json.loads((ROOT / "docs/results/model_comparison.json").read_text())
prod = json.loads((ROOT / "backend/app/ml_models/pterygium_image_models.json").read_text())["classifier"]["metrics"]
A, G = mc["A"], mc["G2"]
BLUE, ORANGE, INK, SUB = "#257de0", "#f47230", "#191919", "#666666"

rows = [  # label, (A auc, ci), (G2 auc, ci)
    ("SLID test\nslit-lamp, same source", (prod["auc_pterygium_vs_rest"], prod["auc_ci95"]), (G["SLID_test_fold0"]["auc"], G["SLID_test_fold0"]["ci95"])),
    ("S3 held-out\nphone-style, same source*", (A["S3_heldout_clusters"]["auc"], A["S3_heldout_clusters"]["ci95"]), (G["S3_heldout_clusters"]["auc"], G["S3_heldout_clusters"]["ci95"])),
    ("S4 external\nhalf-face phone photos", (A["S4_judge_original"]["auc"], A["S4_judge_original"]["ci95"]), (G["S4_judge_original"]["auc"], G["S4_judge_original"]["ci95"])),
    ("S4 external\nafter eye-crop stage", (A["S4_with_eye_crop"]["auc"], A["S4_with_eye_crop"]["ci95"]), (G["S4_with_eye_crop"]["auc"], G["S4_with_eye_crop"]["ci95"])),
]

fig = plt.figure(figsize=(12, 9), facecolor="white")
ax = fig.add_axes([0.22, 0.44, 0.75, 0.45])
ax.set_facecolor("white")
h = 0.34
for i, (lab, a, g) in enumerate(rows):
    y = len(rows) - 1 - i
    for off, (v, ci), col in ((h / 2 + 0.02, a, BLUE), (-h / 2 - 0.02, g, ORANGE)):
        ax.barh(y + off, v, height=h, color=col, zorder=3)
        ax.plot(ci, [y + off] * 2, color=INK, lw=1.2, zorder=4, marker="|", ms=7)
        ax.text(max(v, ci[1]) + 0.012, y + off, f"{v:.2f}", va="center", ha="left", fontsize=11, color=INK, zorder=5)
ax.axvline(0.5, color=SUB, lw=1, ls=(0, (4, 3)), zorder=2)
ax.text(0.508, -0.55, "chance (0.5)", fontsize=9, color=SUB, va="bottom")
ax.set_yticks(range(len(rows)), [r[0] for r in rows][::-1], fontsize=11, color=INK)
ax.set_ylim(-0.6, len(rows) - 0.4); ax.set_xlim(0, 1.08); ax.set_xticks([0, .25, .5, .75, 1.0]); ax.tick_params(axis="x", colors=SUB, labelsize=10, length=0); ax.tick_params(axis="y", length=0)
ax.grid(axis="x", color="#efefef", zorder=0)
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#d0d0d0")
ax.set_xlabel("AUC, pterygium vs everything else (bars) with 95% CI (lines)", color=SUB, fontsize=10, labelpad=8)
fig.text(0.07, 0.945, "The 0.98 holds on slit-lamp photos; on unseen phone-style photos it does not", fontsize=17, color=INK, weight="bold")
fig.text(0.07, 0.915, "Model A = current model (SLID only).   Model G2 = trained on SLID + S3 with eye cropping.   S4 was never used for training or any choice.", fontsize=10.5, color=SUB)
ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=BLUE), plt.Rectangle((0, 0), 1, 1, color=ORANGE)], labels=["Model A (SLID only)", "Model G2 (SLID + S3, cropped)"],
          loc="lower right", frameon=False, fontsize=10.5, labelcolor=INK)

strip = fig.add_axes([0.07, 0.06, 0.90, 0.28]); strip.axis("off")
strip.imshow(mpimg.imread(ROOT / "docs/results/external_samples.jpg")[:, :, ::-1] if False else mpimg.imread(ROOT / "docs/results/external_samples.jpg"))
fig.text(0.07, 0.355, "Same task, different cameras: rows = S2 (slit-lamp), S3 (phone-style close-ups), S4 (half-face phone), SLID (slit-lamp, training)", fontsize=10.5, color=SUB)
fig.text(0.07, 0.012, "*S3 score is inflated by photo style: colour/brightness statistics alone reach AUC 0.90 on S3 (0.64 on SLID). Splits are by duplicate cluster, not by patient.\nModel A on SLID uses native photos; the other rows use the same inputs for both models.", fontsize=8.5, color=SUB)
fig.savefig(ROOT / "docs/results/domain_shift.png", dpi=150, facecolor="white")
print("saved")
