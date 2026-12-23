// A imagem final do Realista: a cena desenha-se com toda a gama de luz (HDR) e só depois se faz a "fotografia" —
// sombras de contacto (oclusão ambiente, a partir da profundidade), o brilho das luzes fortes, a curva de película,
// a cor e um pouco de vinheta e grão. Nas qualidades baixas usa-se só a curva de película, sem passagens a mais.
import * as THREE from "three";

// a curva de película (AgX): as luzes fortes perdem cor em vez de ficarem berrantes. Serve de CustomToneMapping do
// three.js (qualidades baixas) e vai também na passagem final, para a imagem ter a mesma cor em todas as qualidades.
const FILM = `
vec3 eqFilm(vec3 c) {
  const mat3 IN = mat3(0.856627153315983, 0.137318972929847, 0.11189821299995, 0.0951212405381588, 0.761241990602591, 0.0767994186031903, 0.0482516061458583, 0.101439036467562, 0.811302368396859);
  const mat3 OUT = mat3(1.1271005818144368, -0.1413297634984383, -0.14132976349843826, -0.11060664309660323, 1.157823702216272, -0.11060664309660294, -0.016493938717834573, -0.016493938717834257, 1.2519364065950405);
  c = IN * max(c, vec3(0.0));
  c = clamp((log2(max(c, vec3(1e-10))) + 12.47393) / 16.5, 0.0, 1.0);
  vec3 x2 = c * c, x4 = x2 * x2;
  c = 15.5 * x4 * x2 - 40.14 * x4 * c + 31.96 * x4 - 6.868 * x2 * c + 0.4298 * x2 + 0.1191 * c - 0.00232;
  c = pow(max(c, vec3(0.0)), vec3(1.22));                                   // um pouco mais de contraste e de cor
  float l = dot(c, vec3(0.2126, 0.7152, 0.0722)); c = max(mix(vec3(l), c, 1.18), vec3(0.0));
  return clamp(pow(max(OUT * c, vec3(0.0)), vec3(2.2)), 0.0, 1.0);
}`;
THREE.ShaderChunk.tonemapping_pars_fragment = THREE.ShaderChunk.tonemapping_pars_fragment.replace(
  /vec3 CustomToneMapping\(\s*vec3 color\s*\)\s*\{\s*return color;\s*\}/,
  FILM + "\nvec3 CustomToneMapping(vec3 color) { return eqFilm(color * toneMappingExposure); }");

// o sol quase de raspão numa superfície: cada quadradinho do mapa de sombras estica-se e fazia riscas; aí a luz direta apaga-se devagar
THREE.ShaderChunk.lights_fragment_begin = THREE.ShaderChunk.lights_fragment_begin.replace(
  /(directionalLightShadow = directionalLightShadows\[ i \];)/, "$1\n\t\tdirectLight.color *= smoothstep(0.02, 0.22, dot(nonPerturbedNormal, directLight.direction));");

