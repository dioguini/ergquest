// Os gráficos do mundo do ErgQuest: dois estilos (Realista e Ilustrado), a qualidade, a hora do dia e o céu.
//
// O jogo (jogo.html) pede a `Graphics` a cena, o renderer e, para cada pedaço de mapa, o grupo com o terreno,
// as ruas, os passeios, os edifícios, as árvores e os adereços. Tudo é gerado aqui, sem imagens de fora:
// as texturas (calçada, asfalto, telha, fachadas, azulejos) são desenhadas num canvas quando o jogo abre.
import * as THREE from "three";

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
export function plan(a) {
  const segs = new Map(), CELL = 30, key = (i, j) => i * 100003 + j;
  for (const r of a.roads) if (r.w) for (let k = 0; k < r.pts.length - 1; k++) {
    const [x1, y1] = r.pts[k], [x2, y2] = r.pts[k + 1];
    const s = [x1, y1, x2, y2, r.w / 2];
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
  return {blds, trees, clear, free, ground, taken};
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
function tintTexture(rgbCanvas, maskCanvas) {
  // cor + máscara (alfa): onde a máscara é branca, a parede toma a cor do edifício; o resto (pedra, vidro, ferro) não
  const w = rgbCanvas.width, h = rgbCanvas.height;
  const a = rgbCanvas.getContext("2d").getImageData(0, 0, w, h).data, m = maskCanvas.getContext("2d").getImageData(0, 0, w, h).data;
  const out = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {                 // DataTexture: a 1.ª linha é o fundo (v = 0)
    const s = (y * w + x) * 4, d = ((h - 1 - y) * w + x) * 4;
    out[d] = a[s]; out[d + 1] = a[s + 1]; out[d + 2] = a[s + 2]; out[d + 3] = m[s];
  }
  const t = new THREE.DataTexture(out, w, h, THREE.RGBAFormat);
  t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}
const speckle = (g, w, h, n, colors, size, seed) => {
  const r = rand(seed);
  for (let i = 0; i < n; i++) { g.fillStyle = colors[Math.floor(r() * colors.length)]; g.fillRect(r() * w, r() * h, size * (0.5 + r()), size * (0.5 + r())); }
};

function asphaltTextures() {
  const N = 256, [c, g] = canvas(N, N), noise = tileNoise(N, 4, 11, 5), fine = tileNoise(N, 64, 12, 2);
  const img = g.createImageData(N, N);
  for (let i = 0; i < N * N; i++) {
    const v = 58 + (noise[i] - 0.5) * 26 + (fine[i] - 0.5) * 40;
    img.data[i * 4] = v; img.data[i * 4 + 1] = v + 1; img.data[i * 4 + 2] = v + 4; img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  speckle(g, N, N, 900, ["#6c6f74", "#2c2e31", "#82807a"], 1.2, 13);
  g.strokeStyle = "rgba(25,25,28,.55)"; g.lineWidth = 1.2;                 // fissuras alcatroadas
  const r = rand(17);
  for (let k = 0; k < 5; k++) { g.beginPath(); let x = r() * N, y = r() * N; g.moveTo(x, y);
    for (let s = 0; s < 8; s++) { x += (r() - .5) * 40; y += (r() - .3) * 30; g.lineTo(x, y); } g.stroke(); }
  return {map: tex(c), normalMap: normalFrom(fine, N, N, 1.5)};
}
function calcadaTextures() {
  // calçada portuguesa: cubos de calcário branco (com um ou outro de basalto), juntas escuras
  const N = 256, S = 11, [c, g] = canvas(N, N), [hc, hg] = canvas(N, N), r = rand(21);
  g.fillStyle = "#8d877e"; g.fillRect(0, 0, N, N); hg.fillStyle = "#000"; hg.fillRect(0, 0, N, N);
  for (let y = 0; y < N; y += S) for (let x = 0; x < N; x += S) {
    const jx = (r() - .5) * 2, jy = (r() - .5) * 2, s = S - 1 - r(), dark = r() < 0.025;
    const l = dark ? 50 + r() * 25 : 222 + r() * 30;
    g.fillStyle = `rgb(${l},${l - 3 - r() * 6},${l - 10 - r() * 10})`;
    for (const [ox, oy] of [[0, 0], [-N, 0], [0, -N], [-N, -N]]) {   // repete-se nas bordas
      g.beginPath(); g.roundRect(x + jx + ox + 1, y + jy + oy + 1, s, s, 2.5); g.fill();
      const gr = hg.createRadialGradient(x + jx + ox + 1 + s / 2, y + jy + oy + 1 + s / 2, 0, x + jx + ox + 1 + s / 2, y + jy + oy + 1 + s / 2, s * .7);
      gr.addColorStop(0, "#fff"); gr.addColorStop(1, "#555"); hg.fillStyle = gr;
      hg.beginPath(); hg.roundRect(x + jx + ox + 1, y + jy + oy + 1, s, s, 2.5); hg.fill();
    }
  }
  return {map: tex(c), normalMap: normalFrom(heightOf(hg, N, N), N, N, 2.2)};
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

// fachadas: um módulo de 4 vãos × 2 pisos (12 m × 6,4 m) que se repete; e o rés-do-chão (4 m × 5,5 m)
const FW = 512, FH = 256, BAY = FW / 4, FLOOR = FH / 2;
function facadeSet(kind, seed) {
  const [c, g] = canvas(FW, FH), [mc, mg] = canvas(FW, FH), [oc, og] = canvas(FW, FH), [ec, eg] = canvas(FW, FH), r = rand(seed);
  mg.fillStyle = "#fff"; mg.fillRect(0, 0, FW, FH);                        // parede: toma a cor do edifício
  og.fillStyle = kind === "azulejo" ? "rgb(0,90,0)" : "rgb(0,225,0)"; og.fillRect(0, 0, FW, FH);   // rugosidade (verde)
  eg.fillStyle = "#000"; eg.fillRect(0, 0, FW, FH);
  if (kind === "azulejo") {
    // azulejos de 14 cm: vidrado branco e um motivo que toma a cor do edifício
    g.fillStyle = "#f3f1ea"; g.fillRect(0, 0, FW, FH); mg.fillStyle = "#000"; mg.fillRect(0, 0, FW, FH);
    const T = 8;
    for (let y = 0; y < FH; y += T) for (let x = 0; x < FW; x += T) {
      const v = 236 + r() * 14; g.fillStyle = `rgb(${v},${v},${v - 6})`; g.fillRect(x, y, T - 1, T - 1);
      g.fillStyle = "#c9c7c0"; g.fillRect(x + T - 1, y, 1, T); g.fillRect(x, y + T - 1, T, 1);
      const q = (x / T + y / T) % 2;
      g.fillStyle = "#e6e6e6"; mg.fillStyle = "#fff";
      for (const ctx of [g, mg]) { ctx.beginPath(); if (q) { ctx.moveTo(x + T / 2, y + 1); ctx.lineTo(x + T - 1.5, y + T / 2); ctx.lineTo(x + T / 2, y + T - 1.5); ctx.lineTo(x + 1, y + T / 2); }
        else { ctx.arc(x + T / 2, y + T / 2, T * .22, 0, Math.PI * 2); } ctx.fill(); }
    }
  } else {
    const n = tileNoise(64, 4, seed, 3);                                    // reboco com manchas
    for (let y = 0; y < FH; y += 4) for (let x = 0; x < FW; x += 4) {
      const v = Math.round(232 + (n[((y >> 2) % 64) * 64 + ((x >> 2) % 64)] - .5) * 30); g.fillStyle = `rgb(${v},${v},${v - 3})`; g.fillRect(x, y, 4, 4);
    }
    const stain = g.createLinearGradient(0, 0, 0, FH);                       // escorridos por baixo das janelas e da cornija
    stain.addColorStop(0, "rgba(60,55,50,.10)"); stain.addColorStop(.15, "rgba(60,55,50,0)"); g.fillStyle = stain; g.fillRect(0, 0, FW, FH);
  }
  const stone = (x, y, w, h) => { g.fillStyle = "#e7e1d3"; g.fillRect(x, y, w, h); mg.fillStyle = "#000"; mg.fillRect(x, y, w, h); og.fillStyle = "rgb(0,190,0)"; og.fillRect(x, y, w, h); };
  const glass = (x, y, w, h, lit) => {
    const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, "#5d6e80"); gr.addColorStop(.5, "#2c3744"); gr.addColorStop(1, "#1d242c");
    g.fillStyle = gr; g.fillRect(x, y, w, h); mg.fillStyle = "#000"; mg.fillRect(x, y, w, h);
    og.fillStyle = "rgb(0,30,0)"; og.fillRect(x, y, w, h);
    if (lit) { const l = 0.5 + r() * 0.5, e = eg.createLinearGradient(0, y, 0, y + h);
      e.addColorStop(0, `rgba(255,${190 + r() * 40},${110 + r() * 60},${l})`); e.addColorStop(1, `rgba(255,170,90,${l * .6})`); eg.fillStyle = e; eg.fillRect(x, y, w, h); }
    g.fillStyle = "#ece8de";                                                 // caixilho em cruz
    g.fillRect(x + w / 2 - 1.5, y, 3, h); g.fillRect(x, y + h * .36, w, 3); g.fillRect(x, y, w, 3); g.fillRect(x, y + h - 3, w, 3); g.fillRect(x, y, 3, h); g.fillRect(x + w - 3, y, 3, h);
  };
  const iron = (x, y, w, h) => {                                             // varanda de ferro forjado
    g.fillStyle = "#cfc8b8"; g.fillRect(x - 6, y + h, w + 12, 6); mg.fillStyle = "#000"; mg.fillRect(x - 6, y + h, w + 12, 6);
    g.fillStyle = "#24262a"; g.fillRect(x - 4, y, w + 8, 3); for (let i = 0; i <= w + 8; i += 5) g.fillRect(x - 4 + i, y, 1.6, h);
    mg.fillRect(x - 4, y, w + 8, h);
  };
  if (kind === "moderno") {
    for (let f = 0; f < 2; f++) {
      const y = f * FLOOR, by = y + FLOOR - 14;
      g.fillStyle = "#d9d6cf"; g.fillRect(0, by, FW, 14); mg.fillStyle = "#000"; mg.fillRect(0, by, FW, 14);   // laje à vista
      for (let b = 0; b < 4; b++) glass(b * BAY + 6, y + 30, BAY - 12, 72, r() < 0.4);
      if (f === 0) iron(BAY * 1 + 4, y + 72, BAY * 2 - 8, 30);
    }
  } else {
    for (let f = 0; f < 2; f++) for (let b = 0; b < 4; b++) {
      const top = f * FLOOR, x = b * BAY + BAY / 2 - 24, w = 48;
      const door = f === 0 && (kind === "azulejo" ? b % 2 === 1 : b === 1 || b === 2);   // portas de sacada com varanda
      const y = door ? top + 22 : top + 26, h = door ? 100 : 74;
      stone(x - 8, y - 10, w + 16, 10); stone(x - 6, y, 6, h); stone(x + w, y, 6, h); stone(x - 8, y + h, w + 16, 7);
      glass(x, y, w, h, r() < 0.35);
      if (door) iron(x - 2, y + h - 34, w + 4, 34);
    }
    if (kind !== "azulejo") stone(0, FH - 6, FW, 6);                        // friso entre pisos
  }
  const map = tintTexture(c, mc), orm = tex(oc, false), emissiveMap = tex(ec);
  return {map, roughnessMap: orm, emissiveMap};
}
function groundFloorSet(seed) {
  // rés-do-chão: soco de cantaria e uma porta/montra em arco por cada 4 m
  const w = 256, h = 512, [c, g] = canvas(w, h), [mc, mg] = canvas(w, h), [oc, og] = canvas(w, h), [ec, eg] = canvas(w, h), r = rand(seed);
  const py = m => h - m / 5.5 * h;                                           // metros acima da base → y do canvas
  const n = tileNoise(64, 4, seed, 3);
  for (let y = 0; y < h; y += 4) for (let x = 0; x < w; x += 4) { const v = Math.round(230 + (n[((y >> 2) % 64) * 64 + ((x >> 2) % 64)] - .5) * 28); g.fillStyle = `rgb(${v},${v},${v - 3})`; g.fillRect(x, y, 4, 4); }
  mg.fillStyle = "#fff"; mg.fillRect(0, 0, w, h); og.fillStyle = "rgb(0,225,0)"; og.fillRect(0, 0, w, h); eg.fillStyle = "#000"; eg.fillRect(0, 0, w, h);
  const stone = (x, y, ww, hh) => { g.fillStyle = "#d6d0c2"; g.fillRect(x, y, ww, hh); mg.fillStyle = "#000"; mg.fillRect(x, y, ww, hh); og.fillStyle = "rgb(0,190,0)"; og.fillRect(x, y, ww, hh); };
  stone(0, py(1.9), w, h - py(1.9));                                         // soco (até 0,4 m acima da rua)
  g.fillStyle = "rgba(0,0,0,.08)"; for (let y = py(1.9); y < h; y += 46) g.fillRect(0, y, w, 2);
  const x0 = 40, x1 = w - 40, yb = py(1.55), yt = py(4.6), arch = (x1 - x0) / 2;
  const opening = ctx => { ctx.beginPath(); ctx.moveTo(x0, yb); ctx.lineTo(x0, yt + arch); ctx.arc((x0 + x1) / 2, yt + arch, arch, Math.PI, 0); ctx.lineTo(x1, yb); ctx.closePath(); };
  g.fillStyle = "#d6d0c2"; mg.fillStyle = "#000";
  g.save(); g.translate(0, 0); g.lineWidth = 22; g.strokeStyle = "#ddd7ca"; opening(g); g.stroke(); g.restore();
  mg.lineWidth = 22; mg.strokeStyle = "#000"; opening(mg); mg.stroke();
  const gr = g.createLinearGradient(0, yt, 0, yb); gr.addColorStop(0, "#3f4b58"); gr.addColorStop(1, "#171c22");
  g.fillStyle = gr; opening(g); g.fill(); opening(mg); mg.fill();
  og.fillStyle = "rgb(0,35,0)"; opening(og); og.fill();
  eg.fillStyle = `rgba(255,${200 + r() * 30},140,.9)`; opening(eg); eg.fill();
  g.fillStyle = "#2a2d31"; g.fillRect((x0 + x1) / 2 - 2, yt + arch, 4, yb - yt - arch); g.fillRect(x0, yt + arch, x1 - x0, 4);   // caixilho
  stone(0, 0, w, 14);                                                         // friso do 1.º andar
  return {map: tintTexture(c, mc), roughnessMap: tex(oc, false), emissiveMap: tex(ec)};
}

// a parede toma a cor do edifício só onde a máscara (alfa da textura) o diz
function tintable(mat) {
  mat.onBeforeCompile = sh => {
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <map_fragment>", "vec4 sampledDiffuseColor = texture2D( map, vMapUv );\n diffuseColor.rgb *= sampledDiffuseColor.rgb;\n float tintMask = sampledDiffuseColor.a;")
      .replace("#include <color_fragment>", "diffuseColor.rgb *= mix( vec3( 1.0 ), vColor.rgb, tintMask );");
  };
  mat.customProgramCacheKey = () => "eq-tint";
  return mat;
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

const PALETTE = {                                                          // as cores de Lisboa
  pombalino: ["#e8bb5a", "#f0d48a", "#e6a497", "#d98a6c", "#f3eee4", "#efe0c0", "#a9c6da", "#bcd2bd", "#cdb59a", "#f2c27f", "#e7d2d8", "#d6c27a"],
  azulejo: ["#4f7fc8", "#4a74b8", "#5fa58c", "#d9b84f", "#7c9fd6", "#7f6bb3"],
  moderno: ["#ebe7df", "#d9d5cc", "#c8c3b8", "#efe8d8", "#bfc4c6"],
  telha: ["#ffffff", "#f2ddd0", "#e0c2b0", "#f8e8dc", "#d8b4a0"],
};
const ROAD_KIND = {cycleway: "ciclovia", pedestrian: "calcada", living_street: "calcada", service: "servico", serra: "terra"};
const MARKED = new Set(["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "ligação"]);
const SIDEWALK_NOT = new Set(["motorway", "trunk", "serra", "ligação", "cycleway", "pedestrian", "living_street", "service"]);

// ------------------------------------------------------------------ céu e atmosfera
const SKY_VERT = `varying vec3 vDir;
void main() { vDir = position; vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position = p.xyww; }`;
const SKY_FRAG = `uniform vec3 zenith; uniform vec3 horizon; uniform vec3 ground; uniform vec3 sunColor; uniform vec3 sunDir;
uniform float sunDisc; uniform float night; uniform float envMode; varying vec3 vDir;
float hash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
void main() {
  vec3 d = normalize(vDir); float h = d.y;
  vec3 col = mix(horizon, zenith, pow(clamp(h, 0.0, 1.0), 0.5));
  if (h < 0.0) col = mix(horizon, ground, envMode * clamp(-h * 5.0, 0.0, 1.0));
  float s = max(dot(d, sunDir), 0.0);
  col += sunColor * (pow(s, 6.0) * 0.18 + pow(s, 48.0) * 0.35) * (1.0 - night);
  col += sunColor * smoothstep(0.99955, 0.9998, s) * sunDisc;
  if (night > 0.01 && h > 0.02 && envMode < 0.5) { vec3 q = floor(d * 420.0); float st = step(0.9982, hash(q)); col += vec3(st * night * (0.4 + 0.6 * hash(q + 3.1))); }
  gl_FragColor = vec4(col, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;
// a atmosfera conforme a altura do sol (graus): céu, horizonte, cor e força do sol, luz ambiente, neblina, exposição, noite
const ATM = [
  [-14, "#05080f", "#141c33", "#9db4ff", 0.30, 0.20, 0.00050, 1.25, 1.0],
  [-6, "#111a38", "#353a5c", "#9db4ff", 0.22, 0.25, 0.00050, 1.15, 0.85],
  [-1.5, "#273a6e", "#cf7d58", "#ff8a4a", 0.55, 0.35, 0.00058, 1.05, 0.25],
  [3, "#3a5995", "#f0a067", "#ff9b58", 1.9, 0.55, 0.00060, 1.0, 0.0],
  [10, "#3e6aad", "#efc9a4", "#ffd2a0", 2.6, 0.65, 0.00050, 1.0, 0.0],
  [25, "#3c75c4", "#c5daee", "#fff1de", 2.7, 0.7, 0.00042, 0.95, 0.0],
  [60, "#3672c9", "#bad4ef", "#fffaf2", 2.8, 0.72, 0.00038, 0.88, 0.0],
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

const QUALITY = {
  baixa: {pr: 0.85, shadow: 0, extent: 0, soft: false, aniso: 2},
  media: {pr: 1.25, shadow: 1024, extent: 70, soft: false, aniso: 4},
  alta: {pr: 2, shadow: 2048, extent: 110, soft: true, aniso: 8},
};
const LEVELS = ["baixa", "media", "alta"];
const LEVEL_NAME = {baixa: "baixa", media: "média", alta: "alta"};
const BG_INDOOR = new THREE.Color(0x1c222b);
// candeeiros, carros e árvores só até esta distância do centro do pedaço (ao longe não se veem); conforme a qualidade
const PROPS_M = {baixa: 450, media: 700, alta: 950};
const SKY_FLAT = new THREE.Color(0x9ec9ea);

// ------------------------------------------------------------------ a classe que o jogo usa
export class Graphics {
  constructor(canvasEl, camera) {
    this.camera = camera;
    this.renderer = new THREE.WebGLRenderer({canvas: canvasEl, antialias: true, powerPreference: "high-performance"});
    this.renderer.shadowMap.enabled = true;
    this.scene = new THREE.Scene();
    this.style = "realista"; this.wanted = "auto"; this.level = "media"; this.hour = "tarde"; this.indoor = false;
    this.notice = () => {};
    this.fps = 0; this._frames = 0; this._acc = 0; this._slow = 0; this._grace = 6; this._clock = 0; this._sunKey = "";
    // luzes
    this.hemi = new THREE.HemisphereLight(0xdfeeff, 0x4a5a3a, 1.1);
    this.sun = new THREE.DirectionalLight(0xfff2dd, 1.6);
    this.sun.shadow.camera.near = 1; this.sun.shadow.camera.far = 2000;
    this.sun.shadow.bias = -0.0004; this.sun.shadow.normalBias = 0.04;
    this.scene.add(this.hemi, this.sun, this.sun.target);
    this.lamp = new THREE.SpotLight(0xffe2b0, 0, 70, 0.55, 0.6, 1.2);        // o farol, à noite
    this.scene.add(this.lamp, this.lamp.target);
    // céu
    this.skyMat = new THREE.ShaderMaterial({vertexShader: SKY_VERT, fragmentShader: SKY_FRAG, side: THREE.BackSide, depthWrite: false, depthTest: false,
      uniforms: {zenith: {value: new THREE.Color()}, horizon: {value: new THREE.Color()}, ground: {value: srgb("#3b362f")}, sunColor: {value: new THREE.Color()},
        sunDir: {value: new THREE.Vector3(0, 1, 0)}, sunDisc: {value: 30}, night: {value: 0}, envMode: {value: 0}}});
    this.sky = new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), this.skyMat);
    this.sky.frustumCulled = false; this.sky.renderOrder = -10; this.scene.add(this.sky);
    this.envMat = this.skyMat.clone(); this.envMat.uniforms = THREE.UniformsUtils.clone(this.skyMat.uniforms); this.envMat.uniforms.envMode.value = 1;
    this.envMat.uniforms.sunDisc.value = 0;
    this.envScene = new THREE.Scene(); this.envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), this.envMat));
    this.pmrem = new THREE.PMREMGenerator(this.renderer); this.envRT = null;
    // água
    this.waterFlat = new THREE.MeshPhongMaterial({color: 0x2f6f9a, transparent: true, opacity: .92, shininess: 60});
    this.waterReal = null;
    this.water = new THREE.Mesh(new THREE.PlaneGeometry(40000, 40000), this.waterFlat);
    this.water.rotation.x = -Math.PI / 2; this.water.position.y = 0.2; this.scene.add(this.water);
    this.mats = null;                                                       // materiais do Realista (criados à primeira)
    this.sunDir = new THREE.Vector3(); this.atm = null;
    this._apply();
  }

  // opções: {graficos_estilo, graficos_qualidade, graficos_hora}; devolve true se o mundo tem de ser refeito
  configure(o = {}) {
    const style = o.graficos_estilo === "ilustrado" ? "ilustrado" : "realista";
    const wanted = LEVELS.includes(o.graficos_qualidade) ? o.graficos_qualidade : "auto";
    const hour = o.graficos_hora in HOURS || o.graficos_hora === "real" ? o.graficos_hora : "tarde";
    const rebuild = style !== this.style;
    if (wanted !== this.wanted) { this.wanted = wanted; this.level = wanted === "auto" ? "media" : wanted; this._slow = 0; this._grace = 6; }
    this.style = style; this.hour = hour;
    this._apply(rebuild);
    return rebuild;
  }
  resize(w, h) { this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); }
  setIndoor(on) { if (this.indoor !== !!on) { this.indoor = !!on; this._apply(); } }
  get qualityName() { return LEVEL_NAME[this.level] + (this.wanted === "auto" ? " (auto)" : ""); }

  _apply(recompile = false) {
    const real = this.style === "realista", Q = QUALITY[this.level], r = this.renderer;
    r.setPixelRatio(Q.pr < 1 ? Q.pr : Math.min(devicePixelRatio || 1, Q.pr));
    r.toneMapping = real ? THREE.ACESFilmicToneMapping : THREE.NoToneMapping;
    const softType = Q.soft ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap;
    if (r.shadowMap.type !== softType) { r.shadowMap.type = softType; recompile = true; }
    const shadows = real && !this.indoor && Q.shadow > 0;
    const S = this.sun.shadow;
    if (shadows && S.mapSize.x !== Q.shadow) { S.mapSize.set(Q.shadow, Q.shadow); S.map?.dispose(); S.map = null; }
    if (shadows) { const c = S.camera; c.left = c.bottom = -Q.extent; c.right = c.top = Q.extent; c.updateProjectionMatrix(); }
    this.sun.castShadow = shadows;
    if (this.mats) for (const t of this.mats.textures) t.anisotropy = Q.aniso;
    this.water.material = real ? this._waterReal() : this.waterFlat;
    this.sky.visible = real && !this.indoor;
    this.water.visible = !this.indoor;
    this._sunKey = ""; this._sky(true);
    if (recompile) this.scene.traverse(o => { const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach(x => { x.needsUpdate = true; }); });
  }

  _sunPos() {
    if (this.hour === "real") return sunAt(new Date());
    return HOURS[this.hour] || HOURS.tarde;
  }
  _sky(force = false) {
    // a luz, o céu, a neblina e o ambiente (reflexos) conforme o estilo e a hora
    const real = this.style === "realista", sc = this.scene;
    if (this.indoor) {
      sc.background = BG_INDOOR; sc.fog = new THREE.Fog(BG_INDOOR, 150, 600); sc.environment = real ? this.envRT?.texture || null : null;
      this.hemi.color.set(0xdfeeff); this.hemi.groundColor.set(0x4a5a3a); this.hemi.intensity = 1.1;
      this.sun.color.set(0xfff2dd); this.sun.intensity = 1.6; this.sun.position.set(-400, 900, 300); this.sun.target.position.set(0, 0, 0);
      this.lamp.intensity = 0; this.renderer.toneMappingExposure = 1; this._night = 0; this._nightMats();
      return;
    }
    if (!real) {
      sc.background = SKY_FLAT; sc.fog = new THREE.Fog(SKY_FLAT, 600, 4200); sc.environment = null;
      this.hemi.color.set(0xdfeeff); this.hemi.groundColor.set(0x4a5a3a); this.hemi.intensity = 1.1;
      this.sun.color.set(0xfff2dd); this.sun.intensity = 1.6; this.sun.position.set(-400, 900, 300); this.sun.target.position.set(0, 0, 0);
      this.lamp.intensity = 0; this.renderer.toneMappingExposure = 1; this._night = 0; this._nightMats();
      return;
    }
    const sp = this._sunPos(), key = sp.el.toFixed(1) + "/" + sp.az.toFixed(1);
    if (!force && key === this._sunKey) return;
    this._sunKey = key;
    const A = this.atm = atmosphere(sp.el);
    const dir = (el, az) => { const e = el * Math.PI / 180, a = az * Math.PI / 180;     // este = +x, norte = −z
      return new THREE.Vector3(Math.cos(e) * Math.sin(a), Math.sin(e), -Math.cos(e) * Math.cos(a)).normalize(); };
    const sunSky = dir(sp.el, sp.az);
    const lit = sp.el > -2 ? dir(Math.max(sp.el, 9), sp.az) : dir(42, sp.az + 160);   // de noite, a lua
    this.sunDir.copy(lit);
    for (const u of [this.skyMat.uniforms, this.envMat.uniforms]) {
      u.zenith.value.copy(A.zenith); u.horizon.value.copy(A.horizon); u.sunColor.value.copy(A.sun);
      u.sunDir.value.copy(sunSky); u.night.value = A.night;
    }
    this.skyMat.uniforms.sunDisc.value = sp.el > -1 ? 40 : 0;
    const fogCol = A.horizon.clone().lerp(A.zenith, 0.15);
    sc.background = fogCol; sc.fog = new THREE.FogExp2(fogCol, A.fog);
    this.sun.color.copy(A.sun); this.sun.intensity = A.sunI;
    this.hemi.color.copy(A.zenith).lerp(new THREE.Color(1, 1, 1), 0.45); this.hemi.groundColor.set(srgb("#4a4034")); this.hemi.intensity = A.hemiI;
    this.renderer.toneMappingExposure = A.exposure;
    this._night = A.night;
    // o ambiente (luz do céu e reflexos) volta a fazer-se quando o sol muda
    const old = this.envRT; this.envRT = this.pmrem.fromScene(this.envScene, 0, 0.1, 1000); old?.dispose();
    sc.environment = this.envRT.texture;
    this._nightMats();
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
      const nm = waterNormals(); nm.repeat.set(40000 / 24, 40000 / 24);
      this.waterReal = new THREE.MeshStandardMaterial({color: srgb("#1d4a63"), roughness: 0.08, metalness: 0, normalMap: nm, normalScale: new THREE.Vector2(0.35, 0.35)});
    }
    return this.waterReal;
  }
  _materials() {
    if (this.mats) return this.mats;
    const asph = asphaltTextures(), calc = calcadaTextures(), roof = roofTextures(), grass = groundTexture();
    const std = (o) => { const m = new THREE.MeshStandardMaterial({envMapIntensity: 0.6, ...o}); m.userData.shared = true; return m; };
    const road = (color, extra = {}) => std({map: asph.map, normalMap: asph.normalMap, normalScale: new THREE.Vector2(0.4, 0.4), color: srgb(color), roughness: 0.92, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, ...extra});
    const fac = (set) => tintable(std({map: set.map, roughnessMap: set.roughnessMap, emissiveMap: set.emissiveMap, emissive: new THREE.Color(1, 1, 1), emissiveIntensity: 0, vertexColors: true, roughness: 1, metalness: 0}));
    const F = {pombalino: facadeSet("pombalino", 61), azulejo: facadeSet("azulejo", 62), moderno: facadeSet("moderno", 63)}, GF = groundFloorSet(64);
    const M = {
      asfalto: road("#ffffff"), ciclovia: road("#c1574a"), servico: road("#d4d2cc"), fechada: road("#b9bec6"), terra: road("#a08d72"),
      calcada: std({map: calc.map, normalMap: calc.normalMap, normalScale: new THREE.Vector2(0.8, 0.8), roughness: 0.55, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3}),
      lancil: std({color: srgb("#c3bfb6"), roughness: 0.75, side: THREE.DoubleSide}),
      talude: std({color: srgb("#9a9386"), roughness: 1, side: THREE.DoubleSide}),
      marcas: std({color: srgb("#eeeeea"), roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4}),
      terreno: std({map: grass, vertexColors: true, roughness: 1}),
      fachada: {pombalino: fac(F.pombalino), azulejo: fac(F.azulejo), moderno: fac(F.moderno)},
      res: fac(GF),
      telhado: std({map: roof.map, normalMap: roof.normalMap, vertexColors: true, roughness: 0.82}),
      terraco: std({color: srgb("#b8b2a6"), vertexColors: true, roughness: 0.95}),
      tronco: std({color: srgb("#5b4433"), roughness: 1}),
      copa: std({roughness: 0.9, flatShading: true}),
      poste: std({color: srgb("#22302b"), roughness: 0.5, metalness: 0.6}),
      lampHead: std({color: srgb("#fff3d6"), emissive: srgb("#ffd79a"), emissiveIntensity: 0.2, roughness: 0.3}),
      carro: std({roughness: 0.4, metalness: 0.2}),
      vidro: std({color: srgb("#1a2027"), roughness: 0.08, metalness: 0.2}),
      roda: std({color: srgb("#151515"), roughness: 0.9}),
    };
    for (const k of ["copa", "carro"]) M[k].color = new THREE.Color(1, 1, 1);
    M.windows = [M.fachada.pombalino, M.fachada.azulejo, M.fachada.moderno, M.res];
    M.textures = [asph.map, asph.normalMap, calc.map, calc.normalMap, roof.map, roof.normalMap, grass,
      ...Object.values(F).flatMap(s => [s.map, s.roughnessMap, s.emissiveMap]), GF.map, GF.roughnessMap, GF.emissiveMap];
    for (const t of M.textures) t.anisotropy = QUALITY[this.level].aniso;
    // árvores, candeeiros e carros (geometrias partilhadas)
    M.geo = {
      tronco: new THREE.CylinderGeometry(0.16, 0.28, 1, 7).translate(0, 0.5, 0),
      copa: blob(2.4, 1, 71), pinha: blob(2.6, 1, 72).scale(1.35, 0.5, 1.35),
      poste: new THREE.CylinderGeometry(0.06, 0.09, 5, 6).translate(0, 2.5, 0),
      lanterna: new THREE.CylinderGeometry(0.22, 0.14, 0.55, 6).translate(0, 5.25, 0),
      carro: carBody(), vidros: carGlass(), rodas: carWheels(),
    };
    this.mats = M; this._nightMats();
    return M;
  }

  // o grupo de um pedaço do mapa
  buildArea(a, {sport = "bike", cut = null, circuit = null} = {}) {
    const g = new THREE.Group(), P = plan(a);
    if (this.style === "ilustrado") {
      g.add(terrainIlustrado(a.terrain_far, 1.5, hollowFar(a.terrain_far, a.terrain)));
      g.add(terrainIlustrado(a.terrain, 0.3, carved(a.terrain, cut || a.roads)));
      const lane = laneMesh(a.roads, sport); if (lane) g.add(lane);
      for (const m of roadsIlustrado(a.roads)) g.add(m);
      for (const m of sceneryIlustrado(P)) g.add(m);
      return g;
    }
    const M = this._materials();
    const urban = urbanMask(a.roads);
    g.add(this._terrain(a.terrain_far, 1.5, hollowFar(a.terrain_far, a.terrain), urban));
    g.add(this._terrain(a.terrain, 0.3, carved(a.terrain, cut || a.roads), urban));
    const lane = laneMesh(a.roads, sport); if (lane) g.add(lane);
    const under = circuit ? underCircuit(circuit) : () => false;           // as ruas por baixo de um crit de rua não se desenham
    const roads = a.roads.filter(r => !under(r));
    for (const m of this._roads(roads, P)) g.add(m);
    for (const m of buildings(P.blds, M)) g.add(m);
    const near = PROPS_M[this.level];
    for (const m of trees(P, roads, M, a.cx, a.cy, near + 400)) g.add(m);
    for (const m of streetProps(roads, P, M, a.cx, a.cy, near)) g.add(m);
    return g;
  }
  dispose(group) {
    group.traverse(o => {
      if (o.isInstancedMesh) o.dispose();                                   // as matrizes das instâncias
      if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose();
      const m = o.material; if (m && !m.userData?.shared) m.dispose();
    });
  }

  _terrain(p, drop, hs, urban) {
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
    const m = new THREE.Mesh(g, M.terreno); m.receiveShadow = true; return m;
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
      B("talude").wall(pts, -hw, -2.2, 0.35, 4, 4); B("talude").wall(pts, hw, -2.2, 0.35, 4, 4);
      const t0 = trimAt(pts[0]), t1 = trimAt(pts[pts.length - 1]);
      if (r.dense >= 12 && !SIDEWALK_NOT.has(r.hw)) {                         // passeios em calçada, com lancil
        const sw = r.dense >= 30 ? 3 : 2.2, sp = sub(pts, cum, t0, L - t1);
        if (sp) for (const s of [-1, 1]) {
          const o1 = s * hw, o2 = s * (hw + sw);
          B("calcada").band(sp, Math.min(o1, o2), Math.max(o1, o2), 0.5, 1.5, 1.5);
          B("lancil").wall(sp, o1, 0.3, 0.5, 1, 1);
          B("talude").wall(sp, o2, -2.2, 0.5, 4, 4);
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
    if (focus) { this.water.position.x = focus.x; this.water.position.z = focus.z; }
    if (real && this.waterReal) { const o = this.waterReal.normalMap.offset; o.x = (o.x + dt * 0.004) % 1; o.y = (o.y + dt * 0.0025) % 1; }
    if (real && !this.indoor && focus) {
      if (this.hour === "real" && (this._clock += dt) > 30) { this._clock = 0; this._sky(); }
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
      if (this.wanted === "auto" && riding && this._grace <= 0 && this.level !== "baixa") {
        this._slow = this.fps < 26 ? this._slow + 1 : 0;
        if (this._slow >= 3) {
          this.level = LEVELS[LEVELS.indexOf(this.level) - 1]; this._slow = 0; this._grace = 8; this._apply();
          this.notice(`🖥 Gráficos: qualidade automática baixou para «${LEVEL_NAME[this.level]}» (${Math.round(this.fps)} imagens/s)`);
        }
      }
    }
  }
  render() { this.renderer.render(this.scene, this.camera); }
  // os recintos ao ar livre: no Realista os materiais passam a PBR e recebem sombras (o original guarda-se para o Ilustrado)
  adoptVenue(group, indoor) {
    const real = this.style === "realista" && !indoor;
    group.traverse(o => {
      if (!o.isMesh) return;
      const orig = o.userData.orig || o.material;
      if (real && orig.isMeshLambertMaterial) {
        o.userData.orig = orig;
        o.material = new THREE.MeshStandardMaterial({color: orig.color, side: orig.side, roughness: 0.85, envMapIntensity: 0.6,
          polygonOffset: orig.polygonOffset, polygonOffsetFactor: orig.polygonOffsetFactor, polygonOffsetUnits: orig.polygonOffsetUnits});
        o.receiveShadow = true; o.castShadow = o.geometry.type === "BoxGeometry";
      } else if (!real && o.userData.orig) {
        o.material.dispose(); o.material = o.userData.orig; delete o.userData.orig; o.receiveShadow = o.castShadow = false;
      }
    });
  }
  rebuilt() { this._grace = Math.max(this._grace, 4); }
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
function blob(r, detail, seed) {
  // uma copa: icosaedro com os vértices mexidos (o mesmo vértice mexe-se igual em todas as faces)
  const g = new THREE.IcosahedronGeometry(r, detail), p = g.attributes.position, rnd = rand(seed), seen = new Map();
  for (let i = 0; i < p.count; i++) {
    const k = p.getX(i).toFixed(3) + p.getY(i).toFixed(3) + p.getZ(i).toFixed(3);
    if (!seen.has(k)) seen.set(k, 0.8 + rnd() * 0.4);
    const f = seen.get(k); p.setXYZ(i, p.getX(i) * f, p.getY(i) * f * 0.9, p.getZ(i) * f);
  }
  g.computeVertexNormals();
  return g;
}
function carShape(points, width) {
  const s = new THREE.Shape(); points.forEach(([x, y], i) => i ? s.lineTo(x, y) : s.moveTo(x, y));
  return new THREE.ExtrudeGeometry(s, {depth: width, bevelEnabled: false}).translate(0, 0, -width / 2);
}
function carBody() {
  // a carroçaria (até à cintura) e o tejadilho; os vidros são a peça escura do meio
  return merge([carShape([[-2.1, 0.3], [2.1, 0.3], [2.16, 0.72], [1.95, 0.98], [-2.02, 1.0], [-2.14, 0.8]], 1.74),
    carShape([[0.6, 1.37], [-1.1, 1.39], [-1.08, 1.46], [0.5, 1.44]], 1.62)]);
}
function carGlass() {
  return carShape([[1.0, 0.97], [0.56, 1.39], [-1.08, 1.41], [-1.62, 0.97]], 1.6);
}
function carWheels() {
  const parts = [];
  for (const x of [1.35, -1.35]) for (const z of [0.78, -0.78]) {
    const w = new THREE.CylinderGeometry(0.33, 0.33, 0.24, 7); w.rotateX(Math.PI / 2); w.translate(x, 0.33, z); parts.push(w.toNonIndexed());
  }
  return merge(parts);
}
function merge(geos) {
  const pos = [], nrm = [];
  for (const g of geos) { pos.push(...g.attributes.position.array); nrm.push(...g.attributes.normal.array); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3));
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
    const shift = Math.floor(r() * 4) / 4;
    for (let i = 0; i < 4; i++) {
      const [x1, y1] = C[i], [x2, y2] = C[(i + 1) % 4], len = Math.hypot(x2 - x1, y2 - y1);
      const P = (x, y, z) => [x, z, -y];
      if (zg > zb) {
        const n = Math.max(1, Math.round(len / 4));
        ground.quad(P(x1, y1, zb), P(x2, y2, zb), P(x2, y2, zg), P(x1, y1, zg), [0, 0], [n, 0], [n, (zg - zb) / 5.5], [0, (zg - zb) / 5.5], gtint);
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
    // telhado de quatro águas, com beirado
    const long = b.w >= b.d, A = (long ? b.w : b.d) / 2 + 0.35, Bh = (long ? b.d : b.w) / 2 + 0.35;
    const ax = long ? ux : vx, ay = long ? uy : vy, bx = -ay, by = ax, rise = Bh * 0.42, ridge = Math.max(0, A - Bh);
    const E = [[-A, -Bh], [A, -Bh], [A, Bh], [-A, Bh]].map(([p, q]) => [cx + ax * p + bx * q, cy + ay * p + by * q, zt]);
    const R0 = [cx - ax * ridge, cy - ay * ridge, zt + rise], R1 = [cx + ax * ridge, cy + ay * ridge, zt + rise];
    const P = ([x, y, z]) => [x, z, -y], rc = srgb(PALETTE.telha[Math.floor(r() * PALETTE.telha.length)]);
    const slope = Math.hypot(Bh, rise) / 1.6, along = A * 2 / 2;
    roofs.quad(P(E[0]), P(E[1]), P(R1), P(R0), [0, 0], [along, 0], [along - (A - ridge) / 2, slope], [(A - ridge) / 2, slope], rc);
    roofs.quad(P(E[2]), P(E[3]), P(R0), P(R1), [0, 0], [along, 0], [along - (A - ridge) / 2, slope], [(A - ridge) / 2, slope], rc);
    roofs.tri(P(E[1]), P(E[2]), P(R1), [0, 0], [Bh, 0], [Bh / 2, slope], rc);
    roofs.tri(P(E[3]), P(E[0]), P(R0), [0, 0], [Bh, 0], [Bh / 2, slope], rc);
  }
  const out = [];
  for (const [k, t] of Object.entries(walls)) { const m = t.mesh(M.fachada[k]); if (m) out.push(m); }
  for (const [t, m] of [[ground, M.res], [roofs, M.telhado], [flats, M.terraco]]) { const x = t.mesh(m); if (x) out.push(x); }
  return out;
}

function trees(P, roads, M, cx, cy, radius) {
  // as árvores do plano e, nas avenidas largas da cidade, alinhamentos nos passeios
  const near = t => Math.hypot(t.x - cx, t.y - cy) < radius;
  const list = P.trees.filter(near).map(t => ({...t}));
  for (const r of roads) {
    if (r.mode !== "road" || !r.ok || !(r.w >= 10) || !(r.dense >= 12) || SIDEWALK_NOT.has(r.hw)) continue;
    const pts = clean(r.pts), cum = lengths(pts), L = cum[cum.length - 1], rnd = rand(r.id * 97 + 5);
    for (let d = 8; d < L - 8; d += 13) for (const s of [-1, 1]) {
      if (rnd() < 0.25) continue;
      const p = sub(pts, cum, d, d + 0.5); if (!p) continue;
      const [x1, y1, z] = p[0], [x2, y2] = p[p.length - 1], L2 = Math.hypot(x2 - x1, y2 - y1) || 1, nx = -(y2 - y1) / L2, ny = (x2 - x1) / L2;
      const off = s * (r.w / 2 + 1.5), x = x1 + nx * off, y = y1 + ny * off;
      if (!near({x, y}) || !P.clear(x, y, 0.8) || !P.free(x, y, 1.0)) continue;
      list.push({x, y, z: z + 0.4, s: 0.55 + rnd() * 0.25, street: true});
    }
  }
  if (!list.length) return [];
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), col = new THREE.Color();
  const pines = list.filter(t => !t.street && t.z > 45 && (Math.floor(t.x * 3.1 + t.y * 1.7) & 3) === 0), round = list.filter(t => !pines.includes(t));
  const out = [];
  const trunk = new THREE.InstancedMesh(M.geo.tronco, M.tronco, list.length); trunk.userData.sharedGeo = true;
  const crowns = [[round, M.geo.copa, 1], [pines, M.geo.pinha, 2.1]];
  let ti = 0;
  for (const [arr, geo, tall] of crowns) {
    if (!arr.length) continue;
    const crown = new THREE.InstancedMesh(geo, M.copa, arr.length); crown.userData.sharedGeo = true;
    arr.forEach((t, i) => {
      const r = rand(Math.floor(t.x * 11 + t.y * 17)), s = t.s, th = (tall > 1 ? 7 : 2.8) * s * (0.85 + r() * 0.3);
      q.setFromAxisAngle(up, r() * Math.PI * 2);
      m4.compose(new THREE.Vector3(t.x, t.z + th + 1.6 * s, -t.y), q, new THREE.Vector3(s, s, s)); crown.setMatrixAt(i, m4);
      const jac = tall === 1 && t.street && r() < 0.18;                    // jacarandás em flor
      crown.setColorAt(i, jac ? col.set(srgb("#8f78c9")) : col.setHSL(0.2 + r() * 0.09, 0.32 + r() * 0.18, tall > 1 ? 0.26 + r() * 0.05 : 0.3 + r() * 0.1, THREE.SRGBColorSpace));
      m4.compose(new THREE.Vector3(t.x, t.z, -t.y), q, new THREE.Vector3(s * 1.2, th + 1.2 * s, s * 1.2)); trunk.setMatrixAt(ti++, m4);
    });
    crown.castShadow = true; crown.receiveShadow = true; out.push(crown);
  }
  trunk.count = ti; trunk.castShadow = true; out.push(trunk);
  return out;
}

function streetProps(roads, P, M, cx, cy, radius) {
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
      if (near(x, y)) lamps.push([x - uy * off, y + ux * off, z + 0.5]);
    }
    if (r.w >= 8 && r.ok) for (let d = j0 + 3; d < L - j1 - 3; d += 6.2) for (const s of [-1, 1]) {
      if (rnd() > 0.4) continue;
      const a = at(d); if (!a || !near(a[0], a[1])) continue;
      const [x, y, z, ux, uy] = a, off = s * (r.w / 2 - 1.15);
      cars.push([x - uy * off, y + ux * off, z + 0.35, Math.atan2(uy, ux) + (s > 0 ? Math.PI : 0), rnd]);
    }
  }
  const out = [], m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), one = new THREE.Vector3(1, 1, 1), col = new THREE.Color();
  if (lamps.length) {
    const pole = new THREE.InstancedMesh(M.geo.poste, M.poste, lamps.length), head = new THREE.InstancedMesh(M.geo.lanterna, M.lampHead, lamps.length);
    lamps.forEach(([x, y, z], i) => { m4.compose(new THREE.Vector3(x, z, -y), q.identity(), one); pole.setMatrixAt(i, m4); head.setMatrixAt(i, m4); });
    pole.castShadow = true; for (const m of [pole, head]) { m.userData.sharedGeo = true; out.push(m); }
  }
  if (cars.length) {
    const CARS = ["#f2f2f0", "#f2f2f0", "#b9bcc0", "#8d9196", "#2b2d31", "#1d2a44", "#7a1f24", "#d8d2c2", "#4e6b84", "#355e3b"];
    const body = new THREE.InstancedMesh(M.geo.carro, M.carro, cars.length), glass = new THREE.InstancedMesh(M.geo.vidros, M.vidro, cars.length);
    const wheels = new THREE.InstancedMesh(M.geo.rodas, M.roda, cars.length);
    cars.forEach(([x, y, z, h, rnd], i) => {
      q.setFromAxisAngle(up, h); m4.compose(new THREE.Vector3(x, z, -y), q, one);
      body.setMatrixAt(i, m4); glass.setMatrixAt(i, m4); wheels.setMatrixAt(i, m4);
      body.setColorAt(i, col.set(srgb(CARS[Math.floor(rnd() * CARS.length)])));
    });
    body.castShadow = true;
    for (const m of [body, glass, wheels]) { m.userData.sharedGeo = true; out.push(m); }
  }
  return out;
}
