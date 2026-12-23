// Os corpos dos atletas e da gente: uma superfície contínua (não peças encaixadas). O corpo descreve-se como volumes que se
// fundem — tronco, ancas, membros com músculo, cabeça, mãos, sapatos — e daí tira-se uma malha com normais suaves e
// pesos nos ossos de pose.js (os joelhos, a anca e os ombros dobram em vez de abrirem). A malha de cada tipo (ciclista,
// corredor, remador, peão) faz-se uma vez; de pessoa para pessoa mudam só as cores.
import * as THREE from "three";
import {BONES, B, BODY, bikePose, runPose, rowPose} from "./pose.js";

const {abs, min, max, hypot, sqrt, sin, cos, PI} = Math, clamp = (v, a, b) => max(a, min(b, v)), mix = (a, b, t) => a + (b - a) * t;
const ease = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const smin = (a, b, k) => { if (k <= 1e-5) return min(a, b); const h = max(k - abs(a - b), 0) / k; return min(a, b) - h * h * k * 0.25; };
const table = pts => (x, k) => { if (x <= pts[0][0]) return pts[0][k]; for (let i = 1; i < pts.length; i++) if (x <= pts[i][0]) { const a = pts[i - 1], b = pts[i], t = (x - a[0]) / (b[0] - a[0]); return mix(a[k], b[k], t * t * (3 - 2 * t) * 0.5 + t * 0.5); } return pts[pts.length - 1][k]; };

// ------------------------------------------------------------------ poses de base (onde a malha se desenha)
const limbAt = (o, ids, x, y, z, a, f, L1, L2, zEnd = z) => {        // dois ossos: ângulo `a` a partir da vertical, dobra `f`
  const kx = x + sin(a) * L1, ky = y - cos(a) * L1, ex = kx + sin(a + f) * L2, ey = ky - cos(a + f) * L2;
  o[ids[0]] = [x, y, z, a]; o[ids[1]] = [kx, ky, (z + zEnd) / 2, a + f]; o[ids[2]] = [ex, ey, zEnd, 0]; return [ex, ey];
};
function bindPose(kind) {
  if (kind === "bike") {                                              // tronco, braços e cabeça como na bicicleta; pernas a meio curso
    const o = bikePose(0).map(b => [...b]), h = o[B.pelvis];
    for (const [ids, z] of [[[B.thighL, B.shinL, B.footL], 0.1], [[B.thighR, B.shinR, B.footR], -0.1]]) limbAt(o, ids, h[0], h[1], z, 0.75, -1.05, BODY.thigh, BODY.shin);
    return o;
  }
  const o = runPose(0, 0, true, null, false).map(b => [...b]), h = o[B.pelvis], seat = kind === "row", sy = h[1] + BODY.torso;
  for (const [ids, s] of [[[B.thighL, B.shinL, B.footL], 1], [[B.thighR, B.shinR, B.footR], -1]]) limbAt(o, ids, h[0], h[1], s * BODY.hipZ, seat ? 1.0 : 0.12, seat ? -1.15 : -0.22, BODY.thigh, BODY.shin);
  for (const [ids, s] of [[[B.uarmL, B.farmL, B.handL], 1], [[B.uarmR, B.farmR, B.handR], -1]]) { const a = seat ? 0.9 : 0.34, f = kind === "run" ? 1.0 : 0.45; limbAt(o, ids, h[0], sy, s * BODY.shZ, a, f, BODY.uarm, BODY.farm); o[ids[2]][3] = a + f; }
  return o;
}
const local = (b, x, y) => { const c = cos(b[3]), s = sin(b[3]), dx = x - b[0], dy = y - b[1]; return [dx * c + dy * s, -dx * s + dy * c]; };

// ------------------------------------------------------------------ os volumes
// o tronco em corte: altura, meia profundidade, meia largura, avanço
const TORSO = table([[-0.13, 0.05, 0.08, -0.005], [-0.08, 0.095, 0.145, -0.012], [-0.02, 0.112, 0.168, -0.016], [0.06, 0.104, 0.158, -0.006], [0.15, 0.092, 0.137, 0.004], [0.26, 0.102, 0.146, 0.004], [0.36, 0.114, 0.160, 0.002],
  [0.44, 0.110, 0.166, -0.006], [0.5, 0.088, 0.156, -0.014], [0.545, 0.068, 0.118, -0.018], [0.585, 0.052, 0.066, -0.016], [0.62, 0.045, 0.05, -0.012]]);
