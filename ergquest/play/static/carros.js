// Os carros (estacionados e a circular): uma carroçaria curva feita de secções ao longo do comprimento, com vidros,
// pilares, cavas das rodas, faróis, para-choques, matrícula e jantes. Quatro peças com a mesma origem (no chão, ao
// centro, a frente em +x): a pintada, os vidros, os pormenores (cores nos vértices) e as rodas.
import * as THREE from "three";

const lerp = (a, b, t) => a + (b - a) * t;
const curve = pts => x => { if (x <= pts[0][0]) return pts[0][1]; for (let i = 1; i < pts.length; i++) if (x <= pts[i][0]) { const [a, u] = pts[i - 1], [b, v] = pts[i], t = (x - a) / (b - a); return lerp(u, v, t * t * (3 - 2 * t)); } return pts[pts.length - 1][1]; };
// um utilitário de cinco portas (4,1 m): a cintura, o tejadilho, a largura e o fundo em função de x
const BELT = curve([[-2.05, 0.62], [-1.98, 0.93], [-1.5, 0.98], [0.75, 0.95], [1.1, 0.92], [1.75, 0.76], [2.0, 0.60], [2.06, 0.5]]);
const ROOF = curve([[-1.85, 0.98], [-1.45, 1.36], [-0.9, 1.46], [-0.1, 1.48], [0.35, 1.43], [1.12, 0.94]]);
const HALF = curve([[-2.05, 0.66], [-1.9, 0.79], [-1.2, 0.865], [0.9, 0.865], [1.6, 0.81], [1.95, 0.68], [2.06, 0.5]]);
const LOW = curve([[-2.05, 0.36], [-1.85, 0.24], [1.8, 0.2], [2.06, 0.3]]);

function grid(rows, flip = false) {
  // rows: filas de pontos [x, y, z]; devolve a malha com normais suaves
  const pos = [], idx = [], n = rows[0].length;
  for (const r of rows) for (const p of r) pos.push(...p);
  for (let i = 0; i + 1 < rows.length; i++) for (let j = 0; j + 1 < n; j++) { const a = i * n + j, b = a + 1, c = a + n, d = c + 1; idx.push(...(flip ? [a, c, b, b, c, d] : [a, b, c, b, d, c])); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals();
  let out = 0; const N = g.attributes.normal; for (let i = 0; i < N.count; i++) out += N.getX(i) * pos[i * 3] + N.getY(i) * (pos[i * 3 + 1] - 0.7) + N.getZ(i) * pos[i * 3 + 2];
  if (out < 0) return grid(rows, !flip);                              // as faces sempre viradas para fora do carro
  return g.toNonIndexed();
}
function join(list, color = false) {
  const pos = [], nor = [], col = [], c = new THREE.Color();
  for (const [g0, k] of list) { const g = g0.index ? g0.toNonIndexed() : g0; pos.push(...g.attributes.position.array); nor.push(...g.attributes.normal.array); if (color) { c.set(k); for (let i = 0; i < g.attributes.position.count; i++) col.push(c.r, c.g, c.b); } }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
  if (color) g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3)); return g;
}
const box = (sx, sy, sz, x, y, z, ry = 0, rz = 0) => new THREE.BoxGeometry(sx, sy, sz).rotateZ(rz).rotateY(ry).translate(x, y, z);

