"""resources.json placeholder until the NZ resources land (M5, PORT_PLAN §5.11; the US builder is in
_pending/resources.py).

Writes an empty, contract-valid resources.json (no types, no items, an empty summary keyed by regions), so
`pipeline build` runs end to end and regions.py's energy code path sees "no MW types yet" (energy null). Replace
this module with the ported builder in M5.
"""

from __future__ import annotations

from ..core.store import write_web

REQUIRES: list[str] = ["_world", "cities.json"]
PRODUCES = ["resources.json"]

PLACEHOLDER = {"types": [], "items": [],
               "summary": {"note": "Power stations, mines and farm resources are not on the map yet; they come in a later update.", "national": {}, "regions": {}}}


def build() -> None:
    write_web("resources.json", PLACEHOLDER)
    print("    placeholder: no resources until M5")