const taper = (t, pts) => { for (let i = 1; i < pts.length; i++) if (t <= pts[i][0]) { const [a, u] = pts[i - 1], [b, v] = pts[i], q = clamp((t - a) / (b - a), 0, 1); return u + (v - u) * q * q * (3 - 2 * q); } return pts[pts.length - 1][1]; };
const THIGH = [[0, 0.088], [0.25, 0.086], [0.6, 0.070], [0.9, 0.055], [1, 0.054]], SHIN = [[0, 0.053], [0.12, 0.050], [0.32, 0.056], [0.6, 0.043], [0.9, 0.031], [1, 0.032]];
const UARM = [[0, 0.052], [0.3, 0.049], [0.65, 0.042], [1, 0.037]], FARM = [[0, 0.037], [0.2, 0.040], [0.55, 0.033], [1, 0.025]];
// roupa: quanto engrossa cada zona, por tipo de pessoa (os calções e as mangas acabam numa bainha que se vê)
const hem = (t, e) => 1 - ease(e - 0.005, e + 0.05, t);
const WEAR = {
  bike: {thigh: t => 0.003 * hem(t, 0.62), shin: () => 0, uarm: t => 0.003 * hem(t, 0.6), farm: () => 0, torso: () => 0.004, arch: 0.05},
  run: {thigh: t => (0.012 + 0.03 * t) * hem(t, 0.42), shin: () => 0, uarm: t => (0.007 + 0.016 * t) * hem(t, 0.52), farm: () => 0, torso: y => 0.009 + 0.012 * ease(0.12, -0.02, y), arch: 0},
  row: {thigh: t => 0.003 * hem(t, 0.45), shin: () => 0, uarm: () => 0, farm: () => 0, torso: () => 0.003, arch: 0},
  walk: {thigh: t => 0.010 + 0.004 * t, shin: t => 0.014 + 0.012 * t, uarm: t => 0.010 + 0.004 * t, farm: t => 0.012 * hem(t, 0.93), torso: y => 0.014 + 0.014 * ease(0.15, -0.05, y), arch: 0},
};
function limbField(b, len, prof, wear, push) {                       // um membro: cone macio com o músculo para um lado
  return (x, y, z) => { const [lx, ly] = local(b, x, y), t = clamp(-ly / len, 0, 1), r = taper(t, prof) + wear(t), cx = push * sin(PI * min(1, t * 1.5)) ; return [hypot(lx - cx, ly + t * len, (z - b[2]) * 1.06) - r, t]; };
}
function bodyField(kind, P) {
  const W = WEAR[kind], tb = P[B.torso], pb = P[B.pelvis];
  const torso = (x, y, z) => {
    const [lx, ly] = local(tb, x, y), h = clamp(ly, -0.13, 0.61), w = W.torso(h), a = TORSO(h, 1) + w, b = TORSO(h, 2) + w, cx = TORSO(h, 3) - W.arch * sin(PI * clamp(h / 0.56, 0, 1));
    const ex = (lx - cx) / a, ez = z / b, q = sqrt(sqrt(ex * ex * ex * ex + ez * ez * ez * ez + 1.7 * ex * ex * ez * ez));      // entre a elipse e o retângulo arredondado
    const side = (q - 1) * min(a, b), end = max(abs(ly - h), 0); return end > 0 ? hypot(max(side, 0), end) : side;
  };
  const glute = (x, y, z) => { const [lx, ly] = local(pb, x, y); return hypot(lx + 0.035, ly + 0.035, abs(z) - 0.066) - 0.098 - W.torso(0) * 0.8; };
  const sides = [["L", 1], ["R", -1]].map(([s, k]) => ({s, k, hip: P[B["thigh" + s]], sho: P[B["uarm" + s]],
    th: limbField(P[B["thigh" + s]], BODY.thigh, THIGH, W.thigh, 0.012), sh: limbField(P[B["shin" + s]], BODY.shin, SHIN, W.shin, -0.012),
    ua: limbField(P[B["uarm" + s]], BODY.uarm, UARM, W.uarm, 0.004), fa: limbField(P[B["farm" + s]], BODY.farm, FARM, W.farm, 0)}));
  const ids = sides.map(({s}) => [B["thigh" + s], B["shin" + s], B["uarm" + s], B["farm" + s]]);
  // devolve a distância; em `out` (se vier) as distâncias por osso e o parâmetro de cada membro
  return (x, y, z, out = null) => {
    const dt = torso(x, y, z), dg = glute(x, y, z); let d = smin(dt, dg, 0.06);
    if (out) { out.d.fill(9); out.t.fill(0); const ly = local(tb, x, y)[1]; out.d[B.torso] = dt + ease(0.05, -0.06, ly) * 0.05; out.d[B.pelvis] = min(dg, dt + ease(-0.05, 0.07, ly) * 0.06); out.ly = ly; out.lx = local(tb, x, y)[0]; }
    for (let i = 0; i < 2; i++) {
      const q = sides[i]; if (z * q.k < -0.06) continue;
      const [a, ta] = q.th(x, y, z), [b, tb2] = q.sh(x, y, z), [c, tc] = q.ua(x, y, z), [e, te] = q.fa(x, y, z);
      const leg = smin(a, b, 0.03), arm = smin(c, e, 0.022);
      d = smin(d, leg, 0.07 * (1 - ease(0.1, 0.2, hypot(x - q.hip[0], y - q.hip[1])))); d = smin(d, arm, 0.06 * (1 - ease(0.05, 0.13, hypot(x - q.sho[0], y - q.sho[1]))));
      if (out) { const I = ids[i]; out.d[I[0]] = a; out.d[I[1]] = b; out.d[I[2]] = c; out.d[I[3]] = e; out.t[I[0]] = ta; out.t[I[1]] = tb2; out.t[I[2]] = tc; out.t[I[3]] = te; }
    }
    return d;
  };
}
const ell = (x, y, z, cx, cy, cz, a, b, c) => { const X = (x - cx) / a, Y = (y - cy) / b, Z = (z - cz) / c, k0 = hypot(X, Y, Z), k1 = hypot(X / a, Y / b, Z / c); return k1 > 1e-9 ? k0 * (k0 - 1) / k1 : -min(a, b, c); };
const cone = (x, y, z, a, b, r0, r1) => { const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2], t = clamp(((x - a[0]) * dx + (y - a[1]) * dy + (z - a[2]) * dz) / (dx * dx + dy * dy + dz * dz), 0, 1); return hypot(x - a[0] - dx * t, y - a[1] - dy * t, z - a[2] - dz * t) - mix(r0, r1, t); };
// a cabeça (o nariz para +x; o centro na altura dos olhos) com o pescoço até ao colarinho
function headField(neck) {
  return (x, y, z) => {
    const Z = abs(z); let d = ell(x, y, z, -0.018, 0.028, 0, 0.098, 0.092, 0.077);
    d = smin(d, ell(x, y, z, 0.026, -0.045, 0, 0.066, 0.066, 0.057), 0.05); d = smin(d, ell(x, y, z, 0.062, -0.090, 0, 0.024, 0.018, 0.026), 0.035);
    d = smin(d, ell(x, y, Z, 0.055, -0.026, 0.038, 0.026, 0.022, 0.022), 0.03); d = smin(d, ell(x, y, Z, 0.070, 0.022, 0.026, 0.022, 0.011, 0.028), 0.022);
    d = -smin(-d, ell(x, y, Z, 0.094, 0.003, 0.033, 0.018, 0.012, 0.018), 0.012);
    d = smin(d, cone(x, y, z, [0.080, 0.014, 0], [0.104, -0.028, 0], 0.008, 0.0125), 0.014); d = smin(d, ell(x, y, Z, 0.092, -0.034, 0.011, 0.013, 0.009, 0.009), 0.008);
    d = smin(d, ell(x, y, z, 0.080, -0.060, 0, 0.012, 0.0075, 0.022), 0.010); d = min(d, max(ell(x, y, Z, -0.006, -0.004, 0.080, 0.021, 0.032, 0.011), -ell(x, y, Z, 0.002, -0.004, 0.092, 0.012, 0.02, 0.009)));
    return smin(d, cone(x, y, z, [-0.024, -0.05, 0], neck, 0.050, 0.055), 0.035);
  };
}
const hairField = long => (x, y, z) => { const cap = ell(x, y, z, -0.024, 0.034, 0, 0.108, 0.104, 0.088), line = -(-0.82 * (x - 0.052) + 0.57 * (y - 0.052)); let d = max(cap, line, -(y + 0.055) - max(0, -x) * 0.25);
  if (long) d = smin(d, max(ell(x, y, z, -0.062, -0.075, 0, 0.055, 0.12, 0.07), x + 0.012), 0.03); return d; };
