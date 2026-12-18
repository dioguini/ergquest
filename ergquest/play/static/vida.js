// A vida da cidade: os elétricos nas linhas reais, os ascensores, o Metro Sul do Tejo, os cacilheiros no Tejo e as
// pessoas a pé nos passeios.
//
// - Os elétricos andam nos carris (cada sentido do seu lado do eixo da via), param nas paragens e esperam no fim
//   da linha. Cedem sempre: a quem vai à frente no mesmo carril, a quem atravessa e, claro, aos atletas.
// - Os ascensores (Glória, Bica, Lavra, Graça) são dois carros presos ao mesmo cabo: um sobe enquanto o outro desce,
//   e se um tem de parar o outro para também.
// - Os cacilheiros cruzam o rio nas carreiras reais e abrandam (ou param) para não passar perto dos remadores.
// - As pessoas andam pelos passeios, cada uma do seu lado direito; atravessam nas passadeiras (e nos cruzamentos) só
//   quando não vem ninguém, e enquanto atravessam os carros e os elétricos param.
//
// Não usa three.js (testa-se em Node). O trânsito (transito.js) recebe daqui `vehicles` e `walkers` para os carros
// e os atletas se desviarem deles; o jogo desenha o que `vehicles` e `walkers` devolvem.

export const VEH = {
  remodelado: {len: 8.4, half: 1.15, vmax: 7, acc: 0.8, dec: 1.2, dwell: [9, 16], end: 45, track: 1.45},
  articulado: {len: 24, half: 1.2, vmax: 8, acc: 0.8, dec: 1.2, dwell: [12, 20], end: 50, track: 1.5},
  mst: {len: 32, half: 1.32, vmax: 11, acc: 0.9, dec: 1.2, dwell: [14, 22], end: 60, track: 1.65},
  ascensor: {len: 8.5, half: 1.05, vmax: 2.6, acc: 0.4, dec: 0.6, dwell: [0, 0], end: 35, track: 1.25},
  cacilheiro: {len: 40, half: 5, vmax: 6.5, acc: 0.12, dec: 0.25, dwell: [0, 0], end: 75, track: 22},
};
// quantas pessoas a pé à volta, por qualidade
export const PEOPLE_N = {muito_baixa: 0, baixa: 12, media: 28, alta: 48};
const SIDEWALK_NOT = new Set(["motorway", "trunk", "serra", "ligação", "cycleway", "pedestrian", "living_street", "service"]);
const MARKED = new Set(["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "ligação"]);
const STREET = new Set(["pedestrian", "living_street"]);          // ruas só de peões (andam junto às fachadas)
const D2R = Math.PI / 180;
const SECTIONS = {articulado: 3, mst: 5};
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// os passeios (os mesmos que o desenho põe): a largura de cada lado, ou 0
export function sidewalk(R) { return R.mode === "road" && R.w > 0 && R.dense >= 12 && !SIDEWALK_NOT.has(R.hw) ? (R.dense >= 30 ? 3 : 2.2) : 0; }
export function walkable(R) { return R.mode === "road" && R.w > 0 && R.L > 8 && (sidewalk(R) > 0 || (STREET.has(R.hw) && R.dense >= 6 && !R.rail)); }
// a passadeira junto ao fim de uma rua (a mesma que o desenho pinta): distância ao fim, ou null
export function crosswalk(R, endW) {
  if (!(R.dense >= 12 && R.w >= 5 && MARKED.has(R.hw)) || !endW) return null;
  return endW / 2 + 0.4 + 2.7;
}
// um elétrico a fazer de pontos: círculos ao longo do comprimento (para o carril e os carros verem a forma toda)
function circles(o) {
  const out = [], n = Math.max(1, Math.ceil((o.len - 2 * o.half) / Math.min(2, 2 * o.half)) + 1);
  for (let i = 0; i < n; i++) {
    const t = n === 1 ? 0 : -o.len / 2 + o.half + (o.len - 2 * o.half) * i / (n - 1);
    out.push([o.x + o.ux * t, o.y + o.uy * t]);
  }
  return out;
}

// ------------------------------------------------------------------ uma linha (polilinha com altitude)
export class Line {
  constructor(d) {
    Object.assign(this, {id: d.id, name: d.name, kind: d.kind, loop: !!d.loop, cars: d.cars || 1});
    this.pts = d.pts; this.cum = [0];
    for (let k = 1; k < this.pts.length; k++) this.cum.push(this.cum[k - 1] + Math.hypot(this.pts[k][0] - this.pts[k - 1][0], this.pts[k][1] - this.pts[k - 1][1]));
    this.L = this.cum[this.cum.length - 1];
    this.stops = [...(d.stops || [])].sort((a, b) => a - b).filter(st => !d.loop || st < this.L - 3);   // numa volta, o fim é o início
    this.water = d.kind === "cacilheiro";
    this.track = VEH[d.kind]?.track ?? 1.4;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const [x, y] of this.pts) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    this.box = [x0, y0, x1, y1];
  }
  wrap(s) { return this.loop ? ((s % this.L) + this.L) % this.L : clamp(s, 0, this.L); }
  _p(s) {
    const c = this.cum, n = c.length; s = this.wrap(s);
    let lo = 0, hi = n - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (c[m] <= s) lo = m; else hi = m; }
    const p = this.pts[lo], q = this.pts[hi], t = (s - c[lo]) / ((c[hi] - c[lo]) || 1);
    return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + (q[2] - p[2]) * t];
  }
  // a posição de um veículo a `s` metros do início, no sentido `dir`, do seu lado da via
  pose(s, dir) {
    const p = this._p(s), a = this._p(s - 2.5 * dir), b = this._p(s + 2.5 * dir);
    let hx = b[0] - a[0], hy = b[1] - a[1]; const hl = Math.hypot(hx, hy);
    if (hl < 1e-6) { const q = this._p(s + dir * 0.5); hx = q[0] - p[0]; hy = q[1] - p[1]; }
    const h = Math.atan2(hy, hx), ux = Math.cos(h), uy = Math.sin(h), off = this.track;
    return {x: p[0] + uy * off, y: p[1] - ux * off, z: p[2], h: h / D2R, ux, uy,
            pitch: Math.atan2(b[2] - a[2], hl || 1)};
  }
  // perto de (x, y)?
  near(x, y, r) { const [x0, y0, x1, y1] = this.box; return x > x0 - r && x < x1 + r && y > y0 - r && y < y1 + r; }
}

