"""Districts: real industry specialisation from Stats NZ Business Demography employee counts (EC) as strategy-game
districts, per FUA and per TA (PORT_PLAN §5.10, DATA_CONTRACTS districts.json; was QCEW-based in usaciv).

Business Demography publishes EC at February by ANZSIC06 division, subdivision and group for every SA2, TA and region
(no suppression: every cell is published, randomly rounded). An FUA's EC for a code is the sum over its SA2s; an SA2
split between FUAs (or partly outside every FUA) goes whole to its main FUA in the concordance (`sa2_main`): EC are
counted at the workplace, so sharing a split SA2 out by residents (as cities.json does for GDP) would move a base's
jobs into a neighbouring town (Ōhakea into Palmerston North). defence.json uses the same rule. TA values are
published directly.
EC counts salary and wage earners at the business location (from tax data); the self-employed without employees are
left out.

Location quotient (LQ) = (area EC in the district's codes ÷ area total EC) ÷ (the same ratio for NZ, published
`RTotal`). The rule (published in the file as `rule.text`):

* A district's score is the LQ of the sum of its codes (`anzsic`; disjoint codes at any published level).
* It **appears** when that LQ is at least MIN_LQ and it has at least MIN_JOBS jobs or MIN_SHARE of the area's jobs,
  and never fewer than JOB_FLOOR ("broad"), or when one of its listed specialities (`sub`) has an LQ of at least
  SPECIALTY_LQ with at least SPECIALTY_JOBS jobs or SPECIALTY_SHARE of the area's jobs, and never under MIN_JOBS
  ("specialty").
* Districts are ranked by strength = jobs above the national norm (emp − emp / LQ), the larger of the district's and
  its qualifying speciality's; up to MAX_PER_CITY are kept. A Harbour needs a footprint hex on or next to water, or
  one a mapped river crosses (rivers sampled every RIVER_STEP_R × R).
* The city type `badge` comes from the strongest district, unless another listed district is extreme (LQ ≥ BADGE_LQ
  and ≥ BADGE_SHARE of the area's jobs), in which case the strongest such district wins. Its label is the speciality's
  nickname when that speciality has LQ ≥ SPECIALTY_LQ, else the district's generic nickname. A Government plaza badge
  reads "Capital city" for Wellington (cities.json `capital`) and "Council seat" for an FUA holding a regional
  council's head office (COUNCIL_SEATS) when its central-government speciality (O751) qualifies.

Thresholds were re-tuned for NZ scale (PORT_PLAN §8.1: US floors 1,000 and 5,000 jobs → 150 and 600; shares and LQs
unchanged, plus a JOB_FLOOR of 100 jobs under the 1% share test) and checked on the built file: Auckland keeps
≤ MAX_PER_CITY districts and Gisborne gets at least one.

There is no "college town" fallback: the US file needed one because BLS withheld Campus jobs in some metros; Business
Demography withholds nothing, so the Campus district (with its P810 "University town" nickname) is always measured.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["statsnz_business_demography", "statsnz_concordance", "_world", "cities.json", "world.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 150
MIN_SHARE = 0.01
JOB_FLOOR = 100            # NZ addition: in a town of a few thousand jobs 1% is a few dozen, inside rounding noise
SPECIALTY_LQ = 3.0
SPECIALTY_JOBS = 600       # a speciality alone makes a district only when it is a real share of the area:
SPECIALTY_SHARE = 0.005    # at least this many jobs, or this share of the area's jobs
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
BADGE_LQ = 6.0
BADGE_SHARE = 0.03
RIVER_STEP_R = 0.8         # river sampling step, in hex radii

RULE_TEXT = (
    f"A district appears when the jobs in its industries have a location quotient (the urban area's share of jobs in "
    f"them divided by the New Zealand share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or "
    f"{MIN_SHARE:.0%} of the urban area's jobs (and never fewer than {JOB_FLOOR:,}), or when one of its listed "
    f"specialities has a location quotient of at "
    f"least {SPECIALTY_LQ:g} with at least {SPECIALTY_JOBS:,} jobs or {SPECIALTY_SHARE:.1%} of the urban area's jobs "
    f"(and never fewer than {MIN_JOBS:,}). Districts are ranked by how many jobs they have above the national norm "
    f"(jobs minus jobs divided by the quotient); up to {MAX_PER_CITY} per urban area. A Harbour also needs a hex of "
    f"the urban area on or next to water, or on a mapped river. Jobs are Stats NZ Business Demography employee counts "
    f"(salary and wage earners at the workplace in February; the self-employed without employees are not counted), "
    f"randomly rounded by Stats NZ, so small figures are fuzzy. An urban area's jobs add up the SA2s whose main "
    f"urban area it is (Stats NZ's 2026 concordance): jobs are counted where the workplace is, so an SA2 split "
    f"between urban areas is not shared out by residents (the same method as defence.json). The city type is named after the strongest "
    f"district, or after a listed district with a quotient of at least {BADGE_LQ:g} and at least {BADGE_SHARE:.0%} of "
    f"the urban area's jobs when there is one, and labelled by its speciality when that speciality's quotient is at "
    f"least {SPECIALTY_LQ:g}. A Government plaza city type reads 'Capital city' for Wellington and 'Council seat' for "
    f"an urban area holding a regional council's head office when central government administration qualifies."
)
TA_NOTE = ("District and city council (TA) districts use the same rule without the Harbour water test, on Stats NZ's "
           "published TA employee counts.")


def _d(id, name, color, anzsic, sub, badge, labels, description, caveat=None):
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "anzsic": anzsic,
        "sub": sub, "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


# Every code below was checked against the Business Demography February 2026 industries table (the interim's
# `industries`, Stats NZ's titles); `check_codes` re-checks them at build time. The summed codes of a district are
# disjoint. ANZSIC06 classes (4 digits, e.g. C1214 wine) are not published, so the finest level is the group.
CATALOG = [
    _d("campus", "Campus", "#4a7bd0", ["M691", "P810", "M700", "J542", "J592"],
       {"P810": "Universities and polytechnics", "M691": "Scientific research", "M700": "Computer systems design",
        "J542": "Software publishing", "J592": "Data processing and web hosting"},
       ("scientific", "Knowledge city"),
       {"P810": "University town", "M691": "Research town", "M700": "Tech city", "J542": "Tech city",
        "J592": "Tech city"},
       "Science and technology: tertiary education (universities, polytechnics, wānanga), scientific research "
       "(including Crown research institutes), computer systems design, software publishing and data hosting."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["K"],
       {"K62": "Banking and finance", "K63": "Insurance and superannuation", "K64": "Auxiliary finance and insurance"},
       ("commercial", "Finance city"), {"K62": "Finance city", "K63": "Insurance city", "K64": "Finance city"},
       "Financial and insurance services: banks and other lenders, insurers, and brokers and fund managers."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["C", "B06", "B07", "B08", "A030"],
       {"C113": "Dairy products", "C111": "Meat processing", "C121": "Beverages (wine, beer and other drinks)",
        "C14": "Wood products and sawmilling", "A030": "Forestry and logging", "C151": "Pulp and paper",
        "C211": "Steel making", "C213": "Aluminium and other metal smelting", "B060": "Coal mining",
        "B080": "Metal ore mining", "B070": "Oil and gas extraction"},
       ("industrial", "Factory town"),
       {"C113": "Dairy town", "C111": "Meat-works town", "C121": "Wine country", "C14": "Timber town",
        "A030": "Timber town", "C151": "Timber town", "C211": "Smelter town", "C213": "Smelter town",
        "B060": "Mining town", "B080": "Mining town", "B070": "Energy town"},
       "Manufacturing, plus coal, metal ore, oil and gas extraction and forestry and logging (the strategy-game home "
       "of mills and mines).",
       "Wine country is read from beverage manufacturing (ANZSIC06 C121): Stats NZ does not publish the wine class "
       "(C1214) on its own, so C121 also counts breweries and soft-drink makers."),
    _d("harbor", "Harbour", "#2f8fb0", ["I48", "I521"],
       {"I48": "Shipping and ferries", "I521": "Port and water transport services"},
       ("maritime", "Port town"), {"I48": "Port town", "I521": "Port town"},
       "Water transport: coastal shipping and ferries, and port services (stevedoring, pilots, harbour operations, "
       "marinas).", "Only for urban areas with a hex on or next to water or a mapped river."),
    _d("theater_square", "Theatre square", "#a15bc4", ["R90", "J55", "J56"],
       {"R900": "Creative and performing arts", "J551": "Film and video", "J56": "Broadcasting"},
       ("cultural", "Arts city"), {"R900": "Arts city", "J551": "Film town", "J56": "Media city"},
       "Culture and media: creative and performing arts, film, video and sound recording, radio and television."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a", ["H440", "R913", "R920"],
       {"H440": "Accommodation", "R913": "Amusement and recreation", "R920": "Gambling"},
       ("entertainment", "Tourism town"), {"H440": "Tourism town", "R913": "Tourism town", "R920": "Tourism town"},
       "Visitors and leisure: hotels, motels, lodges and holiday parks, amusement and recreation, and gambling."),
    _d("aerodrome", "Aerodrome", "#6a8fb8", ["I490", "I522"],
       {"I490": "Airlines", "I522": "Airport operations"},
       ("aviation", "Air hub"), {"I490": "Air hub", "I522": "Air hub"},
       "Aviation: airlines and air transport, and airport operations and services."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["O751", "O754", "O771", "O772"],
       {"O751": "Central government administration", "O754": "Justice", "O771": "Police, fire and corrections",
        "O772": "Regulatory services"},
       ("governmental", "Government town"),
       {"O751": "Government town", "O754": "Government town", "O771": "Government town",
        "O772": "Government town"},
       "Public administration and safety without local government and defence: ministries and departments, courts, "
       "police, fire and emergency, corrections and regulators.",
       "Local government administration (O753) is left out: every district has a council. Public universities and "
       "hospitals are not public administration (they count in Campus and in health care)."),
    _d("encampment", "Defence base", "#8a4a3a", ["O760"],
       {"O760": "Defence"},
       ("defence", "Defence town"), {"O760": "Defence town"},
       "Defence: New Zealand Defence Force staff on the payroll where Stats NZ's business register places their unit.",
       "Counted at the business unit's location, which may not be the camp or base (see the Defence layer for the "
       "curated sites)."),
    _d("aqueduct", "Aqueduct & dam", "#3aa0a0", ["D26", "D27", "D28"],
       {"D261": "Electricity generation", "D263": "Electricity distribution", "D28": "Water supply and drainage"},
       ("utility", "Power town"), {"D261": "Power town", "D263": "Power town", "D28": "Waterworks town"},
       "Utilities: electricity generation, transmission, distribution and retailing, gas supply, and water supply, "
       "sewerage and drainage."),
]
BY_ID = {d["id"]: d for d in CATALOG}
IDS = [d["id"] for d in CATALOG]

# Regional council head offices (council, REGC, the Urban Rural area name of the head-office town), verified on the
# councils' own websites on 2026-12-02 (bot-walled sites read from an Internet Archive copy of the official page):
#   Northland 36 Water Street Whangārei (nrc.govt.nz/your-council/contact-us/contact-details/); Auckland Council
#   (unitary; Auckland); Waikato Private Bag 3038 Hamilton (web.archive.org copy of waikatoregion.govt.nz/contact-us/);
#   Bay of Plenty Toi Moana PO Box 364 Whakatāne (boprc.govt.nz/contact-us); Gisborne District Council 15 Fitzherbert
#   Street Gisborne (web.archive.org copy of gdc.govt.nz); Hawke's Bay 159 Dalton Street Napier
#   (hbrc.govt.nz/contact-us/);
#   Taranaki 47 Cloten Road Stratford (web.archive.org copy of trc.govt.nz/contact-us/); Horizons 11-15 Victoria
#   Avenue Palmerston North (horizons.govt.nz/contact-us); Greater Wellington 100 Cuba Street Wellington (gw.govt.nz);
#   West Coast 388 Main South Road, Paroa, Greymouth (wcrc.govt.nz); Environment Canterbury PO Box 345 Christchurch
#   (ecan.govt.nz/contact-us/); Otago (Dunedin customer office, orc.govt.nz/contact-us); Environment Southland Private
#   Bag 90116 Invercargill (es.govt.nz/contact-us); Tasman District Council 189 Queen Street Richmond (web.archive.org
#   copy of tasman.govt.nz/my-council/contact-us/); Nelson City Council 110 Trafalgar Street Nelson (nelson.govt.nz);
#   Marlborough District Council 15 Seymour Street Blenheim (marlborough.govt.nz/contact-us). Chatham Islands Council
#   (Waitangi) has no FUA and is left out.
COUNCIL_SEATS = [
    ("Northland Regional Council", "01", "Whangārei"),
    ("Auckland Council", "02", "Auckland"),
    ("Waikato Regional Council", "03", "Hamilton"),
    ("Bay of Plenty Regional Council Toi Moana", "04", "Whakatāne"),
    ("Gisborne District Council", "05", "Gisborne"),
    ("Hawke's Bay Regional Council", "06", "Napier"),
    ("Taranaki Regional Council", "07", "Stratford"),
    ("Horizons Regional Council", "08", "Palmerston North"),
    ("Greater Wellington Regional Council", "09", "Wellington"),
    ("West Coast Regional Council", "12", "Greymouth"),
    ("Environment Canterbury", "13", "Christchurch"),
    ("Otago Regional Council", "14", "Dunedin"),
    ("Environment Southland", "15", "Invercargill"),
    ("Tasman District Council", "16", "Richmond"),
    ("Nelson City Council", "17", "Nelson"),
    ("Marlborough District Council", "18", "Blenheim"),
]


# ---------------------------------------------------------------------------------------------- maths


class Metrics:
    """Employee counts per code for an area: {code: [ec, ec_prev]} records (FUA sums or published TAs) vs NZ."""

    def __init__(self, nz: dict, codes: dict):
        self.nz = nz  # {code: [ec, ec_prev]}
        self.codes = codes  # {code: title}

    def nz_emp(self, codes) -> float:
        return float(sum((self.nz.get(c) or [0, 0])[0] or 0 for c in codes))

    @property
    def nz_total(self) -> float:
        return self.nz_emp(["Total"])


def emp(rec: dict, codes) -> float:
    """EC of an area record {code: [ec, ec_prev]} over codes (absent code = no employees)."""
    return float(sum((rec.get(c) or [0, 0])[0] or 0 for c in codes))


def emp_prev(rec: dict, codes) -> float:
    return float(sum((rec.get(c) or [0, 0])[1] or 0 for c in codes))


def _r(x, nd=3):
    return None if x is None else round(x, nd)


def lq(e, total, nz_e, nz_total):
    if e is None or not total or not nz_e or not nz_total:
        return None
    return (e / total) / (nz_e / nz_total)


def excess(e, q) -> float:
    """Jobs above the national norm: emp - emp / LQ (0 when LQ <= 1)."""
    return e * (1 - 1 / q) if e and q and q > 1 else 0.0


def evaluate(m: Metrics, rec: dict, wet: bool = True) -> list[dict]:
    """Every district that passes the rule for one area record, strongest first (max MAX_PER_CITY)."""
    out = []
    total = emp(rec, ["Total"])
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        e = emp(rec, d["anzsic"])
        dlq = lq(e, total, m.nz_emp(d["anzsic"]), m.nz_total)
        share = e / total
        broad = dlq is not None and dlq >= MIN_LQ and (e >= MIN_JOBS or share >= MIN_SHARE) and e >= JOB_FLOOR
        subs = []
        for code in d["sub"]:
            s = emp(rec, [code])
            if s < MIN_JOBS:
                continue
            slq = lq(s, total, m.nz_emp([code]), m.nz_total)
            if slq is not None and slq > 1:
                subs.append((code, slq, s, excess(s, slq)))
        special = [x for x in subs
                   if x[1] >= SPECIALTY_LQ and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best_sub = max(special or subs, key=lambda x: x[3], default=None)
        specialty = bool(special)
        if not (broad or specialty):
            continue
        strength = max(excess(e, dlq) if broad else 0, best_sub[3] if specialty else 0)
        out.append({
            "id": d["id"], "lq": _r(dlq, 2), "emp": round(e), "share": _r(share, 4),
            "sub": best_sub[0] if best_sub else None, "sub_lq": _r(best_sub[1], 2) if best_sub else None,
            "sub_emp": round(best_sub[2]) if best_sub else None,
            "via": "broad" if broad else "specialty", "strength": round(strength),
        })
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_district(dists: list[dict]) -> dict | None:
    """The district the city type is named after: the strongest, unless a listed district is extreme."""
    if not dists:
        return None
    extreme = [d for d in dists if d["lq"] is not None and d["lq"] >= BADGE_LQ and (d["share"] or 0) >= BADGE_SHARE]
    return max(extreme, key=lambda d: d["strength"]) if extreme else dists[0]


def badge_for(best: dict | None, capital: bool = False, council_seat: bool = False) -> dict | None:
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best.get("sub")
    use_sub = sub is not None and best.get("sub_lq") is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if d["id"] == "government_plaza":
        if capital:
            label = "Capital city"
        elif council_seat and use_sub and sub == "O751":
            label = "Council seat"
    if use_sub:
        text = f"{d['sub'][sub]}: ≈{best['sub_lq']:.1f}× the national share of jobs"
    else:
        text = f"{d['name']}: ≈{best['lq']:.1f}× the national share of jobs"
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "basis": "business_demography",
            "text": text}


def check_codes(industries: dict) -> list[str]:
    """Catalog codes missing from the published industries table (should be empty)."""
    used = {c for d in CATALOG for c in [*d["anzsic"], *d["sub"]]}
    return sorted(c for c in used if c not in industries)


def council_seat_fuas(conc: dict, fua_ids: set) -> dict[str, list[str]]:
    """{FUA id: [council, ...]}: the FUA holding most SA1s of each head-office town's Urban Rural area (by name and
    region)."""
    cols = conc["sa1_cols"]
    ui, fi, ri = cols.index("ur"), cols.index("fua"), cols.index("regc")
    ur_names = conc["names"]["ur"]
    out: dict[str, list[str]] = {}
    for council, regc, town in COUNCIL_SEATS:
        codes = {c for c, n in ur_names.items() if n == town}
        votes: dict[str, int] = {}
        for r in conc["sa1"]:
            if r[ui] in codes and r[ri] == regc:
                votes[r[fi]] = votes.get(r[fi], 0) + 1
        if not votes:
            raise ValueError(f"council seat {town} ({council}) has no Urban Rural area in region {regc}")
        fid = max(votes, key=lambda f: (votes[f], f))
        if fid in fua_ids:
            out.setdefault(fid, []).append(council)
    return out


def wet_cities(cities: list[dict], world_i: dict, world: dict) -> set[str]:
    """Ids of cities with a footprint hex on or next to water, or crossed by a mapped river."""
    grid = HexGrid(**world_i["grid"])
    water = world_i["water"]
    step = RIVER_STEP_R * grid.radius
    river_cells = set()
    for r in world.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 2, 2):
            x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / step))
            for k in range(n + 1):
                c = grid.cell_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                if 0 <= c < len(water):
                    river_cells.add(c)
    out = set()
    for c in cities:
        cells = c.get("footprint") or ([c["cell"]] if c.get("cell") is not None else [])
        for cell in cells:
            if cell in river_cells or any(water[n] > 0 for n in [cell, *grid.neighbours(cell)]):
                out.add(c["id"])
                break
    return out


def main_fua_shares(conc: dict, fua_ids: set) -> dict[str, dict]:
    """{SA2: {main FUA or None: 1.0}}: workplace counts go whole to the SA2's main FUA in the concordance."""
    return {sa2: {(m.get("fua") if m.get("fua") in fua_ids else None): 1.0} for sa2, m in conc["sa2_main"].items()}


