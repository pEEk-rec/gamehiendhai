"""
Phone-pool audit (3 Roboflow sets, all CC BY 4.0): allwithouttest, eyedisease, mongta (kyudi/eye-condision, the only pinguecula source, has not landed).

Per image: map the detection classes to {pterygium, normal, other} (other keeps its sub-classes: cataract / stye / conjunctivitis), keep the boxes
(normalised) for the YOLO round, group augmented copies (Roboflow base name, plus a mirror-aware 256-bit dHash), and drop:
  * copies: one member per copy-group is kept (the one with the least black rotation border)
  * duplicates across pool sets (a photo must belong to ONE source, or leave-one-source-out is contaminated)
  * overlaps with S4 (sealed judge: must stay clean), S3, S2 or SLID (pool must be independent of every other source)
  * images with no annotation (true label unknown)
Writes ml/data/phone_pool/clean_index_phone.csv, docs/results/phone_pool_audit.{md,json}, docs/results/phone_pool_samples_audited.jpg.

  ml/.venv/Scripts/python -I ml/v3/audit_phone_pool.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
POOL, EXT, V2 = ROOT / "ml/data/phone_pool/x", ROOT / "ml/data/external", ROOT / "ml/data/v2"
SETS = {"allwithouttest": "allwithouttestTow (eyezsmartdet)", "eyedisease": "Eye Disease Detection (malekcode)", "mongta": "SE_Mongta (kmutt-ajmwi)"}
PRIORITY = ["mongta", "allwithouttest", "eyedisease"]  # which set keeps a photo that appears in several
HAM = 16
LUT = np.array([bin(i).count("1") for i in range(256)], np.uint8)
CLS = {"pterygium": "pterygium", "normal": "normal", "catract": "cataract", "cataract": "cataract", "stye": "stye", "conjunctivitis": "conjunctivitis"}


def bucket(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest(), 16) % 5


def dhash(g: np.ndarray) -> np.ndarray:
    s = cv2.resize(g, (17, 16), interpolation=cv2.INTER_AREA)
    return np.packbits((s[:, 1:] > s[:, :-1]).ravel())


def describe(path: Path) -> tuple[np.ndarray, np.ndarray, float, tuple[int, int]]:
    img = cv2.imread(str(path)); h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    black = float((cv2.resize(g, (64, 64), interpolation=cv2.INTER_AREA) < 8).mean())
    return dhash(g), dhash(g[:, ::-1]), black, (w, h)


def collect() -> list[dict]:
    rows = []
    for sname in SETS:
        base = POOL / sname
        for sp in ("train", "valid", "test"):
            f = base / sp / "_annotations.coco.json"
            if not f.exists():
                continue
            d = json.loads(f.read_text()); cn = {c["id"]: c["name"].strip().lower() for c in d["categories"]}
            per = defaultdict(list)
            for a in d["annotations"]:
                if cn[a["category_id"]] in CLS:
                    per[a["image_id"]].append((CLS[cn[a["category_id"]]], a["bbox"]))
            for im in d["images"]:
                anns = per.get(im["id"], []); classes = sorted({c for c, _ in anns})
                if not classes: label, sub = "unknown", ""
                elif "pterygium" in classes: label, sub = "pterygium", "+".join(classes)
                elif classes == ["normal"]: label, sub = "normal", "normal"
                else: label, sub = "other", "+".join(classes)
                W, H = im["width"], im["height"]
                boxes = [[c, round(b[0] / W, 5), round(b[1] / H, 5), round((b[0] + b[2]) / W, 5), round((b[1] + b[3]) / H, 5)] for c, b in anns]
                rows.append({"set": sname, "split_orig": sp, "file": f"{sname}/{sp}/{im['file_name']}", "label": label, "sub": sub, "boxes": json.dumps(boxes),
                             "base": f"{sname}|{re.split(r'.rf.', im['file_name'])[0]}"})
    return rows


def main() -> None:
    rows = collect()
    print("pool files:", len(rows), Counter(r["set"] for r in rows))
    # describe every pool file (hash, black border fraction, size)
    for i, r in enumerate(rows):
        r["h"], r["hm"], r["black"], (r["w"], r["h_px"]) = describe(POOL / r["file"])
        if i % 4000 == 0: print("described", i, flush=True)
    # reference images: SLID (all), S2/S3/S4 (kept)
    refs = []
    for r in csv.DictReader(open(V2 / "index.csv")):
        if r["source"] == "slid": refs.append(("SLID", V2 / "images" / f"{r['id']}.jpg"))
    for r in csv.DictReader(open(EXT / "clean_index.csv")):
        if r["keep"] == "1": refs.append((r["source"], EXT / r["file"]))
    rh = []
    for src, p in refs:
        h, hm, _, _ = describe(p); rh.append((src, h, hm))
    # one node per (set, base) group + reference images; union near-duplicates (mirror-aware)
    groups: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(rows): groups[r["base"]].append(i)
    gkeys = list(groups)
    rep = [min(groups[k], key=lambda i: rows[i]["black"]) for k in gkeys]
    H = np.array([rows[i]["h"] for i in rep] + [h for _, h, _ in rh]); HM = np.array([rows[i]["hm"] for i in rep] + [hm for _, _, hm in rh])
    src_of = [rows[rep[j]]["set"] for j in range(len(rep))] + [s for s, _, _ in rh]
    n = len(H); parent = list(range(n))
    def find(x):
        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for s in range(0, n, 120):
        blk = H[s:s + 120]
        d = np.minimum(LUT[blk[:, None, :] ^ H[None, :, :]].sum(2), LUT[blk[:, None, :] ^ HM[None, :, :]].sum(2))
        for k in range(d.shape[0]): d[k, s + k] = 999
        for k, j in zip(*np.nonzero(d <= HAM)):
            a, b = find(s + k), find(j)
            if a != b: parent[a] = b
    comp = defaultdict(list)
    for j in range(n): comp[find(j)].append(j)
    drop_reason: dict[int, str] = {}
    keep_group: dict[int, bool] = {}
    for members in comp.values():
        srcs = {src_of[j] for j in members}
        ext = srcs - set(SETS)
        pool_members = [j for j in members if j < len(rep)]
        if not pool_members: continue
        if "S4" in ext: why = "overlaps S4 (sealed judge)"
        elif ext: why = "overlaps " + "/".join(sorted(ext)) + " (other source)"
        else: why = ""
        if why:
            for j in pool_members: drop_reason[j] = why
            continue
        sets_here = sorted({src_of[j] for j in pool_members}, key=PRIORITY.index)
        win = sets_here[0]
        pm = sorted(pool_members, key=lambda j: (PRIORITY.index(src_of[j]), rows[rep[j]]["black"]))
        keep_group[pm[0]] = True
        for j in pm[1:]:
            drop_reason[j] = "duplicate of a photo in another pool set" if src_of[j] != win else "near-duplicate group (kept one)"
    out = []
    for gi, k in enumerate(gkeys):
        members = groups[k]; best = rep[gi]
        why = drop_reason.get(gi, "")
        for i in members:
            r = rows[i]; reason = why
            if not reason and i != best: reason = "augmented copy (kept the cleanest member)"
            if not reason and r["label"] == "unknown": reason = "no annotation (true label unknown)"
            out.append({"set": r["set"], "split_orig": r["split_orig"], "file": r["file"], "label": r["label"], "sub_classes": r["sub"], "boxes": r["boxes"], "group": f"g{gi}",
                        "bucket": bucket(f"g{gi}"), "keep": int(reason == ""), "reason": reason, "width": r["w"], "height": r["h_px"], "black_frac": round(r["black"], 3)})
    with open(ROOT / "ml/data/phone_pool/clean_index_phone.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    # report
    summ = {}
    for s in SETS:
        rs = [o for o in out if o["set"] == s]; kept = [o for o in rs if o["keep"]]
        reasons = Counter(re.sub(r"overlaps .* \(", "overlaps other source (", o["reason"]) if o["reason"].startswith("overlaps") else o["reason"] for o in rs if o["reason"])
        ov = Counter(o["reason"] for o in rs if o["reason"].startswith("overlaps"))
        summ[s] = {"files": len(rs), "groups": len({o["group"] for o in rs}), "kept": len(kept), "kept_by_label": dict(Counter(o["label"] for o in kept)),
                   "kept_other_by_sub": dict(Counter(o["sub_classes"] for o in kept if o["label"] == "other")), "dropped_reasons": dict(Counter(o["reason"] for o in rs if o["reason"])),
                   "overlap_detail": dict(ov), "median_size": [int(np.median([o["width"] for o in rs])), int(np.median([o["height"] for o in rs]))]}
    tot_files = len(out); tot_kept = sum(o["keep"] for o in out)
    (ROOT / "docs/results/phone_pool_audit.json").write_text(json.dumps({"total_files": tot_files, "total_kept": tot_kept, "sets": summ, "missing": "kyudi/eye-condision (pinguecula) not downloaded"}, indent=2))
    L = ["# Phone-pool audit", "", f"3 Roboflow sets (CC BY 4.0), {tot_files:,} files -> **{tot_kept:,} kept** after removing augmented copies, cross-set duplicates, overlaps with S4/S3/S2/SLID and unlabeled images. Near-duplicates: mirror-aware 256-bit dHash, Hamming <= 16, plus Roboflow base-name grouping.", "",
         "| Set | Files | Unique photos (groups) | Kept | pterygium | normal | other | Copies removed | Pool duplicates | Overlap with S4 | Overlap with other sources | No label |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, v in summ.items():
        dr = v["dropped_reasons"]; kl = v["kept_by_label"]
        L.append(f"| {s} | {v['files']:,} | {v['groups']:,} | {v['kept']:,} | {kl.get('pterygium', 0):,} | {kl.get('normal', 0):,} | {kl.get('other', 0):,} | "
                 f"{dr.get('augmented copy (kept the cleanest member)', 0):,} | {dr.get('duplicate of a photo in another pool set', 0) + dr.get('near-duplicate group (kept one)', 0):,} | "
                 f"{sum(c for r_, c in dr.items() if 'S4' in r_):,} | {sum(c for r_, c in dr.items() if r_.startswith('overlaps') and 'S4' not in r_):,} | {dr.get('no annotation (true label unknown)', 0):,} |")
    L += ["", "No pinguecula images exist in these three sets; `kyudi/eye-condision` (the only pool source that has them) has not been downloaded.", "",
          "Other-disease sub-classes kept (clinical-style negatives): " + "; ".join(f"{s}: {v['kept_other_by_sub']}" for s, v in summ.items()), ""]
    (ROOT / "docs/results/phone_pool_audit.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    # contact sheet: 8 kept images per class (pterygium / normal / each other sub-class)
    random.seed(4); kept = [o for o in out if o["keep"]]; rowsimg = []
    for lab in ("pterygium", "normal", "cataract", "stye", "conjunctivitis"):
        pool_ = [o for o in kept if (o["label"] == lab or (o["label"] == "other" and o["sub_classes"] == lab))]
        if not pool_: continue
        sel = random.sample(pool_, min(8, len(pool_))); tiles = []
        for o in sel:
            im = cv2.imread(str(POOL / o["file"])); h, w = im.shape[:2]
            for c, x0, y0, x1, y1 in json.loads(o["boxes"]):
                cv2.rectangle(im, (int(x0 * w), int(y0 * h)), (int(x1 * w), int(y1 * h)), (0, 0, 255) if c == "pterygium" else (0, 200, 0), 3)
            tiles.append(cv2.resize(im, (200, 200)))
        while len(tiles) < 8: tiles.append(np.zeros((200, 200, 3), np.uint8))
        row = np.hstack(tiles); cv2.putText(row, f"{lab} ({len(pool_)} kept)", (6, 20), 0, 0.65, (0, 255, 255), 2); rowsimg.append(row)
    cv2.imwrite(str(ROOT / "docs/results/phone_pool_samples_audited.jpg"), np.vstack(rowsimg))
    print("\n".join(L))


if __name__ == "__main__":
    main()
