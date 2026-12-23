// As árvores do Realista: tronco com ramos e casca, e a copa feita de tufos de folhas (fotografias recortadas) que
// apanham a luz como um volume. Vão em blocos de 150 m com três níveis: perto (muitos tufos e ramos), a meia
// distância (poucos tufos grandes) e ao longe (três planos cruzados com a copa inteira). As folhas abanam ao vento.
import * as THREE from "three";

const rand = seed => { let s = seed >>> 0 || 1; return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296; };
const TILE = 150, LOD_NEAR = {muito_baixa: 0, baixa: 60, media: 110, alta: 170}, LOD_MID = {muito_baixa: 60, baixa: 160, media: 320, alta: 480};
const img = name => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = `/static/tex/${name}.webp`; });

// um tufo (vários ramos em leque) ou a copa inteira, desenhados com as fotografias dos ramos
function paint(tex, leaves, {n, size, spread, flat = 1, seed, inner}) {
  const c = document.createElement("canvas"), N = c.width = c.height = tex.image.width, g = c.getContext("2d", {willReadFrequently: true}), r = rand(seed); g.clearRect(0, 0, N, N);
  for (let i = 0; i < n; i++) {
    const im = leaves[i % leaves.length], t = i / n, a = r() * Math.PI * 2, d = Math.sqrt(r()) * spread * N * (1 - 0.25 * t);
    const h = size * N * (0.75 + r() * 0.5), w = h * im.width / im.height;
    g.save(); g.translate(N / 2 + Math.cos(a) * d, N / 2 + Math.sin(a) * d * flat);
    g.rotate(inner ? a + Math.PI / 2 + (r() - 0.5) * 1.2 : r() * 6.28);
    const k = 0.42 + 0.62 * t + (r() - 0.5) * 0.12; g.filter = `brightness(${k}) saturate(.72)`;       // os de trás mais escuros
    g.drawImage(im, -w / 2, -h * 0.62, w, h); g.restore();
  }
  // a cor continua para lá do recorte (senão os mipmaps deixam um halo escuro)
  const d = g.getImageData(0, 0, N, N), p = d.data; let R = 0, G = 0, B = 0, m = 0;
  for (let i = 0; i < p.length; i += 4) if (p[i + 3] > 200) { R += p[i]; G += p[i + 1]; B += p[i + 2]; m++; }
  R /= m || 1; G /= m || 1; B /= m || 1;
  for (let i = 0; i < p.length; i += 4) { const a = p[i + 3] / 255; if (a < 0.85) { p[i] = R * 0.8; p[i + 1] = G * 0.8; p[i + 2] = B * 0.8; } }
  tex.image.data.set(p); tex.needsUpdate = true;
}
function leafTexture(N) {
  const t = new THREE.DataTexture(new Uint8Array(N * N * 4), N, N, THREE.RGBAFormat); t.colorSpace = THREE.SRGBColorSpace; t.flipY = true;
  t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = 4; return t;
}

const WIND = {value: 0};
function leafMaterial(map) {
  const m = new THREE.MeshStandardMaterial({map, alphaTest: 0.38, side: THREE.DoubleSide, roughness: 0.75, envMapIntensity: 0.9});
  m.userData.shared = true;
  m.onBeforeCompile = sh => {
    sh.uniforms.windT = WIND;
    sh.vertexShader = "uniform float windT;\n" + sh.vertexShader.replace("#include <begin_vertex>", `#include <begin_vertex>
      #ifdef USE_INSTANCING
        float wp = instanceMatrix[3].x * 0.31 + instanceMatrix[3].z * 0.17, wk = smoothstep(1.5, 7.0, transformed.y);
        transformed.x += (sin(windT * 1.1 + wp) * 0.07 + sin(windT * 3.7 + wp + position.z * 1.9 + position.y) * 0.022) * wk;
        transformed.z += (cos(windT * 0.9 + wp) * 0.05 + sin(windT * 4.3 + wp + position.x * 2.1) * 0.02) * wk;
      #endif`);
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <normal_fragment_begin>", THREE.ShaderChunk.normal_fragment_begin.replace(/float faceDirection = [^;]+;/, "float faceDirection = 1.0;"))
      .replace("#include <alphatest_fragment>", "diffuseColor.a = clamp((diffuseColor.a - 0.38) / max(fwidth(diffuseColor.a), 0.0001) + 0.5, 0.0, 1.0); if (diffuseColor.a < 0.3) discard; diffuseColor.a = 1.0;")
      // a luz que atravessa as folhas quando o sol está do outro lado
      .replace("#include <lights_fragment_end>", `#include <lights_fragment_end>
      #if NUM_DIR_LIGHTS > 0
        reflectedLight.directDiffuse += directionalLights[0].color * diffuseColor.rgb * vec3(0.9, 1.0, 0.45) * 0.11 * pow(max(dot(normalize(-vViewPosition), directionalLights[0].direction), 0.0), 2.0);
      #endif`);
  };
  m.customProgramCacheKey = () => "eq-folhas";
  return m;
}

