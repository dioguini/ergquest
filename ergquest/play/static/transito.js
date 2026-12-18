// O trânsito e as faixas: um mundo onde os ciclistas, os corredores e os remadores mandam.
//
// - Os atletas (tu, os NPCs, o ladrão, o rival) andam sempre do lado direito da rua; quem vem mais
//   depressa por trás passa pela esquerda e volta à direita só quando já tem espaço à frente.
// - Os carros circulam pela direita, dão 1,5 m de distância lateral a quem ultrapassam e, quando não
//   há espaço (ou vem alguém de frente, ou o atleta está a chegar a um cruzamento), esperam atrás.
// - Num cruzamento, um carro para sempre se houver um atleta a chegar ou a atravessar: quem vira à
//   esquerda passa à frente. Os carros também não se atropelam uns aos outros (um de cada vez em
//   cada cruzamento) nem passam por cima dos carros estacionados.
//
// Tudo isto é só o que se vê: a posição de cada atleta continua a ser a do servidor (no eixo da rua);
// daqui sai apenas o desvio lateral (`lat`, metros para a direita) e uma pequena guinada (`yaw`).
// Não usa three.js (testa-se em Node); o jogo desenha os carros com o que `cars` devolve.

export const CAR = {len: 4.3, half: 0.87};
export const PASS_GAP = 1.5;                  // a distância lateral mínima de um carro a um atleta
export const PARK_W = 2.1;                    // a faixa dos carros estacionados (cada lado)
// as ruas onde há carros e a velocidade de cada uma (m/s)
export const CAR_HW = {motorway: 22, trunk: 18, primary: 14, secondary: 12.5, tertiary: 11, unclassified: 9.5,
  residential: 8.3, living_street: 4.2};
// quantos carros à volta, por qualidade (o «pouco» do menu é metade)
export const CARS_N = {muito_baixa: 6, baixa: 14, media: 24, alta: 36};
const NO_PARK = new Set(["motorway", "trunk", "serra", "ligação", "cycleway", "pedestrian", "living_street", "service"]);
const BODY = {bike: {len: 1.8, half: 0.35}, run: {len: 0.6, half: 0.3}, row: {len: 5.4, half: 2.8}};
const DEC = 3.5, ACC = 2.0, BRAKE = 6.0;
const D2R = Math.PI / 180;

// há carros estacionados nesta rua? (as mesmas ruas onde o desenho os põe)
export function parked(r) { return r.mode === "road" && r.w >= 8 && !!r.ok && r.dense >= 12 && !NO_PARK.has(r.hw); }
const angDiff = (a, b) => Math.abs(((a - b) % 360 + 540) % 360 - 180);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// a cadência que a animação segue: a dos aparelhos ou, sem dados, um movimento normal para a velocidade
export function gait(sport, cad, v, power = null) {
  if (sport === "bike") {
    if (cad != null) return {cpm: Math.max(0, cad), walk: false, real: true};     // 0 = a rodar sem pedalar
    return {cpm: v > 0.5 && power !== 0 ? clamp(72 + v * 1.1, 75, 98) : 0, walk: false, real: false};
  }
  if (sport === "run") {                                                             // um ciclo = dois passos
    const walk = v < 2.0, real = cad != null && cad > 0;
    const spm = real ? cad : v > 0.3 ? (walk ? 95 + v * 12 : clamp(150 + v * 6, 155, 195)) : 0;
    return {cpm: spm / 2, walk: real ? cad < 125 && v < 2.2 : walk, real};
  }
  if (cad != null && (cad > 0 || v < 0.5)) return {cpm: Math.max(0, cad), walk: false, real: true};
  const w = power != null ? power : v * 45;
  return {cpm: v > 0.5 ? clamp(18 + w / 30, 18, 34) : 0, walk: false, real: false};
}
// a remada: a passagem na água é rápida (35 % do ciclo) e o regresso devagar; 1 = remos à frente (ataque)
export function strokeSweep(phase) {
  const f = ((phase % 1) + 1) % 1;
  return f < 0.35 ? Math.cos(Math.PI * f / 0.35) : -Math.cos(Math.PI * (f - 0.35) / 0.65);
}

