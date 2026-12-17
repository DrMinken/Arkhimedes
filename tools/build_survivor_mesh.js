// Builds arkhimedes/survivor.bin (the character-card survivors) from the MakeHuman CC0 base mesh and targets.
// Not needed at runtime. To rebuild:
//   git clone --depth 1 --filter=blob:none --sparse https://github.com/makehumancommunity/makehuman /tmp/mh
//   (cd /tmp/mh && git sparse-checkout set makehuman/data/3dobjs makehuman/data/targets/macrodetails makehuman/data/targets/breast makehuman/data/targets/torso)
//   npm install meshoptimizer && node tools/build_survivor_mesh.js /tmp/mh/makehuman arkhimedes/survivor.bin
const fs = require('fs');
const { MeshoptSimplifier: S } = require('meshoptimizer');
const D = (process.argv[2] || '/tmp/mh/makehuman') + '/data/', OUT = process.argv[3] || 'survivor.bin';
const T = D + 'targets/macrodetails/', TT = D + 'targets/';

const V = [], groups = {}; let g = null;
for (const l of fs.readFileSync(D + '3dobjs/base.obj', 'utf8').split('\n')) {
  if (l.startsWith('v ')) V.push(l.split(/\s+/).slice(1, 4).map(Number));
  else if (l.startsWith('g ')) g = l.split(/\s+/)[1];
  else if (l.startsWith('f ')) (groups[g] ||= []).push(l.trim().split(/\s+/).slice(1).map(t => +t.split('/')[0] - 1));
}
function addTarget(X, file, w, base = T) {
  if (!w) return;
  for (const l of fs.readFileSync(base + file, 'utf8').split('\n')) {
    if (!l || l[0] === '#') continue;
    const p = l.split(/\s+/), i = +p[0];
    X[i][0] += w * p[1]; X[i][1] += w * p[2]; X[i][2] += w * p[3];
  }
}
// MakeHuman macro modifier: blend averagemuscle/maxmuscle and min/average/max weight
function build(sex, muscle, weight, ideal) {
  const X = V.map(v => v.slice());
  const mus = [['averagemuscle', 1 - muscle], ['maxmuscle', muscle]];
  const wt = weight < .5 ? [['minweight', 1 - weight * 2], ['averageweight', weight * 2]] : [['averageweight', 2 - weight * 2], ['maxweight', weight * 2 - 1]];
  for (const [m, a] of mus) for (const [w, b] of wt) {
    addTarget(X, `universal-${sex}-young-${m}-${w}.target`, a * b);
    addTarget(X, `proportions/${sex}-young-${m}-${w}-idealproportions.target`, a * b * ideal);
  }
  for (const r of ['african', 'asian', 'caucasian']) addTarget(X, `${r}-${sex}-young.target`, 1 / 3);
  for (const [f, w] of extra[sex]) addTarget(X, f, w, TT);
  return X;
}
const joint = (X, n) => { const s = [0, 0, 0], ids = new Set(groups['joint-' + n].flat()); for (const i of ids) for (let k = 0; k < 3; k++) s[k] += X[i][k] / ids.size; return s; };

const REG = { skin: 0, scalp: 1, brow: 2, lips: 3, eyeWhite: 4, iris: 5, pupil: 6, briefs: 7, bra: 8 };
const BONE = ['head', 'neck', 'chest', 'belly', 'pelvis', 'uarmL', 'farmL', 'handL', 'uarmR', 'farmR', 'handR', 'thighL', 'shinL', 'footL', 'thighR', 'shinR', 'footR'];

