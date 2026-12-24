"""Pack skill/agentzero/ into dist/agentzero-skill.zip for upload to a skill marketplace.

    python skill/build_zip.py

Checks first that SKILL.md has a name and description and that no file links to a website
(marketplace listings may not link elsewhere). Cache folders are left out.
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent / "agentzero"
DIST = Path(__file__).resolve().parent.parent / "dist"
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache"}
SKIP_SUFFIXES = {".pyc", ".sqlite", ".sqlite3", ".db"}
SKIP_NAMES = {"agentzero-memory.json"}  # someone's saved questions
LINK = re.compile(r"https?://", re.IGNORECASE)


def files(root: Path = SKILL) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file()
                  and not SKIP_DIRS.intersection(p.relative_to(root).parts)
                  and p.suffix not in SKIP_SUFFIXES and p.name not in SKIP_NAMES)


def problems(root: Path = SKILL) -> list[str]:
    found = []
    skill_md = root / "SKILL.md"
    if not skill_md.is_file():
        return ["SKILL.md is missing"]
    head = skill_md.read_text(encoding="utf-8").split("---")
    front = head[1] if len(head) > 2 else ""
    for field in ("name", "description"):
        if not re.search(rf"^{field}:\s*\S", front, re.MULTILINE):
            found.append(f"SKILL.md front matter has no {field}")
    for path in files(root):
        if LINK.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.append(f"{path.relative_to(root)} links to a website")
    return found


def build(root: Path = SKILL, out: Path = DIST / "agentzero-skill.zip") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files(root):
            zf.write(path, Path(root.name) / path.relative_to(root))
    return out


if __name__ == "__main__":
    issues = problems()
    if issues:
        print("not packed:\n  " + "\n  ".join(issues))
        sys.exit(1)
    out = build()
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    print(f"packed {len(names)} files into {out} ({out.stat().st_size:,} bytes)")
    for name in names:
        print(f"  {name}")
