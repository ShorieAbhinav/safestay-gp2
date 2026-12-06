"""Create Group53-Chicago-GP2.zip from the repository, without secrets or raw data.

Run from the repository root: python scripts/make_submission_zip.py
Excluded: .env, .git, .venv, caches of tools, data/raw, cache/chicago_raw (raw
incident pages), previous zip files and .DS_Store. The cache that remains
(boundaries, API and conversation responses) is far below the 200 MB limit.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Group53-Chicago-GP2.zip"
SKIP_DIRS = {".git", ".venv", ".pytest_cache", "__pycache__", ".ruff_cache", "node_modules"}
SKIP_PREFIXES = (("data", "raw"), ("cache", "chicago_raw"))
SKIP_NAMES = {".env", ".DS_Store"}


def keep(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = rel.parts
    if any(part in SKIP_DIRS for part in parts) or rel.name in SKIP_NAMES:
        return False
    if any(parts[:len(prefix)] == prefix for prefix in SKIP_PREFIXES):
        return False
    if rel.suffix == ".zip":
        return False
    return True


def main():
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and keep(p))
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("Group53-Chicago-GP2") / path.relative_to(ROOT))
    size = OUT.stat().st_size / 1024 / 1024
    names = zipfile.ZipFile(OUT).namelist()
    assert not any(n.endswith("/.env") for n in names), "the .env file must never be archived"
    print(f"{len(files)} files, {size:.1f} MB -> {OUT.name}")
    missing = [n for n in ("report/Group53-Chicago-Report.pdf", "README.md", ".env.example", "app.py") if "Group53-Chicago-GP2/" + n not in names]
    if missing:
        print("WARNING missing:", missing, file=sys.stderr)
    if not any(n.startswith("Group53-Chicago-GP2/ai_transcripts/") and n.endswith(".pdf") for n in names):
        print("WARNING: ai_transcripts/ has no PDF yet; add the chat PDFs and rerun.", file=sys.stderr)


if __name__ == "__main__":
    main()