// ------------------------------------------------------------------ a vida
export class Vida {
  constructor(data, seed = 11) {
    let s = seed >>> 0; this.rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
    this.lines = (data?.lines || []).map(d => new Line(d)).filter(l => l.L > 5);
    this.vehicles = []; this.cables = []; this.walkers = []; this.nextId = 1; this.net = null; this.want = 0;
    this.events = [];                                                // sons: sinos e apitos
    for (const L of this.lines) {
      const C = VEH[L.kind]; if (!C) continue;
      if (L.kind === "ascensor") {                                   // os dois carros no mesmo cabo
        const cab = {line: L, u: L.L * (0.15 + this.rnd() * 0.7), dir: this.rnd() < 0.5 ? 1 : -1, v: 0, wait: 0, cars: []};
        for (const k of [0, 1]) cab.cars.push(this._vehicle(L, 0, 1, cab, k));
        this.cables.push(cab); this._cable(cab);
        continue;
      }
      for (let i = 0; i < L.cars; i++) {
        const p = (L.loop ? L.L : 2 * L.L) * (i + 0.3 * this.rnd()) / L.cars;
        const V = L.loop || p < L.L ? this._vehicle(L, p, 1) : this._vehicle(L, 2 * L.L - p, -1);
        const st = this._stopAhead(V); if (st && st.d < 1) V.skip = st.s;     // começa encostado a uma paragem: segue
      }
    }
  }
  _vehicle(L, s, dir, cable = null, k = 0) {
    const C = VEH[L.kind];
    const V = {id: "v" + this.nextId++, line: L, kind: L.kind, s, dir, v: 0, vT: 0, wait: 0, skip: null, cable, k,
               len: C.len, half: C.half, water: L.water, x: 0, y: 0, z: 0, h: 0, ux: 1, uy: 0, pitch: 0, bell: 0};
    this._pose(V); this.vehicles.push(V);
    return V;
  }
  // a posição: o centro e, para os compridos, cada secção (o articulado tem três, o metro cinco) a seguir a via
  // nas curvas; `pts` são os círculos do corpo ao longo da via (os outros desviam-se da forma toda)
  _pose(V) {
    const L = V.line;
    Object.assign(V, L.pose(V.s, V.dir)); V.nx = V.uy; V.ny = -V.ux;
    const n = SECTIONS[V.kind] || 1, sl = V.len / n;
    V.secs = n === 1 ? [{x: V.x, y: V.y, z: V.z, h: V.h, pitch: V.pitch, len: V.len}]
      : Array.from({length: n}, (_, i) => ({...L.pose(V.s + V.dir * (V.len / 2 - sl * (i + 0.5)), V.dir), len: sl}));
    V.pts = [];
    if (V.water || n === 1) V.pts = circles(V).map(p => [p[0], p[1]]);
    else for (let d = -V.len / 2 + V.half; d <= V.len / 2 - V.half + 0.01; d += 1.8) { const p = L.pose(V.s + V.dir * d, V.dir); V.pts.push([p.x, p.y]); }
  }
  _cable(cab) {
    const [a, b] = cab.cars;
    a.s = cab.u; a.dir = cab.dir; b.s = cab.line.L - cab.u; b.dir = -cab.dir;
    this._pose(a); this._pose(b);
  }
  // as linhas para desenhar os carris e para o trânsito saber que ruas os têm: [{pts, off: [desvios], kind}]
  rails() {
    return this.lines.filter(L => !L.water).map(L => ({id: L.id, kind: L.kind, pts: L.pts,
      off: L.loop ? [L.track] : [L.track, -L.track], wire: L.kind !== "ascensor"}));
  }
  setCount(n) { this.want = n; }

