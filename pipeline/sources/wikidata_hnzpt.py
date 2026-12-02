"""Heritage New Zealand List: Category 1 historic places, via Wikidata, and the List entries of the curated few.

* The extract: every Wikidata item (CC0) with a current "Heritage New Zealand Category 1 historic place listing"
  designation (P1435 = Q28822544, no end date), with its New Zealand Heritage List number(s) (P3728), coordinate
  (P625) and classes (P31, English labels). One SPARQL query, fetched with GET as CSV under a generic User-Agent.
* Never ingested (DATA_CONTRACTS, Māori data; DECISIONS D5): an item that also carries any wāhi tapu, wāhi tūpuna or
  wāhi tapu area designation, and any item whose class or name says it is a marae, meeting house, pā, kāinga, urupā,
  burial ground or cemetery, archaeological site, or a maunga or volcano. The query leaves these out on the server
  (so no raw file holds them) and ``process()`` applies the same test again and drops any that slip through.
* The curated wonders (``CURATED``) are verified against the List itself: each List entry page
  (``https://www.heritage.org.nz/list-details/<n>/<n>``, which embeds the entry's record) must say List number n,
  entry type "Historic Place Category 1" and status "Listed", n must be in the Wikidata extract, and the entry's text
  must not mention a wāhi tapu or wāhi tūpuna (a place that holds or overlaps one is never shown). The List's own
  name and coordinates are kept (the List's are used for the map point). Only these facts are kept: no text from
  the List is copied.
"""

from __future__ import annotations

import csv
import json
import re
import urllib.parse

from ..core.source import Source, SourceInfo

SPARQL = "https://query.wikidata.org/sparql"
HEADERS = {"User-Agent": "nzciv-pipeline/0.1", "Accept": "text/csv"}
CATEGORY_1 = "Q28822544"
LIST_URL = "https://www.heritage.org.nz/list/{n}"          # the public link shown in the app
LIST_PAGE = "https://www.heritage.org.nz/list-details/{n}/{n}"  # the server-rendered entry page that is read
ENTRY_TYPE = "Historic Place Category 1"

# Server-side exclusion (SPARQL/XPath regex, case-insensitive) on the English labels of other designations and of
# classes; EXCLUDE below repeats it client-side, with word boundaries.
_X_DESIGNATION = "w[āa]hi|t[ūu]puna|marae|urup[āa]"
_X_CLASS = ("marae|urup[āa]|wharenui|meeting house|w[āa]hi|t[ūu]puna|^p[āa]$|p[āa] site|k[āa]inga|burial|cemetery|"
            "grave|mausoleum|archaeolog|volcano|maunga")
EXCLUDE = re.compile(r"marae|urup[āa]|wharenui|meeting house|w[āa]hi\b|t[ūu]puna|\bp[āa]\b|\bp[āa] site|k[āa]inga|"
                     r"burial|cemetery|\bgraves?\b|mausoleum|archaeolog|volcano|maunga", re.I)

QUERY = f"""SELECT ?item ?itemLabel (GROUP_CONCAT(DISTINCT ?listno; separator="|") AS ?listnos)
 (SAMPLE(?coord) AS ?point) (GROUP_CONCAT(DISTINCT ?clsLabel; separator="|") AS ?classes) WHERE {{
  ?item p:P1435 ?st . ?st ps:P1435 wd:{CATEGORY_1} .
  FILTER NOT EXISTS {{ ?st pq:P582 ?end }}
  FILTER NOT EXISTS {{ ?item wdt:P1435 ?other . ?other rdfs:label ?ol .
                      FILTER(LANG(?ol) = "en" && REGEX(?ol, "{_X_DESIGNATION}", "i")) }}
  FILTER NOT EXISTS {{ ?item wdt:P31 ?c . ?c rdfs:label ?cl . FILTER(LANG(?cl) = "en" && REGEX(?cl, "{_X_CLASS}", "i")) }}
  OPTIONAL {{ ?item wdt:P3728 ?listno }}
  OPTIONAL {{ ?item wdt:P625 ?coord }}
  OPTIONAL {{ ?item wdt:P31 ?cls . ?cls rdfs:label ?clsLabel . FILTER(LANG(?clsLabel) = "en") }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". ?item rdfs:label ?itemLabel . }}
}} GROUP BY ?item ?itemLabel"""
QUERY_FILE = "category1.csv"

