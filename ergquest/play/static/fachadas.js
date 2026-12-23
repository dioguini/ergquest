// As fachadas do Realista: módulos grandes (8 vãos × 4 pisos) desenhados em canvas com quatro camadas — cor, rugosidade,
// profundidade e luz de noite — e um shader que usa a profundidade para recuar as janelas a sério (paralaxe), sujar a
// parede e variar a cor. As varandas, as cornijas e os frisos são geometria (só nas paredes viradas para a rua).
import * as THREE from "three";

const rand = seed => { let s = seed >>> 0 || 1; return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296; };
const canvas = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return [c, c.getContext("2d", {willReadFrequently: true})]; };
export const RELIEF_M = 0.3;                                   // a profundidade (m) que o preto do mapa representa

// ------------------------------------------------------------------ as camadas de um módulo
class Sheet {
  // W×H metros, com `px` píxeis por metro; y em metros para cima (0 = base do módulo)
  constructor(W, H, sx, sy, seed) {
    this.W = W; this.H = H; this.sx = sx; this.sy = sy; this.w = Math.round(W * sx); this.h = Math.round(H * sy); this.r = rand(seed);
    [this.cc, this.c] = canvas(this.w, this.h); [this.mc, this.m] = canvas(this.w, this.h); [this.oc, this.o] = canvas(this.w, this.h); [this.ec, this.e] = canvas(this.w, this.h);
    this.fill(0, 0, W, H, "#f4f3f0", {mask: 1, rough: 0.92, depth: 0.03}); this.e.fillStyle = "#000"; this.e.fillRect(0, 0, this.w, this.h);
  }
  box(x, y, w, h) { return [x * this.sx, this.h - (y + h) * this.sy, w * this.sx, h * this.sy]; }
  // cor, máscara (1 = toma a cor do edifício), rugosidade e profundidade (m para dentro da parede)
  fill(x, y, w, h, color, {mask = 0, rough = 0.8, depth = 0} = {}) {
    const b = this.box(x, y, w, h);
    this.c.fillStyle = color; this.c.fillRect(...b);
    const v = Math.round(mask * 255); this.m.fillStyle = `rgb(${v},${v},${v})`; this.m.fillRect(...b);
    this.o.fillStyle = `rgb(${Math.round(255 * (1 - depth / RELIEF_M))},${Math.round(rough * 255)},0)`; this.o.fillRect(...b);
  }
  shade(x, y, w, h, stops, vertical = true) {                  // sombra pintada por cima (só na cor)
    const b = this.box(x, y, w, h), g = vertical ? this.c.createLinearGradient(0, b[1], 0, b[1] + b[3]) : this.c.createLinearGradient(b[0], 0, b[0] + b[2], 0);
    for (const [t, c] of stops) g.addColorStop(t, c);
    this.c.fillStyle = g; this.c.fillRect(...b);
  }
  glow(x, y, w, h, a, warm = 1) {
    const b = this.box(x, y, w, h), g = this.e.createLinearGradient(0, b[1], 0, b[1] + b[3]), k = 150 + 50 * warm;
    g.addColorStop(0, `rgba(255,${k + 20},${k - 60},${a})`); g.addColorStop(1, `rgba(255,${k - 15},${k - 95},${a * 0.6})`); this.e.fillStyle = g; this.e.fillRect(...b);
  }
  plaster(stains = 1) {
    // reboco pintado: manchas largas, escorridos e remendos (a cor certa vem do edifício)
    const {c, w, h, r} = this;
    for (let i = 0; i < 90 * stains; i++) {
      const x = r() * w, y = r() * h, R = (0.3 + r() * 1.6) * this.sx, d = r() < 0.55, a = 0.02 + r() * 0.05;
      for (const ox of [0, w, -w]) { const g = c.createRadialGradient(x + ox, y, 0, x + ox, y, R); g.addColorStop(0, d ? `rgba(92,84,72,${a})` : `rgba(255,255,255,${a})`); g.addColorStop(1, "rgba(120,110,95,0)"); c.fillStyle = g; c.fillRect(x + ox - R, y - R, 2 * R, 2 * R); }
    }
    for (let i = 0; i < 130 * stains; i++) {                    // escorridos finos
      const x = r() * w, y = r() * h, L = (0.3 + r() * 2.2) * this.sy, g = c.createLinearGradient(0, y, 0, y + L), a = 0.02 + r() * 0.06;
      g.addColorStop(0, `rgba(70,64,54,${a})`); g.addColorStop(1, "rgba(70,64,54,0)"); c.fillStyle = g; c.fillRect(x, y, 1 + r() * 5, L);
    }
  }
  // o vão: a caixa recuada, com a sombra da verga e das ombreiras
  hole(x, y, w, h, depth) {
    this.fill(x, y, w, h, "#24272a", {rough: 0.9, depth});
  }
  glass(x, y, w, h, depth, look) {
    // o vidro escuro com o que se adivinha lá dentro: cortinas, portadas, um estore a meio
    const {r} = this, t = r();
    this.fill(x, y, w, h, "#30363a", {rough: 0.09, depth});
    this.shade(x, y, w, h, [[0, "rgba(12,14,16,.75)"], [0.5, "rgba(26,30,33,.35)"], [1, "rgba(66,70,70,.25)"]]);
    if (look === "loja") return;
    if (t < 0.42) {                                             // cortinas brancas dos dois lados
      const k = w * (0.16 + r() * 0.26);
      for (const [cx, cw] of [[x, k], [x + w - k, k]]) { this.fill(cx, y, cw, h, "#a9a59b", {rough: 0.16, depth});
        for (let i = 0; i < cw * 26; i++) this.shade(cx + r() * cw * 0.95, y, 0.018, h, [[0, "rgba(40,38,34,.32)"], [1, "rgba(60,58,52,.2)"]]); }
    } else if (t < 0.6) this.fill(x, y + h * r() * 0.5, w, h, "#b4ad9d", {rough: 0.2, depth});       // cortina corrida
    else if (t < 0.72) this.fill(x, y + h * (0.4 + r() * 0.4), w, h, "#d6d1c4", {rough: 0.5, depth});   // estore a meio
    // (o que passar do vão tapa-se com a caixilharia e a cantaria, desenhadas a seguir)
  }
  shadows(x, y, w, h, k = 1) {                                 // a sombra da verga e dos lados, dentro do vão
    this.shade(x, y + h - 0.45 * k, w, 0.45 * k, [[0, "rgba(6,7,8,.78)"], [1, "rgba(6,7,8,0)"]]);
    this.shade(x, y, 0.16, h, [[0, "rgba(6,7,8,.5)"], [1, "rgba(6,7,8,0)"]], false); this.shade(x + w - 0.16, y, 0.16, h, [[0, "rgba(6,7,8,0)"], [1, "rgba(6,7,8,.5)"]], false);
  }
  stone(x, y, w, h, depth = 0, tone = "#d3cbbb") {
    this.fill(x, y, w, h, tone, {rough: 0.78, depth});
    const {r} = this; for (let i = 0; i < w * h * 26; i++) { const d = 0.02 + r() * 0.07; this.shade(x + r() * Math.max(0, w - d), y + r() * Math.max(0, h - d), Math.min(d, w), Math.min(d, h), [[0, r() < 0.6 ? "rgba(88,78,62,.12)" : "rgba(255,252,240,.16)"], [1, "rgba(120,110,95,.04)"]]); }
  }
  // janela ou porta de sacada: cantaria à volta, caixilhos de madeira com vidrinhos
  opening(x, y, w, h, {frame = "#e9e6de", panes = 3, stone = true, depth = 0.17, sill = true, lit = 0.35} = {}) {
    const s = 0.17, D = depth;
    if (stone) { this.stone(x - s, y, s, h); this.stone(x + w, y, s, h); this.stone(x - s - 0.05, y + h, w + 2 * s + 0.1, 0.24); if (sill) this.stone(x - s - 0.06, y - 0.13, w + 2 * s + 0.12, 0.13);
      this.shade(x - s, y - (sill ? 0.13 : 0) - 0.55, w + 2 * s, 0.55, [[0, "rgba(58,52,44,.30)"], [0.12, "rgba(58,52,44,.16)"], [1, "rgba(58,52,44,0)"]]); }
    this.hole(x, y, w, h, D);
    const f = 0.055, g0 = [x + f, y + f, w - 2 * f, h - 2 * f];
    const cc = this.c, b = this.box(x, y, w, h);
    for (const g of [this.c, this.m, this.o]) { g.save(); g.beginPath(); g.rect(...b); g.clip(); }
    this.glass(...g0, D);
    if (this.r() < lit) this.glow(...g0, 0.35 + this.r() * 0.6, this.r());
    const wood = (xx, yy, ww, hh) => { this.fill(xx, yy, ww, hh, frame, {rough: 0.55, depth: D - 0.05}); };
    wood(x, y, w, f); wood(x, y + h - f, w, f); wood(x, y, f, h); wood(x + w - f, y, f, h); wood(x + w / 2 - f * 0.8, y, f * 1.6, h);
    for (let i = 1; i < panes; i++) wood(x, y + h * i / panes - 0.018, w, 0.036);
    this.shadows(x, y, w, h);
    for (const g of [this.c, this.m, this.o]) g.restore();
    void cc;
  }
  rail(x, y, w, h = 0.95) {                                    // guarda de ferro junto à parede
    const iron = (xx, yy, ww, hh) => this.fill(xx, yy, ww, hh, "#25282a", {rough: 0.5, depth: 0});
    iron(x, y + h - 0.045, w, 0.045); iron(x, y + 0.08, w, 0.03);
    for (let i = 0; i <= w; i += 0.115) iron(x + i, y + 0.08, 0.022, h - 0.1);
  }
  textures(aniso = 4) {
    const {w, h} = this, C = this.c.getImageData(0, 0, w, h).data, M = this.m.getImageData(0, 0, w, h).data, O = this.o.getImageData(0, 0, w, h).data, r = this.r;
    const map = new Uint8Array(w * h * 4), orm = new Uint8Array(w * h * 4), nrm = new Uint8Array(w * h * 4);
    const kx = RELIEF_M * this.sx / 510, ky = RELIEF_M * this.sy / 510;                    // declive real (m por m), à escala do desenho
    for (let y = 0; y < h; y++) {
      const src = (h - 1 - y) * w, up = Math.max(0, h - 2 - y) * w, dn = Math.min(h - 1, h - y) * w;     // a 1.ª linha da textura é a base
      for (let x = 0; x < w; x++) {
        const s = (src + x) * 4, d = (y * w + x) * 4, l = (src + (x + w - 1) % w) * 4, e = (src + (x + 1) % w) * 4, n = (r() - 0.5) * 7;
        map[d] = C[s] + n; map[d + 1] = C[s + 1] + n; map[d + 2] = C[s + 2] + n; map[d + 3] = M[s];
        orm[d] = O[s]; orm[d + 1] = O[s + 1]; orm[d + 2] = 0; orm[d + 3] = 255;
        const gx = Math.max(-1.6, Math.min(1.6, (O[e] - O[l]) * kx)), gy = Math.max(-1.6, Math.min(1.6, (O[(up + x) * 4] - O[(dn + x) * 4]) * ky)), L = Math.hypot(gx, gy, 1);
        nrm[d] = 127.5 - gx / L * 127.5; nrm[d + 1] = 127.5 - gy / L * 127.5; nrm[d + 2] = 127.5 + 127.5 / L; nrm[d + 3] = 255;
      }
    }
    const T = (a, srgb) => { const t = new THREE.DataTexture(a, w, h, THREE.RGBAFormat); if (srgb) t.colorSpace = THREE.SRGBColorSpace;
      t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = aniso; t.needsUpdate = true; return t; };
    const [ec, eg] = canvas(w >> 2, h >> 2); eg.drawImage(this.ec, 0, 0, w >> 2, h >> 2);
    const em = new THREE.CanvasTexture(ec); em.colorSpace = THREE.SRGBColorSpace; em.wrapS = em.wrapT = THREE.RepeatWrapping;
    const out = {map: T(map, true), roughnessMap: T(orm, false), normalMap: T(nrm, false), emissiveMap: em};
    for (const c of [this.cc, this.mc, this.oc, this.ec]) c.width = c.height = 1;         // liberta a memória dos desenhos
    return out;
  }
}

