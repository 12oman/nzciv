"""Optional API keys and settings, from the environment or a repo-root .env file (PORT_PLAN §11).

    from pipeline.core import env
    key = env.get("STATSNZ_ADE_KEY")          # None when unset: take the keyless route
    key = env.require("LRIS_API_KEY", "the official LCDB download")   # raises MissingKeyError

os.environ wins over .env. The .env format: one KEY=value per line, blank lines and `#` comments ignored, an optional
leading `export `, and optional single or double quotes around the value (an unquoted value ends at ` #`).
.env is git-ignored. Nothing here prints or logs a value; error messages name the variable only.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .paths import ROOT

ENV_FILE = ROOT / ".env"
_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


class MissingKeyError(RuntimeError):
    """A required key or setting is not set in the environment or in .env."""


def parse(text: str) -> dict[str, str]:
    """Parse .env text into {KEY: value}. Malformed lines are skipped (their content is never echoed)."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") or line.startswith("export\t"):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not _KEY.match(key):
            continue
        value = value.strip()
        if value and value[0] in "'\"":  # quoted: up to the closing quote (anything after it is a comment)
            end = value.find(value[0], 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        out[key] = value
    return out


def load(path: Path | str | None = None) -> dict[str, str]:
    """The .env file as a dict ({} if there is none). Read fresh on every call: the file is tiny."""
    p = Path(path) if path is not None else ENV_FILE
    try:
        return parse(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def get(name: str, default: str | None = None, *, path: Path | str | None = None) -> str | None:
    """os.environ[name] if set and non-empty, else the .env value if non-empty, else `default`."""
    value = os.environ.get(name)
    if value:
        return value
    value = load(path).get(name)
    return value if value else default


def has(name: str, *, path: Path | str | None = None) -> bool:
    return get(name, path=path) is not None


def require(name: str, purpose: str, *, path: Path | str | None = None) -> str:
    """The value of `name`, or MissingKeyError naming the variable (never a value) and pointing to NEEDS.md."""
    value = get(name, path=path)
    if value is None:
        raise MissingKeyError(
            f"{name} is not set; it is needed for {purpose}. Set it in your environment or in {ENV_FILE.name} at the "
            f"repo root ({name}=...). NEEDS.md lists every key, what it unlocks and where to register."
        )
    return value