const helmetField = (x, y, z) => { const t = 0.12, X = x * cos(t) + y * sin(t), Y = -x * sin(t) + y * cos(t); let d = smin(ell(X, Y, z, -0.018, 0.042, 0, 0.128, 0.098, 0.097), ell(X, Y, z, -0.082, 0.050, 0, 0.088, 0.066, 0.068), 0.05);
  d = max(d, -(Y - 0.018 - 0.10 * max(0, -X - 0.02) * 0.35)); return max(d, -vents(x, y, z)); };
const vents = (x, y, z) => { let v = 9; for (const [c, w, a, b] of [[0, 0.0095, 0.105, -0.11], [0.030, 0.0095, 0.095, -0.115], [0.058, 0.0085, 0.07, -0.09]]) v = min(v, cone(x, y, abs(z), [a, 0.112 - c * 0.42, c], [b, 0.120 - c * 0.5, c * 0.8], w, w * 1.15)); return v; };
const handField = fist => (x, y, z) => { let d = ell(x, y, z, 0.002, -0.042, 0, 0.018, 0.044, 0.036);
  for (let i = 0; i < 4; i++) { const k = -0.027 + i * 0.018, c = fist ? 0.03 : 0.012; d = smin(d, cone(x, y, z, [0.004, -0.076, k], [c, fist ? -0.098 : -0.112, k], 0.0095, 0.009), 0.008); d = smin(d, cone(x, y, z, [c, fist ? -0.098 : -0.112, k], [fist ? 0.044 : 0.026, fist ? -0.078 : -0.138, k], 0.009, 0.0075), 0.006); }
  return smin(d, cone(x, y, z, [0.012, -0.03, 0.026], [0.036, -0.066, 0.030], 0.012, 0.0095), 0.012); };
const shoeField = (x, y, z) => { let d = cone(x, y, z, [-0.022, -0.040, 0], [0.135, -0.049, 0], 0.041, 0.033); d = smin(d, ell(x, y, z, 0.085, -0.045, 0, 0.09, 0.034, 0.046), 0.03); d = smin(d, cone(x, y, z, [-0.012, 0.015, 0], [0.012, -0.03, 0], 0.040, 0.044), 0.03); return max(d, -(y + 0.071 - 0.010 * ease(0.09, 0.18, x)), y - 0.032); };

