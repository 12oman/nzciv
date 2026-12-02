"""Citizens: each FUA's mix of people for the City View's person icons, from the 2023 Census (census23; PORT_PLAN §5.9,
DATA_CONTRACTS citizens.json).

Five rows per FUA, each a set of published census categories (``VAR_*`` fields, census23 VARS) added up:

* workforce: employed people 15+ by occupation, the 8 ANZSCO major groups (``VAR_2_701..708``), by usual residence;
* age: usual residents by 5-year age group (``VAR_1_49..67``) in 4 bands; the median is the published one only;
* commute: employed people 15+ by main means of travel to work (``VAR_2_773..783``), 6 groups; "did not go to
  work today" (``VAR_2_774``) and "not elsewhere included" are left out of the total;
* education: people 15+ by highest qualification (``VAR_2_238..249``), 5 groups; "not elsewhere included" left out;
* nativity: usual residents by birthplace, broad geographic areas (``VAR_1_124..132``): NZ-born and four overseas
  groups; "not elsewhere included" left out. There is no "born in this region" equivalent.

A row's ``total`` is the sum of its categories (the people who stated an answer in those categories), so every row
adds up exactly. FUA counts are sums over the FUA's SA2s (SA2 → FUA from the 2026 concordance). Census23 keeps these
topics by SA2 only, so an SA2 split between FUAs (or partly outside every FUA) is shared out by the census population
of its SA1s in each part (≈). Counts are randomly rounded to base 3 by Stats NZ and cells under 6 are suppressed
(null): a suppressed cell is left out of a sum, never replaced by 0, and a row with no published cell at all is null.

Icon counts (``figures``) use largest-remainder rounding, so each row's figures sum exactly to its icon count and the
frontend only draws them. ``specialists`` lists the categories whose share is at least SPECIALIST_HIGH or at most
SPECIALIST_LOW times the national share (up to MAX_HIGH over-represented, strongest first, then up to MAX_LOW
under-represented; categories under MIN_SHARE in both the FUA and NZ are skipped as noise), from unrounded shares.
``reliable`` is false for small regional centres (cities.json ``fua_class`` small_regional): with only a few thousand
people in a row, base-3 rounding and suppression move shares by more than a point.

The national row is the sum over every SA2 (the same rounded counts), so city and national shares are like for like.
The median age is Stats NZ's published median (place_summaries): for NZ the national value, for a city its principal
urban area's value when that area holds at least MEDIAN_MIN_SHARE of the FUA's people (DECISIONS D5.9, the cities.json
rule), else null.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["census23", "statsnz_concordance", "place_summaries", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "commute": 10}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2  # specialists kept: the strongest over- and under-represented categories
UNRELIABLE_CLASSES = {"small_regional"}
POP_FIELD = "VAR_1_3"  # census usually resident population count, 2023 (SA1 weights for split SA2s)
URBAN_CORE = "101"  # IFUA 2026 component type "Urban core"
MEDIAN_MIN_SHARE = 0.60  # same rule as cities.json medians (DECISIONS D5.9)


def _v(*nums: int, part: int = 1) -> list[str]:
    return [f"VAR_{part}_{n}" for n in nums]


def _g(key, label, icon, fields):
    return {"key": key, "label": label, "icon": icon, "lines": " + ".join(fields), "_fields": list(fields)}


GROUPS = {
    "workforce": [
        _g("executive", "Managers", "c-executive", _v(701, part=2)),
        _g("professional", "Professionals", "c-scholar", _v(702, part=2)),
        _g("technician", "Technicians and trades workers", "c-builder", _v(703, part=2)),
        _g("healer", "Community and personal service workers", "c-healer", _v(704, part=2)),
        _g("clerk", "Clerical and administrative workers", "c-clerk", _v(705, part=2)),
        _g("service", "Sales workers", "c-service", _v(706, part=2)),
        _g("maker", "Machinery operators and drivers", "c-maker", _v(707, part=2)),
        _g("labourer", "Labourers", "c-farmer", _v(708, part=2)),
    ],
    "age": [
        _g("child", "Children (0-14)", "c-child", _v(*range(49, 52))),
        _g("young", "Young adults (15-34)", "c-young", _v(*range(52, 56))),
        _g("midlife", "Middle-aged (35-64)", "c-midlife", _v(*range(56, 62))),
        _g("elder", "Elders (65 and over)", "c-elder", _v(*range(62, 68))),
    ],
    "commute": [
        _g("drove", "Drive a private or company car, truck or van", "c-car", _v(775, 776, part=2)),
        _g("passenger", "Passenger in a car, truck, van or company bus", "c-carpool", _v(777, part=2)),
        _g("transit", "Public bus, train or ferry", "c-transit", _v(778, 779, 782, part=2)),
        _g("walk_cycle", "Walk, jog or bicycle", "c-walk", _v(781, 780, part=2)),
        _g("home", "Work at home", "c-home", _v(773, part=2)),
        _g("other", "Other means", "c-bike", _v(783, part=2)),
    ],
    "education": [
        _g("none", "No qualification", "c-edu0", _v(238, part=2)),
        _g("school", "Level 1-3 certificate (incl. NCEA) or overseas secondary school", "c-edu1",
           _v(239, 240, 241, 249, part=2)),
        _g("post_school", "Level 4 certificate or level 5-6 diploma", "c-edu2", _v(242, 243, 244, part=2)),
        _g("bachelors", "Bachelor's degree or level 7 qualification", "c-edu3", _v(245, part=2)),
        _g("postgraduate", "Postgraduate, honours, master's or doctorate", "c-edu4", _v(246, 247, 248, part=2)),
    ],
    "nativity": [
        _g("nz_born", "Born in New Zealand", "c-local", _v(124)),
        _g("pacific", "Born in the Pacific Islands", "c-newcomer", _v(126)),
        _g("asia", "Born in Asia", "c-immigrant", _v(130)),
        _g("uk_ireland", "Born in the United Kingdom or Ireland", "c-abroad", _v(127)),
        _g("other_overseas", "Born elsewhere overseas (Australia, Europe, the Americas, Middle East, Africa, other)",
           "c-immigrant", _v(125, 128, 129, 131, 132)),
    ],
}
ROW_LABELS = {
    "workforce": "Employed people 15+ by occupation (ANZSCO major group), where they live",
    "age": "Usual residents by age",
    "commute": "Employed people 15+ by main means of travel to work on census day (those who did not go to work "
               "that day are left out)",
    "education": "People 15+ by highest qualification",
    "nativity": "Usual residents by birthplace",
}
ALL_FIELDS = sorted({f for gs in GROUPS.values() for g in gs for f in g["_fields"]})


# ---------------------------------------------------------------------------------------------- maths


def largest_remainder(values: dict[str, float], n: int) -> dict[str, int]:
    """Integer counts summing exactly to n, proportional to `values` (Hamilton's method).

    Ties in the remainders go to the larger value, then to the earlier key, so the result is deterministic.
    Negative values count as 0. All-zero input → all zeros.
    """
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def sa2_fua_shares(conc: dict, census: dict, fua_ids: set) -> dict[str, dict]:
    """{SA2: {FUA id or None: share}}: each SA2's share in each cities.json FUA (None = outside every FUA), by the 2023
    census population of its SA1s (the concordance's SA1 → SA2, FUA); an SA2 without people goes to its main FUA.
    Shared with districts.py (and the same rule as the cities.json GDP apportionment)."""
    cols = conc["sa1_cols"]
    si, s2, fi = cols.index("sa1"), cols.index("sa2"), cols.index("fua")
    ccols = census["sa1"]["cols"]
    pi = ccols.index(POP_FIELD)
    rows = census["sa1"]["rows"]
    pops: dict = defaultdict(lambda: defaultdict(float))
    for r in conc["sa1"]:
        rec = rows.get(r[si])
        p = rec[pi] if rec else None
        if p:
            pops[r[s2]][r[fi] if r[fi] in fua_ids else None] += p
    out = {}
    for sa2, m in conc["sa2_main"].items():
        by = pops.get(sa2)
        tot = sum(by.values()) if by else 0
        if tot > 0:
            out[sa2] = {f: p / tot for f, p in by.items() if p > 0}
        else:
            out[sa2] = {(m["fua"] if m["fua"] in fua_ids else None): 1.0}
    return out


def area_sums(sa2_rows: dict, sa2_cols: list, shares: dict, fields=ALL_FIELDS) -> tuple[dict, dict]:
    """({FUA: {field: Σ share × count}}, {"NZ": {...}}). A null (suppressed) cell is left out; a field with no
    published cell at all in an area stays None. SA2s missing from the concordance count for NZ only."""
    idx = {f: sa2_cols.index(f) for f in fields}
    fua: dict = defaultdict(lambda: dict.fromkeys(fields))
    nz = dict.fromkeys(fields)
    for sa2, vals in sa2_rows.items():
        sh = shares.get(sa2) or {}
        for f, i in idx.items():
            v = vals[i]
            if v is None:
                continue
            nz[f] = (nz[f] or 0) + v
            for fid, s in sh.items():
                if fid is None:
                    continue
                cur = fua[fid][f]
                fua[fid][f] = (cur or 0) + v * s
    return dict(fua), {"NZ": nz}


def row(rec: dict | None, name: str, median=None) -> dict | None:
    """One citizen row from summed fields. Null when any category has no published cell (never zeros)."""
    if not rec:
        return None
    raw = {}
    for g in GROUPS[name]:
        vals = [rec.get(f) for f in g["_fields"]]
        if all(v is None for v in vals):
            return None
        raw[g["key"]] = sum(v for v in vals if v is not None)
    counts = {k: int(round(v)) for k, v in raw.items()}
    total = sum(counts.values())
    if total <= 0:
        return None
    raw_total = sum(raw.values())
    out = {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()},
           "_raw": {k: v / raw_total for k, v in raw.items()}}
    if name in FIGURES:
        out["figures"] = largest_remainder(raw, FIGURES[name])
    if name == "age":
        out["median"] = round(median, 1) if median is not None else None
    if name == "education":
        out["degree_plus"] = round((counts["bachelors"] + counts["postgraduate"]) / total, 3)
    if name == "nativity":
        out["overseas_born"] = round((total - counts["nz_born"]) / total, 3)
    return out


def specialists(r: dict, nat: dict) -> list[dict]:
    hi, lo = [], []
    for name in GROUPS:
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        for k, s in a["_raw"].items():
            ns = b["_raw"][k]
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append((ratio, item))
            elif ratio <= SPECIALIST_LOW:
                lo.append((ratio, item))
    hi.sort(key=lambda x: -x[0])
    lo.sort(key=lambda x: x[0])
    return [i for _, i in hi[:MAX_HIGH]] + [i for _, i in lo[:MAX_LOW]]


def full_row(rec: dict | None, nat: dict | None, reliable: bool, median=None) -> dict | None:
    parts = {name: row(rec, name, median if name == "age" else None) for name in GROUPS}
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    parts["reliable"] = reliable
    return parts


def strip_raw(r: dict | None) -> dict | None:
    """Drop the unrounded shares kept for the specialist maths."""
    if r is None:
        return None
    for name in GROUPS:
        if r.get(name):
            r[name].pop("_raw", None)
    return r


# ---------------------------------------------------------------------------------------------- build


def principal_ur_medians(conc: dict, census: dict, ps: dict, fua_ids: set) -> dict[str, tuple]:
    """{FUA: (median age 2023 or None, UR name, UR share, core median or None)}: the principal urban area (largest
    Urban Rural area of the urban core) and its published median, used when it holds ≥ MEDIAN_MIN_SHARE of the FUA's
    people; below that the urban area's own median is returned last, to be shown labelled as the urban area's."""
    cols = conc["sa1_cols"]
    si, fi, ii, ui = cols.index("sa1"), cols.index("fua"), cols.index("ifua"), cols.index("ur")
    pi = census["sa1"]["cols"].index(POP_FIELD)
    rows = census["sa1"]["rows"]
    pop: dict = defaultdict(float)
    ur_pop: dict = defaultdict(lambda: defaultdict(float))
    for r in conc["sa1"]:
        rec = rows.get(r[si])
        p = (rec[pi] if rec else None) or 0
        if r[fi] not in fua_ids:
            continue
        pop[r[fi]] += p
        if r[ii] == URBAN_CORE:
            ur_pop[r[fi]][r[ui]] += p
    urs = ps["levels"].get("UR", {})
    out = {}
    for fid in fua_ids:
        if not ur_pop.get(fid) or not pop.get(fid):
            out[fid] = (None, None, 0.0, None)
            continue
        ur, p = max(ur_pop[fid].items(), key=lambda kv: (kv[1], kv[0]))
        share = p / pop[fid]
        rec = urs.get(ur) or {}
        val = ((rec.get("values") or {}).get("median_age") or {}).get("2023")
        med = val if share >= MEDIAN_MIN_SHARE else None
        out[fid] = (med, rec.get("name"), share, None if med is not None else val)
    return out


def build() -> None:
    c23_payload = load_interim_payload("census23")
    c23 = c23_payload["data"]
    conc = load_interim("statsnz_concordance")
    ps = load_interim("place_summaries")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    fua_ids = {c["id"] for c in cities}
    missing = [f for f in ALL_FIELDS if f not in c23["sa2"]["cols"]]
    if missing:
        raise ValueError(f"census23 lacks citizen fields {missing[:5]} (run: pipeline process census23)")

    shares = sa2_fua_shares(conc, c23, fua_ids)
    fua_sums, nz = area_sums(c23["sa2"]["rows"], c23["sa2"]["cols"], shares)
    nz_median = ((ps["levels"]["NZ"]["NZ"].get("values") or {}).get("median_age") or {}).get("2023")
    national = full_row(nz["NZ"], None, True, nz_median)
    if national is None:
        raise ValueError("census23 has no national citizen counts")
    medians = principal_ur_medians(conc, c23, ps, fua_ids)

    out = {}
    n_unrel = n_med = 0
    for c in cities:
        reliable = c.get("fua_class") not in UNRELIABLE_CLASSES
        n_unrel += not reliable
        med, ur_name, ur_share, core = medians.get(c["id"], (None, None, 0.0, None))
        n_med += med is not None
        out[c["id"]] = strip_raw(full_row(fua_sums.get(c["id"]), national, reliable, med))
        if out[c["id"]] and out[c["id"]].get("age") and core is not None:
            # Below the rule: the urban core's own published median, labelled as that urban area's (D5.9).
            out[c["id"]]["age"]["median_core"] = {"area": ur_name, "share": round(ur_share, 3), "value": core}
    national.pop("reliable", None)
    national["specialists"] = []
    strip_raw(national)

    groups = {name: [{k: v for k, v in g.items() if k != "_fields"} for g in gs] for name, gs in GROUPS.items()}
    doc = {
        "version": 1,
        "vintage": "2023 Census",
        "year": c23.get("year", 2023),
        "sources": ["census23", "place_summaries", "statsnz_concordance"],
        "rounded": True,
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": groups,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW, "median_min_share": MEDIAN_MIN_SHARE,
            "unreliable": sorted(UNRELIABLE_CLASSES),
            "text": (
                "≈ Counts are sums of 2023 Census counts of the urban area's SA2s (an SA2 split between urban "
                "areas is shared out by the census population of its SA1s). Stats NZ rounds each count to base 3 "
                "and suppresses counts under 6, which are left out, so small counts are fuzzy. A row's total is the people who gave "
                "an answer in its categories. Figures are rounded with the largest-remainder method so each row adds "
                f"up exactly. A specialist is a category whose share is at least {SPECIALIST_HIGH:g}× or at most "
                f"{SPECIALIST_LOW:g}× the New Zealand share (categories under {MIN_SHARE:.0%} both here and "
                f"nationally are skipped); up to {MAX_HIGH} over- and {MAX_LOW} under-represented are listed. Small "
                "regional centres are marked unreliable: rounding and suppression move their shares noticeably. "
                "Occupation and travel to work are counted where people live; travel to work leaves out those who "
                "did not go to work on census day. The median age is Stats NZ's published median for the principal "
                f"urban area when it holds at least {MEDIAN_MIN_SHARE:.0%} of the urban area's people, else none."),
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)
    n_null = sum(v is None for v in out.values())
    print(f"    citizens: {len(out)} cities ({n_null} null), {n_unrel} marked unreliable, {n_med} with a median age")


# ---------------------------------------------------------------------------------------------- check


def _check_row(cid: str, r: dict, bad) -> None:
    for name in GROUPS:
        if name not in r:
            bad(f"{cid}: missing row {name!r}")
            continue
        v = r[name]
        if v is None:
            continue
        keys = [g["key"] for g in GROUPS[name]]
        if list(v.get("counts", {})) != keys or list(v.get("shares", {})) != keys:
            bad(f"{cid}: {name} categories differ from groups")
            continue
        if any(not isinstance(x, int) or x < 0 for x in v["counts"].values()):
            bad(f"{cid}: {name} counts must be whole, non-negative numbers")
        if sum(v["counts"].values()) != v.get("total"):
            bad(f"{cid}: {name} counts sum {sum(v['counts'].values())} != total {v.get('total')}")
        if any(not isinstance(s, (int, float)) or not 0 <= s <= 1 for s in v["shares"].values()):
            bad(f"{cid}: {name} shares must be 0..1")
        if name in FIGURES:
            f = v.get("figures") or {}
            if list(f) != keys or sum(f.values()) != FIGURES[name]:
                bad(f"{cid}: {name} figures must cover every category and sum to {FIGURES[name]}")
        if name == "nativity" and abs(v.get("overseas_born", -1) - (1 - v["counts"]["nz_born"] / v["total"])) > 0.001:
            bad(f"{cid}: nativity overseas_born must be 1 − the NZ-born share")


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"citizens.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"citizens.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "citizens.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rounded", "figures", "rows", "groups", "rule", "national",
              "cities"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text()) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"citizens.json: sources missing from sources.json: "
                                f"{sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["rounded"] is not True:
        bad("rounded must be true (sums of randomly rounded counts)")
    if doc["figures"] != FIGURES:
        bad(f"figures {doc['figures']} != {FIGURES}")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str):
        bad("rule.text missing")
    for name, gs in GROUPS.items():
        got = [g.get("key") for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad(f"groups.{name} keys {got} differ from the contract")
        for g in doc["groups"].get(name, []):
            if not g.get("label") or not g.get("lines") or not g.get("icon"):
                bad(f"groups.{name}.{g.get('key')}: label, lines and icon are required")
    if not isinstance(doc["national"], dict):
        bad("national row missing")
    else:
        _check_row("national", doc["national"], bad)
        if "reliable" in doc["national"] or doc["national"].get("specialists") != []:
            bad("national row: no 'reliable' and an empty 'specialists'")
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            ids = {c.get("id") for c in json.loads(cp.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            ids = None
        if ids is not None:
            if ids - set(cities):
                bad(f"{len(ids - set(cities))} cities.json ids missing, e.g. {sorted(ids - set(cities))[:3]}")
            if set(cities) - ids:
                bad(f"{len(set(cities) - ids)} ids not in cities.json")
    n_null = n_unrel = n_med = 0
    row_null = {name: 0 for name in GROUPS}
    for cid, r in cities.items():
        if r is None:
            n_null += 1
            continue
        _check_row(cid, r, bad)
        for name in GROUPS:
            if r.get(name) is None:
                row_null[name] += 1
        if not isinstance(r.get("reliable"), bool):
            bad(f"{cid}: reliable must be a boolean")
        n_unrel += r.get("reliable") is False
        n_med += bool(r.get("age") and r["age"].get("median") is not None)
        for s in r.get("specialists") or []:
            if s.get("row") not in GROUPS or s.get("key") not in {g["key"] for g in GROUPS[s["row"]]}:
                bad(f"{cid}: specialist {s} names no category")
    if any(lv == "FAIL" for lv, _ in out[:50]):
        return out[:50]
    nat = doc["national"]
    out.append(("PASS", f"citizens.json: {len(cities)} cities ({n_null} null, {n_unrel} unreliable, {n_med} with a "
                        f"published median age); national workforce {nat['workforce']['total']:,}, residents by age "
                        f"{nat['age']['total']:,}" if nat.get("workforce") and nat.get("age") else
                        f"citizens.json: {len(cities)} cities ({n_null} null)"))
    out.append(("NOTE", "citizens.json: cities with a null row (no published cell): "
                + ", ".join(f"{k} {v}" for k, v in row_null.items())))
    return out
