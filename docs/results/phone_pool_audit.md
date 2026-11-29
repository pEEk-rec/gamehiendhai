# Phone-pool audit

3 Roboflow sets (CC BY 4.0), 20,765 files -> **3,681 kept** after removing augmented copies, cross-set duplicates, overlaps with S4/S3/S2/SLID and unlabeled images. Near-duplicates: mirror-aware 256-bit dHash, Hamming <= 16, plus Roboflow base-name grouping.

| Set | Files | Unique photos (groups) | Kept | pterygium | normal | other | Copies removed | Pool duplicates | Overlap with S4 | Overlap with other sources | No label |
|---|---|---|---|---|---|---|---|---|---|---|---|
| allwithouttest | 3,305 | 1,176 | 98 | 21 | 7 | 70 | 316 | 2,276 | 0 | 615 | 0 |
| eyedisease | 792 | 792 | 109 | 0 | 72 | 37 | 0 | 465 | 0 | 218 | 0 |
| mongta | 16,668 | 4,384 | 3,474 | 37 | 665 | 2,772 | 9,200 | 1,166 | 0 | 2,559 | 269 |

No pinguecula images exist in these three sets; `kyudi/eye-condision` (the only pool source that has them) has not been downloaded.

Other-disease sub-classes kept (clinical-style negatives): allwithouttest: {'cataract': 31, 'conjunctivitis': 17, 'stye': 22}; eyedisease: {'stye': 33, 'cataract': 4}; mongta: {'stye': 420, 'conjunctivitis': 306, 'cataract': 2040, 'cataract+normal': 2, 'normal+stye': 3, 'conjunctivitis+normal': 1}


## Provenance screen (added)
A text / figure-page / watermark heuristic flagged 102 of 4,504 S3 + pool images (no OCR available). Visual review of the first 60 confirmed at least 15 with stock-site watermarks, rotated paper-figure captions, an infographic and a captioned journal figure; the rest were mostly white-background stock photos. The 4 flagged pterygium images were checked one by one: none had text (eyelashes and hair had triggered the detector), so they are kept. The other 98 flagged images (all negatives: {('S3', 'other'): 8, ('S3', 'pinguecula'): 1, ('POOL', 'other'): 69, ('POOL', 'normal'): 20}) are excluded from classifier training (ml/data/provenance_exclude.csv).