# Curated heritage wonders: (List number, short map label, theme). Hand-picked by this project, not ranked; chosen
# from the Wikidata extract and verified against the List. Two at most per territorial authority, spread over both
# islands and over themes; no wāhi tapu, wāhi tūpuna, marae, pā or burial ground. List 6 (Waitangi Treaty Grounds)
# was dropped in M5-fix: its entry contains a recognised wāhi tapu and overlaps a recognised wāhi tūpuna.
CURATED = [
    (4, "Pompallier", "mission and printing"),
    (2, "Kerikeri Mission House", "mission and settlement"),
    (94, "Auckland Museum", "remembrance and museums"),
    (141, "Rotorua Bath House", "tourism and spa"),
    (223, "Parliament House", "government"),
    (38, "Old St Paul's", "church architecture"),
    (7450, "Edwin Fox", "shipping and immigration"),
    (7049, "Denniston", "coal mining"),
    (7301, "Arts Centre", "education and the arts"),
    (311, "Church of the Good Shepherd", "high-country settlement"),
    (50, "Kawarau Gorge Bridge", "engineering and gold"),
    (2190, "Larnach Castle", "homes"),
]


def query_url() -> str:
    return f"{SPARQL}?{urllib.parse.urlencode({'query': QUERY})}"


def parse_point(text: str | None) -> tuple[float, float] | None:
    """'Point(174.0816 -35.2658)' → (174.0816, -35.2658)."""
    m = re.match(r"\s*Point\(\s*(-?[\d.]+)\s+(-?[\d.]+)\s*\)", text or "")
    return (round(float(m.group(1)), 5), round(float(m.group(2)), 5)) if m else None


def parse_extract(rows) -> tuple[list[dict], dict]:
    """CSV rows → (places, counts). A place is kept only when no class and not its name matches EXCLUDE; places
    without a List number are kept (they cannot be curated) and counted."""
    places, counts = [], {"rows": 0, "excluded": 0, "no_listno": 0, "no_point": 0}
    for r in rows:
        counts["rows"] += 1
        classes = sorted({c.strip() for c in (r.get("classes") or "").split("|") if c.strip()})
        name = (r.get("itemLabel") or "").strip()
        if EXCLUDE.search(name) or any(EXCLUDE.search(c) for c in classes):
            counts["excluded"] += 1
            continue
        listnos = sorted({int(x) for x in (r.get("listnos") or "").split("|") if x.strip().isdigit()})
        point = parse_point(r.get("point"))
        counts["no_listno"] += not listnos
        counts["no_point"] += point is None
        places.append({"qid": (r.get("item") or "").rsplit("/", 1)[-1], "name": name, "listnos": listnos,
                       "lon": point[0] if point else None, "lat": point[1] if point else None,
                       "wikidata_classes": classes})
    places.sort(key=lambda p: (p["listnos"][:1] or [10 ** 9], p["qid"]))
    return places, counts


