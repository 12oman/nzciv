// Map-art extension: tile improvements (motorways and state highways, rail, the Cook Strait ferry, ports, airports),
// defence sites and their restricted ground, wonders and protected land, and freight trade routes, each as a static
// layer drawn into the cached map (nothing animates; an idle map draws no frames), with a switch in the "Map" menu.
//
// Data: infrastructure.json, defence.json, wonders.json and trade.json (loaded eagerly by main.js right after the
// first frame; app.loadData returns the same promise). A missing file (null, e.g. trade.json when its source was not
// fetched) leaves its layers off and its switch greyed out ("not yet available"); the switch turns on by itself when the file arrives. Defaults: roads, rail, ports & airports, defence
// and wonders on (roads, rail and hubs only once zoomed in, the Cook Strait ferry from just above the home view: see
// each layer's minRpx), trade routes off. Toggle ids are hash keys (#layers=roads,rail,defence): `defence` was
// `military` in usaciv.
import { createModel } from "./model.js";
import { makeLayers } from "./layers.js";
import { tips } from "./tips.js";

// Each switch's data file: a switch whose file is missing (null) is shown greyed out, "not yet available".
const FILE_OF = { roads: "infrastructure", rail: "infrastructure", hubs: "infrastructure", defence: "defence", wonders: "wonders", trade: "trade" };

const TOGGLES = [
  { id: "roads", label: "Roads", icon: "t-road", def: true, title: "Motorways and state highways with their SH numbers, and the Cook Strait ferry (Natural Earth, as map art)", layers: ["roads", "shields"] },
  { id: "rail", label: "Rail", icon: "t-rail", def: true, title: "KiwiRail main and secondary lines, and the Cook Strait rail ferry (as map art)", layers: ["rail"] },
  { id: "hubs", label: "Ports & airports", icon: "d-harbor", def: true, title: "Ports of the World Port Index; airports with scheduled flights (international arrivals where Stats NZ publishes them)", layers: ["hubs"] },
  { id: "defence", label: "Defence", icon: "m-army", def: true, title: "NZ Defence Force: the main Army camps, Navy and Air Force bases, and Headquarters NZDF", layers: ["forts", "restricted", "plates"] },
  { id: "wonders", label: "Wonders", icon: "w-landmark", def: true, title: "National parks (shaded), the busiest Great Walks, the universities and hand-picked Heritage New Zealand landmarks", layers: ["wonders", "protected", "plates"] },
  { id: "trade", label: "Trade routes", icon: "t-trade", def: false, title: "The largest freight flows between regions, in tonnes a year (National Freight Demand Study 2017/18, ≈)", layers: ["trade"] },
];

export function install(app) {
  const model = createModel(app.w);
  const on = Object.fromEntries(TOGGLES.map((t) => [t.id, t.def]));
  const layers = makeLayers(model, on, { tips, app });
  for (const l of layers) app.registerStaticLayer(l);

  const have = {}; // data file → true once it arrived non-null
  for (const t of TOGGLES) {
    app.ui.addMapToggle({
      id: t.id, label: t.label, icon: t.icon, title: t.title, default: t.def,
      available: () => !!have[FILE_OF[t.id]],
      get: () => on[t.id],
      set: (v) => {
        on[t.id] = !!v;
        app.requestDraw();
      },
    });
  }

  const apply = (name, data) => {
    model.setData(name, data);
    have[name] = data != null;
    app.ui.refreshMapToggles?.();
    app.requestDraw();
  };
  for (const name of ["infrastructure", "defence", "wonders", "trade"]) {
    if (app.data[name] !== undefined) apply(name, app.data[name]);
    else app.loadData(name).then((d) => apply(name, d), (err) => console.warn(`map layers: ${name} failed to load`, err));
  }

  // For debugging and the gallery: the model and switches.
  app.mapArt = { model, on, layers };
}
