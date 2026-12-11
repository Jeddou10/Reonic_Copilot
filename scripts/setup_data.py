"""Unpack the organizers' Reonic data into data/raw/.

The raw data is not committed to git. Every teammate runs this once after cloning:

    uv run python scripts/setup_data.py --src <folder with data_reonic_.zip>

The source folder defaults to REONIC_DATA_DIR from .env, or the sibling hackathon folder.
Result:
    data/raw/checklist/   checklist.types.ts, checklist.example.en.json
    data/raw/transcripts/ transcript-1.json .. transcript-3.json
    data/raw/images/      48 AI-generated site photos
"""
from __future__ import annotations

import argparse
import io
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DEFAULT_SRC = ROOT.parent / "2026_12_11_munich_csse_Hackathon" / "2026_12_11_munich_csse_Hackathon"


def _skip(name: str) -> bool:
    return name.startswith("__MACOSX") or name.endswith("/") or Path(name).name.startswith("._")


def _extract_images(zf: zipfile.ZipFile) -> int:
    out = RAW / "images"
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for info in zf.infolist():
        if _skip(info.filename) or not info.filename.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        (out / Path(info.filename).name).write_bytes(zf.read(info))
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", type=Path, default=Path(os.environ.get("REONIC_DATA_DIR", DEFAULT_SRC)))
    args = parser.parse_args()
    src = args.src if args.src.is_absolute() else (ROOT / args.src)
    data_zip = src / "data_reonic_.zip"
    if not data_zip.exists():
        raise SystemExit(f"Not found: {data_zip}. Pass --src pointing at the folder holding data_reonic_.zip")

    images = 0
    with zipfile.ZipFile(data_zip) as zf:
        for info in zf.infolist():
            name = info.filename
            if _skip(name):
                continue
            base = Path(name).name
            if base.endswith(".zip"):
                images += _extract_images(zipfile.ZipFile(io.BytesIO(zf.read(info))))
                continue
            sub = "transcripts" if base.startswith("transcript") else "checklist"
            (RAW / sub).mkdir(parents=True, exist_ok=True)
            (RAW / sub / base).write_bytes(zf.read(info))

    if images == 0:
        outer = src / "Hackathon Images (1).zip"
        if outer.exists():
            images = _extract_images(zipfile.ZipFile(outer))

    for sub in ("checklist", "transcripts", "images"):
        n = len(list((RAW / sub).glob("*")))
        print(f"data/raw/{sub}: {n} files")
    if images == 0:
        print("WARNING: no images extracted")


if __name__ == "__main__":
    main()