// ------------------------------------------------------------------ a rede de ruas (do pedaço carregado)
export class Net {
  // `rails`: os carris dos elétricos ([{pts}]); as ruas estreitas com carris ficam sem carros (só cabe o elétrico)
  constructor(roads, rails = null) {
    this.roads = []; this.nodes = new Map(); this.grid = new Map();
    const rg = new Map();
    for (const ra of rails || []) for (const p of ra.pts) { const g = Math.floor(p[0] / 8) * 100003 + Math.floor(p[1] / 8); let c = rg.get(g); if (!c) rg.set(g, c = []); c.push(p); }
    const onRail = (x, y) => {
      for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const p of rg.get((Math.floor(x / 8) + i) * 100003 + Math.floor(y / 8) + j) || [])
        if (Math.hypot(p[0] - x, p[1] - y) < 4.5) return true;
      return false;
    };
    const nk = p => Math.round(p[0]) + "," + Math.round(p[1]);
    for (const r of roads || []) {
      if (!r.pts || r.pts.length < 2) continue;
      const pts = [r.pts[0]];
      for (const p of r.pts.slice(1)) { const q = pts[pts.length - 1]; if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 0.3) pts.push(p); }
      if (pts.length < 2) continue;
      const cum = [0]; for (let k = 1; k < pts.length; k++) cum.push(cum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
      const water = r.mode !== "road", w = r.w || 0;
      const R = {i: this.roads.length, id: r.id, hw: r.hw, w, mode: r.mode, one: r.one || 0, pts, cum, L: cum[cum.length - 1],
        a: nk(pts[0]), b: nk(pts[pts.length - 1]), park: parked(r) ? PARK_W : 0, dense: r.dense || 0, ok: !!r.ok,
        car: !water && CAR_HW[r.hw] != null && w >= 4, vmax: CAR_HW[r.hw] || 0,
        room: water ? (w ? Math.max(1.5, w / 2) : 25) : w / 2};
      R.croom = R.room - R.park;                                                    // o que sobra para andar
      if (rg.size && !water) {
        let on = 0, n = 0;
        for (let u = 2; u < R.L - 2 || n === 0; u += 5) { const q = this.at(R, Math.min(u, R.L)); n++; if (onRail(q[0], q[1])) on++; if (u >= R.L) break; }
        R.rail = on / n >= 0.5;
        if (R.rail && w < 9) R.car = false;
      }
      this.roads.push(R);
      for (const [key, p, d] of [[R.a, pts[0], 1], [R.b, pts[pts.length - 1], -1]]) {
        let n = this.nodes.get(key); if (!n) this.nodes.set(key, n = {key, x: p[0], y: p[1], out: [], res: null});
        n.out.push([R.i, d]);
      }
      for (let k = 0; k + 1 < pts.length; k++) {
        const [x1, y1] = pts[k], [x2, y2] = pts[k + 1];
        for (let i = Math.floor(Math.min(x1, x2) / 25); i <= Math.floor(Math.max(x1, x2) / 25); i++)
          for (let j = Math.floor(Math.min(y1, y2) / 25); j <= Math.floor(Math.max(y1, y2) / 25); j++) {
            const g = i * 100003 + j; let c = this.grid.get(g); if (!c) this.grid.set(g, c = []); c.push([R.i, k]);
          }
      }
    }
    this.carRoads = this.roads.filter(r => r.car);
    // as curvas apertadas das ruas com carros: dois carros de frente não cabem lá lado a lado, passa um de cada vez
    // (como num cruzamento: `bends` são pontos com reserva, a `u` metros do início)
    for (const R of this.carRoads) {
      R.bends = [];
      for (let u = 4; u < R.L - 4; u += 2) {
        const p = this.at(R, u - 4), q = this.at(R, u), r = this.at(R, u + 4);
        const t = angDiff(Math.atan2(r[1] - q[1], r[0] - q[0]) / D2R, Math.atan2(q[1] - p[1], q[0] - p[0]) / D2R);
        if (t < 40) continue;
        const last = R.bends[R.bends.length - 1];
        if (last && u - last.u < 10) continue;
        R.bends.push({u, n: {key: `c${R.i}:${u}`, x: q[0], y: q[1], out: [[R.i, 0]], res: null, bend: true}});
      }
    }
  }
  // a rua onde está um atleta: a mais perto, de preferência no sentido em que vai
  nearest(x, y, hDeg, water) {
    const ux = Math.cos(hDeg * D2R), uy = Math.sin(hDeg * D2R), ci = Math.floor(x / 25), cj = Math.floor(y / 25);
    let best = null, bs = 1e9;
    for (let i = ci - 1; i <= ci + 1; i++) for (let j = cj - 1; j <= cj + 1; j++) for (const [ri, k] of this.grid.get(i * 100003 + j) || []) {
      const R = this.roads[ri]; if ((R.mode !== "road") !== !!water) continue;
      const [x1, y1] = R.pts[k], [x2, y2] = R.pts[k + 1], dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1;
      const t = clamp(((x - x1) * dx + (y - y1) * dy) / L2, 0, 1), d = Math.hypot(x1 + dx * t - x, y1 + dy * t - y);
      const al = Math.abs(dx * ux + dy * uy) / Math.sqrt(L2), s = d + (al > 0.7 ? 0 : 6);
      if (s < bs) { bs = s; best = R; }
    }
    return bs < 25 ? best : null;
  }
  // ponto e direção a `u` metros do início (no sentido a → b)
  at(R, u) {
    const c = R.cum, n = c.length; u = clamp(u, 0, R.L);
    let lo = 0, hi = n - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (c[m] <= u) lo = m; else hi = m; }
    const p = R.pts[lo], q = R.pts[hi], t = (u - c[lo]) / ((c[hi] - c[lo]) || 1);
    return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, (p[2] || 0) + ((q[2] || 0) - (p[2] || 0)) * t];
  }
}