const extra = {
  male: [['torso/torso-muscle-pectoral-incr.target', .45], ['torso/torso-muscle-dorsi-incr.target', .5]],
  female: [['breast/female-young-averagemuscle-averageweight-maxcup-averagefirmness.target', .45], ['breast/female-young-averagemuscle-averageweight-averagecup-maxfirmness.target', .3]],
};
// lower the arms from MakeHuman's A-pose into a relaxed stance (rotate about each shoulder in the front plane)
function pose(X, J, deg) {
  for (const side of ['l', 'r']) {
    const sh = J[side + '-shoulder'], sgn = Math.sign(sh[0]), hand = J[side + '-hand'];
    const cur = Math.atan2(Math.abs(hand[0] - sh[0]), sh[1] - hand[1]) * 180 / Math.PI, a = (cur - deg) * Math.PI / 180 * sgn;
    const armpitY = sh[1] - .9, inner = Math.abs(sh[0]) - .55;
    for (let i = 0; i < X.length; i++) {
      const p = X[i], ax = Math.abs(p[0]); if (Math.sign(p[0]) !== sgn) continue;
      let w = Math.max(0, Math.min(1, (ax - inner) / .7));
      if (p[1] < armpitY && ax < Math.abs(sh[0]) + .15) w *= Math.max(0, Math.min(1, 1 - (armpitY - p[1]) / .35));
      if (p[1] > sh[1] + .6) w *= Math.max(0, 1 - (p[1] - sh[1] - .6) / .4);
      if (w <= 0) continue; w = w * w * (3 - 2 * w);
      const t = a * w, dx = p[0] - sh[0], dy = p[1] - sh[1];
      p[0] = sh[0] + dx * Math.cos(t) + dy * Math.sin(t); p[1] = sh[1] - dx * Math.sin(t) + dy * Math.cos(t);
    }
  }
}
const JN = ['head', 'neck', 'spine-3', 'spine-1', 'pelvis', 'l-shoulder', 'l-elbow', 'l-hand', 'r-shoulder', 'r-elbow', 'r-hand', 'l-upper-leg', 'l-knee', 'l-ankle', 'r-upper-leg', 'r-knee', 'r-ankle', 'l-eye', 'r-eye', 'l-foot-2', 'r-foot-2'];
function make(sex, opts) {
  const X = build(sex, opts.muscle, opts.weight, opts.ideal);
  const J = {}; for (const n of JN) J[n] = joint(X, n);
  const keep = ['body', 'helper-l-eye', 'helper-r-eye'];
  const tris = [], src = [];
  for (const gname of keep) for (const f of groups[gname]) for (let k = 1; k + 1 < f.length; k++) { tris.push(f[0], f[k], f[k + 1]); src.push(gname); }
  const map = new Map(), ids = [], grp = [];
  const idx = tris.map((i, n) => { if (!map.has(i)) { map.set(i, ids.length); ids.push(i); grp.push(src[Math.floor(n / 3)]); } return map.get(i); });
  const N = ids.length, bones = [], reg = [];
  for (let k = 0; k < N; k++) {
    const p = X[ids[k]], bi = bone(p, J); bones.push(bi);
    if (grp[k] !== 'body') { const e = J[p[0] > 0 ? 'l-eye' : 'r-eye'], d = p[2] - e[2], rr = Math.hypot(p[0] - e[0], p[1] - e[1]); reg.push(d > 0 && rr < .055 ? REG.pupil : d > 0 && rr < .1 ? REG.iris : REG.eyeWhite); }
    else reg.push(region(p, J, sex, BONE[bi]));
  }
  let apex = null;
  if (sex === 'female') apex = [1, -1].map(sg => { let best = null; ids.forEach((i, k) => { const p = X[i]; if (grp[k] === 'body' && Math.sign(p[0]) === sg && BONE[bones[k]] === 'chest' && Math.abs(p[0]) > .3 && Math.abs(p[0]) < .95 && p[1] > J['spine-3'][1] + .6 && p[1] < J['spine-1'][1] && (!best || p[2] > best[2])) best = p; }); return best; });

  const F = FIELDS.map(() => new Float32Array(N));
  for (let k = 0; k < N; k++) { if (grp[k] !== 'body') { FIELDS.forEach((n, q) => F[q][k] = -.5); continue; } const r = fields(X[ids[k]], J, sex, BONE[bones[k]], apex); FIELDS.forEach((n, q) => F[q][k] = r[n]); }
  // adjacency for smoothing arm weights and finding region borders
  const adj = Array.from({ length: N }, () => new Set());
  for (let t = 0; t < idx.length; t += 3) for (let e = 0; e < 3; e++) { const u = idx[t + e], v = idx[t + (e + 1) % 3]; adj[u].add(v); adj[v].add(u); }
  // lower the arms out of the A-pose: rigid rotation about each shoulder, blended over the shoulder
  const armW = new Float32Array(N);
  for (const side of ['L', 'R']) {
    const sh = J[side.toLowerCase() + '-shoulder'], hand = J[side.toLowerCase() + '-hand'], sgn = Math.sign(sh[0]);
    const cur = Math.atan2(Math.abs(hand[0] - sh[0]), sh[1] - hand[1]), ang = (cur - opts.arm * Math.PI / 180) * sgn;
    const arm = new Set(['uarm' + side, 'farm' + side, 'hand' + side].map(n => BONE.indexOf(n)));
    let w = bones.map(b => arm.has(b) ? 1 : 0);
    const hard = bones.map((b, k) => b === BONE.indexOf('farm' + side) || b === BONE.indexOf('hand' + side) || Math.hypot(X[ids[k]][0] - sh[0], X[ids[k]][1] - sh[1]) > 1.6 && arm.has(b));
    for (let it = 0; it < 12; it++) w = w.map((v, k) => { if (hard[k]) return 1; if (Math.sign(X[ids[k]][0]) !== sgn) return 0; let s = v; for (const n of adj[k]) s += w[n]; return s / (adj[k].size + 1); });
    const rot = (p, t) => { const dx = p[0] - sh[0], dy = p[1] - sh[1]; return [sh[0] + dx * Math.cos(t) + dy * Math.sin(t), sh[1] - dx * Math.sin(t) + dy * Math.cos(t), p[2]]; };
    const moved = new Map(); ids.forEach((i, k) => { if (w[k] > 1e-4) moved.set(i, rot(X[i], ang * w[k])); });
    for (const [i, p] of moved) X[i] = p;
    w.forEach((v, k) => { armW[k] = Math.max(armW[k], v); });
    for (const n of ['elbow', 'hand']) { const key = side.toLowerCase() + '-' + n; J[key] = rot(J[key], ang); }
  }
  const nrm = Array.from({ length: N }, () => [0, 0, 0]);
  for (let t = 0; t < idx.length; t += 3) { const [A, B, C] = [idx[t], idx[t + 1], idx[t + 2]].map(k => X[ids[k]]), u = [0, 1, 2].map(q => B[q] - A[q]), v = [0, 1, 2].map(q => C[q] - A[q]);
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]; for (const k of [idx[t], idx[t + 1], idx[t + 2]]) for (let q = 0; q < 3; q++) nrm[k][q] += n[q]; }
  const hairIdx = FIELDS.indexOf('hair'), lift = sex === 'male' ? .05 : .07;
  ids.forEach((i, k) => { const h = F[hairIdx][k]; if (h <= -.1 || grp[k] !== 'body') return; const n = nrm[k], l = Math.hypot(...n) || 1, w = Math.min(1, (h + .1) / .45) ** 2 * lift;
    X[i] = X[i].map((c, q) => c + n[q] / l * w); });
  const P = new Float32Array(N * 3); ids.forEach((i, k) => P.set(X[i], 3 * k));
  const lock = new Uint8Array(N), le = J['l-eye']; for (let k = 0; k < N; k++) { const p = X[ids[k]]; if (grp[k] !== 'body' || p[1] > le[1] - 1.45 && p[1] < le[1] + .7 && p[2] > le[2] - .75 && Math.abs(p[0]) < .75) lock[k] = 1; }
  for (let k = 0; k < N; k++) if (grp[k] !== 'body') for (const n of adj[k]) if (reg[n] !== reg[k]) lock[k] = 1;
  return { J, P, I: new Uint32Array(idx), grp, bones, reg, lock, F, armW };
}