// ------------------------------------------------------------------ os andares: 8 vãos de 3 m × 4 pisos de 3,2 m
// onde há varanda de geometria: [vão, piso, largura em vãos]; o mesmo mapa que o desenho usa
export const BALCONIES = {
  pombalino: [[0, 0, 1], [1, 0, 1], [2, 0, 1], [3, 0, 1], [4, 0, 1], [5, 0, 1], [6, 0, 1], [7, 0, 1], [2, 2, 1], [6, 2, 1]],
  azulejo: [[1, 0, 1], [3, 0, 1], [5, 0, 1], [7, 0, 1], [1, 1, 1], [5, 1, 1]],
  moderno: [[1, 0, 2], [5, 0, 2], [1, 1, 2], [5, 1, 2], [1, 2, 2], [5, 2, 2], [1, 3, 2], [5, 3, 2]],
  reboco: [],
};
export const BAYS = 8, FLOORS = 4, BAY_M = 3, FLOOR_M = 3.2;
export function upperFloors(kind, seed, scale = 1) {
  const S = new Sheet(BAYS * BAY_M, FLOORS * FLOOR_M, 85.34 * scale, 80 * scale, seed), {r} = S, has = new Set(BALCONIES[kind].flatMap(([b, f, n]) => Array.from({length: n}, (_, i) => b + i + f * 10)));
  if (kind === "azulejo") {
    // azulejos de 14 cm: vidrado, com um desenho que toma a cor do edifício (a repetição lê-se só de perto)
    S.fill(0, 0, S.W, S.H, "#dedbd2", {mask: 0, rough: 0.3, depth: 0.03});
    const T = S.w / Math.round(S.W / 0.15), n = Math.round(S.w / T), k = Math.ceil(S.h / T);
    for (let j = 0; j < k; j++) for (let i = 0; i < n; i++) {
      const x = i * T, y = j * T, v = 205 + r() * 34;
      S.c.fillStyle = `rgb(${v},${v},${v - 7})`; S.c.fillRect(x, y, T, T);
      for (const [g, col] of [[S.c, `rgb(${v - 12},${v - 12},${v - 12})`], [S.m, "#fff"]]) {
        g.fillStyle = col; g.beginPath();
        if ((i + j) % 2) { g.moveTo(x + T / 2, y + 1); g.quadraticCurveTo(x + T * .56, y + T * .44, x + T - 1, y + T / 2); g.quadraticCurveTo(x + T * .56, y + T * .56, x + T / 2, y + T - 1); g.quadraticCurveTo(x + T * .44, y + T * .56, x + 1, y + T / 2); g.quadraticCurveTo(x + T * .44, y + T * .44, x + T / 2, y + 1); }
        else { g.arc(x + T / 2, y + T / 2, T * .34, 0, 7); g.arc(x + T / 2, y + T / 2, T * .2, 7, 0, true); }
        g.fill();
      }
      S.c.fillStyle = "rgba(96,90,80,.35)"; S.c.fillRect(x, y, T, 1); S.c.fillRect(x, y, 1, T);
    }
    S.plaster(0.6);
  } else S.plaster(1.3);
  for (let f = 0; f < FLOORS; f++) for (let b = 0; b < BAYS; b++) {
    const y0 = f * FLOOR_M, mid = b * BAY_M + BAY_M / 2, bal = has.has(b + f * 10);
    if (kind === "moderno") {
      const w = bal ? 2.3 : 1.75, h = bal ? 2.25 : 1.35, y = bal ? y0 + 0.12 : y0 + 1.0, x = mid - w / 2;
      S.hole(x - 0.04, y - 0.04, w + 0.08, h + 0.08, 0.16);
      S.opening(x, y, w, h, {frame: r() < 0.7 ? "#d9d9d6" : "#4b4e50", panes: 1, stone: false, depth: 0.16, lit: 0.38});
      if (r() < 0.55) {                                         // estores de plástico, mais ou menos descidos
        const k = h * (0.15 + r() * r() * 0.8), t = r() < 0.75 ? "#d8d4c8" : "#a99c86";
        S.fill(x, y + h - k, w, k, t, {rough: 0.6, depth: 0.1});
        for (let q = y + h - k; q < y + h; q += 0.055) S.shade(x, q, w, 0.016, [[0, "rgba(40,36,30,.38)"], [1, "rgba(40,36,30,.2)"]]);
        S.shade(x, y + h - 0.16, w, 0.16, [[0, "rgba(8,8,8,.6)"], [1, "rgba(8,8,8,0)"]]);
      }
      if (!bal) { S.stone(x - 0.08, y - 0.1, w + 0.16, 0.08, 0, "#c9c5bb"); S.shade(x, y - 0.7, w, 0.6, [[0, "rgba(58,52,44,.22)"], [1, "rgba(58,52,44,0)"]]); }
      if (b === 3 || b === 7) S.shade(b * BAY_M + 2.9, y0, 0.07, FLOOR_M, [[0, "rgba(150,146,138,.8)"], [1, "rgba(150,146,138,.8)"]]);   // o tubo de queda
    } else {
      const door = bal || (kind === "pombalino" ? f === 1 && b % 3 === 1 : f === 2 && b % 2 === 0), w = 1.12, h = door ? 2.35 : 1.6, y = y0 + (door ? 0.14 : 0.86), x = mid - w / 2;
      S.opening(x, y, w, h, {panes: door ? 4 : 3, frame: kind === "azulejo" ? "#dfe2da" : "#e9e6de", sill: !door});
      if (door && !bal) S.rail(x - 0.1, y, w + 0.2);
      if (door) S.stone(x - 0.25, y0 + 0.02, w + 0.5, 0.12);
    }
  }
  if (kind === "moderno") for (let f = 0; f < FLOORS; f++) S.shade(0, f * FLOOR_M, S.W, 0.05, [[0, "rgba(70,66,58,.35)"], [1, "rgba(70,66,58,.1)"]]);     // a junta da laje
  return S.textures();
}

