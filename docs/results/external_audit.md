# External data audit

Latest export per source (S2 v3i, S3 v2i, S4 v2i). Near-duplicates = 256-bit dHash Hamming <= 16, mirror-aware, across all external images and the 2617 SLID images.

| Source | Files | Unique after de-dup | Kept | Pterygium | Pinguecula | Other | Dropped: SLID overlap | Dropped: cross-source | Dropped: copies | Unlabeled |
|---|---|---|---|---|---|---|---|---|---|---|
| S2 | 1273 | 531 | 426 | 426 | 0 | 0 | 0 | 0 | 606 | 241 |
| S3 | 1681 | 823 | 823 | 220 | 300 | 303 | 0 | 0 | 858 | 0 |
| S4 | 338 | 338 | 338 | 138 | 0 | 200 | 0 | 0 | 0 | 0 |

## Split leakage inside the Roboflow exports (same cluster in several original splits)

- S2: 0 clusters appear in more than one of train/valid/test (so Roboflow's own splits are not a safe held-out set; we re-split by cluster)
- S3: 236 clusters appear in more than one of train/valid/test (so Roboflow's own splits are not a safe held-out set; we re-split by cluster)
- S4: 0 clusters appear in more than one of train/valid/test (so Roboflow's own splits are not a safe held-out set; we re-split by cluster)

## Image sizes (width x height, median of kept)

- S2: median 640 x 640, range width 640-640
- S3: median 640 x 640, range width 640-640
- S4: median 640 x 640, range width 640-640

## Nearest-neighbour Hamming distance histogram (all images; near-dup threshold = 16)

| distance bucket | images |
|---|---|
| 0-7 | 1477 |
| 8-15 | 373 |
| 16-23 | 326 |
| 24-31 | 347 |
| 32-39 | 451 |
| 40-47 | 608 |
| 48-55 | 593 |
| 56-63 | 542 |
| 64-71 | 1192 |
