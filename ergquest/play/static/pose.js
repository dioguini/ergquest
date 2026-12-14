// As poses dos atletas (sem three.js; testa-se em Node): onde fica cada osso do corpo em cada instante.
//
// Tudo no plano do corpo: x para a frente, y para cima, z para o lado. Cada osso é [x, y, z, rz]: a
// articulação onde começa e a rotação à volta de z. Os membros "pendem" (a peça vai de 0 a −y), o tronco
// sobe (+y), o pé e a cabeça olham para +x.
//   - Bicicleta: os pés vão nos pedais (cinemática inversa de dois ossos: o joelho dobra para a frente),
//     as mãos nos punhos do guiador, o tronco inclinado.
//   - Corrida: a coxa balança, o joelho dobra muito no balanço e pouco no apoio, os braços fletidos ao
//     contrário das pernas; a anca fica à altura do pé de apoio (daí o sobe-e-desce).
//   - Remo: banco deslizante, pernas, tronco e braços pela ordem da remada; as mãos nos punhos dos remos.

export const BONES = ["pelvis", "torso", "head", "thighL", "shinL", "footL", "thighR", "shinR", "footR",
  "uarmL", "farmL", "handL", "uarmR", "farmR", "handR"];
export const B = Object.fromEntries(BONES.map((n, i) => [n, i]));
// medidas de uma pessoa de ~1,75 m (metros)
export const BODY = {thigh: 0.44, shin: 0.43, ankle: 0.07, foot: 0.2, torso: 0.52, uarm: 0.29, farm: 0.27,
  hipZ: 0.09, shZ: 0.2};
