// Nada atravessa paredes: os edifícios reais e os dados das ruas vêm de fontes diferentes e há casas desenhadas
// em cima da rua. Aqui, antes de se desenharem:
//   - a parede que só raspa a rua é chegada para fora do corredor;
//   - o edifício que a rua atravessa (um arco, um túnel, um parque coberto) abre uma passagem, com teto e
//     paredes dos lados;
//   - um barracão baixo ou minúsculo em cima da rua desaparece.
// `Solids` diz se um ponto está dentro de um edifício (a câmara não entra neles). Sem three.js: testa-se em Node.

export const CLEAR_M = 4.2;              // altura livre de uma passagem
const CELL = 32, STEP = 1.5, MARGIN = 0.25, MIN_HALF = 2.0;
const key = (i, j) => i * 100003 + j;

function segDist(px, py, s) {
  const dx = s.x2 - s.x1, dy = s.y2 - s.y1, L2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((px - s.x1) * dx + (py - s.y1) * dy) / L2));
  const x = s.x1 + dx * t, y = s.y1 + dy * t;
  return {d: Math.hypot(px - x, py - y), x, y, z: s.z1 + (s.z2 - s.z1) * t};
}

export function insideRings(x, y, rings) {
  let odd = false;
  for (const r of rings) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const [xi, yi] = r[i], [xj, yj] = r[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) odd = !odd;
  }
  return odd;
}

function hash(items, box) {
  const grid = new Map();
  for (const it of items) {
    const [x0, y0, x1, y1] = box(it);
    for (let i = Math.floor(x0 / CELL); i <= Math.floor(x1 / CELL); i++)
      for (let j = Math.floor(y0 / CELL); j <= Math.floor(y1 / CELL); j++) {
        const k = key(i, j); let l = grid.get(k); if (!l) grid.set(k, l = []); l.push(it);
      }
  }
  return (x0, y0, x1, y1) => {
    const out = new Set();
    for (let i = Math.floor(x0 / CELL); i <= Math.floor(x1 / CELL); i++)
      for (let j = Math.floor(y0 / CELL); j <= Math.floor(y1 / CELL); j++)
        for (const it of grid.get(key(i, j)) || []) out.add(it);
    return [...out];
  };
}

// os troços das ruas, cada um com a meia largura do corredor que tem de ficar livre
export function corridors(roads) {
  const segs = [];
  for (const r of roads) {
    if (!r.w || r.mode !== "road") continue;
    const half = Math.max(MIN_HALF, r.w / 2) + MARGIN;
    for (let k = 0; k + 1 < r.pts.length; k++) {
      const [x1, y1, z1] = r.pts[k], [x2, y2, z2] = r.pts[k + 1];
      segs.push({x1, y1, z1: z1 || 0, x2, y2, z2: z2 || 0, half});
    }
  }
  const near = hash(segs, s => [Math.min(s.x1, s.x2) - s.half, Math.min(s.y1, s.y2) - s.half,
    Math.max(s.x1, s.x2) + s.half, Math.max(s.y1, s.y2) + s.half]);
  return {segs, near};
}

const bbox = ring => ring.reduce((b, [x, y]) => [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)],
  [Infinity, Infinity, -Infinity, -Infinity]);
