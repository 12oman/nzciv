// The advisors' data model: three "levels" (regions, fuas = functional urban areas, tas = territorial authorities) of
// rows with typed fields, plus the links between rows and the hex map (row → highlight, cell → row). Built once from
// app.data (tas.json optional: until it is built, the TA level is null and every view says so).
//
//   level = {id, label, noun, rows: [row], fields: [field], field(key), value(row, key),
//            highlight(rows, opts) → app.state.highlight, rowAtCell(cell) → row | null, focus(row), byKey: Map}
//   row   = {key, name, sub, level, ref, ranked?, v: {fieldKey: value}}
//   field = {key, label, format, unit, higher_is, source, description, lens?, group, derived?}
//
// Medians (income, rent, age) are shown only where Stats NZ publishes them for that area: they are never averaged or
// rolled up (DECISIONS D5.9). Shares and densities can be rolled up from TAs to regions; those are marked ≈.
import { fin, ratio } from "./util.js";
import { frameBox, rpxScale } from "./frame.js";

// tas.json columns → the lenses.json lens with the same recipe (PORT_PLAN §5.7).
const TA_LENS = {
  density: "density", income: "income", rent: "rent", deprivation: "deprivation", median_age: "age", overseas_born: "overseas_born",
  degree: "degree", internet: "internet", homeownership: "homeownership", te_reo: "te_reo", maori_descent: "maori_descent",
  no_vehicle: "no_vehicle", forest: "forest", indigenous: "indigenous_forest", developed: "developed",
  religion: "religion", largest_religion: "largest_religion", quakes: "quakes",
};
// TA shares rolled up to regions as population-weighted means (≈: the TA's denominator is not its population, and a
// TA that spans regions counts in full in the region holding its largest land part). Medians are never rolled up.
const ROLLUP = ["overseas_born", "degree", "internet", "homeownership", "no_vehicle", "religion"];
const LAND_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"];
// world.json `pct` groupings of LCDB v6.0 classes (DATA_CONTRACTS world.json).
export const LAND_LABEL = {
  forest: "Forest", crop: "Cropland & orchards", pasture: "Pasture", grass: "Tussock & grassland", shrub: "Scrub", wetland: "Wetland", developed: "Built-up",
};
export const LAND_COLOR = {
  forest: "#3f7a3a", crop: "#d2c457", pasture: "#93b852", grass: "#b9b06a", shrub: "#c9a874", wetland: "#4f9a86", developed: "#9a8f9e",
};
export { LAND_KEYS };

