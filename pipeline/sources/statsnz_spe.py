"""Stats NZ subnational population estimates at 30 June (keyless xlsx, two releases stitched).

Each release has three years of estimated resident population (ERP): the 2025 release covers 30 June 2023-2025,
the 2026 release 2024-2026. Both must say they are "based on the 2023 census"; `process()` reads the footnote and
refuses to stitch releases on different bases. Where both releases have a year, the newer release wins (it carries
Stats NZ's revisions); 2023 comes from the 2025 release only. The years the newer release marks "P" are provisional.

Areas: New Zealand, the North and South Island totals, the 16 regional council areas (Table 1), the 67 territorial
authorities and Auckland's 21 local boards (Table 2). The tables carry names only, so names are matched to Stats NZ
codes (REGC 2025, TA 2025, TALB) here, macron- and case-insensitively; an unmatched name is an error. There is no
regional row for the Chatham Islands (Area Outside Region); TA 067 Chatham Islands Territory is its population.
The New Zealand total includes areas in no region and no TA (inlets, islands, ships, oil rigs; footnote 3).

ERP is rounded by Stats NZ (to 100 for most areas, 10 or 50 for small ones), so parts need not sum to totals.
Released under CC BY 4.0.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile

from ..core.source import Source, SourceInfo
from ._resource_util import xlsx_rows

BASE_URL = "https://www.stats.govt.nz/assets/Uploads/Subnational-population-estimates"
RELEASES = [  # oldest first; later releases override earlier ones year by year
    (2025, f"{BASE_URL}/Subnational-population-estimates-At-30-June-2025/Download-data/"
           "subnational-population-estimates-at-30-june-2025-provisional.xlsx",
     "subnational-population-estimates-at-30-june-2025-provisional.xlsx"),
    (2026, f"{BASE_URL}/Subnational-population-estimates-At-30-June-2026/Download-data/"
           "subnational-population-estimates-at-30-june-2026-provisional-corrected-27-november-2026.xlsx",
     "subnational-population-estimates-at-30-june-2026-provisional-corrected-27-november-2026.xlsx"),
]
BASE_YEAR = 2023
SENTINELS = {"", "..", "C", "S", "-", "–", "NULL", "-999", "-997", "Suppress"}

REGIONS = {  # REGC 2025 code → official name (world.json)
    "01": "Northland", "02": "Auckland", "03": "Waikato", "04": "Bay of Plenty", "05": "Gisborne",
    "06": "Hawke's Bay", "07": "Taranaki", "08": "Manawatū-Whanganui", "09": "Wellington", "12": "West Coast",
    "13": "Canterbury", "14": "Otago", "15": "Southland", "16": "Tasman", "17": "Nelson", "18": "Marlborough",
}
TOTAL_ROWS = {"north island regions": "NI", "south island regions": "SI", "new zealand": "NZ"}
TAS = {  # TA 2025 code → name exactly as in Stats NZ TA 2025 (statsnz_boundaries)
    "001": "Far North District", "002": "Whangarei District", "003": "Kaipara District",
    "011": "Thames-Coromandel District", "012": "Hauraki District", "013": "Waikato District",
    "015": "Matamata-Piako District", "016": "Hamilton City", "017": "Waipa District", "018": "Ōtorohanga District",
    "019": "South Waikato District", "020": "Waitomo District", "021": "Taupo District",
    "022": "Western Bay of Plenty District", "023": "Tauranga City", "024": "Rotorua District",
    "025": "Whakatane District", "026": "Kawerau District", "027": "Ōpōtiki District", "028": "Gisborne District",
    "029": "Wairoa District", "030": "Hastings District", "031": "Napier City", "032": "Central Hawke's Bay District",
    "033": "New Plymouth District", "034": "Stratford District", "035": "South Taranaki District",
    "036": "Ruapehu District", "037": "Whanganui District", "038": "Rangitikei District", "039": "Manawatu District",
    "040": "Palmerston North City", "041": "Tararua District", "042": "Horowhenua District",
    "043": "Kapiti Coast District", "044": "Porirua City", "045": "Upper Hutt City", "046": "Lower Hutt City",
    "047": "Wellington City", "048": "Masterton District", "049": "Carterton District",
    "050": "South Wairarapa District", "051": "Tasman District", "052": "Nelson City", "053": "Marlborough District",
    "054": "Kaikoura District", "055": "Buller District", "056": "Grey District", "057": "Westland District",
    "058": "Hurunui District", "059": "Waimakariri District", "060": "Christchurch City", "062": "Selwyn District",
    "063": "Ashburton District", "064": "Timaru District", "065": "Mackenzie District", "066": "Waimate District",
    "067": "Chatham Islands Territory", "068": "Waitaki District", "069": "Central Otago District",
    "070": "Queenstown-Lakes District", "071": "Dunedin City", "072": "Clutha District", "073": "Southland District",
    "074": "Gore District", "075": "Invercargill City", "076": "Auckland",
}
LOCAL_BOARDS = {  # TALB code → Stats NZ name (Auckland local board areas)
    "07601": "Rodney", "07602": "Hibiscus and Bays", "07603": "Upper Harbour", "07604": "Kaipātiki",
    "07605": "Devonport-Takapuna", "07606": "Henderson-Massey", "07607": "Waitākere Ranges",
    "07608": "Aotea/Great Barrier", "07609": "Waiheke", "07610": "Waitematā", "07611": "Whau", "07612": "Albert-Eden",
    "07613": "Puketāpapa", "07614": "Ōrākei", "07615": "Maungakiekie-Tāmaki", "07616": "Howick",
    "07617": "Māngere-Ōtāhuhu", "07618": "Ōtara-Papatoetoe", "07619": "Manurewa", "07620": "Papakura",
    "07621": "Franklin",
}


# --- pure helpers (unit-tested) --------------------------------------------------------


def norm(name: str) -> str:
    """Match key for an area name: no macrons, case-folded, footnote marks '(3)' dropped, spaces collapsed."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\(\d+\)", "", s)
    return " ".join(s.casefold().split())


