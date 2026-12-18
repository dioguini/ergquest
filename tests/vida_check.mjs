// Testes da vida da cidade (corre com Node; o test_play.py chama-o): elétricos, ascensores, cacilheiros e gente a pé.
// Uso: node vida_check.mjs <vida.js> <transito.js> <vida.json> <sítios.json>  → JSON com os resultados
import fs from "fs";

const load = f => import("data:text/javascript;base64," + Buffer.from(fs.readFileSync(f, "utf8")).toString("base64"));
const {Vida, Line, VEH, sidewalk} = await load(process.argv[2]);
const {Traffic, Net} = await load(process.argv[3]);
const DATA = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));
const SITES = JSON.parse(fs.readFileSync(process.argv[5], "utf8"));
const out = {};
const dt = 0.05;
// os círculos de um corpo (para medir se dois se tocam)
const circ = o => { const n = Math.max(1, Math.ceil(o.len / (2 * o.half))), r = []; for (let i = 0; i < n; i++) { const t = n === 1 ? 0 : -o.len / 2 + o.half + (o.len - 2 * o.half) * i / (n - 1); r.push([o.x + o.ux * t, o.y + o.uy * t]); } return r; };
const touch = (a, b, m) => { for (const p of a.pts || circ(a)) for (const q of b.pts || circ(b)) if (Math.hypot(p[0] - q[0], p[1] - q[1]) < a.half + b.half - m) return true; return false; };
const carBody = c => ({x: c.x, y: c.y, ux: c.ux, uy: c.uy, len: 4.3, half: 0.87});
const walkBody = w => ({x: w.x, y: w.y, ux: 1, uy: 0, len: 0.5, half: 0.3});

// 1) a cidade inteira, 15 minutos, sem ninguém: tudo anda, para nas paragens, os ascensores vão e vêm
{
  const V = new Vida(DATA, 3), start = new Map(V.vehicles.map(v => [v.id, v.s]));
  let nan = 0, tt = 0, dwells = 0, ends = 0, horns = 0;
  const travelled = new Map(V.vehicles.map(v => [v.id, 0]));
  const cableEnds = V.cables.map(() => new Set());
  for (let i = 0; i < 900 / dt; i++) {
    const before = new Map(V.vehicles.map(v => [v.id, [v.s, v.wait]]));
    V.step(dt, {});
    horns += V.events.filter(e => e.kind === "apito").length;
    for (const v of V.vehicles) {
      if (!Number.isFinite(v.x + v.y + v.z + v.h)) nan++;
      const [s0, w0] = before.get(v.id);
      travelled.set(v.id, travelled.get(v.id) + Math.abs(v.s - s0 > v.line.L / 2 ? v.s - s0 - v.line.L : v.s - s0 < -v.line.L / 2 ? v.s - s0 + v.line.L : v.s - s0));
      if (w0 <= 0 && v.wait > 0) { dwells++; if (v.atEnd) ends++; }
    }
    V.cables.forEach((c, k) => { if (c.u < 0.5) cableEnds[k].add(0); if (c.u > c.line.L - 0.5) cableEnds[k].add(1); });
    if (i % 10 === 0) for (const a of V.vehicles) for (const b of V.vehicles)
      if (a.id < b.id && a.water === b.water && !(a.cable && a.cable === b.cable) && a.ux * b.ux + a.uy * b.uy > 0.3 && Math.hypot(a.x - b.x, a.y - b.y) < (a.len + b.len) / 2 + 2 && touch(a, b, 0.05)) tt++;
  }
  const byKind = {};
  for (const v of V.vehicles) (byKind[v.kind] ||= []).push(travelled.get(v.id));
  out.solo = {nan, tt, dwells, ends, horns, lines: V.lines.length, vehicles: V.vehicles.length,
    minTravel: Object.fromEntries(Object.entries(byKind).map(([k, a]) => [k, Math.round(Math.min(...a))])),
    cablesBothEnds: cableEnds.filter(s => s.size === 2).length, cables: V.cables.length,
    maxSpeed: Object.fromEntries(Object.keys(VEH).map(k => [k, VEH[k].vmax]))};
}

