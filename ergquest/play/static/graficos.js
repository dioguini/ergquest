// Os gráficos do mundo do ErgQuest: três estilos (Realista, Ilustrado e Retro), a qualidade, a hora do dia, o tempo e o céu.
//
// O jogo (jogo.html) pede a `Graphics` a cena, o renderer e, para cada pedaço de mapa, o grupo com o terreno,
// as ruas, os passeios, os edifícios, as árvores e os adereços. Tudo é gerado aqui, sem imagens de fora:
// as texturas (calçada, asfalto, telha, fachadas, azulejos) são desenhadas num canvas quando o jogo abre.
import * as THREE from "three";
import {openCorridors, Solids} from "./paredes.js";
import {Post} from "./imagem.js";
import {Forest} from "./arvores.js";
import {carGeometries, CAR_COLORS} from "./carros.js";
import {upperFloors, streetFloor, facadeMaterial, balconyGeometry, ironTexture, BALCONIES, BAYS, FLOORS} from "./fachadas.js";

// mundo: x = este, y = altitude, z = −norte
export const W = (x, y, z) => new THREE.Vector3(x, z, -y);
export function rand(seed) { let s = seed >>> 0 || 1; return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296; }
const srgb = hex => new THREE.Color(hex);                               // as cores escrevem-se em sRGB (#rrggbb)
const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// ------------------------------------------------------------------ geometria partilhada pelos dois estilos
export function ribbon(points, width, lift, out) {
  // uma fita ao longo da polilinha (pontos [x, y, z]) com a largura dada
  for (let k = 0; k < points.length - 1; k++) {
    const [x1, y1, z1] = points[k], [x2, y2, z2] = points[k + 1];
    const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1, nx = -dy / L * width / 2, ny = dx / L * width / 2;
    const q = [[x1 + nx, y1 + ny, z1], [x1 - nx, y1 - ny, z1], [x2 + nx, y2 + ny, z2], [x2 - nx, y2 - ny, z2]];
    const v = q.map(([x, y, z]) => [x, z + lift, -y]);
    out.push(...v[0], ...v[1], ...v[2], ...v[2], ...v[1], ...v[3]);
  }
}

// o terreno é um modelo de 60 m: debaixo das ruas rebaixa-se, para não as tapar
export function carved(p, roads) {
  const hs = Float32Array.from(p.dm, v => v / 10);
  const put = (x, y, z) => {
    const fi = (x - p.x0) / p.step, fj = (y - p.y0) / p.step;
    for (let j = Math.floor(fj) - 1; j <= Math.ceil(fj) + 1; j++) for (let i = Math.floor(fi) - 1; i <= Math.ceil(fi) + 1; i++) {
      if (i < 0 || j < 0 || i >= p.nx || j >= p.ny) continue;
      const d = Math.hypot(i - fi, j - fj) * p.step;
      if (d > p.step * 1.6) continue;
      const k = j * p.nx + i, lim = z - 1.2 + Math.max(0, d - p.step * 0.6) * 0.25;
      if (hs[k] > lim && hs[k] > 0.3) hs[k] = Math.max(0.4, lim);
    }
  };
  for (const r of roads) for (let k = 0; k < r.pts.length; k++) {
    const [x, y, z] = r.pts[k]; put(x, y, z);
    if (k + 1 < r.pts.length) {
      const [x2, y2, z2] = r.pts[k + 1], n = Math.floor(Math.hypot(x2 - x, y2 - y) / 25);
      for (let s = 1; s <= n; s++) { const t = s / (n + 1); put(x + (x2 - x) * t, y + (y2 - y) * t, z + (z2 - z) * t); }
    }
  }
  return hs;
}
export function hollowFar(far, near) {
  // onde há terreno fino, o grosso desce (não espreita por cima das ruas)
  const hs = Float32Array.from(far.dm, v => v / 10);
  const nx1 = near.x0 + (near.nx - 1) * near.step, ny1 = near.y0 + (near.ny - 1) * near.step;
  for (let j = 0; j < far.ny; j++) for (let i = 0; i < far.nx; i++) {
    const x = far.x0 + i * far.step, y = far.y0 + j * far.step;
    if (x > near.x0 + far.step && x < nx1 - far.step && y > near.y0 + far.step && y < ny1 - far.step) hs[j * far.nx + i] = Math.min(hs[j * far.nx + i], -8);
  }
  return hs;
}

// edifícios e árvores ao longo das ruas (o mesmo plano nos dois estilos)
const FACADES = [0xf2d27a, 0xe9a68a, 0xf4efe6, 0x9cc3d9, 0xd98c6b, 0xefe3b0, 0xc9b8a6, 0xf6e7c8, 0xb7d3c0];
const NO_HOUSES = new Set(["motorway", "trunk", "serra", "ligação"]);
// onde uma rua entra noutra, a mais estreita toma a altura da mais larga até sair de cima dela, e desfaz a diferença em 10 m
// (senão uma ficava uns centímetros acima da outra, com um degrau no meio do cruzamento)
export function levelJunctions(a) {
  if (a.levelled) return; a.levelled = true;
  const nodes = new Map(), key = p => Math.round(p[0]) + "," + Math.round(p[1]), roads = a.roads.filter(r => r.mode === "road" && r.w && r.pts.length > 1 && r.pts.every(p => Number.isFinite(p[2])));
  for (const r of roads) for (const end of [0, 1]) { const k = key(end ? r.pts[r.pts.length - 1] : r.pts[0]); if (!nodes.has(k)) nodes.set(k, []); nodes.get(k).push([r, end]); }
  for (const l of nodes.values()) {
    if (l.length < 3) continue;
    l.sort((p, q) => q[0].w - p[0].w || (String(p[0].id) < String(q[0].id) ? -1 : 1));
    for (let i = 1; i < l.length; i++) {
      const [r, end] = l[i], pts = end ? [...r.pts].reverse() : r.pts, cum = lengths(pts), L = cum[cum.length - 1]; if (L < 6) continue;
      const over = p => {                                              // a altura da rua principal, se o ponto está mesmo em cima dela
        for (let j = 0; j < i; j++) { const m = l[j][0], q = l[j][1] ? [...m.pts].reverse() : m.pts, lim = m.w / 2 + 0.6; let run = 0;
          for (let k = 0; k + 1 < q.length && run < 25; k++) { const [x1, y1, z1] = q[k], [x2, y2, z2] = q[k + 1], dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1, t = ((p[0] - x1) * dx + (p[1] - y1) * dy) / L2; run += Math.sqrt(L2);
            if (t >= 0 && t <= 1 && Math.hypot(p[0] - x1 - dx * t, p[1] - y1 - dy * t) < lim) return z1 + (z2 - z1) * t; } }
        return null;
      };
      const reach = Math.min(L * 0.48, 26), head = []; let gap = 0, s0 = null;
      for (let s = 0; s < reach; s += 1.5) {
        const c = s === 0 ? pts[0] : sub(pts, cum, 0, s).at(-1), z = s < 14 ? over(c) : null;
        if (z !== null) { head.push([c[0], c[1], z]); gap = z - c[2]; s0 = s; } else { if (s0 === null) { if (s > 3) break; head.push([...c]); continue; } const k = 1 - smooth(0, 10, s - s0); head.push([c[0], c[1], c[2] + gap * k]); if (k <= 0) break; }
      }
      if (s0 === null || Math.abs(gap) < 0.02) continue;
      const cut = (head.length - 1) * 1.5 + 0.2, rest = pts.filter((_, k) => cum[k] > cut), out = [...head, ...rest]; r.pts = end ? out.reverse() : out;
    }
  }
}
export function plan(a) {
  const segs = new Map(), CELL = 30, key = (i, j) => i * 100003 + j;
  for (const r of a.roads) if (r.w) for (let k = 0; k < r.pts.length - 1; k++) {
    const [x1, y1] = r.pts[k], [x2, y2] = r.pts[k + 1];
    const s = [x1, y1, x2, y2, r.w / 2, r.pts[k][2], r.pts[k + 1][2], r];
    for (let i = Math.floor(Math.min(x1, x2) / CELL) - 1; i <= Math.floor(Math.max(x1, x2) / CELL) + 1; i++)
      for (let j = Math.floor(Math.min(y1, y2) / CELL) - 1; j <= Math.floor(Math.max(y1, y2) / CELL) + 1; j++) {
        const kk = key(i, j); if (!segs.has(kk)) segs.set(kk, []); segs.get(kk).push(s);
      }
  }
  const clear = (x, y, rad) => {
    for (const s of segs.get(key(Math.floor(x / CELL), Math.floor(y / CELL))) || []) {
      const [x1, y1, x2, y2, hw] = s, dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1;
      const t = Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / L2));
      if (Math.hypot(x - x1 - dx * t, y - y1 - dy * t) < hw + rad) return false;
    }
    return true;
  };
  // a rua mais próxima: [distância à berma (negativa em cima da rua), altura]; entre várias coladas, a mais baixa
  const beside = (x, y) => {
    const l = []; let e0 = Infinity, z0 = 0;
    for (const [x1, y1, x2, y2, hw, za, zb] of segs.get(key(Math.floor(x / CELL), Math.floor(y / CELL))) || []) {
      const dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1, t = Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / L2));
      const e = Math.hypot(x - x1 - dx * t, y - y1 - dy * t) - hw, z = za + (zb - za) * t; if (e > 16 || !Number.isFinite(z)) continue; l.push([e, z]); if (e < e0) { e0 = e; z0 = z; }
    }
    if (e0 === Infinity) return null;
    let z = z0; for (const [e, q] of l) if (e < 6 && q < z && q > z0 - 4) z = q;
    return [e0, z];
  };
  // a altura do pavimento em (x, y), para as rodas e os pés assentarem nele; `z` escolhe o nível (pontes); nada fora da rua
  const roadZ = (x, y, z) => {
    let e0 = 1.5, out = null;
    for (const [x1, y1, x2, y2, hw, za, zb] of segs.get(key(Math.floor(x / CELL), Math.floor(y / CELL))) || []) {
      const dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1, t = Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / L2)), q = za + (zb - za) * t;
      const e = Math.max(0, Math.hypot(x - x1 - dx * t, y - y1 - dy * t) - hw); if (!(Math.abs(q - z) < 2.5) || e > e0 || (e === e0 && out !== null && q <= out)) continue; e0 = e; out = q;
    }
    return out;
  };
  // está em cima de outra rua (que não a `self`), ao mesmo nível?
  const onOther = (x, y, z, self) => (segs.get(key(Math.floor(x / CELL), Math.floor(y / CELL))) || []).some(([x1, y1, x2, y2, hw, za, zb, r]) => {
    if (r === self) return false; const dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy || 1, t = Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / L2));
    return Math.hypot(x - x1 - dx * t, y - y1 - dy * t) < hw + (Math.abs(za + (zb - za) * t - z) > 0.3 ? 2.4 : 0.1) && Math.abs(za + (zb - za) * t - z) < 2.5;
  });
  const taken = [];
  const free = (x, y, rad) => { for (const [bx, by, br] of taken) if (Math.hypot(bx - x, by - y) < br + rad) return false; return true; };
  const ground = (x, y) => { const p = a.terrain, i = Math.round((x - p.x0) / p.step), j = Math.round((y - p.y0) / p.step);
    return (i < 0 || j < 0 || i >= p.nx || j >= p.ny) ? 0 : p.dm[j * p.nx + i] / 10; };
  const blds = [], trees = [];
  for (const r of a.roads) {
    if (!r.w || r.mode !== "road" || NO_HOUSES.has(r.hw)) continue;
    const rnd = rand(r.id * 2654435761);
    const city = r.dense >= 30, town = r.dense >= 12;
    for (let k = 0; k < r.pts.length - 1; k++) {
      const [x1, y1, z1] = r.pts[k], [x2, y2, z2] = r.pts[k + 1];
      const L = Math.hypot(x2 - x1, y2 - y1); if (L < 4) continue;
      const ux = (x2 - x1) / L, uy = (y2 - y1) / L, ang = Math.atan2(uy, ux);
      const step = city ? 15 : town ? 26 : 32;
      for (let d = step / 2; d < L; d += step) {
        for (const side of [-1, 1]) {
          const z = z1 + (z2 - z1) * d / L;
          if (city || (town && rnd() < 0.55)) {
            const depth = city ? 11 + rnd() * 6 : 9, wid = city ? step * 0.96 : 9 + rnd() * 3;
            const off = r.w / 2 + 2.5 + depth / 2;
            const x = x1 + ux * d - uy * off * side, y = y1 + uy * d + ux * off * side, rad = Math.min(depth, wid) / 2;
            if (ground(x, y) <= 0.3 || !clear(x, y, rad + 1.5) || !free(x, y, rad * 0.9)) continue;
            taken.push([x, y, rad]);
            const h = city ? 10 + Math.floor(rnd() * 5) * 3.2 : 5 + rnd() * 3;
            blds.push({x, y, z: z - 1.5, w: wid, d: depth, h: h + 1.5, ang, c: FACADES[Math.floor(rnd() * FACADES.length)], city, side});
          } else if (rnd() < 0.5) {
            const off = r.w / 2 + 4 + rnd() * 8, x = x1 + ux * d - uy * off * side, y = y1 + uy * d + ux * off * side;
            if (ground(x, y) <= 0.3 || !clear(x, y, 2.5)) continue;
            trees.push({x, y, z: z - 0.5, s: 0.8 + rnd() * 0.7});
          }
        }
      }
    }
  }
  // as ruas de calçada não têm passeio: o chão ao lado fica à altura delas
  const flat = new Set(), F = 12, fk = (x, y) => Math.floor(x / F) * 100003 + Math.floor(y / F);
  for (const r of a.roads) if (r.w && ROAD_KIND[r.hw] === "calcada") for (let k = 0; k < r.pts.length - 1; k++) {
    const [x1, y1] = r.pts[k], [x2, y2] = r.pts[k + 1], n = Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 6) || 1;
    for (let s = 0; s <= n; s++) for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) flat.add(fk(x1 + (x2 - x1) * s / n + i * F, y1 + (y2 - y1) * s / n + j * F));
  }
  return {blds, trees, clear, beside, roadZ, onOther, free, ground, taken, flat: (x, y) => flat.has(fk(x, y))};
}

// ------------------------------------------------------------------ estilo Ilustrado (cores lisas)
function terrainIlustrado(p, drop, hs) {
  const g = new THREE.BufferGeometry();
  const pos = new Float32Array(p.nx * p.ny * 3), col = new Float32Array(p.nx * p.ny * 3);
  const c = new THREE.Color();
  for (let j = 0; j < p.ny; j++) for (let i = 0; i < p.nx; i++) {
    const k = j * p.nx + i, h = hs ? hs[k] : p.dm[k] / 10;
    pos[k * 3] = p.x0 + i * p.step; pos[k * 3 + 1] = (h <= 0.3 ? -3 : h) - drop; pos[k * 3 + 2] = -(p.y0 + j * p.step);
    if (h <= 0.3) c.setRGB(.17, .38, .52);
    else if (h < 4) c.setRGB(.78, .74, .58);
    else if (h < 60) c.setRGB(.42 + h / 400, .55 + h / 600, .33);
    else if (h < 200) c.setRGB(.36, .5 - (h - 60) / 900, .30);
    else c.setRGB(.45, .42, .36);
    col.set([c.r, c.g, c.b], k * 3);
  }
  g.setIndex(gridIndex(p.nx, p.ny)); g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  g.computeVertexNormals();
  return new THREE.Mesh(g, new THREE.MeshLambertMaterial({vertexColors: true}));
}
function gridIndex(nx, ny) {
  const idx = [];
  for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    const a = j * nx + i, b = a + 1, d = a + nx, e = d + 1;
    idx.push(a, b, d, b, e, d);
  }
  return idx;
}
const ROAD_COLORS = {cycleway: 0x9c4a3c, pedestrian: 0xb9ad98, living_street: 0x9a958c, service: 0x77787a, serra: 0x6f6a5c};
function laneMesh(roads, sport) {
  const lanes = [];                          // faixas de remo e saídas das docas: linha de boias à superfície
  if (sport === "row") for (const r of roads) if (r.mode !== "road")
    ribbon(r.pts.map(([x, y, z]) => [x, y, Math.max(z, 0.2)]), r.ok ? 1.4 : 0.6, 0.06, lanes);
  if (!lanes.length) return null;
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(lanes), 3));
  return new THREE.Mesh(g, new THREE.MeshBasicMaterial({color: 0xe8f4ff, transparent: true, opacity: .35, side: THREE.DoubleSide, depthWrite: false}));
}
function roadsIlustrado(roads) {
  const groups = {};
  for (const r of roads) {
    if (r.mode !== "road" || !r.w) continue;
    const key = r.ok ? (ROAD_COLORS[r.hw] ? r.hw : "road") : "closed";
    (groups[key] ||= []);
    ribbon(r.pts, r.w, 0.35, groups[key]);
  }
  const out = [];
  for (const [key, arr] of Object.entries(groups)) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(arr), 3));
    g.computeVertexNormals();
    const color = key === "road" ? 0x55585e : key === "closed" ? 0x8a8f96 : ROAD_COLORS[key];
    out.push(new THREE.Mesh(g, new THREE.MeshLambertMaterial({color, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2})));
  }
  return out;
}
function sceneryIlustrado({blds, trees}) {
  const out = [], m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), col = new THREE.Color();
  if (blds.length) {
    const body = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial(), blds.length);
    const roof = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial({color: 0xb5543a}), blds.length);
    blds.forEach((b, i) => {
      q.setFromAxisAngle(up, b.ang);
      m4.compose(new THREE.Vector3(b.x, b.z + b.h / 2, -b.y), q, new THREE.Vector3(b.w, b.h, b.d)); body.setMatrixAt(i, m4);
      body.setColorAt(i, col.setHex(b.c));
      m4.compose(new THREE.Vector3(b.x, b.z + b.h + 0.5, -b.y), q, new THREE.Vector3(b.w * 0.98, 1, b.d * 0.98)); roof.setMatrixAt(i, m4);
    });
    out.push(body, roof);
  }
  if (trees.length) {
    const crown = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(2.6, 0), new THREE.MeshLambertMaterial({color: 0x4f7a3a, flatShading: true}), trees.length);
    const trunk = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.25, 0.35, 3, 6), new THREE.MeshLambertMaterial({color: 0x6b4d33}), trees.length);
    trees.forEach((t, i) => {
      m4.compose(new THREE.Vector3(t.x, t.z + 4.2 * t.s, -t.y), q.identity(), new THREE.Vector3(t.s, t.s * 1.2, t.s)); crown.setMatrixAt(i, m4);
      m4.compose(new THREE.Vector3(t.x, t.z + 1.5 * t.s, -t.y), q.identity(), new THREE.Vector3(t.s, t.s, t.s)); trunk.setMatrixAt(i, m4);
    });
    out.push(crown, trunk);
  }
  return out;
}