def _strip(s: str, suffix: str) -> str:
    return s[: -len(suffix)].strip() if s.endswith(suffix) else s


REGION_KEYS = {norm(n): c for c, n in REGIONS.items()}
TA_KEYS = {norm(n): c for c, n in TAS.items()}
LB_KEYS = {norm(n): c for c, n in LOCAL_BOARDS.items()}


def region_code(name: str) -> str | None:
    """'Manawatū-Whanganui region' → '08'; 'North Island regions' → 'NI'; 'New Zealand(3)' → 'NZ'."""
    k = norm(name)
    if k in TOTAL_ROWS:
        return TOTAL_ROWS[k]
    return REGION_KEYS.get(_strip(k, " region"))


def ta_code(name: str) -> str | None:
    """'Whangarei district' → '002'; 'New Zealand(3)' → 'NZ'."""
    k = norm(name)
    return "NZ" if k == "new zealand" else TA_KEYS.get(k)


def lb_code(name: str) -> str | None:
    """'Ōrākei local board area' → '07614'."""
    return LB_KEYS.get(_strip(norm(name), " local board area"))


def count(text: str) -> int | None:
    """A published ERP cell → int; suppression sentinels and blanks → None (never 0)."""
    t = (text or "").strip()
    if t in SENTINELS:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return int(round(v))


def year_columns(row: dict) -> dict[str, tuple[int, bool]]:
    """{column: (year, provisional)} from a header row with cells like '2024', '2025 P'. Empty if fewer than 2."""
    cols = {}
    for col, text in row.items():
        m = re.fullmatch(r"(\d{4})(\s*P)?", (text or "").strip())
        if m:
            cols[col] = (int(m.group(1)), bool(m.group(2)))
    return cols if len(cols) >= 2 else {}


def parse_table(rows, coder, lb_coder=None) -> dict:
    """Rows of Table 1 or 2 → {"years": [...], "provisional": [...], "areas": {code: {"name", "pop": {year: n}}},
    "local_boards": {...}, "base": int|None, "boundaries": int|None, "unmatched": [names]}.
    Area names are in column A; local boards (Table 2) in column B. Footnote rows end the table."""
    cols: dict[str, tuple[int, bool]] = {}
    out = {"years": [], "provisional": [], "areas": {}, "local_boards": {}, "base": None, "boundaries": None,
           "unmatched": []}
    text_seen = []
    for row in rows:
        a, b = (row.get("A") or "").strip(), (row.get("B") or "").strip()
        text_seen.append(a)
        if not cols:
            cols = year_columns(row)
            continue
        if not any(c in row and (row[c] or "").strip() for c in cols):
            continue  # title, sub-header or footnote row
        if a:
            code, name = coder(a), a
            target = out["areas"]
        elif b and lb_coder:
            code, name = lb_coder(b), b
            target = out["local_boards"]
        else:
            continue
        if code is None:
            out["unmatched"].append(name)
            continue
        target[code] = {"name": re.sub(r"\(\d+\)$", "", name).strip(),
                        "pop": {y: count(row.get(c, "")) for c, (y, _) in sorted(cols.items(), key=lambda x: x[1])}}
    out["years"] = sorted(y for y, _ in cols.values())
    out["provisional"] = sorted(y for y, p in cols.values() if p)
    blob = " ".join(text_seen)
    m = re.search(r"based on the (\d{4}) census", blob, re.I)
    out["base"] = int(m.group(1)) if m else None
    m = re.search(r"Boundaries at 1 January (\d{4})", blob)
    out["boundaries"] = int(m.group(1)) if m else None
    return out