// ------------------------------------------------------------------ o trânsito
export class Traffic {
  constructor(seed = 7) {
    this.net = new Net([]); this.cars = []; this.agents = new Map(); this.seen = new Map(); this.want = 0; this.nextId = 1;
    this.rails = null; this.vehicles = []; this.walkers = [];      // os elétricos e cacilheiros e quem anda a pé (vida.js)
    let s = seed >>> 0; this.rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  }
  setRoads(roads) {
    // um pedaço novo: os carros que estavam em ruas que continuam carregadas seguem nelas; os outros saem
    const old = this.net, byId = new Map();
    this.net = new Net(roads, this.rails);
    for (const R of this.net.roads) byId.set(R.id, R);
    this.cars = this.cars.filter(c => {
      const R = byId.get(old.roads[c.r]?.id); if (!R || !R.car) return false;
      c.r = R.i; c.route = []; c.prev = null; c.held = []; return true;
    });
    for (const a of this.agents.values()) a.road = null;
  }
  setCount(n) { this.want = n; }
  // o jogo regista cada atleta em cada imagem (x, y no eixo da rua; h em graus; v em m/s)
  athlete(id, kind, x, y, h, v, len = null) {
    let a = this.agents.get(id);
    if (!a) this.agents.set(id, a = {id, lat: null, latV: 0, yaw: 0, road: null, roadT: 0});
    const B = BODY[kind] || BODY.bike;
    Object.assign(a, {kind, x, y, h, v: Math.max(0, v || 0), len: len || B.len, half: B.half, rank: typeof id === "number" ? id : 0});
    this.seen.set(id, a);
    return a;
  }
  // tira os carros de perto (o atleta saltou para outro sítio)
  clearAround(x, y, r = 40) { this.cars = this.cars.filter(c => Math.hypot(c.x - x, c.y - y) > r); }

  step(dt, fx, fy) {
    for (const id of this.agents.keys()) if (!this.seen.has(id)) this.agents.delete(id);
    this.seen = new Map();
    const A = [...this.agents.values()];
    for (const a of A) this._place(a, dt);
    this._bits = [];
    for (const V of this.vehicles) if (!V.water && Math.hypot(V.x - fx, V.y - fy) < 400)
      for (const [x, y] of V.pts || [[V.x, V.y]]) this._bits.push({x, y, ux: V.ux, uy: V.uy, v: V.v, len: 2 * V.half, half: V.half, veh: V});
    for (const a of A) this._avoid(a, A, dt);
    // para os carros, os elétricos e quem atravessa a rua contam como atletas (param, cedem, não lhes tocam)
    const others = this.vehicles.filter(V => !V.water).map(V => ({kind: "tram", px: V.x, py: V.y, h: V.h, v: V.v, half: V.half, len: V.len}))
      .concat(this.walkers.filter(w => w.inRoad).map(w => ({kind: "walk", px: w.x, py: w.y, h: w.h, v: w.v, half: 0.3, len: 0.5})));
    this._extra = others;
    const AA = others.length ? A.concat(others) : A;
    if (this.cars.length > this.want) {                              // menos carros pedidos: saem os mais longe
      this.cars.sort((a, b) => Math.hypot(a.x - fx, a.y - fy) - Math.hypot(b.x - fx, b.y - fy)); this.cars.length = this.want;
    }
    this._spawn(fx, fy);
    for (const c of this.cars) this._pose(c);
    for (const c of this.cars) this._drive(c, AA, dt);
    for (const c of this.cars) this._move(c, dt);
    // um carro que ficou entalado num elétrico (muito raro: o elétrico não conseguiu parar a tempo) sai do mapa
    for (const c of this.cars) {
      const near = this._bits.filter(b => Math.abs(b.x - c.x) < 4 && Math.abs(b.y - c.y) < 4); if (!near.length) continue;
      for (const t of [-1.5, 0, 1.5]) for (const b of near) if (Math.hypot(c.x + c.ux * t - b.x, c.y + c.uy * t - b.y) < b.half + CAR.half - 0.1) c.gone = true;
    }
    this.cars = this.cars.filter(c => !c.gone && Math.hypot(c.x - fx, c.y - fy) < 330);
    const alive = new Set(this.cars.map(c => c.id));
    for (const n of this.net.nodes.values()) if (n.res != null && !alive.has(n.res)) n.res = null;
    for (const R of this.net.carRoads) for (const b of R.bends) if (b.n.res != null && !alive.has(b.n.res)) b.n.res = null;
  }