// ------------------------------------------------------------------ texturas procedimentais (estilo Realista)
function canvas(w, h) { const c = document.createElement("canvas"); c.width = w; c.height = h; return [c, c.getContext("2d")]; }
function tileNoise(n, cells, seed, octaves = 4) {
  // ruído de valor periódico (n×n, repete-se sem costura), valores 0..1
  const out = new Float32Array(n * n);
  let amp = 1, tot = 0;
  for (let o = 0; o < octaves; o++, cells *= 2, amp *= 0.5) {
    const r = rand(seed + o * 7919), lat = new Float32Array(cells * cells).map(() => r());
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const fx = x / n * cells, fy = y / n * cells, ix = Math.floor(fx), iy = Math.floor(fy);
      const tx = fx - ix, ty = fy - iy, sx = tx * tx * (3 - 2 * tx), sy = ty * ty * (3 - 2 * ty);
      const at = (i, j) => lat[((j % cells) * cells) + (i % cells)];
      const v = (at(ix, iy) * (1 - sx) + at(ix + 1, iy) * sx) * (1 - sy) + (at(ix, iy + 1) * (1 - sx) + at(ix + 1, iy + 1) * sx) * sy;
      out[y * n + x] += v * amp;
    }
    tot += amp;
  }
  for (let i = 0; i < out.length; i++) out[i] /= tot;
  return out;
}
function normalFrom(height, w, h, strength) {
  // mapa de normais (tangente) a partir de alturas 0..1, com repetição nas bordas
  const [c, g] = canvas(w, h), img = g.createImageData(w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const at = (i, j) => height[((j + h) % h) * w + ((i + w) % w)];
    const dx = (at(x + 1, y) - at(x - 1, y)) * strength, dy = (at(x, y + 1) - at(x, y - 1)) * strength;
    const L = Math.hypot(dx, dy, 1), k = (y * w + x) * 4;
    img.data[k] = (-dx / L * 0.5 + 0.5) * 255; img.data[k + 1] = (dy / L * 0.5 + 0.5) * 255; img.data[k + 2] = (1 / L * 0.5 + 0.5) * 255; img.data[k + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  return tex(c, false);
}
function tex(c, color = true, repeat = true) {
  const t = new THREE.CanvasTexture(c);
  if (color) t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 4;
  return t;
}
function heightOf(g, w, h) {
  // a altura de um canvas desenhado a cinzento (canal vermelho)
  const d = g.getImageData(0, 0, w, h).data, out = new Float32Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = d[i * 4] / 255;
  return out;
}
const speckle = (g, w, h, n, colors, size, seed) => {
  const r = rand(seed);
  for (let i = 0; i < n; i++) { g.fillStyle = colors[Math.floor(r() * colors.length)]; g.fillRect(r() * w, r() * h, size * (0.5 + r()), size * (0.5 + r())); }
};

function asphaltTextures() {
  const N = 256, [c, g] = canvas(N, N), noise = tileNoise(N, 4, 11, 5), fine = tileNoise(N, 64, 12, 2);
  const img = g.createImageData(N, N);
  for (let i = 0; i < N * N; i++) {
    const v = 104 + (noise[i] - 0.5) * 30 + (fine[i] - 0.5) * 44;
    img.data[i * 4] = v + 2; img.data[i * 4 + 1] = v; img.data[i * 4 + 2] = v - 3; img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  speckle(g, N, N, 900, ["#8f8f8d", "#56575a", "#a8a49b"], 1.2, 13);
  g.strokeStyle = "rgba(48,47,48,.55)"; g.lineWidth = 1.2;                 // fissuras alcatroadas
  const r = rand(17);
  for (let k = 0; k < 5; k++) { g.beginPath(); let x = r() * N, y = r() * N; g.moveTo(x, y);
    for (let s = 0; s < 8; s++) { x += (r() - .5) * 40; y += (r() - .3) * 30; g.lineTo(x, y); } g.stroke(); }
  return {map: tex(c), normalMap: normalFrom(fine, N, N, 1.5)};
}
function calcadaTextures() {
  // calçada portuguesa: pedras de calcário de 5 a 7 cm, assentes à mão (tortas), com areia nas juntas
  const N = 512, K = 25, S = N / K, [c, g] = canvas(N, N), [hc, hg] = canvas(N, N), r = rand(21), sand = tileNoise(N, 32, 22, 3), img = g.createImageData(N, N);
  for (let i = 0; i < N * N; i++) { const v = 118 + (sand[i] - .5) * 70; img.data[i * 4] = v; img.data[i * 4 + 1] = v * .95; img.data[i * 4 + 2] = v * .86; img.data[i * 4 + 3] = 255; }
  g.putImageData(img, 0, 0); hg.fillStyle = "#000"; hg.fillRect(0, 0, N, N);
  for (let j = 0; j < K; j++) for (let i = 0; i < K; i++) {
    const cx = (i + .5 + (j % 2) * .5) * S + (r() - .5) * 4, cy = (j + .5) * S + (r() - .5) * 4, a = (r() - .5) * .3, l = 176 + r() * 52, w = r() < .3 ? 8 : 0;
    const q = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => [x * S * (.40 + r() * .09), y * S * (.40 + r() * .09)]);
    for (const ox of [0, -N, N]) for (const oy of [0, -N, N]) {
      if (cx + ox < -S || cx + ox > N + S || cy + oy < -S || cy + oy > N + S) continue;
      for (const [ctx, col] of [[g, `rgb(${l},${l - 5 - w / 2},${l - 15 - w})`], [hg, "#fff"]]) {
        ctx.save(); ctx.translate(cx + ox, cy + oy); ctx.rotate(a); ctx.lineJoin = "round"; ctx.lineWidth = 3; ctx.beginPath(); q.forEach(([x, y], k) => k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath();
        if (ctx === hg) { const gr = hg.createRadialGradient(0, 0, S * .15, 0, 0, S * .68); gr.addColorStop(0, "#fff"); gr.addColorStop(1, "#4a4a4a"); ctx.fillStyle = gr; } else ctx.fillStyle = ctx.strokeStyle = col;
        ctx.fill(); if (ctx === g) ctx.stroke(); ctx.restore();
      }
    }
  }
  speckle(g, N, N, 5000, ["rgba(120,108,88,.20)", "rgba(255,252,240,.18)", "rgba(70,62,50,.14)"], 2.2, 23);
  return {map: tex(c), normalMap: normalFrom(heightOf(hg, N, N), N, N, 1.5)};
}
function roofTextures() {
  // telha de canudo: colunas de telhas ao longo da pendente, sobrepostas, com cores a variar
  const N = 256, cols = 10, rows = 5, cw = N / cols, rh = N / rows, [c, g] = canvas(N, N), [hc, hg] = canvas(N, N), r = rand(31);
  for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) {
    const x = i * cw, y = j * rh + (i % 2) * rh / 2, hue = 14 + r() * 10, sat = 50 + r() * 15, lig = 38 + r() * 14;
    for (const oy of [0, -N]) {
      const gr = g.createLinearGradient(x, 0, x + cw, 0);
      gr.addColorStop(0, `hsl(${hue},${sat}%,${lig * .55}%)`); gr.addColorStop(.45, `hsl(${hue},${sat}%,${lig * 1.15}%)`); gr.addColorStop(1, `hsl(${hue},${sat}%,${lig * .5}%)`);
      g.fillStyle = gr; g.fillRect(x, y + oy, cw, rh + 2);
      g.fillStyle = "rgba(20,8,4,.35)"; g.fillRect(x, y + oy + rh - 4, cw, 4);   // a sombra da telha de cima
      const hgr = hg.createLinearGradient(x, 0, x + cw, 0);
      hgr.addColorStop(0, "#222"); hgr.addColorStop(.5, "#fff"); hgr.addColorStop(1, "#222");
      hg.fillStyle = hgr; hg.fillRect(x, y + oy, cw, rh + 2);
    }
  }
  speckle(g, N, N, 140, ["rgba(70,80,50,.35)", "rgba(40,30,25,.3)"], 3, 33);   // líquenes e sujidade
  return {map: tex(c), normalMap: normalFrom(heightOf(hg, N, N), N, N, 3)};
}
function groundTexture() {                       // multiplica as cores do terreno: fica em valores lineares
  const N = 256, [c, g] = canvas(N, N), a = tileNoise(N, 4, 41, 6), b = tileNoise(N, 32, 42, 2), img = g.createImageData(N, N);
  for (let i = 0; i < N * N; i++) { const v = 200 + (a[i] - .5) * 70 + (b[i] - .5) * 40; img.data[i * 4] = v; img.data[i * 4 + 1] = v; img.data[i * 4 + 2] = v * .96; img.data[i * 4 + 3] = 255; }
  g.putImageData(img, 0, 0);
  return tex(c, false);
}
function waterNormals() {
  const N = 256, h = tileNoise(N, 8, 51, 4);
  return normalFrom(h, N, N, 6);
}

// o chão (ruas, passeios, praças): a textura segue o mundo (o desenho não muda de rua para rua), a repetição desfaz-se
// misturando duas amostras com um ruído largo, e a cor varia (manchas, remendos, desgaste). `m`: metros por textura
function surface(mat, shared, {m, untile = false, vary = 0.35, patches = 0, worn = 0}) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.macroMap = shared.macro;
    sh.vertexShader = "varying vec3 vWorldP;\n" + sh.vertexShader.replace("#include <project_vertex>", "#include <project_vertex>\n vWorldP = (modelMatrix * vec4(transformed, 1.0)).xyz;");
    const at = (map, ch = "") => untile ? `mix(texture2D(${map}, sUv), texture2D(${map}, sUv * 0.83 + vec2(0.37, 0.71)), sMix)${ch}` : `texture2D(${map}, sUv)${ch}`;
    const fix = c => THREE.ShaderChunk[c].replace(/texture2D\( normalMap, vNormalMapUv \)/g, at("normalMap")).replace(/vNormalMapUv/g, "sUv");
    sh.fragmentShader = "varying vec3 vWorldP; uniform sampler2D macroMap;\n" + sh.fragmentShader
      .replace("#include <map_fragment>", `
      vec2 sUv = vWorldP.xz / ${m.toFixed(3)};
      float sA = texture2D(macroMap, vWorldP.xz * 0.0137).r, sB = texture2D(macroMap, vWorldP.zx * 0.061 + 0.31).r, sMix = smoothstep(0.38, 0.62, sB);
      ${worn ? `if (texture2D(macroMap, vWorldP.xz * 0.9).r * 0.6 + sB * 0.4 < ${worn.toFixed(3)}) discard;` : ""}
      ${mat.map ? `diffuseColor.rgb *= ${at("map", ".rgb")};` : ""}
      diffuseColor.rgb *= 1.0 + ${vary.toFixed(3)} * ((sA - 0.5) + (sB - 0.5) * 0.8);
      ${patches ? `{ vec2 c = floor(vWorldP.xz / vec2(5.3, 7.1)); float q = fract(sin(dot(c, vec2(12.9898, 78.233))) * 43758.5453); vec2 f = fract(vWorldP.xz / vec2(5.3, 7.1));
        float e = step(0.12, f.x) * step(f.x, 0.42 + q * 0.4) * step(0.2, f.y) * step(f.y, 0.5 + q * 0.35); diffuseColor.rgb *= 1.0 - ${patches.toFixed(3)} * e * step(q, 0.16); }` : ""}`)
      .replace("#include <roughnessmap_fragment>", mat.roughnessMap ? `float roughnessFactor = roughness * ${at("roughnessMap", ".g")};` : "float roughnessFactor = roughness * (0.92 + 0.16 * sB);")
      .replace("#include <normal_fragment_begin>", fix("normal_fragment_begin")).replace("#include <normal_fragment_maps>", fix("normal_fragment_maps"));
  };
  mat.customProgramCacheKey = () => ["eq-chao", m, untile, vary, patches, worn].join("/");
  return mat;
}
// ruído largo, para variar a cor das superfícies ao longo de dezenas de metros
function macroTexture() {
  const N = 256, a = tileNoise(N, 3, 81, 6), [c, g] = canvas(N, N), img = g.createImageData(N, N);
  let lo = 1, hi = 0; for (const v of a) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  for (let i = 0; i < N * N; i++) { const v = (a[i] - lo) / (hi - lo) * 255; img.data[i * 4] = img.data[i * 4 + 1] = img.data[i * 4 + 2] = v; img.data[i * 4 + 3] = 255; }
  g.putImageData(img, 0, 0); return tex(c, false);
}
// o grão do reboco (cinzento médio = não muda a cor)
// troca o desenho de uma textura pela fotografia do material (static/tex), quando ela chega; se faltar, fica o desenho
function photo(t, name) {
  const i = new Image(); i.onload = () => { t.dispose(); t.image = i; t.needsUpdate = true; }; i.onerror = () => console.warn("textura em falta:", name);
  i.src = `/static/tex/${name}.webp`; return t;
}
function plasterDetail() {
  const N = 256, a = tileNoise(N, 16, 85, 4), b = tileNoise(N, 64, 86, 2), [c, g] = canvas(N, N), img = g.createImageData(N, N);
  for (let i = 0; i < N * N; i++) { const v = 128 + (a[i] - 0.5) * 90 + (b[i] - 0.5) * 60; img.data[i * 4] = img.data[i * 4 + 1] = img.data[i * 4 + 2] = v; img.data[i * 4 + 3] = 255; }
  g.putImageData(img, 0, 0); return tex(c, false);
}

// ------------------------------------------------------------------ geometria do estilo Realista
function clean(pts) {
  const out = [pts[0]];
  for (let i = 1; i < pts.length; i++) { const p = out[out.length - 1]; if (Math.hypot(pts[i][0] - p[0], pts[i][1] - p[1]) > 0.05) out.push(pts[i]); }
  return out;
}
function lengths(pts) { const c = [0]; for (let i = 1; i < pts.length; i++) c.push(c[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])); return c; }
function sub(pts, cum, s0, s1) {
  // o pedaço da polilinha entre as distâncias s0 e s1 (m)
  const L = cum[cum.length - 1]; s0 = Math.max(0, s0); s1 = Math.min(L, s1);
  if (s1 - s0 < 0.05) return null;
  const at = s => { let i = 1; while (i < cum.length - 1 && cum[i] < s) i++;
    const t = (s - cum[i - 1]) / ((cum[i] - cum[i - 1]) || 1), a = pts[i - 1], b = pts[i];
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; };
  const out = [at(s0)];
  for (let i = 0; i < pts.length; i++) if (cum[i] > s0 && cum[i] < s1) out.push(pts[i]);
  out.push(at(s1));
  return out;
}
// as pontas do passeio, nos cruzamentos, descem até à rua (rampas de 1,2 m) em vez de acabarem num degrau
// os troços de um passeio (à distância `o` do eixo, meia largura `h`) que não caem em cima de outra rua
function offRoads(pts, o, h, self, P) {
  const cum = lengths(pts), L = cum[cum.length - 1], n = Math.max(1, Math.ceil(L / 2.5)), runs = []; let from = null;
  for (let i = 0; i <= n; i++) {
    let bad = i === n;
    if (!bad) { const s = sub(pts, cum, L * i / n, L * (i + 1) / n); if (s && s.length > 1) { const [a, b] = [s[0], s[s.length - 1]], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = -(b[1] - a[1]) / l, ny = (b[0] - a[0]) / l, x = (a[0] + b[0]) / 2, y = (a[1] + b[1]) / 2;
      bad = [o - h * 0.6, o, o + h * 0.8].some(q => P.onOther(x + nx * q, y + ny * q, a[2], self)); } }
    if (!bad && from === null) from = i;
    if (bad && from !== null) { if (from === 0 && i === n) runs.push(pts); else if (i - from > 1) { const s = sub(pts, cum, L * from / n, L * i / n); if (s && s.length > 1) runs.push(s); } from = null; }
  }
  return runs;
}
function ramps(pts, first, last) {
  if (!pts) return pts;
  const cum = lengths(pts), L = cum[cum.length - 1]; if (L < 4) return pts;
  const mid = sub(pts, cum, first ? 1.2 : 0, last ? L - 1.2 : L), low = p => [p[0], p[1], p[2] - 0.13];
  return [...(first ? [low(pts[0])] : []), ...mid, ...(last ? [low(pts[pts.length - 1])] : [])];
}
function miters(pts) {
  // a normal à esquerda em cada vértice (com mitra limitada), para as fitas não terem buracos nas curvas
  const n = pts.length, out = [];
  const nrm = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1; return [-dy / L, dx / L]; };
  for (let i = 0; i < n; i++) {
    const n1 = i > 0 ? nrm(pts[i - 1], pts[i]) : nrm(pts[0], pts[1]), n2 = i < n - 1 ? nrm(pts[i], pts[i + 1]) : n1;
    let mx = n1[0] + n2[0], my = n1[1] + n2[1]; const L = Math.hypot(mx, my);
    if (L < 1e-6) { out.push(n1); continue; }
    mx /= L; my /= L; const c = Math.max(0.5, mx * n1[0] + my * n1[1]);
    out.push([mx / c, my / c]);
  }
  return out;
}
// a superfície do rio: anéis finos perto do centro e largos ao longe (um só quadrado de 40 km perdia a precisão ao pé do barco)
function waterDisc(R) {
  const N = 48, rs = [0]; for (let r = 3; r < R; r *= 1.45) rs.push(r); rs.push(R);
  const pos = [], idx = []; for (const r of rs) for (let i = 0; i < N; i++) { const a = i / N * Math.PI * 2; pos.push(r * Math.cos(a), r * Math.sin(a), 0); }
  for (let k = 0; k + 1 < rs.length; k++) for (let i = 0; i < N; i++) { const a = k * N + i, b = k * N + (i + 1) % N, c = a + N, d = b + N; if (k) idx.push(a, c, b); idx.push(b, c, d); }
  const g = new THREE.BufferGeometry(), n = pos.length / 3; g.setIndex(idx); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(Array.from({length: n * 3}, (_, i) => i % 3 === 2 ? 1 : 0), 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(Array.from({length: n * 2}, (_, i) => pos[(i >> 1) * 3 + (i & 1)] / 24), 2)); return g;
}
class Buf {
  // fitas e paredes ao longo de polilinhas, com UV em metros
  constructor() { this.pos = []; this.uv = []; this.idx = []; this.n = 0; }
  band(pts, o1, o2, lift, us = 1, vs = 1) {
    if (!pts || pts.length < 2) return;
    const m = miters(pts), base = this.n; let d = 0;
    for (let i = 0; i < pts.length; i++) {
      if (i) d += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      const [x, y, z] = pts[i], [nx, ny] = m[i];
      for (const o of [o1, o2]) { this.pos.push(x + nx * o, z + lift, -(y + ny * o)); this.uv.push(o / us, d / vs); }
      if (i) { const k = base + (i - 1) * 2; this.idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
    }
    this.n += pts.length * 2;
  }
  wall(pts, o, z1, z2, us = 1, vs = 1) {
    if (!pts || pts.length < 2) return;
    const m = miters(pts), base = this.n; let d = 0;
    for (let i = 0; i < pts.length; i++) {
      if (i) d += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      const [x, y, z] = pts[i], [nx, ny] = m[i], X = x + nx * o, Y = -(y + ny * o);
      this.pos.push(X, z + z1, Y, X, z + z2, Y); this.uv.push(d / us, 0, d / us, (z2 - z1) / vs);
      if (i) { const k = base + (i - 1) * 2; this.idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
    }
    this.n += pts.length * 2;
  }
  mesh(mat) {
    if (!this.n) return null;
    const g = new THREE.BufferGeometry();
    g.setIndex(this.idx); g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    g.computeVertexNormals();
    const m = new THREE.Mesh(g, mat); m.receiveShadow = true; return m;
  }
}
class Tris {
  // triângulos soltos com normal, UV e cor (edifícios e telhados)
  constructor() { this.pos = []; this.nrm = []; this.uv = []; this.col = []; }
  tri(a, b, c, ua, ub, uc, color) {
    const e1 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], e2 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    let n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
    const L = Math.hypot(...n) || 1; n = n.map(v => v / L);
    for (const [p, u] of [[a, ua], [b, ub], [c, uc]]) { this.pos.push(...p); this.nrm.push(...n); this.uv.push(...u); this.col.push(color.r, color.g, color.b); }
  }
  quad(a, b, c, d, ua, ub, uc, ud, color) { this.tri(a, b, c, ua, ub, uc, color); this.tri(a, c, d, ua, uc, ud, color); }
  mesh(mat) {
    if (!this.pos.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(this.nrm, 3));
    g.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2)); g.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    const m = new THREE.Mesh(g, mat); m.castShadow = true; m.receiveShadow = true; return m;
  }
}