const PI = Math.PI, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (a, b, t) => { const x = clamp((t - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

// dois ossos de comprimentos a e b, da raiz (rx, ry) até ao alvo (tx, ty); bend +1 dobra para o lado
// anti-horário da linha raiz→alvo. Devolve a articulação do meio e o fim (o alvo, ou o mais perto possível)
export function ik2(rx, ry, tx, ty, a, b, bend) {
  const dx = tx - rx, dy = ty - ry, d0 = Math.hypot(dx, dy), d = clamp(d0, Math.abs(a - b) + 1e-4, a + b - 1e-4);
  const phi = Math.atan2(dy, dx), A = Math.acos(clamp((a * a + d * d - b * b) / (2 * a * d), -1, 1));
  const t = phi + bend * A, mx = rx + a * Math.cos(t), my = ry + a * Math.sin(t);
  return {mx, my, ex: rx + d * Math.cos(phi), ey: ry + d * Math.sin(phi), reach: d0 <= a + b};
}
const limb = (out, i, ax, ay, bx, by, z) => { out[i] = [ax, ay, z, Math.atan2(by - ay, bx - ax) + PI / 2]; };
const blank = () => BONES.map(() => [0, 0, 0, 0]);

// ------------------------------------------------------------------ bicicleta
export const BIKE = {bb: [0, 0.30], crank: 0.17, hip: [-0.21, 0.98], hands: [0.50, 0.93], handZ: 0.2, lean: 0.66, pedalZ: 0.1};
// ph: o ângulo dos pedais (radianos; o pedal direito vai à frente em 0 e desce)
export function bikePose(ph) {
  const o = blank(), [hx, hy] = BIKE.hip, L = BODY;
  o[B.pelvis] = [hx, hy, 0, 0];
  for (const [side, off] of [[1, 0], [-1, PI]]) {
    const a = -ph + off, px = BIKE.bb[0] + BIKE.crank * Math.cos(a), py = BIKE.bb[1] + BIKE.crank * Math.sin(a);
    const psi = -0.12 + 0.18 * Math.sin(a + 0.6);                    // o tornozelo acompanha a pedalada
    const ax = px - 0.12 * Math.cos(psi), ay = py - 0.12 * Math.sin(psi) + 0.06;
    const k = ik2(hx, hy, ax, ay, L.thigh, L.shin, 1);
    const [t, s, f] = side > 0 ? [B.thighR, B.shinR, B.footR] : [B.thighL, B.shinL, B.footL], z = -side * BIKE.pedalZ;
    limb(o, t, hx, hy, k.mx, k.my, z); limb(o, s, k.mx, k.my, k.ex, k.ey, z);
    o[f] = [k.ex, k.ey, z, psi];
  }
  const sx = hx + L.torso * Math.cos(BIKE.lean), sy = hy + L.torso * Math.sin(BIKE.lean);
  o[B.torso] = [hx, hy, 0, BIKE.lean - PI / 2];
  o[B.head] = [sx + 0.1, sy + 0.15, 0, 0.25];                       // a olhar em frente
  arms(o, sx, sy, BIKE.hands[0], BIKE.hands[1], BIKE.hands[0], BIKE.hands[1], BIKE.handZ, BIKE.handZ);
  return o;
}
function arms(o, sx, sy, lx, ly, rx, ry, lz, rz) {
  for (const [ua, fa, ha, tx, ty, z] of [[B.uarmL, B.farmL, B.handL, lx, ly, BODY.shZ], [B.uarmR, B.farmR, B.handR, rx, ry, -BODY.shZ]]) {
    const k = ik2(sx, sy, tx, ty, BODY.uarm, BODY.farm, -1);           // o cotovelo dobra para baixo e para trás
    const hz = z > 0 ? lz : -rz;
    limb(o, ua, sx, sy, k.mx, k.my, z); limb(o, fa, k.mx, k.my, k.ex, k.ey, (z + hz) / 2);
    o[ha] = [k.ex, k.ey, hz, Math.atan2(k.ey - k.my, k.ex - k.mx) + PI / 2];
  }
}

// ------------------------------------------------------------------ corrida (e caminhada)
// ph: a fase da passada (um ciclo = dois passos); v em m/s; walk: a andar; moving: falso = parado, de pé
export function runPose(ph, v, walk, wave = null, moving = true) {
  const o = blank(), L = BODY;
  if (!moving) { ph = 0; v = 0; walk = true; }
  const A = !moving ? 0 : walk ? 0.32 : clamp(0.38 + v * 0.05, 0.42, 0.78);   // o balanço da coxa
  const ks = !moving ? 0.04 : walk ? 0.08 : 0.3, kw = !moving ? 0 : walk ? 0.85 : clamp(1.1 + v * 0.1, 1.2, 2.1);
  const legs = [[1, ph], [-1, ph + PI]].map(([side, p]) => {
    const th = A * Math.sin(p) + 0.04, kn = ks + kw * Math.max(0, Math.cos(p - 0.35)) ** 2;
    return {side, p, th, kn, drop: Math.cos(th) * L.thigh + Math.cos(th - kn) * L.shin};
  });
  const hy = L.ankle + Math.max(...legs.map(l => l.drop)), hx = 0;   // a anca à altura do pé que apoia
  o[B.pelvis] = [hx, hy, 0, 0];
  for (const l of legs) {
    const kx = hx + Math.sin(l.th) * L.thigh, ky = hy - Math.cos(l.th) * L.thigh;
    const ax = kx + Math.sin(l.th - l.kn) * L.shin, ay = ky - Math.cos(l.th - l.kn) * L.shin;
    const [t, s, f] = l.side > 0 ? [B.thighL, B.shinL, B.footL] : [B.thighR, B.shinR, B.footR], z = l.side * L.hipZ;
    limb(o, t, hx, hy, kx, ky, z); limb(o, s, kx, ky, ax, ay, z);
    const lift = ay - L.ankle;                                        // no ar, a ponta do pé desce
    o[f] = [ax, ay, z, -clamp(lift * 3, 0, 0.6) + (walk ? 0 : 0.05 * Math.sin(l.p))];
  }
  const lean = !moving ? 0 : walk ? 0.04 : clamp(0.08 + v * 0.012, 0.08, 0.2), tw = PI / 2 - lean;
  const sx = hx + L.torso * Math.cos(tw), sy = hy + L.torso * Math.sin(tw);
  o[B.torso] = [hx, hy, 0, tw - PI / 2];
  o[B.head] = [sx + 0.03, sy + 0.17, 0, lean * 0.6];
  const flex = !moving ? 0.2 : walk ? 0.35 : 1.45;                    // os cotovelos
  for (const l of legs) {                                             // cada braço ao contrário da perna do mesmo lado
    const [ua, fa, ha] = l.side > 0 ? [B.uarmL, B.farmL, B.handL] : [B.uarmR, B.farmR, B.handR], z = l.side * L.shZ;
    let a = moving ? -(walk ? 0.9 : 0.85) * (l.th - 0.04) - lean : 0.08, f = flex;
    if (wave != null && l.side > 0) { a = 2.6 + 0.25 * Math.sin(wave); f = 0.5 + 0.3 * Math.sin(wave * 2); }   // acena
    const ex = sx + Math.sin(a) * L.uarm, ey = sy - Math.cos(a) * L.uarm;
    const wx = ex + Math.sin(a + f) * L.farm, wy = ey - Math.cos(a + f) * L.farm;
    limb(o, ua, sx, sy, ex, ey, z); limb(o, fa, ex, ey, wx, wy, z * 0.95);
    o[ha] = [wx, wy, z * 0.95, Math.atan2(wy - ey, wx - ex) + PI / 2];
  }
  return o;
}

// ------------------------------------------------------------------ sentado (os passageiros do riquexó)
export function seatPose() {
  const o = blank(), L = BODY, hx = 0, hy = 0;
  o[B.pelvis] = [hx, hy, 0, 0];
  for (const [side, t, s, ft] of [[1, B.thighL, B.shinL, B.footL], [-1, B.thighR, B.shinR, B.footR]]) {
    const z = side * (L.hipZ + 0.02), kx = hx + L.thigh * Math.cos(0.18), ky = hy + L.thigh * Math.sin(0.18), ax = kx + L.shin * Math.sin(0.18), ay = ky - L.shin * Math.cos(0.18);
    limb(o, t, hx, hy, kx, ky, z); limb(o, s, kx, ky, ax, ay, z); o[ft] = [ax, ay, z, 0];
  }
  const tw = PI / 2 + 0.12, sx = hx + L.torso * Math.cos(tw), sy = hy + L.torso * Math.sin(tw);
  o[B.torso] = [hx, hy, 0, tw - PI / 2];
  o[B.head] = [sx + 0.04, sy + 0.17, 0, 0];
  arms(o, sx, sy, 0.3, 0.1, 0.3, 0.1, 0.13, 0.13);                    // as mãos nos joelhos
  return o;
}

// ------------------------------------------------------------------ remo (barco individual de parelhos)
// O corpo olha para a popa: o plano do corpo tem x para a popa. No barco, x_barco = ROW.at − x_corpo e
// z_barco = −z_corpo (o corpo é um grupo rodado 180°).
export const ROW = {at: 0.3, seatY: 0.42, slide: 0.45, feet: [0.85, 0.40], pivot: [0.55, 0.5], spread: 0.8, inboard: 0.86,
  outboard: 2.04, sweep: 0.8, tiltIn: 0.28, tiltOut: 0.12};
// f: a fase da remada (0 = ataque, 0,35 = fim da passagem, 1 = ataque seguinte); sw: o varrimento (1 no ataque)
export function rowPose(f, sw) {
  const o = blank(), L = BODY; f = ((f % 1) + 1) % 1;
  let slide, lean, tilt;
  if (f < 0.35) {                                                     // passagem: pernas, depois costas, depois braços
    const t = f / 0.35;
    slide = 1 - smooth(0, 0.65, t); lean = 0.42 - 0.77 * smooth(0.25, 0.9, t); tilt = ROW.tiltIn;
  } else {                                                            // regresso: braços, costas, e o banco devagar
    const t = (f - 0.35) / 0.65;
    slide = smooth(0.35, 1, t); lean = -0.35 + 0.77 * smooth(0.05, 0.45, t);
    tilt = ROW.tiltIn - (ROW.tiltIn - ROW.tiltOut) * smooth(0, 0.1, t) * (1 - smooth(0.9, 1, t));   // pás fora de água
  }
  const hx = ROW.slide * slide, hy = ROW.seatY;
  o[B.pelvis] = [hx, hy, 0, 0];
  for (const [side, t, s, ft] of [[1, B.thighL, B.shinL, B.footL], [-1, B.thighR, B.shinR, B.footR]]) {
    const z = side * L.hipZ, k = ik2(hx, hy, ROW.feet[0], ROW.feet[1], L.thigh, L.shin, 1);   // os joelhos sobem
    limb(o, t, hx, hy, k.mx, k.my, z); limb(o, s, k.mx, k.my, k.ex, k.ey, z);
    o[ft] = [k.ex, k.ey, z, 0.75];                                    // no finca-pés, inclinado
  }
  const tw = PI / 2 - lean, sx = hx + L.torso * Math.cos(tw), sy = hy + L.torso * Math.sin(tw);
  o[B.torso] = [hx, hy, 0, tw - PI / 2];
  o[B.head] = [sx + 0.03, sy + 0.17, 0, -lean * 0.3];
  const oars = [1, -1].map(side => oar(side, sw, tilt));
  // o remo de bombordo (z_barco > 0) fica na mão do lado +z do corpo... depois de rodar 180°, a mão −z
  const hL = oars[1].handle, hR = oars[0].handle;
  arms(o, sx, sy, ROW.at - hL[0], hL[1], ROW.at - hR[0], hR[1], -hL[2], hR[2]);
  return {bones: o, oars, slide};
}
// o remo de um lado (side: +1 bombordo, z > 0): rotações do grupo do remo e o punho, em coordenadas do barco
export function oar(side, sw, tilt) {
  const ry = side * sw * ROW.sweep, rx = side * tilt;
  const px = ROW.at - ROW.pivot[0], py = ROW.pivot[1], pz = side * ROW.spread;
  // o punho: (0, 0, −side·inboard) no remo, inclinado à volta de x e depois rodado à volta de y
  const z0 = -side * ROW.inboard, y1 = -z0 * Math.sin(rx), z1 = z0 * Math.cos(rx);
  const x2 = z1 * Math.sin(ry), z2 = z1 * Math.cos(ry);
  return {ry, rx, pivot: [px, py, pz], handle: [px + x2, py + y1, pz + z2]};
}
