// Testes do trânsito (corre com Node; o test_play.py chama-o): cenários fixos e uma simulação densa
// em ruas reais. Uso: node transito_sim.mjs <transito.js> <ruas.json>  → JSON com os resultados
import fs from "fs";

const src = fs.readFileSync(process.argv[2], "utf8");
const T = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const D = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const dt = 1 / 30, out = {};
const angDiff = (a, b) => Math.abs(((a - b) % 360 + 540) % 360 - 180);
const rect = (x, y, h, len, half) => { const r = h * Math.PI / 180; return {x, y, ux: Math.cos(r), uy: Math.sin(r), len, half}; };
function overlap(A, B) {                                         // dois retângulos rodados (eixos separadores)
  for (const P of [A, B]) for (const [ax, ay] of [[P.ux, P.uy], [-P.uy, P.ux]]) {
    const proj = Q => { const c = Q.x * ax + Q.y * ay, e = Math.abs(Q.ux * ax + Q.uy * ay) * Q.len / 2 + Math.abs(-Q.uy * ax + Q.ux * ay) * Q.half; return [c - e, c + e]; };
    const [a0, a1] = proj(A), [b0, b1] = proj(B); if (a1 < b0 || b1 < a0) return false;
  }
  return true;
}
const carRect = c => rect(c.x, c.y, c.h, T.CAR.len, T.CAR.half);
const athRect = a => rect(a.px, a.py, a.h, a.len, a.half);
// um atleta "do servidor": anda no eixo de uma rua reta
function straight(tr, id, kind, x0, y0, h, v, t) { const r = h * Math.PI / 180; return tr.athlete(id, kind, x0 + Math.cos(r) * v * t, y0 + Math.sin(r) * v * t, h, v); }
function placeCar(tr, ri, dir, s, v) {
  const R = tr.net.roads[ri], c = {id: tr.nextId++, r: ri, dir, s, v, lat: tr._base(R), route: [], prev: null, held: [], odo: 0, wait: 0, color: 0, x: 0, y: 0, z: 0, h: 0, pitch: 0, gone: false};
  tr.cars.push(c); tr._pose(c); return c;
}