const PALETTE = {                                                          // as cores de Lisboa (tinta já batida pelo sol)
  pombalino: ["#dcc28e", "#e6d6b0", "#d9b5a4", "#cf9f86", "#ebe5d9", "#e4d8bf", "#c3ced1", "#c6cfbf", "#cbb9a0", "#e0c194", "#e2d5d0", "#d3c49a", "#efeae0", "#e8dfcd"],
  azulejo: ["#6d8db8", "#6b86ad", "#7ba394", "#cdb779", "#8fa6c6", "#8b8399"],
  moderno: ["#e6e2d9", "#d6d2c8", "#c6c1b6", "#e5dfd0", "#bfc2c1", "#d9cfbd"],
  telha: ["#ffffff", "#f2ddd0", "#e0c2b0", "#f8e8dc", "#d8b4a0"],
  reboco: ["#e6dfce", "#ddd3bf", "#ebe7de", "#d3cab8", "#ddceb3", "#cfc4b0"],
};
const ROAD_KIND = {cycleway: "ciclovia", pedestrian: "calcada", living_street: "calcada", service: "servico", serra: "terra"};
const MARKED = new Set(["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "ligação"]);
const SIDEWALK_NOT = new Set(["motorway", "trunk", "serra", "ligação", "cycleway", "pedestrian", "living_street", "service"]);

// ------------------------------------------------------------------ céu e atmosfera
const SKY_VERT = `varying vec3 vDir;
void main() { vDir = position; vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position = p.xyww; }`;
const SKY_FRAG = `uniform vec3 zenith; uniform vec3 horizon; uniform vec3 ground; uniform vec3 sunColor; uniform vec3 sunDir;
uniform float sunDisc; uniform float night; uniform float envMode; varying vec3 vDir;
uniform float cover; uniform float grey; uniform vec3 greyCol; uniform vec3 cloudCol; uniform vec2 wind;
float hash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float h2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float n2(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h2(i), h2(i + vec2(1.0, 0.0)), f.x), mix(h2(i + vec2(0.0, 1.0)), h2(i + vec2(1.0, 1.0)), f.x), f.y); }
float fbm(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { v += a * n2(p); p = p * 2.03 + vec2(1.7, 9.2); a *= 0.5; } return v; }
void main() {
  vec3 d = normalize(vDir); float h = d.y;
  vec3 col = mix(horizon, zenith, pow(clamp(h, 0.0, 1.0), 0.5));
  if (h < 0.0) col = mix(horizon, ground, envMode * clamp(-h * 5.0, 0.0, 1.0));
  col = mix(col, greyCol, grey);                                     // céu encoberto
  float s = max(dot(d, sunDir), 0.0), clear = 1.0 - grey;
  col += sunColor * (pow(s, 6.0) * 0.18 + pow(s, 48.0) * 0.35) * (1.0 - night) * clear;
  float k = 0.0;
  if (cover > 0.01 && h > 0.0) {                                    // nuvens: ruído num plano alto, levado pelo vento
    vec2 uv = d.xz / (h + 0.12) * 1.4 + wind;
    float c = fbm(uv);
    k = smoothstep(1.0 - cover * 0.95, 1.25 - cover * 0.95, c) * smoothstep(0.0, 0.1, h);
    vec3 cc = cloudCol * (1.0 - 0.35 * smoothstep(0.55, 0.95, c)) + sunColor * pow(s, 5.0) * 0.35 * (1.0 - night) * clear;
    col = mix(col, cc, k * 0.94);
  }
  col += sunColor * smoothstep(0.99955, 0.9998, s) * sunDisc * (1.0 - k) * clear;
  if (night > 0.01 && h > 0.02 && envMode < 0.5) { vec3 q = floor(d * 420.0); float st = step(0.9982, hash(q)); col += vec3(st * night * (0.4 + 0.6 * hash(q + 3.1))) * (1.0 - k) * clear; }
  gl_FragColor = vec4(col, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;
// a atmosfera conforme a altura do sol (graus): céu, horizonte, cor e força do sol, luz ambiente, neblina, exposição, noite
const ATM = [
  [-14, "#05080f", "#141c33", "#9db4ff", 0.42, 0.16, 0.00050, 2.6, 1.0],
  [-6, "#141b34", "#3a3d58", "#9db4ff", 0.35, 0.20, 0.00050, 2.3, 0.85],
  [-1.5, "#324470", "#c98a6c", "#ff9a62", 0.9, 0.30, 0.00055, 2.0, 0.25],
  [3, "#4f6a98", "#e2ab84", "#ffab70", 4.2, 0.35, 0.00052, 1.72, 0.0],
  [10, "#557aad", "#e3cdb4", "#ffd0a0", 6.4, 0.35, 0.00042, 1.48, 0.0],
  [25, "#4c7ab4", "#cfdae3", "#ffe9cf", 7.6, 0.35, 0.00034, 1.32, 0.0],
  [60, "#4377b8", "#c6d6e4", "#fff4e4", 8.4, 0.35, 0.00030, 1.18, 0.0],
];
function atmosphere(el) {
  let i = 0; while (i < ATM.length - 2 && el > ATM[i + 1][0]) i++;
  const a = ATM[i], b = ATM[i + 1], t = Math.max(0, Math.min(1, (el - a[0]) / (b[0] - a[0])));
  const col = k => new THREE.Color(a[k]).lerp(new THREE.Color(b[k]), t);
  const num = k => a[k] + (b[k] - a[k]) * t;
  return {zenith: col(1), horizon: col(2), sun: col(3), sunI: num(4), hemiI: num(5), fog: num(6), exposure: num(7), night: num(8)};
}
// o sol de Lisboa (38,7° N, 9,14° O) a uma hora do relógio
export function sunAt(date) {
  const lat = 38.72 * Math.PI / 180, doy = Math.floor((date - new Date(date.getFullYear(), 0, 0)) / 864e5);
  const decl = -23.44 * Math.PI / 180 * Math.cos(2 * Math.PI / 365 * (doy + 10));
  const utc = date.getUTCHours() + date.getUTCMinutes() / 60, solar = utc - 9.14 / 15;   // hora solar
  const ha = (solar - 12) * 15 * Math.PI / 180;
  const sinEl = Math.sin(lat) * Math.sin(decl) + Math.cos(lat) * Math.cos(decl) * Math.cos(ha), el = Math.asin(sinEl);
  let az = Math.acos(Math.max(-1, Math.min(1, (Math.sin(decl) - Math.sin(el) * Math.sin(lat)) / (Math.cos(el) * Math.cos(lat)))));
  if (ha > 0) az = 2 * Math.PI - az;                                           // azimute a partir do norte, sentido horário
  return {el: el * 180 / Math.PI, az: az * 180 / Math.PI};
}
const HOURS = {manha: {el: 18, az: 105}, meio_dia: {el: 62, az: 180}, tarde: {el: 30, az: 245}, por_do_sol: {el: 2.5, az: 292}, noite: {el: -20, az: 300}};
// o tempo: nuvens (cobertura), céu cinzento, neblina (multiplica a densidade), chuva e chão molhado
const WEATHER = {
  limpo: {cover: 0.08, grey: 0, fog: 1, rain: 0, wet: 0},
  nuvens: {cover: 0.42, grey: 0.05, fog: 1.1, rain: 0, wet: 0},
  nublado: {cover: 0.85, grey: 0.55, fog: 1.7, rain: 0, wet: 0},
  chuva: {cover: 1, grey: 0.82, fog: 3, rain: 1, wet: 1},
  nevoeiro: {cover: 0.6, grey: 0.7, fog: 10, rain: 0, wet: 0.35},
};
const STYLES = ["realista", "ilustrado", "retro"];
const RETRO_LINES = 200;                                   // o retro desenha a cena com esta altura em píxeis
const RAIN_DROPS = {muito_baixa: 1200, baixa: 2500, media: 5000, alta: 9000};
// a cidade ao longe (caixas por célula de 50 m, depois dos edifícios verdadeiros) e a distância a que cada
// bloco de 300 m de edifícios passa à versão simples (paredes lisas e telhados, uma só malha)
const FAR_M = {muito_baixa: 1500, baixa: 2200, media: 3000, alta: 4000};
const LOD_M = {muito_baixa: 160, baixa: 260, media: 420, alta: 620};

const QUALITY = {
  muito_baixa: {pr: 0.6, shadow: 0, extent: 0, soft: false, aniso: 1, post: null},
  baixa: {pr: 0.85, shadow: 0, extent: 0, soft: false, aniso: 2, post: null},
  media: {pr: 1.25, shadow: 2048, extent: 80, soft: false, aniso: 4, post: {msaa: 4, ao: 8}},
  alta: {pr: 2, shadow: 4096, extent: 125, soft: true, aniso: 8, post: {msaa: 4, ao: 14}},
};
const LEVELS = ["muito_baixa", "baixa", "media", "alta"];
const LEVEL_NAME = {muito_baixa: "muito baixa", baixa: "baixa", media: "média", alta: "alta"};
const BG_INDOOR = new THREE.Color(0x1c222b);
// candeeiros, carros e árvores só até esta distância do centro do pedaço (ao longe não se veem); conforme a qualidade
const PROPS_M = {muito_baixa: 300, baixa: 450, media: 700, alta: 950};
const SKY_FLAT = new THREE.Color(0x9ec9ea), GREY_FLAT = new THREE.Color(0xa3abb3), WHITE = new THREE.Color(1, 1, 1);

// ------------------------------------------------------------------ chuva e estilo Retro
// as gotas: traços que caem numa caixa de 60 × 36 × 60 m que anda com a câmara (tudo no shader, sem contas por imagem)
const RAIN_VERT = `attribute float tip; uniform float time; uniform vec3 center; uniform vec2 slant; varying float vT;
void main() {
  const float B = 60.0, H = 36.0;
  vec3 p = position; float sp = 8.0 + 4.0 * fract(p.x * 13.17 + p.z * 7.31);
  vec3 w = vec3(center.x + mod(p.x - center.x, B) - 0.5 * B, center.y - 0.4 * H + mod(p.y - time * sp, H), center.z + mod(p.z - center.z, B) - 0.5 * B);
  w += vec3(slant.x, 1.0, slant.y) * tip * 0.07 * sp;
  vT = tip;
  gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.0);
}`;
const RAIN_FRAG = `uniform vec3 color; uniform float alpha; varying float vT;
void main() { gl_FragColor = vec4(color, alpha * (0.3 + 0.7 * vT));
  #include <colorspace_fragment>
}`;
function rainMesh() {
  const n = RAIN_DROPS.alta, pos = new Float32Array(n * 6), tip = new Float32Array(n * 2), r = rand(4242);
  for (let i = 0; i < n; i++) { const x = r() * 60, y = r() * 36, z = r() * 60; pos.set([x, y, z, x, y, z], i * 6); tip[i * 2 + 1] = 1; }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("tip", new THREE.BufferAttribute(tip, 1));
  const m = new THREE.ShaderMaterial({vertexShader: RAIN_VERT, fragmentShader: RAIN_FRAG, transparent: true, depthWrite: false,
    uniforms: {time: {value: 0}, center: {value: new THREE.Vector3()}, slant: {value: new THREE.Vector2(0.18, 0.06)}, color: {value: new THREE.Color(0.8, 0.85, 0.9)}, alpha: {value: 0.35}}});
  const l = new THREE.LineSegments(g, m); l.frustumCulled = false; l.visible = false; l.renderOrder = 5;
  return l;
}
// o Retro: cada píxel grande lê o centro da sua célula, faz o tone mapping, passa a sRGB e fica com `levels` tons
// por cor, com pontilhado de Bayer 4×4
const POST_VERT = `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;
const POST_FRAG = `uniform sampler2D tDiffuse; uniform vec2 res; uniform float levels; uniform float exposure; varying vec2 vUv;
vec3 aces(vec3 x) { x *= exposure * 0.6; return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
float b2(vec2 p) { return mod(2.0 * p.x + 3.0 * p.y, 4.0); }
float bayer(vec2 p) { return (4.0 * b2(mod(p, 2.0)) + b2(floor(mod(p, 4.0) / 2.0))) / 16.0; }
void main() {
  vec2 px = floor(vUv * res);
  vec3 c = aces(texture2D(tDiffuse, (px + 0.5) / res).rgb);           // o tone mapping (o render target não o leva)
  c = pow(c, vec3(1.0 / 2.2));
  float l = dot(c, vec3(0.299, 0.587, 0.114)); c = clamp(mix(vec3(l), c, 1.2), 0.0, 1.0);
  c = floor(c * (levels - 1.0) + 0.2 + bayer(px) * 0.6) / (levels - 1.0);
  gl_FragColor = vec4(c, 1.0);
}`;

// ------------------------------------------------------------------ a classe que o jogo usa
export class Graphics {
  constructor(canvasEl, camera) {
    this.camera = camera;
    this.renderer = new THREE.WebGLRenderer({canvas: canvasEl, antialias: true, powerPreference: "high-performance"});
    this.renderer.shadowMap.enabled = true;
    this.scene = new THREE.Scene();
    this.style = "realista"; this.wanted = "auto"; this.level = "media"; this.hour = "tarde"; this.indoor = false;
    this.weather = "nuvens"; this.wx = {...WEATHER.nuvens}; this.wxGoal = {...WEATHER.nuvens}; this._wxT = 0; this._env = null; this._realSeen = false;
    this.notice = () => {};
    this.fps = 0; this._frames = 0; this._acc = 0; this._slow = 0; this._grace = 6; this._clock = 0; this._sunKey = "";
    // luzes
    this.hemi = new THREE.HemisphereLight(0xdfeeff, 0x4a5a3a, 1.1);
    this.sun = new THREE.DirectionalLight(0xfff2dd, 1.6);
    this.sun.shadow.camera.near = 1; this.sun.shadow.camera.far = 2000;
    this.sun.shadow.bias = -0.0004;
    this.scene.add(this.hemi, this.sun, this.sun.target);
    this.lamp = new THREE.SpotLight(0xffe2b0, 0, 70, 0.55, 0.6, 1.2);        // o farol, à noite
    this.scene.add(this.lamp, this.lamp.target);
    // céu
    this.skyMat = new THREE.ShaderMaterial({vertexShader: SKY_VERT, fragmentShader: SKY_FRAG, side: THREE.BackSide, depthWrite: false, depthTest: false,
      uniforms: {zenith: {value: new THREE.Color()}, horizon: {value: new THREE.Color()}, ground: {value: srgb("#3b362f")}, sunColor: {value: new THREE.Color()},
        sunDir: {value: new THREE.Vector3(0, 1, 0)}, sunDisc: {value: 30}, night: {value: 0}, envMode: {value: 0},
        cover: {value: 0}, grey: {value: 0}, greyCol: {value: new THREE.Color()}, cloudCol: {value: new THREE.Color()}, wind: {value: new THREE.Vector2()}}});
    this.sky = new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), this.skyMat);
    this.sky.frustumCulled = false; this.sky.renderOrder = -10; this.scene.add(this.sky);
    this.envMat = this.skyMat.clone(); this.envMat.uniforms = THREE.UniformsUtils.clone(this.skyMat.uniforms); this.envMat.uniforms.envMode.value = 1;
    this.envMat.uniforms.wind = this.skyMat.uniforms.wind;
    this.envMat.uniforms.sunDisc.value = 0;
    this.envScene = new THREE.Scene(); this.envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), this.envMat));
    this.pmrem = new THREE.PMREMGenerator(this.renderer); this.envRT = null;
    // água
    this.waterFlat = new THREE.MeshPhongMaterial({color: 0x2f6f9a, transparent: true, opacity: .92, shininess: 60});
    this.waterReal = null;
    this.water = new THREE.Mesh(waterDisc(20000), this.waterFlat);
    this.water.rotation.x = -Math.PI / 2; this.water.position.y = 0.2; this.scene.add(this.water);
    this.rain = rainMesh(); this.scene.add(this.rain);
    this.mats = null;                                                       // materiais do Realista (criados à primeira)
    this.sunDir = new THREE.Vector3(); this.atm = null;
    this._apply();
  }

  // opções: {graficos_estilo, graficos_qualidade, graficos_hora, graficos_tempo}; devolve true se o mundo tem de ser refeito
  configure(o = {}) {
    const style = STYLES.includes(o.graficos_estilo) ? o.graficos_estilo : "realista";
    const wanted = LEVELS.includes(o.graficos_qualidade) ? o.graficos_qualidade : "auto";
    const hour = o.graficos_hora in HOURS || o.graficos_hora === "real" ? o.graficos_hora : "tarde";
    const weather = o.graficos_tempo in WEATHER || o.graficos_tempo === "real" ? o.graficos_tempo : "nuvens";
    let rebuild = (style === "realista") !== (this.style === "realista");     // o Ilustrado e o Retro usam o mesmo mundo
    if (wanted !== this.wanted) {                                            // outra qualidade: o mundo refaz-se com o novo detalhe
      const level = wanted === "auto" ? "media" : wanted;
      rebuild = rebuild || level !== this.level;
      this.wanted = wanted; this.level = level; this._slow = 0; this._grace = 6;
    }
    if (weather !== this.weather) {                                          // escolhido nas opções: muda já, sem transição
      this.weather = weather; this._realSeen = false;
      if (weather !== "real") { this.wxGoal = {...WEATHER[weather]}; this.wx = {...this.wxGoal}; }
    }
    this.style = style; this.hour = hour;
    this._apply(rebuild);
    return rebuild;
  }
  get isFlat() { return this.style !== "realista"; }
  get realWeather() { return this.weather === "real"; }
  // o tempo real (do servidor, Open-Meteo): a primeira vez muda já; depois, a chuva começa e para aos poucos
  setRealWeather(d) {
    if (this.weather !== "real") return;
    const goal = d && d.ok ? {cover: d.cover, grey: d.grey, fog: d.fog, rain: d.rain, wet: d.wet} : {...WEATHER.nuvens};
    this.wxGoal = goal;
    if (!this._realSeen) { this._realSeen = true; this.wx = {...goal}; this._sky(true); }
  }
  get farRadius() { return FAR_M[this.level]; }
  resize(w, h) { this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); }
  setIndoor(on) { if (this.indoor !== !!on) { this.indoor = !!on; this._apply(); } }
  get qualityName() { return LEVEL_NAME[this.level] + (this.wanted === "auto" ? " (auto)" : ""); }

  _apply(recompile = false) {
    const real = this.style === "realista", Q = QUALITY[this.level], r = this.renderer;
    r.setPixelRatio(this.style === "retro" ? 1 : Q.pr < 1 ? Q.pr : Math.min(devicePixelRatio || 1, Q.pr));
    r.toneMapping = real ? THREE.CustomToneMapping : THREE.NoToneMapping;
    const softType = Q.soft ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap;
    if (r.shadowMap.type !== softType) { r.shadowMap.type = softType; recompile = true; }
    const shadows = real && !this.indoor && Q.shadow > 0;
    const S = this.sun.shadow;
    if (shadows && S.mapSize.x !== Q.shadow) { S.mapSize.set(Q.shadow, Q.shadow); S.map?.dispose(); S.map = null; }
    if (shadows) { const c = S.camera; c.left = c.bottom = -Q.extent; c.right = c.top = Q.extent; c.updateProjectionMatrix(); S.normalBias = 3.4 * Q.extent / Q.shadow; }     // paredes rasantes ao sol: sem riscas
    this.sun.castShadow = shadows;
    if (this.mats) for (const t of this.mats.textures) t.anisotropy = Q.aniso;
    this.water.material = real ? this._waterReal() : this.waterFlat;
    this.sky.visible = this.style !== "ilustrado" && !this.indoor;
    this.water.visible = !this.indoor;
    this._sunKey = ""; this._sky(true);
    if (recompile) this.scene.traverse(o => { const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach(x => { x.needsUpdate = true; }); });
  }

  _sunPos() {
    if (this.hour === "real" || this.weather === "real") return sunAt(new Date());
    return HOURS[this.hour] || HOURS.tarde;
  }
  _sky(force = false) {
    // a luz, o céu, a neblina e o ambiente (reflexos) conforme o estilo, a hora e o tempo
    const real = this.style === "realista", sc = this.scene, wx = this.wx;
    this.rain.visible = !this.indoor && wx.rain > 0.02;
    if (this.indoor) {
      sc.background = BG_INDOOR; sc.fog = new THREE.Fog(BG_INDOOR, 150, 600); sc.environment = real ? this.envRT?.texture || null : null;
      this.hemi.color.set(0xdfeeff); this.hemi.groundColor.set(0x4a5a3a); this.hemi.intensity = 1.1;
      this.sun.color.set(0xfff2dd); this.sun.intensity = 1.6; this.sun.position.set(-400, 900, 300); this.sun.target.position.set(0, 0, 0);
      this.lamp.intensity = 0; this.renderer.toneMappingExposure = 1; this._night = 0; this._nightMats(); this._wetMats();
      return;
    }
    if (this.style === "ilustrado") {
      const bg = SKY_FLAT.clone().lerp(GREY_FLAT, wx.grey);
      sc.background = bg; sc.fog = new THREE.Fog(bg, 600 / wx.fog, 4200 / wx.fog); sc.environment = null;
      this.hemi.color.set(0xdfeeff); this.hemi.groundColor.set(0x4a5a3a); this.hemi.intensity = 1.1 * (1 + 0.25 * wx.grey);
      this.sun.color.set(0xfff2dd); this.sun.intensity = 1.6 * (1 - 0.6 * wx.grey); this.sun.position.set(-400, 900, 300); this.sun.target.position.set(0, 0, 0);
      this.lamp.intensity = 0; this.renderer.toneMappingExposure = 1; this._night = 0; this._nightMats();
      this.rain.material.uniforms.color.value.copy(bg).lerp(WHITE, 0.4);
      return;
    }
    const sp = this._sunPos(), key = sp.el.toFixed(1) + "/" + sp.az.toFixed(1), moved = key !== this._sunKey;
    if (moved || force || !this.atm) { this._sunKey = key; this.atm = atmosphere(sp.el); this._sp = sp; }
    const A = this.atm, S = this._sp;
    const dir = (el, az) => { const e = el * Math.PI / 180, a = az * Math.PI / 180;     // este = +x, norte = −z
      return new THREE.Vector3(Math.cos(e) * Math.sin(a), Math.sin(e), -Math.cos(e) * Math.cos(a)).normalize(); };
    const sunSky = dir(S.el, S.az);
    const lit = S.el > -2 ? dir(Math.max(S.el, 9), S.az) : dir(42, S.az + 160);   // de noite, a lua
    this.sunDir.copy(lit);
    // o cinzento do céu encoberto tem o brilho do horizonte (mais escuro com chuva); as nuvens tomam a cor da luz
    const lum = (A.horizon.r * 0.3 + A.horizon.g * 0.59 + A.horizon.b * 0.11) * (0.95 - 0.3 * wx.rain);
    const grey = new THREE.Color(lum * 0.97, lum, lum * 1.04);
    const cloud = A.horizon.clone().lerp(WHITE, 0.6 * (1 - A.night)).multiplyScalar(1 - 0.55 * A.night).lerp(grey.clone().multiplyScalar(0.85), wx.grey);
    for (const u of [this.skyMat.uniforms, this.envMat.uniforms]) {
      u.zenith.value.copy(A.zenith); u.horizon.value.copy(A.horizon); u.sunColor.value.copy(A.sun);
      u.sunDir.value.copy(sunSky); u.night.value = A.night;
      u.cover.value = wx.cover; u.grey.value = wx.grey; u.greyCol.value.copy(grey); u.cloudCol.value.copy(cloud);
    }
    this.skyMat.uniforms.sunDisc.value = S.el > -1 ? 40 : 0;
    const fogCol = A.horizon.clone().lerp(A.zenith, 0.15).lerp(grey, wx.grey);
    sc.background = fogCol;
    if (sc.fog?.isFogExp2) { sc.fog.color.copy(fogCol); sc.fog.density = A.fog * wx.fog; } else sc.fog = new THREE.FogExp2(fogCol, A.fog * wx.fog);
    // as cores lisas do Retro (Lambert) pedem um pouco mais de luz ambiente
    const sunK = real ? 1 : 0.36, hemiK = real ? 1 : 4.6;
    this.sun.color.copy(A.sun); this.sun.intensity = A.sunI * sunK * (1 - 0.85 * wx.grey);
    this.hemi.color.copy(A.zenith).lerp(WHITE, 0.6 + 0.3 * wx.grey); this.hemi.groundColor.set(srgb("#6b5f50"));
    // a luz que o chão e as fachadas ao sol devolvem às sombras (só no ambiente, não no céu que se vê)
    { const z = this.envMat.uniforms.zenith.value, l = z.r * 0.3 + z.g * 0.59 + z.b * 0.11; z.lerp(new THREE.Color(l * 1.24, l * 1.22, l * 1.16), 0.7); }
    this.envMat.uniforms.ground.value.copy(srgb("#a08e78")).multiply(A.sun).multiplyScalar((0.10 + 0.115 * A.sunI * (1 - 0.7 * wx.grey) * Math.max(0.15, this.sunDir.y)) * (1 - 0.6 * A.night));
    if (!real) this.hemi.groundColor.set(srgb("#c4bcae"));                 // nos estilos lisos a sombra não pode ficar negra
    this.hemi.intensity = A.hemiI * hemiK * (1 + 0.45 * wx.grey);
    this.renderer.toneMappingExposure = real ? A.exposure * (1 + 0.45 * wx.grey) : 0.9 + 0.3 * A.night;
    this._night = A.night;
    this.rain.material.uniforms.color.value.copy(fogCol).lerp(WHITE, 0.35 * (1 - A.night));
    // o ambiente (luz do céu e reflexos) volta a fazer-se quando o sol ou o céu mudam
    const E = this._env;
    if (real && (moved || force || !this.envRT || !E || Math.abs(E.cover - wx.cover) > 0.1 || Math.abs(E.grey - wx.grey) > 0.08)) {
      const old = this.envRT; this.envRT = this.pmrem.fromScene(this.envScene, 0, 0.1, 1000); old?.dispose();
      this._env = {cover: wx.cover, grey: wx.grey};
    }
    sc.environment = real ? this.envRT.texture : null;
    this._nightMats(); this._wetMats();
  }
  _wetMats() {
    // chão molhado: o asfalto e a calçada ficam mais escuros e lisos (refletem o céu)
    const M = this.mats; if (!M) return;
    const w = this.indoor ? 0 : this.wx.wet;
    for (const m of [M.asfalto, M.ciclovia, M.servico, M.fechada, M.terra, M.calcada, M.chao, M.marcas, M.lancil]) {
      const d = m.userData.dry ||= {r: m.roughness, c: m.color.clone()};
      m.roughness = d.r * (1 - 0.7 * w); m.color.copy(d.c).multiplyScalar(1 - 0.3 * w);
    }
  }
  _nightMats() {
    const n = this._night || 0, M = this.mats;
    if (!M) return;
    for (const m of M.windows) m.emissiveIntensity = n * 1.3;
    M.lampHead.emissiveIntensity = 0.2 + n * 3;
    if (this.waterReal) this.waterReal.color.set(n > 0.5 ? "#0c1c2a" : "#1d4a63");
  }

  _waterReal() {
    if (!this.waterReal) {
      const nm = waterNormals();
      const w = this.waterReal = new THREE.MeshStandardMaterial({color: srgb("#25403f"), envMapIntensity: 0.62, roughness: 0.12, metalness: 0, normalMap: nm, normalScale: new THREE.Vector2(0.35, 0.35)});
      // duas ondulações: a fina (que anda com o mapa) e uma mais larga noutra direção; o brilho do sol nasce delas
      this.wave2 = {value: new THREE.Vector2()};
      w.onBeforeCompile = sh => {
        sh.uniforms.wave2 = this.wave2;
        // as ondas ficam presas ao rio (o plano anda com o atleta)
        sh.vertexShader = sh.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\n vNormalMapUv = (modelMatrix * vec4(position, 1.0)).xz / 24.0 + normalMapTransform[2].xy;");
        sh.fragmentShader = "uniform vec2 wave2;\n" + sh.fragmentShader.replace(
          "vec3 mapN = texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0;\n\tmapN.xy *= normalScale;",
          `vec3 n1 = texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0;
          vec3 n2 = texture2D( normalMap, vec2( vNormalMapUv.y, -vNormalMapUv.x ) * 0.31 + wave2 ).xyz * 2.0 - 1.0;
          vec3 mapN = vec3( ( n1.xy + n2.xy * 1.4 ) * normalScale, 1.0 );`);
      };
      w.customProgramCacheKey = () => "eq-water";
    }
    return this.waterReal;
  }
  _materials() {
    if (this.mats) return this.mats;
    const asph = asphaltTextures(), calc = calcadaTextures(), roof = roofTextures(), grass = groundTexture();
    const [rc, rg] = canvas(4, 4); rg.fillStyle = "#a8b08c"; rg.fillRect(0, 0, 4, 4); const relva = photo(tex(rc), "relva");
    photo(asph.map, "asfalto"); photo(asph.normalMap, "asfalto_n"); photo(roof.map, "telha"); photo(roof.normalMap, "telha_n");
    for (const t of [roof.map, roof.normalMap]) t.repeat.set(0.8, 0.64);
    const std = (o) => { const m = new THREE.MeshStandardMaterial({envMapIntensity: 1, ...o}); m.userData.shared = true; return m; };
    const pm = (o) => { const m = new THREE.MeshPhysicalMaterial(o); m.userData.shared = true; return m; };
    const shared = this.shared = {macro: {value: macroTexture()}, detail: {value: photo(plasterDetail(), "reboco")}, relva: {value: relva}}, fine = LEVELS.indexOf(this.level) >= 2, px = fine ? 1 : 0.5;
    const off = k => ({polygonOffset: true, polygonOffsetFactor: k, polygonOffsetUnits: k});
    const road = (color, o = {}, extra = {}) => surface(std({map: asph.map, normalMap: asph.normalMap, normalScale: new THREE.Vector2(0.9, 0.9), color: srgb(color), roughness: 0.95, ...off(-1), ...extra}), shared, {m: 4, untile: true, vary: 0.42, patches: 0.22, ...o});
    const stones = (o = {}) => surface(std({map: calc.map, normalMap: calc.normalMap, normalScale: new THREE.Vector2(0.6, 0.6), color: srgb("#d9d3c6"), roughness: 0.72, ...o}), shared, {m: 1.6, vary: 0.4});
    // o módulo tem 8 vãos × 4 pisos (as UV contam em 4 vãos × 2 pisos) e o rés-do-chão 8 módulos de 4 m
    const fac = (set, ru, rv) => { for (const t of [set.map, set.roughnessMap, set.normalMap, set.emissiveMap]) t.repeat.set(ru, rv);
      return facadeMaterial(std({...set, normalScale: new THREE.Vector2(0.8, 0.8), emissive: new THREE.Color(1, 1, 1), emissiveIntensity: 0, vertexColors: true, roughness: 1, metalness: 0}), shared, fine); };
    const F = {pombalino: upperFloors("pombalino", 61, px), azulejo: upperFloors("azulejo", 62, px), moderno: upperFloors("moderno", 63, px)}, GF = streetFloor(64, px);
    const M = {
      asfalto: road("#ffffff"), ciclovia: road("#b8655a", {patches: 0}), servico: road("#dedad2"), fechada: road("#c9c9c6"), terra: road("#c0a680", {patches: 0}),
      calcada: stones(off(-2)), chao: stones(off(1)),
      relvado: surface(std({map: relva, color: srgb("#8d9a66"), roughness: 1, ...off(1)}), shared, {m: 2.5, untile: true, vary: 0.7}),
      lancil: surface(std({color: srgb("#b3aea3"), roughness: 0.85, side: THREE.DoubleSide}), shared, {m: 1, vary: 0.4}),
      talude: std({color: srgb("#8f887b"), roughness: 1, side: THREE.DoubleSide}),
      marcas: surface(std({color: srgb("#d9d8d2"), roughness: 0.8, ...off(-3)}), shared, {m: 1, vary: 0.3, worn: 0.3}),
      terreno: std({map: grass, vertexColors: true, roughness: 1}),
      fachada: {pombalino: fac(F.pombalino, 0.5, 0.5), azulejo: fac(F.azulejo, 0.5, 0.5), moderno: fac(F.moderno, 0.5, 0.5)},
      res: fac(GF, 1 / 8, 1),
      cantaria: std({color: srgb("#cfc7b7"), roughness: 0.8}),
      ferro: std({color: srgb("#26292b"), roughness: 0.5, metalness: 0.3, alphaMap: ironTexture(), alphaTest: 0.35, side: THREE.DoubleSide}),
      telhado: std({color: srgb("#f2ddd0"), map: roof.map, normalMap: roof.normalMap, vertexColors: true, roughness: 0.82}),
      terraco: std({color: srgb("#b8b2a6"), vertexColors: true, roughness: 0.95}),
      lo: std({vertexColors: true, roughness: 0.92}),                     // edifícios ao longe e a cidade distante
      reboco: std({map: grass, vertexColors: true, roughness: 0.95}),
      poste: std({color: srgb("#22302b"), roughness: 0.5, metalness: 0.6}),
      lampHead: std({color: srgb("#fff3d6"), emissive: srgb("#ffd79a"), emissiveIntensity: 0.2, roughness: 0.3}),
      carro: pm({roughness: 0.42, metalness: 0.35, clearcoat: 1, clearcoatRoughness: 0.04}),
      vidro: std({color: srgb("#14181b"), roughness: 0.04, metalness: 0.1, side: THREE.DoubleSide}),
      detalhe: std({vertexColors: true, roughness: 0.35, metalness: 0.1}),
      roda: std({vertexColors: true, roughness: 0.6, metalness: 0.15}),
    };
    M.windows = [M.fachada.pombalino, M.fachada.azulejo, M.fachada.moderno, M.res];
    M.textures = [asph.map, asph.normalMap, calc.map, calc.normalMap, roof.map, roof.normalMap, grass, relva,
      ...Object.values(F).flatMap(s => [s.map, s.roughnessMap, s.normalMap]), GF.map, GF.roughnessMap, GF.normalMap];
    for (const t of M.textures) t.anisotropy = QUALITY[this.level].aniso;
    // árvores, candeeiros e carros (geometrias partilhadas)
    M.geo = {
      poste: new THREE.CylinderGeometry(0.06, 0.09, 5, 4, 1, true).translate(0, 2.5, 0),
      lanterna: new THREE.CylinderGeometry(0.22, 0.14, 0.55, 6).translate(0, 5.25, 0),
      ...(this._carGeo ||= carGeometries()), longe: (this._carFar ||= carGeometries(true)),
    };
    this.mats = M; this._nightMats(); this._wetMats();
    return M;
  }

  // o grupo de um pedaço do mapa
  get buildingsRadius() { return BUILDINGS_M[this.level]; }
  buildArea(a, {sport = "bike", cut = null, circuit = null} = {}) {
    levelJunctions(a);
    const g = new THREE.Group(), P = plan(a), d = cityData(a), hs = carved(a.terrain, cut || a.roads);
    const under = circuit ? underCircuit(circuit) : () => false;           // as ruas por baixo de um crit de rua não se desenham
    const near = PROPS_M[this.level], bR = BUILDINGS_M[this.level];
    // onde há dados reais da cidade, os edifícios e as árvores inventados dão lugar aos verdadeiros
    let Z = null, extra = [];
    if (d) {
      P.blds = P.blds.filter(b => !d.inside(b.x, b.y)); P.trees = P.trees.filter(t => !d.inside(t.x, t.y));
      Z = groundZ(a, hs);
      const max = SCATTER_MAX[this.level] / (this.isFlat ? 2 : 1);
      extra = realTrees(d, Z, a.cx, a.cy, near + 400, max).filter(t => P.clear(t.x, t.y, t.street ? 0.2 : 1.2) && !under({pts: [[t.x, t.y], [t.x + 0.1, t.y]]}));
      // nada em cima das ruas: as paredes chegam-se para fora e o que a rua atravessa abre um arco
      d.open ||= openCorridors(d.blds.filter(b => Math.hypot(b.rings[0][0][0] - a.cx, b.rings[0][0][1] - a.cy) <= bR + 100), a.roads, Z);
    }
    g.userData.roadZ = P.roadZ;
    g.userData.solids = solidsOf(d ? d.open : [], P.blds, a.roads, Z);
    if (this.isFlat) {
      g.add(terrainIlustrado(a.terrain_far, 1.5, hollowFar(a.terrain_far, a.terrain)));
      g.add(terrainIlustrado(a.terrain, 0.3, hs));
      const lane = laneMesh(a.roads, sport); if (lane) g.add(lane);
      for (const m of roadsIlustrado(a.roads)) g.add(m);
      if (d) { const pv = pavement(d, Z, a.cx, a.cy, near, this._flatMats().chao, P); if (pv) g.add(pv); }
      if (d) for (const m of realBuildings(d.open, Z, this._flatMats(), a.cx, a.cy, bR, a.city.marks, LOD_M[this.level])) g.add(m);
      if (d) { const fb = farBlocks(d, Z, this._flatMats().lo); if (fb) g.add(fb); }
      P.trees.push(...extra);
      for (const m of sceneryIlustrado(P)) g.add(m);
      if (d) for (const m of landmarks(a.city.marks, Z, this._markMats())) g.add(m);
      return g;
    }
    const M = this._materials();
    const urban = urbanMask(a.roads);
    g.add(this._terrain(a.terrain_far, 1.5, hollowFar(a.terrain_far, a.terrain), urban));
    g.add(this._terrain(a.terrain, 0.3, hs, urban, d ? groundMaterial(M.terreno, d, this.shared) : null));
    const lane = laneMesh(a.roads, sport); if (lane) g.add(lane);
    const roads = a.roads.filter(r => !under(r));
    for (const m of this._roads(roads, P)) g.add(m);
    if (d) { const pv = pavement(d, Z, a.cx, a.cy, near, M.chao, P, M.relvado); if (pv) g.add(pv); }
    for (const m of buildings(P.blds, M)) g.add(m);
    if (d) for (const m of realBuildings(d.open, Z, {...M.fachada, reboco: M.reboco, res: M.res, telhado: M.telhado, terraco: M.terraco, lo: M.lo, cantaria: M.cantaria, ferro: M.ferro}, a.cx, a.cy, bR, a.city.marks, LOD_M[this.level], P.clear)) g.add(m);
    if (d) { const fb = farBlocks(d, Z, M.lo); if (fb) g.add(fb); }
    for (const m of trees(P, roads, this.forest ||= new Forest(), a.cx, a.cy, near + 400, extra, d, this.level)) g.add(m);
    if (d) for (const m of landmarks(a.city.marks, Z, this._markMats())) g.add(m);
    for (const m of streetProps(roads, P, M, a.cx, a.cy, near, this.level !== "muito_baixa")) g.add(m);
    return g;
  }
  _markMats() {
    // os materiais dos marcos (no Ilustrado, cores lisas); a treliça da ponte é recortada (vê-se através)
    const key = this.isFlat ? "flat" : "realista";
    if (this.markMats?.key === key) return this.markMats;
    const real = key === "realista", out = {key};
    const mk = (o) => { if (!real) { delete o.roughness; delete o.metalness; }
      const m = real ? new THREE.MeshStandardMaterial({envMapIntensity: 1, roughness: 0.8, ...o}) : new THREE.MeshLambertMaterial(o); m.userData.shared = true; return m; };
    for (const [k, c] of Object.entries(MARK_COLORS)) out[k] = mk({color: srgb(c), ...(k === "ferro" ? {roughness: 0.55, metalness: 0.5} : k === "ponte" ? {roughness: 0.6} : {})});
    out.trelica = mk({color: srgb(MARK_COLORS.ponte), alphaMap: trussTexture(), alphaTest: 0.5, side: THREE.DoubleSide, ...(real ? {roughness: 0.6} : {})});
    return (this.markMats = out);
  }
  _flatMats() {
    // os edifícios reais no estilo Ilustrado: cores lisas
    if (this.flat) return this.flat;
    const L = (o = {}) => { const m = new THREE.MeshLambertMaterial({vertexColors: true, ...o}); m.userData.shared = true; return m; };
    const wall = L();
    return (this.flat = {pombalino: wall, azulejo: wall, moderno: wall, reboco: wall, res: wall, telhado: L({color: 0xb5543a}), terraco: L({color: 0xb8b2a6}), lo: wall,
      chao: L({vertexColors: false, color: 0xb9ad98, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1})});
  }
  dispose(group) {
    group.traverse(o => {
      if (o.isInstancedMesh) o.dispose();                                   // as matrizes das instâncias
      if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose();
      const m = o.material; if (m && !m.userData?.shared) { m.userData?.groundTex?.dispose(); m.dispose(); }
    });
  }

  _terrain(p, drop, hs, urban, mat = null) {
    const M = this.mats, g = new THREE.BufferGeometry(), N = p.nx * p.ny;
    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3), uv = new Float32Array(N * 2);
    const sand = srgb("#cdbf98"), low = srgb("#8a9254"), mid = srgb("#748448"), high = srgb("#8e876d"), city = srgb("#a79f90"), deep = srgb("#2c5d78"), c = new THREE.Color();
    for (let j = 0; j < p.ny; j++) for (let i = 0; i < p.nx; i++) {
      const k = j * p.nx + i, h = hs[k], x = p.x0 + i * p.step, y = p.y0 + j * p.step;
      pos[k * 3] = x; pos[k * 3 + 1] = (h <= 0.3 ? -3 : h) - drop; pos[k * 3 + 2] = -y;
      uv[k * 2] = x / 18; uv[k * 2 + 1] = y / 18;
      if (h <= 0.3) c.copy(deep);
      else if (h < 4) c.copy(sand);
      else { c.copy(low).lerp(mid, smooth(20, 120, h)).lerp(high, smooth(150, 260, h)); c.lerp(city, urban(x, y)); }
      col.set([c.r, c.g, c.b], k * 3);
    }
    g.setIndex(gridIndex(p.nx, p.ny)); g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3)); g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    g.computeVertexNormals();
    const m = new THREE.Mesh(g, mat || M.terreno); m.receiveShadow = true; return m;
  }

  _roads(roads, P) {
    const M = this.mats, bufs = {}, B = k => (bufs[k] ||= new Buf());
    // os cruzamentos: as pontas das arestas com três ou mais ruas
    const node = new Map(), nk = p => Math.round(p[0]) + "," + Math.round(p[1]);
    for (const r of roads) if (r.mode === "road" && r.w) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) {
      const k = nk(p), n = node.get(k) || {deg: 0, w: 0}; n.deg++; n.w = Math.max(n.w, r.w); node.set(k, n);
    }
    const trimAt = p => { const n = node.get(nk(p)); return n && n.deg >= 3 ? n.w / 2 + 0.4 : 0; };
    for (const r of roads) {
      if (r.mode !== "road" || !r.w) continue;
      const pts = clean(r.pts); if (pts.length < 2) continue;
      const cum = lengths(pts), L = cum[cum.length - 1], hw = r.w / 2;
      const kind = !r.ok ? "fechada" : ROAD_KIND[r.hw] || "asfalto";
      const ts = kind === "calcada" ? 1.5 : 4;
      B(kind).band(pts, -hw, hw, 0.35, ts, ts);
      for (const s of [-1, 1]) for (const run of offRoads(pts, s * hw, 0.3, r, P)) B("talude").wall(run, s * hw, -2.2, 0.35, 4, 4);   // nem muretes no meio dos cruzamentos
      const t0 = trimAt(pts[0]), t1 = trimAt(pts[pts.length - 1]);
      if (r.dense >= 12 && !SIDEWALK_NOT.has(r.hw)) {                         // passeios em calçada, com lancil
        const sw = r.dense >= 30 ? 3 : 2.2, sp = ramps(sub(pts, cum, t0, L - t1), t0 > 0, t1 > 0);
        if (sp) for (const s of [-1, 1]) {
          const o1 = s * hw, o2 = s * (hw + sw);
          for (const run of offRoads(sp, (o1 + o2) / 2, sw / 2, r, P)) {      // não passa por cima das outras ruas
            B("calcada").band(run, Math.min(o1, o2), Math.max(o1, o2), 0.5, 1.5, 1.5);
            B("lancil").wall(run, o1, 0.3, 0.5, 1, 1);
            B("talude").wall(run, o2, -2.2, 0.5, 4, 4);
          }
        }
      }
      if (MARKED.has(r.hw) && r.ok && r.w >= 6) {                            // marcas: guias e eixo tracejado
        const mp = sub(pts, cum, t0 + 0.5, L - t1 - 0.5);
        if (mp) for (const s of [-1, 1]) B("marcas").band(mp, s * (hw - 0.45) - 0.07, s * (hw - 0.45) + 0.07, 0.37);
        for (let d = t0 + 2; d < L - t1 - 3; d += 9) B("marcas").band(sub(pts, cum, d, d + 3.5), -0.07, 0.07, 0.37);
      }
      if (r.dense >= 12 && r.ok && r.w >= 5 && MARKED.has(r.hw)) {           // passadeiras junto aos cruzamentos
        for (const [t, a, b] of [[t0, t0 + 1.2, t0 + 4.2], [t1, L - t1 - 4.2, L - t1 - 1.2]]) {
          if (!t || L < t0 + t1 + 12) continue;
          const zp = sub(pts, cum, a, b);
          if (zp) for (let o = -hw + 0.6; o < hw - 0.6; o += 1.0) B("marcas").band(zp, o, o + 0.5, 0.375);
        }
      }
    }
    const out = [];
    for (const [k, b] of Object.entries(bufs)) { const m = b.mesh(M[k]); if (m) out.push(m); }
    return out;
  }

  // por imagem: o céu segue a câmara, as sombras seguem o ciclista, a água ondula, a qualidade adapta-se
  update(dt, focus, heading = 0, riding = false) {
    const real = this.style === "realista";
    this.sky.position.copy(this.camera.position);
    // o tempo: transições, nuvens levadas pelo vento e a chuva à volta da câmara
    this._weatherStep(dt); this.forest?.wind(dt);
    const wind = this.skyMat.uniforms.wind.value; wind.x = (wind.x + dt * 0.0035) % 1000; wind.y = (wind.y + dt * 0.0012) % 1000;
    if (this.rain.visible) {
      const u = this.rain.material.uniforms, k = Math.min(1, this.wx.rain * 1.3);
      u.time.value = (u.time.value + dt) % 3600; u.center.value.copy(this.camera.position); u.alpha.value = 0.4 * k;
      this.rain.geometry.setDrawRange(0, 2 * Math.round(RAIN_DROPS[this.level] * k));
    }
    if (this.style !== "ilustrado" && !this.indoor && (this.hour === "real" || this.weather === "real") && (this._clock += dt) > 30) { this._clock = 0; this._sky(); }
    if (focus) { this.water.position.x = focus.x; this.water.position.z = focus.z; }
    if (real && this.waterReal) { const o = this.waterReal.normalMap.offset; o.x = (o.x + dt * 0.004) % 1; o.y = (o.y + dt * 0.0025) % 1;
      const v = this.wave2.value; v.x = (v.x - dt * 0.0011) % 1; v.y = (v.y + dt * 0.0017) % 1; }
    if (real && !this.indoor && focus) {
      // a câmara das sombras anda com o ciclista, presa à grelha dos texels (sem tremer)
      const Q = QUALITY[this.level], d = this.sunDir, tgt = focus.clone();
      if (Q.shadow) {
        const texel = 2 * Q.extent / Q.shadow, fwd = d.clone().negate();
        const right = new THREE.Vector3(0, 1, 0).cross(fwd).normalize(), up = fwd.clone().cross(right).normalize();
        const a = tgt.dot(right), b = tgt.dot(up);
        tgt.addScaledVector(right, Math.round(a / texel) * texel - a).addScaledVector(up, Math.round(b / texel) * texel - b);
      }
      this.sun.target.position.copy(tgt); this.sun.position.copy(tgt).addScaledVector(d, 800);
      const n = this._night || 0;
      this.lamp.intensity = n > 0.15 ? 220 * n : 0;
      this.lamp.position.copy(focus).add(new THREE.Vector3(0, 1.3, 0));
      this.lamp.target.position.set(focus.x + Math.cos(heading) * 25, focus.y - 1, focus.z - Math.sin(heading) * 25);
    }
    // imagens por segundo e qualidade automática
    this._frames++; this._acc += dt; this._grace -= dt;
    if (this._acc >= 2) {
      this.fps = this._frames / this._acc; this._frames = 0; this._acc = 0;
      if (this.wanted === "auto" && riding && this._grace <= 0 && LEVELS.indexOf(this.level) > 0) {
        this._slow = this.fps < 26 ? this._slow + 1 : 0;
        if (this._slow >= 3) {
          this.level = LEVELS[LEVELS.indexOf(this.level) - 1]; this._slow = 0; this._grace = 8; this._apply();
          this.notice(`🖥 Gráficos: qualidade automática baixou para «${LEVEL_NAME[this.level]}» (${Math.round(this.fps)} imagens/s)`);
        }
      }
    }
  }
  _weatherStep(dt) {
    // o tempo anda para o objetivo em ~25 s (o chão molha-se depressa e seca devagar)
    if (this.indoor) return;
    const g = this.wxGoal, w = this.wx, k = 1 - Math.exp(-dt / 25);
    let changed = 0;
    for (const key of ["cover", "grey", "fog", "rain"]) {
      const d = g[key] - w[key];
      if (Math.abs(d) < 1e-3) { if (d) { w[key] = g[key]; changed += Math.abs(d); } continue; }
      w[key] += d * k; changed += Math.abs(d * k);
    }
    const wetGoal = Math.max(g.wet, w.rain), dw = wetGoal - w.wet;
    if (Math.abs(dw) > 1e-3) { w.wet += dw * (1 - Math.exp(-dt / (dw > 0 ? 40 : 200))); changed += 1e-3; }
    if (changed && (this._wxT += dt) > 0.3) { this._wxT = 0; this._sky(); }
  }
  render() {
    if (this.style !== "retro") {
      const Q = QUALITY[this.level].post;
      if (this.style === "realista" && Q) (this.photo ||= new Post(this.renderer)).render(this.scene, this.camera, Q, this.indoor ? 0 : this._night || 0);
      else { this.photo?.dispose(); this.renderer.setRenderTarget(null); this.renderer.render(this.scene, this.camera); }
      return;
    }
    this.photo?.dispose();
    // Retro: a cena desenha-se pequena (RETRO_LINES de altura) e amplia-se sem suavizar, com cores contadas e pontilhado
    const r = this.renderer, sz = r.getDrawingBufferSize(this._sz ||= new THREE.Vector2());
    const px = Math.max(2, Math.round(sz.y / RETRO_LINES)), w = Math.ceil(sz.x / px), h = Math.ceil(sz.y / px);
    const P = this._post();
    if (!this.rt || this.rt.width !== w || this.rt.height !== h) {
      this.rt?.dispose();
      this.rt = new THREE.WebGLRenderTarget(w, h, {minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, type: THREE.HalfFloatType});
      P.material.uniforms.tDiffuse.value = this.rt.texture; P.material.uniforms.res.value.set(w, h);
    }
    P.material.uniforms.exposure.value = r.toneMappingExposure;
    r.setRenderTarget(this.rt); r.render(this.scene, this.camera);
    r.setRenderTarget(null); r.render(P.scene, P.camera);
  }
  _post() {
    if (this.post) return this.post;
    const material = new THREE.ShaderMaterial({vertexShader: POST_VERT, fragmentShader: POST_FRAG, depthTest: false, depthWrite: false,
      uniforms: {tDiffuse: {value: null}, res: {value: new THREE.Vector2(1, 1)}, levels: {value: 9}, exposure: {value: 1}}});
    const scene = new THREE.Scene(), quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
    quad.frustumCulled = false; scene.add(quad);
    return (this.post = {scene, camera: new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1), material});
  }
  // os recintos ao ar livre: no Realista os materiais passam a PBR e recebem sombras (o original guarda-se para o Ilustrado)
  adoptVenue(group, indoor) {
    const real = this.style === "realista" && !indoor;
    group.traverse(o => {
      if (!o.isMesh) return;
      const orig = o.userData.orig || o.material;
      if (real && orig.isMeshLambertMaterial) {
        o.userData.orig = orig;
        o.material = new THREE.MeshStandardMaterial({color: orig.color, side: orig.side, roughness: 0.85, envMapIntensity: 1,
          polygonOffset: orig.polygonOffset, polygonOffsetFactor: orig.polygonOffsetFactor, polygonOffsetUnits: orig.polygonOffsetUnits});
        o.receiveShadow = true; o.castShadow = o.geometry.type === "BoxGeometry";
      } else if (!real && o.userData.orig) {
        o.material.dispose(); o.material = o.userData.orig; delete o.userData.orig; o.receiveShadow = o.castShadow = false;
      }
    });
  }
  rebuilt() { this._grace = Math.max(this._grace, 4); }
  // os carros que circulam (o trânsito): as mesmas peças dos estacionados; no Ilustrado e no Retro, cores lisas
  carParts() {
    const geo = (this._carGeo ||= carGeometries());
    if (this.isFlat) {
      const L = (c, vertexColors = false) => { const m = new THREE.MeshLambertMaterial({color: c, vertexColors}); m.userData.shared = true; return m; };
      return {geo, mats: (this._carFlat ||= {carro: L(0xffffff), vidro: L(0x1a2027), detalhe: L(0xffffff, true), roda: L(0xffffff, true)})};
    }
    const M = this._materials();
    return {geo, mats: {carro: M.carro, vidro: M.vidro, detalhe: M.detalhe, roda: M.roda}};
  }
}