export function buildData(app) {
  const { cities = [], regions = [], nation = {}, tas, resources, sources = [] } = app.data;
  const w = app.w;
  const grid = w.grid;
  const owner = w.raw.owner;
  const taOf = w.raw.ta || [];
  const n = grid.size;

  // --- cell indexes ---------------------------------------------------------------------------------------------
  const regionCells = new Map();
  const taCells = new Map();
  for (let i = 0; i < n; i++) {
    const o = owner[i];
    if (!(o >= 0)) continue;
    if (!regionCells.has(o)) regionCells.set(o, []);
    regionCells.get(o).push(i);
    const t = taOf[i];
    if (t >= 0) {
      if (!taCells.has(t)) taCells.set(t, []);
      taCells.get(t).push(i);
    }
  }
  // cell → FUA: footprints, smaller FUAs first so a bigger one's majority wins; then every city's own cell.
  const cellFua = new Map();
  for (let k = cities.length - 1; k >= 0; k--) for (const cell of cities[k].footprint || []) cellFua.set(cell, cities[k]);
  for (const c of cities) if (c.cell != null) cellFua.set(c.cell, c);

  const srcTitle = new Map(sources.map((s) => [s.id, s]));
  const nat = nation.nation || {};
  const vintage = nation.vintage || "2023 Census";
  const gdpVintage = nation.gdp_vintage || "Stats NZ regional GDP";
  const growthVintage = nation.growth_vintage || "2018 and 2023 Censuses";
  const taVintage = tas?.vintage || vintage;
  const gdpYear = nation.gdp_year ? `YE March ${nation.gdp_year}` : "";
  const yrs = (nation.growth_years || nat.growth_years || []).join("–");

  // --- fields ---------------------------------------------------------------------------------------------------
  // maori_caveat: a Māori data field's caveat (tas.json fields, DATA_CONTRACTS Global rules), shown in full wherever it is.
  const F = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Economy", derived: !!o.derived, ...(o.maori_caveat ? { maori_caveat: o.maori_caveat } : {}) });
  // level: "regions" (published Stats NZ rows) | "fuas" (sums of SA2/SA1 counts; GDP apportioned)
  const econFields = (level) => {
    const fua = level === "fuas";
    const popSrc = fua ? "census23" : "place_summaries";
    const counted = fua ? " Summed over the urban area's SA2s (SA1s where an SA2 is split), so it is a sum of randomly rounded counts (≈)." : " Randomly rounded to base 3.";
    return [
      F("population", "Population", "int", { unit: "people", source: popSrc, group: "People", lens: "density", description: `Census usually resident population (${vintage}).${counted}` }),
      F("growth", "Growth", "signed", { unit: "population change", source: "census23", group: "People", description: `Change in the census usually resident population ${yrs} (${growthVintage}), both years on the same boundaries. Blank where a member area has no published count, or the change passes the 40% sanity cap.` }),
      F("gdp", fua ? "GDP ≈" : "GDP", "money", {
        unit: `NZD per year${gdpYear ? `, ${gdpYear}` : ""}`, source: "statsnz_regional_gdp",
        description: fua
          ? `≈ The urban area's share of each region's GDP, industry by industry, in proportion to its employees (Stats NZ Business Demography): an estimate, not a published figure (${gdpVintage}).`
          : `Regional GDP in current prices, as published (${gdpVintage}). Tasman and Nelson, published together, are split by employee counts (≈).`,
      }),
      F("gdp_pc", fua ? "GDP per person ≈" : "GDP per person", "nzd", { unit: "NZD per resident", higher_is: "good", source: "statsnz_regional_gdp", description: `GDP ÷ census population (GDP ${gdpYear || "year"} ÷ ${vintage} residents: a year apart).${fua ? " The GDP is apportioned (≈)." : ""}` }),
      F("median_income", "Income", "nzd", { unit: "median household income, NZD per year", higher_is: "good", source: "place_summaries", group: "Prosperity", lens: "income", description: `Median household income as Stats NZ publishes it (${vintage})${fua ? " for the urban area's main urban core" : ""}. Blank where none is published: medians are never averaged.` }),
      F("median_rent", "Rent (weekly)", "nzd", { unit: "median weekly rent, NZD", source: "place_summaries", group: "Prosperity", lens: "rent", description: `Median weekly rent paid by renting households, as Stats NZ publishes it (${vintage})${fua ? " for the urban area's main urban core" : ""}.` }),
      F("rent_share", "Rent ÷ income", "pct", { unit: "median rent × 52 ÷ median income", higher_is: "bad", group: "Prosperity", derived: true, description: "Median weekly rent × 52 ÷ median household income: a ratio of two published medians from different households, not the share of renters under pressure." }),
      F("unemployment", "Unemployment", "pct", { unit: "unemployed ÷ labour force", higher_is: "bad", source: popSrc, group: "Prosperity", description: `Unemployed ÷ (employed full-time + part-time + unemployed), census usual residents 15+ (${vintage}).` }),
      F("employed", "Employed", "int", { unit: "employed residents", source: popSrc, description: `Employed residents (full-time + part-time), counted where they live (${vintage}).${fua ? " ≈ (sum of rounded counts)." : ""}` }),
      ...(nation.yields || []).filter((y) => y.unit !== "nzd").map((y) => F(`y_${y.key}`, `${y.label} workers`, "int", { unit: "workers", source: "census23", group: "Yields", description: y.description })),
    ];
  };
  const rollupFields = () => tas ? [...ROLLUP.map((k) => {
    const f = tas.fields.find((x) => x.key === k);
    if (!f) return null;
    return F(k, `${f.label} ≈`, f.format, {
      unit: f.unit, higher_is: f.higher_is, source: f.source || "census23", group: groupOf(k), lens: TA_LENS[k], derived: true, maori_caveat: f.maori_caveat,
      description: `${f.description || ""} Rolled up from territorial authorities as a population-weighted mean (an approximation, not the region's own figure; a TA that spans regions counts in the region holding most of its land) (${taVintage}).`,
    });
  }), F("density", "Density ≈", "float", { unit: "people / km²", source: "place_summaries", group: "People", lens: "density", derived: true, description: `Residents ÷ land area, summed over the territorial authorities whose largest land part is in the region (${taVintage}).` }),
  F("land_km2", "Land area ≈", "km2", { unit: "km²", source: "place_summaries", group: "Land", derived: true, description: "Land area of the territorial authorities whose largest land part is in the region (Stats NZ)." }),
  ].filter(Boolean) : [];

  // --- roll-ups from TAs to regions -------------------------------------------------------------------------------
  const roll = new Map();
  const tRows = [];
  let col = {};
  if (tas) {
    col = Object.fromEntries(tas.columns.map((k, j) => [k, j]));
    tas.rows.forEach((r, i) => tRows.push({ r, i }));
    for (const { r } of tRows) {
      const key = r[col.region];
      if (key == null) continue;
      let a = roll.get(key);
      if (!a) roll.set(key, (a = { pop: 0, land: 0, s: {}, wt: {} }));
      const pop = r[col.population];
      if (fin(pop)) a.pop += pop;
      if (fin(r[col.land_km2])) a.land += r[col.land_km2];
      for (const k of ROLLUP) {
        const v = r[col[k]];
        if (fin(v) && fin(pop) && pop > 0) {
          a.s[k] = (a.s[k] || 0) + v * pop;
          a.wt[k] = (a.wt[k] || 0) + pop;
        }
      }
    }
  }
  const rolled = (key) => {
    const a = roll.get(key);
    const out = {};
    if (!a) return out;
    out.density = a.land > 0 ? a.pop / a.land : null;
    out.land_km2 = a.land || null;
    for (const k of ROLLUP) out[k] = a.wt[k] ? a.s[k] / a.wt[k] : null;
    return out;
  };

  const econValues = (o) => ({
    population: o.population ?? null,
    growth: o.growth ?? null,
    gdp: o.gdp ?? o.yields?.gold ?? null,
    gdp_pc: ratio(o.gdp ?? o.yields?.gold, o.population),
    gdp_approx: Array.isArray(o.gdp_estimated) && o.gdp_estimated.length > 0,
    median_income: o.median_income ?? null,
    median_rent: o.median_rent ?? null,
    // Below the 60% rule: the main urban area's own published medians (cities.json median_core), shown only as a
    // labelled stand-in in a blank cell, never sorted, filtered or plotted as the FUA's.
    median_core: o.median_core ?? null,
    rent_share: fin(o.median_rent) && fin(o.median_income) && o.median_income > 0 ? (o.median_rent * 52) / o.median_income : null,
    unemployment: o.unemployment ?? null,
    employed: o.employed ?? null,
    ...Object.fromEntries((nation.yields || []).filter((y) => y.unit !== "nzd").map((y) => [`y_${y.key}`, o.yields?.[y.key] ?? null])),
  });

  // --- resources by place ---------------------------------------------------------------------------------------
  const items = resources?.items || [];
  const typeById = new Map((resources?.types || []).map((t) => [t.id, t]));
  const mwByFua = new Map();
  items.forEach((it) => {
    if (typeById.get(it.type)?.unit !== "MW" || !fin(it.value) || !it.fua) return;
    mwByFua.set(it.fua, (mwByFua.get(it.fua) || 0) + it.value);
  });

  // --- regions --------------------------------------------------------------------------------------------------
  const regionList = Array.isArray(regions) ? regions : [];
  const regionRows = regionList.map((s, idx) => ({
    key: s.abbr, name: s.name, sub: s.ranked === false ? "not ranked" : s.abbr, level: "regions", ref: idx, ranked: s.ranked !== false,
    v: {
      name: s.name, abbr: s.abbr, ...econValues(s), ...rolled(s.abbr),
      ...Object.fromEntries([...LAND_KEYS, "indigenous"].map((k) => [`land_${k}`, s.land?.[k] ?? null])),
      energy_mw: s.energy ? s.energy.total : null,
    },
  }));
  const landFields = [...LAND_KEYS, "indigenous"].map((k) => F(`land_${k}`, k === "indigenous" ? "Native forest" : LAND_LABEL[k], "pct", {
    unit: "share of land", source: "lcdb", group: "Land",
    description: k === "indigenous"
      ? "Share of the land in indigenous forest (LCDB 54 and 69; part of Forest), the mean over the region's hexes."
      : `Share of the land in ${LAND_LABEL[k].toLowerCase()} (LCDB v6.0, the mean over the region's hexes).`,
    lens: k === "forest" ? "forest" : k === "developed" ? "developed" : k === "indigenous" ? "indigenous_forest" : k === "crop" || k === "pasture" ? "farmland" : null,
  }));
  const energyField = F("energy_mw", "Mapped power", "mw", { unit: "MW of mapped sites", source: "ea_generation", group: "Energy", description: "Capacity of the power stations mapped as resources (each type above its size threshold): not the total generating capacity." });
  const regions_ = makeLevel({
    id: "regions", label: "Regions", noun: "region",
    rows: regionRows,
    fields: [F("name", "Region", "text", { group: "Name" }), ...econFields("regions"), ...rollupFields(), ...landFields, energyField],
    highlight: (rows) => ({ regions: new Set(rows.map((r) => r.ref)) }),
    rowAtCell: (cell) => (owner[cell] >= 0 ? regionRows[owner[cell]] || null : null),
    focus: (row) => app.selectRegion?.(row.ref, { fly: true }),
    cellsOf: (row) => regionCells.get(row.ref) || [],
  });

  // --- functional urban areas -----------------------------------------------------------------------------------
  const regionName = new Map(regionList.map((s) => [s.abbr, s.name]));
  const fuaRows = cities.map((c) => ({
    key: c.id, name: c.name, sub: (c.regions || []).join("–"), level: "fuas", ref: c,
    v: {
      name: c.name, regions: (c.regions || []).map((a) => regionName.get(a) || a).join(", "), kind: c.fua_class_name || c.fua_class || null,
      ...econValues(c), energy_mw: mwByFua.get(c.id) ?? 0,
    },
  }));
  const fuaByCity = new Map(fuaRows.map((r) => [r.ref, r]));
  const fuas = makeLevel({
    id: "fuas", label: "Urban areas", noun: "urban area",
    rows: fuaRows,
    fields: [
      F("name", "Urban area", "text", { group: "Name" }),
      F("regions", "Regions", "text", { group: "Name", description: "The regions the functional urban area touches, largest population first." }),
      F("kind", "Class", "text", { group: "Name", description: "Stats NZ functional urban area class (2026): metropolitan area (100,000+ in the urban core), large regional centre (30,000–99,999), medium regional centre (10,000–29,999) or small regional centre." }),
      ...econFields("fuas"), energyField,
    ],
    highlight: (rows, o = {}) => {
      const cells = new Set();
      for (const r of rows) for (const c of r.ref.footprint || [r.ref.cell]) cells.add(c);
      return { cells, cities: rows.length <= (o.ringMax ?? 30) ? new Set(rows.map((r) => r.key)) : undefined };
    },
    rowAtCell: (cell) => { const c = cellFua.get(cell); return c ? fuaByCity.get(c) : null; },
    focus: (row) => app.selectCity(row.ref, { fly: true }),
    cellsOf: (row) => row.ref.footprint || [row.ref.cell],
  });

  // --- territorial authorities ------------------------------------------------------------------------------------
  let tas_ = null;
  if (tas) {
    const cols = tas.columns;
    const cityName = new Map(cities.map((c) => [c.id, c.name]));
    // tas.json carries the largest_religion category id; tables and filters read better with its name.
    const relName = new Map((app.lensById?.get("largest_religion")?.categories || []).map((c) => [c.id, c.name]));
    const taRows = tRows.map(({ r, i }) => {
      const v = {};
      cols.forEach((k, j) => (v[k] = Array.isArray(r[j]) ? r[j].join("–") : r[j]));
      v.urban = v.fua ? cityName.get(v.fua) || null : null;
      if (v.largest_religion != null) v.largest_religion = relName.get(v.largest_religion) || v.largest_religion;
      return { key: v.code, name: shortTA(v.name), full: v.name, sub: v.region, level: "tas", ref: i, v };
    });
    // tas.json rows follow world.json tas; map by code anyway in case they ever diverge.
    const worldIdx = new Map((w.raw.tas || []).map((t, k) => [t.code, k]));
    for (const row of taRows) row.ref = worldIdx.get(row.key) ?? row.ref;
    const rowByWorld = new Map(taRows.map((r) => [r.ref, r]));
    // A TA smaller than a hex owns no cell: tas.json `cell` (the hex nearest its centroid) stands in.
    const cellsOfRow = (r) => taCells.get(r.ref) || (Number.isInteger(r.v.cell) ? [r.v.cell] : []);
    const skip = new Set(["fua", "code", "cell"]);
    const fields = tas.fields.filter((f) => !skip.has(f.key)).map((f) => ({
      ...F(f.key, f.key === "name" ? "Territorial authority" : f.label, f.format, { unit: f.unit, higher_is: f.higher_is, source: f.source, description: f.description, lens: TA_LENS[f.key], group: groupOf(f.key), maori_caveat: f.maori_caveat }),
    }));
    fields.splice(Math.min(2, fields.length), 0, F("urban", "Urban area", "text", { group: "Name", description: "The functional urban area holding the largest share of the TA's people, if any." }));
    tas_ = makeLevel({
      id: "tas", label: "Districts & cities", noun: "territorial authority",
      rows: taRows, fields,
      highlight: (rows) => {
        const cells = new Set();
        for (const r of rows) for (const c of cellsOfRow(r)) cells.add(c);
        return { cells };
      },
      rowAtCell: (cell) => (taOf[cell] >= 0 ? rowByWorld.get(taOf[cell]) || null : null),
      focus: (row) => {
        let cells = cellsOfRow(row);
        // A TA smaller than a hex with no stand-in cell: frame its urban area instead, or open its region.
        if (!cells.length && row.v.fua) cells = cities.find((c) => c.id === row.v.fua)?.footprint || [];
        if (!cells.length) return app.selectRegion?.(row.v.region, { fly: true });
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        for (const c of cells) {
          const x = grid.cx(c), y = grid.cy(c);
          x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
        }
        const pad = Math.max(grid.R * 4, 15); // km
        frameBox(app, { x0: x0 - pad, y0: y0 - pad, x1: x1 + pad, y1: y1 + pad }, { pad: 24, maxScale: rpxScale(app, 60) });
      },
      cellsOf: (row) => cellsOfRow(row),
    });
  }

  const tasOffMap = tas_ ? tas_.rows.filter((r) => !tas_.cellsOf(r).length).length : 0; // no hex, not even a stand-in
  return {
    app, nation, nat, vintage, gdpVintage, growthVintage, taVintage, tasOffMap,
    levels: { regions: regions_, fuas, tas: tas_ },
    regionCells, taCells, cellFua, fuaByCity,
    items, typeById,
    source: (id) => srcTitle.get(id) || null,
  };
}

