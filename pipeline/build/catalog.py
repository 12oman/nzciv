"""sources.json – the Almanac's bibliography, generated from the registry + manifests.

Only the sources that a discovered builder reads (its REQUIRES) are listed, so a source module that no builder
uses is not cited. Each source cites only the raw
files its latest process() used (interim "files"), or every manifest entry if it did not say.
"""

import re

from ..core.fetch import read_manifest
from ..core.store import load_interim_payload, write_web
from ..sources import SOURCES

REQUIRES: list[str] = []
PRODUCES = ["sources.json"]
RUN_LAST = True


_WAYBACK = re.compile(r"^https?://web\.archive\.org/web/(\d{8,14})[a-z_]*/(https?://.+)$")


def archived(url: str) -> dict:
    """For an Internet Archive URL, the publisher's own URL and the snapshot (DECISIONS D5.5: record both)."""
    m = _WAYBACK.match(url or "")
    return {"original_url": m.group(2), "snapshot": m.group(1)} if m else {}


def used_source_ids(builders: dict) -> set[str]:
    """Source ids named in any builder's REQUIRES."""
    return {req for mod in builders.values() for req in getattr(mod, "REQUIRES", [])}


def build() -> None:
    from . import BUILDERS  # here, not at import time: the package imports this module while discovering builders

    used = used_source_ids(BUILDERS)
    out = []
    for s in SOURCES:
        if s.id not in used:
            continue
        try:
            payload = load_interim_payload(s.id)
        except FileNotFoundError:
            payload = {}
        manifest = read_manifest(s.id)
        files_used = payload.get("files")  # raw files the latest process() said it used, else cite them all
        names = sorted(manifest) if files_used is None else [f for f in sorted(files_used) if f in manifest]
        if files_used is not None and len(names) < len(files_used):
            print(f"    ! {s.id}: {len(files_used) - len(names)} used file(s) missing from manifest")
        files = [
            {"file": name, "url": m["url"], "retrieved": m["retrieved"], "sha256": m["sha256"], "bytes": m["bytes"],
             **archived(m["url"])}
            for name in names
            for m in [manifest[name]]
        ]
        vintage = payload.get("vintage")
        out.append({**s.info.to_dict(), "vintage": vintage, "files": files})
    missing = sorted(used - {s.id for s in SOURCES} - {r for r in used if r.startswith("_") or r.endswith(".json")})
    if missing:
        print(f"    ! required but not registered as sources: {', '.join(missing)}")
    write_web("sources.json", out)
    print(f"    {len(out)} sources cited (those the builders read)")
