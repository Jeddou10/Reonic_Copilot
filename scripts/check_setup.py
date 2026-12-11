"""Quick health check for a teammate's machine: uv run python scripts/check_setup.py"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ok = True


def check(label: str, cond: bool, hint: str = "") -> None:
    global ok
    ok &= cond
    print(f"[{'ok' if cond else 'MISSING'}] {label}" + ("" if cond else f"  -> {hint}"))


check("python >= 3.11", sys.version_info >= (3, 11), "install Python 3.11+")
check("uv installed", shutil.which("uv") is not None, "https://docs.astral.sh/uv/")
check("node installed", shutil.which("node") is not None, "needed for the frontend")
check(".env present", (ROOT / ".env").exists(), "copy .env.example to .env")
env_text = (ROOT / ".env").read_text(encoding="utf-8") if (ROOT / ".env").exists() else ""
check("OPENAI_API_KEY set", "OPENAI_API_KEY=sk" in env_text or bool(os.environ.get("OPENAI_API_KEY")), "add your key to .env")
raw = ROOT / "data" / "raw"
check("checklist data", (raw / "checklist" / "checklist.example.en.json").exists(), "run scripts/setup_data.py")
check("3 transcripts", len(list((raw / "transcripts").glob("*.json"))) == 3, "run scripts/setup_data.py")
check("48 images", len(list((raw / "images").glob("*.jpeg"))) == 48, "run scripts/setup_data.py")
cat = ROOT / "data" / "catalog" / "photos.json"
check("photo catalog", cat.exists() and len(json.loads(cat.read_text(encoding="utf-8"))) > 0, "see docs/data/PHOTO_CATALOG.md")
print("\nAll good." if ok else "\nFix the items above.")
sys.exit(0 if ok else 1)