// ------------------------------------------------------------------ o rés-do-chão: 8 módulos de 4 m × 5,5 m (a rua fica a 1,2 m da base)
export function streetFloor(seed, scale = 1) {
  const S = new Sheet(32, 5.5, 64 * scale, 93.09 * scale, seed), {r} = S, G = 1.2;
  S.plaster(1.6);
  S.stone(0, 0, 32, G + 0.75, 0.02, "#b9b1a1");                // o soco de cantaria
  for (let x = 0; x < 32; x += 1.35) S.shade(x, 0, 0.018, G + 0.75, [[0, "rgba(50,44,36,.5)"], [1, "rgba(50,44,36,.5)"]]);
  S.shade(0, G - 0.2, 32, 1.1, [[0, "rgba(60,52,42,0)"], [1, "rgba(52,46,38,.45)"]]);
  const door = (x, color, w = 1.35, h = 3.0) => {               // porta de madeira com bandeira de vidro
    S.stone(x - 0.2, G, 0.2, h); S.stone(x + w, G, 0.2, h); S.stone(x - 0.27, G + h, w + 0.54, 0.27);
    S.hole(x, G, w, h, 0.22);
    S.fill(x, G, w, h - 0.62, color, {rough: 0.55, depth: 0.2}); S.glass(x + 0.05, G + h - 0.56, w - 0.1, 0.5, 0.2, "loja"); S.glow(x + 0.05, G + h - 0.56, w - 0.1, 0.5, 0.5);
    for (const k of [0, 1]) for (const [py, ph] of [[0.18, 0.62], [0.95, 1.2]]) { const px = x + 0.09 + k * w / 2, pw = w / 2 - 0.18;
      S.fill(px, G + py, pw, ph, color, {rough: 0.55, depth: 0.23}); S.shade(px, G + py, pw, ph, [[0, "rgba(0,0,0,.4)"], [0.08, "rgba(0,0,0,.12)"], [0.95, "rgba(0,0,0,.06)"], [1, "rgba(255,255,255,.18)"]]); }
    S.shade(x + w / 2 - 0.012, G, 0.024, h - 0.62, [[0, "rgba(0,0,0,.75)"], [1, "rgba(0,0,0,.75)"]]);
    S.fill(x + w / 2 + 0.05, G + 1.05, 0.05, 0.12, "#b79a55", {rough: 0.3, depth: 0.17});
    S.shadows(x, G, w, h, 1);
  };
  const shop = (x, w, color, name, ink) => {                     // montra com letreiro
    const h = 2.55;
    S.fill(x - 0.14, G, w + 0.28, h + 0.66, color, {rough: 0.6, depth: 0});
    S.hole(x, G + 0.02, w, h, 0.22);
    S.glass(x, G + 0.42, w, h - 0.4, 0.2, "loja");
    S.shade(x, G + 0.42, w, h - 0.4, [[0, "rgba(206,176,128,.05)"], [0.6, "rgba(206,176,128,.20)"], [1, "rgba(150,120,84,.30)"]]);
    for (let i = 0; i < w * 9; i++) { const q = 0.1 + r() * 0.24, u = x + r() * (w - q), hh = 0.1 + r() * 0.5, t = 38 + r() * 62; S.fill(u, G + 0.42, q, hh, `rgb(${t},${t * (0.78 + r() * 0.2)},${t * (0.6 + r() * 0.25)})`, {rough: 0.16, depth: 0.2}); }
    S.glow(x, G + 0.42, w, h - 0.4, 0.95);
    S.fill(x, G + 0.02, w, 0.4, color, {rough: 0.6, depth: 0.12});
    for (const u of [0, w * 0.36 - 0.03, w * 0.64 - 0.03, w - 0.06]) S.fill(x + u, G + 0.02, 0.06, h, color, {rough: 0.5, depth: 0.12});
    S.shadows(x, G, w, h, 1.1);
    S.fill(x - 0.1, G + h + 0.08, w + 0.2, 0.5, color, {rough: 0.55, depth: 0});
    const b = S.box(x, G + h + 0.08, w, 0.5); S.c.fillStyle = ink; S.c.font = `600 ${Math.round(b[3] * 0.62)}px Georgia, "Times New Roman", serif`; S.c.textAlign = "center"; S.c.textBaseline = "middle";
    S.c.save(); S.c.translate(b[0] + b[2] / 2, b[1] + b[3] / 2); S.c.scale(S.sx / S.sy, 1); S.c.fillText(name, 0, 0); S.c.restore();
  };
  const barred = x => { S.opening(x, G + 1.15, 1.05, 1.6, {panes: 3, lit: 0.5}); for (let i = 0.08; i < 1.05; i += 0.14) S.fill(x + i, G + 1.15, 0.022, 1.6, "#2b2d2e", {rough: 0.5, depth: 0.06}); };
  const shutter = x => { const w = 2.5, h = 2.7; S.stone(x - 0.18, G, 0.18, h); S.stone(x + w, G, 0.18, h); S.stone(x - 0.22, G + h, w + 0.44, 0.24); S.hole(x, G, w, h, 0.16); S.fill(x, G, w, h, "#8f9290", {rough: 0.5, depth: 0.14});
    for (let y = 0; y < h; y += 0.09) S.shade(x, G + y, w, 0.045, [[0, "rgba(20,20,20,.35)"], [1, "rgba(255,255,255,.10)"]]); S.shadows(x, G, w, h, 0.8); };
  door(1.3, "#2f4a3c"); shop(4.55, 2.9, "#33403a", "CAFÉ", "#e9dcb8"); barred(8.5); barred(10.45); door(13.3, "#5a2b26");
  shop(16.55, 2.9, "#e7e1d3", "PADARIA", "#5b3a22"); shutter(20.75); shop(24.55, 2.9, "#5b2a2a", "LIVRARIA", "#efe3c6"); door(28.4, "#4b3a2b", 1.2, 2.8); barred(30.3);
  S.stone(0, 5.28, 32, 0.22, 0, "#cbc3b3");                    // o friso do 1.º andar
  S.shade(0, 4.7, 32, 0.58, [[0, "rgba(52,46,38,.34)"], [0.3, "rgba(52,46,38,.1)"], [1, "rgba(52,46,38,0)"]]);
  return S.textures();
}