def fua_records(bd: dict, shares: dict) -> dict[str, dict]:
    """{FUA: {code: [ec, ec_prev]}}: SA2 cells × the SA2's share in the FUA."""
    out: dict[str, dict] = {}
    for sa2, rec in bd["sa2"].items():
        for fid, s in (shares.get(sa2) or {}).items():
            if fid is None or s <= 0:
                continue
            tgt = out.setdefault(fid, {})
            for code, cell in rec.items():
                cur = tgt.setdefault(code, [0.0, 0.0])
                cur[0] += (cell[0] or 0) * s
                cur[1] += (cell[1] or 0) * s
    return out


def top_groups(m: Metrics, rec: dict, groups: list[str]) -> list[dict]:
    total = emp(rec, ["Total"])
    top = []
    for code in groups:
        e = emp(rec, [code])
        if e < MIN_JOBS:
            continue
        ilq = lq(e, total, m.nz_emp([code]), m.nz_total)
        if ilq is None:
            continue
        prev = emp_prev(rec, [code])
        top.append({"anzsic": code, "emp": round(e), "lq": _r(ilq, 2),
                    "oty_pct": _r(e / prev - 1, 4) if prev > 0 else None})
    top.sort(key=lambda r: (-r["lq"], r["anzsic"]))
    return top[:TOP_INDUSTRIES]


