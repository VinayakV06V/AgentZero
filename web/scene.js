// The 3D half of the page: the opening strands, the gold dust and the particle shapes.
// Everything moves in the vertex shaders, so the processor has little to do on a slow laptop.
import * as T from './vendor/three.min.js';

const TAU = Math.PI * 2, rand = Math.random;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (x) => x * x * (3 - 2 * x);
const rgb = (hex) => new T.Color(hex).convertLinearToSRGB();   // use page colours as they are written

/* ---------- opening: strands that hang as a cable, then form the zero ---------- */
const STRAND = `
  uniform float k, time; uniform vec2 touch;
  vec3 cable(float t, vec4 s) {
    float y = mix(5.6, -.35 - s.z * 1.5 - s.w * s.w * .9, t);
    float r = sqrt(s.y) * .66 * (1. + .55 * smoothstep(.55, 1., t));
    float a = s.x * 6.2832 + y * .5 + time * .16;
    return vec3(.55 * sin(y * .55 + .3) + r * cos(a), y, r * sin(a));
  }
  vec3 zero(float t, vec4 s) {
    float a = s.x * 6.2832 + time * .05;
    float rad = mix(1.72 + s.z * .62, 1.12 + s.y * .1, t);
    float bow = sin(t * 3.1416) * .28 * (s.w - .3);
    return vec3(cos(a) * rad, sin(a) * rad * 1.08, (s.w - .5) * .75 * (1. - t * .6) + bow);
  }
  float part(vec4 s) { return smoothstep(0., 1., clamp(k * 1.7 - s.w * .7, 0., 1.)); }
  vec3 strand(float t, vec4 s) {
    float m = part(s), lift = sin(m * 3.1416);
    vec3 p = mix(cable(mix(t, .72 + t * .28, smoothstep(0., .5, m)), s), zero(t, s), m);
    p += lift * .55 * vec3(sin(s.x * 40.), cos(s.z * 31.) * .7, sin(s.w * 27.) * 1.6);
    vec2 d = p.xy - touch; p.xy += normalize(d + .001) * exp(-dot(d, d) * 3.) * .34; p.z += exp(-dot(d, d) * 3.) * .4;
    p.xy *= 1. + m * .018 * sin(time * 1.3 + s.x * 18.85);
    return p;
  }`;