  // ------------------------------------------------ a cada fotograma
  // ctx = {agents: [atletas do trânsito], cars: [carros], net: a rede de ruas, fx, fy (o jogador)}
  step(dt, ctx = {}) {
    if (!(dt > 0)) return;
    this.events = [];
    const agents = ctx.agents || [], cars = ctx.cars || [], fx = ctx.fx ?? 0, fy = ctx.fy ?? 0;
    // os obstáculos (em círculos) de cada meio: em terra e na água
    const land = [], water = [];
    for (const a of agents) {
      const o = {ref: a, x: a.px ?? a.x, y: a.py ?? a.y, ux: Math.cos(a.h * D2R), uy: Math.sin(a.h * D2R), v: a.v, len: a.len, half: a.half, athlete: true};
      o.pts = circles(o); (a.kind === "row" ? water : land).push(o);
    }
    for (const c of cars) { const o = {ref: c, x: c.x, y: c.y, ux: c.ux ?? 1, uy: c.uy ?? 0, v: c.v, len: 4.3, half: 0.87, car: true}; o.pts = circles(o); land.push(o); }
    for (const w of this.walkers) if (w.inRoad) { const o = {ref: w, x: w.x, y: w.y, ux: Math.cos(w.h * D2R), uy: Math.sin(w.h * D2R), v: w.v, len: 0.5, half: 0.3}; o.pts = [[o.x, o.y]]; land.push(o); }
    for (const V of this.vehicles) { const o = {ref: V, x: V.x, y: V.y, ux: V.ux, uy: V.uy, v: V.v, len: V.len, half: V.half, veh: true, pts: V.pts}; (V.water ? water : land).push(o); }
    // os veículos: o limite de velocidade de cada um (paragens, curvas, quem está à frente) e depois anda
    for (const V of this.vehicles) if (!V.cable) V.vT = this._limit(V, V.water ? water : land, fx, fy);
    for (const cab of this.cables) {
      const vT = Math.min(...cab.cars.map(V => this._limit(V, land, fx, fy)));
      for (const V of cab.cars) V.vT = vT;
    }
    for (const V of this.vehicles) if (!V.cable) this._move(V, dt, V.water ? water : land);
    for (const cab of this.cables) this._moveCable(cab, dt);
    if (ctx.net) this._people(dt, ctx, fx, fy);
  }