# ---------------------------------------------------------------------------------------------- build


def build() -> None:
    payload = load_interim_payload("statsnz_business_demography")
    bd = payload["data"]
    conc = load_interim("statsnz_concordance")
    world_i = load_interim("_world")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    world = json.loads((WEB_DATA / "world.json").read_text())
    titles = bd["industries"]
    missing = check_codes(titles)
    if missing:
        raise ValueError(f"district codes not published by Business Demography: {missing}")
    if bd["cols"][:2] != ["ec", "ec_prev"]:
        raise ValueError(f"unexpected Business Demography cell columns {bd['cols']}")
    fua_ids = {c["id"] for c in cities}
    m = Metrics(bd["nz"], titles)
    shares = main_fua_shares(conc, fua_ids)
    recs = fua_records(bd, shares)
    wet = wet_cities(cities, world_i, world)
    seats = council_seat_fuas(conc, fua_ids)
    groups = bd["levels"]["group"]

    out_cities: dict[str, dict | None] = {}
    used_codes = {c for d in CATALOG for c in [*d["anzsic"], *d["sub"]]}
    for c in cities:
        rec = recs.get(c["id"])
        total = emp(rec, ["Total"]) if rec else 0
        if not total:
            out_cities[c["id"]] = None
            continue
        top = top_groups(m, rec, groups)
        used_codes.update(t["anzsic"] for t in top)
        dists = evaluate(m, rec, c["id"] in wet)
        out_cities[c["id"]] = {
            "emp": round(total), "tas": list(c.get("tas") or []),
            "top": top, "districts": dists,
            "badge": badge_for(badge_district(dists), bool(c.get("capital")), c["id"] in seats),
        }
        if c["id"] in seats:
            out_cities[c["id"]]["council_seat"] = seats[c["id"]]

    out_tas = {}
    for ta, rec in sorted(bd["ta"].items()):
        t = emp(rec, ["Total"])
        if not t:
            continue
        dists = evaluate(m, rec, True)
        out_tas[ta] = {"emp": round(t), "districts": [[d["id"], d["lq"], d["emp"]] for d in dists]}

    industries = {c: {"title": titles[c], "nz_emp": round(m.nz_emp([c]))}
                  for c in sorted(used_codes, key=lambda c: (len(c), c))}
    catalog = [dict(d, anzsic=list(d["anzsic"]), sub=dict(d["sub"])) for d in CATALOG]
    year = bd["year"]
    doc = {
        "version": 1,
        "vintage": f"Stats NZ Business Demography, February {year}",
        "year": year,
        "prev_year": bd["prev_year"],
        "sources": ["statsnz_business_demography", "statsnz_concordance"],
        "rounded": True,
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "job_floor": JOB_FLOOR,
                 "specialty_lq": SPECIALTY_LQ,
                 "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE,
                 "max_per_city": MAX_PER_CITY, "harbor_needs_water": True, "river_step_r": RIVER_STEP_R,
                 "badge_lq": BADGE_LQ, "badge_share": BADGE_SHARE, "text": RULE_TEXT, "ta_note": TA_NOTE,
                 "rounding": (bd.get("rounding") or {}).get("text"),
                 "council_seats": [{"council": c, "region": r, "town": t} for c, r, t in COUNCIL_SEATS]},
        "catalog": catalog,
        "industries": industries,
        "national": {"emp": round(m.nz_total)},
        "cities": out_cities,
        "tas": out_tas,
    }
    write_web("districts.json", doc)
    n_d = sum(len(v["districts"]) for v in out_cities.values() if v)
    badges = sorted({v["badge"]["label"] for v in out_cities.values() if v and v["badge"]})
    print(f"    districts: {len(out_cities)} cities, {n_d} city districts, {len(out_tas)} TAs; city types: "
          + ", ".join(badges))