// ------------------------------------------------------------------ peças do Realista
function urbanMask(roads) {
  // quão "cidade" é cada sítio (para o chão entre os prédios não ser relva)
  const C = 40, grid = new Map(), key = (i, j) => i * 100003 + j;
  for (const r of roads) {
    if (r.mode !== "road" || !(r.dense >= 12)) continue;
    const v = Math.min(1, (r.dense - 8) / 22);
    for (let k = 0; k < r.pts.length; k++) {
      const [x, y] = r.pts[k];
      for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) {
        const kk = key(Math.floor(x / C) + i, Math.floor(y / C) + j), f = v * (1 - Math.hypot(i, j) / 3.2);
        if (f > (grid.get(kk) || 0)) grid.set(kk, f);
      }
    }
  }
  return (x, y) => Math.max(0, grid.get(key(Math.floor(x / C), Math.floor(y / C))) || 0) * 0.85;
}
function underCircuit(c) {
  // uma grelha de 8 m à volta do circuito: a rua conta como "por baixo" se mais de metade dela lá cair
  const C = 8, cells = new Set(), rad = (c.width || 8) / 2 + 2, key = (i, j) => i * 100003 + j, P = c.pts;
  for (let k = 0; k < P.length; k++) {
    const a = P[k], b = P[(k + 1) % P.length], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 4));
    for (let s = 0; s < n; s++) {
      const x = a[0] + (b[0] - a[0]) * s / n, y = a[1] + (b[1] - a[1]) * s / n;
      for (let i = Math.floor((x - rad) / C); i <= Math.floor((x + rad) / C); i++) for (let j = Math.floor((y - rad) / C); j <= Math.floor((y + rad) / C); j++) cells.add(key(i, j));
    }
  }
  return r => {
    let hit = 0, tot = 0;
    for (let k = 0; k < r.pts.length - 1; k++) {
      const a = r.pts[k], b = r.pts[k + 1], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 5));
      for (let s = 0; s < n; s++) { tot++; if (cells.has(key(Math.floor((a[0] + (b[0] - a[0]) * s / n) / C), Math.floor((a[1] + (b[1] - a[1]) * s / n) / C)))) hit++; }
    }
    return tot > 0 && hit / tot > 0.5;
  };
}
function merge(geos) {
  const pos = [], nrm = [], uv = [], withUv = geos.every(g => g.attributes.uv);
  for (const g of geos) { pos.push(...g.attributes.position.array); nrm.push(...g.attributes.normal.array); if (withUv) uv.push(...g.attributes.uv.array); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3));
  if (withUv) g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  return g;
}

