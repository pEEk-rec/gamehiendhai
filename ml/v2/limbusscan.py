"""
LimbusScan: look where pterygium starts.

1. limbus   = ellipse fitted to the cornea (from the segmenter, or SLID's annotation)
2. unwrap   = sample the image along rays from the cornea centre, at normalised radius
              rho = 1.35 (outside, conjunctiva) ... 1.0 (limbus) ... 0.45 (inside, cornea)
              for every angle 0..359 deg  ->  a 360 x H "strip"
3. profile  = d(theta): how far a lesion mask reaches inside the limbus at each angle
              (in mm, using corneal diameter 11.7 mm as the ruler)
4. asymmetry (no training): compare the two horizontal limbal sectors (3 and 9 o'clock,
              +/-35 deg) on redness (Lab a*) and vessel density (Frangi), in the
              conjunctival band just outside the limbus. Index = more-affected side / other side.
              Camera / lighting / skin tone hit both sides equally -> they cancel in the ratio.

Run:  python ml/v2/limbusscan.py demo  --slid D --images I --ids 1603 1612 --out docs/limbus
      python ml/v2/limbusscan.py eval  --slid D --images I --out docs/limbus
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

RHO_OUT, RHO_IN, N_RHO, N_THETA = 1.35, 0.15, 240, 360
CORNEA_MM = 11.7


# ------------------------------------------------------------ geometry
def ellipse_params(s: dict) -> tuple[float, float, float, float, float]:
    if s["name"] == "circle":
        return s["cx"], s["cy"], s["r"], s["r"], 0.0
    return s["cx"], s["cy"], s["rx"], s["ry"], float(s.get("theta", 0) or 0)


def unwrap_maps(ell, n_theta=N_THETA, n_rho=N_RHO):
    """x/y lookup maps so that strip[r, t] = image at angle t, normalised radius rho[r]."""
    cx, cy, rx, ry, th = ell
    t = np.deg2rad(np.arange(n_theta, dtype=np.float32))[None, :]
    rho = np.linspace(RHO_OUT, RHO_IN, n_rho, dtype=np.float32)[:, None]
    ex, ey = rho * rx * np.cos(t), rho * ry * np.sin(t)
    mx = cx + ex * math.cos(th) - ey * math.sin(th)
    my = cy + ex * math.sin(th) + ey * math.cos(th)
    return mx.astype(np.float32), my.astype(np.float32), rho[:, 0]


def unwrap(img, ell, interp=cv2.INTER_LINEAR):
    mx, my, rho = unwrap_maps(ell)
    return cv2.remap(img, mx, my, interp, borderMode=cv2.BORDER_CONSTANT), rho


def invasion_profile(mask_strip: np.ndarray, rho: np.ndarray) -> np.ndarray:
    """d(theta) in mm: deepest point inside the limbus (rho<1) that the lesion reaches,
    counting only lesion connected to the limbus row."""
    limbus_row = int(np.argmin(np.abs(rho - 1.0)))
    d = np.zeros(mask_strip.shape[1], dtype=np.float32)
    for k in range(mask_strip.shape[1]):
        col = mask_strip[limbus_row:, k] > 0
        if not col[:3].any():
            continue
        stop = np.argmax(~col) if (~col).any() else len(col)
        d[k] = (1.0 - rho[limbus_row + max(stop - 1, 0)]) * CORNEA_MM / 2
    return d


def profile_summary(d: np.ndarray) -> dict:
    if d.max() <= 0:
        return {"max_mm": 0.0, "angle_deg": None, "width_deg": 0, "side": None}
    k = int(np.argmax(d))
    return {
        "max_mm": round(float(d.max()), 2),
        "angle_deg": k,
        "width_deg": int((d > 0.1).sum()),
        "side": "3 o'clock side" if (k < 90 or k > 270) else "9 o'clock side",
    }


# ------------------------------------------------------------ asymmetry features
def sector_features(img_bgr, ell) -> dict:
    """Redness and vesselness in the conjunctival band (rho 1.05-1.30), right vs left sectors."""
    from skimage.filters import frangi
    strip, rho = unwrap(img_bgr, ell)
    band = (rho >= 1.05) & (rho <= 1.30)
    lab = cv2.cvtColor(strip, cv2.COLOR_BGR2LAB).astype(np.float32)
    a_star = lab[..., 1] - 128.0
    green = strip[..., 1].astype(np.float32) / 255.0
    ves = frangi(1.0 - green, sigmas=(1, 2, 3), black_ridges=False)
    valid = strip.sum(-1) > 30  # outside the photo -> black
    ang = np.arange(N_THETA)
    secs = {"A (3 o'clock)": (ang <= 35) | (ang >= 325), "B (9 o'clock)": (ang >= 145) & (ang <= 215)}
    out = {}
    for name, sel in secs.items():
        m = band[:, None] & sel[None, :] & valid
        out[name] = {
            "redness": float(np.median(a_star[m])) if m.any() else np.nan,
            "vessels": float(np.mean(ves[m])) if m.any() else np.nan,
        }
    (ra, va), (rb, vb) = [(v["redness"], v["vessels"]) for v in out.values()]
    eps = 1e-6
    out["redness_asym"] = float(max(ra, rb) - min(ra, rb))            # a* is signed -> use difference
    out["vessel_asym"] = float(max(va, vb) / (min(va, vb) + eps))     # ratio
    out["more_affected"] = "A (3 o'clock)" if (ra + 3 * va * 1e3) > (rb + 3 * vb * 1e3) else "B (9 o'clock)"
    return out


# ------------------------------------------------------------ data
def load_ann(slid: Path):
    ann = defaultdict(list)
    with open(slid / "Annotations.csv", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            ann[row["filename"]].append((json.loads(row["attributes"]), json.loads(row["shape_coordinates"])))
    return ann


def find_images(images: Path):
    return {p.name: p for p in images.rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}


def label_of(shapes):
    les = {a.get("lesion", "") for a, _ in shapes}
    if "Pterygium" in les:
        return "pterygium"
    if "Pinguecula" in les:
        return "pinguecula"
    return "normal" if les <= {""} else "other_disease"


def cornea_of(shapes):
    return next((s for a, s in shapes if a.get("region") == "Cornea" and s["name"] in ("circle", "ellipse")), None)


# ------------------------------------------------------------ demo figure
def demo(args):
    ann, pngs = load_ann(args.slid), find_images(args.images)
    args.out.mkdir(parents=True, exist_ok=True)
    panels = []
    for i in args.ids:
        fname = f"{i}.png"
        img = cv2.imread(str(pngs[fname]))
        shapes = ann[fname]
        ell = ellipse_params(cornea_of(shapes))
        # lesion mask: SAM pseudo-mask if available, else the expert box
        mask = np.zeros(img.shape[:2], np.uint8)
        sam = args.sam / f"{i}.png" if args.sam else None
        if sam is not None and sam.exists():
            mask = (cv2.resize(cv2.imread(str(sam), 0), img.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 127).astype(np.uint8) * 255
        else:
            for a, s in shapes:
                if a.get("lesion") == "Pterygium":
                    cv2.rectangle(mask, (int(s["x"]), int(s["y"])), (int(s["x"] + s["width"]), int(s["y"] + s["height"])), 255, -1)
        strip, rho = unwrap(img, ell)
        mstrip, _ = unwrap(mask, ell, cv2.INTER_NEAREST)
        d = invasion_profile(mstrip, rho)
        summ, feats = profile_summary(d), sector_features(img, ell)

        # left: photo with limbus + band
        vis = img.copy()
        cx, cy, rx, ry, th = ell
        for r, col in [(1.0, (80, 220, 80)), (RHO_OUT, (200, 200, 200)), (RHO_IN, (200, 200, 200))]:
            cv2.ellipse(vis, (int(cx), int(cy)), (int(rx * r), int(ry * r)), math.degrees(th), 0, 360, col, 4)
        over = vis.copy(); over[mask > 0] = (40, 40, 230)
        vis = cv2.addWeighted(vis, 0.6, over, 0.4, 0)
        vis = cv2.resize(vis, (720, int(720 * img.shape[0] / img.shape[1])))
        # middle: strip (with limbus line + lesion outline)
        sv = strip.copy()
        lr = int(np.argmin(np.abs(rho - 1.0)))
        cv2.line(sv, (0, lr), (N_THETA, lr), (80, 220, 80), 1)
        cnts, _ = cv2.findContours((mstrip > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(sv, cnts, -1, (40, 40, 230), 1)
        sv = cv2.resize(sv, (720, int(720 * N_RHO / N_THETA)), interpolation=cv2.INTER_NEAREST)
        # bottom: profile plot
        H = 160
        pl = np.full((H, 720, 3), 255, np.uint8)
        ymax = max(3.0, float(d.max()) + 0.5)
        pts = [(int(k * 2), int(H - 15 - (H - 30) * d[k] / ymax)) for k in range(N_THETA)]
        cv2.polylines(pl, [np.array(pts, np.int32)], False, (40, 40, 230), 2)
        y25 = int(H - 15 - (H - 30) * 2.5 / ymax)
        cv2.line(pl, (0, y25), (720, y25), (0, 140, 255), 1)
        cv2.putText(pl, "2.5 mm referral", (560, y25 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 140, 255), 1)
        cv2.putText(pl, f"d(theta): max {summ['max_mm']} mm at {summ['angle_deg']} deg, width {summ['width_deg']} deg",
                    (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        txt = (f"asymmetry  redness diff {feats['redness_asym']:.1f}  vessel ratio {feats['vessel_asym']:.2f}"
               f"  -> more affected: {feats['more_affected']}")
        cv2.putText(pl, txt, (8, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (60, 60, 60), 1)
        panel = np.vstack([vis, np.full((8, 720, 3), 255, np.uint8), sv, pl])
        cv2.putText(panel, f"SLID {fname}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        panels.append(panel)
        print(fname, summ, {k: v for k, v in feats.items() if "asym" in k or k == "more_affected"})
    h = max(p.shape[0] for p in panels)
    panels = [np.vstack([p, np.full((h - p.shape[0], 720, 3), 255, np.uint8)]) for p in panels]
    sep = np.full((h, 12, 3), 255, np.uint8)
    out = panels[0]
    for p in panels[1:]:
        out = np.hstack([out, sep, p])
    cv2.imwrite(str(args.out / "limbusscan_demo.jpg"), out, [cv2.IMWRITE_JPEG_QUALITY, 90])
    print("wrote", args.out / "limbusscan_demo.jpg")


# ------------------------------------------------------------ evaluation
def evaluate(args):
    from sklearn.metrics import roc_auc_score
    ann, pngs = load_ann(args.slid), find_images(args.images)
    rows = []
    for fname, shapes in ann.items():
        lab = label_of(shapes)
        if lab == "other_disease" or fname not in pngs:
            continue
        c = cornea_of(shapes)
        if c is None:
            continue
        img = cv2.imread(str(pngs[fname]))
        sc = 640 / img.shape[1]
        img = cv2.resize(img, None, fx=sc, fy=sc)
        cx, cy, rx, ry, th = ellipse_params(c)
        f = sector_features(img, (cx * sc, cy * sc, rx * sc, ry * sc, th))
        rows.append({"file": fname, "label": lab, "redness_asym": f["redness_asym"], "vessel_asym": f["vessel_asym"]})
    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "asymmetry_features.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    res = {"n": {l: sum(r["label"] == l for r in rows) for l in ("pterygium", "pinguecula", "normal")}}
    for feat in ("redness_asym", "vessel_asym"):
        for neg in ("normal", "pinguecula"):
            sub = [r for r in rows if r["label"] in ("pterygium", neg) and np.isfinite(r[feat])]
            y = [r["label"] == "pterygium" for r in sub]
            res[f"AUC {feat}: pterygium vs {neg}"] = round(float(roc_auc_score(y, [r[feat] for r in sub])), 3)
        for l in ("pterygium", "pinguecula", "normal"):
            v = [r[feat] for r in rows if r["label"] == l and np.isfinite(r[feat])]
            res[f"median {feat} {l}"] = round(float(np.median(v)), 3)
    (args.out / "asymmetry_eval.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))



# ------------------------------------------------------------ v2 feature: limbal crossing anomaly
def crossing_score(img_bgr, ell, win=15) -> float:
    """Training-free 'is something growing over the limbus?' score.
    Inner ring (rho 0.72-0.95) = peripheral cornea over the iris. For each angle take mean L* and a*;
    baseline = median over all angles (the person's own iris + this camera's lighting);
    robust z-score (MAD); score = max over 15-degree windows of mean(zL + za).
    Tissue on the cornea is brighter / pinker than iris -> positive peak."""
    strip, rho = unwrap(img_bgr, ell)
    band = (rho >= 0.72) & (rho <= 0.95)
    lab = cv2.cvtColor(strip, cv2.COLOR_BGR2LAB).astype(np.float32)
    valid = strip.sum(-1) > 30
    L = np.array([np.median(lab[band, k, 0][valid[band, k]]) if valid[band, k].sum() > 5 else np.nan for k in range(N_THETA)])
    A = np.array([np.median(lab[band, k, 1][valid[band, k]]) if valid[band, k].sum() > 5 else np.nan for k in range(N_THETA)])
    if np.isnan(L).mean() > 0.5:
        return float("nan")
    def z(v):
        m = np.nanmedian(v); s = np.nanmedian(np.abs(v - m)) * 1.4826 + 1e-3
        return (v - m) / s
    zz = np.nan_to_num(z(L) + z(A), nan=0.0)
    wrapped = np.concatenate([zz, zz[:win]])
    sm = np.convolve(wrapped, np.ones(win) / win, mode="valid")[:N_THETA]
    return float(sm.max())


def evaluate_crossing(args):
    from sklearn.metrics import roc_auc_score
    ann, pngs = load_ann(args.slid), find_images(args.images)
    rows = []
    for fname, shapes in ann.items():
        lab = label_of(shapes)
        if lab == "other_disease" or fname not in pngs:
            continue
        c = cornea_of(shapes)
        if c is None:
            continue
        img = cv2.imread(str(pngs[fname]))
        sc = 640 / img.shape[1]
        img = cv2.resize(img, None, fx=sc, fy=sc)
        cx, cy, rx, ry, th = ellipse_params(c)
        rows.append({"file": fname, "label": lab, "crossing": crossing_score(img, (cx * sc, cy * sc, rx * sc, ry * sc, th))})
    res = {}
    for neg in ("normal", "pinguecula"):
        sub = [r for r in rows if r["label"] in ("pterygium", neg) and np.isfinite(r["crossing"])]
        res[f"AUC crossing: pterygium vs {neg}"] = round(float(roc_auc_score([r["label"] == "pterygium" for r in sub], [r["crossing"] for r in sub])), 3)
    for l in ("pterygium", "pinguecula", "normal"):
        res[f"median crossing {l}"] = round(float(np.nanmedian([r["crossing"] for r in rows if r["label"] == l])), 2)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "crossing_eval.json").write_text(json.dumps(res, indent=2))
    with open(args.out / "crossing_features.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["demo", "eval", "crossing"])
    ap.add_argument("--slid", type=Path, required=True)
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--sam", type=Path, default=None)
    ap.add_argument("--ids", type=int, nargs="*", default=[1603, 1612])
    ap.add_argument("--out", type=Path, default=Path("docs/limbus"))
    a = ap.parse_args()
    {"demo": demo, "eval": evaluate, "crossing": evaluate_crossing}[a.mode](a)
