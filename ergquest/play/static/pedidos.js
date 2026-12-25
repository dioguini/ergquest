// Os pedidos na rua e o resumo de cada um: onde fica a figura (no passeio, nunca na estrada nem dentro de uma casa),
// os adereços, o que está debaixo do rato e o desenho da altimetria com o separador na origem.
import * as THREE from "/static/three.module.min.js";

export const ORIGIN_NAME = {restaurante: "Restaurante", loja: "Loja", doca: "Doca", pessoa: "Pessoa", "táxi": "Passageiro à espera de táxi",
  roubo: "Local do roubo", "pessoa na água": "Pessoa na água"};
const KIND_ICON = {food: "🍲", parcel: "📦", express: "💊", ferry: "⚓", taxi: "🛺", recado: "📝", perseguicao: "🚨", salvamento: "🛟"};

// tudo o que se vê na rua: os pedidos do telemóvel, as surpresas e quem está à espera do que já aceitaste
export function streetList(J) {
  const out = [], add = (v, p, name, more = {}) => out.push({id: v.id, kind: v.kind, zone: v.effort?.zone, story: !!v.story, x: p.x, y: p.y, z: p.z, name, click: true, surprise: false, ...more});
  if (!J || J.held && J.held !== "turno") return out;
  const qa = J.quests?.active, busy = !!(J.active?.length || qa);
  if (!qa) for (const j of J.offers || []) add(j, j.pickup, j.source);
  if (!busy) for (const q of J.quests?.offers || []) if (!q.npc) add(q, q.origin || q.stops[0], who(q));
  for (const s of J.surprises || []) add(s, s.pickup || s.origin || s.stops[0], s.source || who(s), {surprise: true});
  for (const j of J.active || []) if (j.state === "accepted") add(j, j.pickup, j.source, {click: false});
  if (qa && (qa.kind === "taxi" || qa.kind === "salvamento") && !qa.aboard) add(qa, qa.stops[0], who(qa), {click: false});
  return out;
}
const who = q => q.kind === "perseguicao" ? "Roubaram-me!" : q.kind === "recado" ? q.title : (q.origin || q.stops[0]).name.split(" · ")[0];
export const labelOf = s => `${s.story ? "📖 " : s.surprise ? "✨ " : ""}${KIND_ICON[s.kind] || "📍"} ${s.name}${s.zone ? ` · Z${s.zone}` : ""}${s.surprise ? " · XP ×2" : ""}`;

const segDist = (px, py, ax, ay, bx, by) => {
  const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy, t = L ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / L)) : 0;
  return Math.hypot(px - ax - dx * t, py - ay - dy * t);
};
// o passeio mais perto de (x, y): fora de todas as faixas e das casas
export function pavement(x, y, z, roads, solids) {
  const near = [];
  for (const r of roads || []) {
    if (r.mode && r.mode !== "road") continue;
    for (let i = 1; i < r.pts.length; i++) {
      const [ax, ay] = r.pts[i - 1], [bx, by] = r.pts[i];
      if (Math.min(ax, bx) - 40 < x && x < Math.max(ax, bx) + 40 && Math.min(ay, by) - 40 < y && y < Math.max(ay, by) + 40) near.push([ax, ay, bx, by, (r.w || 4) / 2]);
    }
  }
  let best = [x, y], score = Infinity;
  for (let d = 3; d <= 16; d += 1) for (let k = 0; k < 20; k++) {
    const a = k / 20 * Math.PI * 2, px = x + Math.cos(a) * d, py = y + Math.sin(a) * d;
    let gap = Infinity;
    for (const s of near) gap = Math.min(gap, segDist(px, py, s[0], s[1], s[2], s[3]) - s[4]);
    if (gap < 0.7) continue;
    if (solids?.at(px, py, z + 1) || solids?.at(px + 0.6, py, z + 1) || solids?.at(px - 0.6, py, z + 1) || solids?.at(px, py + 0.6, z + 1) || solids?.at(px, py - 0.6, z + 1)) continue;
    const s = d + (gap === Infinity ? 0 : Math.max(0, gap - 1.5) * 1.5);
    if (s < score) { score = s; best = [px, py]; }
  }
  return best;
}