function buildings(blds, M) {
  const walls = {pombalino: new Tris(), azulejo: new Tris(), moderno: new Tris()}, ground = new Tris(), roofs = new Tris(), flats = new Tris();
  const col = new THREE.Color(), white = new THREE.Color(1, 1, 1);
  for (const b of blds) {
    const r = rand(Math.floor(b.x * 7.31) ^ Math.floor(b.y * 13.7));
    const roll = r(), kind = b.city ? (roll < 0.24 ? "azulejo" : roll < 0.86 ? "pombalino" : "moderno") : (roll < 0.08 ? "azulejo" : roll < 0.62 ? "pombalino" : "moderno");
    const pal = PALETTE[kind], tint = srgb(pal[Math.floor(r() * pal.length)]), gtint = kind === "azulejo" ? srgb("#e9e3d6") : tint;
    const ux = Math.cos(b.ang), uy = Math.sin(b.ang), vx = -uy, vy = ux, cx = b.x, cy = b.y;
    const C = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, c]) => [cx + ux * a * b.w / 2 + vx * c * b.d / 2, cy + uy * a * b.w / 2 + vy * c * b.d / 2]);
    const zb = b.z, zt = b.z + b.h, zr = b.z + 1.5;                         // base, topo, rua
    const zg = b.city ? Math.min(zr + 4, zt - 2.5) : zb;                    // o rés-do-chão (só na cidade)
    const shift = Math.floor(r() * 8) / 4, gs = Math.floor(r() * 8);
    for (let i = 0; i < 4; i++) {
      const [x1, y1] = C[i], [x2, y2] = C[(i + 1) % 4], len = Math.hypot(x2 - x1, y2 - y1);
      const P = (x, y, z) => [x, z, -y];
      if (zg > zb) {
        const n = Math.max(1, Math.round(len / 4));
        ground.quad(P(x1, y1, zb), P(x2, y2, zb), P(x2, y2, zg), P(x1, y1, zg), [gs + i * 3, 0], [gs + i * 3 + n, 0], [gs + i * 3 + n, (zg - zb) / 5.5], [gs + i * 3, (zg - zb) / 5.5], gtint);
      }
      const nb = Math.max(1, Math.round(len / 3)) / 4, v0 = b.city ? 0 : 0.45 / 6.4;
      const nf = Math.max(1, Math.round((zt - zg) / 3.2)) / 2, vh = b.city ? nf : (zt - zg) / 6.4;
      walls[kind].quad(P(x1, y1, zg), P(x2, y2, zg), P(x2, y2, zt), P(x1, y1, zt), [shift, v0], [shift + nb, v0], [shift + nb, v0 + vh], [shift, v0 + vh], tint);
    }
    if (kind === "moderno") {                                               // terraço com platibanda
      const P = ([x, y]) => [x, zt + 0.02, -y];
      flats.quad(P(C[0]), P(C[1]), P(C[2]), P(C[3]), [0, 0], [1, 0], [1, 1], [0, 1], col.copy(white).multiplyScalar(0.85 + r() * 0.15));
      continue;
    }
    hipRoof(roofs, cx, cy, ux, uy, b.w, b.d, zt, srgb(PALETTE.telha[Math.floor(r() * PALETTE.telha.length)]));   // quatro águas
  }
  const out = [];
  for (const [k, t] of Object.entries(walls)) { const m = t.mesh(M.fachada[k]); if (m) out.push(m); }
  for (const [t, m] of [[ground, M.res], [roofs, M.telhado], [flats, M.terraco]]) { const x = t.mesh(m); if (x) out.push(x); }
  return out;
}