/** "Waimakariri District" → "Waimakariri", "Chatham Islands Territory" → "Chatham Islands" (tables, chart labels).
 *  City councils keep "City" ("Hamilton City"), so they are not mistaken for a region or an urban area. */
export function shortTA(name) {
  return String(name || "").replace(/ District$/, "").replace(/ Territory$/, "");
}

function groupOf(k) {
  if (["population", "density", "median_age", "overseas_born", "growth", "te_reo", "maori_descent"].includes(k)) return "People";
  if (["income", "rent", "deprivation", "homeownership"].includes(k)) return "Prosperity";
  if (["degree", "internet"].includes(k)) return "Knowledge";
  if (["no_vehicle"].includes(k)) return "Daily life";
  if (["forest", "indigenous", "crop", "pasture", "developed", "land_km2"].includes(k)) return "Land";
  if (["name", "region", "regions", "urban"].includes(k)) return "Name";
  if (["religion", "largest_religion"].includes(k)) return "Faith";
  if (["quakes"].includes(k)) return "Hazards";
  return "Other";
}

function makeLevel(def) {
  const fieldByKey = new Map(def.fields.map((f) => [f.key, f]));
  const byKey = new Map(def.rows.map((r) => [r.key, r]));
  return {
    ...def,
    byKey,
    field: (k) => fieldByKey.get(k) || null,
    value: (row, k) => row.v[k] ?? null,
    numericFields: () => def.fields.filter((f) => f.format !== "text"),
    /** Add fields after the fact (optional files that load on demand); a key already present is skipped. */
    addFields(list) {
      for (const f of list) {
        if (fieldByKey.has(f.key)) continue;
        def.fields.push(f);
        fieldByKey.set(f.key, f);
      }
    },
  };
}

