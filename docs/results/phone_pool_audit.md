# Phone-pool audit

3 Roboflow sets (CC BY 4.0), 20,765 files -> **3,681 kept** after removing augmented copies, cross-set duplicates, overlaps with S4/S3/S2/SLID and unlabeled images. Near-duplicates: mirror-aware 256-bit dHash, Hamming <= 16, plus Roboflow base-name grouping.

| Set | Files | Unique photos (groups) | Kept | pterygium | normal | other | Copies removed | Pool duplicates | Overlap with S4 | Overlap with other sources | No label |
|---|---|---|---|---|---|---|---|---|---|---|---|
| allwithouttest | 3,305 | 1,176 | 98 | 21 | 7 | 70 | 316 | 2,276 | 0 | 615 | 0 |
| eyedisease | 792 | 792 | 109 | 0 | 72 | 37 | 0 | 465 | 0 | 218 | 0 |
| mongta | 16,668 | 4,384 | 3,474 | 37 | 665 | 2,772 | 9,200 | 1,166 | 0 | 2,559 | 269 |

No pinguecula images exist in these three sets; `kyudi/eye-condision` (the only pool source that has them) has not been downloaded.

Other-disease sub-classes kept (clinical-style negatives): allwithouttest: {'cataract': 31, 'conjunctivitis': 17, 'stye': 22}; eyedisease: {'stye': 33, 'cataract': 4}; mongta: {'stye': 420, 'conjunctivitis': 306, 'cataract': 2040, 'cataract+normal': 2, 'normal+stye': 3, 'conjunctivitis+normal': 1}