  // ------------------------------------------------ os atletas: do lado direito, a desviar-se
  _place(a, dt) {
    a.roadT -= dt;
    if (a.roadT <= 0 || !a.road) { a.road = this.net.nearest(a.x, a.y, a.h, a.kind === "row"); a.roadT = 0.3; }
    const R = a.road;
    if (a.kind === "row") a.base = R ? (R.w ? 0 : 4) : 0;
    else if (!R) a.base = 0;
    else a.base = Math.max(0, R.croom - (a.kind === "bike" ? 0.75 : 0.5));
    const room = R ? (a.kind === "row" ? R.room : R.croom) : 2;
    a.lo = -room + a.half + 0.1; a.hi = Math.max(a.lo, room - a.half - 0.1);
    a.base = clamp(a.base, a.lo, a.hi);
    if (a.lat == null) a.lat = a.base;
    const r = a.h * D2R; a.ux = Math.cos(r); a.uy = Math.sin(r); a.nx = a.uy; a.ny = -a.ux;     // direita = (sen h, −cos h)
    a.px = a.x + a.nx * a.lat; a.py = a.y + a.ny * a.lat;
  }
  _avoid(a, A, dt) {
    let lo = a.lo, hi = a.hi;                                      // primeiro os carros (não há como passar por eles)
    const others = A.filter(b => b !== a && (b.kind === "row") === (a.kind === "row")).map(b => ({o: b, x: b.px, y: b.py, h: b.h, v: b.v, len: b.len, half: b.half, rank: b.rank, gap: 0.5}));
    if (a.kind !== "row") for (const w of this.walkers) if (w.inRoad) others.push({o: w, x: w.x, y: w.y, h: w.h, v: w.v, len: 0.5, half: 0.3, rank: -1, gap: 0.5, walk: true});
    // os carros (cedem sempre, mas um carro parado ou a sair de um cruzamento contorna-se): a sombra dele na
    // largura da rua do atleta, enquanto estiver à frente ou ao lado
    // (e os elétricos, os ascensores e, na água, os cacilheiros: também não se passa por cima deles)
    // (um elétrico comprido conta como os círculos do corpo, que seguem a via nas curvas)
    const hard = a.kind === "row" ? this.vehicles.filter(V => V.water) : this.cars.concat(this._bits || []);
    for (const c of hard) {
      const cl = c.len || CAR.len, ch = c.half || CAR.half, R2 = (20 + cl / 2) ** 2;
      const dx = c.x - a.x, dy = c.y - a.y; if (dx * dx + dy * dy > R2) continue;
      const fx = dx * a.ux + dy * a.uy, fy = dx * a.nx + dy * a.ny;
      const cu = Math.abs(c.ux * a.ux + c.uy * a.uy), cn = Math.abs(c.ux * a.nx + c.uy * a.ny);
      const ef = cl / 2 * cu + ch * cn, el = cl / 2 * cn + ch * cu;
      const vc = c.v * (c.ux * a.ux + c.uy * a.uy);
      if (fx - ef > a.len / 2 + 1.5 + Math.max(0, a.v - vc) * 2.5 || fx + ef < -a.len / 2 - 0.6) continue;
      const left = fy - el - a.half - 0.6, right = fy + el + a.half + 0.6;
      if (a.lat <= left || a.lat >= right) { if (a.lat <= left) hi = Math.min(hi, left); else lo = Math.max(lo, right); continue; }
      // contorna pelo lado onde já está (nunca atravessa o carro); só muda de lado se desse lado não couber
      // (já ao lado dele, nunca muda de lado: passava por dentro; fica do lado onde está, o mais encostado que der)
      const okL = left >= a.lo, okR = right <= a.hi, onLeft = a.lat < fy, beside = Math.abs(fx) < ef + a.len / 2 + 0.5;
      if (beside ? onLeft : onLeft ? okL || !okR : !okR && okL) hi = Math.min(hi, left); else lo = Math.max(lo, right);
    }
    const cLo = lo, cHi = hi;                                      // depois os outros atletas, se ainda couber
    // passa à direita (`right`) ou à esquerda de quem está em fy; se desse lado não couber, pelo outro
    const side = (right, fy, need) => {
      const okR = fy + need <= a.hi, okL = fy - need >= a.lo;
      if (right ? okR || !okL : !okL && okR) lo = Math.max(lo, fy + need); else hi = Math.min(hi, fy - need);
    };
    for (const b of others) {
      const dx = b.x - a.x, dy = b.y - a.y; if (dx * dx + dy * dy > 900) continue;
      const fx = dx * a.ux + dy * a.uy, fy = dx * a.nx + dy * a.ny, dh = angDiff(b.h, a.h), need = a.half + b.half + b.gap, L2 = (a.len + b.len) / 2;
      if (dh < 60) {
        const vb = b.v * Math.cos(dh * D2R);
        if (fx < -(L2 + 2) || fx > L2 + 3 + Math.max(0, a.v - vb) * 1.5) continue;
        const mine = b.car ? a.v > vb + 0.2 || Math.abs(fx) < L2 + 0.5
          : a.v > vb + 0.2 || (Math.abs(a.v - vb) <= 0.2 && (fx > 0.3 || (Math.abs(fx) <= 0.3 && a.rank > b.rank)));
        if (!mine) continue;
        const left = fy - need, right = fy + need;
        // ultrapassa pela esquerda; se não houver espaço (ou for um carro parado mais à esquerda), pela direita
        const goLeft = b.car ? (left >= a.lo && (right > a.hi || Math.abs(left - a.lat) <= Math.abs(right - a.lat))) : left >= a.lo || right > a.hi;
        if (goLeft) hi = Math.min(hi, left); else lo = Math.max(lo, right);
      } else if (dh > 120) {
        if (fx < -L2 || fx > L2 + 4 + (a.v + b.v) * 1.5 || Math.abs(fy - a.lat) > need + 0.3) continue;
        side(fy < a.lat, fy, need);
      } else if (b.walk) {                                         // alguém a atravessar à frente: passa-lhe por trás
        if (fx < -L2 || fx > L2 + 3 + a.v * 1.5) continue;
        side(Math.sin((b.h - a.h) * D2R) > 0, fy, need);           // vai para a esquerda do atleta: passa-lhe à direita
      }
    }
    if (lo > hi) { lo = cLo; hi = cHi; }                           // não cabe tudo: os carros primeiro
    const t = lo <= hi ? clamp(a.base, lo, hi) : (lo + hi) / 2;
    const old = a.lat, rate = (cLo > a.lo || cHi < a.hi ? 2.6 : 1.4) + a.v * 0.08;    // a fugir de um carro, mais depressa
    a.lat += clamp(t - a.lat, -rate * dt, rate * dt);
    a.latV = dt > 0 ? (a.lat - old) / dt : 0;
    a.yaw = clamp(Math.atan2(a.latV, Math.max(1.5, a.v)), -0.3, 0.3);
    a.px = a.x + a.nx * a.lat; a.py = a.y + a.ny * a.lat;
  }