function trees(P, roads, forest, cx, cy, radius, extra = [], city = null, level = "media") {
  // as árvores do plano, as reais e, nas avenidas largas fora dos dados reais, alinhamentos nos passeios
  const near = t => Math.hypot(t.x - cx, t.y - cy) < radius;
  const list = P.trees.filter(near).map(t => ({...t})).concat(extra);
  for (const r of roads) {
    if (r.mode !== "road" || !r.ok || !(r.w >= 10) || !(r.dense >= 12) || SIDEWALK_NOT.has(r.hw)) continue;
    const pts = clean(r.pts), cum = lengths(pts), L = cum[cum.length - 1], rnd = rand(r.id * 97 + 5);
    for (let d = 8; d < L - 8; d += 13) for (const s of [-1, 1]) {
      if (rnd() < 0.25) continue;
      const p = sub(pts, cum, d, d + 0.5); if (!p) continue;
      const [x1, y1, z] = p[0], [x2, y2] = p[p.length - 1], L2 = Math.hypot(x2 - x1, y2 - y1) || 1, nx = -(y2 - y1) / L2, ny = (x2 - x1) / L2;
      const off = s * (r.w / 2 + 1.5), x = x1 + nx * off, y = y1 + ny * off;
      if (!near({x, y}) || city?.inside(x, y) || !P.clear(x, y, 0.8) || !P.free(x, y, 1.0)) continue;
      list.push({x, y, z: z + 0.4, s: 0.55 + rnd() * 0.25, street: true});
    }
  }
  for (const t of list) t.pine = t.pine ?? (!t.street && t.z > 45 && (Math.floor(t.x * 3.1 + t.y * 1.7) & 3) === 0);
  return forest.build(list, level);
}

function streetProps(roads, P, M, cx, cy, radius, withCars = true) {
  // candeeiros nos passeios e carros estacionados nas ruas largas da cidade (só perto: ao longe não se veem)
  const lamps = [], cars = [], near = (x, y) => Math.hypot(x - cx, y - cy) < radius;
  const node = new Map(), nk = p => Math.round(p[0]) + "," + Math.round(p[1]);
  for (const r of roads) if (r.mode === "road" && r.w) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) { const k = nk(p); node.set(k, (node.get(k) || 0) + 1); }
  for (const r of roads) {
    if (r.mode !== "road" || !r.w || !(r.dense >= 12) || SIDEWALK_NOT.has(r.hw)) continue;
    const pts = clean(r.pts), cum = lengths(pts), L = cum[cum.length - 1], rnd = rand(r.id * 131 + 7);
    const j0 = (node.get(nk(pts[0])) || 0) >= 3 ? 12 : 2, j1 = (node.get(nk(pts[pts.length - 1])) || 0) >= 3 ? 12 : 2;
    const at = d => { const p = sub(pts, cum, d, d + 0.6); if (!p) return null; const [x1, y1, z] = p[0], [x2, y2] = p[p.length - 1], l = Math.hypot(x2 - x1, y2 - y1) || 1; return [x1, y1, z, (x2 - x1) / l, (y2 - y1) / l]; };
    let side = 1;
    for (let d = j0 + 4; d < L - j1; d += 26) {
      const a = at(d); if (!a) continue; side = -side;
      const [x, y, z, ux, uy] = a, off = side * (r.w / 2 + 0.45);
      if (near(x, y) && !P.onOther(x - uy * off, y + ux * off, z, r)) lamps.push([x - uy * off, y + ux * off, z + 0.5]);
    }
    if (withCars && r.w >= 8 && r.ok) for (let d = j0 + 3; d < L - j1 - 3; d += 6.2) for (const s of [-1, 1]) {
      if (rnd() > 0.4) continue;
      const a = at(d); if (!a || !near(a[0], a[1])) continue;
      const [x, y, z, ux, uy] = a, off = s * (r.w / 2 - 1.15);
      if ([-1.8, 0, 1.8].some(k => P.onOther(x - uy * off + ux * k, y + ux * off + uy * k, z, r))) continue;
      const a2 = at(Math.min(L - 1, d + 2)), slope = a2 ? Math.atan((a2[2] - z) / Math.max(0.5, Math.hypot(a2[0] - x, a2[1] - y))) * (s > 0 ? -1 : 1) : 0;
      cars.push([x - uy * off, y + ux * off, z + 0.35, Math.atan2(uy, ux) + (s > 0 ? Math.PI : 0), rnd, slope]);
    }
  }
  const out = [], m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), one = new THREE.Vector3(1, 1, 1), col = new THREE.Color();
  if (lamps.length) {
    const pole = new THREE.InstancedMesh(M.geo.poste, M.poste, lamps.length), head = new THREE.InstancedMesh(M.geo.lanterna, M.lampHead, lamps.length);
    lamps.forEach(([x, y, z], i) => { m4.compose(new THREE.Vector3(x, z, -y), q.identity(), one); pole.setMatrixAt(i, m4); head.setMatrixAt(i, m4); });
    pole.castShadow = true; for (const m of [pole, head]) { m.userData.sharedGeo = true; out.push(m); }
  }
  if (cars.length) {
    const e3 = new THREE.Euler();
    // em blocos de 100 m: os que a câmara não vê não se desenham, e os de longe são mais simples
    const tiles = new Map(); for (const c of cars) { const k = Math.floor(c[0] / 100) * 100003 + Math.floor(c[1] / 100); if (!tiles.has(k)) tiles.set(k, []); tiles.get(k).push(c); }
    for (const T of tiles.values()) {
      const n = T.length, cx = T.reduce((a, c) => a + c[0], 0) / n, cy = T.reduce((a, c) => a + c[1], 0) / n, cz = T.reduce((a, c) => a + c[2], 0) / n;
      const mk = (g, m, cast) => { const im = new THREE.InstancedMesh(g, m, n); im.userData.sharedGeo = true; im.castShadow = cast; im.receiveShadow = true; return im; };
      // a sombra vem da carroçaria e dos vidros (as rodas e os pormenores ficam dentro dela)
      const near = [mk(M.geo.carro, M.carro, true), mk(M.geo.vidros, M.vidro, true), mk(M.geo.detalhe, M.detalhe, false), mk(M.geo.rodas, M.roda, false)];
      const far = [mk(M.geo.carro, M.carro, true), mk(M.geo.vidros, M.vidro, false), mk(M.geo.longe.detalhe, M.detalhe, false), mk(M.geo.longe.rodas, M.roda, false)];
      T.forEach(([x, y, z, h, rnd, slope], i) => {
        q.setFromEuler(e3.set(0, h, slope, "YXZ")); m4.compose(new THREE.Vector3(x - cx, z - cz, cy - y), q, one);
        for (const p of near) p.setMatrixAt(i, m4);
        for (const p of far) p.setMatrixAt(i, m4);
        col.set(srgb(CAR_COLORS[Math.floor(rnd() * CAR_COLORS.length)])); near[0].setColorAt(i, col); far[0].setColorAt(i, col);
      });
      const lod = new THREE.LOD(), a = new THREE.Group(), b = new THREE.Group(); a.add(...near); b.add(...far);
      for (const m of [...near, ...far]) m.computeBoundingSphere();
      lod.position.set(cx, cz, -cy); lod.addLevel(a, 0); lod.addLevel(b, 60 + Math.max(...T.map(c => Math.hypot(c[0] - cx, c[1] - cy)))); out.push(lod);
    }
  }
  return out;
}

// ------------------------------------------------------------------ a cidade real (Overture): edifícios, solo e árvores
const unb64 = s => { const bin = atob(s || ""), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u.buffer; };
// a cor de cada classe do uso do solo (a ordem é a de cidade.GROUND); alfa 0 = fica a cor do terreno
const GROUND_COLORS = {relva: "#6c8c3c", mata: "#4a6531", campo: "#5c9744", calcada: "#d6d0c1", areia: "#dccb9f", mato: "#8b8857",
  agua: "#2f5b6c", ferrovia: "#7b6f63", cemiterio: "#86966a", canteiro: "#83933f", terra: "#a28c6c", parque: "#8b8a86"};
// árvores espalhadas por célula de 8 m (probabilidade) e o máximo por qualidade (as mais perto ficam)
const SCATTER = {mata: 0.55, relva: 0.07, cemiterio: 0.12, mato: 0.06, canteiro: 0.05};
const SCATTER_MAX = {muito_baixa: 0, baixa: 2500, media: 7000, alta: 14000};
export const BUILDINGS_M = {muito_baixa: 400, baixa: 700, media: 1000, alta: 1400};

// a cidade de um pedaço: edifícios, árvores e solo já descodificados
function cityData(a) {
  const c = a.city; if (!c) return null;
  if (c._dec) return c._dec;
  const b = new Int16Array(unb64(c.buildings)), blds = [];
  for (let k = 0; k < b.length;) {
    const h = b[k] / 10, f = b[k + 1], nr = b[k + 2], ns = Array.from(b.subarray(k + 3, k + 3 + nr)); k += 3 + nr;
    const rings = ns.map(n => { const r = []; for (let q = 0; q < n; q++) r.push([c.cx + b[k + 2 * q] / 10, c.cy + b[k + 2 * q + 1] / 10]); k += 2 * n; return r; });
    blds.push({h, kind: f & 7, roof: (f >> 3) & 3, rings});
  }
  const t = new Int16Array(unb64(c.trees)), trees = [];
  for (let k = 0; k + 2 < t.length; k += 3) trees.push({x: c.cx + t[k] / 10, y: c.cy + t[k + 1] / 10, row: t[k + 2] === 1});
  const g = c.ground, cls = new Uint8Array(unb64(g.data));
  const ground = (x, y) => { const i = Math.floor((x - g.x0) / g.step), j = Math.floor((y - g.y0) / g.step);
    return i < 0 || j < 0 || i >= g.nx || j >= g.ny ? "urbano" : g.classes[cls[j * g.nx + i]]; };
  const [x0, y0, x1, y1] = c.box, inside = (x, y) => x >= x0 && x <= x1 && y >= y0 && y <= y1;
  const f = new Int16Array(unb64(c.blocks || "")), blocks = [];
  for (let k = 0; k + 3 < f.length; k += 4) blocks.push({x: c.cx + f[k], y: c.cy + f[k + 1], s: f[k + 2] / 10, h: f[k + 3] / 10});
  return (c._dec = {blds, trees, cls, g, ground, inside, blocks});
}

// a altura do chão: a da rua mais perto (até 25 m) ou a do terreno (já rebaixado debaixo das ruas)
function groundZ(a, hs) {
  const p = a.terrain, f = a.terrain_far;
  const far = (x, y) => {                                                  // fora do terreno fino: o grosso, sem rebaixar
    const fx = Math.max(0, Math.min(f.nx - 1.001, (x - f.x0) / f.step)), fy = Math.max(0, Math.min(f.ny - 1.001, (y - f.y0) / f.step));
    const i = Math.floor(fx), j = Math.floor(fy), tx = fx - i, ty = fy - j, H = (ii, jj) => Math.max(0.4, f.dm[jj * f.nx + ii] / 10);
    return (H(i, j) * (1 - tx) + H(i + 1, j) * tx) * (1 - ty) + (H(i, j + 1) * (1 - tx) + H(i + 1, j + 1) * tx) * ty;
  };
  const terr = (x, y) => {
    if (f && (x < p.x0 || y < p.y0 || x > p.x0 + (p.nx - 1) * p.step || y > p.y0 + (p.ny - 1) * p.step)) return far(x, y);
    const fx = Math.max(0, Math.min(p.nx - 1.001, (x - p.x0) / p.step)), fy = Math.max(0, Math.min(p.ny - 1.001, (y - p.y0) / p.step));
    const i = Math.floor(fx), j = Math.floor(fy), tx = fx - i, ty = fy - j, H = (ii, jj) => Math.max(0.4, hs[jj * p.nx + ii]);
    return (H(i, j) * (1 - tx) + H(i + 1, j) * tx) * (1 - ty) + (H(i, j + 1) * (1 - tx) + H(i + 1, j + 1) * tx) * ty;
  };
  const C = 16, grid = new Map(), key = (i, j) => i * 100003 + j;
  for (const r of a.roads) {
    if (r.mode !== "road" || !r.w || HIGH_ROADS.has(r.hw)) continue;           // viadutos e vias rápidas não contam
    for (let k = 0; k < r.pts.length - 1; k++) {
      const [x1, y1, z1] = r.pts[k], [x2, y2, z2] = r.pts[k + 1], n = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 6));
      for (let s = 0; s <= n; s++) {
        const x = x1 + (x2 - x1) * s / n, y = y1 + (y2 - y1) * s / n, kk = key(Math.floor(x / C), Math.floor(y / C));
        let l = grid.get(kk); if (!l) grid.set(kk, l = []); l.push(x, y, z1 + (z2 - z1) * s / n);
      }
    }
  }
  const road = (x, y, maxd) => {
    let best = maxd * maxd, z = null; const ci = Math.floor(x / C), cj = Math.floor(y / C), R = Math.ceil(maxd / C);
    for (let i = ci - R; i <= ci + R; i++) for (let j = cj - R; j <= cj + R; j++) {
      const l = grid.get(key(i, j)); if (!l) continue;
      for (let q = 0; q < l.length; q += 3) { const d = (l[q] - x) ** 2 + (l[q + 1] - y) ** 2; if (d < best) { best = d; z = l[q + 2]; } }
    }
    return z;
  };
  // a média (pesada pela distância) das ruas à volta: o chão das praças e entre os prédios
  const idw = (x, y, maxd) => {
    let sw = 0, sz = 0, any = false; const ci = Math.floor(x / C), cj = Math.floor(y / C), R = Math.ceil(maxd / C), m2 = maxd * maxd;
    for (let i = ci - R; i <= ci + R; i++) for (let j = cj - R; j <= cj + R; j++) {
      const l = grid.get(key(i, j)); if (!l) continue;
      for (let q = 0; q < l.length; q += 3) { const d = (l[q] - x) ** 2 + (l[q + 1] - y) ** 2; if (d > m2) continue; const w = 1 / (d + 4) ** 2; sw += w; sz += w * l[q + 2]; any = true; }
    }
    return any ? sz / sw : null;
  };
  const Z = (x, y, maxd = 25) => road(x, y, maxd) ?? terr(x, y);
  Z.idw = idw; Z.terr = terr;
  return Z;
}
const HIGH_ROADS = new Set(["motorway", "trunk", "ligação"]);
const PAVED = new Set(["urbano", "calcada", "parque"]);
// o chão da cidade ao nível das ruas (o terreno de 60 m fica por baixo): calçada entre os prédios e nas praças
function pavement(d, Z, cx, cy, radius, mat, P = null, green = null) {
  const step = 5, n = Math.ceil(2 * radius / step) + 1, x0 = cx - radius, y0 = cy - radius;
  const pos = new Float32Array(n * n * 3), uv = new Float32Array(n * n * 2), ok = new Uint8Array(n * n), r2 = radius * radius;
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const k = j * n + i, x = x0 + i * step, y = y0 + j * step;
    pos[k * 3] = x; pos[k * 3 + 2] = -y; uv[k * 2] = x / 1.5; uv[k * 2 + 1] = y / 1.5;
    if ((x - cx) ** 2 + (y - cy) ** 2 > r2 || !d.inside(x, y) || !PAVED.has(d.ground(x, y))) continue;
    let z = Z.idw(x, y, 40); if (z === null) continue;
    if (Z.terr(x, y) < z - 7) continue;                                    // aterro ou ponte: fica o terreno
    let lift = 0.25;
    if (P) { const b = P.beside(x, y), e = b ? b[0] : 99; if (b) z = b[1] + (z - b[1]) * smooth(6, 16, e); lift = P.flat(x, y) ? 0.33 : e < 0 ? 0.12 : e < 3.2 ? 0.25 : 0.48; }   // junto à rua, à altura dela
    pos[k * 3 + 1] = z + lift; ok[k] = d.ground(x, y) === "parque" ? 2 : 1;
  }
  const idx = [], soft = [];
  for (let j = 0; j < n - 1; j++) for (let i = 0; i < n - 1; i++) {
    const a = j * n + i, b = a + 1, c = a + n, e = c + 1;
    if (!(ok[a] && ok[b] && ok[c] && ok[e])) continue;
    const h = [a, b, c, e].map(k => pos[k * 3 + 1]), steep = Math.max(...h) - Math.min(...h) > step * 0.42 && (P?.beside(pos[a * 3], -pos[a * 3 + 2])?.[0] ?? 99) > 9;       // um talude, ou o chão de um jardim
    (green && (steep || ok[a] + ok[b] + ok[c] + ok[e] >= 7) ? soft : idx).push(a, b, c, b, e, c);
  }
  if (!idx.length && !soft.length) return null;
  const g = new THREE.BufferGeometry();
  g.setIndex([...idx, ...soft]); g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.computeVertexNormals(); g.addGroup(0, idx.length, 0); g.addGroup(idx.length, soft.length, 1);
  const m = new THREE.Mesh(g, soft.length ? [mat, green] : mat); m.receiveShadow = true; return m;
}

function polyArea(p) { let s = 0; for (let i = 0; i < p.length; i++) { const [x1, y1] = p[i], [x2, y2] = p[(i + 1) % p.length]; s += x1 * y2 - x2 * y1; } return s / 2; }
function rectOf(p) {
  // o retângulo de área mínima (alinhado com um dos lados) e quanto dele o polígono enche
  let best = null;
  for (let i = 0; i < p.length; i++) {
    const [x1, y1] = p[i], [x2, y2] = p[(i + 1) % p.length], L = Math.hypot(x2 - x1, y2 - y1); if (L < 0.5) continue;
    const ux = (x2 - x1) / L, uy = (y2 - y1) / L; let a0 = Infinity, a1 = -Infinity, b0 = Infinity, b1 = -Infinity;
    for (const [x, y] of p) { const a = x * ux + y * uy, b = -x * uy + y * ux; a0 = Math.min(a0, a); a1 = Math.max(a1, a); b0 = Math.min(b0, b); b1 = Math.max(b1, b); }
    const ar = (a1 - a0) * (b1 - b0); if (!best || ar < best.ar) best = {ar, ux, uy, a0, a1, b0, b1};
  }
  if (!best) return null;
  const {ux, uy} = best, ca = (best.a0 + best.a1) / 2, cb = (best.b0 + best.b1) / 2;
  return {cx: ca * ux - cb * uy, cy: ca * uy + cb * ux, ux, uy, w: best.a1 - best.a0, d: best.b1 - best.b0, fill: Math.abs(polyArea(p)) / best.ar};
}
// telhado de quatro águas sobre um retângulo (centro, eixo u, largura w ao longo de u, fundo d), com beirado
function hipRoof(roofs, cx, cy, ux, uy, w, d, zt, rc) {
  const vx = -uy, vy = ux, long = w >= d, A = (long ? w : d) / 2 + 0.35, Bh = (long ? d : w) / 2 + 0.35;
  const ax = long ? ux : vx, ay = long ? uy : vy, bx = -ay, by = ax, rise = Bh * 0.42, ridge = Math.max(0, A - Bh);
  const E = [[-A, -Bh], [A, -Bh], [A, Bh], [-A, Bh]].map(([p, q]) => [cx + ax * p + bx * q, cy + ay * p + by * q, zt]);
  const R0 = [cx - ax * ridge, cy - ay * ridge, zt + rise], R1 = [cx + ax * ridge, cy + ay * ridge, zt + rise];
  const P = ([x, y, z]) => [x, z, -y], slope = Math.hypot(Bh, rise) / 1.6, along = A;
  roofs.quad(P(E[0]), P(E[1]), P(R1), P(R0), [0, 0], [along, 0], [along - (A - ridge) / 2, slope], [(A - ridge) / 2, slope], rc);
  roofs.quad(P(E[2]), P(E[3]), P(R0), P(R1), [0, 0], [along, 0], [along - (A - ridge) / 2, slope], [(A - ridge) / 2, slope], rc);
  roofs.tri(P(E[1]), P(E[2]), P(R1), [0, 0], [Bh, 0], [Bh / 2, slope], rc);
  roofs.tri(P(E[3]), P(E[0]), P(R0), [0, 0], [Bh, 0], [Bh / 2, slope], rc);
}