# ---------------------------------------------------------------------------------------------- check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda msg: out.append(("FAIL", f"districts.json: {msg}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"districts.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "districts.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rounded", "rule", "catalog", "industries", "national",
              "cities", "tas"):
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
            out.append(("WARN", f"districts.json: sources missing from sources.json: "
                                f"{sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["rounded"] is not True:
        bad("rounded must be true (Business Demography counts are randomly rounded)")
    if not isinstance(doc["sources"], list) or not doc["sources"]:
        bad("sources must be a non-empty list")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str) \
            or not isinstance(doc["rule"].get("ta_note"), str):
        bad("rule.text and rule.ta_note are required")
    cat = doc["catalog"]
    ids = [d.get("id") for d in cat] if isinstance(cat, list) else []
    if ids != IDS:
        bad(f"catalog ids {ids} != {IDS}")
    industries = doc["industries"] if isinstance(doc["industries"], dict) else {}
    for d in cat if isinstance(cat, list) else []:
        for k in ("name", "icon", "color", "anzsic", "sub", "badge", "description"):
            if k not in d:
                bad(f"catalog {d.get('id')}: missing {k!r}")
        for code in [*(d.get("anzsic") or []), *(d.get("sub") or {})]:
            if code not in industries:
                bad(f"catalog {d.get('id')}: code {code} not in industries")
    city_ids = None
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            city_ids = {c.get("id") for c in json.loads(cp.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            city_ids = None
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    if city_ids is not None:
        missing = city_ids - set(cities)
        extra = set(cities) - city_ids
        if missing:
            bad(f"{len(missing)} cities.json ids missing, e.g. {sorted(missing)[:3]}")
        if extra:
            bad(f"{len(extra)} ids not in cities.json, e.g. {sorted(extra)[:3]}")
    n_null = n_badge = 0
    counts = {i: 0 for i in IDS}
    labels: dict[str, int] = {}
    for cid, row in cities.items():
        if row is None:
            n_null += 1
            continue
        if not isinstance(row.get("emp"), (int, float)) or row["emp"] <= 0:
            bad(f"city {cid}: emp must be a positive number")
        dl = row.get("districts")
        if not isinstance(dl, list) or len(dl) > MAX_PER_CITY:
            bad(f"city {cid}: districts must be a list of at most {MAX_PER_CITY}")
            continue
        strengths = [d.get("strength", 0) for d in dl]
        if strengths != sorted(strengths, reverse=True):
            bad(f"city {cid}: districts are not ranked by strength")
        for d in dl:
            if d.get("id") not in counts:
                bad(f"city {cid}: unknown district {d.get('id')!r}")
                continue
            counts[d["id"]] += 1
            if d.get("emp") is None or d["emp"] <= 0:
                bad(f"city {cid}: district {d['id']} without jobs")
            if d.get("via") not in ("broad", "specialty"):
                bad(f"city {cid}: district {d['id']} via must be broad or specialty")
        for t in row.get("top") or []:
            if t.get("anzsic") not in industries:
                bad(f"city {cid}: top industry {t.get('anzsic')!r} not in industries")
        b = row.get("badge")
        if b is not None:
            n_badge += 1
            labels[b.get("label")] = labels.get(b.get("label"), 0) + 1
            if b.get("basis") != "business_demography":
                bad(f"city {cid}: badge basis must be business_demography")
            if not dl or b.get("district") not in {d.get("id") for d in dl}:
                bad(f"city {cid}: badge does not name one of its districts")
            if b.get("label") == "Capital city" and cid != "1004":
                bad(f"city {cid}: 'Capital city' is Wellington's only")
        elif dl:
            bad(f"city {cid}: districts but no badge")
    tas = doc["tas"] if isinstance(doc["tas"], dict) else {}
    for ta, r in tas.items():
        if not (isinstance(ta, str) and len(ta) == 3 and ta.isdigit()):
            bad(f"tas: bad TA code {ta!r}")
        for x in (r or {}).get("districts") or []:
            if not (isinstance(x, list) and len(x) == 3 and x[0] in counts):
                bad(f"tas {ta}: district entries are [id, lq, emp]")
                break
    if any(lv == "FAIL" for lv, _ in out):
        return out[:50]
    out.append(("PASS", f"districts.json: {len(cities)} cities ({n_null} without Business Demography data), {n_badge} "
                        f"with a city type, {len(tas)} TAs"))
    out.append(("NOTE", "districts.json: cities per district: " + ", ".join(f"{k} {v}" for k, v in counts.items())))
    out.append(("NOTE", "districts.json: city types: " + ", ".join(f"{k} {v}" for k, v in sorted(labels.items()))))
    return out