def stitch(releases: list[dict]) -> tuple[dict, dict[int, int]]:
    """[{"release": year, "areas": {code: {"name", "pop"}}}, ...] oldest first → ({code: {"name", "series"}},
    {year: release it came from}). For each year the newest release that has it wins; names come from the newest
    release (with official names substituted by the caller)."""
    out: dict[str, dict] = {}
    source_of: dict[int, int] = {}
    for rel in releases:
        for code, rec in rel["areas"].items():
            o = out.setdefault(code, {"name": rec["name"], "series": {}})
            o["name"] = rec["name"]
            for y, v in rec["pop"].items():
                o["series"][y] = v
                source_of[y] = rel["release"]
    for o in out.values():
        o["series"] = {str(y): o["series"][y] for y in sorted(o["series"])}
    return out, dict(sorted(source_of.items()))


# --- the source ----------------------------------------------------------------------------


class StatsnzSpe(Source):
    info = SourceInfo(
        id="statsnz_spe",
        title="Subnational population estimates at 30 June (2025 and 2026 releases)",
        publisher="Stats NZ (Tatauranga Aotearoa)",
        homepage="https://www.stats.govt.nz/information-releases/subnational-population-estimates-at-30-june-2026/",
        license="CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)",
        description="Estimated resident population at 30 June for New Zealand, the regional council areas, the "
        "territorial authorities and Auckland's local boards, 2023-2026, from two releases on the same 2023-Census "
        "base (the newer release's figures win where both have a year). Recent years are provisional. Figures are "
        "rounded by Stats NZ, so parts may not add up to totals exactly.",
        used_for=["Region and TA population series (pop_series)", "Population growth context"],
    )

    def fetch(self, force=False):
        for _, url, rel in RELEASES:
            path = self.download(url, rel, force=force, expect_binary=True)
            if not zipfile.is_zipfile(path):
                self.discard(rel)
                raise RuntimeError(f"{url} did not return an xlsx file")

    def _read(self, release: int, rel: str) -> dict:
        path = self.raw_dir / rel
        t1 = parse_table(xlsx_rows(path, "Table 1"), region_code)
        t2 = parse_table(xlsx_rows(path, "Table 2"), ta_code, lb_code)
        for t, name in ((t1, "Table 1"), (t2, "Table 2")):
            if t["unmatched"]:
                raise RuntimeError(f"{rel} {name}: unmatched area names {t['unmatched']}")
            if t["base"] != BASE_YEAR:
                raise RuntimeError(f"{rel} {name}: estimates based on the {t['base']} census, expected {BASE_YEAR}")
        if t1["years"] != t2["years"]:
            raise RuntimeError(f"{rel}: Table 1 years {t1['years']} ≠ Table 2 years {t2['years']}")
        regions = {k: v for k, v in t1["areas"].items() if k not in ("NI", "SI", "NZ")}
        tas = {k: v for k, v in t2["areas"].items() if k != "NZ"}
        if set(regions) != set(REGIONS) or set(tas) != set(TAS) or set(t2["local_boards"]) != set(LOCAL_BOARDS):
            raise RuntimeError(f"{rel}: expected 16 regions, 67 TAs and 21 local boards, got {len(regions)}, "
                               f"{len(tas)}, {len(t2['local_boards'])}")
        if t1["areas"]["NZ"]["pop"] != t2["areas"]["NZ"]["pop"]:
            raise RuntimeError(f"{rel}: New Zealand differs between Table 1 and Table 2")
        return {
            "release": release, "file": rel, "years": t1["years"], "provisional": t1["provisional"],
            "base": t1["base"], "boundaries": t1["boundaries"],
            "nation": {"NZ": t1["areas"]["NZ"]},
            "islands": {k: t1["areas"][k] for k in ("NI", "SI")},
            "regions": regions, "tas": tas, "local_boards": t2["local_boards"],
        }

    def process(self):
        rels = [self._read(release, rel) for release, _, rel in RELEASES]
        newest = rels[-1]

        def stitched(part, names=None):
            recs, src = stitch([{"release": r["release"], "areas": r[part]} for r in rels])
            if names:
                for code, rec in recs.items():
                    rec["name"] = names[code]
            return recs, src

        regions, year_src = stitched("regions", REGIONS)
        tas, _ = stitched("tas", TAS)
        lbs, _ = stitched("local_boards", {k: f"{v} Local Board Area" for k, v in LOCAL_BOARDS.items()})
        islands, _ = stitched("islands", {"NI": "North Island regions", "SI": "South Island regions"})
        nation, _ = stitched("nation", {"NZ": "New Zealand"})
        years = sorted(year_src)

        # Revisions where releases overlap (the newer one is kept), for the record.
        revisions = {}
        for y in sorted(set(rels[0]["years"]) & set(rels[1]["years"])):
            old, new = rels[0]["nation"]["NZ"]["pop"][y], rels[1]["nation"]["NZ"]["pop"][y]
            diffs = [abs((rels[1]["tas"][c]["pop"][y] or 0) - (rels[0]["tas"][c]["pop"][y] or 0)) for c in TAS]
            revisions[str(y)] = {"nz_old": old, "nz_new": new, "max_ta_change": max(diffs)}

        nz = nation["NZ"]["series"]
        latest = str(years[-1])
        sums = {
            str(y): {
                "nz": nz[str(y)],
                "regions": sum(r["series"][str(y)] or 0 for r in regions.values()),
                "tas": sum(t["series"][str(y)] or 0 for t in tas.values()),
                "islands": sum(i["series"][str(y)] or 0 for i in islands.values()),
            } for y in years
        }
        nulls = sum(1 for part in (regions, tas, lbs, islands, nation) for r in part.values()
                    for v in r["series"].values() if v is None)
        for y in years:
            s = sums[str(y)]
            print(f"    30 June {y}: NZ {s['nz']:,}; Σ regions {s['regions']:,}; Σ TAs {s['tas']:,} "
                  f"(from the {year_src[y]} release)")
        print(f"    {len(regions)} regions, {len(tas)} TAs, {len(lbs)} local boards; base {BASE_YEAR} census; "
              f"{nulls} suppressed cells; revisions {revisions}")
        if not 5_000_000 < nz["2025"] < 5_600_000:
            raise RuntimeError(f"New Zealand 2025 ERP {nz['2025']} is not ≈ 5.3 million")
        return {
            "vintage": f"Stats NZ subnational population estimates at 30 June {newest['release']} (provisional), "
                       f"stitched with the {rels[0]['release']} release; {BASE_YEAR}-Census base",
            "_files": [r["file"] for r in rels],
            "base": BASE_YEAR,
            "base_note": f"Both releases state the estimates are based on the {BASE_YEAR} census usually resident "
                         "population count (Table 1 footnote 1)",
            "years": years,
            "latest": years[-1],
            "provisional_years": newest["provisional"],
            "year_source": {str(y): r for y, r in year_src.items()},
            "releases": [{k: r[k] for k in ("release", "file", "years", "provisional", "base", "boundaries")}
                         for r in rels],
            "revisions": revisions,
            "suppressed": nulls,
            "rule": "For each year the newest release that publishes it is used; 30 June 2023 comes from the 2025 "
                    "release. ERP is rounded by Stats NZ, so parts need not sum to totals.",
            "notes": [
                "No regional row for the Chatham Islands (Area Outside Region): use TA 067 Chatham Islands Territory.",
                "New Zealand also counts inlets, islands, ships and oil rigs outside any TA; with rounding, Σ TAs "
                "need not equal NZ.",
                f"Boundaries at 1 January of each release year ({', '.join(str(r['boundaries']) for r in rels)}); "
                "TA codes and names are the same in TA 2025 and 2026.",
            ],
            "sums": sums,
            "nation": nation["NZ"],
            "islands": islands,
            "regions": dict(sorted(regions.items())),
            "tas": dict(sorted(tas.items())),
            "local_boards": dict(sorted(lbs.items())),
        }
