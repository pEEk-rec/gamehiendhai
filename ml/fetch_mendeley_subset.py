"""
Download only the folders we need from the Mendeley "Eye Disease Image Dataset"
(doi:10.17632/s9bfhswzjb.1, CC BY 4.0) without fetching the whole 1.6 GB zip.
The zip is read over HTTP range requests and only matching entries are extracted.

Usage:
    ml/.venv/bin/python ml/fetch_mendeley_subset.py --list
    ml/.venv/bin/python ml/fetch_mendeley_subset.py --out ../data/mendeley --match pterygium --match healthy
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from remotezip import RemoteZip

ORIGINAL_ZIP = (
    "https://data.mendeley.com/public-files/datasets/s9bfhswzjb/files/"
    "13267974-54bf-42b0-87cb-f691b48ba384/file_downloaded"
)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".bmp")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="print folder counts and exit")
    parser.add_argument("--out", type=Path, default=Path("data/mendeley"))
    parser.add_argument("--match", action="append", default=[], help="case-insensitive folder substring")
    args = parser.parse_args()

    with RemoteZip(ORIGINAL_ZIP) as zf:
        entries = [i for i in zf.infolist() if i.filename.lower().endswith(IMAGE_EXT)]
        folders = Counter(str(Path(i.filename).parent) for i in entries)
        if args.list or not args.match:
            for folder, n in sorted(folders.items()):
                print(f"{n:6d}  {folder}")
            return

        wanted = [
            i for i in entries
            if any(m.lower() in str(Path(i.filename).parent).lower() for m in args.match)
        ]
        print(f"extracting {len(wanted)} images ({sum(i.compress_size for i in wanted) / 1e6:.1f} MB)")
        args.out.mkdir(parents=True, exist_ok=True)
        for n, info in enumerate(wanted, 1):
            zf.extract(info, args.out)
            if n % 50 == 0:
                print(f"  {n}/{len(wanted)}")
        print("done")


if __name__ == "__main__":
    main()