// ------------------------------------------------------------------ da distância à malha ("surface nets")
function polygonize(f, [x0, y0, z0, x1, y1, z1], h) {
  const nx = Math.ceil((x1 - x0) / h) + 1, ny = Math.ceil((y1 - y0) / h) + 1, nz = Math.ceil((z1 - z0) / h) + 1, V = new Float32Array(nx * ny * nz), I = (i, j, k) => (k * ny + j) * nx + i;
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx;) {      // longe da superfície salta células
    const v = f(x0 + i * h, y0 + j * h, z0 + k * h), n = max(1, Math.floor(abs(v) * 0.55 / h)); for (let q = 0; q < n && i < nx; q++, i++) V[I(i, j, k)] = v;
  }
  const id = new Int32Array(nx * ny * nz).fill(-1), pos = [], idx = [];
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    let n = 0, sx = 0, sy = 0, sz = 0; const c = [];
    for (let q = 0; q < 8; q++) c.push(V[I(i + (q & 1), j + (q >> 1 & 1), k + (q >> 2))]);
    for (let q = 0; q < 8; q++) for (let b = 1; b < 8; b <<= 1) if (!(q & b)) { const a = c[q], d = c[q | b]; if ((a < 0) === (d < 0)) continue; const t = a / (a - d); sx += (q & 1) + (b === 1 ? t : 0); sy += (q >> 1 & 1) + (b === 2 ? t : 0); sz += (q >> 2) + (b === 4 ? t : 0); n++; }
    if (!n) continue; id[I(i, j, k)] = pos.length / 3; pos.push(x0 + (i + sx / n) * h, y0 + (j + sy / n) * h, z0 + (k + sz / n) * h);
  }
  const quad = (a, b, c, d, flip) => { if (a < 0 || b < 0 || c < 0 || d < 0) return; flip ? idx.push(a, c, b, a, d, c) : idx.push(a, b, c, a, c, d); };
  for (let k = 1; k < nz - 1; k++) for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
    const s = V[I(i, j, k)] < 0;
    if (s !== V[I(i + 1, j, k)] < 0) quad(id[I(i, j - 1, k - 1)], id[I(i, j, k - 1)], id[I(i, j, k)], id[I(i, j - 1, k)], !s);
    if (s !== V[I(i, j + 1, k)] < 0) quad(id[I(i - 1, j, k - 1)], id[I(i - 1, j, k)], id[I(i, j, k)], id[I(i, j, k - 1)], !s);
    if (s !== V[I(i, j, k + 1)] < 0) quad(id[I(i - 1, j - 1, k)], id[I(i, j - 1, k)], id[I(i, j, k)], id[I(i - 1, j, k)], !s);
  }
  const N = pos.length / 3, P = new Float32Array(pos), G = new Float32Array(N * 3), e = h * 0.35;
  for (let v = 0; v < N; v++) {                                       // um passo até à superfície e a normal pelo gradiente
    let x = P[v * 3], y = P[v * 3 + 1], z = P[v * 3 + 2], gx, gy, gz, L;
    for (let q = 0; q < 2; q++) { gx = f(x + e, y, z) - f(x - e, y, z); gy = f(x, y + e, z) - f(x, y - e, z); gz = f(x, y, z + e) - f(x, y, z - e); L = hypot(gx, gy, gz) || 1; if (q) break; const d = clamp(f(x, y, z), -h / 2, h / 2); x -= gx / L * d; y -= gy / L * d; z -= gz / L * d; }
    P[v * 3] = x; P[v * 3 + 1] = y; P[v * 3 + 2] = z; G[v * 3] = gx / L; G[v * 3 + 1] = gy / L; G[v * 3 + 2] = gz / L;
  }
  return {pos: P, nor: G, idx: new Uint32Array(idx)};
}

// ------------------------------------------------------------------ cada tipo de corpo, uma vez (com os pesos e as zonas)
const NEAR = {[B.pelvis]: [B.torso, B.thighL, B.thighR], [B.torso]: [B.pelvis, B.uarmL, B.uarmR]};
for (const s of ["L", "R"]) { NEAR[B["thigh" + s]] = [B.pelvis, B.shinL, B.shinR].filter(b => b === B.pelvis || b === B["shin" + s]); NEAR[B["shin" + s]] = [B["thigh" + s]]; NEAR[B["uarm" + s]] = [B.torso, B["farm" + s]]; NEAR[B["farm" + s]] = [B["uarm" + s]]; }
const cache = new Map();
const once = (key, make) => { if (!cache.has(key)) cache.set(key, make()); return cache.get(key); };
export const bindOf = kind => once("bind/" + kind, () => bindPose(kind));
function torsoLimbs(kind, h) {
  return once(`corpo/${kind}/${h}`, () => {
    const P = bindOf(kind), f = bodyField(kind, P), xs = P.map(b => b[0]), ys = P.map(b => b[1]);
    const m = polygonize(f, [min(...xs) - 0.2, min(...ys) - 0.12, -0.32, max(...xs) + 0.2, P[B.torso][1] + 0.68, 0.32], h), N = m.pos.length / 3;
    const bone = new Uint8Array(N), t = new Float32Array(N), ly = new Float32Array(N), lx = new Float32Array(N), si = new Uint16Array(N * 4), sw = new Float32Array(N * 4), out = {d: new Float32Array(BONES.length), t: new Float32Array(BONES.length), ly: 0, lx: 0};
    for (let v = 0; v < N; v++) {
      f(m.pos[v * 3], m.pos[v * 3 + 1], m.pos[v * 3 + 2], out); let b = 0; for (let i = 1; i < out.d.length; i++) if (out.d[i] < out.d[b]) b = i;
      bone[v] = b; t[v] = out.t[b]; ly[v] = out.ly; lx[v] = out.lx;
      const c = [[b, 1]]; for (const n of NEAR[b]) { const w = 1 - (out.d[n] - out.d[b]) / 0.055; if (w > 0) c.push([n, w * w]); }
      c.sort((p, q) => q[1] - p[1]); c.length = min(4, c.length); const s = c.reduce((a, q) => a + q[1], 0); c.forEach(([n, w], i) => { si[v * 4 + i] = n; sw[v * 4 + i] = w / s; });
    }
    return {...m, bone, t, ly, lx, si, sw};
  });
}
const toGeo = m => { const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(m.pos.slice(), 3)); g.setAttribute("normal", new THREE.BufferAttribute(m.nor.slice(), 3)); g.setIndex(new THREE.BufferAttribute(m.idx, 1)); return g; };
const part = (key, f, box, h) => once(`${key}/${h}`, () => polygonize(f, box, h));