// o aspeto de um edifício real: o tipo, a altura e o sítio (o centro histórico é pombalino e de azulejo)
function realStyle(b, x, y, r) {
  if (b.kind === 6 || b.h < 4.5) return "reboco";
  const d = Math.hypot(x, y);
  if (b.h >= 26 || b.kind === 3 || (b.kind === 2 && b.h >= 15 && d > 2200)) return "moderno";
  const old = b.kind === 4 ? 1 : d < 2200 ? 0.92 : d < 4500 ? 0.62 : 0.35;
  return r() < old ? (b.kind !== 4 && r() < 0.24 ? "azulejo" : "pombalino") : "moderno";
}
const TILE_M = 300;            // os edifícios vão em blocos de 300 m (a câmara e as sombras só desenham os que veem)
function inside(p, x, y) {
  let c = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) if ((p[i][1] > y) !== (p[j][1] > y) && x < (p[j][0] - p[i][0]) * (y - p[i][1]) / (p[j][1] - p[i][1]) + p[i][0]) c = !c;
  return c;
}
// o interior de uma passagem: o teto (visto de baixo) e as paredes de um lado e do outro
function passage(tris, P, b, zt, color) {
  const top = Math.min(b.pass.ceil, zt - 0.2), dim = color.clone().multiplyScalar(0.55);
  const contour = b.rings[0].map(([x, y]) => new THREE.Vector2(x, y)), holes = b.rings.slice(1).map(h => h.map(([x, y]) => new THREE.Vector2(x, y)));
  const all = contour.concat(...holes);
  for (const [i, j, k] of THREE.ShapeUtils.triangulateShape(contour, holes)) {
    const A = all[i], B = all[j], C = all[k], ccw = (B.x - A.x) * (C.y - A.y) - (B.y - A.y) * (C.x - A.x) > 0;
    const [p, q] = ccw ? [C, B] : [B, C];                                    // ao contrário do telhado: vê-se de baixo
    tris.tri(P(A.x, A.y, top), P(p.x, p.y, top), P(q.x, q.y, top), [A.x / 4, A.y / 4], [p.x / 4, p.y / 4], [q.x / 4, q.y / 4], dim);
  }
  for (const j of b.pass.jambs) {
    const [a, c] = j.side > 0 ? [j.a, j.b] : [j.b, j.a], len = Math.hypot(c[0] - a[0], c[1] - a[1]);   // virada para a rua
    tris.quad(P(a[0], a[1], a[2] - 1.5), P(c[0], c[1], c[2] - 1.5), P(c[0], c[1], top), P(a[0], a[1], top),
      [0, 0], [len / 4, 0], [len / 4, 1], [0, 1], dim);
  }
}

// onde há edifícios (os reais e os gerados), para a câmara não entrar neles
function solidsOf(real, made, roads, Z) {
  const list = [];
  for (const b of real) {
    let z = -Infinity; for (const [x, y] of b.rings[0]) z = Math.max(z, Z(x, y));
    list.push({rings: b.rings, top: z + Math.max(2.5, b.h) + 1, ceil: b.pass?.ceil});
  }
  for (const b of made) {
    const c = Math.cos(b.ang), s = Math.sin(b.ang);
    const ring = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => [b.x + c * u * b.w / 2 - s * v * b.d / 2, b.y + s * u * b.w / 2 + c * v * b.d / 2]);
    list.push({rings: [ring], top: b.z + b.h + 1});
  }
  return new Solids(list, roads);
}

const STONE = new THREE.Color(1, 1, 1);
// uma régua de pedra saliente ao longo de uma parede (de z1 a z2, com `out` metros para fora)
function ledge(T, x1, y1, x2, y2, nx, ny, z1, z2, out, c) {
  const dx = (x2 - x1), dy = (y2 - y1), L = Math.hypot(dx, dy) || 1, ex = dx / L * out, ey = dy / L * out;       // as pontas cobrem os cantos
  const ax = x1 + nx * out - ex, ay = y1 + ny * out - ey, bx = x2 + nx * out + ex, by = y2 + ny * out + ey, U = [0, 0], P = (x, y, z) => [x, z, -y], q = (a, b, d, e) => T.quad(a, b, d, e, U, U, U, U, c);
  const zm = z1 + (z2 - z1) * 0.45, hx = nx * out * 0.55, hy = ny * out * 0.55;
  q(P(x1, y1, z1), P(x2, y2, z1), P(x2 + hx, y2 + hy, zm), P(x1 + hx, y1 + hy, zm)); q(P(x1 + hx, y1 + hy, zm), P(x2 + hx, y2 + hy, zm), P(bx, by, zm), P(ax, ay, zm));
  q(P(ax, ay, zm), P(bx, by, zm), P(bx, by, z2), P(ax, ay, z2)); q(P(ax, ay, z2), P(bx, by, z2), P(x2, y2, z2), P(x1, y1, z2));
}
let BAL = null;
function balconies(list, mats) {
  BAL ||= (() => { const g = balconyGeometry(); return {stone: merge(g.stone), iron: g.iron}; })();
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), p = new THREE.Vector3(), s = new THREE.Vector3();
  return [[BAL.stone, mats.cantaria], [BAL.iron, mats.ferro]].map(([geo, mat]) => {
    const im = new THREE.InstancedMesh(geo, mat, list.length); im.userData.sharedGeo = true; im.castShadow = im.receiveShadow = true;
    list.forEach(([x, y, z, a, w], i) => im.setMatrixAt(i, m4.compose(p.set(x, z, -y), q.setFromAxisAngle(up, a), s.set(w, 1, 1))));
    im.computeBoundingSphere(); return im;
  });
}

function realBuildings(list, Z, mats, cx, cy, radius, marks = [], lodM = 0, clear = null) {
  const tiles = new Map(), white = new THREE.Color(1, 1, 1), col = new THREE.Color();
  const P = (x, y, z) => [x, z, -y];
  const spots = marks.filter(m => m.clear_m).map(m => [m.x, m.y, m.clear_m]);   // os marcos tiram o que lá está
  for (const b of list) {
    const outer = b.rings[0];
    let mx = 0, my = 0; for (const p of outer) { mx += p[0]; my += p[1]; } mx /= outer.length; my /= outer.length;
    if (Math.hypot(mx - cx, my - cy) > radius) continue;
    if (spots.some(([x, y, r]) => Math.hypot(mx - x, my - y) < r || inside(outer, x, y))) continue;
    const r = rand((Math.round(outer[0][0] * 10) * 73856093) ^ (Math.round(outer[0][1] * 10) * 19349663));
    const kind = realStyle(b, mx, my, r);
    const tk = Math.floor(mx / TILE_M) * 100003 + Math.floor(my / TILE_M);
    let t = tiles.get(tk); if (!t) tiles.set(tk, t = {pombalino: new Tris(), azulejo: new Tris(), moderno: new Tris(), reboco: new Tris(), res: new Tris(), telhado: new Tris(), terraco: new Tris(), cantaria: new Tris(), lo: new Tris(), bal: [],
      i: Math.floor(mx / TILE_M), j: Math.floor(my / TILE_M)});
    let zmin = Infinity, zmax = -Infinity;
    for (const [x, y] of outer) { const z = Z(x, y); if (z < zmin) zmin = z; if (z > zmax) zmax = z; }
    const zs = zmin, zb = zmin - 1.2, zt = Math.max(zmax + 2.5, zs + b.h);
    const pal = b.kind === 4 ? ["#f3eee4", "#efe8da", "#e9dfc9"] : PALETTE[kind];
    const tint = srgb(pal[Math.floor(r() * pal.length)]), gtint = kind === "azulejo" ? srgb("#e9e3d6") : tint;
    const old = kind === "pombalino" || kind === "azulejo";
    const shops = kind !== "reboco" && b.h >= 8, step = !!mats.cantaria && shops;
    // rés-do-chão com portas e montras; numa ladeira o 1.º andar fica acima do ponto mais alto da rua
    const zg = !shops ? zb : step ? Math.min(Math.max(zs + 4.4, zmax + 3.9), Math.max(zs + 4.2, zt - 3)) : zs + 4.2;
    const wall = t[kind], shift = Math.floor(r() * 8) / 4, gs = Math.floor(r() * 8), lo = t.lo, ltint = tint.clone().multiplyScalar(kind === "moderno" ? 0.72 : 0.86);
    for (const [ri, ring] of b.rings.entries()) for (let i = 0; i < ring.length; i++) {
      const [x1, y1] = ring[i], [x2, y2] = ring[(i + 1) % ring.length], len = Math.hypot(x2 - x1, y2 - y1);
      if (len < 0.05) continue;
      // por cima de uma passagem a parede começa no arco, não no chão
      const arch = b.pass ? b.pass.open[ri][i] : null, bot = arch ?? zb, gf = arch == null ? zg : Math.max(arch, zg);
      if (bot >= zt - 0.3) continue;
      if (lodM) lo.quad(P(x1, y1, bot), P(x2, y2, bot), P(x2, y2, zt), P(x1, y1, zt), [0, 0], [0, 0], [0, 0], [0, 0], ltint);   // a versão simples
      if (gf > bot && step && arch == null) {                          // cada módulo de 4 m assenta na rua: as portas acompanham a ladeira
        const n = Math.max(1, Math.round(len / 4)), ox = (y2 - y1) / len, oy = -(x2 - x1) / len;
        for (let m = 0; m < n; m++) {
          const xa = x1 + (x2 - x1) * m / n, ya = y1 + (y2 - y1) * m / n, xb = x1 + (x2 - x1) * (m + 1) / n, yb = y1 + (y2 - y1) * (m + 1) / n, u = gs + i * 3 + m;
          const gz = Math.max(bot + 1.25, Math.min(gf - 2.4, Z((xa + xb) / 2 + ox * 1.2, (ya + yb) / 2 + oy * 1.2) + 0.42)), z0 = gz - 1.2, z1 = Math.min(gf, gz + 4);
          if (z0 > bot + 0.02) t.res.quad(P(xa, ya, bot), P(xb, yb, bot), P(xb, yb, z0), P(xa, ya, z0), [u, 0.005], [u + 1, 0.005], [u + 1, 0.02], [u, 0.02], gtint);
          t.res.quad(P(xa, ya, z0), P(xb, yb, z0), P(xb, yb, z1), P(xa, ya, z1), [u, 0], [u + 1, 0], [u + 1, (z1 - z0) / 5.5], [u, (z1 - z0) / 5.5], gtint);
          if (gf > z1 + 0.02) t.res.quad(P(xa, ya, z1), P(xb, yb, z1), P(xb, yb, gf), P(xa, ya, gf), [u, 0.86], [u + 1, 0.86], [u + 1, 0.93], [u, 0.93], gtint);
        }
      } else if (gf > bot) { const n = Math.max(1, Math.round(len / 4)); t.res.quad(P(x1, y1, bot), P(x2, y2, bot), P(x2, y2, gf), P(x1, y1, gf), [gs + i * 3, 0], [gs + i * 3 + n, 0], [gs + i * 3 + n, (gf - bot) / 5.5], [gs + i * 3, (gf - bot) / 5.5], gtint); }
      if (gf >= zt - 0.1) continue;
      if (kind === "reboco") { wall.quad(P(x1, y1, gf), P(x2, y2, gf), P(x2, y2, zt), P(x1, y1, zt), [0, 0], [len / 6, 0], [len / 6, (zt - gf) / 6], [0, (zt - gf) / 6], tint); continue; }
      const bays = Math.round(len / 3), nb = bays >= 1 ? bays / 4 : len / 12;
      const zf = Math.max(gf, zs), vs = Math.max(1, Math.round((zt - zf) / 3.2)) / 2 / (zt - zf);   // pisos inteiros
      const v0 = (gf - zf) * vs, vh = (zt - zf) * vs;
      wall.quad(P(x1, y1, gf), P(x2, y2, gf), P(x2, y2, zt), P(x1, y1, zt), [shift, v0], [shift + nb, v0], [shift + nb, vh], [shift, vh], tint);
      // do lado da rua: cornija, friso do 1.º andar e varandas (nas portas de sacada que a textura tem)
      const nx = (y2 - y1) / len, ny = -(x2 - x1) / len, mxw = (x1 + x2) / 2, myw = (y1 + y2) / 2;
      if (!mats.cantaria || len < 1.5 || clear?.(mxw + nx * 3, myw + ny * 3, 3.5)) continue;
      ledge(t.cantaria, x1, y1, x2, y2, nx, ny, zt - 0.34, zt + 0.02, old ? 0.3 : 0.12, STONE);
      if (gf > bot && arch == null) ledge(t.cantaria, x1, y1, x2, y2, nx, ny, gf - 0.1, gf + 0.08, 0.1, STONE);
      if (bays < 1 || clear?.(mxw + nx * 0.8, myw + ny * 0.8, 0) === false) continue;
      const fh = (zt - zf) / Math.max(1, Math.round((zt - zf) / 3.2)), nfl = Math.round((zt - zf) / fh), b0 = Math.round(shift * 4), bw = len / bays;
      for (const [bb, fl, n] of BALCONIES[kind]) for (let f = fl; f < nfl; f += FLOORS) for (let q = (((bb - b0) % BAYS) + BAYS) % BAYS; q + n <= bays; q += BAYS) {
        if (f === 0 && (kind === "moderno" || !shops)) continue;              // no rés-do-chão não há varandas
        const s = (q + n / 2) * bw / len; t.bal.push([x1 + (x2 - x1) * s, y1 + (y2 - y1) * s, zf + f * fh, Math.atan2(nx, -ny), n > 1 ? (n * bw - 0.5) / 1.8 : 1]);
      }
    }
    if (b.pass) passage(t.res, P, b, zt, gtint);
    // o telhado: de quatro águas nos prédios antigos quase retangulares; plano (terraço) nos outros
    const rect = b.rings.length === 1 ? rectOf(outer) : null;
    const pitched = rect && rect.fill > 0.8 && Math.min(rect.w, rect.d) <= 22 && (b.roof === 2 || (b.roof === 0 && kind !== "moderno"));
    if (pitched) {
      const rc = srgb(PALETTE.telha[Math.floor(r() * PALETTE.telha.length)]);
      hipRoof(t.telhado, rect.cx, rect.cy, rect.ux, rect.uy, rect.w, rect.d, zt, rc);
      if (lodM) hipRoof(lo, rect.cx, rect.cy, rect.ux, rect.uy, rect.w, rect.d, zt, rc.clone().multiply(ROOF_LO));
      continue;
    }
    const tiled = old && b.roof !== 1, dst = tiled ? t.telhado : t.terraco;
    const c2 = tiled ? srgb(PALETTE.telha[Math.floor(r() * PALETTE.telha.length)]) : col.copy(white).multiplyScalar(0.8 + r() * 0.2).clone();
    const contour = outer.map(([x, y]) => new THREE.Vector2(x, y)), holes = b.rings.slice(1).map(h => h.map(([x, y]) => new THREE.Vector2(x, y)));
    const all = contour.concat(...holes), zr = zt + 0.02;
    for (const [i, j, k] of THREE.ShapeUtils.triangulateShape(contour, holes)) {
      const A = all[i], B = all[j], C = all[k], ccw = (B.x - A.x) * (C.y - A.y) - (B.y - A.y) * (C.x - A.x) > 0;
      const [p, q] = ccw ? [B, C] : [C, B];
      dst.tri(P(A.x, A.y, zr), P(p.x, p.y, zr), P(q.x, q.y, zr), [A.x / 3, A.y / 3], [p.x / 3, p.y / 3], [q.x / 3, q.y / 3], c2);
      if (lodM) lo.tri(P(A.x, A.y, zr), P(p.x, p.y, zr), P(q.x, q.y, zr), [0, 0], [0, 0], [0, 0], tiled ? c2.clone().multiply(ROOF_LO) : c2);
    }
  }
  // cada bloco de 300 m: perto, os edifícios com fachadas, arcadas e telhados (várias malhas, com sombras);
  // a partir de lodM do centro do bloco, uma só malha de paredes lisas e telhados (sem sombras)
  const out = [];
  for (const t of tiles.values()) {
    const hi = new THREE.Group();
    if (mats.cantaria && t.bal.length) hi.add(...balconies(t.bal, mats));
    for (const k of ["pombalino", "azulejo", "moderno", "reboco", "res", "telhado", "terraco", "cantaria"]) { const m = t[k].mesh(mats[k]); if (m) hi.add(m); }
    const low = lodM ? t.lo.mesh(mats.lo) : null;
    if (!low) { out.push(...hi.children); continue; }
    low.castShadow = false;
    const lod = new THREE.LOD(), x = (t.i + 0.5) * TILE_M, y = (t.j + 0.5) * TILE_M;
    lod.position.set(x, 0, -y); hi.position.set(-x, 0, y); low.position.set(-x, 0, y);
    lod.addLevel(hi, 0); lod.addLevel(low, lodM);
    out.push(lod);
  }
  return out;
}
const ROOF_LO = new THREE.Color(0.78, 0.62, 0.55);           // a telha ao longe (a textura escurece-a perto)

// a cidade ao longe: uma caixa por célula de 50 m com a área construída e a altura média (uma só malha, sem sombras).
// É o "impostor" da cidade: as colinas cheias de prédios veem-se até FAR_M sem desenhar cada edifício.
function farBlocks(d, Z, mat) {
  if (!d.blocks.length) return null;
  const t = new Tris(), P = (x, y, z) => [x, z, -y], c = new THREE.Color(), roof = new THREE.Color();
  const PAL = ["#d6c7a4", "#ddd2ba", "#cdb7a9", "#dcd8cf", "#cdcac2", "#c2bdb3", "#d8ccb2", "#bcc2c4"];
  for (const b of d.blocks) {
    const h = Math.max(3, b.h), s = b.s / 2, z0 = Z.terr(b.x, b.y) - 2, z1 = z0 + 2 + h;
    const r = rand((Math.round(b.x) * 73856093) ^ (Math.round(b.y) * 19349663));
    c.set(srgb(PAL[Math.floor(r() * PAL.length)])).multiplyScalar(0.8);
    roof.copy(h < 16 && r() < 0.6 ? srgb("#b06a4f") : srgb("#b4afa6")).multiplyScalar(0.85);
    const xs = [b.x - s, b.x + s], ys = [b.y - s, b.y + s];
    const corners = [[xs[0], ys[0]], [xs[1], ys[0]], [xs[1], ys[1]], [xs[0], ys[1]]];
    for (let k = 0; k < 4; k++) {
      const [x1, y1] = corners[k], [x2, y2] = corners[(k + 1) % 4];
      t.quad(P(x1, y1, z0), P(x2, y2, z0), P(x2, y2, z1), P(x1, y1, z1), [0, 0], [0, 0], [0, 0], [0, 0], c);
    }
    t.quad(P(xs[0], ys[0], z1), P(xs[1], ys[0], z1), P(xs[1], ys[1], z1), P(xs[0], ys[1], z1), [0, 0], [0, 0], [0, 0], [0, 0], roof);
  }
  const m = t.mesh(mat); m.castShadow = false; m.receiveShadow = false;
  return m;
}