// 2) um elétrico numa reta e um atleta parado nos carris: o elétrico para antes, sem lhe tocar; e o sino toca
{
  const pts = []; for (let x = 0; x <= 400; x += 4) pts.push([x, 0, 0]);
  const V = new Vida({lines: [{id: "T", name: "T", kind: "remodelado", loop: false, cars: 1, pts, stops: [0, 400]}]}, 1);
  const tram = V.vehicles[0]; tram.s = 20; tram.dir = 1; tram.skip = 0; tram.v = 7; V._pose(tram);
  const ath = {kind: "run", x: 160, y: -1.45, px: 160, py: -1.45, h: 90, v: 0, len: 0.6, half: 0.3};      // em cima da via
  let minGap = 1e9, bells = 0;
  for (let i = 0; i < 60 / dt; i++) {
    V.step(dt, {agents: [ath], fx: 160, fy: 0});
    bells += V.events.filter(e => e.kind === "sino").length;
    minGap = Math.min(minGap, Math.min(...tram.pts.map(p => Math.hypot(p[0] - ath.px, p[1] - ath.py))) - tram.half - ath.half);
  }
  const stoppedAt = tram.s;
  // o atleta sai da via: o elétrico segue
  ath.px = ath.x = 160; ath.py = ath.y = 6;
  for (let i = 0; i < 30 / dt; i++) V.step(dt, {agents: [ath], fx: 160, fy: 0});
  out.stop = {minGap: +minGap.toFixed(2), stoppedAt: Math.round(stoppedAt), after: Math.round(tram.s), bells};
}

// 3) um cacilheiro e um remador parado à frente: abranda e para longe dele
{
  const pts = []; for (let x = 0; x <= 2000; x += 20) pts.push([x, 0, 0]);
  const V = new Vida({lines: [{id: "F", name: "F", kind: "cacilheiro", loop: false, cars: 1, pts, stops: [0, 2000]}]}, 1);
  const f = V.vehicles[0]; f.s = 100; f.dir = 1; f.skip = 0; f.v = 6; V._pose(f);
  const off = -VEH.cacilheiro.track;
  const rower = {kind: "row", px: 700, py: off, x: 700, y: off, h: 90, v: 0, len: 5.4, half: 2.8};
  let minGap = 1e9;
  for (let i = 0; i < 240 / dt; i++) {
    V.step(dt, {agents: [rower]});
    minGap = Math.min(minGap, Math.hypot(f.x - rower.px, f.y - rower.py) - f.len / 2);
  }
  out.ferry = {minGap: Math.round(minGap), v: +f.v.toFixed(2)};
}

// 4) um ascensor: os dois carros em sentidos opostos; se um tem alguém à frente, param os dois
{
  const pts = []; for (let x = 0; x <= 240; x += 2) pts.push([x, 0, x * 0.2]);
  const V = new Vida({lines: [{id: "A", name: "A", kind: "ascensor", loop: false, cars: 2, pts, stops: [0, 240]}]}, 1);
  const cab = V.cables[0]; cab.u = 60; cab.dir = 1; cab.wait = 0; V._cable(cab);
  const [a, b] = cab.cars;
  const opposite = a.dir === -b.dir && Math.abs(a.s + b.s - 240) < 1e-6;
  for (let i = 0; i < 10 / dt; i++) V.step(dt, {});
  const moving = cab.v > 1;
  // alguém parado à frente do carro que desce (b, que vai para s = 0)
  const p = b.line.pose(b.s - 14, -1);
  const ath = {kind: "run", px: p.x, py: p.y, x: p.x, y: p.y, h: 0, v: 0, len: 0.6, half: 0.3};
  for (let i = 0; i < 20 / dt; i++) V.step(dt, {agents: [ath]});
  out.cable = {opposite, moving, held: cab.v < 0.05, gap: +(Math.hypot(b.x - ath.px, b.y - ath.py) - b.len / 2).toFixed(2), sameSpeed: a.v === b.v};
}

// 5) as ruas estreitas com carris ficam só para o elétrico (os carros não entram); as largas continuam com carros
{
  const rails = [{pts: Array.from({length: 51}, (_, i) => [i * 4, 0, 0]), off: [1.45, -1.45]}];      // os carris vêm de 4 em 4 m
  const roads = [{id: 1, hw: "tertiary", w: 7, mode: "road", ok: true, dense: 20, pts: [[0, 0, 0], [200, 0, 0]]},
                 {id: 2, hw: "primary", w: 12, mode: "road", ok: true, dense: 20, pts: [[0, 0.5, 0], [200, 0.5, 0]]}];
  const N = new Net(roads, rails);
  out.rails = {narrow: [N.roads[0].rail, N.roads[0].car], wide: [N.roads[1].rail, N.roads[1].car]};
}