function opening(count) {
  const g = new T.Group(), seed = new Float32Array(count * 4).map(rand);
  const tube = new T.CylinderGeometry(1, 1, 1, 5, 14, true);
  const geo = new T.InstancedBufferGeometry();
  geo.index = tube.index; geo.setAttribute('position', tube.attributes.position);
  geo.setAttribute('seed', new T.InstancedBufferAttribute(seed, 4)); geo.instanceCount = count;
  const uniforms = { touch: { value: new T.Vector2(9, 9) }, k: { value: 0 }, time: { value: 0 }, fade: { value: 1 } };
  const strands = new T.Mesh(geo, new T.ShaderMaterial({ uniforms, transparent: true,
    vertexShader: `attribute vec4 seed; varying vec3 n, v; varying float t, m, tint, turn; ${STRAND}
      void main() {
        t = .5 - position.y; m = part(seed); tint = fract(seed.x * 57. + seed.z); turn = seed.x * 6.2832 + time * .05;
        vec3 c = strand(t, seed), d = normalize(strand(t + .02, seed) - strand(t - .02, seed));
        vec3 a = normalize(cross(d, vec3(.13, .2, 1.))), b = cross(d, a);
        n = normalize(normalMatrix * (a * position.x + b * position.z));
        vec3 p = c + (a * position.x + b * position.z) * mix(.046, .0135, m) * mix(1., .55, smoothstep(.3, 0., t) * m);
        vec4 e = modelViewMatrix * vec4(p, 1.); v = normalize(-e.xyz); gl_Position = projectionMatrix * e;
      }`,
    fragmentShader: `uniform float fade, time; varying vec3 n, v; varying float t, m, tint, turn;
      void main() {
        vec3 N = normalize(n); float light = max(dot(N, normalize(vec3(-.5, .7, .6))), 0.), rim = pow(1. - abs(dot(N, v)), 2.5);
        float spec = pow(max(dot(N, normalize(vec3(-.3, .5, 1.))), 0.), 24.);
        vec3 dark = mix(vec3(.045, .032, .02), vec3(.16, .085, .03), tint);
        vec3 gold = mix(vec3(.42, .2, .055), vec3(.84, .56, .22), tint);
        vec3 body = mix(dark, gold, max(m, smoothstep(.72, 1., t) * .8));
        vec3 c = body * (.3 + light * 1.05) + rim * vec3(.46, .3, .13) * .55 + spec * vec3(.95, .8, .55);
        float run = fract(t * .55 - time * .16 + tint * .9), pulse = exp(-pow((run - .5) * 26., 2.));       // light running down each strand
        float sweep = m * pow(max(cos(turn - time * .9), 0.), 26.);                                            // a glint going round the zero
        c += vec3(1., .74, .38) * (pulse * mix(.55, .28, m) + sweep * .55);
        c += vec3(1., .76, .42) * smoothstep(.9, 1., t) * mix(.85, .6, m);
        c = (1. - exp(-c * 1.2)) * vec3(.84, .76, .62);   // same deep gold as the main page
        gl_FragColor = vec4(c, fade);
      }` }));
  const tips = new T.BufferGeometry();
  tips.setAttribute('position', new T.BufferAttribute(new Float32Array(count * 3), 3));
  tips.setAttribute('seed', new T.BufferAttribute(seed, 4));
  const glow = new T.Points(tips, new T.ShaderMaterial({ uniforms: { ...uniforms, px: { value: 1 } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    vertexShader: `attribute vec4 seed; uniform float px; varying float a; ${STRAND}
      void main() { float m = part(seed); vec4 e = modelViewMatrix * vec4(strand(1.01, seed), 1.); e.z += .12;
        a = mix(.8, .42, m) * step(.45, fract(seed.w * 13. + m * .5)) * (.7 + .3 * sin(time * 2. + seed.x * 60.));
        gl_PointSize = px * mix(210. * (.4 + seed.w), 70., m) / -e.z; gl_Position = projectionMatrix * e; }`,
    fragmentShader: `uniform float fade; varying float a;
      void main() { float d = length(gl_PointCoord - .5) * 2.; float c = smoothstep(.34, .22, d), h = pow(max(1. - d, 0.), 2.6);
        gl_FragColor = vec4(mix(vec3(.86, .46, .13), vec3(.95, .74, .42), c), (c * .8 + h * .55) * a * fade); }` }));
  strands.frustumCulled = glow.frustumCulled = false;
  g.add(strands, glow);
  return { g, uniforms, glow, limit(share) { geo.instanceCount = Math.floor(count * share); tips.setDrawRange(0, geo.instanceCount); } };
}

/* ---------- main page: one cloud of particles, many shapes ---------- */
const box = (cx, cy, w, h, d) => {            // a point on the surface of a box
  const p = [(rand() - .5) * w, (rand() - .5) * h, (rand() - .5) * d], a = [h * d, w * d, w * h];
  let r = rand() * (a[0] + a[1] + a[2]), i = 0; while (i < 2 && r > a[i]) r -= a[i++];
  p[i] = (rand() < .5 ? -.5 : .5) * [w, h, d][i];
  return [p[0] + cx, p[1] + cy, p[2]];
};
const fuzz = (p, s = .035) => p.map((v) => v + (rand() + rand() - 1) * s);
const SHAPES = {
  sphere() { const u = rand() * 2 - 1, a = rand() * TAU, q = Math.sqrt(1 - u * u), r = 1.62 * (rand() < .82 ? 1 + (rand() - .5) * .05 : Math.cbrt(rand())); return [q * Math.cos(a) * r, u * r, q * Math.sin(a) * r]; },
  ask() {                                      // a question mark
    const f = rand(), tube = (x, y, nx, ny) => { const a = rand() * TAU, r = .24; return fuzz([x + nx * Math.cos(a) * r, y + ny * Math.cos(a) * r, Math.sin(a) * r]); };
    if (f < .66) { const a = 3.0 - rand() * 4.1; return tube(Math.cos(a) * .74, .72 + Math.sin(a) * .74, Math.cos(a), Math.sin(a)); }
    if (f < .86) { const t = rand(); return tube(.33 * (1 - t) * (1 - t), .08 - t * .72, 1, .3); }
    const u = rand() * 2 - 1, a = rand() * TAU, q = Math.sqrt(1 - u * u); return fuzz([q * Math.cos(a) * .27, -1.28 + u * .27, q * Math.sin(a) * .27]);
  },
  data() {                                     // a database: three stacked drums
    const i = Math.floor(rand() * 3), y = (i - 1) * 1.12, a = rand() * TAU, f = rand(), at = (r, h, s) => fuzz([Math.cos(a) * r, y + h, Math.sin(a) * r], s);
    if (f < .5) return at(1.3, rand() < .5 ? .24 : -.24, .03);
    return f < .8 ? at(1.3, (rand() - .5) * .48, .02) : at(1.3 * Math.sqrt(rand()), .24, .02);
  },
  zero() {                                     // the zero in AgentZero
    const a = rand() * TAU, b = rand() * TAU, r = .36; const x = Math.cos(a), y = Math.sin(a);
    return fuzz([x * (1.05 + Math.cos(b) * r), y * (1.5 + Math.cos(b) * r), Math.sin(b) * r]);
  },
  person() {                                   // head and shoulders
    const a = rand() * TAU, u = rand() * 2 - 1, q = Math.sqrt(1 - u * u);
    if (rand() < .34) return fuzz([q * Math.cos(a) * .62, .92 + u * .68, q * Math.sin(a) * .62], .025);
    const v = rand(), w = Math.sqrt(1 - v * v); return fuzz([w * Math.cos(a) * 1.3, -1.5 + v * 1.4, w * Math.sin(a) * .7], .025);
  },
  key() {
    const f = rand(), a = rand() * TAU, b = rand() * TAU;
    if (f < .52) return fuzz([Math.cos(a) * (.62 + Math.cos(b) * .17), .95 + Math.sin(a) * (.62 + Math.cos(b) * .17), Math.sin(b) * .17], .025);
    if (f < .8) return fuzz([Math.cos(a) * .14, .32 - rand() * 1.95, Math.sin(a) * .14], .02);
    return fuzz(rand() < .5 ? box(.38, -1.42, .56, .22, .2) : box(.32, -.98, .44, .2, .2), .02);
  },
  clock() {
    const f = rand(), a = rand() * TAU, b = rand() * TAU, hand = (turn, len) => { const r = rand() * len; return fuzz([Math.sin(turn) * r, Math.cos(turn) * r, 0], .055); };
    if (f < .62) return fuzz([Math.cos(a) * (1.45 + Math.cos(b) * .12), Math.sin(a) * (1.45 + Math.cos(b) * .12), Math.sin(b) * .12], .025);
    if (f < .8) { const t = Math.floor(rand() * 12) / 12 * TAU, r = 1.08 + rand() * .16; return fuzz([Math.cos(t) * r, Math.sin(t) * r, 0], .045); }
    return f < .91 ? hand(.95, .95) : hand(-1.05, .68);
  },
};
// How each shape is held: spin turns it round, ring shows the orbits, lean tips it forward.
const POSE = { sphere: { spin: 1, ring: 1, lean: 0 }, data: { spin: 0, ring: 0, lean: .42 }, bars: { spin: 0, ring: 0, lean: .16 } };
const pose = (name) => POSE[name] || { spin: 0, ring: 0, lean: 0 };
export const bars = (values, n) => {
  const out = new Float32Array(n * 3), max = Math.max(...values), m = values.length, step = 3.3 / m, w = step * .68;
  const area = values.map((v) => .25 + v / max), sum = area.reduce((a, b) => a + b);
  for (let i = 0; i < n; i++) {
    let r = rand() * sum, j = 0; while (j < m - 1 && r > area[j]) r -= area[j++];
    const h = Math.max(.1, values[j] / max * 2.7); out.set(fuzz(box((j - (m - 1) / 2) * step, h / 2 - 1.35, w, h, w), .025), i * 3);
  }
  return out;
};

function cloud(n) {
  const make = (f) => { const a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set(f(), i * 3); return new T.BufferAttribute(a, 3); };
  const made = { bars: new T.BufferAttribute(bars([5, 3, 2, 2, 1], n), 3) }, get = (name) => (made[name] ??= make(SHAPES[name]));
  const spare = [0, 1, 2, 3].map(() => new T.BufferAttribute(new Float32Array(n * 3), 3));   // two for your answers, two for shapes caught halfway
  const geo = new T.BufferGeometry(); geo.setAttribute('position', get('sphere')); geo.setAttribute('next', get('sphere'));
  geo.setAttribute('seed', new T.BufferAttribute(new Float32Array(n * 3).map(rand), 3));
  const uniforms = { mixv: { value: 0 }, time: { value: 0 }, px: { value: 1 }, fade: { value: 0 }, ring: { value: 0 }, near: { value: rgb('#ffe9bd') }, far: { value: rgb('#b98235') }, ptr: { value: new T.Vector3(9, 9, 0) }, size: { value: 1 } };
  const pts = new T.Points(geo, new T.ShaderMaterial({ uniforms, transparent: true, depthWrite: false,
    vertexShader: `attribute vec3 next, seed; uniform float mixv, time, px, size; uniform vec3 ptr; varying float a, z;
      void main() {
        float m = smoothstep(0., 1., clamp(mixv * 1.5 - seed.x * .5, 0., 1.)), loose = sin(m * 3.1416);
        vec3 p = mix(position, next, m);
        p += loose * (seed - .5) * 1.5 + .018 * vec3(sin(time + seed.x * 40.), cos(time * .8 + seed.y * 40.), sin(time * .9 + seed.z * 40.));
        vec4 w = modelMatrix * vec4(p, 1.); vec2 d = w.xy - ptr.xy; float f = exp(-dot(d, d) * 7.);
        w.xy += normalize(d + .001) * f * .3; w.z += f * .35;
        vec4 e = viewMatrix * w; z = smoothstep(-1.7, 1.7, (modelMatrix * vec4(p, 0.)).z);
        a = mix(.5, 1., z) * (.72 + .35 * sin(time * 1.6 + seed.y * 80.));
        gl_PointSize = px * size * (10. + seed.z * 15.) * mix(.7, 1.1, z) / -e.z * 1.7; gl_Position = projectionMatrix * e;
      }`,
    fragmentShader: `uniform vec3 near, far; uniform float fade; varying float a, z;
      void main() { float d = length(gl_PointCoord - .5) * 2.; gl_FragColor = vec4(mix(far, near, z), smoothstep(1., .35, d) * a * fade); }` }));
  const m = Math.floor(n / 6), orbitGeo = new T.BufferGeometry();
  orbitGeo.setAttribute('position', new T.BufferAttribute(new Float32Array(m * 3).map(rand), 3));
  const orbit = new T.Points(orbitGeo, new T.ShaderMaterial({ uniforms, transparent: true, depthWrite: false,
    vertexShader: `uniform float time, px, size, ring; varying float a, z;
      void main() { float lane = floor(position.y * 3.), r = 2.05 + lane * .2 + (position.z - .5) * .05, t = position.x * 6.2832 + time * (.22 - lane * .05);
        vec3 p = vec3(cos(t) * r, sin(t) * r * .34, sin(t) * r * .94) * mix(1.5, 1., ring); p.xy = mat2(.95, .31, -.31, .95) * p.xy;
        vec4 e = viewMatrix * vec4(p * modelMatrix[1][1] / .97 + modelMatrix[3].xyz, 1.); z = smoothstep(-2., 2., p.z);
        float trail = .16 + .84 * pow(fract(position.x * 2. + lane * .33), 1.6); a = ring * mix(.3, 1., z) * trail;
        gl_PointSize = px * size * (9. + 13. * position.z) * mix(.7, 1.2, z) / -e.z * 1.5; gl_Position = projectionMatrix * e; }`,
    fragmentShader: `uniform vec3 near, far; varying float a, z; void main() { float d = length(gl_PointCoord - .5) * 2.; gl_FragColor = vec4(mix(far, near, z), smoothstep(1., .35, d) * a); }` }));
  pts.frustumCulled = orbit.frustumCulled = false;
  let answers = 0, halves = 0;
  const pair = (a, b) => { if (geo.attributes.position !== a) geo.setAttribute('position', a); if (geo.attributes.next !== b) geo.setAttribute('next', b); };
  return { pts, orbit, uniforms, geo, n, get, pair,
    chart(values) { const a = spare[answers ^= 1]; a.array.set(bars(values, n)); a.needsUpdate = true; return a; },
    // The shape as it is right now, also halfway between two others, so that a new move starts without a jump.
    half() {
      const m = uniforms.mixv.value, { position: a, next: b, seed } = geo.attributes; if (m <= 0) return a; if (m >= 1) return b;
      const out = spare[2 + (halves ^= 1)], to = out === a || out === b ? spare[2 + (halves ^= 1)] : out;
      for (let i = 0; i < n; i++) { const t = ease(clamp(m * 1.5 - seed.array[i * 3] * .5)); for (let k = i * 3; k < i * 3 + 3; k++) to.array[k] = a.array[k] + (b.array[k] - a.array[k]) * t; }
      to.needsUpdate = true; return to;
    } };
}

/* ---------- gold dust that floats through every page ---------- */
function motes(n) {
  const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.BufferAttribute(new Float32Array(n * 3).map(rand), 3));
  const m = new T.Points(geo, new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: { time: { value: 0 }, px: { value: 1 }, drift: { value: 0 }, rush: { value: 0 } },
    vertexShader: `uniform float time, px, drift, rush; varying float a, soft;
      void main() { vec3 s = position, p = fract(s + vec3(time * .006, time * .009 * (.5 + s.x) + drift * (.3 + s.z), rush * .25)) - .5;
        vec4 e = vec4(p.x * 11., p.y * 8., -3. - (.5 - p.z) * 9., 1.); e.x += sin(time * .4 + s.z * 30.) * .12;
        soft = smoothstep(-6., -3.5, e.z); a = (.35 + .65 * pow(.5 + .5 * sin(time * (.5 + s.y) + s.x * 50.), 2.)) * smoothstep(.5, .42, abs(p.y)) * smoothstep(.5, .4, abs(p.z)) * mix(.75, .16, soft);
        gl_PointSize = px * mix(16. + 26. * s.y * s.x, 95., soft) / -e.z * 1.6; gl_Position = projectionMatrix * e; }`,
    fragmentShader: `varying float a, soft; void main() { float d = length(gl_PointCoord - .5) * 2.; gl_FragColor = vec4(.86, .62, .28, smoothstep(1., mix(.1, .75, soft), d) * a); }` }));
  m.frustumCulled = false; return m;
}