// as árvores reais (com espécie) e as das matas e jardins, espalhadas pela grelha do solo
function realTrees(d, Z, cx, cy, radius, max) {
  const out = [], r2 = radius * radius;
  for (const t of d.trees) {
    if ((t.x - cx) ** 2 + (t.y - cy) ** 2 > r2) continue;
    const r = rand(Math.round(t.x * 31) ^ Math.round(t.y * 17) * 7919), cls = d.ground(t.x, t.y);
    out.push({x: t.x, y: t.y, z: Z(t.x, t.y, 12) + (t.row ? 0.4 : 0), s: (t.row ? 0.6 : 0.7) + r() * 0.35, street: t.row || cls === "urbano" || cls === "calcada", pine: cls === "mata" && r() < 0.5});
  }
  const g = d.g, scat = [];
  const i0 = Math.max(0, Math.floor((cx - radius - g.x0) / g.step)), i1 = Math.min(g.nx - 1, Math.floor((cx + radius - g.x0) / g.step));
  const j0 = Math.max(0, Math.floor((cy - radius - g.y0) / g.step)), j1 = Math.min(g.ny - 1, Math.floor((cy + radius - g.y0) / g.step));
  for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
    const p = SCATTER[g.classes[d.cls[j * g.nx + i]]]; if (!p) continue;
    const r = rand(i * 73856093 ^ j * 19349663);
    if (r() > p) continue;
    const x = g.x0 + (i + r()) * g.step, y = g.y0 + (j + r()) * g.step, dd = (x - cx) ** 2 + (y - cy) ** 2;
    if (dd > r2) continue;
    const mata = g.classes[d.cls[j * g.nx + i]] === "mata";
    scat.push({x, y, dd, s: (mata ? 0.75 : 0.6) + r() * 0.45, pine: mata && r() < 0.45});
  }
  if (scat.length > max) { scat.sort((a, b) => a.dd - b.dd); scat.length = max; }
  for (const t of scat) out.push({x: t.x, y: t.y, z: Z(t.x, t.y, 6), s: t.s, pine: t.pine});
  return out;
}

// a textura do uso do solo (uma célula de 8 m por texel), que se mistura com a cor do terreno
function groundMapOf(d) {
  const g = d.g, data = new Uint8Array(g.nx * g.ny * 4), cols = g.classes.map(n => GROUND_COLORS[n] ? new THREE.Color(GROUND_COLORS[n]).getHex(THREE.SRGBColorSpace) : null);
  for (let k = 0; k < g.nx * g.ny; k++) {
    const c = cols[d.cls[k]]; if (c === null) continue;
    data[k * 4] = c >> 16; data[k * 4 + 1] = (c >> 8) & 255; data[k * 4 + 2] = c & 255; data[k * 4 + 3] = 255;
  }
  const t = new THREE.DataTexture(data, g.nx, g.ny, THREE.RGBAFormat);
  t.colorSpace = THREE.SRGBColorSpace; t.magFilter = t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true;
  return t;
}
function groundMaterial(base, d, shared) {
  // o material do terreno com a textura do solo por cima (onde não é "urbano")
  const m = base.clone(), g = d.g, tex = groundMapOf(d);
  m.userData = {groundTex: tex};
  m.onBeforeCompile = sh => {
    sh.uniforms.groundMap = {value: tex}; sh.uniforms.macroMap = shared.macro; sh.uniforms.grassMap = shared.relva;
    sh.uniforms.groundBox = {value: new THREE.Vector4(g.x0, g.y0, g.nx * g.step, g.ny * g.step)};
    sh.vertexShader = "uniform vec4 groundBox;\nvarying vec2 vGround;\n" + sh.vertexShader.replace("#include <project_vertex>",
      "#include <project_vertex>\n vec4 gw = modelMatrix * vec4(transformed, 1.0); vGround = vec2((gw.x - groundBox.x) / groundBox.z, (-gw.z - groundBox.y) / groundBox.w);");
    sh.fragmentShader = "uniform sampler2D groundMap; uniform sampler2D macroMap; uniform sampler2D grassMap;\nvarying vec2 vGround;\n" + sh.fragmentShader.replace("#include <color_fragment>",
      `#include <color_fragment>
      if (vGround.x > 0.0 && vGround.x < 1.0 && vGround.y > 0.0 && vGround.y < 1.0) {
        vec4 gc = texture2D(groundMap, vGround);
        float a = smoothstep(0.3, 0.7, gc.a + (sampledDiffuseColor.r - 0.78) * 1.2);
        diffuseColor.rgb = mix(diffuseColor.rgb, gc.rgb * sampledDiffuseColor.rgb * 1.25, a);
      }
      { // menos verde-plástico: tufos ao perto, manchas secas ao longe
        float n1 = texture2D(macroMap, vMapUv * 0.37).r, n2 = texture2D(macroMap, vMapUv * 2.9 + 0.4).r, l = dot(diffuseColor.rgb, vec3(0.3, 0.59, 0.11));
        float veg = clamp((diffuseColor.g - max(diffuseColor.r, diffuseColor.b)) * 9.0, 0.0, 1.0);
        diffuseColor.rgb = mix(diffuseColor.rgb, mix(vec3(l), diffuseColor.rgb, 0.4) * mix(vec3(1.25, 1.04, 0.74), vec3(0.88, 0.92, 0.74), smoothstep(0.3, 0.7, n1)), veg);
        diffuseColor.rgb *= (0.78 + 0.44 * n2) * mix(vec3(1.0), texture2D(grassMap, vMapUv * 7.2).rgb * vec3(2.5, 2.3, 3.8), 0.8);
      }`);
  };
  m.customProgramCacheKey = () => "eq-ground";
  return m;
}

// ------------------------------------------------------------------ marcos da cidade (desenhados aqui, no sítio real)
const MARK_COLORS = {pedra: "#e4dac3", calcario: "#e9e0c9", branco: "#eeeae0", betao: "#d8d2c5", ferro: "#3b3e41", ponte: "#b4372c", cais: "#8f8a80"};
class Kit {
  // as peças de um marco, juntas numa malha por material
  constructor() { this.parts = new Map(); this.m4 = new THREE.Matrix4(); this.q = new THREE.Quaternion(); this.e = new THREE.Euler(); }
  add(mat, geo, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, sx = 1, sy = 1, sz = 1) {
    geo = geo.index ? geo.toNonIndexed() : geo;
    geo.applyMatrix4(this.m4.compose(new THREE.Vector3(x, y, z), this.q.setFromEuler(this.e.set(rx, ry, rz)), new THREE.Vector3(sx, sy, sz)));
    let l = this.parts.get(mat); if (!l) this.parts.set(mat, l = []); l.push(geo);
  }
  box(mat, w, h, d, x, y, z, ry = 0, rz = 0) { this.add(mat, new THREE.BoxGeometry(w, h, d), x, y + h / 2, z, 0, ry, rz); }
  rod(mat, a, b, r, seg = 4) {                                      // um cilindro de a a b (cabos, tirantes)
    const A = new THREE.Vector3(...a), B = new THREE.Vector3(...b), L = A.distanceTo(B); if (L < 0.01) return;
    const g = new THREE.CylinderGeometry(r, r, L, seg, 1, true); g.applyMatrix4(this.m4.makeTranslation(0, L / 2, 0));
    g.applyMatrix4(this.m4.compose(A, this.q.setFromUnitVectors(new THREE.Vector3(0, 1, 0), B.clone().sub(A).normalize()), new THREE.Vector3(1, 1, 1)));
    this.add(mat, g);
  }
  extrude(mat, outline, holes, depth, x = 0, y = 0, z = 0, ry = 0) {  // um contorno (s, altura) com buracos, com espessura
    const sh = new THREE.Shape(outline.map(([a, b]) => new THREE.Vector2(a, b)));
    for (const h of holes) sh.holes.push(new THREE.Path(h.map(([a, b]) => new THREE.Vector2(a, b))));
    this.add(mat, new THREE.ExtrudeGeometry(sh, {depth, bevelEnabled: false, curveSegments: 10}).translate(0, 0, -depth / 2), x, y, z, 0, ry);
  }
  group(mats) {
    const g = new THREE.Group();
    for (const [k, l] of this.parts) { const m = new THREE.Mesh(merge(l), mats[k]); m.castShadow = m.receiveShadow = true; g.add(m); }
    return g;
  }
}
// um pórtico: o contorno (largura em baixo, em cima, altura) com a abertura recortada desde o chão (em arco ou reta)
const portal = (wb, wt, h, x0, x1, y0, round = true, steps = 12) => {
  const out = [[-wb / 2, 0], [x0, 0], [x0, y0]], r = (x1 - x0) / 2, c = (x0 + x1) / 2;
  if (round) for (let i = steps - 1; i > 0; i--) { const a = Math.PI * i / steps; out.push([c + r * Math.cos(a), y0 + r * Math.sin(a)]); }
  out.push([x1, y0], [x1, 0], [wb / 2, 0], [wt / 2, h], [-wt / 2, h]);
  return out;
};
const MARKS = {
  "arco-augusta"(K) {                                                  // o arco triunfal: a rua passa por baixo (ao longo de x)
    K.extrude("pedra", portal(30, 30, 29, -5.5, 5.5, 13), [], 11, 0, -1, 0, Math.PI / 2);
    for (const s of [-1, 1]) for (const z of [-12.5, -8.5, 8.5, 12.5]) K.add("pedra", new THREE.CylinderGeometry(0.75, 0.85, 15, 10), s * 6.2, 7.5, z);
    K.box("pedra", 12.5, 1.6, 31, 0, 15, 0); K.box("pedra", 12.5, 1.2, 31, 0, 28.6, 0);
    K.box("pedra", 10, 7, 16, 0, 29.8, 0); K.box("pedra", 7, 3, 10, 0, 36.8, 0);
    K.add("pedra", new THREE.CylinderGeometry(1.4, 2.2, 5, 8), 0, 42.3, 0); K.add("pedra", new THREE.SphereGeometry(1.3, 8, 6), 0, 45.5, 0);
    for (const z of [-5.5, 5.5]) { K.add("pedra", new THREE.CylinderGeometry(0.9, 1.3, 3.5, 8), 0, 41.5, z); K.add("pedra", new THREE.SphereGeometry(0.9, 8, 6), 0, 43.8, z); }
  },
  "santa-justa"(K) {                                                   // o elevador: torre de ferro e o passadiço para o Carmo
    K.box("ferro", 8, 41, 7, 0, 0, 0);
    for (const x of [-4.1, 4.1]) for (const z of [-3.6, 3.6]) K.add("ferro", new THREE.CylinderGeometry(0.45, 0.55, 44, 6), x, 22, z);
    K.box("ferro", 10, 1.2, 9, 0, 41, 0); K.box("ferro", 5, 4, 5, 0, 42.2, 0);
    K.add("ferro", new THREE.ConeGeometry(3.6, 4, 4), 0, 48.2, 0, 0, Math.PI / 4);
    K.box("ferro", 26, 3.2, 3.2, -17, 31, 0); K.box("ferro", 26, 0.8, 4.4, -17, 34.2, 0);
    for (const x of [-12, -22]) K.add("ferro", new THREE.CylinderGeometry(0.35, 0.35, 31, 6), x, 15.5, 0);
  },
  "cristo-rei"(K) {                                                    // o pedestal em pórtico e a estátua de braços abertos (frente para x)
    K.extrude("betao", portal(26, 18, 75, -5, 5, 32), [], 16, 0, 0, 0, Math.PI / 2);
    K.extrude("betao", portal(16, 13, 75, -3.5, 3.5, 30, false), [], 26, 0, 0, 0, 0);
    K.box("betao", 20, 3, 20, 0, 75, 0); K.box("betao", 9, 3, 9, 0, 78, 0);
    K.add("betao", new THREE.CylinderGeometry(2.3, 3.4, 20, 10), 0, 91, 0);
    K.box("betao", 2.2, 2, 28, 0.2, 96.2, 0); K.add("betao", new THREE.SphereGeometry(1.7, 10, 8), 0, 103, 0);
    K.add("betao", new THREE.CylinderGeometry(1.0, 1.1, 1.6, 8), 0, 101.2, 0);
  },
  padrao(K) {                                                          // a proa de caravela que aponta ao rio (x+)
    K.box("branco", 6, 52, 20, -19, 0, 0); K.box("branco", 7, 5, 6, -19, 44, 0);
    K.extrude("branco", [[-16, 0], [27, 0], [27, 3], [-16, 47]], [], 10, 0, 0, 0, 0);
    for (const s of [-1, 1]) for (let i = 0; i < 8; i++) { const x = 22 - i * 4.6, y = 3 + (27 - x) * 44 / 43; K.box("branco", 2.2, 4.2, 1.8, x, y - 1, s * 5.6); }
    K.box("cais", 60, 1.2, 40, 4, -0.8, 0);
  },
};
// a Torre de Belém: o baluarte (para o rio, x+) é um polígono deitado; a torre de menagem atrás
MARKS["torre-belem"] = K => {
  const bastion = [[-8, -14], [6, -14], [16, -6], [16, 6], [6, 14], [-8, 14]];
  const sh = new THREE.Shape(bastion.map(([x, z]) => new THREE.Vector2(x, -z)));
  K.add("calcario", new THREE.ExtrudeGeometry(sh, {depth: 10, bevelEnabled: false}).rotateX(-Math.PI / 2), 0, -2, 0);
  for (let i = 0; i < bastion.length; i++) {                           // ameias com escudos
    const [x1, z1] = bastion[i], [x2, z2] = bastion[(i + 1) % bastion.length], L = Math.hypot(x2 - x1, z2 - z1), n = Math.floor(L / 2.4);
    for (let k = 0; k < n; k++) { const t = (k + 0.5) / n; K.box("calcario", 1.2, 1.3, 1.2, x1 + (x2 - x1) * t, 8, z1 + (z2 - z1) * t, -Math.atan2(z2 - z1, x2 - x1)); }
  }
  for (const [x, z] of [[16, -6], [16, 6], [6, -14], [6, 14]]) {         // guaritas nos cunhais
    K.add("calcario", new THREE.CylinderGeometry(1.1, 1.1, 3.2, 10), x, 9.6, z); K.add("calcario", new THREE.SphereGeometry(1.15, 10, 6, 0, Math.PI * 2, 0, Math.PI / 2), x, 11.2, z);
  }
  K.box("calcario", 12, 31, 12, -9, 0, 0); K.box("calcario", 8.5, 5, 8.5, -9, 31, 0);
  for (const s of [-1, 1]) for (let k = -2; k <= 2; k++) { K.box("calcario", 1, 1.3, 1, -9 + k * 2.4, 31, s * 6.1); K.box("calcario", 1, 1.3, 1, -9 + s * 6.1, 31, k * 2.4); }
  K.box("ferro", 1.2, 6, 5.5, -2.6, 15, 0);                            // a varanda (escura, ao fundo)
};

// a ponte suspensa: torres, cabos, pendurais e o tabuleiro em treliça, pelo eixo e as cotas que o servidor manda
function bridgeKit(K, m) {
  const n0 = (m.deck.length - 1) / 2, step = m.deck_step;
  const deck = t => { const f = t / step + n0, i = Math.max(0, Math.min(m.deck.length - 2, Math.floor(f))), a = m.deck[i] ?? m.apex, b = m.deck[i + 1] ?? m.apex; return a + (b - a) * Math.max(0, Math.min(1, f - i)); };
  const H = m.half + 8.5, tw = m.main / 2, reach = tw + m.side, top = m.tower;
  for (const tx of [-tw, tw]) {
    K.box("cais", 16, 9, 2 * H + 10, tx, -6, 0);
    for (const s of [-1, 1]) { K.box("ponte", 6, top + 3, 5, tx, 0, s * H); K.box("ponte", 4, 4, 5, tx, top + 3, s * H); }
    for (const y of [deck(tx) - 14, 95, 140, top - 3]) K.box("ponte", 4.5, 5, 2 * H, tx, y, 0);
  }
  for (const ax of [-reach, reach]) K.box("betao", 34, deck(ax) + 6, 2 * H + 12, ax + Math.sign(ax) * 12, 0, 0);
  const cable = t => {                                                  // vão principal em parábola; vãos laterais quase retos
    const a = Math.abs(t);
    if (a <= tw) { const low = deck(0) + 3; return low + (top - low) * (t / tw) ** 2; }
    const u = (a - tw) / m.side, y0 = top, y1 = deck(Math.sign(t) * reach) + 2;
    return y0 + (y1 - y0) * u - 14 * u * (1 - u);
  };
  for (const s of [-1, 1]) {
    for (let t = -reach; t < reach; t += 20) K.rod("ponte", [t, cable(t), s * H], [t + 20, cable(t + 20), s * H], 0.55, 5);
    for (let t = -reach + 25; t < reach; t += 25) if (Math.abs(Math.abs(t) - tw) > 8) K.rod("ponte", [t, deck(t) + 0.5, s * H], [t, cable(t), s * H], 0.12, 3);
  }
  for (let t = -reach; t < reach; t += 25) {                           // o tabuleiro em treliça, por troços
    const z0 = deck(t), z1 = deck(t + 25), mid = (z0 + z1) / 2 - 6, ang = Math.atan2(z1 - z0, 25);
    K.add("trelica", new THREE.BoxGeometry(25.4, 10.6, 2 * H), t + 12.5, mid, 0, 0, 0, ang);
  }
}
function trussTexture() {
  const [c, g] = canvas(256, 128); g.fillStyle = "#000"; g.fillRect(0, 0, 256, 128);
  g.strokeStyle = "#fff"; g.lineWidth = 10;
  g.strokeRect(5, 5, 246, 118);
  for (let x = 0; x < 256; x += 64) { g.beginPath(); g.moveTo(x, 5); g.lineTo(x + 64, 123); g.moveTo(x + 64, 5); g.lineTo(x, 123); g.stroke(); g.fillStyle = "#fff"; g.fillRect(x, 0, 8, 128); }
  const t = tex(c, false); t.repeat.set(1, 1); return t;
}
function landmarks(marks, Z, mats) {
  const out = [];
  for (const m of marks || []) {
    const K = new Kit(), make = m.kind === "ponte" ? K2 => bridgeKit(K2, m) : MARKS[m.id];
    if (!make) continue;
    make(K);
    const g = K.group(mats);
    const base = m.kind === "ponte" || m.id === "torre-belem" ? 0 : m.id === "padrao" ? Math.max(1.5, Z(m.x, m.y, 30)) : Z(m.x, m.y, m.id === "arco-augusta" ? 4 : 30);
    g.position.set(m.x, base, -m.y);
    g.rotation.y = m.kind === "ponte" ? Math.atan2(m.dir[1], m.dir[0]) : (m.heading || 0) * Math.PI / 180;
    g.userData.mark = m.id; out.push(g);
  }
  return out;
}
