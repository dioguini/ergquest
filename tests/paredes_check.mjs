// Testes de «nada atravessa paredes» (corre com Node; o test_paredes.py chama-o).
// Uso: node paredes_check.mjs <paredes.js> [área.json]  → JSON com os resultados
import fs from "fs";

const load = f => import("data:text/javascript;base64," + Buffer.from(fs.readFileSync(f, "utf8")).toString("base64"));
const {openCorridors, Solids, corridors, insideRings, CLEAR_M} = await load(process.argv[2]);
const Z = () => 0, road = {mode: "road", w: 6, pts: [[0, 0, 0], [100, 0, 0]]};
const box = (x0, y0, x1, y1, h = 12) => ({h, kind: 0, roof: 0, rings: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]});
const out = {};

// uma casa longe da rua sai igual
const far = box(10, 20, 20, 30);
out.farSame = openCorridors([far], [road], Z)[0] === far;
// uma casa que entra um metro no corredor é chegada para fora (sem passagem)
const graze = openCorridors([box(10, 2.2, 20, 12)], [road], Z)[0];
out.grazeMinY = Math.min(...graze.rings[0].map(p => p[1]));
out.grazePass = !!graze.pass;
// um edifício atravessado pela rua abre um arco, com teto e paredes dos lados
const over = openCorridors([box(40, -10, 60, 10)], [road], Z)[0];
out.pass = !!over.pass;
out.ceil = over.pass?.ceil;
out.clearM = CLEAR_M;
out.lifted = over.pass?.open[0].filter(v => v != null).length;
out.kept = over.pass?.open[0].filter(v => v == null).length;
out.jambs = over.pass?.jambs.length;
// um barracão baixo no meio da rua desaparece; um viaduto por cima não mexe em nada
out.shed = openCorridors([box(40, -3, 44, 3, 3)], [road], Z).length;
const bridge = {mode: "road", w: 6, pts: [[0, 0, 30], [100, 0, 30]]};
const under = box(40, -10, 60, 10);
out.bridgeSame = openCorridors([under], [bridge], Z)[0] === under;

// a câmara: não vê através de paredes, mas passa por baixo do arco
const S = new Solids([{rings: box(40, -10, 60, 10).rings, top: 13, ceil: CLEAR_M}, {rings: box(0, 5, 100, 15).rings, top: 13}], [road]);
out.wall = S.clear([20, 0, 1.6], [20, 8, 3]);
out.arch = S.clear([50, 0, 1.6], [42, 0, 3]);
out.above = S.clear([20, 0, 20], [20, 8, 20]);

// um troço comprido e inclinado: a cota que conta é a do sítio onde passa pelo edifício
const hill = {mode: "road", w: 6, pts: [[0, 0, -15], [100, 0, 1]]};
out.slope = !!openCorridors([box(85, -10, 95, 10)], [hill], Z)[0]?.pass;

// um pedaço real do mapa (se veio): depois de limpo, nenhuma rua tem parede à frente
if (process.argv[3]) {
  const a = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
  const C = corridors(a.roads);
  const Z = (x, y) => {                                     // o chão: a cota da rua mais perto
    let best = Infinity, z = a.z;
    for (const s of C.near(x - 30, y - 30, x + 30, y + 30)) {
      const d = Math.hypot(s.x1 - x, s.y1 - y); if (d < best) { best = d; z = s.z1; }
    }
    return z;
  };
  const res = openCorridors(a.blds, a.roads, Z);
  let before = 0, after = 0, total = 0;
  const walls = (list, x, y) => list.some(b => {
    if (!insideRings(x, y, b.rings)) return false;
    return !b.pass;                                        // numa passagem está-se debaixo do arco
  });
  const near = (list, x, y) => list.filter(b => Math.abs(b.rings[0][0][0] - x) < 150 && Math.abs(b.rings[0][0][1] - y) < 150);
  for (const s of C.segs) {
    const len = Math.hypot(s.x2 - s.x1, s.y2 - s.y1);
    if (Math.hypot(s.x1 - a.cx, s.y1 - a.cy) > a.r) continue;
    for (let d = 1; d < len; d += 3) {
      const x = s.x1 + (s.x2 - s.x1) * d / len, y = s.y1 + (s.y2 - s.y1) * d / len;
      total++;
      if (walls(near(a.blds, x, y), x, y)) before++;
      if (walls(near(res, x, y), x, y)) { after++; if (process.env.VERBOSE) console.error(JSON.stringify([x.toFixed(1), y.toFixed(1), near(res, x, y).filter(b => insideRings(x, y, b.rings)).map(b => [b.h, b.rings[0].length, Z(x, y)])])); }
    }
  }
  out.real = {points: total, before, after, buildings: a.blds.length, kept: res.length, passages: res.filter(b => b.pass).length};
}
console.log(JSON.stringify(out));