/* ---------- the stage ---------- */
// How much to draw. The page steps down when frames come late, and remembers it for the next visit.
const LEVELS = [{ dpr: 1.5, dots: 1, strands: 1 }, { dpr: 1.15, dots: .85, strands: .75 }, { dpr: 1, dots: .6, strands: .55 }, { dpr: .75, dots: .45, strands: .4 }];
const REST = 4000;   // after this many ms without a touch, draw every second frame: slow drifting looks the same

export function createStage(canvas, { still = false } = {}) {
  const small = Math.min(innerWidth, innerHeight) < 620;
  let level = 0; try { level = clamp(+localStorage.getItem('az-level') || 0, 0, LEVELS.length - 1); } catch { /* storage is off */ }
  const gl = new T.WebGLRenderer({ canvas, alpha: true, antialias: !small && level < 2, powerPreference: 'high-performance' });
  gl.setClearColor(0, 0);
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(35, 1, .05, 60);
  const intro = opening(small ? 700 : 1200), pts = cloud(small ? 5200 : 9000), dust = motes(small ? 170 : 380);
  const halo = new T.Mesh(new T.PlaneGeometry(7, 7), new T.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, uniforms: { tone: { value: rgb('#9a6420') }, fade: { value: 0 } },
    vertexShader: `varying vec2 q; void main() { q = uv * 2. - 1.; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`,
    fragmentShader: `uniform vec3 tone; uniform float fade; varying vec2 q; void main() { gl_FragColor = vec4(tone, pow(max(1. - length(q), 0.), 1.8) * fade); }` }));
  halo.renderOrder = -1; scene.add(halo);
  const G = new T.Group(); G.add(pts.pts, pts.orbit); scene.add(intro.g, G, dust);

  // What the page asks for. The loop glides towards it.
  const want = { x: 0, y: 0, size: 1, spin: 1, ring: 1, lean: 0, fast: 0 };
  const now = { ...want, k: 0, dive: 0, main: 0, turn: 0, rush: 0 };
  const track = { on: false, names: null, at: 0, to: 0 };           // a shape that follows the scroll bar
  let morph = null, showing = 'sphere', spun = 0;                   // or a single move to a new shape
  const ptr = new T.Vector2(9, 9), tilt = new T.Vector2(), tiltNow = new T.Vector2();
  let run = null, time = 0, last = 0, late = 0, frames = 0, raf = 0, awake = 0, odd = false;

  const size = () => {
    const dpr = Math.min(devicePixelRatio || 1, small && level === 0 ? 2 : LEVELS[level].dpr); gl.setPixelRatio(dpr); gl.setSize(innerWidth, innerHeight, false); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix();
    const px = dpr * innerHeight / 900; intro.glow.material.uniforms.px.value = pts.uniforms.px.value = dust.material.uniforms.px.value = px;
  };
  const setLevel = (l) => { level = l; const L = LEVELS[l]; pts.geo.setDrawRange(0, Math.floor(pts.n * L.dots)); intro.limit(L.strands); size(); };
  setLevel(level);
  const wake = () => { awake = performance.now(); };
  addEventListener('resize', () => { size(); if (still) draw(0); });
  addEventListener('scroll', wake, { passive: true });
  addEventListener('pointermove', (e) => { wake(); const x = e.clientX / innerWidth * 2 - 1, y = 1 - e.clientY / innerHeight * 2; tilt.set(x, y);
    const h = 9 * Math.tan(17.5 * Math.PI / 180); ptr.set(x * h * cam.aspect, y * h); }, { passive: true });
  document.documentElement.addEventListener('pointerleave', () => ptr.set(9, 9));

  function begin(attribute, name) { pts.pair(pts.half(), attribute); pts.uniforms.mixv.value = 0; morph = { t: 0 }; showing = name; }
  function shapes(dt, g) {
    if (morph) { morph.t = still ? 1 : Math.min(1, morph.t + dt / 1.15); pts.uniforms.mixv.value = morph.t; if (morph.t >= 1) morph = null; return; }
    if (!track.on) return;
    track.at += (track.to - track.at) * g; if (Math.abs(track.at - Math.round(track.at)) < .002) track.at = Math.round(track.at);
    const i = Math.min(Math.floor(track.at), track.names.length - 2), m = track.at - i, A = track.names[i], B = track.names[i + 1], a = pose(A), b = pose(B);
    pts.pair(pts.get(A), pts.get(B)); pts.uniforms.mixv.value = m; showing = m < .5 ? A : B;
    for (const key of ['spin', 'ring', 'lean']) want[key] = a[key] + (b[key] - a[key]) * m;
  }

  function draw(dt) {
    const g = still ? 1 : 1 - Math.exp(-dt * 5);
    for (const key in want) now[key] += (want[key] - now[key]) * g;
    now.rush *= still ? 0 : Math.exp(-dt * 3.2);
    tiltNow.lerp(tilt, still ? 0 : g * .6);
    shapes(dt, g); run?.(dt);

    const showIntro = now.dive < 1, d = now.dive, portrait = cam.aspect < .8;
    intro.g.visible = showIntro;
    if (showIntro) { intro.uniforms.k.value = now.k; intro.uniforms.time.value = time; intro.uniforms.fade.value = clamp((1 - d) * 3);
      const s = portrait ? .5 : .82; intro.uniforms.touch.value.set(ptr.x / s, ptr.y / s); intro.g.scale.setScalar(s); intro.g.position.set(0, (1 - now.k) * .5, 0); intro.g.rotation.set(tiltNow.y * -.18, tiltNow.x * .25, 0); }
    cam.position.set(0, 0, 9 - ease(clamp(d)) * 8.2); if (!showIntro) cam.position.z = 9;

    const reveal = ease(clamp(now.main)), s = now.size * (.35 + .65 * reveal);
    G.visible = now.main > 0;
    const z = showIntro ? cam.position.z - 9 : 0;     // stay at the same distance while the camera dives
    G.position.set(now.x, now.y, z); G.scale.setScalar(s);
    spun = (spun + dt * (.12 + now.fast * 1.5) * now.spin) % TAU; if (now.spin < .5) { const back = spun > Math.PI ? spun - TAU : spun; spun = (back * (1 - g) + TAU) % TAU; }
    now.turn = spun + Math.sin(time * .35) * .45 * (1 - now.spin);
    halo.position.set(now.x, now.y, z - .5); halo.scale.setScalar(s); halo.material.uniforms.fade.value = reveal * (.5 + now.fast * .22 * (1 + Math.sin(time * 5)));
    G.rotation.set(-tiltNow.y * .22 + now.lean, now.turn + tiltNow.x * .3, 0);
    const u = pts.uniforms, w = dust.material.uniforms;
    u.time.value = w.time.value = time; u.fade.value = reveal; u.ring.value = reveal * clamp(now.ring * 2.2 - 1.2); w.drift.value = scrollY * .0011; w.rush.value = Math.sin(clamp(now.dive) * Math.PI) + now.rush * 1.6; u.ptr.value.set(ptr.x, ptr.y, 0); u.size.value = Math.sqrt(s);
    gl.render(scene, cam);
  }
  function tick(t) {
    raf = requestAnimationFrame(tick); const raw = t - last;
    odd = !odd; if (odd && !run && !morph && !now.fast && t - awake > REST && raw < 24) return;      // resting: skip this one
    const resting = t - awake > REST; last = t; const dt = Math.min(raw / 1000 || .016, .05); time += dt; draw(dt);
    if (raw < 400 && ++frames > 20 && !resting) {
      late = Math.max(0, late + (raw > 50 ? 2 : raw > 26 ? 1 : -.5));
      if (late > 24 && level < LEVELS.length - 1) { late = 0; frames = 0; setLevel(level + 1); try { localStorage.setItem('az-level', level); } catch { /* storage is off */ } }
    }
  }
  const go = () => { cancelAnimationFrame(raf); if (!still && !document.hidden) { last = performance.now(); frames = 0; raf = requestAnimationFrame(tick); } };
  document.addEventListener('visibilitychange', go); go();
  const redraw = () => { if (still) { time = 2; draw(0); } };
  // Make the other shapes while nothing else happens, so that no page has to wait for them.
  const later = window.requestIdleCallback || ((f) => setTimeout(f, 300)), names = Object.keys(SHAPES);
  const prepare = () => { const n = names.find((x) => !pts.ready?.has(x)); if (!n) return; (pts.ready ??= new Set()).add(n); pts.get(n); later(prepare); }; later(prepare);

  return {
    place(o) { Object.assign(want, o); wake(); redraw(); },
    scroll(list, at, o) {                    // the shape follows the scroll bar through this list
      Object.assign(want, o); track.to = at;
      if (track.names !== list || !track.on) { track.names = list; track.on = true; track.at = Math.round(at); const n = list[track.at]; if (showing !== n || morph) begin(pts.get(n), n); Object.assign(want, pose(n)); }
      redraw();
    },
    show(name, values, { fast = false } = {}) {   // one move to a shape; 'bars' takes the numbers to draw
      track.on = false; wake(); want.fast = fast ? 1 : 0; Object.assign(want, pose(name));
      if (values) begin(pts.chart(values), name); else if (showing !== name) begin(pts.get(name), name);
      redraw();
    },
    rush() { now.rush = 1; wake(); },
    still(on) { still = on; go(); redraw(); },
    play(onReady) { Object.assign(now, { k: 0, dive: 0, main: 0 }); let t = 0; if (still) { now.k = 1; redraw(); onReady(); return; }
      run = (dt) => { t += dt; now.k = clamp((t - 1.5) / 3.6); if (now.k >= 1) { run = null; onReady(); } }; },
    enter(done, fast) { if (still || fast) { Object.assign(now, { k: 1, dive: 1, main: 1 }); run = null; redraw(); done(); return; }
      let t = 0, called = false; const k0 = now.k; run = (dt) => { t += dt; now.k = Math.max(k0, clamp(k0 + t / .7)); now.dive = clamp((t - (k0 < 1 ? .5 : 0)) / 1.5); now.main = clamp((t - .7) / 1.6);
        if (!called && t > 1.3) { called = true; done(); } if (now.dive >= 1 && now.main >= 1) run = null; }; },
    debug: { now, want, gl, get showing() { return showing; }, get level() { return level; }, step(dt) { time += dt; draw(dt); }, stop() { cancelAnimationFrame(raf); raf = 0; } },
  };
}