// --- fields from files that load on demand ------------------------------------------------------------------------
// extendData(data, names) loads the named files (defence, districts, citizens) through app.loadData and adds their
// columns to the levels once per data model. Missing files (null: not built yet) add nothing. Returns the files by name.
const F4 = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Other", derived: !!o.derived });

export async function extendData(data, names) {
  const app = data.app;
  const files = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await app.loadData(n).catch(() => null)])));
  data.extended ??= new Set();
  for (const n of names) {
    if (data.extended.has(n) || !files[n]) continue;
    data.extended.add(n);
    try {
      if (n === "defence") extendDefence(data, files[n]);
      if (n === "districts") extendDistricts(data, files[n]);
      if (n === "citizens") extendCitizens(data, files[n]);
    } catch (err) {
      console.error(`advisors: could not add the ${n} columns`, err);
    }
  }
  return files;
}

function extendDefence(data, def) {
  const { regions, fuas } = data.levels;
  const v = def.vintage || {};
  const sitesV = typeof v === "string" ? v : v.sites || "NZDF sites";
  const count = (k) => {
    const m = new Map();
    for (const it of def.installations || []) if (it[k]) m.set(it[k], (m.get(it[k]) || 0) + 1);
    return m;
  };
  const byRegion = count("region"), byFua = count("fua");
  regions.addFields([
    F4("installations", "Defence sites", "int", { unit: "mapped NZDF sites", source: "nzdf_sites", group: "Defence", description: `NZ Defence Force camps and bases in the region, from the curated list (${sitesV}). Sizes are not comparable: a site can be a headquarters or a training area.` }),
  ]);
  for (const r of regions.rows) r.v.installations = byRegion.get(r.key) || 0;
  fuas.addFields([
    F4("encampment", "Defence presence", "text", { source: "nzdf_sites", group: "Defence", description: `Defence town or Defence presence when a major NZDF camp or base is in the urban area; blank otherwise. ${def.rule || ""}` }),
    F4("installations", "Defence sites", "int", { unit: "mapped NZDF sites", source: "nzdf_sites", group: "Defence", description: `NZDF camps and bases in the urban area's footprint (${sitesV}).` }),
    F4("defence_emp", "Defence employees ≈", "int", { unit: "employees, where they work", source: "statsnz_business_demography", group: "Defence", description: "Business Demography employee count in ANZSIC06 O760 Defence (February), at the workplace: randomly rounded, so ≈." }),
  ]);
  for (const r of fuas.rows) {
    const c = def.cities?.[r.key];
    r.v.encampment = c ? (def.city_tiers?.[c.tier] || (c.tier === "defence_town" ? "Defence town" : "Defence presence")) + (c.naval ? " (naval)" : "") : null;
    r.v.installations = byFua.get(r.key) || 0;
    r.v.defence_emp = c?.defence_emp ?? null;
  }
}

