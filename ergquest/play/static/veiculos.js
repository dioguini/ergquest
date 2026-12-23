// Os veículos da cidade, desenhados no jogo (sem imagens de fora): o elétrico amarelo remodelado, o articulado da
// linha 15, o Metro Sul do Tejo, os ascensores e o cacilheiro; e os carris (com a catenária) por onde andam.
// Cada modelo é feito de caixas e cilindros com as cores nos vértices (uma malha por secção).
// Coordenadas do modelo: x para a frente, y para cima, z para a direita; a origem no chão, ao centro.
import * as THREE from "three";

const _c = new THREE.Color(), _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(), _p = new THREE.Vector3(), _s = new THREE.Vector3();
const YELLOW = 0xf2b705, CREAM = 0xf1ead8, DARK = 0x22262e, GLASS = 0x1b2633, METAL = 0x8d939c, WHITE = 0xf4f4f2;

// junta peças (geometria, cor) numa só geometria com as cores nos vértices
class Kit {
  constructor() { this.parts = []; }
  add(geo, color, at = {}) {
    if (geo.index) geo = geo.toNonIndexed();
    geo.applyMatrix4(_m.compose(_p.set(...(at.p || [0, 0, 0])), _q.setFromEuler(_e.set(...(at.r || [0, 0, 0]))), _s.set(...(at.s || [1, 1, 1]))));
    this.parts.push([geo, color]); return this;
  }
  box(sx, sy, sz, x, y, z, color, r) { return this.add(new THREE.BoxGeometry(sx, sy, sz), color, {p: [x, y, z], r}); }
  cyl(r, h, x, y, z, color, rot = [Math.PI / 2, 0, 0], seg = 10) { return this.add(new THREE.CylinderGeometry(r, r, h, seg), color, {p: [x, y, z], r: rot}); }
  rod(a, b, r, color) {
    const d = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]), L = d.length();
    const g = new THREE.CylinderGeometry(r, r, L, 5).toNonIndexed();
    g.applyQuaternion(_q.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()));
    g.translate((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
    this.parts.push([g, color]); return this;
  }
  geometry() {
    let n = 0; for (const [g] of this.parts) n += g.attributes.position.count;
    const pos = new Float32Array(n * 3), nor = new Float32Array(n * 3), col = new Float32Array(n * 3);
    let k = 0;
    for (const [g, color] of this.parts) {
      pos.set(g.attributes.position.array, k * 3); nor.set(g.attributes.normal.array, k * 3);
      _c.set(color);
      for (let i = 0; i < g.attributes.position.count; i++) { col[(k + i) * 3] = _c.r; col[(k + i) * 3 + 1] = _c.g; col[(k + i) * 3 + 2] = _c.b; }
      k += g.attributes.position.count; g.dispose();
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3)); geo.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    return geo;
  }
}

// uma caixa de elétrico (secção) com janelas: `low` a cor de baixo, `high` a de cima, `cab` as pontas com cabine
function tramBox(K, len, w, {low, high, band, roof, cabF = false, cabB = false, floor = 0.42, winTop = 2.35}) {
  const L2 = len / 2;
  K.box(len - 1.4, 0.32, w - 0.4, 0, floor - 0.12, 0, DARK);                               // o estrado e os bogies
  for (const x of [-L2 + 1.6, L2 - 1.6]) for (const z of [w / 2 - 0.55, -(w / 2 - 0.55)]) K.cyl(0.32, 0.14, x, 0.32, z, 0x15181d);
  K.box(len, 1.0, w, 0, floor + 0.5, 0, low);                                              // a parte de baixo
  K.box(len + 0.02, 0.09, w + 0.02, 0, floor + 1.04, 0, band);                             // o friso
  K.box(len - 0.3, winTop - floor - 1.08, w - 0.12, 0, (floor + 1.08 + winTop) / 2, 0, GLASS);    // as janelas
  const n = Math.max(2, Math.round(len / 1.05));
  for (let i = 0; i <= n; i++) K.box(0.13, winTop - floor - 1.08, w + 0.01, -L2 + 0.15 + (len - 0.3) * i / n, (floor + 1.08 + winTop) / 2, 0, high);
  K.box(len, 0.2, w + 0.02, 0, winTop + 0.08, 0, high);                                     // por cima das janelas
  K.box(len - 0.3, 0.16, w - 0.2, 0, winTop + 0.25, 0, roof);                              // o tejadilho
  for (const [cab, s] of [[cabF, 1], [cabB, -1]]) {
    if (!cab) continue;
    K.box(0.06, 0.85, w - 0.5, s * (L2 + 0.01), floor + 1.55, 0, GLASS);                   // o vidro da frente
    K.box(0.1, 0.24, 0.9, s * (L2 + 0.04), winTop + 0.12, 0, 0x2a2205);                    // o letreiro
    K.box(0.08, 0.14, 0.7, s * (L2 + 0.07), winTop + 0.12, 0, 0xffb547);
    for (const z of [0.7, -0.7]) K.cyl(0.09, 0.06, s * (L2 + 0.03), floor + 0.55, z, s > 0 ? 0xfff6d8 : 0xd8263a, [0, 0, Math.PI / 2], 8);
  }
}