const VERT = `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;
const DEPTH = `uniform sampler2D tDepth; uniform vec2 nf; uniform vec2 tanHalf;
float viewZ(vec2 uv) { float d = texture2D(tDepth, uv).x; return nf.x * nf.y / (nf.y - d * (nf.y - nf.x)); }
vec3 viewPos(vec2 uv) { float z = viewZ(uv); return vec3((uv * 2.0 - 1.0) * tanHalf * z, -z); }`;

// a oclusão: quanto do céu cada ponto deixa de ver por causa do que tem a menos de R metros
const AO_FRAG = `precision highp float; varying vec2 vUv; uniform vec2 px; uniform float projY;
${DEPTH}
float b2(vec2 p) { return mod(2.0 * p.x + 3.0 * p.y, 4.0); }
void main() {
  vec3 p = viewPos(vUv); float z = -p.z;
  if (z > 160.0) { gl_FragColor = vec4(1.0); return; }
  vec3 r = viewPos(vUv + vec2(px.x, 0.0)) - p, l = p - viewPos(vUv - vec2(px.x, 0.0));
  vec3 u = viewPos(vUv + vec2(0.0, px.y)) - p, d = p - viewPos(vUv - vec2(0.0, px.y));
  vec3 n = normalize(cross(abs(r.z) < abs(l.z) ? r : l, abs(u.z) < abs(d.z) ? u : d));
  vec2 c = floor(gl_FragCoord.xy); float phase = (4.0 * b2(mod(c, 2.0)) + b2(floor(mod(c, 4.0) / 2.0))) / 16.0;   // Bayer 4×4
  float sum = 0.0, sumS = 0.0;
  const float R = 2.4, RS = 0.45;
  float rad = min(R * projY / z, 0.22), radS = min(RS * projY / z, 0.1);
  for (int i = 0; i < SAMPLES; i++) {
    float t = (float(i) + phase + 0.5) / float(SAMPLES), a = (float(i) + phase) * 2.39996 + phase * 6.2832;
    vec2 dir = vec2(cos(a) * px.x / px.y, sin(a));
    vec3 v = viewPos(vUv + dir * rad * t * t) - p; float vv = dot(v, v), f = max(R * R - vv, 0.0);
    sum += f * f * f * max((dot(v, n) - 0.012 - z * 0.002) / (vv + 0.02), 0.0);
    v = viewPos(vUv + dir.yx * vec2(px.x / px.y, px.y / px.x) * radS * t) - p; vv = dot(v, v); f = max(RS * RS - vv, 0.0);
    sumS += f * f * f * max((dot(v, n) - 0.006 - z * 0.002) / (vv + 0.002), 0.0);
  }
  float ao = max(0.0, 1.0 - sum * 5.0 / (pow(R, 6.0) * float(SAMPLES)) * 0.62);
  float aoS = max(0.0, 1.0 - sumS * 5.0 / (pow(RS, 6.0) * float(SAMPLES)) * 0.22);
  ao = mix(max(ao, 0.38) * aoS, 1.0, smoothstep(60.0, 160.0, z));
  gl_FragColor = vec4(ao, ao, ao, 1.0);
}`;
// tira o ruído (4×4) sem passar por cima das arestas
const BLUR_FRAG = `precision highp float; varying vec2 vUv; uniform sampler2D tAO; uniform vec2 px;
${DEPTH}
void main() {
  // 1/z é linear ao longo de um plano: compara-se cada ponto com o plano da superfície (uma parede vista de lado não é uma aresta)
  float z = viewZ(vUv), q = 1.0 / z, s = 0.0, w = 0.0;
  float qr = 1.0 / viewZ(vUv + vec2(px.x, 0.0)) - q, ql = q - 1.0 / viewZ(vUv - vec2(px.x, 0.0));
  float qu = 1.0 / viewZ(vUv + vec2(0.0, px.y)) - q, qd = q - 1.0 / viewZ(vUv - vec2(0.0, px.y));
  vec2 g = vec2(abs(qr) < abs(ql) ? qr : ql, abs(qu) < abs(qd) ? qu : qd);
  for (int j = -2; j < 2; j++) for (int i = -2; i < 2; i++) {
    vec2 o = vec2(float(i), float(j)) + 0.5, uv = vUv + o * px;
    float k = max(0.0, 1.0 - abs(viewZ(uv) - 1.0 / max(q + dot(g, o), 1e-5)) / (0.08 + z * 0.02)) + 1e-4;
    s += texture2D(tAO, uv).r * k; w += k;
  }
  gl_FragColor = vec4(vec3(s / w), 1.0);
}`;
// o brilho: guarda o que passa de um limiar e desce de tamanho; depois soma-se a subir
const DOWN_FRAG = `varying vec2 vUv; uniform sampler2D tSrc; uniform vec2 px; uniform float first; uniform float exposure;
vec3 g(vec2 o) { vec3 c = texture2D(tSrc, vUv + o * px).rgb; if (first > 0.5) { c = min(c * exposure, vec3(24.0)); float m = max(c.r, max(c.g, c.b)); c *= smoothstep(1.1, 3.2, m); c /= 1.0 + max(c.r, max(c.g, c.b)) * 0.12; } return c; }
void main() { gl_FragColor = vec4((g(vec2(0.0)) * 4.0 + g(vec2(1.0)) + g(vec2(-1.0)) + g(vec2(1.0, -1.0)) + g(vec2(-1.0, 1.0))) / 8.0, 1.0); }`;
const UP_FRAG = `varying vec2 vUv; uniform sampler2D tSrc; uniform vec2 px;
vec3 g(float x, float y) { return texture2D(tSrc, vUv + vec2(x, y) * px).rgb; }
void main() { vec3 c = g(-2.0, 0.0) + g(2.0, 0.0) + g(0.0, 2.0) + g(0.0, -2.0) + 2.0 * (g(-1.0, 1.0) + g(1.0, 1.0) + g(1.0, -1.0) + g(-1.0, -1.0)); gl_FragColor = vec4(c / 12.0 * 0.85, 1.0); }`;
const FINAL_FRAG = `varying vec2 vUv; uniform sampler2D tColor; uniform sampler2D tAO; uniform sampler2D tBloom; uniform vec2 px;
uniform float exposure; uniform float ao; uniform float bloom; uniform float seed;
${FILM}
float h(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
void main() {
  vec3 c = texture2D(tColor, vUv).rgb;
  float o = mix(1.0, texture2D(tAO, vUv).r, ao);
  float lit = smoothstep(0.5, 1.6, dot(c, vec3(0.3333)) * exposure);        // ao sol direto a oclusão quase não conta
  o = mix(o, 1.0, lit * 0.55);
  c *= mix(vec3(o), vec3(1.0), 0.12 * (1.0 - o) * vec3(1.0, 0.75, 0.55));   // o canto escurece com um tom quente
  c = c * exposure + texture2D(tBloom, vUv).rgb * bloom;
  c = eqFilm(c);
  vec2 q = vUv - 0.5; c *= 1.0 - dot(q, q) * 0.28;                          // vinheta
  c = mix(c * 12.92, 1.055 * pow(max(c, vec3(1e-5)), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
  c += (h(gl_FragCoord.xy + seed) - 0.5) * 0.012;                           // grão fino (e o céu sem degraus)
  gl_FragColor = vec4(c, 1.0);
}`;

const BLOOM_N = 5;
export class Post {
  constructor(renderer) {
    this.r = renderer; this.key = ""; this.sz = new THREE.Vector2();
    this.cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); this.quad.frustumCulled = false;
    this.scene = new THREE.Scene(); this.scene.add(this.quad); this.scene.matrixWorldAutoUpdate = false;
    const M = (fragmentShader, uniforms, defines = {}) => new THREE.ShaderMaterial({vertexShader: VERT, fragmentShader, defines, depthTest: false, depthWrite: false, toneMapped: false,
      uniforms: Object.fromEntries(Object.entries(uniforms).map(([k, value]) => [k, {value}]))});
    const D = () => ({tDepth: null, nf: new THREE.Vector2(), tanHalf: new THREE.Vector2(), px: new THREE.Vector2()});
    this.ao = M(AO_FRAG, {...D(), projY: 1}, {SAMPLES: 12});
    this.blur = M(BLUR_FRAG, {...D(), tAO: null});
    this.down = M(DOWN_FRAG, {tSrc: null, px: new THREE.Vector2(), first: 0, exposure: 1});
    this.up = M(UP_FRAG, {tSrc: null, px: new THREE.Vector2()});
    this.up.blending = THREE.CustomBlending; this.up.blendSrc = THREE.OneFactor; this.up.blendDst = THREE.OneFactor; this.up.transparent = true;
    this.last = M(FINAL_FRAG, {tColor: null, tAO: null, tBloom: null, px: new THREE.Vector2(), exposure: 1, ao: 1, bloom: 0.06, seed: 0});
  }
  dispose() { for (const t of this.targets || []) { t.depthTexture?.dispose(); t.dispose(); } this.targets = null; this.key = ""; }
  _size(w, h, Q) {
    const key = [w, h, Q.msaa, Q.ao].join("/");
    if (key === this.key) return;
    this.dispose(); this.key = key;
    const rt = (W, H, o = {}) => new THREE.WebGLRenderTarget(Math.max(1, W), Math.max(1, H), {type: THREE.HalfFloatType, depthBuffer: false, ...o});
    this.main = rt(w, h, {depthBuffer: true, samples: Q.msaa});
    this.main.depthTexture = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
    const hw = Math.ceil(w / 2), hh = Math.ceil(h / 2);
    this.aoA = rt(hw, hh, {type: THREE.UnsignedByteType}); this.aoB = rt(hw, hh, {type: THREE.UnsignedByteType});
    this.mips = []; for (let i = 0, a = hw, b = hh; i < BLOOM_N; i++) { this.mips.push(rt(a, b)); a = Math.ceil(a / 2); b = Math.ceil(b / 2); }
    this.targets = [this.main, this.aoA, this.aoB, ...this.mips];
    if (this.ao.defines.SAMPLES !== Q.ao) { this.ao.defines.SAMPLES = Q.ao; this.ao.needsUpdate = true; }
  }
  _pass(mat, target, clear = true) {
    this.quad.material = mat; this.r.setRenderTarget(target);
    const auto = this.r.autoClear; this.r.autoClear = clear; this.r.render(this.scene, this.cam); this.r.autoClear = auto;
  }
  // desenha a cena; Q = {msaa, ao: amostras da oclusão}, night: 0..1 (de noite as luzes brilham mais)
  render(scene, camera, Q, night = 0) {
    const r = this.r, s = r.getDrawingBufferSize(this.sz), tone = r.toneMapping, exposure = r.toneMappingExposure, sh = r.shadowMap.autoUpdate;
    this._size(s.x, s.y, Q);
    const tan = Math.tan(camera.fov * Math.PI / 360) / camera.zoom;
    for (const m of [this.ao, this.blur]) {
      const u = m.uniforms; u.tDepth.value = this.main.depthTexture; u.nf.value.set(camera.near, camera.far); u.tanHalf.value.set(tan * camera.aspect, tan);
      u.px.value.set(1 / this.aoA.width, 1 / this.aoA.height);
    }
    r.toneMapping = THREE.NoToneMapping;
    r.setRenderTarget(this.main); r.render(scene, camera);
    r.shadowMap.autoUpdate = false;
    this.ao.uniforms.projY.value = 0.5 / tan;
    this._pass(this.ao, this.aoA);
    this.blur.uniforms.tAO.value = this.aoA.texture; this._pass(this.blur, this.aoB);
    let src = this.main;
    this.mips.forEach((m, i) => { const u = this.down.uniforms; u.tSrc.value = src.texture; u.px.value.set(1 / src.width, 1 / src.height); u.first.value = i ? 0 : 1; u.exposure.value = exposure;
      this._pass(this.down, m); src = m; });
    for (let i = this.mips.length - 1; i > 0; i--) { const u = this.up.uniforms, a = this.mips[i]; u.tSrc.value = a.texture; u.px.value.set(1 / a.width, 1 / a.height); this._pass(this.up, this.mips[i - 1], false); }
    const F = this.last.uniforms;
    F.tColor.value = this.main.texture; F.tAO.value = this.aoB.texture; F.tBloom.value = this.mips[0].texture;
    F.exposure.value = exposure; F.bloom.value = 0.05 + 0.07 * night; F.seed.value = (F.seed.value + 7.13) % 97; F.ao.value = 1 - 0.35 * night;
    this._pass(this.last, null);
    r.toneMapping = tone; r.shadowMap.autoUpdate = sh;
  }
}
