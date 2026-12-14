// Verifica as poses de static/pose.js: pés nos pedais, um pé no chão a correr, mãos nos punhos dos remos,
// membros com o comprimento certo. Uso: node tests/pose_check.mjs <caminho de pose.js>
import {readFileSync} from "node:fs";
const src = readFileSync(process.argv[2], "utf8");
const {bikePose, runPose, rowPose, seatPose, B, BODY, BIKE, ROW} = await import("data:text/javascript," + encodeURIComponent(src));
const end = (b, L) => [b[0] + Math.sin(b[3]) * L, b[1] - Math.cos(b[3]) * L];
const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const out = {pedal: 0, joints: 0, ground: 9, air: 0, oar: 0, nan: 0};
const chain = o => {                                  // cada osso começa onde acaba o anterior
  for (const s of ["L", "R"]) {
    out.joints = Math.max(out.joints, d(end(o[B["thigh" + s]], BODY.thigh), o[B["shin" + s]]), d(end(o[B["shin" + s]], BODY.shin), o[B["foot" + s]]),
      d(end(o[B["uarm" + s]], BODY.uarm), o[B["farm" + s]]), d(end(o[B["farm" + s]], BODY.farm), o[B["hand" + s]]));
  }
  for (const b of o) for (const v of b) if (!Number.isFinite(v)) out.nan++;
};
for (let i = 0; i < 64; i++) {
  const ph = i / 64 * Math.PI * 2, o = bikePose(ph);
  chain(o);
  for (const [s, off] of [["R", 0], ["L", Math.PI]]) {                // o pé (bola do pé) em cima do pedal
    const a = -ph + off, P = [BIKE.bb[0] + BIKE.crank * Math.cos(a), BIKE.bb[1] + BIKE.crank * Math.sin(a)], f = o[B["foot" + s]];
    const ball = [f[0] + 0.12 * Math.cos(f[3]), f[1] + 0.12 * Math.sin(f[3]) - 0.06];
    out.pedal = Math.max(out.pedal, d(ball, P));
  }
}
for (const v of [1.2, 3, 5.5]) for (let i = 0; i < 64; i++) {
  const o = runPose(i / 64 * Math.PI * 2, v, v < 2);
  chain(o);
  const low = Math.min(o[B.footL][1], o[B.footR][1]);
  out.ground = Math.min(out.ground, low); out.air = Math.max(out.air, low);
}
for (let i = 0; i < 64; i++) {
  const f = i / 64, sw = f < 0.35 ? Math.cos(Math.PI * f / 0.35) : -Math.cos(Math.PI * (f - 0.35) / 0.65), r = rowPose(f, sw);
  chain(r.bones);
  const hL = r.oars[1].handle, hR = r.oars[0].handle;
  out.oar = Math.max(out.oar, d([ROW.at - hL[0], hL[1]], r.bones[B.handL]), d([ROW.at - hR[0], hR[1]], r.bones[B.handR]));
}
chain(seatPose());
console.log(JSON.stringify(out));