// 6) a gente a pé: anda nos passeios do seu lado direito e atravessa nas passadeiras quando não vem ninguém
{
  const road = {id: 1, hw: "secondary", w: 8, mode: "road", ok: true, dense: 30, pts: [[0, 0, 0], [120, 0, 0]]};
  const N = new Net([road]), R = N.roads[0];
  const V = new Vida({lines: []}, 2);
  V.net = null; V.setCount(0); V.step(dt, {net: N, fx: 60, fy: 0});
  const w = {id: "p1", R, u: 20, dir: 1, side: 1, v0: 1.3, v: 0, state: "walk", wait: 0, inRoad: false, seed: 1, ph: 0, x: 0, y: 0, z: 0, h: 0, cross: null, plan: false};
  V._place(w); V.walkers.push(w); V.setCount(1);
  const side0 = Math.sign(-w.y);                                         // +1: à direita de quem vai para este
  const onWalk = Math.abs(w.y) > R.w / 2;
  // atravessa já, com um carro a chegar: tem de esperar até o carro passar
  w.state = "wait"; w.wait = 0; const a = V._at(R, 60, V._lat(R, 1, 1)), b = V._at(R, 60, V._lat(R, -1, 1));
  w.u = 60; V._place(w); w.cross = {a, b, len: Math.hypot(b[0] - a[0], b[1] - a[1]), then: {side: -1, u: 60}, junction: false};
  const car = {x: 20, y: -2, ux: 1, uy: 0, v: 10, h: 0};
  let waited = 0, crossedWhileNear = 0, done = false;
  for (let i = 0; i < 20 / dt; i++) {
    car.x += car.v * dt;
    V.step(dt, {net: N, cars: [car], fx: 60, fy: 0});
    if (w.state === "wait") waited += dt;
    if (w.inRoad && Math.abs(car.x - 60) < 4) crossedWhileNear++;
    if (w.side === -1 && w.state === "walk") { done = true; break; }
  }
  out.walk = {onSidewalk: onWalk, rightSide: side0 === 1, waited: +waited.toFixed(1), crossedWhileNear, done, sidewalk: sidewalk(R)};
}

// 7) sítios reais (Baixa e Santos), 5 minutos cada: um atleta pela linha, carros, elétricos e gente a pé
out.sites = [];
for (const S of SITES) {
  const V = new Vida(DATA, 5), T = new Traffic(3);
  T.rails = V.rails(); T.setRoads(S.roads); T.setCount(24); V.setCount(28);
  const L = V.lines.find(l => l.id === S.line);
  let s = 0, best = 1e9;
  for (let u = 0; u < L.L; u += 5) { const p = L._p(u), d = Math.hypot(p[0] - S.x, p[1] - S.y); if (d < best) { best = d; s = u; } }
  const s0 = s; let dir = 1;
  const bad = {tc: 0, ta: 0, cw: 0, tw: 0, aw: 0, nan: 0};
  let frames = 0, crossing = 0, maxWalkers = 0, maxCars = 0;
  for (let i = 0; i < 300 / dt; i++) {
    s += 6 * dt * dir; if (s > Math.min(L.L - 5, s0 + 300) || s < Math.max(5, s0 - 300)) dir = -dir;
    const p = L._p(s), q = L._p(s + dir), h = Math.atan2(q[1] - p[1], q[0] - p[0]) * 180 / Math.PI;
    T.athlete(0, "bike", p[0], p[1], h, 6);
    V.step(dt, {agents: [...T.agents.values()], cars: T.cars, net: T.net, fx: p[0], fy: p[1]});
    T.vehicles = V.vehicles; T.walkers = V.walkers;
    T.step(dt, p[0], p[1]);
    frames++;
    const a = T.agents.get(0), A = {x: a.px, y: a.py, ux: a.ux, uy: a.uy, len: a.len, half: a.half};
    maxWalkers = Math.max(maxWalkers, V.walkers.length); maxCars = Math.max(maxCars, T.cars.length);
    let f = {tc: 0, ta: 0, cw: 0, tw: 0, aw: 0};
    for (const v of V.vehicles) {
      if (v.water || Math.hypot(v.x - p[0], v.y - p[1]) > 250) continue;
      if (!Number.isFinite(v.x + v.y + v.z)) bad.nan++;
      for (const c of T.cars) if (touch(v, carBody(c), 0.15)) f.tc = 1;
      if (touch(v, A, 0.1)) f.ta = 1;
      for (const w of V.walkers) if (w.inRoad && touch(v, walkBody(w), 0.1)) f.tw = 1;
    }
    for (const w of V.walkers) {
      if (!Number.isFinite(w.x + w.y + w.z)) bad.nan++;
      if (w.state === "cross") crossing++;
      if (!w.inRoad) continue;
      for (const c of T.cars) if (touch(carBody(c), walkBody(w), 0.1)) f.cw = 1;
      if (touch(A, walkBody(w), 0.1)) f.aw = 1;
    }
    for (const k in f) bad[k] += f[k];
  }
  out.sites.push({name: S.name, frames, bad, crossing, maxWalkers, maxCars});
}
console.log(JSON.stringify(out));