// ---------------------------------------------------------------- os modelos
// remodelado: o elétrico amarelo pequeno das colinas, com o trólei
function remodelado() {
  const K = new Kit();
  tramBox(K, 8.4, 2.3, {low: YELLOW, high: YELLOW, band: WHITE, roof: CREAM, cabF: true, cabB: true});
  K.box(5.2, 0.22, 1.3, 0, 2.86, 0, CREAM);
  K.box(0.5, 0.18, 0.5, -1.4, 3.04, 0, DARK);
  K.rod([-1.4, 3.1, 0], [2.6, 5.75, 0], 0.035, DARK);                                       // o trólei, encostado à catenária
  K.box(0.34, 0.06, 0.12, 2.65, 5.78, 0, METAL);
  return [K.geometry()];
}
// articulado (linha 15): três secções, amarelo em baixo e branco em cima, com pantógrafo
function articulado() {
  const out = [];
  for (let i = 0; i < 3; i++) {
    const K = new Kit();
    tramBox(K, 7.85, 2.4, {low: YELLOW, high: WHITE, band: DARK, roof: 0xd9dadc, cabF: i === 0, cabB: i === 2, floor: 0.35, winTop: 2.4});
    if (i === 1) { K.box(1.6, 0.12, 1.4, 0, 2.85, 0, DARK); K.rod([-0.6, 2.9, 0], [0, 3.55, 0], 0.03, DARK); K.rod([0.6, 2.9, 0], [0, 3.55, 0], 0.03, DARK); K.rod([0, 3.55, -0.7], [0, 3.55, 0.7], 0.03, DARK); }
    if (i < 2) K.box(0.3, 2.0, 1.9, -3.98, 1.45, 0, 0x3a3f47);                              // o fole
    out.push(K.geometry());
  }
  return out;
}
// Metro Sul do Tejo: cinco secções brancas com a faixa verde
function mst() {
  const out = [];
  for (let i = 0; i < 5; i++) {
    const K = new Kit();
    tramBox(K, 6.25, 2.65, {low: WHITE, high: WHITE, band: 0x2f9e6a, roof: 0xd9dadc, cabF: i === 0, cabB: i === 4, floor: 0.35, winTop: 2.55});
    K.box(6.26, 0.32, 2.66, 0, 0.62, 0, 0x2f9e6a);
    if (i === 2) { K.box(1.8, 0.12, 1.4, 0, 3.0, 0, DARK); K.rod([-0.7, 3.05, 0], [0, 3.6, 0], 0.03, DARK); K.rod([0.7, 3.05, 0], [0, 3.6, 0], 0.03, DARK); K.rod([0, 3.6, -0.7], [0, 3.6, 0.7], 0.03, DARK); }
    out.push(K.geometry());
  }
  return out;
}
// ascensor: a caixa em degraus (o chão de cada compartimento fica direito na rampa); +x é para cima
function ascensor(slope) {
  const K = new Kit(), n = 3, cl = 8.4 / n;
  for (let i = 0; i < n; i++) {
    const x = -4.2 + cl * (i + 0.5), y = x * slope;
    K.box(cl - 0.05, 0.9, 2.1, x, y + 0.85, 0, YELLOW);
    K.box(cl - 0.2, 0.9, 2.02, x, y + 1.75, 0, GLASS);
    for (const dx of [-cl / 2 + 0.08, cl / 2 - 0.08]) K.box(0.12, 0.9, 2.11, x + dx, y + 1.75, 0, YELLOW);
    K.box(cl + 0.02, 0.2, 2.16, x, y + 2.3, 0, CREAM);
    K.box(cl * 0.9, 0.35, 1.9, x, y + 0.25, 0, DARK);
  }
  K.rod([-4.2, -4.2 * slope + 0.1, 0], [4.2, 4.2 * slope + 0.1, 0], 0.06, DARK);           // a viga do chassis
  return [K.geometry()];
}
// cacilheiro: casco cor de laranja, cabines brancas, a ponte de comando em cima (dá para os dois lados)
function cacilheiro() {
  const K = new Kit(), L = 40, B = 9.6;
  const plan = new THREE.Shape(), r = B / 2;
  plan.moveTo(-L / 2 + r, -r); plan.lineTo(L / 2 - r, -r); plan.quadraticCurveTo(L / 2 + 0.5, 0 - r, L / 2 + 0.5, 0); plan.quadraticCurveTo(L / 2 + 0.5, r, L / 2 - r, r);
  plan.lineTo(-L / 2 + r, r); plan.quadraticCurveTo(-L / 2 - 0.5, r, -L / 2 - 0.5, 0); plan.quadraticCurveTo(-L / 2 - 0.5, -r, -L / 2 + r, -r);
  const hull = (h, y, s, color) => {
    const g = new THREE.ExtrudeGeometry(plan, {depth: h, bevelEnabled: false, curveSegments: 6});
    g.rotateX(-Math.PI / 2); g.scale(s, 1, s); g.translate(0, y, 0); K.add(g, color);
  };
  hull(1.3, -0.5, 1, 0x1f2a36);                                                          // a obra viva (escura)
  hull(1.1, 0.8, 1, 0xd8641e);                                                           // o costado laranja
  hull(0.18, 1.9, 1.01, WHITE);                                                          // a borda
  K.box(30, 2.3, 8.2, 0, 3.2, 0, WHITE);                                                 // a cabine dos passageiros
  K.box(29.6, 0.9, 8.25, 0, 3.4, 0, GLASS);
  for (let x = -14; x <= 14; x += 2) K.box(0.2, 0.9, 8.27, x, 3.4, 0, WHITE);
  K.box(31, 0.15, 8.8, 0, 4.42, 0, 0xd9dadc);                                            // o convés de cima
  for (const z of [4.3, -4.3]) K.box(26, 0.5, 0.05, 0, 4.75, z, METAL);                    // a grade
  K.box(5.5, 1.9, 5, 0, 5.45, 0, WHITE);                                                 // a ponte de comando
  K.box(5.6, 0.7, 5.05, 0, 5.85, 0, GLASS);
  K.box(6, 0.18, 5.6, 0, 6.5, 0, 0xd8641e);
  K.rod([0, 6.6, 0], [0, 9.2, 0], 0.07, DARK); K.rod([0, 8.6, -1], [0, 8.6, 1], 0.04, DARK);   // o mastro
  for (const s of [1, -1]) K.cyl(0.3, 0.2, s * 19.6, 2.2, 0, 0xfff6d8, [0, 0, Math.PI / 2], 8);
  return [K.geometry()];
}