// ------------------------------------------------------------------ adereços (à volta da pessoa; +x é para onde ela olha)
const mat = (color, o = {}) => new THREE.MeshLambertMaterial({color, ...o});
function box(g, c, w, h, d, x, y, z, ry = 0) { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(c)); m.position.set(x, y, z); m.rotation.y = ry; m.castShadow = true; g.add(m); return m; }
function crate(g, x, y, z, c = 0xa9804f) { box(g, c, .52, .4, .4, x, y + .2, z, .3); box(g, 0xe8ddc4, .53, .05, .1, x, y + .3, z, .3); }
export function props(s) {
  const g = new THREE.Group(), water = s.water;
  if (s.surprise) {                                                    // o brilho dourado das surpresas
    const ring = new THREE.Mesh(new THREE.TorusGeometry(water ? 3.4 : 1.25, water ? .12 : .07, 8, 48), new THREE.MeshBasicMaterial({color: 0xffc94a, transparent: true, opacity: .9}));
    ring.rotation.x = Math.PI / 2; ring.position.y = water ? .45 : .16; g.add(ring); g.userData.ring = ring;
  }
  if (s.kind === "salvamento") {
    const b = new THREE.Mesh(new THREE.TorusGeometry(.42, .12, 10, 28), mat(0xff5a2c)); b.rotation.x = Math.PI / 2; b.position.set(.1, .12, 0); g.add(b);
  } else if (water && s.surprise && /Boia/.test(s.name)) {
    const b = new THREE.Mesh(new THREE.SphereGeometry(.75, 20, 14), mat(0xf08a24)); b.position.y = .2; g.add(b);
    const p = new THREE.Mesh(new THREE.CylinderGeometry(.04, .04, 1.8, 8), mat(0x30343a)); p.position.y = 1.5; g.add(p);
    box(g, 0xffc94a, .5, .32, .02, .27, 2.2, 0); crate(g, 1.3, -.08, .2);
  } else if (water && s.surprise) {                                    // um barquinho parado
    const hull = new THREE.Mesh(new THREE.SphereGeometry(1, 28, 12, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2), mat(/Veleiro/.test(s.name) ? 0xf4f4ef : 0x2f6f9f, {side: THREE.DoubleSide}));
    hull.scale.set(2.8, .75, 1.05); hull.position.y = .95; g.add(hull);
    for (const x of [-1.5, 0, 1.4]) box(g, 0xb98d5a, .3, .06, 1.7 - Math.abs(x) * .35, x, .84, 0);
    box(g, 0x8a6b45, 3, .05, .9, 0, .55, 0); crate(g, -1, .58, .1);
    if (/Veleiro/.test(s.name)) {
      const m = new THREE.Mesh(new THREE.CylinderGeometry(.05, .06, 6, 8), mat(0xc9ccd0)); m.position.set(.7, 3.5, 0); g.add(m);
      const sail = new THREE.Mesh(new THREE.BufferGeometry(), mat(0xf7f5ec, {side: THREE.DoubleSide}));
      sail.geometry.setAttribute("position", new THREE.Float32BufferAttribute([.6, 1.7, 0, .6, 6.4, 0, -2.1, 1.7, .35], 3)); sail.geometry.computeVertexNormals(); g.add(sail);
    }
  } else if (water) {                                                  // o pontão da doca
    box(g, 0x8d7a60, 4.2, .35, 3, 0, .35, 0); for (const z of [-1.3, 1.3]) box(g, 0x5a4a38, .2, 1.2, .2, 1.8, .7, z);
    if (s.kind === "ferry") { crate(g, -.9, .52, .7); crate(g, -1, .52, .15, 0x8a6b45); }
  } else if (s.kind === "food" || s.kind === "parcel" || s.kind === "express") {
    const c = {food: 0xc0392b, parcel: 0x2b5f8e, express: 0x2f8f5b}[s.kind];
    for (const k of [1, -1]) { const b = box(g, 0x2a2622, .04, .95, .6, .15 + k * .17, .47, 1.15); b.rotation.z = k * .32; box(g, c, .045, .5, .46, .165 + k * .19, .52, 1.15).rotation.z = k * .32; }
    crate(g, .15, 0, -.75, s.kind === "food" ? 0xd24a35 : 0xa9804f);
  } else if (s.kind === "taxi") {
    box(g, 0x37507a, .3, .55, .42, .05, .32, .65); box(g, 0x1d2230, .04, .18, .2, .05, .68, .65);
  } else if (s.kind === "recado") crate(g, .1, 0, .7, 0xc79a5c);
  return g;
}

