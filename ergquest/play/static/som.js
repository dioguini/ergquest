// O som do jogo, todo sintetizado aqui com Web Audio: não há ficheiros de som (nem licenças de terceiros).
//
// Quatro grupos, cada um com o seu volume nas opções (⚙ Opções → Som):
//   - ambiente: o murmúrio da cidade, o rio, a chuva, os pássaros nos jardins, as gaivotas perto da água, os
//     grilos à noite e os sinos das igrejas a dar as horas (pelo relógio);
//   - atleta: o vento (cresce com a velocidade), os pneus no chão (asfalto liso, calçada a trepidar, terra), a
//     corrente a girar e a roda livre a estalar quando deixas de pedalar, as mudanças, os passos na calçada ao
//     ritmo da passada, a pá a entrar na água e o banco a deslizar ao ritmo da remada;
//   - trânsito: os carros à tua volta (motor e pneus, mais alto perto, à esquerda ou à direita, efeito Doppler);
//   - avisos: sinais curtos para as mensagens do jogo (curvas, pedidos, entregas, segmentos, recordes, voltas).
//
// As funções puras (o que soa e quando) estão exportadas e testam-se em Node; a classe `Sound` só cria o
// AudioContext depois de um clique ou de uma tecla (os browsers não deixam tocar antes).
const TAU = Math.PI * 2, clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// ------------------------------------------------------------------ o que soa e quando (puro)
// as fases da passada em que um pé toca no chão (ver runPose em pose.js: o apoio começa a ~1,92 rad)
export const STRIKES = [1.92, 1.92 + Math.PI];
// a remada: o ataque (a pá entra na água) e o fim da passagem (a pá sai)
export const ROW_MARKS = [0, 0.35 * TAU];

// as marcas de fase (radianos) passadas entre `prev` e `cur` (fases acumuladas, a crescer): índices, por ordem
export function crossings(prev, cur, marks) {
  if (!(cur > prev) || cur - prev > TAU) return [];             // parado, a recuar ou um salto: nada
  const out = [];
  for (let k = Math.floor(prev / TAU) * TAU; k <= cur; k += TAU) {
    const hit = [];
    marks.forEach((m, i) => { const a = k + m; if (a > prev && a <= cur) hit.push([a, i]); });
    hit.sort((p, q) => p[0] - q[0]).forEach(h => out.push(h[1]));
  }
  return out;
}

// o tipo de sinal de uma mensagem do jogo (null: sem som)
const CUES = [
  ["recorde", /🏆|🥇/],
  ["contagem", /^🏁 \d+…/],
  ["partida", /^(🏁 Partida|🚨 Arrancou)/],
  ["segmento", /^🏁 Segmento/],
  ["falhou", /^🏁 Saíste|não conta$/],
  ["meta", /^🏁 (Chegaste|.+: \d)/],
  ["sucesso", /^(Entregue|📝 Entregue|🚨 Apanhado|Chegaste|🛺 .+ agradece|👥 Chegaste)/],
  ["recolha", /^(Recolheste|Aceite|🛺 .+ (a bordo|pronto)|📝 .+ feito)/],
  ["volta", /^(Volta \d|🔔)/],
  ["curva", /^Na próxima/],
  ["telemovel", /^(📱|👋)/],
  ["alerta", /^(⚠|🚨|Fora da rota|Perdeste|Ficaste para trás|👥 Saíste)/],
  ["mudanca", /^Mudança/],
  ["grupo", /^(👥|⚡|De volta ao grupo)/],
];
export function pickCue(text) {
  for (const [k, re] of CUES) if (re.test(text || "")) return k;
  return null;
}

// o som de um carro a d metros (0..1): perto é alto, a 30 m já quase não se ouve
export const attenuate = d => 1 / (1 + (Math.max(0, d) / 7) ** 2);
// os estalidos da roda livre por segundo (24 linguetas por volta da roda)
export const freewheelHz = v => Math.max(0, v) / (TAU * 0.34) * 24;
// os sinos: quantas badaladas entre dois instantes (minutos do dia): as horas à hora certa, uma à meia hora
export function bellsDue(prevMin, nowMin) {
  if (!(nowMin > prevMin) || nowMin - prevMin > 5) return 0;
  for (let m = Math.floor(prevMin) + 1; m <= Math.floor(nowMin); m++) {
    if (m % 60 === 0) return (Math.floor(m / 60) % 12) || 12;
    if (m % 60 === 30) return 1;
  }
  return 0;
}
// o chão debaixo das rodas (ou dos pés): o tipo de rua, ou a pista do recinto
export function surfaceOf(hw, venue = null, sport = "bike") {
  if (venue) return venue.indoor ? "madeira" : sport === "run" ? "tartan" : "asfalto";
  if (sport === "row") return "agua";
  if (hw === "pedestrian" || hw === "living_street" || hw === "steps") return "calcada";
  if (hw === "serra" || hw === "track" || hw === "path") return "terra";
  return "asfalto";
}