def _flight_text(page: str) -> str:
    """The Next.js server payload of a List page (self.__next_f.push([1, "..."]) strings), concatenated."""
    return "".join(json.loads(m) for m in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', page))


def _str_field(s: str, key: str) -> str | None:
    m = re.search(r'"%s":("(?:[^"\\]|\\.)*")' % re.escape(key), s)
    return json.loads(m.group(1)) if m else None


# A List entry that mentions a wāhi tapu or wāhi tūpuna anywhere in its text (recognised inside the extent, a
# report for one, or a sacred site in its history) is never shown, whatever its own class.
SENSITIVE_TEXT = re.compile(r"w[āa]hi\s+(tapu|t[ūu]puna)", re.I)


def list_entry(page: str) -> dict | None:
    """{listno, name, entry_type, status, lat, lon, sensitive} from a List entry page, or None if the page holds no
    entry. `sensitive` is the first wāhi tapu / wāhi tūpuna mention in the entry's text, else None."""
    s = _flight_text(page)
    m = re.search(r'"listEntry":\{"listNumber":(\d+),"name":("(?:[^"\\]|\\.)*")', s)
    if not m:
        return None
    rest = s[m.start():]
    loc = re.search(r'"location":\{"latitude":(-?[\d.]+),"longitude":(-?[\d.]+)\}', rest)
    return {"listno": int(m.group(1)), "name": json.loads(m.group(2)),
            "entry_type": _str_field(rest, "listEntryType"), "status": _str_field(rest, "listEntryStatus"),
            "lat": round(float(loc.group(1)), 5) if loc else None,
            "lon": round(float(loc.group(2)), 5) if loc else None,
            "sensitive": (lambda h: h.group(0) if h else None)(SENSITIVE_TEXT.search(s))}


def verify(curated, entries: dict[int, dict | None], extract_listnos: set[int]) -> tuple[list[dict], list[str]]:
    """(verified curated records, problems). A curated place is verified when its List page shows the same number,
    entry type Historic Place Category 1, status Listed, the number is in the Wikidata extract, and the entry does not
    mention a wāhi tapu or wāhi tūpuna."""
    ok, problems = [], []
    for n, short, theme in curated:
        e = entries.get(n)
        why = ("no List entry on the page" if not e else
               f"List page shows number {e['listno']}" if e["listno"] != n else
               f"entry type is {e['entry_type']!r}" if e["entry_type"] != ENTRY_TYPE else
               f"status is {e['status']!r}" if e["status"] != "Listed" else
               "not in the Wikidata Category 1 extract" if n not in extract_listnos else
               f"the entry mentions a {e['sensitive']} (never shown)" if e.get("sensitive") else
               "no coordinates on the List" if e["lat"] is None else None)
        if why:
            problems.append(f"List {n} ({short}): {why}")
            continue
        ok.append({"listno": n, "short": short, "theme": theme, "listed_as": e["name"], "category": 1,
                   "entry_type": e["entry_type"], "status": e["status"], "lon": e["lon"], "lat": e["lat"],
                   "url": LIST_URL.format(n=n)})
    return ok, problems


class WikidataHnzpt(Source):
    info = SourceInfo(
        id="wikidata_hnzpt",
        title="Heritage New Zealand List Category 1 historic places (via Wikidata) and List entries",
        publisher="Wikidata (CC0), from the New Zealand Heritage List / Rārangi Kōrero of Heritage New Zealand Pouhere "
                  "Taonga; List entries read from heritage.org.nz",
        homepage="https://www.heritage.org.nz/list",
        license="Wikidata: CC0. Facts only (List number, name, entry type, status, coordinates) are read from the "
                "Heritage New Zealand List pages, with attribution; no List text is copied.",
        description="The Category 1 historic places of the New Zealand Heritage List as recorded on Wikidata (List "
        "number, coordinate, class), and, for the few places this project shows as wonders, the List's own entry "
        "(name, entry type, status, location) as a check. Places with Māori cultural designations or classes are "
        "never fetched or kept.",
        used_for=["Wonders: a curated list of Heritage New Zealand Category 1 historic places"],
    )

    def fetch(self, force=False):
        self.download(query_url(), QUERY_FILE, force=force, headers=HEADERS)
        for n, _, _ in CURATED:
            self.download(LIST_PAGE.format(n=n), f"list/{n}.html", force=force)

    def process(self):
        with open(self.raw_dir / QUERY_FILE, encoding="utf-8", newline="") as f:
            places, counts = parse_extract(csv.DictReader(f))
        if len(places) < 800:
            raise RuntimeError(f"only {len(places)} Category 1 places in the Wikidata extract (expected about 1,100)")
        files = [QUERY_FILE]
        entries = {}
        for n, _, _ in CURATED:
            rel = f"list/{n}.html"
            entries[n] = list_entry((self.raw_dir / rel).read_text(encoding="utf-8", errors="replace"))
            files.append(rel)
        curated, problems = verify(CURATED, entries, {n for p in places for n in p["listnos"]})
        if problems:
            raise RuntimeError("curated heritage places failed verification: " + "; ".join(problems))
        print(f"    {len(places)} Category 1 places kept from {counts['rows']} rows ({counts['excluded']} excluded "
              f"client-side, {counts['no_listno']} without a List number); {len(curated)} curated places verified")
        return {
            "vintage": f"Wikidata Heritage NZ Category 1 extract ({len(places)} places) and {len(curated)} List "
                       "entries, as fetched",
            "_files": files,
            "designation": f"wd:{CATEGORY_1} (Heritage New Zealand Category 1 historic place listing), current",
            "exclusion_rule": "Never kept: items with any wāhi tapu, wāhi tūpuna or wāhi tapu area designation, and "
                              "items whose class or name is a marae, meeting house, pā, kāinga, urupā, burial "
                              "ground, cemetery, archaeological site, maunga or volcano (filtered in the query and "
                              "again here).",
            "verification": f"Each curated place's List page ({LIST_PAGE.format(n='<n>')}) shows that List number, "
                            f"entry type '{ENTRY_TYPE}' and status 'Listed', the number is in the extract, and the "
                            "entry's text does not mention a wāhi tapu or wāhi tūpuna.",
            "counts": counts,
            "places": places,
            "curated": curated,
        }