function extendDistricts(data, d) {
  const { fuas, tas } = data.levels;
  const cat = new Map((d.catalog || []).map((c) => [c.id, c]));
  const vint = d.vintage || "Stats NZ Business Demography";
  const src = "statsnz_business_demography";
  fuas.addFields([
    F4("city_type", "City type", "text", { source: src, group: "Districts", description: `The city's badge: named after its strongest district, or its speciality when one is at least 3× the national share of jobs (${vint}). Blank: no district passes (a diversified economy).` }),
    F4("districts", "Districts", "text", { source: src, group: "Districts", description: `Industry districts the urban area qualifies for, strongest first. ${d.rule?.text || ""}` }),
    F4("n_districts", "Number of districts", "int", { source: src, group: "Districts", description: "How many districts pass the rule (up to 5)." }),
    F4("bd_jobs", "Employees ≈", "int", { unit: "employees, where the business is", source: src, group: "Districts", description: `Employee count summed over the urban area's SA2s (${vint}). Counted where the business is, unlike the census figures (where people live); randomly rounded (≈).` }),
    F4("top_industry", "Most specialised industry", "text", { source: src, group: "Districts", description: "The ANZSIC06 industry group with the highest location quotient among those with enough jobs." }),
    F4("top_lq", "Its location quotient", "lq", { unit: "× the national share of jobs", source: src, group: "Districts", description: "Location quotient of the most specialised industry: its share of the urban area's employees ÷ its share of New Zealand's." }),
  ]);
  for (const r of fuas.rows) {
    const c = d.cities?.[r.key];
    const top = c?.top?.[0];
    Object.assign(r.v, {
      city_type: c?.badge?.label ?? null,
      districts: c ? (c.districts || []).map((x) => cat.get(x.id)?.name || x.id).join(", ") || null : null,
      n_districts: c ? (c.districts || []).length : null,
      bd_jobs: c?.emp ?? null,
      top_industry: top ? d.industries?.[top.anzsic]?.title || top.anzsic : null,
      top_lq: top?.lq ?? null,
    });
  }
  if (tas && d.tas) {
    tas.addFields([
      F4("districts", "Districts", "text", { source: src, group: "Districts", description: `Industry districts the territorial authority qualifies for, strongest first (${vint}). ${d.rule?.ta_note || ""}` }),
      F4("bd_jobs", "Employees ≈", "int", { unit: "employees, where the business is", source: src, group: "Districts", description: `Employee count (${vint}), randomly rounded (≈).` }),
    ]);
    for (const r of tas.rows) {
      const c = d.tas[r.key];
      r.v.districts = c ? (c.districts || []).map((x) => cat.get(x[0])?.name || x[0]).join(", ") || null : null;
      r.v.bd_jobs = c?.emp ?? null;
    }
  }
}