// os níveis de cada camada contínua (0..1, mais as frequências), a partir do estado do jogo:
// st = {sport, v (m/s), cad, moving, surface, water, green (frações à volta), night, rain, cars (nº perto), indoor}
export function mixLevels(st) {
  const z = {wind: 0, windHz: 300, city: 0, water: 0, rain: 0, tyre: 0, tyreHz: 900, rough: 0, roughHz: 0,
             chain: 0, freewheel: 0, fwHz: 0, hull: 0, birds: 0, gulls: 0, crickets: 0};
  if (!st) return z;
  const v = Math.max(0, st.v || 0), out = !st.indoor, night = clamp(st.night || 0, 0, 1), rain = out ? clamp(st.rain || 0, 0, 1) : 0;
  const water = out ? clamp(st.sport === "row" ? Math.max(0.7, st.water || 0) : st.water || 0, 0, 1) : 0;
  const green = out ? clamp(st.green || 0, 0, 1) : 0;
  z.wind = clamp((v / 13) ** 2, 0, 1) * (st.sport === "row" ? 0.6 : 1);
  z.windHz = 260 + v * 40;
  z.city = out ? clamp((1 - water * 0.75 - green * 0.45) * (0.4 + 0.6 * Math.min(1, (st.cars || 0) / 8)), 0, 1) * (1 - night * 0.45) : 0;
  z.water = water * (st.sport === "row" ? 0.8 : 0.6);
  z.rain = rain;
  if (st.sport === "bike") {
    const s = st.surface;
    z.tyre = clamp(v / 11, 0, 1) * (s === "calcada" ? 0.7 : s === "terra" ? 0.8 : s === "madeira" ? 0.9 : 1);
    z.tyreHz = s === "terra" ? 520 : s === "madeira" ? 620 : 950 + v * 35;
    z.rough = s === "calcada" ? clamp(v / 8, 0, 1) : s === "terra" ? clamp(v / 10, 0, 0.7) : 0;
    z.roughHz = s === "calcada" ? 6 + v * 4.5 : 11 + v * 3;      // a trepidação: pedras de 10–12 cm
    const pedal = !!st.moving;                                   // sem sensor de cadência: um ritmo normal
    z.chain = pedal ? clamp((st.cad || 85) / 90, 0.3, 1.2) * clamp(v / 8, 0.25, 1) : 0;
    z.freewheel = !pedal && v > 0.8 ? clamp(v / 9, 0.35, 1) : 0;
    z.fwHz = freewheelHz(v);
  }
  if (st.sport === "row") z.hull = clamp(v / 4.5, 0, 1);
  z.birds = out && night < 0.5 ? green * 7 * (1 - rain * 0.8) : 0;           // chamadas por minuto
  z.gulls = out && night < 0.6 ? Math.min(1, water * 1.6) * 2.5 * (1 - rain * 0.6) : 0;
  z.crickets = out && night > 0.5 && green > 0.12 ? clamp(green * 1.5, 0, 1) * (1 - rain) : 0;
  return z;
}

// ------------------------------------------------------------------ o motor (Web Audio)
export const VOLUMES = {geral: 70, ambiente: 70, atleta: 80, transito: 60, avisos: 70};
const NVOICES = 4;

