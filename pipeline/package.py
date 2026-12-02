"""Build the deploy package: one file, nzciv.zip in the project root. It unzips to a nzciv/ folder holding the static
site, ready to upload as /nzciv/. (dist/nzciv/ is the same folder unzipped, kept for local testing.)

The site gets a copy of the source code as nzciv-source.zip, linked from the in-app help, so anyone can download,
run and remix it. Both zips are deterministic (sorted entries, fixed timestamps), so rebuilding from unchanged files
gives byte-identical archives.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

from .core.paths import ROOT, WEB

NAME = "nzciv"
DIST = ROOT / "dist"
SITE = DIST / NAME
SOURCE_ZIP = f"{NAME}-source.zip"

# What goes into the source zip (relative to ROOT). Downloads, caches and build output are left out: anyone can
# recreate them with `uv run --frozen python -m pipeline all`. NEEDS.md (optional keys and seeds) ships because the README links
# it. Working notes for the port (CLAUDE.md, PORT_PLAN.md, PLAN.md, DECISIONS.md), out/, data/ and .env never ship.
SOURCE_ITEMS = ["README.md", "LICENSE", "NEEDS.md", "pyproject.toml", "uv.lock", ".gitignore", "docs", "pipeline", "tests",
                "web"]
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".part"}
# Dev-only pages (art gallery, trailer maker) ship in the source zip but not on the public site.
SITE_SKIP_DIRS = {"dev"}

ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _files(base: Path, rel_items):
    for item in rel_items:
        p = base / item
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not (SKIP_NAMES & set(f.relative_to(base).parts)) and f.suffix not in SKIP_SUFFIXES:
                    yield f


def _git_files(*args: str) -> set[Path] | None:
    """Paths `git ls-files` lists with these options, or None outside a git checkout (an unzipped source zip)."""
    if not (ROOT / ".git").exists():
        return None
    try:
        out = subprocess.run(["git", "ls-files", "-z", *args], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return {ROOT / p for p in out.decode("utf-8").split("\0") if p}


def _zip(path: Path, files, base: Path, prefix: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(set(files), key=lambda f: f.relative_to(base).as_posix()):
            info = zipfile.ZipInfo(f"{prefix}/{f.relative_to(base).as_posix()}", ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, f.read_bytes(), compresslevel=9)
    tmp.replace(path)
    return path.stat().st_size


def cmd_package() -> None:
    missing = [p for p in ("data/cities.json", "data/world.json", "index.html") if not (WEB / p).exists()]
    if missing:
        raise SystemExit(f"web/ is incomplete ({', '.join(missing)} missing): run `uv run --frozen python -m pipeline all` first")
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)

    # Git-ignored files never ship. Untracked files that are not ignored do ship (new work may not be committed yet),
    # but are listed so a stray scratch file is noticed before the zip is uploaded.
    ignored = _git_files("--others", "--ignored", "--exclude-standard") or set()
    untracked = _git_files("--others", "--exclude-standard") or set()

    # 1. The site: web/ without the dev pages.
    n_site = 0
    for f in _files(WEB, ["."]):
        rel = f.relative_to(WEB)
        if rel.parts[0] in SITE_SKIP_DIRS or f in ignored:
            continue
        dst = SITE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        n_site += 1

    # 2. The source code, served next to the site.
    src_files = [f for f in _files(ROOT, SOURCE_ITEMS) if f not in ignored]
    stray = sorted(f.relative_to(ROOT).as_posix() for f in src_files if f in untracked)
    if stray:
        print(f"  WARNING {len(stray)} file(s) not tracked by git are in the package: {', '.join(stray[:20])}"
              + (" …" if len(stray) > 20 else ""))
    src_size = _zip(SITE / SOURCE_ZIP, src_files, ROOT, NAME)

    # 3. The whole site as one zip, for uploading.
    bundle = ROOT / f"{NAME}.zip"
    site_size = _zip(bundle, _files(SITE, ["."]), SITE, NAME)
    (DIST / f"{NAME}-site.zip").unlink(missing_ok=True)  # older layout

    mb = lambda b: f"{b / 1e6:.1f} MB"
    print(f"{bundle.name}  ({mb(site_size)})  ← upload this: it unzips to {NAME}/ ({n_site} site files + {SOURCE_ZIP})")
    print(f"  {SOURCE_ZIP}: {len(src_files)} files, {mb(src_size)}")