const BUILD = {remodelado, articulado, mst, cacilheiro};
const cache = new Map();
// as geometrias de um tipo (uma por secção); o ascensor depende da inclinação da linha
export function vehicleGeometries(kind, slope = 0) {
  const key = kind === "ascensor" ? `asc:${slope.toFixed(3)}` : kind;
  if (!cache.has(key)) cache.set(key, kind === "ascensor" ? ascensor(slope) : (BUILD[kind] || remodelado)());
  return cache.get(key);
}
let MAT = null;
export function vehicleMaterial() { if (!MAT) { MAT = new THREE.MeshStandardMaterial({roughness: 0.5, metalness: 0.05, vertexColors: true}); MAT.userData.shared = true; } return MAT; }
// um veículo pronto a pôr na cena: um grupo com uma malha por secção
export function makeVehicle(kind, slope = 0) {
  const g = new THREE.Group();
  for (const geo of vehicleGeometries(kind, slope)) {
    const m = new THREE.Mesh(geo, vehicleMaterial()); m.castShadow = true; m.userData.sharedGeo = true; g.add(m);
  }
  g.userData.kind = kind;
  return g;
}

// ---------------------------------------------------------------- os carris (perto do centro do pedaço)
const RAIL = {gauge: 0.45, w: 0.075};
function offsetLine(pts, off) {
  const out = [];
  for (let k = 0; k < pts.length; k++) {
    const a = pts[Math.max(0, k - 1)], b = pts[Math.min(pts.length - 1, k + 1)];
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1;
    out.push([pts[k][0] + dy / L * off, pts[k][1] - dx / L * off, pts[k][2]]);     // + = à direita
  }
  return out;
}
// os carris e a catenária das linhas que passam a menos de `r` de (cx, cy): [malha dos carris, linhas dos fios]
export function railsObject(rails, cx, cy, r, ribbon) {
  const tri = [], wire = [];
  for (const R of rails) {
    let run = [];
    const flush = () => {
      if (run.length > 1) for (const off of R.off) {
        const c = offsetLine(run, off);
        for (const s of [-RAIL.gauge, RAIL.gauge]) ribbon(offsetLine(c, s), RAIL.w, 0.37, tri);
        if (R.wire) for (let k = 0; k + 1 < c.length; k++) wire.push(c[k][0], c[k][2] + 5.8, -c[k][1], c[k + 1][0], c[k + 1][2] + 5.8, -c[k + 1][1]);
      }
      run = [];
    };
    for (const p of R.pts) { if (Math.hypot(p[0] - cx, p[1] - cy) < r) run.push(p); else flush(); }
    flush();
  }
  const g = new THREE.Group();
  if (tri.length) {
    const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(tri, 3)); geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({roughness: 0.5, metalness: 0.05, color: 0x9aa0a8, side: THREE.DoubleSide}));
    m.receiveShadow = true; g.add(m);
  }
  if (wire.length) {
    const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(wire, 3));
    g.add(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({color: 0x2a2d33})));
  }
  return g;
}