// ------------------------------------------------------------------ o shader: tinta, paralaxe, sujidade e variação
// `shared` = {macro: ruído largo, detail: textura fina de reboco}; `on` = relevo por paralaxe (qualidade média e alta)
export function facadeMaterial(mat, shared, on) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.macroMap = shared.macro; sh.uniforms.detailMap = shared.detail;
    sh.vertexShader = "varying vec3 vWall; varying vec3 vWallN;\n" + sh.vertexShader.replace("#include <project_vertex>", "#include <project_vertex>\n vWall = (modelMatrix * vec4(transformed, 1.0)).xyz; vWallN = mat3(modelMatrix) * normal;");
    const C = (n, f = x => x) => f(THREE.ShaderChunk[n]).replace(/v(Map|NormalMap|RoughnessMap|EmissiveMap)Uv/g, "pUv");
    sh.fragmentShader = "varying vec3 vWall; varying vec3 vWallN; uniform sampler2D macroMap; uniform sampler2D detailMap;\n" + sh.fragmentShader
      .replace("#include <map_fragment>", `
      vec2 pUv = vMapUv, gx = dFdx(vMapUv), gy = dFdy(vMapUv);
      ${on ? `{ // paralaxe: segue o olhar até ao fundo do vão
        vec3 px = dFdx(-vViewPosition), py = dFdy(-vViewPosition), N = normalize(vNormal);
        vec3 a = cross(py, N), b = cross(N, px); float det = dot(px, a);
        vec3 gu = (a * gx.x + b * gy.x) / det, gv = (a * gx.y + b * gy.y) / det;     // gradiente (uv por metro) na parede
        vec3 V = normalize(-vViewPosition); float vn = max(dot(-V, N), 0.12), dist = length(vViewPosition);
        if (dist < 90.0 && abs(det) > 1e-12) {
          vec2 step1 = vec2(dot(gu, V), dot(gv, V)) / vn * ${RELIEF_M.toFixed(3)} * smoothstep(90.0, 50.0, dist) / 10.0;
          float h = 0.0, prev = 0.0, d = 1.0 - textureGrad(roughnessMap, pUv, gx, gy).r, dp = d;
          for (int i = 0; i < 10; i++) { if (h >= d) break; dp = d - h; h += 0.1; pUv += step1; prev = d; d = 1.0 - textureGrad(roughnessMap, pUv, gx, gy).r; }
          if (h > 0.0) { float o = h - d; pUv -= step1 * clamp(o / max(o + dp, 1e-3), 0.0, 1.0); }
        } }` : ""}
      vec4 sampledDiffuseColor = textureGrad(map, pUv, gx, gy);
      float tintMask = sampledDiffuseColor.a, dep = 1.0 - textureGrad(roughnessMap, pUv, gx, gy).r;
      vec2 wuv = vec2(vWall.x * vWallN.z - vWall.z * vWallN.x, vWall.y);
      float m1 = texture2D(macroMap, wuv * vec2(0.031, 0.043)).r, m2 = texture2D(macroMap, wuv * vec2(0.21, 0.07) + 0.37).r;
      vec3 det1 = texture2D(detailMap, wuv * 0.42).rgb;
      sampledDiffuseColor.rgb *= mix(1.0, 0.80 + 0.40 * m1, 0.75) * mix(1.0, 0.88 + 0.22 * m2, tintMask);
      sampledDiffuseColor.rgb *= mix(vec3(1.0), det1 * 2.0, 0.55 * smoothstep(0.35, 0.05, dep));
      diffuseColor.rgb *= sampledDiffuseColor.rgb;`)
      .replace("#include <color_fragment>", "diffuseColor.rgb *= mix(vec3(1.0), vColor.rgb, tintMask);")
      .replace("#include <roughnessmap_fragment>", "float roughnessFactor = roughness * textureGrad(roughnessMap, pUv, gx, gy).g;")
      .replace("#include <normal_fragment_begin>", C("normal_fragment_begin")).replace("#include <normal_fragment_maps>", C("normal_fragment_maps", x => x.replace(/texture2D\( normalMap, vNormalMapUv \)/g, "textureGrad(normalMap, pUv, gx, gy)")))
      .replace("#include <emissivemap_fragment>", C("emissivemap_fragment"));
  };
  mat.customProgramCacheKey = () => "eq-fachada" + (on ? "P" : "");
  return mat;
}