// Citizens: a few telling shares of each census row (the City View draws the whole mix as person icons).
const CZ = [
  ["workforce", "executive", "Managers"], ["workforce", "professional", "Professionals"], ["workforce", "technician", "Technicians & trades"],
  ["workforce", "healer", "Community & personal service"], ["workforce", "clerk", "Clerical & admin"], ["workforce", "service", "Sales workers"],
  ["workforce", "maker", "Machine operators & drivers"], ["workforce", "labourer", "Labourers"],
  ["age", "child", "Children"], ["age", "young", "Young adults"], ["age", "elder", "65 and over"],
  ["commute", "drove", "Drive to work"], ["commute", "transit", "Public transport"], ["commute", "walk_cycle", "Walk or cycle"], ["commute", "home", "Work at home"],
  ["education", "postgraduate", "Postgraduate degrees"],
  ["nativity", "nz_born", "Born in New Zealand"],
];
function extendCitizens(data, cz) {
  const { fuas } = data.levels;
  const vint = cz.vintage || "2023 Census";
  const label = new Map(Object.entries(cz.groups || {}).flatMap(([row, list]) => list.map((g) => [`${row}.${g.key}`, g.label])));
  const rowDesc = cz.rows || {};
  const grp = { workforce: "Citizens: work", age: "Citizens: age", commute: "Citizens: commute", education: "Citizens: education", nativity: "Citizens: origin" };
  fuas.addFields([
    ...CZ.map(([row, key, lbl]) => F4(`cz_${key}`, `${lbl} ≈`, "pct", {
      unit: `share of ${(rowDesc[row] || row).toLowerCase()}`, source: "census23", group: grp[row],
      description: `${label.get(`${row}.${key}`) || lbl}: share of ${(rowDesc[row] || row).toLowerCase()} (${vint}). Sums of randomly rounded counts (≈); blank where the counts are suppressed.${row === "commute" ? " Shares of people who stated a main means of travel to work, not of all residents." : ""}`,
    })),
    F4("cz_median_age", "Median age", "years", { unit: "years", source: "census23", group: grp.age, description: `Median age of residents where Stats NZ publishes it for the urban area (${vint}); blank otherwise.` }),
    F4("cz_degree", "Bachelor's or higher ≈", "pct", { unit: "of people 15+ who stated a qualification", source: "census23", group: grp.education, description: `People 15+ with a bachelor's degree or higher (${vint}), ≈.` }),
    F4("cz_overseas", "Born overseas ≈", "pct", { unit: "of people who stated a birthplace", source: "census23", group: grp.nativity, description: `People born overseas (${vint}), ≈.` }),
    F4("cz_specialist", "Most over-represented citizen", "text", { source: "census23", group: "Citizens", description: `The category most over-represented against the national share (at least 1.5×). ${cz.rule?.text || ""}` }),
  ]);
  for (const r of fuas.rows) {
    const c = cz.cities?.[r.key];
    for (const [row, key] of CZ) r.v[`cz_${key}`] = c?.[row]?.shares?.[key] ?? null;
    r.v.cz_median_age = c?.age?.median ?? null;
    r.v.cz_degree = c?.education?.degree_plus ?? null;
    r.v.cz_overseas = c?.nativity?.overseas_born ?? null;
    const sp = (c?.specialists || []).find((s) => s.ratio >= 1);
    r.v.cz_specialist = sp ? `${label.get(`${sp.row}.${sp.key}`) || sp.key} ×${sp.ratio.toFixed(1)}${c.reliable === false ? " (small centre: rough)" : ""}` : null;
  }
}

/** The highlight for a set of rows of one level, with defaults (gold outline, other land dimmed when asked). */
export function rowsHighlight(level, rows, opts = {}) {
  if (!level || !rows || !rows.length) return null;
  const one = rows.length === 1 ? rows[0] : null;
  const label = opts.label ?? (one ? (one.level === "regions" ? one.name : `${one.full || one.name}${one.sub ? `, ${one.sub}` : ""}`) : "");
  return { ...level.highlight(rows, opts), dimOthers: !!opts.dim, color: opts.color, label };
}