function bone(p, J) {
  const seg = (a, b) => { const ab = a.map((v, i) => b[i] - v), ap = p.map((v, i) => v - a[i]); const t = Math.max(0, Math.min(1, (ab[0] * ap[0] + ab[1] * ap[1] + ab[2] * ap[2]) / (ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2))); return Math.hypot(...ap.map((v, i) => v - t * ab[i])); };
  const end = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
  const L = { head: [J.neck, end(J.neck, J.head, 2.2)], neck: [end(J['spine-1'], J.neck, .6), J.neck], chest: [J['spine-3'], end(J['spine-1'], J.neck, .4)], belly: [J.pelvis, J['spine-3']], pelvis: [J.pelvis, J.pelvis],
    uarmL: [J['l-shoulder'], J['l-elbow']], farmL: [J['l-elbow'], J['l-hand']], handL: [J['l-hand'], end(J['l-elbow'], J['l-hand'], 1.6)],
    uarmR: [J['r-shoulder'], J['r-elbow']], farmR: [J['r-elbow'], J['r-hand']], handR: [J['r-hand'], end(J['r-elbow'], J['r-hand'], 1.6)],
    thighL: [J['l-upper-leg'], J['l-knee']], shinL: [J['l-knee'], J['l-ankle']], footL: [J['l-ankle'], J['l-foot-2']],
    thighR: [J['r-upper-leg'], J['r-knee']], shinR: [J['r-knee'], J['r-ankle']], footR: [J['r-ankle'], J['r-foot-2']] };
  let best = 0, bd = 1e9; BONE.forEach((b, i) => { const d = seg(...L[b]) * (b === 'pelvis' ? .9 : 1) + (b.startsWith('uarm') ? 4 * Math.max(0, Math.abs(J['l-shoulder'][0]) - .05 - Math.abs(p[0])) : 0); if (d < bd) { bd = d; best = i; } });
  return best;
}