// ------------------------------------------------------------------ peças com cor e material
const _c = new THREE.Color(), _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(), _p = new THREE.Vector3(), _s = new THREE.Vector3();
export const SKIN = [0.5, 0, 0.25], CLOTH = [0.82, 0, 1], RUBBER = [0.85, 0, 0], PAINT = [0.28, 0.1, 0], METAL = [0.3, 0.9, 0], PLASTIC = [0.5, 0, 0];
// uma peça: geometria, cor (ou função das coordenadas) e osso; `mat` = [rugosidade, metal, tecido]
export function piece(geo, color, bone, at = null, mat = PLASTIC, skin = null) {
  const at1 = (x, y, z, v) => { let c = typeof color === "function" ? color(x, y, z, v) : color, m = mat; if (Array.isArray(c)) [c, m] = c; if (c.isColor) _c.copy(c); else _c.set(c); return [_c.r, _c.g, _c.b, m[0], m[1], m[2]]; };
  const P = geo.attributes.position, n = P.count, col = new Float32Array(n * 3), am = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { const c = at1(P.getX(i), P.getY(i), P.getZ(i), i); col.set(c.slice(0, 3), i * 3); am.set(c.slice(3), i * 3); }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3)); geo.setAttribute("eqMat", new THREE.BufferAttribute(am, 3));
  const out = {geo, bone}; if (skin) { out.si = skin.si; out.sw = skin.sw; }
  if (typeof color === "function" && geo.index) trim(out, at1);
  if (at) geo.applyMatrix4(_m.compose(_p.set(...(at.p || [0, 0, 0])), _q.setFromEuler(_e.set(...(at.r || [0, 0, 0]))), _s.set(...(at.s || [1, 1, 1]))));
  return out;
}
// corta os triângulos na linha onde a cor muda (uma bainha, uma meia, uma risca): a borda fica direita em vez de seguir a malha.
// `at1(x, y, z, v)` dá a cor num ponto; `v` é um vértice ou, no meio de uma aresta, [a, b, s]
export function trim(p, at1) {
  const g = p.geo, I = g.index.array, A = Object.fromEntries(["position", "normal", "color", "eqMat"].map(k => [k, Array.from(g.attributes[k].array)])), n0 = g.attributes.position.count, out = [], cuts = new Map(), extra = [];
  const key = v => A.color[v * 3] * 7.13 + A.color[v * 3 + 1] * 91.7 + A.color[v * 3 + 2] * 1217.3 + A.eqMat[v * 3] * 15013.1 + A.eqMat[v * 3 + 2] * 210011.9, same = (a, b) => abs(key(a) - key(b)) < 1e-4;
  const P = v => [A.position[v * 3], A.position[v * 3 + 1], A.position[v * 3 + 2]];
  const split = (a, b) => {                                           // devolve [vértice com a cor de a, vértice com a cor de b]
    const k = a < b ? a * 1e6 + b : b * 1e6 + a; let c = cuts.get(k);
    if (!c) {
      const [u, w] = a < b ? [a, b] : [b, a], pu = P(u), pw = P(w), ku = key(u); let lo = 0, hi = 1;
      const q = s => at1(mix(pu[0], pw[0], s), mix(pu[1], pw[1], s), mix(pu[2], pw[2], s), [u, w, s]), kq = c => c[0] * 7.13 + c[1] * 91.7 + c[2] * 1217.3 + c[3] * 15013.1 + c[5] * 210011.9;
      for (let i = 0; i < 7; i++) { const m = (lo + hi) / 2; if (abs(kq(q(m)) - ku) < 0.02) lo = m; else hi = m; }
      const s = clamp((lo + hi) / 2, 0.03, 0.97), nv = [0, 1, 2].map(i => mix(A.normal[u * 3 + i], A.normal[w * 3 + i], s)), L = hypot(...nv) || 1; c = [];
      for (const e of [u, w]) { c.push(A.position.length / 3); A.position.push(mix(pu[0], pw[0], s), mix(pu[1], pw[1], s), mix(pu[2], pw[2], s)); A.normal.push(nv[0] / L, nv[1] / L, nv[2] / L); for (const k of ["color", "eqMat"]) A[k].push(A[k][e * 3], A[k][e * 3 + 1], A[k][e * 3 + 2]); extra.push([u, w, s]); }
      cuts.set(k, c);
    }
    return a < b ? c : [c[1], c[0]];
  };
  for (let i = 0; i < I.length; i += 3) {
    let [a, b, c] = [I[i], I[i + 1], I[i + 2]]; const ab = same(a, b), bc = same(b, c), ca = same(c, a);
    if (ab && bc) { out.push(a, b, c); continue; }
    if (!ab && !bc && !ca) { out.push(a, b, c); continue; }
    if (ab) [a, b, c] = [c, a, b]; else if (ca) [a, b, c] = [b, c, a];   // `a` é o vértice de cor diferente
    const [p1, q1] = split(a, b), [p2, q2] = split(a, c); out.push(a, p1, p2, q1, b, c, q1, c, q2);
  }
  if (!cuts.size) return p;
  for (const k of Object.keys(A)) g.setAttribute(k, new THREE.BufferAttribute(new Float32Array(A[k]), 3)); g.setIndex(new THREE.BufferAttribute(new Uint32Array(out), 1));
  if (p.si) {                                                         // os pesos dos pontos novos: a mistura dos das duas pontas
    const si = new Uint16Array((n0 + extra.length) * 4), sw = new Float32Array(si.length); si.set(p.si); sw.set(p.sw);
    extra.forEach(([u, w, s], i) => { const m = new Map(); for (const [v, k] of [[u, 1 - s], [w, s]]) for (let j = 0; j < 4; j++) if (p.sw[v * 4 + j]) m.set(p.si[v * 4 + j], (m.get(p.si[v * 4 + j]) || 0) + k * p.sw[v * 4 + j]);
      const l = [...m].sort((x, y) => y[1] - x[1]).slice(0, 4), t = l.reduce((x, y) => x + y[1], 0); l.forEach(([b, k], j) => { si[(n0 + i) * 4 + j] = b; sw[(n0 + i) * 4 + j] = k / t; }); });
    p.si = si; p.sw = sw;
  }
  return p;
}
const shade = (hex, k) => new THREE.Color(hex).multiplyScalar(k);
// o corpo vestido. `o`: jersey, shorts, skin, hair, shoe, sole, sock, glove, helmet, trousers, sleeve ("curta"|"comprida"|nula), long
export function humanParts(o, kind = "run", detail = 1) {
  const h = detail > 1 ? 0.0135 : detail ? 0.017 : 0.024, hh = detail > 1 ? 0.0065 : detail ? 0.0085 : 0.0125, M = torsoLimbs(kind, h), bind = bindOf(kind), out = [];
  const jd = shade(o.jersey, 0.45), sd = shade(o.shorts, 0.6), white = new THREE.Color(0xe9e9e6), dark = new THREE.Color(0x17191d), skin = new THREE.Color(o.skin), lip = shade(o.skin, 0.72).lerp(new THREE.Color(0x9c3b3b), 0.25);
  const T = B.torso, isUa = b => b === B.uarmL || b === B.uarmR, isFa = b => b === B.farmL || b === B.farmR, isTh = b => b === B.thighL || b === B.thighR;
  const paint = (x, y, z, v) => {
    let b, t, ly, lx; if (Array.isArray(v)) { const [u, w, s] = v; b = M.bone[s < 0.5 ? u : w]; const at = k => mix(M[k][u], M[k][w], s); t = M.bone[u] === M.bone[w] ? at("t") : M.t[s < 0.5 ? u : w]; ly = at("ly"); lx = at("lx"); } else { b = M.bone[v]; t = M.t[v]; ly = M.ly[v]; lx = M.lx[v]; }
    if (b === B.pelvis || (isTh(b) && t < 0.13 && ly > (kind === "bike" ? -0.005 : -0.04))) b = T;
    if (b === T) {
      if (kind === "row") return ly > 0.47 && abs(z) < 0.1 ? [skin, SKIN] : [ly < 0.16 ? o.shorts : ly < 0.2 ? white : o.jersey, CLOTH];
      if (ly < (kind === "bike" ? -0.005 : -0.04)) return [o.shorts, CLOTH];
      if (kind === "bike") {                                         // camisola de ciclista: painéis dos lados, faixa e bolsos atrás
        if (ly > 0.565) return [dark, CLOTH]; if (abs(z) > 0.118 && ly < 0.36) return [jd, CLOTH]; if (ly > 0.285 && ly < 0.335) return [white, CLOTH];
        if (lx < -0.05 && ly > 0.03 && ly < 0.17 && (abs(abs(z) - 0.042) < 0.006 || ly > 0.158)) return [jd, CLOTH];
      } else if (ly > 0.56 + lx * 0.35) return [skin, SKIN]; else if (kind === "run" && abs(z) > 0.128 && ly < 0.4) return [jd, CLOTH];
      return [o.jersey, CLOTH];
    }
    if (isTh(b)) { if (o.trousers != null) return [o.trousers, CLOTH]; const e = kind === "bike" ? 0.62 : kind === "row" ? 0.45 : 0.42; return t < e ? [kind === "bike" && t > e - 0.07 ? sd : o.shorts, CLOTH] : [skin, SKIN]; }
    if (isUa(b)) { if (o.sleeve === "comprida") return [o.jersey, CLOTH]; if (kind === "row") return [skin, SKIN]; const e = kind === "bike" ? 0.6 : 0.52; return t < e ? [kind === "bike" && t > e - 0.09 ? jd : o.jersey, CLOTH] : [skin, SKIN]; }
    if (isFa(b)) return o.sleeve === "comprida" && t < 0.93 ? [o.jersey, CLOTH] : [skin, SKIN];
    if (o.trousers != null) return [o.trousers, CLOTH];
    return o.sock != null && t > 0.74 ? [o.sock, CLOTH] : [skin, SKIN];
  };
  const body = piece(toGeo(M), paint, null, null, CLOTH, M); out.push(body);
  // a cabeça: o pescoço vai até ao tronco (o sítio depende da pose do tipo de corpo)
  const hb = bind[B.head], tb = bind[T], ca = cos(tb[3]), sa = sin(tb[3]), nx = -0.018, ny = 0.555, wx = tb[0] + nx * ca - ny * sa, wy = tb[1] + nx * sa + ny * ca, [ax, ay] = local(hb, wx, wy);
  const head = part("cabeca/" + kind, headField([ax, ay, 0]), [-0.17, min(ay, -0.13) - 0.075, -0.11, 0.135, 0.14, 0.11], hh);
  const eye = new THREE.Color(0x2a211c), stubble = shade(o.skin, 0.93);
  out.push(piece(toGeo(head), (x, y, z) => { const Z = abs(z);
    if (x > 0.066 && hypot(y - 0.002, (Z - 0.032) * 0.62) < 0.0085) return [eye, [0.15, 0, 0]];
    if (x > 0.062 && abs(y - 0.0275 + (Z - 0.028) * (Z - 0.028) * 9) < 0.0042 && Z > 0.012 && Z < 0.052) return [shade(o.hair, 0.8), SKIN];
    if (x > 0.072 && hypot((y + 0.0605) * 2.6, z) < 0.022) return [lip, SKIN];
    return [o.beard && y < -0.045 && x > 0.0 && y > -0.12 ? shade(o.hair, 1).lerp(skin, 0.45) : stubble, SKIN]; }, B.head));
  if (o.helmet != null) {
    const hc = new THREE.Color(o.helmet), hd = new THREE.Color(0x101215);
    out.push(piece(toGeo(part("capacete", helmetField, [-0.19, -0.03, -0.12, 0.13, 0.16, 0.12], hh)), (x, y, z) => vents(x, y, z) < 0.0035 ? [hd, RUBBER] : y < 0.012 ? [hd, PLASTIC] : [hc, [0.25, 0, 0]], B.head));
    const lens = new THREE.SphereGeometry(0.1, 20, 4, PI - 0.95, 1.9, PI * 0.445, PI * 0.115); out.push(piece(lens, 0x121417, B.head, {p: [0.004, 0.006, 0], s: [1.08, 1.0, 0.92]}, [0.07, 0.5, 0]));
    for (const s of [1, -1]) out.push(piece(new THREE.BoxGeometry(0.1, 0.006, 0.004), 0x17191d, B.head, {p: [0.02, 0.006, s * 0.083], r: [0, s * 0.18, 0]}));
  } else out.push(piece(toGeo(part("cabelo/" + !!o.long, hairField(o.long), [-0.15, -0.21, -0.11, 0.12, 0.16, 0.11], hh)), (x, y, z) => [shade(o.hair, 0.8 + 0.4 * abs(sin(z * 160 + x * 60))), [0.55, 0, 0.6]], B.head));
  // mãos e sapatos
  const fist = kind === "bike" || kind === "row" || kind === "run", hand = part("mao/" + fist, handField(fist), [-0.04, -0.17, -0.06, 0.075, 0.03, 0.06], hh * 0.9), shoe = part("sapato", shoeField, [-0.09, -0.1, -0.07, 0.2, 0.06, 0.07], hh);
  for (const s of ["L", "R"]) {
    const g = toGeo(hand); if (s === "L") { g.applyMatrix4(_m.makeScale(1, 1, -1)); const I = g.index.array.slice(); for (let i = 0; i < I.length; i += 3) [I[i], I[i + 1]] = [I[i + 1], I[i]]; g.setIndex(new THREE.BufferAttribute(I, 1)); }
    out.push(piece(g, o.glove != null ? (x, y) => y > -0.09 ? [o.glove, CLOTH] : [skin, SKIN] : [skin, SKIN], B["hand" + s]));
    out.push(piece(toGeo(shoe), (x, y, z) => y < -0.055 ? [o.sole, RUBBER] : y > 0.018 ? [o.sock ?? o.trousers ?? shade(o.shoe, 0.8), CLOTH] : x > 0.02 && x < 0.1 && abs(z) < 0.02 && y > -0.03 ? [shade(o.shoe, 0.55), CLOTH] : x < -0.02 && y > -0.035 ? [shade(o.shoe, 0.6), CLOTH] : [o.shoe, [0.45, 0, 0.3]], B["foot" + s]));
  }
  return out;
}