function area(ring) {
  let a = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) a += ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
  return Math.abs(a) / 2;
}
// o bocado do troço que passa junto à caixa do edifício: as cotas medem-se ali, não nas pontas de um troço comprido
function clip(s, x0, y0, x1, y1) {
  let t0 = 0, t1 = 1;
  const dx = s.x2 - s.x1, dy = s.y2 - s.y1, m = s.half + 1;
  for (const [p, q] of [[-dx, s.x1 - x0 + m], [dx, x1 + m - s.x1], [-dy, s.y1 - y0 + m], [dy, y1 + m - s.y1]]) {
    if (p === 0) { if (q < 0) return null; continue; }
    const t = q / p;
    if (p < 0) t0 = Math.max(t0, t); else t1 = Math.min(t1, t);
  }
  if (t0 >= t1) return null;
  const at = t => [s.x1 + dx * t, s.y1 + dy * t, s.z1 + (s.z2 - s.z1) * t];
  const [ax, ay, az] = at(t0), [bx, by, bz] = at(t1);
  return {x1: ax, y1: ay, z1: az, x2: bx, y2: by, z2: bz, half: s.half};
}
// o troço que mais invade o ponto (ou null se o ponto está livre)
function worst(x, y, segs) {
  let best = null;
  for (const s of segs) {
    const p = segDist(x, y, s), over = s.half - p.d;
    if (over > 1e-6 && (!best || over > best.over)) best = {...p, over, s};
  }
  return best;
}
function densify(ring, segs) {
  const out = [];
  for (let i = 0; i < ring.length; i++) {
    const [x1, y1] = ring[i], [x2, y2] = ring[(i + 1) % ring.length], len = Math.hypot(x2 - x1, y2 - y1);
    const touches = segs.some(s => Math.min(x1, x2) <= Math.max(s.x1, s.x2) + s.half && Math.max(x1, x2) >= Math.min(s.x1, s.x2) - s.half
      && Math.min(y1, y2) <= Math.max(s.y1, s.y2) + s.half && Math.max(y1, y2) >= Math.min(s.y1, s.y2) - s.half);
    const n = touches ? Math.max(1, Math.ceil(len / STEP)) : 1;
    for (let k = 0; k < n; k++) out.push([x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n]);
  }
  return out;
}
// tira os pontos que ficaram em linha reta (as janelas das fachadas medem-se parede a parede)
function simplify(ring, open) {
  const P = ring.map((p, i) => ({p, a: open ? open[i] : null}));
  let i = 0;
  while (P.length > 3 && i < P.length) {
    const prev = P[(i - 1 + P.length) % P.length], cur = P[i], next = P[(i + 1) % P.length];
    const [ax, ay] = prev.p, [bx, by] = cur.p, [cx, cy] = next.p, L = Math.hypot(cx - ax, cy - ay) || 1;
    const off = Math.abs((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / L;
    const same = (prev.a == null) === (cur.a == null) && (prev.a == null || Math.abs(prev.a - cur.a) < 0.3);
    if (off < 0.08 && same && (bx - ax) * (cx - bx) + (by - ay) * (cy - by) >= 0) P.splice(i, 1);
    else i++;
  }
  return {ring: P.map(q => q.p), open: open ? P.map(q => q.a) : null};
}
// quanto do eixo das ruas passa dentro do edifício (m), e que troços
function through(rings, segs) {
  let total = 0; const hit = [];
  for (const s of segs) {
    const len = Math.hypot(s.x2 - s.x1, s.y2 - s.y1), n = Math.max(1, Math.ceil(len / 1));
    let inside = 0;
    for (let k = 0; k < n; k++) {
      const t = (k + 0.5) / n;
      if (insideRings(s.x1 + (s.x2 - s.x1) * t, s.y1 + (s.y2 - s.y1) * t, rings)) inside += len / n;
    }
    if (inside > 0) { total += inside; hit.push(s); }
  }
  return {total, hit};
}
// as paredes de um lado e do outro da passagem (só dentro da pegada do edifício e fora de outras ruas)
function jambs(rings, hit, segs) {
  const out = [];
  for (const s of hit) {
    const len = Math.hypot(s.x2 - s.x1, s.y2 - s.y1); if (len < 0.5) continue;
    const ux = (s.x2 - s.x1) / len, uy = (s.y2 - s.y1) / len, n = Math.ceil(len / 1.5);
    for (const side of [-1, 1]) {
      const at = k => { const d = len * k / n; return [s.x1 + ux * d - uy * s.half * side, s.y1 + uy * d + ux * s.half * side, s.z1 + (s.z2 - s.z1) * k / n]; };
      let run = null;
      const flush = () => { if (run) out.push({a: run[0], b: run[1], side}); run = null; };
      for (let k = 0; k < n; k++) {
        const a = at(k), b = at(k + 1), mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
        const other = segs.some(o => o !== s && segDist(mx, my, o).d < o.half - 0.15);
        if (insideRings(mx, my, rings) && !other) run = run ? [run[0], b] : [a, b];
        else flush();
      }
      flush();
    }
  }
  return out;
}

// Os edifícios sem nada em cima das ruas. `Z(x, y)` é a cota do chão. Cada edifício que ficar igual sai tal e qual;
// os de passagem levam `pass`: {open: [por anel, por parede, a cota de baixo da parede ou null], ceil, jambs}.
export function openCorridors(blds, roads, Z) {
  const C = corridors(roads), out = [];
  for (const b of blds) {
    const outer = b.rings[0], [x0, y0, x1, y1] = bbox(outer);
    let segs = C.near(x0, y0, x1, y1);
    if (!segs.length) { out.push(b); continue; }
    let base = Infinity, high = -Infinity;
    for (const [x, y] of outer) { const z = Z(x, y); base = Math.min(base, z); high = Math.max(high, z); }
    const top = Math.max(high + 2.5, base + b.h);                            // como se desenha
    // só as ruas à altura do edifício: os viadutos passam por cima e os túneis por baixo
    segs = segs.map(s => clip(s, x0, y0, x1, y1))
      .filter(s => s && Math.max(s.z1, s.z2) < top - 1 && Math.min(s.z1, s.z2) > base - 7);
    if (!segs.length) { out.push(b); continue; }
    const through_ = through(b.rings, segs);
    const dense = b.rings.map(r => densify(r, segs));
    const grazes = dense.some(r => r.some(([x, y]) => worst(x, y, segs)));
    if (!grazes && through_.total <= 0) { out.push(b); continue; }
    if (through_.total <= 1.5) {                                             // raspa: chega as paredes para fora
      let cx = 0, cy = 0; for (const [x, y] of outer) { cx += x / outer.length; cy += y / outer.length; }
      const rings = dense.map(r => simplify(r.map(([x, y]) => {
        for (let pass = 0; pass < 3; pass++) {
          const w = worst(x, y, segs); if (!w) break;
          let dx = x - w.x, dy = y - w.y;
          if (w.d < 0.05) { dx = cx - w.x; dy = cy - w.y; }
          const L = Math.hypot(dx, dy) || 1;
          x = w.x + dx / L * w.s.half; y = w.y + dy / L * w.s.half;
        }
        return [x, y];
      })).ring);
      if (area(rings[0]) >= 6) out.push({...b, rings});
      continue;
    }
    if (b.h < 5 || area(outer) < 60) continue;                               // um barracão no meio da rua: fora
    const rings = [], open = [];
    let ceil = -Infinity;
    for (const r of dense) {
      const low = r.map(([x, y], i) => {
        const [x2, y2] = r[(i + 1) % r.length], w = worst((x + x2) / 2, (y + y2) / 2, segs);
        if (!w) return null;
        ceil = Math.max(ceil, w.z + CLEAR_M);
        return Math.round((w.z + CLEAR_M) * 10) / 10;
      });
      const s = simplify(r, low);
      rings.push(s.ring); open.push(s.open);
    }
    for (const s of through_.hit) ceil = Math.max(ceil, Math.max(s.z1, s.z2) + CLEAR_M);
    out.push({...b, rings, pass: {open, ceil, jambs: jambs(rings, through_.hit, segs)}});
  }
  return out;
}

// onde há edifício: {rings, top, low (cota de baixo nas passagens)}
export class Solids {
  constructor(list, roads) {
    this.C = corridors(roads);
    this.near = hash(list, s => bbox(s.rings[0]));
  }
  // o ponto (x, y) à altura z está dentro de um edifício? (debaixo do arco de uma passagem, não)
  at(x, y, z) {
    for (const s of this.near(x, y, x, y)) {
      if (z >= s.top || !insideRings(x, y, s.rings)) continue;
      if (s.ceil != null && z < s.ceil && worst(x, y, this.C.near(x, y, x, y))) continue;
      return true;
    }
    return false;
  }
  // de (ax, ay, az) para (bx, by, bz): a fração do caminho que está livre (1 = tudo)
  clear(a, b, step = 0.5) {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.ceil(len / step));
    let out = false;                             // o atleta colado a uma parede não conta: só o que vem depois
    for (let k = 1; k <= n; k++) {
      const t = k / n;
      const hit = this.at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t);
      if (hit && (out || t * len > 1)) return (k - 1) / n;
      out ||= !hit;
    }
    return 1;
  }
}