  // a paragem seguinte no sentido em que vai: {s, d (metros até lá), end (é o fim da linha?)}
  _stopAhead(V) {
    const L = V.line, S = L.stops;
    if (V.dir > 0) {
      for (const st of S) if (st > V.s + 0.3 && st !== V.skip) return {s: st, d: st - V.s, end: !L.loop && st >= L.L - 1};
      if (L.loop && S.length) return {s: S[0], d: L.L - V.s + S[0], end: false};
      return L.loop ? null : {s: L.L, d: L.L - V.s, end: true};
    }
    for (let i = S.length - 1; i >= 0; i--) if (S[i] < V.s - 0.3 && S[i] !== V.skip) return {s: S[i], d: V.s - S[i], end: S[i] <= 1};
    return {s: 0, d: V.s, end: true};
  }
  _limit(V, obs, fx, fy) {
    const C = VEH[V.kind], L = V.line;
    if (V.wait > 0) return 0;
    let vT = C.vmax;
    const stop = d => d <= 0 ? 0 : Math.sqrt(2 * C.dec * d) * 0.95;
    const follow = (gap, vl) => gap <= 0 ? 0 : Math.min(Math.sqrt(vl * vl + 2 * C.dec * gap), vl + 0.5 * gap);
    // as paragens (e o fim da linha)
    if (!V.cable) { const st = this._stopAhead(V); if (st) vT = Math.min(vT, stop(st.d - 0.2) + (st.d < 0.6 ? 0 : 0.15)); }
    else { const end = V.dir > 0 ? L.L - V.s : V.s; vT = Math.min(vT, stop(end - 0.1) + 0.1); }
    // as curvas: devagar quando a via vira muito à frente
    if (!V.water) for (const d of [8, 16]) {
      const a = L.pose(V.s + V.dir * d, V.dir), t = Math.abs(((a.h - V.h) % 360 + 540) % 360 - 180);
      if (t > 25) vT = Math.min(vT, follow(d - 6, t > 60 ? 2.5 : 4));
    }
    // quem está no caminho (o carril à frente, da frente do veículo até onde precisa para parar)
    const look = V.v * V.v / (2 * C.dec) + (V.water ? 60 : 14), step = V.water ? 4 : 1.5, path = [];
    for (let d = V.len / 2 - 0.5; d <= V.len / 2 + look; d += step) {
      const p = L.pose(V.s + V.dir * d, V.dir); p.d = d; path.push(p);
      if (!L.loop && (V.dir > 0 ? V.s + d > L.L : V.s - d < 0)) break;
    }
    const reach = V.len / 2 + look + 25;
    for (const o of obs) {
      if (o.ref === V || (V.cable && o.ref.cable === V.cable)) continue;
      const dx = o.x - V.x, dy = o.y - V.y; if (dx * dx + dy * dy > (reach + o.len) ** 2) continue;
      const cosd = o.ux * V.ux + o.uy * V.uy;
      if (o.veh && cosd < -0.3) continue;                              // de frente: vem na outra via
      if (o.veh && (o.x - V.x) * V.ux + (o.y - V.y) * V.uy < 0) continue;   // atrás (ao lado, numa via que junta)
      const w = V.half + o.half + (o.athlete ? (V.water ? 4 : 0.7) : o.car ? 0.35 : 0.4);
      // um atleta mesmo ao lado (a passar entre dois elétricos, ou a ultrapassar): fica parado até ele passar
      if (o.athlete) {
        let beside = false;
        const r = V.half + o.half + (V.water ? 3 : 0.45);
        for (const [cx, cy] of o.pts) for (const [px, py] of V.pts) if ((cx - px) ** 2 + (cy - py) ** 2 < r * r) beside = true;
        if (beside) { vT = 0; continue; }
      }
      let hit = Infinity;
      for (const t of o.v < 0.3 || o.veh ? [0] : o.athlete ? [0, 0.8, 1.6, 2.4, 3.2, 4] : [0, 1.2, 2.4]) {   // onde vai estar daqui a pouco
        for (const [cx0, cy0] of o.pts) {
          const cx = cx0 + o.ux * o.v * t, cy = cy0 + o.uy * o.v * t;
          for (const p of path) if (p.d < hit && (p.x - cx) ** 2 + (p.y - cy) ** 2 < w * w) { hit = p.d; break; }
        }
      }
      if (hit === Infinity) continue;
      const gap = hit - V.len / 2 - (V.water ? 10 : 1.2);
      const vl = o.v * cosd;
      vT = Math.min(vT, cosd > 0.7 && o.v > 0.3 ? follow(gap, vl) : stop(gap));
      // o sino (ou o apito): alguém no carril à frente, perto de quem joga
      if (o.athlete && gap < 20 && V.bell <= 0 && Math.hypot(V.x - fx, V.y - fy) < 60) {
        this.events.push({kind: V.water ? "apito" : "sino", x: V.x, y: V.y, id: V.id}); V.bell = V.water ? 25 : 9;
      }
    }
    return Math.max(0, vT);
  }
  _move(V, dt, obs = []) {
    const C = VEH[V.kind], L = V.line;
    V.bell -= dt;
    if (V.wait > 0) {                                                  // parado na paragem (ou no fim da linha)
      V.wait -= dt; V.v = 0;
      if (V.wait <= 0) {
        V.wait = 0;
        if (V.atEnd) {
          // no fim da linha passa para a outra via: só quando lá não está ninguém (outra linha pode usar a mesma via)
          if (!this._clearAt(V, -V.dir, obs)) { V.wait = 0.5; return; }
          V.atEnd = false; V.dir = -V.dir; V.skip = V.dir > 0 ? 0 : L.L;
          if (V.water && Math.hypot(V.x - (this._fx ?? 0), V.y - (this._fy ?? 0)) < 900) this.events.push({kind: "apito", x: V.x, y: V.y, id: V.id});
        }
      }
      return;
    }
    // (a travar a sério: 3 m/s²)
    if (V.vT < V.v) V.v = Math.max(V.vT, V.v - (V.vT < V.v * 0.5 ? 3 : C.dec * 1.6) * dt); else V.v = Math.min(V.vT, V.v + C.acc * dt);
    V.s += V.v * dt * V.dir;
    if (L.loop) { if (V.s >= L.L) { V.s -= L.L; if (V.skip != null && V.skip > L.L - 1) V.skip = null; } }
    else V.s = clamp(V.s, 0, L.L);
    // chegou à paragem: fica lá uns segundos
    const st = this._stopAhead(V);
    if (st && st.d < 0.6 && V.v < 0.5) {
      V.v = 0; V.skip = st.s;
      if (st.end) { V.wait = C.end * (0.8 + this.rnd() * 0.4); V.atEnd = true; }
      else V.wait = C.dwell[0] + this.rnd() * (C.dwell[1] - C.dwell[0]);
    }
    this._pose(V);
  }
  _clearAt(V, dir, obs) {
    const p = V.line.pose(V.s, dir), me = circles({x: p.x, y: p.y, ux: p.ux, uy: p.uy, len: V.len, half: V.half});
    for (const o of obs) {
      if (o.ref === V || Math.hypot(o.x - p.x, o.y - p.y) > (V.len + o.len) / 2 + 6) continue;
      for (const a of me) for (const b of o.pts) if (Math.hypot(a[0] - b[0], a[1] - b[1]) < V.half + o.half + 0.6) return false;
    }
    return true;
  }
  _moveCable(cab, dt) {
    const C = VEH.ascensor, L = cab.line, [a] = cab.cars;
    if (cab.wait > 0) { cab.wait -= dt; cab.v = 0; if (cab.wait <= 0) cab.dir = -cab.dir; for (const V of cab.cars) V.v = 0; return; }
    const vT = a.vT;
    if (vT < cab.v) cab.v = Math.max(vT, cab.v - (vT < 0.05 ? 2 : C.dec * 1.6) * dt); else cab.v = Math.min(vT, cab.v + C.acc * dt);
    cab.u = clamp(cab.u + cab.v * dt * cab.dir, 0, L.L);
    if ((cab.dir > 0 ? L.L - cab.u : cab.u) < 0.15 && cab.v < 0.3) { cab.v = 0; cab.wait = C.end * (0.8 + this.rnd() * 0.4); }
    for (const V of cab.cars) V.v = cab.v;
    this._cable(cab);
  }