// far: rodas e pormenores mais simples, para os carros a mais de 60 m
export function carGeometries(far = false) {
  const xs = [-2.05, -2.02, -1.95, -1.82, -1.6, -1.3, -1.0, -0.6, -0.2, 0.2, 0.6, 0.9, 1.15, 1.4, 1.65, 1.82, 1.94, 2.02, 2.06];
  // a carroçaria até à cintura (dá a volta de um lado ao outro por cima)
  const ring = x => { const w = HALF(x), b = BELT(x), l = LOW(x), h = b - l, side = [[w * 0.9, l], [w * 0.985, l + h * 0.14], [w, l + h * 0.42], [w * 0.99, l + h * 0.66], [w * 0.965, l + h * 0.86], [w * 0.915, b - 0.012], [w * 0.8, b + 0.012], [w * 0.4, b + 0.032], [0, b + 0.038]];
    return [...side.map(([z, y]) => [x, y, z]), ...side.slice(0, -1).reverse().map(([z, y]) => [x, y, -z])]; };
  const body = grid(xs.map(ring));
  const cap = (x, s) => { const R = ring(x), pos = []; for (let i = 0; i + 1 < R.length / 2; i++) { const a = R[i], b = R[i + 1], c = R[R.length - 2 - i], d = R[R.length - 1 - i], q = s > 0 ? [a, d, c, a, c, b] : [a, c, d, a, b, c]; for (const p of q) pos.push(...p); }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.computeVertexNormals(); return g; };
  // o habitáculo: tejadilho e pilares pintados; os vidros por dentro
  const top = [-1.62, -1.45, -1.2, -0.9, -0.5, -0.1, 0.2, 0.42], zr = x => 0.6 - 0.05 * Math.max(0, x - 0.1) * 2, roof = grid(top.map(x => { const y = ROOF(x), z = zr(x); return [[z + 0.02, y - 0.05], [z - 0.02, y - 0.012], [z * 0.75, y + 0.012], [0, y + 0.028], [-z * 0.75, y + 0.012], [-z + 0.02, y - 0.012], [-z - 0.02, y - 0.05]].map(([zz, yy]) => [x, yy, zz]); }));
  const wall = (x, t, s) => { const b = BELT(x), r = Math.max(b, ROOF(x) - 0.045); return [x, lerp(b - 0.01, r, t), s * lerp(HALF(x) * 0.93, zr(Math.min(0.42, x)) + 0.02, (lerp(b, r, t) - b) / 0.5)]; };
  const gx = [-1.83, -1.62, -1.45, -1.2, -0.9, -0.5, -0.1, 0.2, 0.42, 0.7, 0.95, 1.12];
  const glass = [], paint = [[body], [cap(-2.05, -1)], [cap(2.06, 1)], [roof]];
  for (const s of [1, -1]) glass.push([grid(gx.map(x => [0, 0.5, 1].map(t => wall(x, t, s))), s < 0)]);
  const across = (list) => grid(list.map(x => { const a = wall(x, 1, 1); return [1, 0.5, 0, -0.5, -1].map(k => [x, a[1] + (1 - k * k) * 0.02, a[2] * k]); }));
  glass.push([across([0.42, 0.6, 0.8, 1.0, 1.12])], [across([-1.83, -1.74, -1.62])]);
  const strip = (a, b, w, s) => { const o = 0.008 * s, A = wall(a[0], a[1], s), B = wall(b[0], b[1], s), A2 = wall(a[0] + w, a[1], s), B2 = wall(b[0] + w, b[1], s), g = grid([[A, B], [A2, B2]].map(r => r.map(p => [p[0], p[1] + 0.004, p[2] + o])), s < 0); return g; };
  for (const s of [1, -1]) { paint.push([strip([0.98, 0], [0.4, 1], 0.09, s)], [strip([-1.62, 0], [-1.42, 1], 0.24, s)]); }
  // pormenores
  const D = [], K = 0x15171a, G = 0x2b2e32;
  for (const s of [1, -1]) {
    D.push([strip([-0.3, 0], [-0.32, 1], 0.09, s), K], [strip([-1.8, 0], [1.0, 0], 0.001, s), K]);
    if (!far) D.push([new THREE.SphereGeometry(1, 14, 8).scale(0.2, 0.062, 0.1).rotateZ(-0.2).rotateY(-0.55 * s).translate(1.8, 0.665, 0.6 * s), 0xe9edf0], [new THREE.SphereGeometry(1, 12, 8).scale(0.09, 0.12, 0.09).translate(-1.925, 0.79, 0.665 * s), 0x8e1216]);
    D.push([box(0.12, 0.11, 0.17, 0.82, 1.0, 0.93 * s), K], [box(0.015, 0.52, 0.012, -0.28, 0.62, 0.862 * s), G], [box(0.015, 0.5, 0.012, 0.78, 0.62, 0.862 * s), G]);
    if (!far) for (const x of [-0.12, -1.02]) D.push([box(0.16, 0.022, 0.03, x, 0.80, 0.868 * s), G]);
    D.push([box(2.0, 0.07, 0.03, -0.02, 0.25, 0.845 * s), K]);
    for (const x of [1.28, -1.24]) { const g = new THREE.CircleGeometry(0.375, far ? 8 : 18, 0, Math.PI).toNonIndexed(); if (s < 0) g.rotateY(Math.PI); g.translate(x, 0.3, s * (HALF(x) + 0.006)); D.push([g, 0x08090a]);
      const lowr = new THREE.PlaneGeometry(0.75, 0.16).toNonIndexed(); if (s < 0) lowr.rotateY(Math.PI); lowr.translate(x, 0.24, s * (HALF(x) + 0.004)); D.push([lowr, 0x08090a]); }
  }
  D.push([box(0.1, 0.15, 0.95, 2.02, 0.36, 0), K], [box(0.05, 0.07, 0.7, 2.045, 0.52, 0), K], [box(0.1, 0.17, 1.15, -2.02, 0.36, 0), K]);
  D.push([box(0.02, 0.11, 0.52, 2.078, 0.42, 0), 0xe8e8e4], [box(0.02, 0.11, 0.52, -2.068, 0.66, 0), 0xe8e8e4], [box(0.024, 0.11, 0.045, 2.079, 0.42, 0.24), 0x1b4fa8], [box(0.024, 0.11, 0.045, -2.069, 0.66, -0.24), 0x1b4fa8]);
  // as rodas: pneu arredondado e jante com raios
  const W = [];
  for (const x of [1.28, -1.24]) for (const s of [1, -1]) {
    const tire = new THREE.LatheGeometry((far ? [[0.318, -0.1], [0.318, 0.1], [0.2, 0.1]] : [[0.2, -0.1], [0.285, -0.105], [0.312, -0.075], [0.318, 0], [0.312, 0.075], [0.285, 0.105], [0.2, 0.1]]).map(([r, y]) => new THREE.Vector2(r, y)), far ? 10 : 18).rotateX(Math.PI / 2 * s);
    const at = g => g.translate(x, 0.318, s * (HALF(x) - 0.075));
    W.push([at(tire), 0x141516], [at(new THREE.CircleGeometry(0.205, far ? 10 : 18).translate(0, 0, 0.07).rotateY(s > 0 ? 0 : Math.PI)), far ? 0x7b7e82 : 0x3a3d40]);
    if (far) continue;
    for (let i = 0; i < 5; i++) W.push([at(new THREE.BoxGeometry(0.05, 0.19, 0.02).translate(0, 0.1, 0.082).rotateZ(i / 5 * Math.PI * 2).rotateY(s > 0 ? 0 : Math.PI)), 0xa9adb1]);
    W.push([at(new THREE.CircleGeometry(0.045, 10).translate(0, 0, 0.096).rotateY(s > 0 ? 0 : Math.PI)), 0x777b80]);
  }
  return {carro: join(paint), vidros: join(glass), detalhe: join(D, true), rodas: join(W, true)};
}
export const CAR_COLORS = ["#e6e6e3", "#dfdfdc", "#aeb1b4", "#8a8d91", "#5d6165", "#26282b", "#1c1e21", "#23304a", "#6a1f22", "#c4bca9", "#486076", "#33493b"];