// ------------------------------------------------------------------ o que está debaixo do rato
const _a = new THREE.Vector3(), _b = new THREE.Vector3();
// items: [{id, pos: Vector3, h, reach}]; devolve o id mais perto do ponto do ecrã (px, dentro de `rect`)
export function pick(items, camera, rect, cx, cy) {
  let best = null, score = Infinity;
  for (const it of items) {
    _a.copy(it.pos).project(camera); _b.copy(it.pos); _b.y += it.h; _b.project(camera);
    if (_a.z > 1 || _b.z > 1) continue;
    const X = v => rect.left + (v.x + 1) / 2 * rect.width, Y = v => rect.top + (1 - v.y) / 2 * rect.height;
    const d = segDist(cx, cy, X(_a), Y(_a), X(_b), Y(_b)), reach = Math.max(it.reach || 22, Math.abs(Y(_a) - Y(_b)) * .3);
    if (d <= reach && d + (it.far || 0) < score) { score = d + (it.far || 0); best = it.id; }
  }
  return best;
}

// ------------------------------------------------------------------ a altimetria do resumo
// até à origem a laranja; depois do separador, o caminho com o pedido, a cinzento-azulado
export function drawAltimetry(cv, v, fmt) {
  const dpr = globalThis.devicePixelRatio || 1, ctx = cv.getContext("2d"), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; ctx.scale(dpr, dpr);
  ctx.fillStyle = "#16222f"; ctx.fillRect(0, 0, w, h);
  const P = v.profile, D = P.at(-1)[0] || 1, zs = P.map(p => p[1]), zmin = Math.min(...zs), zmax = Math.max(...zs);
  const mid = (zmin + zmax) / 2, span = Math.max(30, zmax - zmin), lo = zmin === zmax ? zmin - 4 : Math.min(zmin, mid - span / 2), hi = lo + span;
  const T = 38, B = 18, X = d => 6 + d / D * (w - 12), Y = z => h - B - 4 - (z - lo) / (hi - lo) * (h - T - B - 8);
  const S = Math.min(D, v.split_m), part = (a, b, fill, line) => {
    const pts = P.filter(p => p[0] >= a - .1 && p[0] <= b + .1); if (pts.length < 2) return;
    ctx.beginPath(); ctx.moveTo(X(pts[0][0]), h - B); pts.forEach(p => ctx.lineTo(X(p[0]), Y(p[1]))); ctx.lineTo(X(pts.at(-1)[0]), h - B); ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
    ctx.beginPath(); pts.forEach((p, i) => i ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]))); ctx.strokeStyle = line; ctx.lineWidth = 2; ctx.stroke();
  };
  part(S, D, "rgba(125,150,178,.28)", "#8ea6c0"); part(0, S, "rgba(255,181,71,.42)", "#ffb547");
  ctx.font = "11px system-ui"; ctx.textBaseline = "alphabetic";
  ctx.setLineDash([3, 4]); ctx.strokeStyle = "rgba(200,215,230,.6)"; ctx.lineWidth = 1;
  for (const l of v.legs.slice(1, -1)) { ctx.beginPath(); ctx.moveTo(X(l.at_m), T - 6); ctx.lineTo(X(l.at_m), h - B); ctx.stroke(); }
  ctx.setLineDash([]);
  // o separador: a origem do pedido
  const sx = Math.max(7, Math.min(w - 7, X(S)));
  ctx.strokeStyle = "#fff"; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.moveTo(sx, 20); ctx.lineTo(sx, h - B); ctx.stroke();
  ctx.font = "bold 12px system-ui"; let name = "📍 " + v.legs[0].name.split(" · ")[0];
  while (ctx.measureText(name).width > w * .6 && name.length > 6) name = name.slice(0, -2) + "…";
  const nw = ctx.measureText(name).width + 14, nx = Math.max(2, Math.min(w - nw - 2, sx - nw / 2));
  ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(nx, 3, nw, 18, 6); ctx.fill(); ctx.fillStyle = "#101a26"; ctx.textAlign = "left"; ctx.fillText(name, nx + 7, 16);
  // eixos: a cota mais alta e a mais baixa; os quilómetros da partida, da origem e do fim
  ctx.font = "11px system-ui"; ctx.fillStyle = "#c4d0dc";
  if (zmax - zmin >= 1) { const i = zs.indexOf(zmax), t = `${Math.round(zmax)} m`, tw = ctx.measureText(t).width; ctx.fillText(t, Math.max(4, Math.min(w - tw - 4, X(P[i][0]) - tw / 2)), Math.max(T - 4, Y(zmax) - 5)); }
  ctx.fillStyle = "#9fb0c3"; ctx.fillText("aqui", 6, h - 5);
  const end = `${fmt(D / 1000, 1)} km`, ew = ctx.measureText(end).width; ctx.fillText(end, w - ew - 6, h - 5);
  const st = `${fmt(S / 1000, 1)} km`, tw = ctx.measureText(st).width, tx = sx - tw / 2;
  if (tx > 34 && tx + tw < w - ew - 14) { ctx.fillStyle = "#fff"; ctx.fillText(st, tx, h - 5); }
}
