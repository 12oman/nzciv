// Checks web/js/hex.js against tests/fixtures/hex_cases.json, the golden cases pipeline/core/hexgrid.py is tested on
// (tests/test_hexgrid.py runs this through node when node is installed; it also runs on its own):
//     node tests/hex_fixture_check.mjs
// Prints "ok <n> cases" and exits 0, or prints each mismatch and exits 1.
import { readFileSync } from "node:fs";
import { makeGrid } from "../web/js/hex.js";

const data = JSON.parse(readFileSync(new URL("./fixtures/hex_cases.json", import.meta.url), "utf8"));
const fails = [];
let n = 0;

function check(part, where) {
  const g = makeGrid(part.grid);
  const pyNeighbours = (i) => {
    // hex.js has neighbour(i, d) per direction (-1 off the grid); hexgrid.py lists the ones on the grid, in order.
    const out = [];
    for (let d = 0; d < 6; d++) {
      const j = g.neighbour(i, d);
      if (j >= 0) out.push(j);
    }
    return out;
  };
  for (const c of part.cell_at) {
    n++;
    const got = g.cellAt(c.x, c.y);
    if (got !== c.cell) fails.push(`${where} cellAt(${c.x}, ${c.y}) [${c.kind}] = ${got}, want ${c.cell}`);
  }
  for (const c of part.center) {
    n++;
    const x = g.cx(c.cell), y = g.cy(c.cell);
    if (x !== c.x || y !== c.y) fails.push(`${where} centre of ${c.cell} = (${x}, ${y}), want (${c.x}, ${c.y})`);
  }
  for (const c of part.neighbours) {
    n++;
    const got = pyNeighbours(c.cell);
    if (JSON.stringify(got) !== JSON.stringify(c.neighbours)) fails.push(`${where} neighbours of ${c.cell} = ${got}, want ${c.neighbours}`);
  }
}

check(data, "small grid");
if (data.map) check(data.map, "map grid");
if (fails.length) {
  console.log(fails.slice(0, 20).join("\n") + (fails.length > 20 ? `\n… ${fails.length - 20} more` : ""));
  process.exit(1);
}
console.log(`ok ${n} cases`);