export class Sound {
  constructor() {
    this.ctx = null; this.vol = {...VOLUMES}; this.ph = null; this.voices = []; this.cars = new Map();
    this.nextBird = 4; this.nextGull = 6; this.gust = 1; this.gustT = 0; this.bellMin = null; this.hidden = false;
  }
  get running() { return !!this.ctx && (this.ctx.state === "running" || this.offline); }
  // depois de um clique ou de uma tecla (ou com um contexto dado, nos testes)
  enable(ctx = null) {
    if (this.ctx) { if (this.ctx.state === "suspended" && !this.hidden) this.ctx.resume().catch(() => {}); return; }
    const C = typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext);
    if (!ctx && !C) return;
    try { this.ctx = ctx || new C({latencyHint: "interactive"}); } catch (e) { return; }
    this.offline = !!ctx && typeof OfflineAudioContext !== "undefined" && ctx instanceof OfflineAudioContext;   // testes
    this._build(); this.setVolumes(this.vol);
  }
  // o separador escondido: para de tocar (e de gastar)
  suspend(hidden) {
    this.hidden = hidden;
    if (!this.ctx || !this.ctx.suspend) return;
    (hidden ? this.ctx.suspend() : this.ctx.resume()).catch(() => {});
  }
  // os volumes das opções (0–100); a curva é quadrática, como o ouvido
  setVolumes(o) {
    for (const k of Object.keys(VOLUMES)) if (o && o[k] != null) this.vol[k] = clamp(+o[k], 0, 100);
    if (!this.ctx) return;
    const t = this.ctx.currentTime, g = k => (this.vol[k] / 100) ** 2;
    this.master.gain.setTargetAtTime(g("geral") * 0.9, t, 0.05);
    for (const k of ["ambiente", "atleta", "transito", "avisos"]) this.bus[k].gain.setTargetAtTime(g(k), t, 0.05);
  }

  _build() {
    const c = this.ctx, mk = (g = 0) => { const n = c.createGain(); n.gain.value = g; return n; };
    this.comp = c.createDynamicsCompressor();
    this.comp.threshold.value = -14; this.comp.knee.value = 10; this.comp.ratio.value = 4;
    this.comp.attack.value = 0.005; this.comp.release.value = 0.2;
    this.comp.connect(c.destination);
    this.master = mk(0.6); this.master.connect(this.comp);
    this.bus = {};
    for (const k of ["ambiente", "atleta", "transito", "avisos"]) { this.bus[k] = mk(1); this.bus[k].connect(this.master); }
    // ruído branco, rosa e castanho (2,5 s, em ciclo)
    const N = Math.floor(c.sampleRate * 2.5), buf = () => c.createBuffer(1, N, c.sampleRate);
    this.white = buf(); this.pink = buf(); this.brown = buf();
    const w = this.white.getChannelData(0), p = this.pink.getChannelData(0), b = this.brown.getChannelData(0);
    let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0, br = 0;
    for (let i = 0; i < N; i++) {
      const x = Math.random() * 2 - 1; w[i] = x;
      b0 = 0.99886 * b0 + x * 0.0555179; b1 = 0.99332 * b1 + x * 0.0750759; b2 = 0.969 * b2 + x * 0.153852;
      b3 = 0.8665 * b3 + x * 0.3104856; b4 = 0.55 * b4 + x * 0.5329522; b5 = -0.7616 * b5 - x * 0.016898;
      p[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + x * 0.5362) * 0.11; b6 = x * 0.115926;
      br = (br + 0.02 * x) / 1.02; b[i] = br * 3.5;
    }
    // os fins do ciclo sem estalido: cruzamento suave do fim com o princípio
    for (const a of [w, p, b]) { const F = 2048; for (let i = 0; i < F; i++) { const k = i / F; a[N - F + i] = a[N - F + i] * (1 - k) + a[i] * k; } }
    const loop = (src, filters, bus) => {
      const s = c.createBufferSource(); s.buffer = src; s.loop = true;
      const fs = filters.map(([type, f, q]) => { const n = c.createBiquadFilter(); n.type = type; n.frequency.value = f; n.Q.value = q ?? 0.7; return n; });
      const g = mk(0); let last = s;
      for (const n of fs) { last.connect(n); last = n; }
      last.connect(g); g.connect(bus); s.start(0, Math.random() * 2.4);
      return {s, f: fs, g};
    };
    const A = this.bus.ambiente, T = this.bus.atleta;
    this.L = {
      wind: loop(this.pink, [["bandpass", 300, 0.5], ["lowpass", 1800]], T),
      city: loop(this.brown, [["lowpass", 320], ["highpass", 45]], A),
      water: loop(this.pink, [["bandpass", 520, 0.5]], A),
      rain: loop(this.white, [["highpass", 1800], ["lowpass", 9000]], A),
      tyre: loop(this.pink, [["bandpass", 950, 0.8]], T),
      chain: loop(this.white, [["bandpass", 3300, 2.2]], T),
      hull: loop(this.pink, [["bandpass", 1300, 0.7]], T),
      slide: loop(this.brown, [["bandpass", 230, 1.2]], T),
    };
    // a trepidação na calçada: ruído grave modulado por uma onda à frequência das pedras
    const rough = loop(this.brown, [["lowpass", 650], ["highpass", 60]], T), vca = mk(0.5);
    rough.f[1].disconnect(); rough.f[1].connect(vca); vca.connect(rough.g);
    const lfo = c.createOscillator(); lfo.type = "sawtooth"; lfo.frequency.value = 20;
    const depth = mk(0.5); lfo.connect(depth); depth.connect(vca.gain); lfo.start();
    this.L.rough = {...rough, lfo};
    // a roda livre: um trem de impulsos (onda quadrada) por um passa-altos = estalidos
    const fw = c.createOscillator(); fw.type = "square"; fw.frequency.value = 40;
    const fwf = c.createBiquadFilter(); fwf.type = "highpass"; fwf.frequency.value = 3800; fwf.Q.value = 1.5;
    const fwg = mk(0); fw.connect(fwf); fwf.connect(fwg); fwg.connect(T); fw.start();
    this.L.freewheel = {s: fw, f: [fwf], g: fwg};
    // os grilos à noite: um tom agudo cortado em grupos de cri-cri
    const cr = c.createOscillator(); cr.frequency.value = 4650;
    const crv = mk(0), crl = c.createOscillator(); crl.type = "square"; crl.frequency.value = 22;
    const crd = mk(0.5); crl.connect(crd); crd.connect(crv.gain);
    const crg = mk(0); cr.connect(crv); crv.connect(crg); crg.connect(A); cr.start(); crl.start();
    this.L.crickets = {s: cr, g: crg, vca: crv};
    // as vozes dos carros (os 4 mais perto): motor (dente de serra, grave) e pneus (ruído), com posição
    for (let i = 0; i < NVOICES; i++) {
      const eng = c.createOscillator(); eng.type = "sawtooth"; eng.frequency.value = 32;
      const ef = c.createBiquadFilter(); ef.type = "lowpass"; ef.frequency.value = 420; ef.Q.value = 1.2;
      const eg = mk(0); eng.connect(ef); ef.connect(eg);
      const ty = loop(this.pink, [["bandpass", 700, 0.7]], A);    // liga-se ao panner a seguir
      ty.g.disconnect();
      const pan = c.createStereoPanner ? c.createStereoPanner() : mk(1);
      eg.connect(pan); ty.g.connect(pan); pan.connect(this.bus.transito); eng.start();
      this.voices.push({eng, ef, eg, ty, pan, id: null});
    }
  }

  _set(param, v, tc = 0.08) { if (Number.isFinite(v)) param.setTargetAtTime(v, this.ctx.currentTime, tc); }

  // a cada fotograma: st = null (sem volta: silêncio) ou o estado do atleta e do sítio
  update(dt, st) {
    if (!this.running) return;
    const c = this.ctx, now = c.currentTime, M = mixLevels(st), L = this.L;
    this.gustT -= dt;
    if (this.gustT <= 0) { this.gustT = 0.6 + Math.random() * 1.4; this.gust = 0.7 + Math.random() * 0.6; }
    this._set(L.wind.g.gain, M.wind * 0.32 * this.gust, 0.4);
    this._set(L.wind.f[0].frequency, M.windHz * (0.85 + this.gust * 0.15), 0.4);
    this._set(L.city.g.gain, M.city * 0.22, 0.6);
    this._set(L.water.g.gain, M.water * 0.16 * (0.75 + 0.25 * Math.sin(now * 0.9) * Math.sin(now * 0.37)), 0.3);
    this._set(L.rain.g.gain, M.rain * 0.12, 0.8);
    this._set(L.tyre.g.gain, M.tyre * 0.09);
    this._set(L.tyre.f[0].frequency, M.tyreHz, 0.2);
    this._set(L.rough.g.gain, M.rough * 0.3);
    this._set(L.rough.lfo.frequency, Math.max(1, M.roughHz), 0.1);
    // a corrente: um zumbido que pulsa com cada pedalada (duas por volta)
    const pulse = st && this.ph != null ? 0.75 + 0.25 * Math.abs(Math.sin(st.ph || 0)) : 1;
    this._set(L.chain.g.gain, M.chain * 0.035 * pulse, 0.03);
    this._set(L.freewheel.g.gain, M.freewheel * 0.05);
    this._set(L.freewheel.s.frequency, Math.max(1, M.fwHz / 2), 0.05);
    this._set(L.hull.g.gain, M.hull * 0.1, 0.2);
    this._set(L.crickets.g.gain, M.crickets * 0.025 * (Math.sin(now * 0.7) > -0.2 ? 1 : 0), 0.05);
    // o banco a deslizar no regresso da remada
    let slide = 0;
    if (st?.sport === "row" && st.moving) { const f = ((st.ph / TAU) % 1 + 1) % 1; slide = f > 0.4 && f < 0.95 ? Math.sin((f - 0.4) / 0.55 * Math.PI) : 0; }
    this._set(L.slide.g.gain, slide * 0.12, 0.05);
    // os acontecimentos: passos, remadas
    if (st && st.moving && this.ph != null && this.sport === st.sport) {
      if (st.sport === "run") for (const i of crossings(this.ph, st.ph, STRIKES)) this._step(st, i);
      if (st.sport === "row") for (const i of crossings(this.ph, st.ph, ROW_MARKS)) i === 0 ? this._catch(st) : this._release(st);
    }
    this.ph = st ? st.ph : null; this.sport = st?.sport;
    // pássaros e gaivotas, de vez em quando
    this.nextBird -= dt; this.nextGull -= dt;
    if (this.nextBird <= 0) { if (M.birds > 0 && Math.random() < 0.9) this._bird(); this.nextBird = M.birds > 0 ? -Math.log(1 - Math.random()) * 60 / M.birds + 0.5 : 5; }
    if (this.nextGull <= 0) { if (M.gulls > 0) this._gull(); this.nextGull = M.gulls > 0 ? -Math.log(1 - Math.random()) * 60 / M.gulls + 2 : 8; }
    // os sinos pelo relógio
    if (st && !st.indoor) {
      const d = new Date(), m = d.getHours() * 60 + d.getMinutes() + d.getSeconds() / 60;
      const n = this.bellMin == null ? 0 : bellsDue(this.bellMin, m);
      this.bellMin = m;
      if (n) this._bells(n, st.night);
    }
    this._traffic(st);
  }

  // os carros: cada carro fica com a sua voz enquanto estiver entre os 4 mais perto
  _traffic(st) {
    const list = (st?.carList || []).filter(k => k.d < 60).sort((a, b) => a.d - b.d).slice(0, NVOICES), ids = new Set(list.map(k => k.id));
    for (const vc of this.voices) if (vc.id != null && !ids.has(vc.id)) vc.id = null;
    for (const k of list) {
      let vc = this.voices.find(x => x.id === k.id);
      if (!vc) { vc = this.voices.find(x => x.id == null); if (!vc) continue; vc.id = k.id; }
      vc.k = k;
    }
    for (const vc of this.voices) {
      if (vc.id == null) { this._set(vc.eg.gain, 0, 0.15); this._set(vc.ty.g.gain, 0, 0.15); continue; }
      const k = vc.k, a = attenuate(k.d), dop = 343 / (343 + clamp(k.vr || 0, -40, 40));
      const sp = Math.max(0, k.v || 0);
      if (k.kind === "tram") {                                     // o elétrico: zumbido do motor e o rolar nos carris
        this._set(vc.eng.frequency, (46 + sp * 5) * dop, 0.12);
        this._set(vc.ef.frequency, 260 + sp * 30, 0.2);
        this._set(vc.eg.gain, a * 0.09 * Math.min(1, 0.3 + sp / 5), 0.1);
        this._set(vc.ty.g.gain, a * 0.4 * Math.min(1, sp / 6), 0.1);
        this._set(vc.ty.f[0].frequency, (360 + sp * 22) * dop, 0.12);
      } else if (k.kind === "ferry") {                             // o cacilheiro: o motor grave e a água a bater
        this._set(vc.eng.frequency, 36 * dop, 0.3);
        this._set(vc.ef.frequency, 220, 0.3);
        this._set(vc.eg.gain, a * 0.22, 0.3);
        this._set(vc.ty.g.gain, a * 0.18 * Math.min(1, sp / 3), 0.3);
        this._set(vc.ty.f[0].frequency, 480, 0.3);
      } else {
        this._set(vc.eng.frequency, (30 + sp * 2.1) * dop, 0.12);
        this._set(vc.ef.frequency, 300 + sp * 22, 0.2);
        this._set(vc.eg.gain, a * 0.16 * (0.45 + 0.55 * Math.min(1, sp / 12)), 0.1);
        this._set(vc.ty.g.gain, a * 0.3 * Math.min(1, sp / 9), 0.1);
        this._set(vc.ty.f[0].frequency, (600 + sp * 25) * dop, 0.12);
      }
      if (vc.pan.pan) this._set(vc.pan.pan, clamp(k.pan || 0, -1, 1) * 0.85, 0.08);
    }
  }

  // ---------------------------------------------------------------- sons curtos
  // o sino do elétrico (dlim-dlim) ou o apito do cacilheiro, vindos de (e.x, e.y); `me` = {x, y, h} de quem ouve
  vehicle(e, me) {
    if (!this.running || !me) return;
    const dx = e.x - me.x, dy = e.y - me.y, d = Math.hypot(dx, dy), T = this.bus.transito, t = this.ctx.currentTime + 0.02;
    const pan = clamp(-Math.sin(Math.atan2(dy, dx) - (me.h || 0) * Math.PI / 180), -1, 1) * 0.8;
    if (e.kind === "sino") {
      const g = attenuate(d * 0.5) * 0.3;
      if (g < 0.004) return;
      for (const k of [0, 0.3]) {
        this._tone(t + k, 1320, 1.1, g, T, "sine", null, 0.002, pan);
        this._tone(t + k, 1320 * 2.76, 0.45, g * 0.35, T, "sine", null, 0.002, pan);
        this._tone(t + k, 1320 * 5.4, 0.2, g * 0.15, T, "sine", null, 0.002, pan);
      }
    } else {
      const g = attenuate(d / 45) * 0.32;
      if (g < 0.004) return;
      this._horn(t, 1.6, g, pan);
    }
  }
  _horn(t, dur, gain, pan) {
    const c = this.ctx, lp = c.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 900;
    const g = c.createGain(); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain, t + 0.15);
    g.gain.setValueAtTime(gain, t + dur - 0.4); g.gain.linearRampToValueAtTime(0, t + dur);
    lp.connect(g);
    if (c.createStereoPanner) { const p = c.createStereoPanner(); p.pan.value = pan; g.connect(p); p.connect(this.bus.transito); } else g.connect(this.bus.transito);
    for (const f of [146.8, 185]) { const o = c.createOscillator(); o.type = "sawtooth"; o.frequency.value = f; o.connect(lp); o.start(t); o.stop(t + dur + 0.05); }
  }
  _burst(t, dur, filters, gain, bus, attack = 0.003, src = this.white, pan = 0) {
    const c = this.ctx, s = c.createBufferSource(); s.buffer = src;
    let last = s;
    for (const [type, f, q] of filters) { const n = c.createBiquadFilter(); n.type = type; n.frequency.value = f; n.Q.value = q ?? 0.7; last.connect(n); last = n; }
    const g = c.createGain(); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain, t + attack);
    g.gain.exponentialRampToValueAtTime(0.0005, t + dur);
    last.connect(g);
    if (pan && c.createStereoPanner) { const p = c.createStereoPanner(); p.pan.value = pan; g.connect(p); p.connect(bus); } else g.connect(bus);
    s.start(t, Math.random() * 2); s.stop(t + dur + 0.05);
  }
  _tone(t, f, dur, gain, bus, type = "sine", f2 = null, attack = 0.005, pan = 0) {
    const c = this.ctx, o = c.createOscillator(); o.type = type; o.frequency.setValueAtTime(f, t);
    if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + dur * 0.8);
    const g = c.createGain(); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain, t + attack);
    g.gain.exponentialRampToValueAtTime(0.0005, t + dur);
    o.connect(g);
    if (pan && c.createStereoPanner) { const p = c.createStereoPanner(); p.pan.value = pan; g.connect(p); p.connect(bus); } else g.connect(bus);
    o.start(t); o.stop(t + dur + 0.05);
  }
  // um passo: um toque seco (mais agudo na calçada, abafado na terra e na pista) e um baque grave
  _step(st, i) {
    const t = this.ctx.currentTime + 0.01, v = st.v || 0, g = clamp(0.25 + v / 6, 0.25, 1) * (0.85 + Math.random() * 0.3), T = this.bus.atleta;
    const pan = i ? 0.12 : -0.12, s = st.surface;
    const F = {calcada: [["bandpass", 2600 + Math.random() * 500, 1.3]], asfalto: [["bandpass", 1500, 0.9]],
               terra: [["lowpass", 950]], tartan: [["lowpass", 1300]], madeira: [["bandpass", 900, 1.2]]}[s] || [["bandpass", 1500, 0.9]];
    const dur = s === "terra" ? 0.09 : s === "calcada" ? 0.045 : 0.06;
    this._burst(t, dur, F, 0.22 * g, T, 0.002, this.white, pan);
    if (s === "terra") this._burst(t + 0.018, 0.07, [["lowpass", 700]], 0.12 * g, T, 0.002, this.white, pan);
    this._tone(t, 95, 0.07, 0.18 * g, T, "sine", 55, 0.003, pan);
  }
  // a pá a entrar na água (o ataque) e o toque do remo na forqueta
  _catch(st) {
    const t = this.ctx.currentTime + 0.01, g = clamp(0.4 + (st.v || 0) / 6, 0.4, 1), T = this.bus.atleta;
    for (const pan of [-0.6, 0.6]) this._burst(t, 0.3, [["bandpass", 1050, 0.8]], 0.38 * g, T, 0.01, this.pink, pan);
    this._tone(t, 170, 0.06, 0.16, T, "triangle", 120);
    this._burst(t, 0.02, [["bandpass", 2200, 2]], 0.08, T);
  }
  _release(st) {
    const t = this.ctx.currentTime + 0.01, T = this.bus.atleta;
    for (const pan of [-0.6, 0.6]) this._burst(t, 0.14, [["bandpass", 1900, 1.1]], 0.16, T, 0.005, this.pink, pan);
    this._tone(t + 0.03, 210, 0.05, 0.07, T, "triangle", 150);
  }
  // a mudança de bicicleta: o clique do manípulo e a corrente a saltar de carreto
  shift() {
    if (!this.running) return;
    const t = this.ctx.currentTime + 0.01, T = this.bus.atleta;
    this._burst(t, 0.012, [["highpass", 3000]], 0.18, T, 0.001);
    this._burst(t + 0.07, 0.05, [["bandpass", 1500, 1.5]], 0.16, T, 0.002);
    this._burst(t + 0.085, 0.015, [["highpass", 2500]], 0.1, T, 0.001);
  }
  _bird() {
    const c = this.ctx, A = this.bus.ambiente, n = 3 + Math.floor(Math.random() * 5), pan = Math.random() * 1.6 - 0.8;
    let t = c.currentTime + 0.02;
    const f0 = 2800 + Math.random() * 2200, g = 0.02 + Math.random() * 0.03, up = Math.random() < 0.5;
    for (let i = 0; i < n; i++) {
      const f = f0 * (0.9 + Math.random() * 0.25), d = 0.04 + Math.random() * 0.06;
      this._tone(t, up ? f * 0.8 : f * 1.2, d, g, A, "sine", up ? f * 1.25 : f * 0.75, 0.004, pan);
      t += d + 0.05 + Math.random() * 0.08;
    }
  }
  // a gaivota: um grito que sobe e desce, com voz anasalada (filtro estreito), duas a quatro vezes
  _gull() {
    const c = this.ctx, A = this.bus.ambiente, n = 2 + Math.floor(Math.random() * 3), pan = Math.random() * 1.6 - 0.8;
    const base = 820 + Math.random() * 260, g = 0.025 + Math.random() * 0.035;
    let t = c.currentTime + 0.05;
    for (let i = 0; i < n; i++) {
      const o = c.createOscillator(); o.type = "sawtooth";
      const d = i === 0 ? 0.42 : 0.24 + Math.random() * 0.1;
      o.frequency.setValueAtTime(base * 0.8, t); o.frequency.exponentialRampToValueAtTime(base * 1.55, t + d * 0.25);
      o.frequency.exponentialRampToValueAtTime(base * 0.95, t + d);
      const vib = c.createOscillator(), vd = c.createGain(); vib.frequency.value = 32; vd.gain.value = base * 0.03;
      vib.connect(vd); vd.connect(o.frequency);
      const f = c.createBiquadFilter(); f.type = "bandpass"; f.frequency.value = base * 1.9; f.Q.value = 5;
      const g2 = c.createGain(); g2.gain.setValueAtTime(0, t); g2.gain.linearRampToValueAtTime(g, t + 0.04);
      g2.gain.setValueAtTime(g, t + d * 0.6); g2.gain.exponentialRampToValueAtTime(0.0005, t + d);
      const p = c.createStereoPanner ? c.createStereoPanner() : c.createGain(); if (p.pan) p.pan.value = pan;
      o.connect(f); f.connect(g2); g2.connect(p); p.connect(A);
      o.start(t); vib.start(t); o.stop(t + d + 0.05); vib.stop(t + d + 0.05);
      t += d + 0.08 + Math.random() * 0.12;
    }
  }
  // um sino de igreja: parciais inarmónicos que se apagam devagar, abafados pela distância
  _bell(t, f, gain, bus, far = true) {
    const c = this.ctx, lp = c.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = far ? 2200 : 6000;
    lp.connect(bus);
    const P = [[0.5, 0.45, 5], [1, 1, 3.6], [1.19, 0.55, 2.8], [1.5, 0.4, 2.2], [2, 0.45, 1.8], [2.52, 0.22, 1.3], [2.99, 0.18, 1.1], [4.16, 0.1, 0.7]];
    for (const [r, a, d] of P) {
      const o = c.createOscillator(); o.frequency.value = f * r * (1 + (Math.random() - 0.5) * 0.002);
      const g = c.createGain(); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain * a, t + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0003, t + d * (far ? 1.2 : 1));
      o.connect(g); g.connect(lp); o.start(t); o.stop(t + d * 1.3);
    }
  }
  _bells(n, night = 0) {
    const t0 = this.ctx.currentTime + 0.3, f = 330 + Math.random() * 60;
    for (let i = 0; i < n; i++) this._bell(t0 + i * 2.4, f, 0.07 * (night > 0.5 ? 0.7 : 1), this.bus.ambiente);
  }
  // os avisos: sinais curtos, diferentes para cada tipo de mensagem
  cue(kind) {
    if (!this.running || !kind) return;
    if (kind === "mudanca") { this.shift(); return; }
    const t = this.ctx.currentTime + 0.02, B = this.bus.avisos;
    const seq = (notes, type = "triangle", g = 0.12, d = 0.18, gap = 0.11) => notes.forEach((f, i) => this._tone(t + i * gap, f, d, g, B, type));
    switch (kind) {
      case "curva": seq([880, 1175], "sine", 0.09, 0.16, 0.1); break;
      case "telemovel": seq([1318, 1568, 1318], "sine", 0.08, 0.09, 0.08); break;
      case "recolha": seq([659, 988], "triangle", 0.11, 0.2, 0.1); break;
      case "sucesso": seq([523, 659, 784, 1046], "triangle", 0.11, 0.3, 0.09); break;
      case "recorde": seq([392, 523, 659, 784], "sawtooth", 0.05, 0.2, 0.12);
        for (const f of [523, 659, 784]) this._tone(t + 0.5, f, 1.1, 0.05, B, "triangle"); break;
      case "segmento": seq([523, 784], "triangle", 0.11, 0.22, 0.12); break;
      case "meta": this._bell(t, 784, 0.12, B, false); this._bell(t + 0.18, 1046, 0.1, B, false); break;
      case "volta": this._bell(t, 988, 0.12, B, false); break;
      case "falhou": seq([440, 330], "triangle", 0.1, 0.25, 0.16); break;
      case "contagem": this._tone(t, 660, 0.16, 0.13, B, "square"); break;
      case "partida": this._tone(t, 990, 0.6, 0.13, B, "square"); break;
      case "alerta": seq([740, 554, 740], "square", 0.06, 0.12, 0.13); break;
      case "grupo": seq([659, 988], "sine", 0.08, 0.25, 0.08); break;
    }
  }
}