// ------------------------------------------------------------------ varandas e cornijas (geometria)
// varanda para 1 vão (1,75 m) com a laje na origem; escala-se em x para mais vãos
export function balconyGeometry() {
  const W = 1.8, D = 0.5, slab = new THREE.BoxGeometry(W, 0.11, D).toNonIndexed(); slab.translate(0, 0.055, D / 2);
  const lip = new THREE.BoxGeometry(W + 0.08, 0.05, D + 0.05).toNonIndexed(); lip.translate(0, 0.135, D / 2 + 0.01);
  const legs = [-0.7, 0.7].map(x => { const g = new THREE.BoxGeometry(0.12, 0.26, 0.3).toNonIndexed(); g.translate(x * W / 1.8, -0.13, 0.15); return g; });
  const pos = [], uv = [], quad = (a, b, c, d, n) => { pos.push(...a, ...b, ...c, ...a, ...c, ...d); uv.push(0, 0, n, 0, n, 1, 0, 0, n, 1, 0, 1); };
  const y0 = 0.16, y1 = 1.12, x = W / 2 - 0.02, z = D - 0.02, k = 0.46;
  quad([-x, y0, z], [x, y0, z], [x, y1, z], [-x, y1, z], W / k); quad([-x, y0, 0], [-x, y0, z], [-x, y1, z], [-x, y1, 0], D / k); quad([x, y0, z], [x, y0, 0], [x, y1, 0], [x, y1, z], D / k);
  const iron = new THREE.BufferGeometry(); iron.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); iron.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2)); iron.computeVertexNormals();
  return {stone: [slab, lip, ...legs], iron};
}
export function ironTexture() {
  // gradeamento de ferro (0,46 m, repete-se): barras, corrimão e volutas
  const [c, g] = canvas(128, 256); g.fillStyle = "#000"; g.fillRect(0, 0, 128, 256); g.fillStyle = g.strokeStyle = "#fff";
  g.fillRect(0, 0, 128, 13); g.fillRect(0, 34, 128, 6); g.fillRect(0, 236, 128, 9);
  for (let i = 0; i < 4; i++) g.fillRect(i * 32 + 12, 34, 7, 205);
  g.lineWidth = 5; for (const y of [92, 180]) for (let i = 0; i < 4; i++) { g.beginPath(); g.arc(i * 32 + 31.5, y, 10, 0, 7); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.wrapS = THREE.RepeatWrapping; t.anisotropy = 8; return t;
}