// ------------------------------------------------------------------ o material e a malha com ossos
let MAT = null;
export function bodyMaterial() {
  if (MAT) return MAT;
  MAT = new THREE.MeshStandardMaterial({vertexColors: true, roughness: 1, metalness: 1, envMapIntensity: 1}); MAT.userData.shared = true;
  MAT.onBeforeCompile = sh => {
    sh.vertexShader = "attribute vec3 eqMat; varying vec3 vEqMat; varying vec3 vBind;\n" + sh.vertexShader.replace("#include <begin_vertex>", "#include <begin_vertex>\n vEqMat = eqMat; vBind = position;");
    sh.fragmentShader = `varying vec3 vEqMat; varying vec3 vBind;
      float eqH(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
      float eqN(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(mix(eqH(i), eqH(i + vec3(1,0,0)), f.x), mix(eqH(i + vec3(0,1,0)), eqH(i + vec3(1,1,0)), f.x), f.y), mix(mix(eqH(i + vec3(0,0,1)), eqH(i + vec3(1,0,1)), f.x), mix(eqH(i + vec3(0,1,1)), eqH(i + vec3(1,1,1)), f.x), f.y), f.z); }\n` + sh.fragmentShader
      .replace("#include <roughnessmap_fragment>", "float roughnessFactor = vEqMat.x;").replace("#include <metalnessmap_fragment>", "float metalnessFactor = vEqMat.y;")
      // pregas da roupa (e a pele não completamente lisa): um relevo largo e um fino, tirados do sítio no corpo
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
        if (vEqMat.z > 0.05) { float k = vEqMat.z, far = smoothstep(14.0, 5.0, length(vViewPosition));
          float w = eqN(vBind * vec3(26.0, 13.0, 22.0)) + 0.5 * eqN(vBind * vec3(48.0, 30.0, 44.0) + 7.0); vec3 dx = dFdx(-vViewPosition), dy = dFdy(-vViewPosition), a = cross(dy, normal), b = cross(normal, dx);
          float det = dot(dx, a); normal = normalize(abs(det) * normal - sign(det) * (dFdx(w) * a + dFdy(w) * b) * 0.0085 * k * far); }`)
      .replace("#include <color_fragment>", "#include <color_fragment>\n diffuseColor.rgb *= 1.0 - 0.10 * vEqMat.z * eqN(vBind * 34.0);");
  };
  MAT.customProgramCacheKey = () => "eq-corpo"; return MAT;
}
// junta as peças numa malha com ossos; `kind` diz a pose em que o corpo foi desenhado (os outros ossos partem da origem)
export function skinned(parts, nBones, kind = null) {
  let nv = 0, ni = 0; for (const p of parts) { nv += p.geo.attributes.position.count; ni += p.geo.index ? p.geo.index.count : p.geo.attributes.position.count; }
  const pos = new Float32Array(nv * 3), nor = new Float32Array(nv * 3), col = new Float32Array(nv * 3), am = new Float32Array(nv * 3), si = new Uint16Array(nv * 4), sw = new Float32Array(nv * 4), idx = new Uint32Array(ni);
  const rest = Array.from({length: nBones}, (_, i) => { const m = new THREE.Matrix4(), b = kind && i < BONES.length ? bindOf(kind)[i] : null; if (b) m.makeRotationZ(b[3]).setPosition(b[0], b[1], b[2]); return m; });
  let v = 0, k = 0;
  for (const p of parts) {
    const g = p.geo, n = g.attributes.position.count; if (p.bone != null) g.applyMatrix4(rest[p.bone]);
    pos.set(g.attributes.position.array, v * 3); nor.set(g.attributes.normal.array, v * 3); col.set(g.attributes.color.array, v * 3); am.set(g.attributes.eqMat.array, v * 3);
    if (p.si) { si.set(p.si, v * 4); sw.set(p.sw, v * 4); } else for (let i = 0; i < n; i++) { si[(v + i) * 4] = p.bone; sw[(v + i) * 4] = 1; }
    if (g.index) for (let i = 0; i < g.index.count; i++) idx[k++] = g.index.array[i] + v; else for (let i = 0; i < n; i++) idx[k++] = v + i;
    v += n; g.dispose();
  }
  const geo = new THREE.BufferGeometry(), A = (n, a, s) => geo.setAttribute(n, new THREE.BufferAttribute(a, s));
  A("position", pos, 3); A("normal", nor, 3); A("color", col, 3); A("eqMat", am, 3); A("skinIndex", si, 4); A("skinWeight", sw, 4); geo.setIndex(new THREE.BufferAttribute(idx, 1));
  const mesh = new THREE.SkinnedMesh(geo, bodyMaterial()), bones = rest.map(() => new THREE.Bone()); mesh.add(...bones);
  mesh.bind(new THREE.Skeleton(bones, rest.map(m => m.clone().invert())), new THREE.Matrix4());
  mesh.frustumCulled = false; mesh.castShadow = mesh.receiveShadow = true; return {mesh, bones};
}