  // ------------------------------------------------ os carros
  _spawn(fx, fy) {
    const roads = this.net.carRoads.filter(R => R.L > 34); if (!roads.length) return;
    let tries = 0;
    while (this.cars.length < this.want && tries++ < 40) {
      const R = roads[Math.floor(this.rnd() * roads.length)];
      const dir = R.one ? R.one : this.rnd() < 0.5 ? 1 : -1, s = 16 + this.rnd() * (R.L - 32);   // longe dos cruzamentos
      const [x, y] = this.net.at(R, dir > 0 ? s : R.L - s), d = Math.hypot(x - fx, y - fy);
      if (d < 70 || d > 260) continue;                             // não aparecem mesmo à frente de quem joga
      if (this.cars.some(c => Math.hypot(c.x - x, c.y - y) < 18)) continue;
      if ([...this.agents.values()].some(a => Math.hypot(a.x - x, a.y - y) < 30)) continue;
      if (this.vehicles.some(V => !V.water && Math.hypot(V.x - x, V.y - y) < V.len / 2 + 12)) continue;
      const c = {id: this.nextId++, r: R.i, dir, s, v: R.vmax * 0.6, lat: this._base(R), route: [], prev: null, held: [], odo: 0,
        wait: 0, color: Math.floor(this.rnd() * 1e6), x, y, z: 0, h: 0, pitch: 0, gone: false};
      this.cars.push(c); this._pose(c);
    }
  }
  _base(R) { return R.one ? 0 : Math.max(CAR.half + 0.1, R.croom / 2); }
  _endKey(r, dir) { const R = this.net.roads[r]; return dir > 0 ? R.b : R.a; }
  _choose(r, dir) {
    // o troço seguinte: de preferência em frente, nunca contra o sentido único, sem dar meia-volta se houver outra
    const R = this.net.roads[r], n = this.net.nodes.get(this._endKey(r, dir)); if (!n) return null;
    const hNow = this._dirAt(R, dir, R.L - 0.5);
    const opts = n.out.filter(([ri, d]) => { const Q = this.net.roads[ri]; return Q.car && (!Q.one || Q.one === d) && ri !== r; });
    if (!opts.length) return !R.one ? {r, dir: -dir} : null;
    const w = opts.map(([ri, d]) => { const t = angDiff(this._dirAt(this.net.roads[ri], d, 0.5), hNow); return t < 35 ? 4 : t < 120 ? 1 : 0.2; });
    let k = this.rnd() * w.reduce((p, q) => p + q, 0), i = 0; while (i < w.length - 1 && (k -= w[i]) > 0) i++;
    return {r: opts[i][0], dir: opts[i][1]};
  }
  _plan(c) {
    // o caminho escolhido para os próximos ~90 m
    let ahead = this.net.roads[c.r].L - c.s, last = {r: c.r, dir: c.dir};
    for (const q of c.route) { ahead += this.net.roads[q.r].L; last = q; }
    while (ahead < 90 && c.route.length < 12) {
      const q = this._choose(last.r, last.dir); if (!q) break;
      c.route.push(q); ahead += this.net.roads[q.r].L; last = q;
    }
  }
  // os cruzamentos à frente: [{n, d}] com a distância de cada um
  _nodesAhead(c) {
    // os cruzamentos (e as curvas apertadas) à frente, com a distância a cada um
    const out = []; let R = this.net.roads[c.r], d = R.L - c.s, r = c.r, dir = c.dir, from = c.s;
    for (const q of [...c.route, null]) {
      R = this.net.roads[r];
      const bs = (R.bends || []).map(b => ({n: b.n, at: dir > 0 ? b.u : R.L - b.u})).filter(b => b.at > from).sort((a, b) => a.at - b.at);
      for (const b of bs) out.push({n: b.n, d: d - R.L + b.at});
      const n = this.net.nodes.get(this._endKey(r, dir)); if (n) out.push({n, d});
      if (!q) break;
      r = q.r; dir = q.dir; from = 0; d += this.net.roads[q.r].L;
    }
    return out;
  }
  _dirAt(R, dir, s) {
    const u = dir > 0 ? s : R.L - s, p = this.net.at(R, u - 1 * dir), q = this.net.at(R, u + 1 * dir);
    return Math.atan2(q[1] - p[1], q[0] - p[0]) / D2R;
  }
  _pt(c, s) {
    // um ponto do caminho do carro a `s` metros do início do troço atual (pode cair no anterior ou nos seguintes)
    let R = this.net.roads[c.r], dir = c.dir;
    if (s < 0 && c.prev) { R = this.net.roads[c.prev.r]; dir = c.prev.dir; s += R.L; }
    for (const q of c.route) { if (s <= R.L) break; s -= R.L; R = this.net.roads[q.r]; dir = q.dir; }
    return this.net.at(R, dir > 0 ? s : R.L - s);
  }
  _pose(c) {
    this._plan(c);
    const p = this._pt(c, c.s), a = this._pt(c, c.s - 3), b = this._pt(c, c.s + 3);
    const h = Math.atan2(b[1] - a[1], b[0] - a[0]);
    c.h = h / D2R; c.ux = Math.cos(h); c.uy = Math.sin(h); c.nx = c.uy; c.ny = -c.ux; c.cx = p[0]; c.cy = p[1];
    c.x = p[0] + c.nx * c.lat; c.y = p[1] + c.ny * c.lat; c.z = p[2];
    c.pitch = Math.atan2(b[2] - a[2], Math.hypot(b[0] - a[0], b[1] - a[1]) || 1);
  }
  _drive(c, A, dt) {
    const R = this.net.roads[c.r], toEnd = R.L - c.s, base = this._base(R);
    const lo = -R.croom + CAR.half + 0.1, hi = Math.max(lo, R.croom - CAR.half - 0.05);
    let vT = R.vmax, latT = clamp(base, lo, hi);
    const follow = (gap, vl) => gap <= 0 ? 0 : Math.min(Math.sqrt(vl * vl + 2 * DEC * gap), vl + 0.6 * gap);
    const stop = d => d <= 0 ? 0 : Math.sqrt(2 * DEC * d) * 0.9;
    const frame = (x, y) => { const dx = x - c.cx, dy = y - c.cy; return [dx * c.ux + dy * c.uy, dx * c.nx + dy * c.ny]; };
    const ahead = this._nodesAhead(c), first = ahead[0];
    const edge = n => Math.max(...n.out.map(([ri]) => this.net.roads[ri].w)) / 2 + 4 + CAR.len / 2;   // linha de paragem
    // o caminho fica livre de quem vem de frente até `dist` metros, com o carro em `lat`?
    const clear = (lat, dist) => {
      for (const o of [...A.filter(a => a.kind !== "row").map(a => ({x: a.px, y: a.py, h: a.h, v: a.v, half: a.half})), ...this.cars.filter(o => o !== c).map(o => ({x: o.x, y: o.y, h: o.h, v: o.v, half: CAR.half}))]) {
        if (angDiff(o.h, c.h) < 120) continue;
        const [ox, oy] = frame(o.x, o.y);
        if (ox > -2 && ox < dist + (o.v + c.v) * 4 && oy - o.half < lat + CAR.half + 0.8) return false;
      }
      return true;
    };
    for (const a of A) {
      if (a.kind === "row") continue;
      const [fx, fy] = frame(a.px, a.py); if (fx < -8 || fx > 60 || Math.abs(fy) > R.room + 6) continue;
      const dh = angDiff(a.h, c.h), need = CAR.half + a.half + (a.kind === "tram" ? 0.8 : PASS_GAP);
      if (dh < 50) {                                               // vai à frente, no mesmo sentido
        if (fx < -(CAR.len / 2 + a.len / 2 + 0.3)) continue;
        const va = a.v * Math.cos(dh * D2R);
        if (Math.abs(fy - c.lat) >= need - 0.05) {                 // já ao lado, com espaço: não encosta
          if (fx < CAR.len + 3) latT = Math.min(latT, fy - need);
          continue;
        }
        const pass = fy - need, nearJ = first && fx < first.d + 6 && first.d - fx < 30;
        if (pass >= lo && !nearJ && fx < 45 && clear(pass, fx + 30)) {
          latT = Math.min(latT, pass);
          if (c.lat > pass + 0.15) vT = Math.min(vT, follow(fx - CAR.len / 2 - a.len / 2 - 3, va));
          else vT = Math.min(vT, va + 6);
        } else vT = Math.min(vT, follow(fx - CAR.len / 2 - a.len / 2 - 4, va));
      } else {                                                     // atravessa ou vem de frente: para antes
        if (fx < -CAR.len / 2) continue;
        // por onde o atleta vai passar nos próximos 3 s: o carro para antes do ponto mais perto em que lhe cortaria o caminho
        const vx = a.v * Math.cos(a.h * D2R), vy = a.v * Math.sin(a.h * D2R), w = CAR.half + a.half + (a.kind === "tram" && dh > 150 ? 0.3 : 1.0);
        let near = Infinity, first = Infinity;
        for (let t = 0; t <= 3; t += 0.25) {
          const [qx, qy] = frame(a.px + vx * t, a.py + vy * t);
          if (Math.abs(qy - c.lat) < w && qx > -CAR.len / 2 - a.len / 2) { near = Math.min(near, qx); first = Math.min(first, t); }
        }
        if (near === Infinity) continue;
        const room = near - CAR.len / 2 - a.len / 2 - 2.5;
        // já sem espaço para parar antes e o atleta ainda longe do carril: despacha-se a sair do caminho dele
        const tOut = (fx + CAR.len / 2 + a.half + 1.5) / Math.max(c.v, 2);
        if (room < 1 && Math.abs(fy - c.lat) >= w && tOut < first - 0.5) { vT = Math.max(Math.min(vT, R.vmax), Math.min(R.vmax, 5)); continue; }
        vT = Math.min(vT, stop(room));
      }
    }
    // cruzamentos: cede a qualquer atleta que esteja a chegar (ou já lá esteja) — quem vira à esquerda passa
    for (const {n, d: dn} of ahead) {
      if (dn > 40) break;
      if (n.bend) continue;
      const stopAt = dn - edge(n);
      if (stopAt <= 0) continue;                                   // já está dentro: sai, não fica a meio
      // só entra se tiver tempo de sair antes de o atleta lá chegar (com folga)
      const out = (dn + 12) / Math.max(c.v, 3) + 2.5;
      for (const a of A) {
        if (a.kind === "row") continue;
        const dx = n.x - a.px, dy = n.y - a.py, d = Math.hypot(dx, dy); if (d > 70) continue;
        const [fx] = frame(a.px, a.py), dh = angDiff(a.h, c.h);
        if (dh < 50 && fx < dn) continue;                          // vai à frente dele ou ficou para trás: segue-o
        if (d > 10 && (a.v < 0.5 || dx * Math.cos(a.h * D2R) + dy * Math.sin(a.h * D2R) <= 0)) continue;   // parado ou já se afasta
        if (d > 10 && (d - 10) / a.v > out) continue;               // ainda vem longe
        vT = Math.min(vT, stop(stopAt));
      }
    }
    // um carro de cada vez em cada cruzamento: os cruzamentos colados (ruas curtas) reservam-se todos juntos
    if (first && first.d < Math.max(16, c.v * c.v / (2 * DEC) + 10)) {
      const group = [first];
      for (let k = 1; k < ahead.length && ahead[k].d - ahead[k - 1].d < 15; k++) group.push(ahead[k]);
      if (group.every(g => g.n.res == null || g.n.res === c.id)) {
        for (const g of group) { g.n.res = c.id; if (!c.held.some(h => h.key === g.n.key)) c.held.push({key: g.n.key, n: g.n, odo: null, at: c.odo + g.d}); }
      } else {
        const own = group.findIndex(g => g.n.res !== c.id), g = group[own];
        vT = Math.min(vT, stop(g.d - edge(g.n)));
      }
    }
    // os outros carros: segue o da frente pelo caminho (nas curvas apertadas a distância em linha reta engana);
    // quem vem de frente fica na sua faixa e quem atravessa espera pelo cruzamento (as reservas)
    for (const o of this.cars) {
      if (o === c) continue;
      const g = this._gap(c, o);
      if (g != null) { vT = Math.min(vT, follow(g - CAR.len - 2.5, o.v)); continue; }
      // um carro de frente na minha faixa (alguém a ultrapassar): os dois param e quem está fora da faixa volta
      if (angDiff(o.h, c.h) < 150) continue;
      const [fx, fy] = frame(o.x, o.y);
      if (fx > 0 && fx < 50 && Math.abs(fy - c.lat) < 2 * CAR.half + 0.1) vT = Math.min(vT, stop(fx - CAR.len - 2));
    }
    // à espera de um cruzamento há muito tempo, ainda antes da linha: devolve as reservas (desfaz os empates)
    if (c.wait > 8 && first && first.d > edge(first.n) - 0.5)
      c.held = c.held.filter(h => { if (c.odo > h.at - 1) return true; if (h.n.res === c.id) h.n.res = null; return false; });
    // curvas: devagar ao virar
    if (c.route.length && toEnd < 25) {
      const q = c.route[0], t = angDiff(this._dirAt(this.net.roads[q.r], q.dir, 0.5), this._dirAt(R, c.dir, R.L - 0.5));
      if (t > 30) vT = Math.min(vT, (vc => Math.sqrt(vc * vc + 2 * DEC * Math.max(0, toEnd - 2)))(t > 100 ? 3.5 : 5.5));
    }
    c.vT = vT; c.latT = clamp(latT, lo, hi);
    c.wait = vT < 0.3 ? c.wait + dt : 0;
  }
  _move(c, dt) {
    if (c.vT < c.v) c.v = Math.max(c.vT, c.v - BRAKE * dt); else c.v = Math.min(c.vT, c.v + ACC * dt);
    // nunca encosta: se no passo seguinte ficasse em cima de alguém, não anda
    const ds = c.v * dt;
    if (ds > 0 && this._blocked(c, ds)) { c.v = 0; return; }
    c.lat += clamp(c.latT - c.lat, -1.5 * dt, 1.5 * dt);
    c.s += ds; c.odo += ds;
    let R = this.net.roads[c.r];
    while (c.s >= R.L) {
      if (!c.route.length) this._plan(c);
      const q = c.route.shift(); if (!q) { c.gone = true; return; }
      c.s -= R.L; c.prev = {r: c.r, dir: c.dir}; c.r = q.r; c.dir = q.dir; R = this.net.roads[c.r];
    }
    // larga os cruzamentos por onde já passou (com o carro todo do outro lado)
    c.held = c.held.filter(h => {
      if (c.odo - h.at < 3 + CAR.len / 2) return true;
      if (h.n.res === c.id) h.n.res = null; return false;
    });
    this._pose(c);
  }
  // a distância pelo caminho até ao carro `o`, se estiver à frente no mesmo caminho e no mesmo sentido
  _gap(c, o) {
    if (o.r === c.r && o.dir === c.dir) return o.s > c.s ? o.s - c.s : null;
    let d = this.net.roads[c.r].L - c.s;
    for (const q of c.route) {
      if (d > 60) return null;
      if (o.r === q.r && o.dir === q.dir) return d + o.s;
      d += this.net.roads[q.r].L;
    }
    // acabado de entrar no meu caminho: ainda no troço de onde vim, à minha frente? (não acontece) — ou eu no dele
    return null;
  }
  _blocked(c, ds) {
    const x = c.x + c.ux * ds, y = c.y + c.uy * ds;
    const hit = (ox, oy, len, half, m) => {
      const dx = ox - x, dy = oy - y, fx = dx * c.ux + dy * c.uy, fy = dx * c.nx + dy * c.ny;
      return fx > 0 && fx < (CAR.len + len) / 2 + m && Math.abs(fy) < CAR.half + half + m;
    };
    for (const a of this.agents.values()) if (a.kind !== "row" && hit(a.px, a.py, a.len, a.half, 0.6)) return true;
    for (const b of this._bits || []) if (hit(b.x, b.y, 1, b.half, 0.4)) return true;
    for (const o of this._extra || []) {
      if (o.kind !== "tram" && hit(o.px, o.py, o.len, o.half, 0.5)) return true;
    }
    for (const o of this.cars) {
      if (o === c) continue;
      const g = this._gap(c, o); if (g != null && g - ds < CAR.len + 0.4) return true;
      if (angDiff(o.h, c.h) < 100 && hit(o.x, o.y, CAR.len, CAR.half, 0.3)) return true;
    }
    return false;
  }
}
