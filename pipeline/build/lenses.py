"""lenses.json placeholder until the NZ lenses land (M4, PORT_PLAN §5.7; the US builder is in _pending/lenses.py).

Writes an empty, contract-valid lenses.json (no groups, no lenses), so `pipeline build` runs end to end and the
browser gets a file. Replace this module with the ported builder in M4.
"""

from __future__ import annotations

from ..core.store import write_web

REQUIRES: list[str] = ["_world"]
PRODUCES = ["lenses.json"]

PLACEHOLDER = {"vintage": "2023 Census", "unit": None, "unit_rule": None, "groups": [], "lenses": []}


def build() -> None:
    write_web("lenses.json", PLACEHOLDER)
    print("    placeholder: no lenses until M4")
