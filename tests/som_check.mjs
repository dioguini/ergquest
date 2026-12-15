// Verifica as regras do som (static/som.js), sem Web Audio: quando soam os passos e as remadas, que sinal tem
// cada mensagem, os sinos pelo relógio, e as camadas contínuas (vento, pneus, roda livre, rio, pássaros…).
// Uso: node tests/som_check.mjs <caminho de som.js>
import {readFileSync} from "node:fs";
const src = readFileSync(process.argv[2], "utf8");
const S = await import("data:text/javascript," + encodeURIComponent(src));
const TAU = Math.PI * 2, out = {};
// passos: 2 por ciclo da passada; remada: ataque e saída por ciclo; sem avançar, nada
let ph = 0, steps = 0, row = [0, 0];
for (let i = 0; i < 600; i++) { const n = ph + 0.21; steps += S.crossings(ph, n, S.STRIKES).length; for (const k of S.crossings(ph, n, S.ROW_MARKS)) row[k]++; ph = n; }
out.cycles = +(ph / TAU).toFixed(2); out.steps = steps; out.row = row;
out.still = S.crossings(5, 5, S.STRIKES).length + S.crossings(5, 4, S.STRIKES).length + S.crossings(0, 50, S.STRIKES).length;
out.order = S.crossings(1.9, 1.9 + TAU, S.STRIKES);
out.cues = Object.fromEntries([
  "Na próxima: esquerda", "📱 Novos pedidos no telemóvel", "Aceite: Bowl Farol → Rua X", "Recolheste a comida em Y. Leva a Z",
  "Entregue em Rua Z: ★★★★☆", "🏁 Segmento: Castelo · 1,2 km", "🏁 Castelo: 4:12 (−0:03)", "🏆 Volta recorde no recinto: 1:02",
  "🏁 Castelo: 4:12 · 🥇 Bateste Ana! Novo rival: Rui", "🏁 Saíste do segmento Castelo: não conta", "🏁 3…", "🏁 Partida! 10 voltas",
  "Volta 3 · 1:05", "🔔 Última volta!", "⚠ O ladrão vai arrancar!", "Mudança 7 · +2,0 %", "👥 Entraste no grupo (Z2)",
  "Pausa", "GPS ligado: segues a rota",
].map(t => [t, S.pickCue(t)]));
// sinos: as horas à hora certa (1–12), uma badalada à meia hora, nada no resto
out.bells = [S.bellsDue(9 * 60 + 59.9, 10 * 60 + 0.1), S.bellsDue(23 * 60 + 59.5, 24 * 60), S.bellsDue(12 * 60 + 29.9, 12 * 60 + 30.05),
             S.bellsDue(10 * 60 + 5, 10 * 60 + 5.2), S.bellsDue(0 * 60 + 59.9, 60.1), S.bellsDue(600, 600)];
out.surface = [S.surfaceOf("pedestrian"), S.surfaceOf("residential"), S.surfaceOf("serra"), S.surfaceOf(null, {indoor: true}),
               S.surfaceOf(null, {indoor: false}, "run"), S.surfaceOf("primary", null, "row")];
out.att = [S.attenuate(2), S.attenuate(7), S.attenuate(30)].map(x => +x.toFixed(3));
out.fw = +S.freewheelHz(8).toFixed(1);
const base = {sport: "bike", v: 9, cad: 90, moving: true, surface: "asfalto", water: 0, green: 0, night: 0, rain: 0, cars: 6};
const M = o => S.mixLevels({...base, ...o});
out.mix = {
  null: Object.values(S.mixLevels(null)).filter(x => x !== 0 && x !== 300 && x !== 900).length,
  windSlowFast: [M({v: 3}).wind, M({v: 12}).wind].map(x => +x.toFixed(3)),
  coast: [M({moving: false}).freewheel > 0, M({moving: false}).chain, M({}).freewheel, M({}).chain > 0],
  calcada: [M({surface: "calcada"}).rough > 0, M({}).rough],
  park: [M({green: 0.6}).birds > 0, M({green: 0.6, night: 0.9}).birds, M({green: 0.6, night: 0.9}).crickets > 0],
  river: [M({water: 0.5}).gulls > 0, M({water: 0.5}).water > 0, M({}).gulls],
  indoor: [M({indoor: true, water: 1, green: 1, rain: 1}).city, M({indoor: true, green: 1}).birds, M({indoor: true, rain: 1}).rain],
  row: [M({sport: "row", v: 4}).hull > 0, M({sport: "row", v: 4}).water > 0, M({sport: "row"}).tyre],
  run: [M({sport: "run"}).tyre, M({sport: "run"}).chain],
};
console.log(JSON.stringify(out));