  // ------------------------------------------------ as pessoas a pé
  _people(dt, ctx, fx, fy) {
    const net = ctx.net;
    if (net !== this.net) {                                            // um pedaço novo: segue quem está numa rua que continua
      const byId = new Map(net.roads.map(R => [R.id, R]));
      this.walkers = this.walkers.filter(w => { const R = byId.get(w.R.id); if (!R) return false; w.R = R; return true; });
      this.net = net; this._walk = net.roads.filter(walkable);
      this._nodeW = new Map();
      for (const n of net.nodes.values()) this._nodeW.set(n.key, Math.max(...n.out.map(([ri]) => net.roads[ri].w || 0)));
    }
    this._fx = fx; this._fy = fy;
    const movers = [];                                                 // quem pode passar por uma passadeira
    for (const a of ctx.agents || []) if (a.kind !== "row") movers.push({x: a.px ?? a.x, y: a.py ?? a.y, ux: Math.cos(a.h * D2R), uy: Math.sin(a.h * D2R), v: a.v, half: a.half + 1.2});
    for (const c of ctx.cars || []) movers.push({x: c.x, y: c.y, ux: c.ux ?? 1, uy: c.uy ?? 0, v: c.v, half: 2.6});
    for (const V of this.vehicles) if (!V.water && Math.hypot(V.x - fx, V.y - fy) < 300) movers.push({x: V.x, y: V.y, ux: V.ux, uy: V.uy, v: V.v, half: V.len / 2 + 1});
    // o que não se pode atravessar (quem anda a pé nunca vai contra um carro, um elétrico ou um atleta)
    const solid = this._solid = [];
    for (const a of ctx.agents || []) if (a.kind !== "row") for (const p of circles({x: a.px ?? a.x, y: a.py ?? a.y, ux: Math.cos(a.h * D2R), uy: Math.sin(a.h * D2R), len: a.len, half: a.half})) solid.push([p[0], p[1], a.half]);
    for (const c of ctx.cars || []) for (const p of circles({x: c.x, y: c.y, ux: c.ux ?? 1, uy: c.uy ?? 0, len: 4.3, half: 0.87})) solid.push([p[0], p[1], 0.87]);
    for (const V of this.vehicles) if (!V.water && Math.hypot(V.x - fx, V.y - fy) < 260) for (const p of V.pts) solid.push([p[0], p[1], V.half]);
    this.walkers = this.walkers.filter(w => !w.gone && Math.hypot(w.x - fx, w.y - fy) < 230);
    if (this.walkers.length > this.want) {
      this.walkers.sort((a, b) => Math.hypot(a.x - fx, a.y - fy) - Math.hypot(b.x - fx, b.y - fy)); this.walkers.length = this.want;
    }
    this._spawnPeople(fx, fy, ctx.agents || []);
    for (const w of this.walkers) this._walkStep(w, dt, movers);
  }
  _spawnPeople(fx, fy, agents) {
    const roads = this._walk || []; if (!roads.length) return;
    let tries = 0;
    const first = !this._filled;
    while (this.walkers.length < this.want && tries++ < 30) {
      const R = roads[Math.floor(this.rnd() * roads.length)], [u0, u1] = this._span(R); if (u1 - u0 < 4) continue;
      const u = u0 + 1 + this.rnd() * (u1 - u0 - 2);
      const [x, y] = this.net.at(R, u), d = Math.hypot(x - fx, y - fy);
      if (d > 200 || d < (first ? 15 : 110)) continue;
      if (agents.some(a => Math.hypot((a.px ?? a.x) - x, (a.py ?? a.y) - y) < 12)) continue;
      const seed = Math.floor(this.rnd() * 1e9);
      const w = {id: "p" + this.nextId++, R, u, dir: this.rnd() < 0.5 ? 1 : -1, side: this.rnd() < 0.5 ? 1 : -1,
                 v0: 1.05 + this.rnd() * 0.55, v: 0, state: "walk", wait: 0, inRoad: false, seed, ph: this.rnd() * 6.28,
                 x, y, z: 0, h: 0, cross: null, plan: this.rnd() < 0.4};
      this._place(w); this.walkers.push(w);
    }
    if (this.walkers.length >= this.want) this._filled = true;
  }
  // a parte da rua por onde se anda: o passeio acaba antes do cruzamento (onde começa a outra rua)
  _span(R) {
    const trim = key => { const n = this.net.nodes.get(key); return n && n.out.length >= 3 ? (this._nodeW.get(key) || 0) / 2 + 0.4 : 0; };
    const a = trim(R.a), b = R.L - trim(R.b);
    return a < b - 1 ? [a, b] : [R.L / 2 - 0.5, R.L / 2 + 0.5];
  }
  // onde fica (lat, para a direita do sentido a → b da rua) quem anda no passeio do lado `side`, no sentido `dir`
  _lat(R, side, dir) {
    const sw = sidewalk(R), hw = R.w / 2;
    if (sw) return side * (hw + sw / 2) + dir * Math.min(0.4, sw / 2 - 0.4);
    return clamp(side * (hw - 0.7) + dir * 0.3, -hw + 0.4, hw - 0.4);
  }
  _at(R, u, lat) {
    const p = this.net.at(R, u), q = this.net.at(R, Math.min(R.L, u + 0.5)), r = this.net.at(R, Math.max(0, u - 0.5));
    const h = Math.atan2(q[1] - r[1], q[0] - r[0]);
    return [p[0] + Math.sin(h) * lat, p[1] - Math.cos(h) * lat, p[2] + (sidewalk(R) ? 0.15 : 0)];
  }
  _place(w) {
    const [x, y, z] = this._at(w.R, w.u, this._lat(w.R, w.side, w.dir));
    w.x = x; w.y = y; w.z = z; w.inRoad = !sidewalk(w.R);
    const [x2, y2] = this._at(w.R, clamp(w.u + w.dir, 0, w.R.L), this._lat(w.R, w.side, w.dir));
    if (Math.hypot(x2 - x, y2 - y) > 1e-3) w.h = Math.atan2(y2 - y, x2 - x) / D2R;
  }
  // a passagem pela estrada (passadeira ou cruzamento) está livre durante T segundos (+ 2 de folga)?
  _clear(a, b, T, movers) {
    const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1;
    for (const m of movers) {
      if (Math.hypot(m.x - a[0], m.y - a[1]) > 120) continue;
      for (let t = 0; t <= T + 2; t += 0.25) {
        const px = m.x + m.ux * m.v * t, py = m.y + m.uy * m.v * t;
        const k = clamp(((px - a[0]) * dx + (py - a[1]) * dy) / L2, 0, 1);
        if (Math.hypot(a[0] + dx * k - px, a[1] + dy * k - py) < m.half + 1.0) return false;
      }
    }
    return true;
  }
  // passar de (x0, y0) para (x1, y1) encostava a alguém?
  _bump(x0, y0, x1, y1) {
    for (const [cx, cy, r] of this._solid || []) {
      const d1 = Math.hypot(x1 - cx, y1 - cy);
      if (d1 < r + 0.45 && d1 < Math.hypot(x0 - cx, y0 - cy)) return true;
    }
    return false;
  }
  _walkStep(w, dt, movers) {
    const R = w.R, net = this.net, x0 = w.x, y0 = w.y;
    w.v = w.state === "wait" ? 0 : w.state === "walk" ? w.v0 : w.v0 * 1.15;
    if (w.state === "wait") {
      w.wait += dt;
      if (this._clear(w.cross.a, w.cross.b, w.cross.len / (w.v0 * 1.15), movers)) { w.state = "cross"; w.cross.t = 0; w.inRoad = true; }
      else if (w.wait > (w.cross.junction ? 20 : 12)) {               // desiste: segue pelo mesmo passeio (ou volta para trás)
        w.state = "walk"; w.plan = false;
        if (w.cross.junction) { w.dir = -w.dir; }
        w.cross = null;
      }
      return;
    }
    if (w.state === "cross") {
      const c = w.cross, t0 = c.t; c.t += w.v * dt;
      let k = Math.min(1, c.t / (c.len || 1));
      if (this._bump(x0, y0, c.a[0] + (c.b[0] - c.a[0]) * k, c.a[1] + (c.b[1] - c.a[1]) * k)) { c.t = t0; k = Math.min(1, t0 / (c.len || 1)); w.v = 0; }
      w.x = c.a[0] + (c.b[0] - c.a[0]) * k; w.y = c.a[1] + (c.b[1] - c.a[1]) * k; w.z = c.a[2] + (c.b[2] - c.a[2]) * k;
      if (c.len > 0.2) w.h = Math.atan2(c.b[1] - c.a[1], c.b[0] - c.a[0]) / D2R;
      w.inRoad = true;
      if (k >= 1) { Object.assign(w, c.then); w.state = "walk"; w.cross = null; this._place(w); }
      return;
    }
    // a andar: atrás de alguém mais lento no mesmo passeio, acompanha-o
    for (const o of this.walkers) {
      if (o === w || o.R !== R || o.dir !== w.dir || o.side !== w.side || o.state !== "walk") continue;
      const ahead = (o.u - w.u) * w.dir; if (ahead > 0 && ahead < 1.6) w.v = Math.min(w.v, o.v * (ahead < 0.9 ? 0.5 : 1));
    }
    const u0 = w.u;
    w.u += w.v * dt * w.dir;
    const [ua, ub] = this._span(R);
    if (w.u >= ua && w.u <= ub) {
      this._place(w);
      if (w.inRoad && this._bump(x0, y0, w.x, w.y)) { w.u = u0; w.v = 0; this._place(w); return; }
    }
    const sw = sidewalk(R);
    // a passadeira junto ao fim da rua: atravessa para o outro passeio (às vezes)
    const endKey = w.dir > 0 ? R.b : R.a, cw = sw ? crosswalk(R, this._nodeW.get(endKey)) : null;
    if (cw != null && w.plan && R.L > 2 * cw + 6 && (w.dir > 0 ? R.L - cw < ub : cw > ua)) {
      const at = w.dir > 0 ? R.L - cw : cw;
      if ((w.u - at) * w.dir >= 0 && (w.u - at) * w.dir < 1.5) {
        const a = this._at(R, at, this._lat(R, w.side, w.dir)), b = this._at(R, at, this._lat(R, -w.side, w.dir));
        w.u = at; w.state = "wait"; w.wait = 0; w.plan = false;
        w.cross = {a, b, len: Math.hypot(b[0] - a[0], b[1] - a[1]), then: {side: -w.side, u: at}, junction: false};
        this._place(w); return;
      }
    }
    if (w.u >= ua && w.u <= ub) { this._place(w); return; }
    // o fim da rua: escolhe a seguinte (não volta para trás se houver outra) e passa o cruzamento
    w.u = clamp(w.u, ua, ub);
    const n = net.nodes.get(endKey);
    const opts = (n?.out || []).filter(([ri]) => ri !== R.i && walkable(net.roads[ri]));
    if (!opts.length) { w.dir = -w.dir; w.side = -w.side; this._place(w); return; }
    const [ri, d] = opts[Math.floor(this.rnd() * opts.length)], Q = net.roads[ri];
    const rel = w.side * w.dir;                                        // de que lado de quem anda (+1 = direita)
    const [qa, qb] = this._span(Q);
    const then = {R: Q, dir: d, side: rel * d, u: d > 0 ? qa : qb, plan: this.rnd() < 0.4};
    const a = this._at(R, w.u, this._lat(R, w.side, w.dir)), b = this._at(Q, then.u, this._lat(Q, then.side, d));
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    w.cross = {a, b, len, then, junction: true};
    // um cruzamento de passeio a passeio atravessa a estrada (ou um bocado dela): espera que esteja livre
    if (len > 2 && n?.out.length > 2) { w.state = "wait"; w.wait = 0; }
    else { w.state = "cross"; w.cross.t = 0; }
  }
}