// ------------------------------------------------------------------ as formas (uma árvore-tipo com ~7 m; a escala vem depois)
class Mesh3 {
  constructor() { this.p = []; this.n = []; this.u = []; }
  card(c, up, side, w, h, center) {
    // um tufo: o plano (up × side) em c; as normais apontam para fora do centro da copa
    const v = (a, b) => [c[0] + side[0] * a * w + up[0] * b * h, c[1] + side[1] * a * w + up[1] * b * h, c[2] + side[2] * a * w + up[2] * b * h];
    const q = [v(-0.5, -0.5), v(0.5, -0.5), v(0.5, 0.5), v(-0.5, 0.5)], uv = [[0, 0], [1, 0], [1, 1], [0, 1]];
    for (const i of [0, 1, 2, 0, 2, 3]) { const P = q[i], d = [P[0] - center[0], (P[1] - center[1]) * 1.1 + 0.9, P[2] - center[2]], L = Math.hypot(...d) || 1; this.p.push(...P); this.n.push(d[0] / L, d[1] / L, d[2] / L); this.u.push(...uv[i]); }
  }
  limb(a, b, r0, r1, seg = 7) {
    const d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], L = Math.hypot(...d) || 1, D = d.map(v => v / L), s0 = Math.abs(D[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0];
    const X = norm(cross(D, s0)), Y = cross(D, X), pt = (t, i) => { const a1 = i / seg * Math.PI * 2, r = t ? r1 : r0, n = [0, 1, 2].map(k => X[k] * Math.cos(a1) + Y[k] * Math.sin(a1)), o = t ? b : a; return [[o[0] + n[0] * r, o[1] + n[1] * r, o[2] + n[2] * r], n, [i / seg * 1.0, t * L / 1.4]]; };
    for (let i = 0; i < seg; i++) for (const [t, k] of [[0, i], [0, i + 1], [1, i + 1], [0, i], [1, i + 1], [1, i]].reverse()) { const [P, n, u] = pt(t, k); this.p.push(...P); this.n.push(...n); this.u.push(...u); }
  }
  geo() { const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(this.p, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(this.n, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(this.u, 2)); return g; }
}
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = a => { const L = Math.hypot(...a) || 1; return a.map(v => v / L); };
function tree(kind, seed) {
  const r = rand(seed), pine = kind === "pinheiro", C = pine ? [0, 8.4, 0] : [0, 4.7, 0], R = pine ? [3.3, 1.05, 3.3] : [2.35, 2.35, 2.35], fork = pine ? 6.6 : 2.3;
  const wood = new Mesh3(), hi = new Mesh3(), mid = new Mesh3(), low = new Mesh3(), woodLo = new Mesh3();
  const bend = [(r() - 0.5) * 0.35, (r() - 0.5) * 0.35], top = [bend[0], fork, bend[1]];
  wood.limb([0, -0.6, 0], [0, 0.35, 0], 0.30, 0.2, 9); wood.limb([0, 0.35, 0], [bend[0] * 0.6, fork * 0.55, bend[1] * 0.4], 0.2, 0.17, 9); wood.limb([bend[0] * 0.6, fork * 0.55, bend[1] * 0.4], top, 0.17, 0.15, 9);
  woodLo.limb([0, -0.6, 0], top, 0.24, 0.15, 5); woodLo.limb(top, C, 0.13, 0.05, 4);
  const nb = pine ? 7 : 6;
  for (let i = 0; i < nb; i++) {
    const a = (i + r() * 0.6) / nb * Math.PI * 2, e = pine ? 0.35 + r() * 0.35 : 0.7 + r() * 0.5, L = (pine ? 2.5 : 2.0) * (0.8 + r() * 0.4), m = [top[0] + Math.cos(a) * Math.cos(e) * L * 0.5, top[1] + Math.sin(e) * L * 0.6, top[2] + Math.sin(a) * Math.cos(e) * L * 0.5];
    const end = [C[0] + Math.cos(a) * R[0] * 0.62, C[1] + (r() - 0.3) * R[1] * 0.6, C[2] + Math.sin(a) * R[2] * 0.62];
    wood.limb(top, m, 0.1, 0.07, 6); wood.limb(m, end, 0.07, 0.03, 5);
  }
  // os lóbulos da copa: algumas bolas de folhas, com falhas entre elas
  const lobes = Array.from({length: pine ? 8 : 9}, (_, i) => { const a = i * 2.4 + r(), k = 0.25 + 0.42 * r(), y = pine ? (r() - 0.35) * 0.5 : (i / 8 - 0.45) * 1.15; return [C[0] + Math.cos(a) * R[0] * k * Math.sqrt(Math.max(0.1, 1 - y * y)) * 1.35, C[1] + y * R[1], C[2] + Math.sin(a) * R[2] * k * Math.sqrt(Math.max(0.1, 1 - y * y)) * 1.35, 0.44 + r() * 0.18]; });
  const leaf = (M, n, size) => { for (let i = 0; i < n; i++) {
    const l = lobes[i % lobes.length], u = r() * 2 - 1, a = r() * 6.283, s = Math.sqrt(1 - u * u), d = [Math.cos(a) * s, u, Math.sin(a) * s], k = 0.72 + 0.28 * r();
    const c = [l[0] + d[0] * R[0] * l[3] * k, l[1] + d[1] * R[1] * l[3] * k * (pine ? 0.8 : 1), l[2] + d[2] * R[2] * l[3] * k];
    const f = norm([d[0] + (r() - 0.5) * 1.1, d[1] * 0.7 + (r() - 0.5) * 1.1, d[2] + (r() - 0.5) * 1.1]), side = norm(cross(f, [r() - 0.5, 1, r() - 0.5])), up = cross(side, f), w = size * (0.8 + r() * 0.45);
    M.card(c, up, side, w, w, C);
  } };
  leaf(hi, pine ? 120 : 130, pine ? 1.35 : 1.3); leaf(mid, pine ? 26 : 28, pine ? 2.5 : 2.35);
  for (let i = 0; i < 3; i++) { const a = i / 3 * Math.PI; low.card(C, [0, 1, 0], [Math.cos(a), 0, Math.sin(a)], R[0] * 2.5, R[1] * (pine ? 3.0 : 2.5), [C[0], C[1] - 0.5, C[2]]); }
  low.card([C[0], C[1] + (pine ? 0.1 : 0.2), C[2]], [0, 0, -1], [1, 0, 0], R[0] * 2.3, R[2] * 2.3, [C[0], C[1] - 1.5, C[2]]);
  return {hi: hi.geo(), mid: mid.geo(), low: low.geo(), wood: wood.geo(), woodLo: woodLo.geo()};
}

export class Forest {
  constructor() {
    this.leaf = {}; this.tufts = {folhosa: leafTexture(512), escura: leafTexture(512), pinheiro: leafTexture(512)}; this.crowns = {folhosa: leafTexture(512), escura: leafTexture(512), pinheiro: leafTexture(512)};
    this.mats = {}; for (const k of Object.keys(this.tufts)) this.mats[k] = {near: leafMaterial(this.tufts[k]), far: leafMaterial(this.crowns[k])};
    const load = (name, color) => { const t = new THREE.TextureLoader().load(`/static/tex/${name}.webp`); t.wrapS = t.wrapT = THREE.RepeatWrapping; if (color) t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t; };
    this.bark = new THREE.MeshStandardMaterial({map: load("casca", true), normalMap: load("casca_n", false), roughness: 1, vertexColors: false}); this.bark.userData.shared = true;
    this.forms = {folhosa: [tree("folhosa", 5), tree("folhosa", 17), tree("folhosa", 29)], pinheiro: [tree("pinheiro", 7), tree("pinheiro", 19)]}; this.forms.escura = this.forms.folhosa;
    Promise.all(["folha_freixo", "folha_carvalho", "folha_pinheiro"].map(img)).then(([ash, oak, pine]) => {
      paint(this.tufts.folhosa, [ash, ash, oak], {n: 15, size: 0.62, spread: 0.24, seed: 3, inner: true}); paint(this.tufts.escura, [oak], {n: 13, size: 0.62, spread: 0.24, seed: 4, inner: true}); paint(this.tufts.pinheiro, [pine], {n: 13, size: 0.55, spread: 0.24, seed: 5, inner: true});
      paint(this.crowns.folhosa, [ash, oak], {n: 230, size: 0.2, spread: 0.41, seed: 6}); paint(this.crowns.escura, [oak], {n: 210, size: 0.19, spread: 0.41, seed: 7}); paint(this.crowns.pinheiro, [pine], {n: 230, size: 0.17, spread: 0.42, flat: 0.62, seed: 8});
    }).catch(e => console.warn("folhas:", e));
  }
  wind(dt) { WIND.value = (WIND.value + dt) % 6283; }
  // list: [{x, y, z, s, pine, street}]; devolve os blocos (LOD) prontos a pôr na cena
  build(list, level) {
    const tiles = new Map(), out = [], m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), p = new THREE.Vector3(), s = new THREE.Vector3(), col = new THREE.Color();
    for (const t of list) { const k = Math.floor(t.x / TILE) * 100003 + Math.floor(t.y / TILE); let a = tiles.get(k); if (!a) tiles.set(k, a = []); a.push(t); }
    for (const a of tiles.values()) {
      const cx = (Math.floor(a[0].x / TILE) + 0.5) * TILE, cy = (Math.floor(a[0].y / TILE) + 0.5) * TILE, cz = a.reduce((v, t) => v + t.z, 0) / a.length;
      const groups = new Map();
      for (const t of a) { const r = rand(Math.floor(t.x * 11 + t.y * 17) ^ 0x5bd1), kind = t.pine ? "pinheiro" : r() < 0.35 ? "escura" : "folhosa", v = Math.floor(r() * this.forms[kind].length), k = kind + v; if (!groups.has(k)) groups.set(k, {kind, v, list: []}); groups.get(k).list.push([t, r]); }
      const lod = new THREE.LOD(), lv = [new THREE.Group(), new THREE.Group(), new THREE.Group()]; lod.position.set(cx, cz, -cy);
      for (const {kind, v, list: L} of groups.values()) {
        const F = this.forms[kind][v], M = this.mats[kind], mk = (geo, mat, cast) => { const im = new THREE.InstancedMesh(geo, mat, L.length); im.userData.sharedGeo = true; im.castShadow = cast; im.receiveShadow = true; return im; };
        const crowns = [mk(F.hi, M.near, true), mk(F.mid, M.near, true), mk(F.low, M.far, false)], woods = [mk(F.wood, this.bark, true), mk(F.woodLo, this.bark, true)];
        L.forEach(([t, r], i) => {
          const k = t.s * (0.92 + r() * 0.16); q.setFromAxisAngle(up, r() * Math.PI * 2);
          m4.compose(p.set(t.x - cx, t.z - cz, -t.y + cy), q, s.set(k * (0.92 + r() * 0.16), k * (0.9 + r() * 0.25), k * (0.92 + r() * 0.16)));
          col.setHSL(0.16 + r() * 0.1, 0.10 + r() * 0.16, 0.80 + r() * 0.14, THREE.SRGBColorSpace);
          for (const c of crowns) { c.setMatrixAt(i, m4); c.setColorAt(i, col); } for (const w of woods) w.setMatrixAt(i, m4);
        });
        for (const c of [...crowns, ...woods]) c.computeBoundingSphere();
        lv[0].add(crowns[0], woods[0]); lv[1].add(crowns[1], woods[1]); lv[2].add(crowns[2]);
      }
      if (LOD_NEAR[level]) { lod.addLevel(lv[0], 0); lod.addLevel(lv[1], LOD_NEAR[level]); } else { lod.addLevel(lv[1], 0); }
      lod.addLevel(lv[2], LOD_MID[level]); out.push(lod);
    }
    return out;
  }
}