// 1) rua larga de dois sentidos: o carro ultrapassa a bicicleta com 1,5 m (ou mais) de espaço
{
  const road = {id: 1, hw: "secondary", w: 9, mode: "road", one: 0, ok: true, dense: 0, pts: [[0, 0, 0], [600, 0, 0]]};
  const tr = new T.Traffic(1); tr.setRoads([road]); tr.setCount(1);
  const car = placeCar(tr, 0, 1, 20, 10);
  let minGap = 9, overlaps = 0, passed = false;
  for (let t = 0; t < 40; t += dt) {
    const a = straight(tr, 0, "bike", 50, 0, 0, 5, t);
    tr.step(dt, 300, 0);
    if (overlap(carRect(car), athRect(a))) overlaps++;
    const dx = a.px - car.x;
    if (Math.abs(dx) < (T.CAR.len + a.len) / 2) minGap = Math.min(minGap, Math.abs(a.py - car.y) - T.CAR.half - a.half);
    if (car.x - a.px > 10) passed = true;
  }
  out.pass = {minGap: +minGap.toFixed(2), overlaps, passed};
}
// 2) rua estreita (não cabe 1,5 m): o carro espera atrás, à velocidade da bicicleta
{
  const road = {id: 1, hw: "living_street", w: 4, mode: "road", one: 0, ok: true, dense: 0, pts: [[0, 0, 0], [400, 0, 0]]};
  const tr = new T.Traffic(1); tr.setRoads([road]); tr.setCount(1);
  const car = placeCar(tr, 0, 1, 10, 4);
  let overlaps = 0, alongside = 0, minBehind = 99;
  for (let t = 0; t < 30; t += dt) {
    const a = straight(tr, 0, "bike", 40, 0, 0, 3, t);
    tr.step(dt, 200, 0);
    if (overlap(carRect(car), athRect(a))) overlaps++;
    if (Math.abs(a.px - car.x) < (T.CAR.len + a.len) / 2 + 0.5) alongside++;
    minBehind = Math.min(minBehind, a.px - car.x);
  }
  out.narrow = {overlaps, alongside, minBehind: +minBehind.toFixed(2), carV: +car.v.toFixed(2)};
}
// 3) cruzamento: a bicicleta atravessa (ou vira à esquerda) e o carro, a chegar pela outra rua, para
{
  const roads = [
    {id: 1, hw: "residential", w: 6, mode: "road", one: 0, ok: true, dense: 0, pts: [[-200, 0, 0], [0, 0, 0]]},
    {id: 2, hw: "residential", w: 6, mode: "road", one: 0, ok: true, dense: 0, pts: [[0, 0, 0], [200, 0, 0]]},
    {id: 3, hw: "cycleway", w: 3, mode: "road", one: 0, ok: true, dense: 0, pts: [[0, -200, 0], [0, 0, 0]]},
    {id: 4, hw: "cycleway", w: 3, mode: "road", one: 0, ok: true, dense: 0, pts: [[0, 0, 0], [0, 200, 0]]},
  ];
  const tr = new T.Traffic(1); tr.setRoads(roads); tr.setCount(1);
  const car = placeCar(tr, 0, 1, 140, 8.3);                       // a 60 m do cruzamento, a 30 km/h
  let overlaps = 0, minD = 99, stopped = false, before = true;
  for (let t = 0; t < 20; t += dt) {
    const a = straight(tr, 0, "bike", 0, -50, 90, 7, t);         // chega ao cruzamento ao mesmo tempo
    tr.step(dt, 0, 0);
    if (overlap(carRect(car), athRect(a))) overlaps++;
    minD = Math.min(minD, Math.hypot(a.px - car.x, a.py - car.y));
    if (car.v < 0.3 && car.x < 0) stopped = true;
    if (a.py < 0 && car.x > -3) before = false;                   // o carro entrou antes de a bicicleta passar
  }
  out.junction = {overlaps, minD: +minD.toFixed(2), stopped, waitedFirst: before};
}
// 4) a cadência da animação: a dos aparelhos ou um ritmo normal
out.gait = {
  bikeReal: T.gait("bike", 92, 8).cpm, bikeCoast: T.gait("bike", 0, 8).cpm, bikeNone: T.gait("bike", null, 8).cpm,
  runReal: T.gait("run", 176, 3.5).cpm, runNone: T.gait("run", null, 3.5).cpm, walk: T.gait("run", null, 1.2).walk,
  rowReal: T.gait("row", 28, 4).cpm, rowNone: T.gait("row", null, 4, 200).cpm, still: T.gait("row", null, 0).cpm,
  sweep: [0, 0.175, 0.35, 0.675].map(f => +T.strokeSweep(f).toFixed(2)),
};
// 5) a simulação densa: 16 atletas e 30 carros nas ruas reais da Baixa durante 5 minutos
{
  const tr = new T.Traffic(3); tr.setRoads(D.roads); tr.setCount(30);
  const net = tr.net; let seed = 11; const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  const near = net.roads.filter(r => r.mode === "road" && r.L > 20 && Math.hypot(r.pts[0][0] - D.x, r.pts[0][1] - D.y) < 200);
  const ath = [];
  for (let i = 0; i < 16; i++) { const R = near[Math.floor(rnd() * near.length)]; ath.push({id: i, kind: i % 3 === 2 ? "run" : "bike", R, dir: R.one || 1, s: rnd() * R.L, v: i % 3 === 2 ? 3 : 4 + rnd() * 5, h: null}); }
  const adv = (a, ds) => {
    a.s += ds;
    while (a.s > a.R.L) {
      a.s -= a.R.L; const n = net.nodes.get(a.dir > 0 ? a.R.b : a.R.a);
      const o = n.out.filter(([ri, d]) => ri !== a.R.i && net.roads[ri].mode === "road" && (a.kind !== "bike" || !net.roads[ri].one || net.roads[ri].one === d));
      if (!o.length) { a.dir = -a.dir; continue; }
      const [ri, d] = o[Math.floor(rnd() * o.length)]; a.R = net.roads[ri]; a.dir = d;
    }
  };
  let frames = 0, carCar = 0, athCarFrames = 0, moving = 0, samples = 0;
  for (let t = 0; t < 300; t += dt) {
    for (const a of ath) {
      adv(a, a.v * dt);
      const u = a.dir > 0 ? a.s : a.R.L - a.s, p = net.at(a.R, u), q = net.at(a.R, u + a.dir);
      const h = Math.atan2(q[1] - p[1], q[0] - p[0]) * 180 / Math.PI;
      a.h = a.h == null ? h : a.h + (((h - a.h) % 360 + 540) % 360 - 180) * Math.min(1, dt * 4);   // como o jogo suaviza
      tr.athlete(a.id, a.kind, p[0], p[1], a.h, a.v);
    }
    tr.step(dt, D.x, D.y); frames++;
    const As = [...tr.agents.values()];
    let hit = false;
    for (const c of tr.cars) {
      samples++; if (c.v > 1) moving++;
      const C = carRect(c);
      if (t > 5 && As.some(a => overlap(C, athRect(a)))) hit = true;
      for (const o of tr.cars) if (o.id > c.id && overlap(C, carRect(o))) carCar++;
    }
    if (hit) athCarFrames++;
  }
  out.dense = {frames, cars: tr.cars.length, carCar, athCarFrames, moving: +(moving / samples).toFixed(3)};
}
console.log(JSON.stringify(out));
