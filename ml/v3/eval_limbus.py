"""
LimbusScan accuracy against EXPERT annotations (SLID cornea ellipses / circles / polygons) on the sealed SLID test fold.
Compares the limbus used by the current grading (pupil-centred circle, 97th-percentile radius) with the robust ellipse fit
(backend/app/services/limbus_scan.py), both from the production segmenter's label map:
  * centre error (% of the expert radius), radius error (%), separately for pterygium and other eyes
  * effect on the measurement: max encroachment (mm) with the predicted lesion, using the fitted limbus vs the EXPERT limbus
Writes docs/results/limbus_eval.json and ml/v3/preds/limbus_slid_test.csv.

  ml/.venv/Scripts/python -I ml/v3/eval_limbus.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "ml/v2")); sys.path.insert(0, str(ROOT / "ml/v3"))
from app.services.limbus_scan import fit_ellipse_direct, fit_limbus, scan  # noqa: E402
from build_dataset import shape_polygon  # noqa: E402
from preds import save_preds  # noqa: E402

V2 = ROOT / "ml/data/v2"
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def baseline_circle(labels: np.ndarray):
    pupil = labels == 3; cl = (labels == 1) | pupil
    if cl.sum() < 0.02 * labels.size: return None
    ys, xs = np.nonzero(pupil if pupil.sum() > 30 else cl); cy, cx = float(ys.mean()), float(xs.mean())
    yy, xx = np.nonzero(cl); r = float(np.percentile(np.hypot(yy - cy, xx - cx), 97))
    return {"cx": cx, "cy": cy, "a": r, "b": r, "theta": 0.0}


def main() -> None:
    ann: dict[str, list] = {}
    with open(ROOT / "ml/data/SLID/Annotations.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            ann.setdefault(r["filename"], []).append((json.loads(r["attributes"]), json.loads(r["shape_coordinates"])))
    pngs = {p.name: p for p in (ROOT / "ml/data/slid_images").rglob("*.png") if "__MACOSX" not in p.parts and not p.name.startswith("._")}
    sess = ort.InferenceSession(str(ROOT / "backend/app/ml_models/pterygium_segmenter.onnx"), providers=["CPUExecutionProvider"])
    rows = []
    for r in csv.DictReader(open(V2 / "index.csv")):
        if r["fold"] != "0" or r["orig"] not in ann or r["orig"] not in pngs:
            continue
        shapes = [s for a, s in ann[r["orig"]] if a.get("region") == "Cornea"]
        if not shapes:
            continue
        ow, oh = Image.open(pngs[r["orig"]]).size
        poly = np.array(shape_polygon(shapes[0], 512 / ow, 384 / oh))
        ref = fit_ellipse_direct(poly[:, 0], poly[:, 1])
        if ref is None:
            continue
        rgb = cv2.cvtColor(cv2.imread(str(V2 / "images" / f"{r['id']}.jpg")), cv2.COLOR_BGR2RGB)
        x = ((cv2.resize(rgb, (512, 384)).astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        labels = sess.run(None, {"image": x})[0][0].argmax(0).astype(np.uint8)
        ref_d = {"cx": ref[0], "cy": ref[1], "a": ref[2], "b": ref[3], "theta": ref[4]}
        r_ref = (ref[2] + ref[3]) / 2
        out = {"id": r["id"], "label": r["label"]}
        for name, e in (("baseline", baseline_circle(labels)), ("robust", fit_limbus(labels))):
            if e is None:
                out[f"{name}_centre_err_pct"] = out[f"{name}_radius_err_pct"] = None; continue
            out[f"{name}_centre_err_pct"] = 100 * float(np.hypot(e["cx"] - ref[0], e["cy"] - ref[1])) / r_ref
            out[f"{name}_radius_err_pct"] = 100 * float(abs((e["a"] + e["b"]) / 2 - r_ref)) / r_ref
            if r["label"] == "pterygium" and (labels == 2).sum() > 60:
                s_fit, s_ref = scan(rgb if rgb.shape[:2] == labels.shape else cv2.resize(rgb, (512, 384)), labels, e), scan(cv2.resize(rgb, (512, 384)), labels, ref_d)
                if s_fit and s_ref:
                    out[f"{name}_mm"] = s_fit["max_mm"]; out["ref_limbus_mm"] = s_ref["max_mm"]
        rows.append(out)
    res = {"n": len(rows), "reference": "SLID expert cornea annotation (ellipse / circle / polygon) on the sealed test fold"}
    for grp, sel in (("pterygium", [o for o in rows if o["label"] == "pterygium"]), ("other_eyes", [o for o in rows if o["label"] != "pterygium"])):
        g = {"n": len(sel)}
        for name in ("baseline", "robust"):
            ce = np.array([o[f"{name}_centre_err_pct"] for o in sel if o[f"{name}_centre_err_pct"] is not None])
            re_ = np.array([o[f"{name}_radius_err_pct"] for o in sel if o[f"{name}_radius_err_pct"] is not None])
            g[name] = {"fitted": int(len(ce)), "centre_err_pct_median": round(float(np.median(ce)), 2), "centre_err_pct_p90": round(float(np.percentile(ce, 90)), 2),
                       "radius_err_pct_median": round(float(np.median(re_)), 2), "radius_err_pct_p90": round(float(np.percentile(re_, 90)), 2)}
        res[grp] = g
    mm = [o for o in rows if "ref_limbus_mm" in o and "baseline_mm" in o and "robust_mm" in o]
    if mm:
        res["max_mm_vs_expert_limbus"] = {"n": len(mm),
            "baseline_mae_mm": round(float(np.mean([abs(o["baseline_mm"] - o["ref_limbus_mm"]) for o in mm])), 3),
            "robust_mae_mm": round(float(np.mean([abs(o["robust_mm"] - o["ref_limbus_mm"]) for o in mm])), 3),
            "note": "same predicted lesion in all three; only the limbus differs, so this isolates the limbus-fit error"}
    (ROOT / "docs/results/limbus_eval.json").write_text(json.dumps(res, indent=2))
    save_preds("limbus_slid_test", [{"id": f"SLID:{o['id']}", "source": "SLID", "label": o["label"], "fold": "0", "variant": "limbus_fit", "model": "prod_seg",
                                     "mm": o.get("robust_mm"), "extra": json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in o.items() if k not in ("id", "label")})} for o in rows])
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