function region(p, J, sex, b) {
  const [x, y, z] = p, ax = Math.abs(x), e = J['l-eye'], ey = e[1], ez = e[2], hip = J['l-upper-leg'], pel = J.pelvis, sp1 = J['spine-1'], sp3 = J['spine-3'];
  if (b === 'head' || b === 'neck') {
    const face = z > ez - .55 && y < ey + .55 + Math.max(0, ax - .35) * .5;
    if (y > ey + .12 && y < ey + .3 && z > ez - .3 && ax > .1 && ax < .58 && y < ey + .3 - Math.max(0, ax - .4) * .5) return REG.brow;
    if (y < ey - .62 && y > ey - .82 && z > ez - .05 && ax < .27 - Math.max(0, ey - .72 - y) * .5) return REG.lips;
    if (!face && y > ey - (z < ez - 1 ? .6 : -.2) && !(ax > .62 && y < ey + .25 && z > ez - 1.15)) return REG.scalp;
    return REG.skin;
  }
  const crotch = hip[1] - .75, top = pel[1] + (sex === 'male' ? .55 : .45);
  if (y < top && y > crotch - (b.startsWith('thigh') ? Math.max(0, .9 - ax * .35) * 0 : 0) && (b === 'pelvis' || b === 'belly' || b.startsWith('thigh'))) {
    if (b.startsWith('thigh')) { const inner = Math.abs(x) < Math.abs(hip[0]); const lim = inner ? hip[1] - .62 : hip[1] - .15; if (y < lim) return REG.skin; }
    return REG.briefs;
  }
  if (sex === 'female' && (b === 'chest' || b === 'belly') && y > sp3[1] + .6 && y < sp1[1] - .2) {
    if (y < sp3[1] + .9 || z > sp1[2] + .55 && y < sp1[1] - .2 - Math.max(0, ax - .6) * .4) return REG.bra;
  }
  return REG.skin;
}
const FIELDS = ['hair', 'brow', 'lips', 'briefs', 'bra'];
// smooth signed fields (dm, >0 inside) so region edges are crisp curves independent of mesh density
function fields(p, J, sex, b, apex) {
  const [x, y, z] = p, ax = Math.abs(x), e = J['l-eye'], ey = e[1], ez = e[2], hip = J['l-upper-leg'], pel = J.pelvis, sp1 = J['spine-1'], sp3 = J['spine-3'];
  const NO = -.5, f = { hair: NO, brow: NO, lips: NO, briefs: NO, bra: NO };
  const sstep = (a, b, t) => { t = Math.max(0, Math.min(1, (t - a) / (b - a))); return t * t * (3 - 2 * t); };
  if (b === 'head' || b === 'neck') {
    const cz = ez - .95, phi = Math.atan2(ax, z - cz) / Math.PI; // 0 = front, 1 = back
    let line = ey + .78 - .55 * sstep(.12, .45, phi) - (sex === 'male' ? .75 : .95) * sstep(.45, .9, phi);
    const ear = .2 - Math.hypot((y - (ey - .12)) / 1.6, (z - (ez - .95)) / 1.25);
    f.hair = Math.min(y - line, ax > .45 ? -ear * 2 : 1);
    if (z > ez - .4) {
      const t = (ax - .14) / .46, arc = ey + .25 - .1 * (t - .35) ** 2 * 2.4, th = .05 * (1 - .55 * t) * sstep(0, .1, t);
      f.brow = t > 0 && t < 1 ? th - Math.abs(y - arc) : NO;
      const my = ey - .73; f.lips = (1 - (x / .2) ** 2 - ((y - my) / (.05 + .012 * (y > my))) ** 2) * .08;
    }
    return f;
  }
  if (/^(uarm|farm|hand)/.test(b)) return f;
  // briefs: waistband plus angled leg openings, higher at the hip, fuller at the back
  const bk = sstep(pel[2] + .4, pel[2] - .6, z), top = pel[1] + (sex === 'male' ? .62 : .45) - .05 * (1 - bk) - .04 * Math.max(0, ax - .6);
  const crotch = hip[1] - .72, slope = (sex === 'male' ? .55 : .85) * (1 - bk) + (sex === 'male' ? .3 : .45) * bk;
  const leg = y - (crotch + slope * Math.max(0, ax - .2));
  f.briefs = Math.min(top - y, leg);
  if (sex === 'female' && apex) {
    const a = apex[x >= 0 ? 0 : 1], lo = sp3[1] + .62, fr = sstep(sp3[2] + .1, sp3[2] + .9, z);
    const top = lo + .62 + fr * (a[1] + .38 - lo - .62) - fr * .25 * sstep(.05, .5, .45 - ax);
    const cup = z > sp3[2] ? .55 - Math.hypot((x - a[0]) / 1.15, (y - a[1]) / 1) : NO;
    f.bra = Math.max(Math.min(y - lo, top - y), Math.min(cup, y - lo));
  }
  return f;
}
(async () => {
  await S.ready;
  const parts = [];
  for (const [sex, opts, tri] of [['male', { muscle: .7, weight: .45, ideal: 1, arm: 14 }, 11000], ['female', { muscle: .5, weight: .4, ideal: 1, arm: 12 }, 11000]]) {
    const m = make(sex, opts);
    const NA = FIELDS.length, attr = new Float32Array(m.reg.length * NA); for (let k = 0; k < m.reg.length; k++) FIELDS.forEach((n, q) => attr[k * NA + q] = Math.max(-.25, Math.min(.25, m.F[q][k])));
    const [I2] = S.simplifyWithAttributes(m.I, m.P, 3, attr, NA, FIELDS.map(() => 1.5), m.lock, tri * 3, .02, ['LockBorder']);
    const used = [...new Set(I2)], re = new Map(used.map((v, i) => [v, i]));
    const P = used.flatMap(v => [m.P[3 * v], m.P[3 * v + 1], m.P[3 * v + 2]]);
    const armW = used.map(v => m.armW[v]), grp = used.map(v => m.grp[v]), bones = used.map(v => m.bones[v]), reg = used.map(v => m.reg[v]);
    const minY = Math.min(...P.filter((_, i) => i % 3 === 1)), J = m.J;
    if (sex === 'female') {
      // ponytail: tapered loft from the back of the head, tagged as hair
      const ey = J['l-eye'][1]; let back = 9; for (let k = 0; k < P.length; k += 3) if (Math.abs(P[k]) < .2 && Math.abs(P[k + 1] - (ey + .15)) < .15 && P[k + 2] < back) back = P[k + 2];
      const path = [], R = [], RING = 12, SEG = 16;
      for (let k = 0; k <= SEG; k++) { const t = k / SEG; path.push([0, ey + .25 - 2.45 * t ** 1.15, back + .12 - .55 * Math.sin(Math.min(1, t * 1.6) * Math.PI / 2) + .12 * t]); R.push(t < .08 ? .2 + t * 2 : (.36 - .3 * t ** 1.4) * (1 + .12 * Math.sin(t * 9))); }
      R[SEG] = .02;
      const base = P.length / 3;
      for (let k = 0; k <= SEG; k++) { const c = path[k], nx = path[Math.min(SEG, k + 1)], pv = path[Math.max(0, k - 1)], d = [0, nx[1] - pv[1], nx[2] - pv[2]], l = Math.hypot(...d), tz = [0, -d[2] / l, d[1] / l];
        for (let r = 0; r < RING; r++) { const a = r / RING * 2 * Math.PI, ca = Math.cos(a), sa = Math.sin(a); P.push(c[0] + R[k] * ca * .9, c[1] + R[k] * sa * tz[1], c[2] + R[k] * sa * tz[2]); grp.push('hair'); bones.push(0); reg.push(0); armW.push(0); } }
      const extraI = [];
      for (let k = 0; k < SEG; k++) for (let r = 0; r < RING; r++) { const a = base + k * RING + r, b = base + k * RING + (r + 1) % RING, c = a + RING, d = b + RING; extraI.push(a, c, b, b, c, d); }
      m.extraI = extraI.map(v => v); m.extraN = (SEG + 1) * RING;
    }
    const I = Array.from(I2, v => re.get(v)).concat(m.extraI || []), nV = P.length / 3, nT = I.length / 3, mm = v => Math.round(v * 100);
    const Fo = FIELDS.map((n, q) => used.map(v => m.F[q][v] * 10).concat(Array(m.extraN || 0).fill(n === 'hair' ? 5 : -5)));
    const buf = Buffer.alloc(4 + nV * 6 + nT * 6 + nV * 3 + nV * FIELDS.length + JN.length * 6); let o = 0;
    o = buf.writeUInt16LE(nV, o); o = buf.writeUInt16LE(nT, o);
    for (let k = 0; k < nV; k++) { o = buf.writeInt16LE(mm(P[3 * k]), o); o = buf.writeInt16LE(mm(P[3 * k + 1] - minY), o); o = buf.writeInt16LE(mm(P[3 * k + 2]), o); }
    for (const v of I) o = buf.writeUInt16LE(v, o);
    for (let k = 0; k < nV; k++) o = buf.writeUInt8(bones[k], o);
    for (let k = 0; k < nV; k++) o = buf.writeUInt8(reg[k] >= 4 && reg[k] <= 6 ? reg[k] : 0, o);
    for (let k = 0; k < nV; k++) o = buf.writeUInt8(Math.round(Math.max(0, Math.min(1, armW[k])) * 255), o);
    for (const F of Fo) for (let k = 0; k < nV; k++) o = buf.writeInt8(Math.round(Math.max(-5, Math.min(5, F[k])) * 25), o);
    for (const n of JN) { const j = J[n]; o = buf.writeInt16LE(mm(j[0]), o); o = buf.writeInt16LE(mm(j[1] - minY), o); o = buf.writeInt16LE(mm(j[2]), o); }
    parts.push(buf);
    console.log(sex, 'verts', nV, 'tris', nT, 'height cm', ((Math.max(...P.filter((_, i) => i % 3 === 1)) - minY) * 10).toFixed(1));
  }
  const head = Buffer.from([65, 82, 75, 83, 1, parts.length]);
  fs.writeFileSync(OUT, Buffer.concat([head, ...parts]));
  console.log('bytes', fs.statSync(OUT).size, 'gzip', require('zlib').gzipSync(fs.readFileSync(OUT), { level: 6 }).length);
})();
