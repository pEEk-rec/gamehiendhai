"""
External data audit (final-build-plan §2a). Latest Roboflow export per source: S2 v3i, S3 v2i, S4 v2i.

Finds augmented copies and near-duplicates (256-bit dHash, mirror-aware) within a source, across sources, and
against SLID (the training set). Writes:
  ml/data/external/clean_index.csv   one row per image: source, file, label, keep, reason, cluster
  docs/results/external_audit.md     summary table for the slides

  ml/.venv/Scripts/python -I ml/v3/audit_external.py
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "ml/data/external"
SLID = ROOT / "ml/data/v2/images"
SRC = {
    "S2": EXT / "S2/x/Pterygium_Segmentation.v3i.coco-segmentation",
    "S3": EXT / "S3/x/eye_segment.v2i.coco-segmentation",
    "S4": EXT / "S4/x/BR-Pterygium_Dataset.v2i.folder",
}
HAM = 16  # of 256 bits: near-duplicate threshold (checked against the nearest-neighbour histogram below)
LUT = np.array([bin(i).count("1") for i in range(256)], np.uint8)


def dhash(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    s = cv2.resize(g, (17, 16), interpolation=cv2.INTER_AREA)
    return np.packbits((s[:, 1:] > s[:, :-1]).ravel())  # 256 bits -> 32 bytes


def hashes(path: Path) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    img = cv2.imread(str(path))
    return dhash(img), dhash(img[:, ::-1]), (img.shape[1], img.shape[0])


def s3_label(cats: set[str]) -> str:
    if "pterygium" in cats: return "pterygium"
    if "pingecula" in cats: return "pinguecula"
    return "other"  # cataract or eye only: a look-alike / normal for this task


def collect() -> list[dict]:
    rows: list[dict] = []
    for sp in ("train", "valid", "test"):  # S2 / S3: COCO
        for s in ("S2", "S3"):
            f = SRC[s] / sp / "_annotations.coco.json"
            if not f.exists(): continue
            d = json.loads(f.read_text())
            cname = {c["id"]: c["name"] for c in d["categories"]}
            cats = defaultdict(set)
            for a in d["annotations"]: cats[a["image_id"]].add(cname[a["category_id"]])
            for im in d["images"]:
                c = cats[im["id"]]
                if s == "S2": lab = "pterygium" if "pterygium" in c else "unknown"
                else: lab = s3_label(c)
                rows.append({"source": s, "path": SRC[s] / sp / im["file_name"], "split": sp, "label": lab, "cats": "+".join(sorted(c))})
    for sp in ("train", "valid", "test"):  # S4: folders
        for cls in ("Pterygium", "No Pterygium"):
            d = SRC["S4"] / sp / cls
            if d.is_dir():
                for p in d.iterdir():
                    rows.append({"source": "S4", "path": p, "split": sp, "label": "pterygium" if cls == "Pterygium" else "other", "cats": cls})
    for r in rows:
        r["file"] = str(r["path"].relative_to(EXT)).replace("\\", "/")
        r["base"] = re.split(r"\.rf\.", r["path"].name)[0]
    return rows


def main() -> None:
    rows = collect()
    slid = sorted(SLID.glob("*.jpg"))
    items = [{"source": r["source"], "file": r["file"], "path": r["path"]} for r in rows] + \
            [{"source": "SLID", "file": p.name, "path": p} for p in slid]
    H, HM, size = [], [], []
    for it in items:
        a, b, s = hashes(it["path"]); H.append(a); HM.append(b); size.append(s)
    H, HM = np.array(H), np.array(HM)
    n = len(items); src = np.array([i["source"] for i in items])

    # nearest neighbour (excluding self) distance histogram, to sanity-check the threshold
    parent = list(range(n))
    def find(x):
        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
        return x
    nn = np.full(n, 999)
    for s in range(0, n, 150):
        blk = H[s:s + 150]
        d = np.minimum(LUT[blk[:, None, :] ^ H[None, :, :]].sum(2), LUT[blk[:, None, :] ^ HM[None, :, :]].sum(2))
        for k in range(d.shape[0]): d[k, s + k] = 999
        nn[s:s + 150] = d.min(1)
        for k, j in zip(*np.nonzero(d <= HAM)):
            ra, rb = find(s + k), find(j)
            if ra != rb: parent[ra] = rb
    first = {}  # Roboflow augmented copies share the original's base name (rotated/cropped ones defeat the hash)
    for i, r in enumerate(rows):
        k = (r["source"], r["base"])
        if k in first:
            ra, rb = find(i), find(first[k])
            if ra != rb: parent[ra] = rb
        else: first[k] = i
    hist = Counter(int(min(v // 8 * 8, 64)) for v in nn)
    cl = np.array([find(i) for i in range(n)])
    members = defaultdict(list)
    for i, c in enumerate(cl): members[c].append(i)

    # decide keep / drop per external image
    out = []
    for i, r in enumerate(rows):
        m = members[cl[i]]
        srcs = {src[j] for j in m}
        reason = ""
        if "SLID" in srcs: reason = "overlaps SLID (training data)"
        elif r["source"] != "S4" and "S4" in srcs: reason = "overlaps S4 (held-out external test)"
        elif r["source"] == "S4" and (srcs - {"S4"}): reason = "overlaps another external source"
        elif r["label"] == "unknown": reason = "no pterygium mask, true label unknown"
        else:
            ext_m = sorted(j for j in m if src[j] == r["source"])
            if ext_m[0] != i: reason = "augmented/near-duplicate copy (first member kept)"
        out.append({**r, "w": size[i][0], "h": size[i][1], "cluster": f"c{cl[i]}", "keep": int(reason == ""), "reason": reason})

    with open(EXT / "clean_index.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["source", "file", "label", "orig_split", "cats", "width", "height", "cluster", "keep", "reason"])
        for o in out: w.writerow([o["source"], o["file"], o["label"], o["split"], o["cats"], o["w"], o["h"], o["cluster"], o["keep"], o["reason"]])

    # report
    L = ["# External data audit", "", "Latest export per source (S2 v3i, S3 v2i, S4 v2i). Near-duplicates = 256-bit dHash Hamming <= "
         f"{HAM}, mirror-aware, across all external images and the {len(slid)} SLID images.", "",
         "| Source | Files | Unique after de-dup | Kept | Pterygium | Pinguecula | Other | Dropped: SLID overlap | Dropped: cross-source | Dropped: copies | Unlabeled |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in ("S2", "S3", "S4"):
        rs = [o for o in out if o["source"] == s]; kept = [o for o in rs if o["keep"]]
        cnt = Counter(o["label"] for o in kept)
        rc = Counter(o["reason"].split(" (")[0] for o in rs if o["reason"])
        L.append(f"| {s} | {len(rs)} | {len({o['cluster'] for o in rs})} | {len(kept)} | {cnt['pterygium']} | {cnt['pinguecula']} | {cnt['other']} | "
                 f"{rc['overlaps SLID']} | {rc['overlaps S4'] + rc['overlaps another external source']} | {rc['augmented/near-duplicate copy']} | {rc['no pterygium mask, true label unknown']} |")
    L += ["", "## Split leakage inside the Roboflow exports (same cluster in several original splits)", ""]
    for s in ("S2", "S3", "S4"):
        sp = defaultdict(set)
        for o in out:
            if o["source"] == s: sp[o["cluster"]].add(o["split"])
        L.append(f"- {s}: {sum(len(v) > 1 for v in sp.values())} clusters appear in more than one of train/valid/test "
                 f"(so Roboflow's own splits are not a safe held-out set; we re-split by cluster)")
    L += ["", "## Image sizes (width x height, median of kept)", ""]
    for s in ("S2", "S3", "S4"):
        k = [o for o in out if o["source"] == s and o["keep"]]
        if k: L.append(f"- {s}: median {int(np.median([o['w'] for o in k]))} x {int(np.median([o['h'] for o in k]))}, range width {min(o['w'] for o in k)}-{max(o['w'] for o in k)}")
    L += ["", "## Nearest-neighbour Hamming distance histogram (all images; near-dup threshold = " + str(HAM) + ")", "",
          "| distance bucket | images |", "|---|---|"] + [f"| {k}-{k + 7} | {v} |" for k, v in sorted(hist.items())]
    (ROOT / "docs/results").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/results/external_audit.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
