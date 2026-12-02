"""Name matching that ignores macrons, case and dual-name spacing (PORT_PLAN D13).

Official names keep their macrons everywhere they are shown; these helpers are only for comparing
names ("Taupo" finds "Taupō", "AORAKI / MOUNT COOK" finds "Aoraki/Mount Cook"). The browser's search
`norm()` follows the same rule.
"""

from __future__ import annotations

import re
import unicodedata

MACRON = "̄"  # COMBINING MACRON
_SLASH = re.compile(r"\s*/\s*")
_SPACE = re.compile(r"\s+")


def fold(name: str | None) -> str:
    """Macron-insensitive, case-insensitive key: NFD, drop U+0304, casefold, NFC again.

    Whitespace is collapsed and trimmed, and the dual-name separator is spaced one way ("a / b" and
    "a/b" both fold to "a/b"), because LINZ writes it both ways. Other accents are kept.
    """
    if not name:
        return ""
    s = unicodedata.normalize("NFD", name).replace(MACRON, "").casefold()
    s = _SPACE.sub(" ", _SLASH.sub("/", unicodedata.normalize("NFC", s))).strip()
    return s


def dual_parts(name: str | None) -> list[str]:
    """The parts of a dual name ("Aoraki/Mount Cook" → ["Aoraki", "Mount Cook"]); a plain name gives [name]."""
    if not name:
        return []
    return [p for p in (s.strip() for s in name.split("/")) if p]
