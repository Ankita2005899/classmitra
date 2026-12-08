(() => {
const $ = (id) => document.getElementById(id);
const cv = $("tcv"), ctx = cv.getContext("2d"), CW = 1280, CH = 720, lim = (v, a, b) => Math.max(a, Math.min(b, v));
// Screen gets 71.25% width (912 / 1280) and 71.25% height (513 / 720); full-body teacher stands on the left
const BX = 352, BY = 16, BW = 912, BH = 513;
const FS = 0.94, FX0 = 172 - 320 * FS, FY0 = 708 - 672 * FS;
const UIF = "'Segoe UI','Nirmala UI',sans-serif";
const tau = new Audio();
let ac, an, buf, fbuf, dest, rec, chunks = [], lastVideoBlob = null, savedVideoAssetId = null, sm = 0, gs = 0, hi = 0.5, peak = 0.05, audioOn = false, runId = 0, prog = () => 0;
let laserPos = { x: BX + BW * 0.25, y: BY + BH * 0.3 }, bestMode = false;
const clipCache = new Map();
const L = { state: "idle", lesson: null, i: 0, n: 0, parts: [], reads: [], pf: 0, cum: [], total: 0, part: 0, frac: 0, canv: [], wps: [], clips: [], score: 0, q: null, wrong: [], hover: -1, fb: null, revealed: false, opt: [], pick: null };

/* ================= helpers ================= */
const rr = (c, x, y, w, h, r) => { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r); c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); };
function wrap(c, text, maxW) {
  const words = String(text).split(" "), lines = []; let cur = "";
  for (const w of words) { const t = cur ? cur + " " + w : w; if (c.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; }
  lines.push(cur); return lines;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const shade = (h, f) => { const v = parseInt(h.slice(1), 16), c = (x) => lim(Math.round(f >= 1 ? x + (255 - x) * (f - 1) : x * f), 0, 255); return `rgb(${c((v >> 16) & 255)},${c((v >> 8) & 255)},${c(v & 255)})`; };
const svgOn = (c, d) => {
  const t = d.match(/[MLCQZ]|-?\d*\.?\d+/g); c.beginPath(); let i = 0, cmd;
  const n = () => +t[i++];
  while (i < t.length) {
    if (/[MLCQZ]/.test(t[i])) cmd = t[i++];
    if (cmd === "M") c.moveTo(n(), n());
    else if (cmd === "L") c.lineTo(n(), n());
    else if (cmd === "C") c.bezierCurveTo(n(), n(), n(), n(), n(), n());
    else if (cmd === "Q") c.quadraticCurveTo(n(), n(), n(), n());
    else if (cmd === "Z") c.closePath();
  }
};
const fillStrokeOn = (c, fill, stroke, lw) => { if (fill) { c.fillStyle = fill; c.fill(); } if (stroke) { c.strokeStyle = stroke; c.lineWidth = lw || 2; c.stroke(); } };

/* ================= slides drawn onto the screen (enlarged text, completely steady) ================= */
const imgs = new Map();
const loadImg = (src) => !src ? Promise.resolve(null) : (imgs.has(src) ? imgs.get(src) : (imgs.set(src, new Promise((res) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src; })), imgs.get(src)));

function measureParagraphs(x, text, ew, fs, lh) {
  let totalH = 0;
  for (const para of String(text).split("\n")) totalH += wrap(x, para, ew).length * lh;
  return totalH;
}

async function renderSlide(sl, pal) {
  const W = 1280, H = 720, u = W / 100, c = document.createElement("canvas"); c.width = W; c.height = H; const x = c.getContext("2d");
  if (sl.bg) x.fillStyle = sl.bg; else { const g = x.createLinearGradient(0, 0, W, H); g.addColorStop(0, pal[0]); g.addColorStop(1, pal[1]); x.fillStyle = g; }
  x.fillRect(0, 0, W, H); x.fillStyle = pal[4]; x.fillRect(0, 0, u * 1.1, H);
  const wps = [];
  for (const e of sl.els) {
    const ex = (e.x * W) / 100, ey = (e.y * H) / 100, ew = (e.w * W) / 100, eh = (e.h * H) / 100;
    if (e.type === "text") {
      const baseFs = e.size * u;
      const maxBoost = e.role === "title" ? Math.max(baseFs * 1.25, 5.4 * u) : e.role === "head" ? Math.max(baseFs * 1.2, 5.2 * u) : Math.max(baseFs * 1.45, 3.4 * u);
      let fs = maxBoost;
      const minFs = Math.min(baseFs, 2.2 * u);
      const al = e.align === "center" ? "center" : e.align === "right" ? "right" : "left";
      while (fs > baseFs && fs > minFs) {
        x.font = `${e.bold ? 800 : 500} ${fs}px ${UIF}`;
        if (measureParagraphs(x, e.text, ew, fs, fs * 1.38) <= eh * 1.02) break;
        fs -= u * 0.12;
      }
      if (fs < baseFs) fs = baseFs;
      x.font = `${e.bold ? 800 : 500} ${fs}px ${UIF}`; x.fillStyle = e.color; x.textBaseline = "top"; x.textAlign = al;
      const ax = al === "center" ? ex + ew / 2 : al === "right" ? ex + ew : ex, lh = fs * 1.38, boxes = []; let cy = ey;
      for (const para of String(e.text).split("\n")) {
        const lines = wrap(x, para, ew), top = cy; let mw = 0; const ls = [];
        for (const ln of lines) {
          const lw = x.measureText(ln).width; x.fillText(ln, ax, cy); mw = Math.max(mw, lw);
          ls.push({ x: al === "center" ? ex + (ew - lw) / 2 : al === "right" ? ex + ew - lw : ex, y: cy, w: lw, h: lh, n: ln.length }); cy += lh;
        }
        if (para.trim()) boxes.push({ x: al === "center" ? ex + (ew - mw) / 2 : al === "right" ? ex + ew - mw : ex, y: top, w: mw, h: lines.length * lh, lines: ls });
      }
      if (e.role === "title" || e.role === "head") {
        if (boxes.length) { const x0 = Math.min(...boxes.map((b) => b.x)), y0 = Math.min(...boxes.map((b) => b.y)), x1 = Math.max(...boxes.map((b) => b.x + b.w)), y1 = Math.max(...boxes.map((b) => b.y + b.h)); wps.push({ kind: "title", x: x0, y: y0, w: x1 - x0, h: y1 - y0, lines: boxes.flatMap((b) => b.lines) }); }
      } else boxes.forEach((b) => wps.push(Object.assign({ kind: "point" }, b)));
    } else if (e.type === "img") {
      const im = await loadImg(e.src);
      x.save(); rr(x, ex, ey, ew, eh, u * 1.2); x.clip();
      if (im) { const s = e.fit === "contain" ? Math.min(ew / im.width, eh / im.height) : Math.max(ew / im.width, eh / im.height); x.drawImage(im, ex + (ew - im.width * s) / 2, ey + (eh - im.height * s) / 2, im.width * s, im.height * s); }
      else { x.fillStyle = "rgba(255,255,255,.07)"; x.fillRect(ex, ey, ew, eh); }
      x.restore(); x.strokeStyle = pal[5]; x.lineWidth = u * 0.5; rr(x, ex, ey, ew, eh, u * 1.2); x.stroke();
      wps.push({ kind: "image", x: ex, y: ey, w: ew, h: eh });
    }
  }
  return { canvas: c, wps };
}
async function buildSlides(data) {
  const cs = [], ws = [];
  for (const sl of data.slides) { const r = await renderSlide(sl, data.pal); cs.push(r.canvas); ws.push(r.wps); }
  L.canv = cs; L.wps = ws; L.n = cs.length;
}
async function refresh() {
  if (L.state !== "idle" || !window.Studio) return;
  L.clips = [];
  try { await buildSlides(window.Studio.lessonData()); } catch (_) {}
  if (bestMode) ensureClips();
}

/* ================= 14 Full-Body Animated Teacher Faces + Optional Custom Photo ================= */
const FACES = [
  { id: "priya",     name: "Priya",      role: "Classic Teacher",  tone: "teacher",     gender: "female", f: 1, skin: "#e6b48c", hair: "#2b1b15", hs: "long",     top: "#2b3f73", top2: "#1f2f58", under: "#f7f4ef", pants: "#2b2f3a", shoes: "#2a1d18", cuff: "#f7f4ef", glasses: "#7a2f3a", lip: "#c25b64", suit: 1, pearls: 1, bindi: "#a82432" },
  { id: "ananya",    name: "Ananya",     role: "Modern Educator",  tone: "teacher",     gender: "female", f: 1, skin: "#f0c3a0", hair: "#1f1512", hs: "ponytail", top: "#156f74", top2: "#0e5155", under: "#ffffff", pants: "#242c38", shoes: "#1e1612", cuff: "#ffffff", lip: "#cb5e6c", suit: 1 },
  { id: "meera",     name: "Meera",      role: "Warm Mentor",      tone: "teacher",     gender: "female", f: 1, skin: "#d99f76", hair: "#241914", hs: "bun",      top: "#7d2238", top2: "#5a1627", under: "#f8ebd2", pants: "#381c24", shoes: "#2b1b16", cuff: "#f8ebd2", lip: "#b84e5b", suit: 1, pearls: 1, bindi: "#c42b2b" },
  { id: "kavita",    name: "Dr. Kavita", role: "Science Prof",     tone: "scientist",   gender: "female", f: 1, skin: "#e8ba93", hair: "#35251d", hs: "bob",      top: "#eef2f7", top2: "#cfd8e3", under: "#2b5c8f", pants: "#343b49", shoes: "#242429", cuff: "#2b5c8f", glasses: "#2a2d36", lip: "#be5861", suit: 1 },
  { id: "riya",      name: "Riya",       role: "Friendly Tutor",   tone: "shopkeeper",  gender: "female", f: 1, skin: "#f2c8a8", hair: "#4a2e1f", hs: "braid",    top: "#b66d1f", top2: "#8f5213", under: "#fff8ef", pants: "#333947", shoes: "#2e1f18", cuff: "#fff8ef", lip: "#cc636c", suit: 1 },
  { id: "zoya",      name: "Zoya",       role: "Creative Coach",   tone: "teacher",     gender: "female", f: 1, skin: "#d69b72", hair: "#211612", hs: "curly",    top: "#5a3d8a", top2: "#422a69", under: "#f7f3fa", pants: "#2b2a38", shoes: "#1e1a24", cuff: "#f7f3fa", glasses: "#c8a24a", lip: "#b84e62", suit: 1 },
  { id: "neha",      name: "Neha Dadi",  role: "Storyteller",      tone: "storyteller", gender: "female", f: 1, skin: "#dfb088", hair: "#9ea2aa", hs: "bun",      top: "#7c4d3a", top2: "#5c3627", under: "#f7efe4", pants: "#3d2f2b", shoes: "#291e1a", cuff: "#f7efe4", glasses: "#7a5230", lip: "#b55c60", suit: 1, pearls: 1, bindi: "#992424" },
  { id: "aarav",     name: "Aarav",      role: "Tech Mentor",      tone: "teacher",     gender: "male",   f: 0, skin: "#e6b48c", hair: "#1e1714", hs: "quiff",    top: "#293242", top2: "#1c2330", under: "#f2f5fa", tie: "#2f74c0", pants: "#222630", shoes: "#181412", cuff: "#f2f5fa", lip: "#b5645a", suit: 1 },
  { id: "vikram",    name: "Vikram",     role: "Principal",        tone: "principal",   gender: "male",   f: 0, skin: "#dcac84", hair: "#a3a3a8", hs: "short",    top: "#2b2d3a", top2: "#1d1f2a", under: "#f4f4f4", tie: "#b8932f", pants: "#23252e", shoes: "#16110d", cuff: "#f4f4f4", glasses: "#2a2a30", lip: "#b3665c", suit: 1, stache: 1 },
  { id: "rohan",     name: "Dr. Rohan",  role: "Scientist",        tone: "scientist",   gender: "male",   f: 0, skin: "#e8bd96", hair: "#4a3526", hs: "curly",    top: "#f3f3f3", top2: "#d3d8df", under: "#3b6ea5", pants: "#3a3f4d", shoes: "#2a2a2a", cuff: "#3b6ea5", glasses: "#2a2a30", lip: "#b9655f", suit: 1 },
  { id: "kabir",     name: "Kabir",      role: "Sports Coach",     tone: "cricketer",   gender: "male",   f: 0, skin: "#d6a078", hair: "#1f1612", hs: "short",    top: "#2d6bd6", top2: "#1f4fa8", under: null, pants: "#f0f0f0", shoes: "#ffffff", cuff: "#ffffff", lip: "#b05a52", hat: "cap" },
  { id: "arjun",     name: "Arjun",      role: "Village Guide",    tone: "farmer",      gender: "male",   f: 0, skin: "#c98f64", hair: "#2e211b", hs: "short",    top: "#4d8a4a", top2: "#3d6e3b", under: null, pants: "#cdbf94", shoes: "#6b4423", lip: "#a9584c", hat: "straw", stache: 1 },
  { id: "dev",       name: "Dev",        role: "Shopkeeper",       tone: "shopkeeper",  gender: "male",   f: 0, skin: "#dfa97e", hair: "#2b201b", hs: "short",    top: "#8a4b2a", top2: "#6b381d", under: "#faf3e8", pants: "#363332", shoes: "#241914", cuff: "#faf3e8", glasses: "#3b2c22", lip: "#ad5c52", suit: 1, beard: 1 },
  { id: "siddharth", name: "Prof. Sid",  role: "Senior Professor", tone: "principal",   gender: "male",   f: 0, skin: "#e0b088", hair: "#6b6e76", hs: "quiff",    top: "#544135", top2: "#3d2f26", under: "#f5f1ea", tie: "#8a2b32", pants: "#2b2826", shoes: "#1f1814", cuff: "#f5f1ea", glasses: "#1f1e24", lip: "#ad6058", suit: 1, beard: 1 },
];
let activeFaceId = FACES[0].id;
const customFace = { img: null, fm: null, marks: [], bgRGB: [255, 255, 255], cut: null, cutKey: "", skin: "#e6b48c" };

function currentFace() { return FACES.find((f) => f.id === activeFaceId) || FACES[0]; }
function voiceGender() {
  if (activeFaceId === "custom") {
    const t = $("tone").value;
    return (t === "principal" || t === "farmer" || t === "cricketer") ? "male" : "female";
  }
  return currentFace().gender;
}

/* ================= arms: ONE continuous smooth sleeve & ONE continuous hand (zero joint cuts!) ================= */
const ARM1 = 105, ARM2 = 100, REST_R = [466, 477], REST_L = [174, 477];
const GEST = [
  { R: [[520, 372, 1.5]] },
  { R: [[505, 385, 0.9], [535, 355, 0.9]], L: [[135, 385, 0.9], [105, 355, 0.9]] },
  { R: [[548, 335, 1.3]], L: [[92, 335, 1.3]] },
  { R: [[515, 360, 0.6], [525, 335, 0.6], [515, 360, 0.6]] },
];
const arms = { rx: REST_R[0], ry: REST_R[1], lx: REST_L[0], ly: REST_L[1] }, seq = { g: null, wi: 0, until: 0, gap: 0 };
let lastT = 0, lastG = -1, yaw = 0;
function updateArms(t, speaking, mv, read) {
  const dt = Math.min(0.1, Math.max(0, t - lastT)); lastT = t;
  let tr = REST_R, tl = REST_L;
  if (read) { tr = [read.x, read.y]; seq.g = { look: !!read.look, pseudo: 1 }; }
  else if (speaking) {
    if (seq.g && seq.g.pseudo) seq.g = null;
    if (!seq.g) {
      if (t >= seq.gap) { const pool = GEST.map((_, i) => i).filter((i) => i !== lastG); lastG = pool[Math.floor(Math.random() * pool.length)]; seq.g = GEST[lastG]; seq.wi = 0; seq.until = t + seq.g.R[0][2]; }
    } else if (t > seq.until) {
      seq.wi++;
      if (seq.wi >= seq.g.R.length) { seq.g = null; seq.gap = t + 0.5 + Math.random() * 0.8; } else seq.until = t + seq.g.R[seq.wi][2];
    }
    if (seq.g) { tr = seq.g.R[seq.wi]; if (seq.g.L) tl = seq.g.L[seq.wi]; }
  } else seq.g = null;
  const mix = (a, r) => [r[0] + (a[0] - r[0]) * mv, r[1] + (a[1] - r[1]) * mv], R = mix(tr, REST_R), Lh = mix(tl, REST_L), k = 1 - Math.exp(-dt * (read ? 6 : 4));
  arms.rx += (R[0] - arms.rx) * k; arms.ry += (R[1] - arms.ry) * k; arms.lx += (Lh[0] - arms.lx) * k; arms.ly += (Lh[1] - arms.ly) * k;
  yaw += ((seq.g && seq.g.look ? 1 : 0) - yaw) * (1 - Math.exp(-dt * 3));
}

function seamlessBentTube(c, x0, y0, x1, y1, x2, y2, r0, r1, r2, fill, edge) {
  // Draws upper + lower limb as ONE single smooth continuous Bezier path — zero elbow or knee joint cuts
  const norm = (ax, ay, bx, by) => { const dx = bx - ax, dy = by - ay, l = Math.hypot(dx, dy) || 1; return [-dy / l, dx / l]; };
  const [n0x, n0y] = norm(x0, y0, x1, y1);
  const [n2x, n2y] = norm(x1, y1, x2, y2);
  let n1x = n0x + n2x, n1y = n0y + n2y;
  const nl = Math.hypot(n1x, n1y) || 1; n1x /= nl; n1y /= nl;

  const p0a = [x0 + n0x * r0, y0 + n0y * r0], p0b = [x0 - n0x * r0, y0 - n0y * r0];
  const p1a = [x1 + n1x * r1, y1 + n1y * r1], p1b = [x1 - n1x * r1, y1 - n1y * r1];
  const p2a = [x2 + n2x * r2, y2 + n2y * r2], p2b = [x2 - n2x * r2, y2 - n2y * r2];

  // Control points so the outer/inner elbow bends smoothly without sharp corners
  const m01a = [(p0a[0] + p1a[0]) / 2, (p0a[1] + p1a[1]) / 2], m12a = [(p1a[0] + p2a[0]) / 2, (p1a[1] + p2a[1]) / 2];
  const m01b = [(p0b[0] + p1b[0]) / 2, (p0b[1] + p1b[1]) / 2], m12b = [(p1b[0] + p2b[0]) / 2, (p1b[1] + p2b[1]) / 2];

  c.beginPath();
  c.moveTo(p0a[0], p0a[1]);
  c.lineTo(m01a[0], m01a[1]);
  c.quadraticCurveTo(p1a[0], p1a[1], m12a[0], m12a[1]);
  c.lineTo(p2a[0], p2a[1]);
  c.arc(x2, y2, r2, Math.atan2(n2y, n2x), Math.atan2(-n2y, -n2x), false);
  c.lineTo(m12b[0], m12b[1]);
  c.quadraticCurveTo(p1b[0], p1b[1], m01b[0], m01b[1]);
  c.lineTo(p0b[0], p0b[1]);
  c.arc(x0, y0, r0, Math.atan2(-n0y, -n0x), Math.atan2(n0y, n0x), false);
  c.closePath();
  fillStrokeOn(c, fill, edge, 1.8);
}

function hand(c, hx, hy, ux, uy, side, o, grip) {
  // Single organic continuous hand silhouette — zero detached finger capsule joints!
  c.save(); c.translate(hx, hy); c.rotate(Math.atan2(uy, ux));
  const sk = o.skin, skL = shade(sk, 1.07), ed = shade(sk, 0.78);
  const gr = c.createLinearGradient(-8, -14, 24, 14); gr.addColorStop(0, skL); gr.addColorStop(1, sk);

  if (grip) {
    // Pointer stick held smoothly inside a single continuous closed hand contour
    c.strokeStyle = "#1d1d22"; c.lineWidth = 7.5; c.lineCap = "round";
    c.beginPath(); c.moveTo(-16, 0); c.lineTo(42, 0); c.stroke();
    c.strokeStyle = "rgba(255,255,255,.32)"; c.lineWidth = 1.8;
    c.beginPath(); c.moveTo(4, -2); c.lineTo(36, -2); c.stroke();
    c.fillStyle = "#ff4444"; c.beginPath(); c.arc(43, 0, 2.5, 0, 7); c.fill();

    // Unified fist + guiding index/thumb silhouette around the pointer handle
    c.beginPath();
    c.moveTo(-10, -10);
    c.quadraticCurveTo(-2, -16 * side, 12, -12 * side);
    c.quadraticCurveTo(22, -10 * side, 23, -3 * side);
    c.quadraticCurveTo(25, 3 * side, 21, 9 * side);
    c.quadraticCurveTo(14, 13 * side, -8, 10);
    c.quadraticCurveTo(-13, 0, -10, -10);
    c.closePath();
    fillStrokeOn(c, gr, ed, 1.5);
    // Subtle inner finger curl creases only (not cut seams)
    c.strokeStyle = shade(sk, 0.84); c.lineWidth = 1.2;
    c.beginPath(); c.moveTo(11, -3 * side); c.lineTo(19, -3 * side); c.moveTo(11, 3 * side); c.lineTo(18, 3 * side); c.stroke();
  } else {
    // Open natural palm + smooth organic fingers in ONE continuous closed path
    const s = side;
    c.beginPath();
    c.moveTo(-10, -10 * s);
    c.quadraticCurveTo(0, -17 * s, 12, -15 * s); // thumb base -> tip
    c.quadraticCurveTo(17, -14 * s, 14, -9 * s);  // thumb inner web
    c.lineTo(28, -9 * s);                          // index finger
    c.quadraticCurveTo(34, -7 * s, 28, -4 * s);
    c.lineTo(31, -2 * s);                          // middle finger
    c.quadraticCurveTo(37, 0 * s, 30, 3 * s);
    c.lineTo(28, 5 * s);                           // ring finger
    c.quadraticCurveTo(34, 7 * s, 27, 9 * s);
    c.lineTo(23, 11 * s);                          // pinky finger
    c.quadraticCurveTo(27, 13 * s, 19, 13 * s);
    c.quadraticCurveTo(4, 13 * s, -10, 10 * s);    // heel of palm
    c.closePath();
    fillStrokeOn(c, gr, ed, 1.5);
  }
  c.restore();
}

/* ================= unified seamless hair + body + improved human face ================= */
function drawBackHair(c, o) {
  const hd = shade(o.hair, 0.62), hb = shade(o.hair, 0.85);
  if (o.hs === "long") {
    svgOn(c, "M 256 150 C 232 192 228 286 242 346 C 254 362 276 356 290 342 C 306 334 334 334 350 342 C 364 356 386 362 398 346 C 412 286 408 192 384 150 C 370 100 270 100 256 150 Z");
    fillStrokeOn(c, hb, hd, 1.6);
  } else if (o.hs === "bob") {
    svgOn(c, "M 258 148 C 236 188 236 254 254 282 C 272 292 294 284 320 282 C 346 284 368 292 386 282 C 404 254 404 188 382 148 C 368 100 272 100 258 148 Z");
    fillStrokeOn(c, hb, hd, 1.6);
  } else if (o.hs === "ponytail") {
    svgOn(c, "M 294 142 C 256 156 226 218 228 296 C 230 326 244 342 256 334 C 266 314 268 266 284 214 Z");
    fillStrokeOn(c, hb, hd, 1.6);
    c.fillStyle = o.top || "#ff7a1a"; c.beginPath(); c.ellipse(278, 152, 11, 7, -0.5, 0, 7); c.fill();
  } else if (o.hs === "bun") {
    c.beginPath(); c.arc(320, 90, 32, 0, 7); fillStrokeOn(c, hb, hd, 1.6);
    c.strokeStyle = "rgba(255,255,255,.14)"; c.lineWidth = 2.5;
    c.beginPath(); c.arc(320, 90, 20, 0.2, 2.8); c.stroke();
  } else if (o.hs === "braid") {
    svgOn(c, "M 262 152 C 242 190 242 246 258 274 C 278 282 362 282 382 274 C 398 246 398 190 378 152 C 366 102 274 102 262 152 Z");
    fillStrokeOn(c, hb, hd, 1.6);
  } else if (o.hs === "curly") {
    svgOn(c, "M 254 228 C 232 214 230 182 246 164 C 236 140 250 112 274 106 C 282 84 308 76 324 84 C 344 74 368 86 374 108 C 396 116 406 144 394 166 C 410 184 408 216 386 228 C 378 260 354 274 320 274 C 286 274 262 260 254 228 Z");
    fillStrokeOn(c, hb, hd, 1.6);
  }
}

function drawFrontHair(c, o) {
  const hd = shade(o.hair, 0.64);
  if (o.hs === "long") {
    svgOn(c, "M 250 286 C 240 236 242 172 256 136 C 270 100 296 92 322 92 C 350 92 374 102 386 136 C 400 172 400 236 390 286 C 380 264 378 228 378 192 C 378 164 364 142 338 134 C 322 148 290 148 268 168 C 262 178 262 212 262 240 C 262 260 258 274 250 286 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
    c.strokeStyle = "rgba(255,255,255,.14)"; c.lineWidth = 3.2;
    c.beginPath(); c.moveTo(282, 112); c.bezierCurveTo(312, 98, 350, 102, 372, 130); c.stroke();
    c.beginPath(); c.moveTo(256, 174); c.quadraticCurveTo(250, 224, 254, 266); c.moveTo(384, 174); c.quadraticCurveTo(390, 224, 386, 266); c.stroke();
  } else if (o.hs === "bob") {
    svgOn(c, "M 258 274 C 242 232 242 170 256 136 C 270 102 296 94 322 94 C 348 94 372 104 384 136 C 398 170 398 232 382 274 C 370 258 376 220 376 190 C 376 162 362 140 338 134 C 322 148 290 148 268 168 C 262 180 264 220 270 258 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
    c.strokeStyle = "rgba(255,255,255,.14)"; c.lineWidth = 3.2;
    c.beginPath(); c.moveTo(284, 112); c.bezierCurveTo(312, 100, 348, 104, 370, 130); c.stroke();
  } else if (o.hs === "ponytail" || o.hs === "bun" || o.hs === "braid") {
    svgOn(c, "M 254 198 C 248 142 274 96 320 96 C 366 96 392 142 386 198 C 380 166 364 140 336 134 C 322 146 296 146 276 154 C 264 162 258 178 254 198 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
    c.strokeStyle = "rgba(255,255,255,.14)"; c.lineWidth = 3;
    c.beginPath(); c.moveTo(282, 114); c.bezierCurveTo(312, 102, 346, 104, 368, 128); c.stroke();
  } else if (o.hs === "curly") {
    svgOn(c, "M 254 196 C 244 176 248 146 266 132 C 272 108 296 94 320 98 C 344 94 368 108 374 132 C 392 146 396 176 386 196 C 378 164 358 144 334 142 C 320 150 298 150 282 144 C 266 150 258 168 254 196 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
    c.strokeStyle = shade(o.hair, 1.22); c.lineWidth = 2;
    for (const [cx, cy, r] of [[282, 128, 10], [312, 116, 11], [344, 120, 10], [364, 140, 9]]) {
      c.beginPath(); c.arc(cx, cy, r, 0.4, 2.7); c.stroke();
    }
  } else if (o.hs === "quiff") {
    svgOn(c, "M 254 196 C 248 142 268 96 318 90 C 356 86 388 112 386 196 C 380 162 368 140 348 134 C 324 144 288 136 270 152 C 262 162 258 178 254 196 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
    c.strokeStyle = "rgba(255,255,255,.14)"; c.lineWidth = 3;
    c.beginPath(); c.moveTo(278, 114); c.quadraticCurveTo(318, 96, 362, 114); c.stroke();
  } else {
    svgOn(c, "M 254 196 C 248 134 282 100 320 100 C 360 100 392 134 386 196 C 378 160 362 140 336 136 C 310 134 274 146 254 196 Z");
    fillStrokeOn(c, o.hair, hd, 1.5);
  }
}

function drawShoulderHair(c, o) {
  const hd = shade(o.hair, 0.64);
  if (o.hs === "long") {
    svgOn(c, "M 250 264 C 244 294 248 326 266 346 C 276 330 278 298 274 268 Z");
    fillStrokeOn(c, o.hair, hd, 1.3);
    svgOn(c, "M 390 264 C 396 294 392 326 374 346 C 364 330 362 298 366 268 Z");
    fillStrokeOn(c, o.hair, hd, 1.3);
  } else if (o.hs === "braid") {
    for (let k = 0; k < 5; k++) {
      const bx = 264 - k * 3, by = 264 + k * 19;
      c.beginPath(); c.ellipse(bx, by, 12 - k * 0.8, 13, 0.18, 0, 7);
      fillStrokeOn(c, o.hair, hd, 1.4);
    }
    c.fillStyle = o.top || "#ff7a1a"; c.beginPath(); c.ellipse(250, 352, 8, 5, 0.2, 0, 7); c.fill();
  }
}

function drawLegs(c, o) {
  for (const side of [-1, 1]) {
    const hx = 320 + side * 25, kx = hx + side * 7, ax = kx + side * 3;
    seamlessBentTube(c, hx, 470, kx, 585, ax, 660, 23, 20.5, 17.5, o.pants, shade(o.pants, 0.6));
    c.strokeStyle = shade(o.pants, 0.8); c.lineWidth = 1.6; c.beginPath(); c.moveTo(hx, 540); c.lineTo(ax, 650); c.stroke();
    const x0 = side > 0 ? ax - 14 : ax - 34; rr(c, x0, 650, 48, 20, 9); fillStrokeOn(c, o.shoes, shade(o.shoes, 0.55), 1.8);
    c.fillStyle = "rgba(255,255,255,.18)"; rr(c, x0 + 8, 654, 22, 5, 2.5); c.fill();
    c.fillStyle = "rgba(0,0,0,.35)"; c.fillRect(x0 + 2, 665, 44, 4);
  }
}

function drawNeck(c, o) {
  svgOn(c, "M 298 236 L 342 236 L 347 302 L 293 302 Z");
  fillStrokeOn(c, shade(o.skin, 0.94), null);
  c.fillStyle = "rgba(0,0,0,.15)"; c.beginPath(); c.ellipse(320, 264, 30, 12, 0, 0, 7); c.fill();
}

function drawTorso(c, o, br) {
  const gr = c.createLinearGradient(236, 0, 404, 0); gr.addColorStop(0, shade(o.top, 0.88)); gr.addColorStop(0.5, shade(o.top, 1.06)); gr.addColorStop(1, shade(o.top, 0.86));
  // Smooth organic shoulder-to-hip silhouette (no protruding shoulder-ball cut seams!)
  const body = `M 262 ${288 + br} C 242 ${292 + br} 236 314 238 338 C 240 404 250 452 246 488 L 394 488 C 390 452 400 404 402 338 C 404 314 398 ${292 + br} 378 ${288 + br} Z`;
  svgOn(c, body); fillStrokeOn(c, gr, shade(o.top, 0.55), 2.2);
  if (o.suit) {
    svgOn(c, `M 296 ${288 + br} L 344 ${288 + br} L 320 364 Z`); fillStrokeOn(c, o.under, shade(o.under, 0.82), 1.4);
    if (o.tie) {
      svgOn(c, "M 311 300 L 329 300 L 326 316 L 314 316 Z"); fillStrokeOn(c, o.tie, shade(o.tie, 0.65), 1.4);
      svgOn(c, "M 313 316 L 327 316 L 337 432 L 320 452 L 303 432 Z"); fillStrokeOn(c, o.tie, shade(o.tie, 0.65), 1.4);
      c.strokeStyle = shade(o.tie, 1.25); c.lineWidth = 2; c.beginPath(); c.moveTo(317, 326); c.lineTo(312, 424); c.stroke();
    }
    if (o.pearls) { for (let k = 0; k < 9; k++) { const a = (k / 8) * Math.PI, px = 294 + 52 * (k / 8), py = 300 + br + Math.sin(a) * 34; c.beginPath(); c.arc(px, py, 3.4, 0, 7); fillStrokeOn(c, "#f6f1e8", "#cfc6b6", 1); } }
    svgOn(c, `M 272 ${291 + br} L 298 ${288 + br} L 324 366 L 288 400 Z`); fillStrokeOn(c, o.top2, shade(o.top, 0.5), 1.6);
    svgOn(c, `M 368 ${291 + br} L 342 ${288 + br} L 316 366 L 352 400 Z`); fillStrokeOn(c, o.top2, shade(o.top, 0.5), 1.6);
    c.strokeStyle = "rgba(0,0,0,.24)"; c.lineWidth = 2.4; c.beginPath(); c.moveTo(320, 410); c.lineTo(320, 488); c.stroke();
    c.fillStyle = "#101014"; for (const by of [440, 470]) { c.beginPath(); c.arc(331, by, 5, 0, 7); c.fill(); }
    svgOn(c, "M 352 352 L 374 349 L 374 361 L 352 364 Z"); fillStrokeOn(c, "#ffffff", "rgba(0,0,0,.18)", 1);
    c.strokeStyle = "rgba(0,0,0,.12)"; c.lineWidth = 1.8; c.beginPath(); c.moveTo(264, 420); c.quadraticCurveTo(300, 432, 316, 482); c.moveTo(376, 420); c.quadraticCurveTo(340, 432, 324, 482); c.stroke();
  } else {
    c.strokeStyle = shade(o.top, 0.62); c.lineWidth = 2.6; c.beginPath(); c.arc(320, 294 + br, 22, 0.1 * Math.PI, 0.9 * Math.PI); c.stroke();
    if (o.hat === "cap") { c.fillStyle = "#ffffff"; c.fillRect(240, 330, 160, 7); c.fillRect(240, 346, 160, 4); }
    else { c.strokeStyle = "rgba(0,0,0,.22)"; c.lineWidth = 1.8; c.beginPath(); c.moveTo(320, 316); c.lineTo(320, 484); c.stroke(); c.fillStyle = "rgba(0,0,0,.32)"; for (const by of [340, 390, 440]) { c.beginPath(); c.arc(320, by, 3.2, 0, 7); c.fill(); } }
  }
}

function drawHead(c, o, open, amp, t, yw, mouthScale) {
  const sk = o.skin, skD = shade(sk, 0.82), hairD = shade(o.hair, 0.65), gx = yw * 4, mth = 238;
  c.save(); c.translate(320 + yw * 6, 0); c.scale(1 - 0.05 * yw, 1); c.translate(-320, 0);
  for (const ex of [259, 381]) { c.beginPath(); c.ellipse(ex, 196, 8.5, 13.5, 0, 0, 7); fillStrokeOn(c, sk, skD, 1.6); c.beginPath(); c.ellipse(ex + (ex < 320 ? 1 : -1), 197, 3.8, 7.5, 0, 0, 7); c.fillStyle = shade(sk, 0.87); c.fill(); }
  if (o.f) { for (const ex of [259, 381]) { c.beginPath(); c.arc(ex, 214, 3.5, 0, 7); fillStrokeOn(c, "#e5c25b", "#a98a2c", 1); } }

  // Softer natural human face & jawline contour
  const FACE = "M 320 116 C 366 116 384 152 381 194 C 378 234 356 266 320 272 C 284 266 262 234 259 194 C 256 152 274 116 320 116 Z";
  const fg = c.createRadialGradient(314, 174, 14, 320, 198, 108); fg.addColorStop(0, shade(sk, 1.12)); fg.addColorStop(0.7, sk); fg.addColorStop(1, shade(sk, 0.94));
  svgOn(c, FACE); fillStrokeOn(c, fg, skD, 1.6);

  if (o.beard) {
    svgOn(c, "M 262 206 C 264 246 286 272 320 275 C 354 272 376 246 378 206 C 368 232 348 248 320 248 C 292 248 272 232 262 206 Z");
    fillStrokeOn(c, shade(o.hair, 0.9), hairD, 1);
  }
  c.fillStyle = o.f ? "rgba(224,96,104,.16)" : "rgba(210,100,90,.10)";
  for (const cx of [284, 356]) { c.beginPath(); c.ellipse(cx, 222, 16, 9, 0, 0, 7); c.fill(); }
  if (o.bindi) { c.beginPath(); c.arc(320, 165, 3.2, 0, 7); c.fillStyle = o.bindi; c.fill(); }

  // Expressive human eyes with natural iris & blink
  const blink = t % 4.2 < 0.14;
  for (const ex of [296, 344]) {
    const eye = `M ${ex - 13} 188 Q ${ex} 175 ${ex + 13} 188 Q ${ex} 198 ${ex - 13} 188 Z`;
    if (blink) {
      c.strokeStyle = hairD; c.lineWidth = 2.8; c.beginPath(); c.moveTo(ex - 13, 188); c.quadraticCurveTo(ex, 195, ex + 13, 188); c.stroke();
    } else {
      svgOn(c, eye); c.fillStyle = "#fbfbf9"; c.fill(); c.save(); svgOn(c, eye); c.clip();
      c.beginPath(); c.arc(ex + gx, 188, 6.8, 0, 7); c.fillStyle = o.f ? "#492b1a" : "#3a2417"; c.fill();
      c.beginPath(); c.arc(ex + gx, 188, 4.4, 0, 7); c.fillStyle = o.f ? "#694129" : "#563724"; c.fill();
      c.beginPath(); c.arc(ex + gx, 188, 2.8, 0, 7); c.fillStyle = "#100a08"; c.fill();
      c.beginPath(); c.arc(ex + gx - 2, 185.5, 1.7, 0, 7); c.fillStyle = "#fff"; c.fill(); c.restore();
      c.strokeStyle = hairD; c.lineWidth = 2.6; c.beginPath(); c.moveTo(ex - 13, 188); c.quadraticCurveTo(ex, 175, ex + 13, 188); c.stroke();
      if (o.f) { c.lineWidth = 1.6; const s = ex < 320 ? -1 : 1; for (let k = 0; k < 2; k++) { c.beginPath(); c.moveTo(ex + s * (10 + k * 2), 182 + k * 2); c.lineTo(ex + s * (14 + k * 2), 178 + k * 2); c.stroke(); } }
    }
    c.strokeStyle = o.hair === "#a3a3a8" || o.hair === "#9ea2aa" ? "#6e6e74" : o.hair;
    c.lineWidth = o.f ? 3.2 : 4.8; c.lineCap = "round"; c.beginPath(); c.moveTo(ex - 15, 170 - amp * 3); c.quadraticCurveTo(ex, 163 - amp * 4.5, ex + 15, 169 - amp * 3); c.stroke();
  }

  // Soft natural nose (subtle shading instead of harsh heavy line)
  c.strokeStyle = shade(sk, 0.78); c.lineWidth = 2.2;
  c.beginPath(); c.moveTo(320, 193); c.quadraticCurveTo(314, 211, 311, 216); c.quadraticCurveTo(320, 222, 329, 216); c.stroke();
  c.fillStyle = "rgba(0,0,0,.18)"; for (const nx of [314, 326]) { c.beginPath(); c.ellipse(nx, 218, 2.1, 1.3, 0, 0, 7); c.fill(); }

  // Improved soft natural lips & smooth speech opening
  const oh = Math.min(open * 15 * (mouthScale || 1), 21), lipC = o.lip, lipD = shade(o.lip, 0.78), lipL = shade(o.lip, 1.12);
  const mx0 = 302, mx1 = 338, my0 = mth;
  if (oh > 1.1) {
    svgOn(c, `M ${mx0} ${my0} Q 320 ${my0 - 2} ${mx1} ${my0} Q 320 ${my0 + oh * 1.85} ${mx0} ${my0} Z`);
    c.fillStyle = "#481118"; c.fill();
    c.save(); c.clip();
    c.fillStyle = "#f7f5f2";
    c.beginPath(); c.ellipse(320, my0 + 1, 16, Math.min(oh * 0.42, 6), 0, 0, Math.PI * 2); c.fill();
    c.fillStyle = "#c95b63";
    c.beginPath(); c.ellipse(320, my0 + oh * 1.35, 11, oh * 0.45, 0, 0, Math.PI * 2); c.fill();
    c.restore();
  }
  const ug = c.createLinearGradient(320, my0 - 8, 320, my0 + 2); ug.addColorStop(0, lipC); ug.addColorStop(1, lipD);
  svgOn(c, `M ${mx0} ${my0} Q 312 ${my0 - 7} 320 ${my0 - 4.5} Q 328 ${my0 - 7} ${mx1} ${my0} Q 320 ${my0 + 1.5} ${mx0} ${my0} Z`);
  fillStrokeOn(c, ug, lipD, 0.9);
  const lg = c.createLinearGradient(320, my0, 320, my0 + oh * 1.7 + 12); lg.addColorStop(0, lipL); lg.addColorStop(1, lipC);
  svgOn(c, `M ${mx0} ${my0} Q 320 ${my0 + oh * 1.7 + 1.5} ${mx1} ${my0} Q 320 ${my0 + oh * 1.7 + 12.5} ${mx0} ${my0} Z`);
  fillStrokeOn(c, lg, lipD, 0.9);
  if (oh <= 1.1) {
    c.strokeStyle = "rgba(85,28,34,.42)"; c.lineWidth = 1.4;
    c.beginPath(); c.moveTo(mx0 - 1, my0 - 0.5); c.quadraticCurveTo(320, my0 + 2.5, mx1 + 1, my0 - 0.5); c.stroke();
  }

  if (o.stache) { svgOn(c, `M 292 ${my0 - 6} Q 306 ${my0 - 19} 320 ${my0 - 12} Q 334 ${my0 - 19} 348 ${my0 - 6} Q 334 ${my0 - 6} 320 ${my0 - 7} Q 306 ${my0 - 6} 292 ${my0 - 6} Z`); fillStrokeOn(c, o.hair, hairD, 1.3); }
  drawFrontHair(c, o);
  if (o.glasses) {
    c.strokeStyle = o.glasses; c.lineWidth = 2.8; for (const ex of [296, 344]) { rr(c, ex - 19, 173, 38, 28, 11); c.fillStyle = "rgba(190,215,255,.13)"; c.fill(); c.stroke(); }
    c.beginPath(); c.moveTo(315, 185); c.quadraticCurveTo(320, 181, 325, 185); c.moveTo(277, 185); c.lineTo(259, 182); c.moveTo(363, 185); c.lineTo(381, 182); c.stroke();
  }
  if (o.hat === "straw") { svgOn(c, "M 214 128 C 214 110 426 110 426 128 C 426 146 214 146 214 128 Z"); fillStrokeOn(c, "#e9c36a", "#b88f2c", 2.5); svgOn(c, "M 262 126 C 262 66 378 66 378 126 Z"); fillStrokeOn(c, "#e9c36a", "#b88f2c", 2.5); c.fillStyle = "#8a5a2b"; c.fillRect(264, 108, 112, 9); }
  if (o.hat === "cap") { svgOn(c, "M 256 138 C 256 78 384 78 384 138 Z"); fillStrokeOn(c, "#4aa3ff", "#1f4fa0", 2.5); svgOn(c, "M 250 138 C 280 150 360 150 390 138 C 392 146 380 158 320 158 C 262 158 248 146 250 138 Z"); fillStrokeOn(c, "#2f7fd8", "#1f4fa0", 2.5); c.beginPath(); c.arc(320, 84, 4.5, 0, 7); c.fillStyle = "#1f4fa0"; c.fill(); }
  c.restore();
}

function arm(side, sx, sy, tx, ty, o, device) {
  const dx = side * (tx - sx), dy = ty - sy;
  const bend = (d) => Math.acos(lim((ARM1 * ARM1 + d * d - ARM2 * ARM2) / (2 * ARM1 * d), -1, 1));
  let a = lim(Math.atan2(dy, dx), -0.2, 1.5), d = lim(Math.hypot(dx, dy), 150, 200);
  for (let n = 0; n < 80 && Math.cos(a + bend(d)) * ARM1 < 20; n++) { if (d < 199) d += 3; else a -= 0.03; }
  const ea = a + bend(d);
  const ex = sx + side * Math.cos(ea) * ARM1, ey = sy + Math.sin(ea) * ARM1, wx = sx + side * Math.cos(a) * d, wy = sy + Math.sin(a) * d;
  const fl = Math.hypot(wx - ex, wy - ey) || 1, ux = (wx - ex) / fl, uy = (wy - ey) / fl;
  // ONE continuous seamless sleeve path from shoulder -> elbow -> wrist (zero elbow joint cut!)
  seamlessBentTube(ctx, sx, sy, ex, ey, wx, wy, 21, 17.5, 13, o.top, shade(o.top, 0.55));
  if (o.cuff) {
    ctx.strokeStyle = o.cuff; ctx.lineWidth = 7; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(wx - uy * 8, wy + ux * 8); ctx.lineTo(wx + uy * 8, wy - ux * 8); ctx.stroke();
  }
  const hx = wx + ux * 10, hy = wy + uy * 10;
  hand(ctx, hx, hy, ux, uy, side, o, !!device);
  return { x: hx + ux * 43, y: hy + uy * 43 };
}

/* ================= optional custom photo head support ================= */
function patchColor(im, px, py) {
  const c = document.createElement("canvas"); c.width = c.height = 1; const x = c.getContext("2d");
  const sx = lim(px - 4, 0, Math.max(0, im.width - 8)), sy = lim(py - 4, 0, Math.max(0, im.height - 8));
  x.drawImage(im, sx, sy, Math.min(8, im.width), Math.min(8, im.height), 0, 0, 1, 1);
  return Array.from(x.getImageData(0, 0, 1, 1).data).slice(0, 3);
}
function samplePhotoSkin(im, fm) {
  try {
    const w = fm.w, ps = [[0, 0.55], [-0.7, -0.1], [0.7, -0.1], [0, -0.45], [-0.4, 0.35]].map(([dx, dy]) => patchColor(im, fm.x + dx * w, fm.y + dy * w));
    const med = (i) => ps.map((p) => p[i]).sort((x, y) => x - y)[2], d = [med(0), med(1), med(2)];
    customFace.skin = `#${d.map((v) => lim(v, 30, 245).toString(16).padStart(2, "0")).join("")}`;
    const cs = [patchColor(im, 6, 6), patchColor(im, im.width - 6, 6), patchColor(im, 6, im.height - 6), patchColor(im, im.width - 6, im.height - 6)];
    customFace.bgRGB = [0, 1, 2].map((i) => cs.reduce((s, v) => s + v[i], 0) / 4);
  } catch (_) {}
}
function makePhotoCut() {
  const im = customFace.img, fm = customFace.fm; if (!im || !fm) return null;
  const w = fm.w, x0 = fm.x - 2.3 * w, y0 = fm.y - 3.1 * w, cw = 4.6 * w, ch = 4.4 * w;
  const bgRem = $("bgrem") ? $("bgrem").checked : true;
  const key = [x0 | 0, y0 | 0, cw | 0, bgRem, customFace.bgRGB.join()].join();
  if (key === customFace.cutKey && customFace.cut) return customFace.cut;
  customFace.cutKey = key;
  const Nx = 320, Ny = Math.round((Nx * ch) / cw), c = document.createElement("canvas"); c.width = Nx; c.height = Ny; const x = c.getContext("2d");
  x.drawImage(im, x0, y0, cw, ch, 0, 0, Nx, Ny);
  try {
    const id = x.getImageData(0, 0, Nx, Ny), d = id.data;
    if (bgRem) {
      const T2 = 46 * 46, isBg = new Uint8Array(Nx * Ny), q = new Int32Array(Nx * Ny), bg = customFace.bgRGB; let h = 0, t = 0;
      const near = (i) => { if (d[i * 4 + 3] < 10) return false; const dr = d[i * 4] - bg[0], dg = d[i * 4 + 1] - bg[1], db = d[i * 4 + 2] - bg[2]; return dr * dr + dg * dg + db * db < T2; };
      const push = (i) => { if (!isBg[i] && near(i)) { isBg[i] = 1; q[t++] = i; } };
      for (let k = 0; k < Nx; k++) { push(k); push((Ny - 1) * Nx + k); }
      for (let k = 0; k < Ny; k++) { push(k * Nx); push(k * Nx + Nx - 1); }
      while (h < t) { const i = q[h++], px = i % Nx, py = (i / Nx) | 0; if (px > 0) push(i - 1); if (px < Nx - 1) push(i + 1); if (py > 0) push(i - Nx); if (py < Ny - 1) push(i + Nx); }
      for (let i = 0; i < Nx * Ny; i++) if (isBg[i]) d[i * 4 + 3] = 0;
    }
    for (let py = 0; py < Ny; py++) for (let px = 0; px < Nx; px++) {
      const nx = (px / Nx - 0.5) * 2, ny = (py / Ny - 0.5) * 2;
      const fade = bgRem ? lim((1.06 - Math.hypot(nx * 0.92, ny * 0.88)) / 0.18, 0, 1) : lim((1 - Math.hypot(nx, ny)) / 0.22, 0, 1);
      d[(py * Nx + px) * 4 + 3] *= fade;
    }
    x.putImageData(id, 0, 0);
  } catch (_) {}
  return (customFace.cut = { canvas: c, cw, ch, mx: ((fm.x - x0) / cw) * Nx, my: ((fm.y - y0) / ch) * Ny, mw: (fm.w / cw) * Nx });
}
function drawPhotoHead(c, open, yw) {
  const cut = makePhotoCut(); if (!cut) return;
  const fsz = $("fsize") ? +$("fsize").value : 1;
  const dw = 158 * fsz, dh = (dw * cut.ch) / cut.cw;
  const dx = 320 - dw * (cut.mx / cut.canvas.width), dy = 240 - dh * (cut.my / cut.canvas.height);
  c.save(); c.translate(320 + yw * 6, 0); c.scale(1 - 0.05 * yw, 1); c.translate(-320, 0);
  c.drawImage(cut.canvas, dx, dy, dw, dh);
  const oh = Math.min(open * 14 * +$("tstrength").value, 18);
  if (oh > 1.2) {
    const mx = 320, my = 240, mw = Math.max(16, (cut.mw / cut.canvas.width) * dw * 0.55);
    c.beginPath(); c.moveTo(mx - mw, my); c.quadraticCurveTo(mx, my - 2, mx + mw, my); c.quadraticCurveTo(mx, my + 2 * oh, mx - mw, my); c.closePath();
    c.fillStyle = "#3a0e14"; c.fill();
    c.save(); c.clip(); c.fillStyle = "#f4f4f4"; c.fillRect(mx - mw, my - 1, mw * 2, Math.min(oh * 0.45, 6)); c.restore();
  }
  c.restore();
}
function drawPhotoPreview() {
  const fcv = $("fcv"); if (!fcv || !customFace.img) return;
  const fc = fcv.getContext("2d"), im = customFace.img;
  const s = Math.min(fcv.width / im.width, fcv.height / im.height), dw = im.width * s, dh = im.height * s, ox = (fcv.width - dw) / 2, oy = (fcv.height - dh) / 2;
  fc.clearRect(0, 0, fcv.width, fcv.height); fc.drawImage(im, ox, oy, dw, dh);
  if (customFace.fm) {
    const fm = customFace.fm;
    fc.strokeStyle = "#ff7a1a"; fc.lineWidth = 2;
    fc.beginPath(); fc.arc(ox + fm.x * s, oy + fm.y * s, Math.max(4, fm.w * s * 0.5), 0, 7); fc.stroke();
  }
  customFace.marks.forEach((m) => { fc.fillStyle = "#ff7a1a"; fc.beginPath(); fc.arc(ox + m.x * s, oy + m.y * s, 4, 0, 7); fc.fill(); });
}

/* ================= portrait thumbnails + face gallery ================= */
function renderPortrait(o) {
  const c = document.createElement("canvas"); c.width = c.height = 160; const x = c.getContext("2d");
  const bg = x.createLinearGradient(0, 0, 160, 160); bg.addColorStop(0, "#24345a"); bg.addColorStop(1, "#131c36");
  x.fillStyle = bg; x.fillRect(0, 0, 160, 160);
  x.save(); x.translate(80 - 320 * 0.62, 160 - 348 * 0.62); x.scale(0.62, 0.62); x.lineCap = "round"; x.lineJoin = "round";
  drawBackHair(x, o); drawNeck(x, o); drawTorso(x, o, 0); drawHead(x, o, 0.05, 0, 1.2, 0, 1); drawShoulderHair(x, o);
  x.restore();
  return c.toDataURL("image/png");
}

function selectFace(id) {
  activeFaceId = id;
  if (L.state === "done") L.state = "idle";
  document.querySelectorAll(".face-card").forEach((b) => b.classList.toggle("active", b.dataset.face === id));
  const cfBox = $("customFaceBox");
  if (id === "custom") {
    if (cfBox) cfBox.hidden = !customFace.img;
    if ($("tmsg") && L.state === "idle") { $("tmsg").className = ""; $("tmsg").textContent = "Custom photo face selected. Press 'Generate & Start lesson video'."; }
    return;
  }
  if (cfBox) cfBox.hidden = true;
  const f = currentFace();
  if ($("tone") && $("tone").value !== f.tone) {
    $("tone").value = f.tone;
    if (window.Studio && window.Studio.invalidateLesson) window.Studio.invalidateLesson();
  }
  if ($("tmsg") && L.state === "idle") {
    $("tmsg").className = "";
    $("tmsg").textContent = `Selected ${f.name} (${f.role}). Press "Generate & Start lesson video" to create the video with this face.`;
  }
}

function buildFaceGalleries() {
  FACES.forEach((f) => { f.thumb = renderPortrait(f); });
  ["faceGrid", "tfaceGrid"].forEach((gid) => {
    const box = $(gid); if (!box) return;
    box.innerHTML = "";
    FACES.forEach((f) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "face-card"; b.dataset.face = f.id;
      const im = document.createElement("img"); im.src = f.thumb; im.alt = f.name;
      const nm = document.createElement("span"); nm.textContent = f.name;
      const rl = document.createElement("small"); rl.textContent = f.role;
      b.append(im, nm, rl);
      b.onclick = () => selectFace(f.id);
      box.append(b);
    });
    const up = document.createElement("button"); up.type = "button"; up.className = "face-card"; up.dataset.face = "custom";
    const ic = document.createElement("div"); ic.className = "face-up"; ic.textContent = "+";
    const nm = document.createElement("span"); nm.textContent = "Your Photo";
    const rl = document.createElement("small"); rl.textContent = "Upload face";
    up.append(ic, nm, rl);
    up.onclick = () => {
      if (customFace.img && activeFaceId !== "custom") selectFace("custom");
      else if ($("faceFile")) $("faceFile").click();
    };
    box.append(up);
  });
  selectFace(activeFaceId);
}

if ($("faceFile")) {
  $("faceFile").onchange = () => {
    const f = $("faceFile").files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      const im = new Image();
      im.onload = () => {
        customFace.img = im; customFace.marks = []; customFace.cut = null;
        customFace.fm = { x: im.width * 0.5, y: im.height * 0.62, w: im.width * 0.18 };
        samplePhotoSkin(im, customFace.fm);
        activeFaceId = "custom";
        document.querySelectorAll('.face-card[data-face="custom"]').forEach((card) => {
          const old = card.querySelector(".face-up, img");
          const ti = document.createElement("img"); ti.src = rd.result; ti.alt = "Your photo";
          if (old) old.replaceWith(ti);
        });
        selectFace("custom"); drawPhotoPreview();
      };
      im.src = rd.result;
    };
    rd.readAsDataURL(f); $("faceFile").value = "";
  };
}
if ($("changePhoto")) $("changePhoto").onclick = () => { if ($("faceFile")) $("faceFile").click(); };
if ($("fcv")) {
  $("fcv").onclick = (ev) => {
    if (!customFace.img) return;
    const r = $("fcv").getBoundingClientRect(), im = customFace.img;
    const s = Math.min($("fcv").width / im.width, $("fcv").height / im.height), dw = im.width * s, dh = im.height * s, ox = ($("fcv").width - dw) / 2, oy = ($("fcv").height - dh) / 2;
    const cx = ((ev.clientX - r.left) * $("fcv").width) / r.width, cy = ((ev.clientY - r.top) * $("fcv").height) / r.height;
    const ix = lim((cx - ox) / s, 0, im.width), iy = lim((cy - oy) / s, 0, im.height);
    if (customFace.marks.length >= 2) customFace.marks = [];
    customFace.marks.push({ x: ix, y: iy });
    if (customFace.marks.length === 2) {
      const [a, b] = customFace.marks;
      customFace.fm = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, w: Math.max(12, Math.hypot(b.x - a.x, b.y - a.y)) };
      customFace.cut = null; samplePhotoSkin(im, customFace.fm);
    }
    drawPhotoPreview();
  };
}
if ($("resetMouth")) $("resetMouth").onclick = () => { if (!customFace.img) return; customFace.marks = []; customFace.fm = { x: customFace.img.width * 0.5, y: customFace.img.height * 0.62, w: customFace.img.width * 0.18 }; customFace.cut = null; drawPhotoPreview(); };
if ($("bgrem")) $("bgrem").onchange = () => { customFace.cut = null; };

/* ================= full-body figure + laser pointer ================= */
function wpIndex() {
  const W = (L.wps[L.i] || []).length, P = L.parts.length;
  return !W ? -1 : P === W ? L.part : Math.round((L.part * (W - 1)) / Math.max(P - 1, 1));
}
function pointerAt(w, pf) {
  const ls = w.lines || []; if (!ls.length) return { x: w.x + w.w * pf, y: w.y + w.h * 0.6, line: w };
  const tot = ls.reduce((s, l) => s + l.n, 0) || 1; let c = pf * tot, i = 0;
  while (i < ls.length - 1 && c > ls[i].n) { c -= ls[i].n; i++; }
  const l = ls[i]; return { x: l.x + l.w * lim(c / (l.n || 1), 0, 1), y: l.y + l.h * 0.58, line: l };
}

function slideView() {
  const z = lim(($("tzoom") ? +$("tzoom").value : 1.06) || 1.06, 1.0, 1.4);
  const sw = 1280 / z, sh = 720 / z;
  const sx = (1280 - sw) / 2, sy = (720 - sh) / 2;
  return { sx, sy, sw, sh, toX: (px) => BX + ((px - sx) / sw) * BW, toY: (py) => BY + ((py - sy) / sh) * BH, sc: BW / sw };
}

function drawFigure(open, amp, t, activeTarget) {
  const mv = +$("tmove").value, isCustom = activeFaceId === "custom" && customFace.img;
  const base = currentFace();
  const o = isCustom ? Object.assign({}, base, { skin: customFace.skin, hs: "none" }) : base;
  const g = lim(gs * 2.2, 0, 1), br = Math.sin(t * 1.6) * 2;
  const sway = Math.sin(t * 0.8) * 2 * (0.3 + g) * mv, ox = FX0 + sway * FS;
  let read = null, target = null;
  if (L.state === "teaching" && activeTarget) {
    const tx = activeTarget.x, ty = activeTarget.y;
    const lx = (tx - ox) / FS, ly = (ty - FY0) / FS, dx = lx - 378, dy = ly - 298, dl = Math.hypot(dx, dy) || 1;
    read = { x: 378 + (dx / dl) * 158, y: 298 + (dy / dl) * 158, look: 1 };
    target = activeTarget;
  }
  updateArms(t, audioOn && !read, mv, read);
  const headRot = (Math.sin(t * 1.1) * 0.03 * (0.4 + g) + (amp - 0.3) * 0.02 + yaw * 0.05) * mv;
  const headBob = amp * 2 * mv;

  ctx.save(); ctx.translate(ox, FY0); ctx.scale(FS, FS); ctx.lineCap = "round"; ctx.lineJoin = "round";
  if (!isCustom) {
    ctx.save(); ctx.translate(320, 268); ctx.rotate(headRot); ctx.translate(-320, -268 + headBob);
    ctx.translate(320 + yaw * 6, 0); ctx.scale(1 - 0.05 * yaw, 1); ctx.translate(-320, 0);
    drawBackHair(ctx, o);
    ctx.restore();
  }
  drawLegs(ctx, o); drawNeck(ctx, o); drawTorso(ctx, o, br);
  const em = arm(1, 376, 304 + br, arms.rx, arms.ry, o, !!target); arm(-1, 264, 304 + br, arms.lx, arms.ly, o, false);
  ctx.save(); ctx.translate(320, 268); ctx.rotate(headRot); ctx.translate(-320, -268 + headBob);
  if (isCustom) drawPhotoHead(ctx, open, yaw);
  else {
    drawHead(ctx, o, open, amp, t, yaw, +$("tstrength").value);
    ctx.save(); ctx.translate(320 + yaw * 6, 0); ctx.scale(1 - 0.05 * yaw, 1); ctx.translate(-320, 0);
    drawShoulderHair(ctx, o);
    ctx.restore();
  }
  ctx.restore(); ctx.restore();
  if (target) {
    const ex = ox + em.x * FS, ey = FY0 + em.y * FS;
    ctx.save(); ctx.strokeStyle = "rgba(255,50,50,.52)"; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.moveTo(ex, ey); ctx.lineTo(target.x, target.y); ctx.stroke();
    const gr = ctx.createRadialGradient(target.x, target.y, 0, target.x, target.y, 14); gr.addColorStop(0, "rgba(255,60,60,1)"); gr.addColorStop(1, "rgba(255,60,60,0)");
    ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(target.x, target.y, 14, 0, Math.PI * 2); ctx.fill(); ctx.restore();
  }
}

/* ================= the screen: slide, question card, results ================= */
function drawQuiz() {
  const q = L.q; ctx.fillStyle = "rgba(8,14,34,.88)"; ctx.fillRect(BX, BY, BW, BH);
  const cx = BX + 22, cy = BY + 18, cw = BW - 44; ctx.fillStyle = "#ffffff"; rr(ctx, cx, cy, cw, BH - 36, 16); ctx.fill();
  ctx.textBaseline = "top"; ctx.textAlign = "left"; ctx.fillStyle = "#6a7388"; ctx.font = `700 17px ${UIF}`; ctx.fillText(`QUESTION ${L.i + 1} OF ${L.n}`, cx + 24, cy + 18);
  ctx.fillStyle = "#14213d"; ctx.font = `700 26px ${UIF}`; const ql = wrap(ctx, q.question, cw - 48).slice(0, 3); ql.forEach((ln, k) => ctx.fillText(ln, cx + 24, cy + 48 + k * 34));
  const oy = cy + 56 + ql.length * 34 + 10, oh = 54, gap = 11; L.opt = [];
  q.options.forEach((txt, k) => {
    const y = oy + k * (oh + gap), wrong = L.wrong.includes(k), right = L.revealed && k === q.answer, hov = L.state === "answering" && L.hover === k && !wrong;
    ctx.fillStyle = right ? "#d4f3dc" : wrong ? "#fbdcdc" : hov ? "#e6eeff" : "#f3f5fa"; rr(ctx, cx + 24, y, cw - 48, oh, 11); ctx.fill();
    ctx.strokeStyle = right ? "#2e9d4f" : wrong ? "#d34c4c" : hov ? "#4a76e8" : "#d5dbe8"; ctx.lineWidth = 2.5; ctx.stroke();
    ctx.fillStyle = right ? "#2e9d4f" : wrong ? "#d34c4c" : "#2b3a67"; ctx.beginPath(); ctx.arc(cx + 56, y + oh / 2, 16, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = `700 18px ${UIF}`; ctx.textAlign = "center"; ctx.fillText("ABCD"[k], cx + 56, y + oh / 2 - 11); ctx.textAlign = "left";
    ctx.fillStyle = "#14213d"; ctx.font = `500 22px ${UIF}`; let tt = txt; while (ctx.measureText(tt).width > cw - 130 && tt.length > 4) tt = tt.slice(0, -2); ctx.fillText(tt === txt ? tt : tt + "…", cx + 86, y + oh / 2 - 13);
    L.opt[k] = { x: cx + 24, y, w: cw - 48, h: oh };
  });
}
function drawResult() {
  ctx.fillStyle = "#f7f3ea"; ctx.fillRect(BX, BY, BW, BH); ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillStyle = "#2b3a67"; ctx.font = `800 44px ${UIF}`; ctx.fillText("Lesson complete! 🎉", BX + BW / 2, BY + BH / 2 - 58);
  ctx.fillStyle = "#14213d"; ctx.font = `600 27px ${UIF}`; ctx.fillText(`You answered ${L.score} of ${L.n} questions correctly`, BX + BW / 2, BY + BH / 2 + 4); ctx.fillText("on the first try.", BX + BW / 2, BY + BH / 2 + 40);
  ctx.fillStyle = "#6a7388"; ctx.font = `500 21px ${UIF}`; ctx.fillText("Press “Generate & Start lesson video” to play again.", BX + BW / 2, BY + BH / 2 + 96); ctx.textAlign = "left";
}
function ensureClips(spokenSlides) {
  if (!window.Studio || !window.Explain) return Promise.resolve([]);
  const d = window.Studio.lessonData();
  if (!d.points || !d.points.length) return Promise.resolve([]);
  const topic = (d.points[0] && d.points[0][0] && d.points[0][0].text) || "";
  const slides = spokenSlides || d.points.map((sl) => sl.map((p) => p.text));
  const key = JSON.stringify([topic, slides]);
  if (clipCache.has(key)) return clipCache.get(key);
  const p = fetch("/explain_clips", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slides, topic }),
  })
    .then((r) => (r.ok ? r.json() : null))
    .then((res) => {
      const cls = (res && res.slides) || [];
      L.clips = cls;
      cls.flat().forEach((c) => window.Explain.preload && window.Explain.preload(c));
      return cls;
    })
    .catch(() => []);
  clipCache.set(key, p);
  return p;
}

function activeClip() {
  if (!window.Explain) return null;
  const sl = L.clips && L.clips[L.i];
  const clip = (sl && sl[L.part] && sl[L.part].scene) ? sl[L.part] : null;
  if (clip) {
    if (window.Explain.preload) {
      window.Explain.preload(clip);
      if (sl[L.part + 1]) window.Explain.preload(sl[L.part + 1]);
    }
    return clip;
  }
  const d = window.Studio && window.Studio.lessonData();
  const topic = (d && d.points && d.points[0] && d.points[0][0] && d.points[0][0].text) || "";
  const txt = L.parts[L.part] || (d && (d.points[L.i] || [])[L.part]?.text) || "";
  const inf = window.Explain.inferClip(txt, topic);
  if (window.Explain.preload) window.Explain.preload(inf);
  return inf;
}

function caption(text, big) {
  const showBest = bestMode && window.Explain;
  const x = BX, y = BY + BH + 14, w = showBest ? 550 : BW, h = CH - y - 14, fb = L.fb && ["answering", "feedback"].includes(L.state) ? L.fb : null;
  ctx.fillStyle = fb ? (fb.ok ? "rgba(46,157,79,.32)" : "rgba(211,76,76,.32)") : "rgba(255,255,255,.08)"; rr(ctx, x, y, w, h, 14); ctx.fill();
  if (fb) { ctx.strokeStyle = fb.ok ? "#43c46a" : "#e46464"; ctx.lineWidth = 3; ctx.stroke(); }
  ctx.textBaseline = "top"; ctx.textAlign = "left"; ctx.fillStyle = "#f2f5fc";
  const fs = fb ? 24 : big ? (showBest ? 22 : 25) : (showBest ? 20 : 23), t = (fb ? (fb.ok ? "✔  " : "✖  ") : "") + text; ctx.font = `${big || fb ? 700 : 500} ${fs}px ${UIF}`;
  wrap(ctx, t, w - 40).slice(0, 4).forEach((ln, k) => ctx.fillText(ln, x + 20, y + 14 + k * (fs + 8)));
  if (L.n && L.state !== "idle") { ctx.font = `700 15px ${UIF}`; ctx.fillStyle = "#c8a24a"; ctx.textAlign = "right"; ctx.fillText(`Slide ${Math.min(L.i + 1, L.n)} of ${L.n}`, x + w - 16, y + h - 26); ctx.textAlign = "left"; }
}
function drawScene(open, amp, t) {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  const bg = ctx.createLinearGradient(0, 0, 0, CH); bg.addColorStop(0, "#1b2a49"); bg.addColorStop(1, "#0d1730"); ctx.fillStyle = bg; ctx.fillRect(0, 0, CW, CH);
  ctx.strokeStyle = "rgba(245,237,230,.2)"; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(26, 708); ctx.lineTo(1254, 708); ctx.stroke();

  const wi = L.state === "teaching" ? wpIndex() : -1, w = wi >= 0 && L.wps[L.i] ? L.wps[L.i][wi] : null;
  const view = slideView();

  ctx.save(); ctx.beginPath(); ctx.rect(BX, BY, BW, BH); ctx.clip();
  const sl = L.canv[Math.min(L.i, L.canv.length - 1)];
  if (sl) ctx.drawImage(sl, view.sx, view.sy, view.sw, view.sh, BX, BY, BW, BH);
  else { ctx.fillStyle = "#f7f3ea"; ctx.fillRect(BX, BY, BW, BH); }
  let activeTarget = null;
  if (w && w.kind !== "image") {
    const p = pointerAt(w, L.pf), ln = p.line;
    const hx = view.toX(ln.x - 8), hy = view.toY(ln.y - 2), hw = (ln.w + 16) * view.sc, hh = (ln.h + 4) * view.sc;
    ctx.fillStyle = "rgba(255,225,110,.22)"; rr(ctx, hx, hy, hw, hh, 6); ctx.fill();
    ctx.strokeStyle = "#ffd54a"; ctx.lineWidth = 2.5; ctx.stroke();
    const tx = view.toX(p.x), ty = view.toY(p.y);
    laserPos.x += (tx - laserPos.x) * 0.35; laserPos.y += (ty - laserPos.y) * 0.35;
    activeTarget = laserPos;
  } else if (w && w.kind === "image") {
    const tx = view.toX(w.x + w.w * 0.5), ty = view.toY(w.y + w.h * 0.5);
    laserPos.x += (tx - laserPos.x) * 0.25; laserPos.y += (ty - laserPos.y) * 0.25;
    const hx = view.toX(w.x - 4), hy = view.toY(w.y - 4), hw = (w.w + 8) * view.sc, hh = (w.h + 8) * view.sc;
    ctx.strokeStyle = "#ffd54a"; ctx.lineWidth = 3; rr(ctx, hx, hy, hw, hh, 10); ctx.stroke();
    activeTarget = laserPos;
  }
  if (["asking", "answering", "feedback"].includes(L.state) && L.q) drawQuiz();
  if (L.state === "done") drawResult();
  ctx.restore(); ctx.strokeStyle = "#c8a24a"; ctx.lineWidth = 6; ctx.strokeRect(BX - 3, BY - 3, BW + 6, BH + 6);

  let cap = "Choose any teacher face above, then press “Generate & Start lesson video”.";
  if (L.state === "loading") cap = "Preparing the lesson…";
  else if (L.state === "teaching") cap = L.parts[L.part] || "";
  else if (L.state === "asking") cap = "Listen to the question…";
  else if (L.state === "answering") cap = (L.fb ? L.fb.text : "Click the correct answer to go on to the next slide.");
  else if (L.state === "feedback") cap = L.fb ? L.fb.text : "";
  else if (L.state === "done") cap = "Well done! You finished all the slides.";
  caption(cap, L.state === "teaching");
  if (bestMode && window.Explain) {
    if (L.state === "teaching" && activeTarget) {
      const cx = activeTarget.x + (918 - activeTarget.x) * 0.5, cy = 518;
      const p0x = activeTarget.x, p0y = activeTarget.y, p2x = 922, p2y = 508;
      ctx.save();
      ctx.strokeStyle = "rgba(255, 145, 48, 0.24)"; ctx.lineWidth = 7; ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(p0x, p0y); ctx.quadraticCurveTo(cx, cy, p2x, p2y); ctx.stroke();
      ctx.strokeStyle = "#ff9130"; ctx.lineWidth = 2.4; ctx.setLineDash([7, 6]);
      ctx.beginPath(); ctx.moveTo(p0x, p0y); ctx.quadraticCurveTo(cx, cy, p2x, p2y); ctx.stroke();
      ctx.setLineDash([]);
      // Animated energy orb travelling from exact slide text line to explanation animation
      const u = (t * 0.95) % 1, mu = 1 - u;
      const ox = mu * mu * p0x + 2 * mu * u * cx + u * u * p2x;
      const oy = mu * mu * p0y + 2 * mu * u * cy + u * u * p2y;
      ctx.fillStyle = "#ffd54a"; ctx.beginPath(); ctx.arc(ox, oy, 5.2, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#ff9130"; ctx.beginPath(); ctx.arc(p2x, p2y, 5.5, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
    window.Explain.drawBox(ctx, 914, 496, 350, 210, activeClip(), t, L.frac, L.state === "teaching" ? (L.parts[L.part] || "") : "");
  }
  drawFigure(open, amp, t, activeTarget);
}

/* ================= voice -> mouth, lesson flow, recording ================= */
function setupAudio() {
  if (ac) return;
  ac = new (window.AudioContext || window.webkitAudioContext)();
  const src = ac.createMediaElementSource(tau);
  an = ac.createAnalyser(); an.fftSize = 1024; buf = new Uint8Array(an.fftSize); fbuf = new Uint8Array(an.frequencyBinCount);
  dest = ac.createMediaStreamDestination(); src.connect(an); an.connect(ac.destination); an.connect(dest);
}
function analyse() {
  an.getByteTimeDomainData(buf); let s = 0; for (const v of buf) { const d = (v - 128) / 128; s += d * d; }
  an.getByteFrequencyData(fbuf); let num = 0, den = 0; for (let i = 2; i < 100; i++) { num += i * fbuf[i]; den += fbuf[i]; }
  return { rms: Math.sqrt(s / buf.length), h: den ? lim((num / den - 8) / 22, 0, 1) : 0.5 };
}
function updateReading() {
  if (!L.total) return; const tg = prog() * L.total; let k = 0; while (k < L.cum.length - 1 && L.cum[k] <= tg) k++;
  const pv = k ? L.cum[k - 1] : 0; L.part = k; L.frac = lim((tg - pv) / ((L.cum[k] - pv) || 1), 0, 1);
  const share = L.reads[k] && L.parts[k] ? lim(L.reads[k] / L.parts[k].length, 0.05, 1) : 1; L.pf = lim(L.frac / share, 0, 1);
}
function frame() {
  const t = performance.now() / 1000; let open = 0;
  if (audioOn && an) { const { rms, h } = analyse(); peak = Math.max(peak * 0.996, rms, 0.04); const a = rms < 0.015 ? 0 : lim((rms / peak - 0.15) * 1.5, 0, 1); sm += (a - sm) * (a > sm ? 0.55 : 0.3); hi += (h - hi) * 0.2; gs = gs * 0.94 + sm * 0.06; open = sm; }
  else { sm *= 0.7; gs *= 0.95; }
  if (L.state === "teaching") updateReading();
  drawScene(open, open, t); requestAnimationFrame(frame);
}
function speak(url, text) {
  return new Promise(async (res) => {
    if (url) {
      try {
        setupAudio(); await ac.resume(); tau.src = url; prog = () => (tau.duration ? lim(tau.currentTime / tau.duration, 0, 0.9999) : 0);
        tau.onended = () => { audioOn = false; res(); }; tau.onerror = () => { audioOn = false; res(); }; audioOn = true; sm = 0; peak = 0.05; await tau.play(); return;
      } catch (_) { audioOn = false; }
    }
    const dur = Math.max(2500, text.length * 65), t0 = performance.now(); prog = () => lim((performance.now() - t0) / dur, 0, 0.9999); setTimeout(res, dur);
  });
}
const ttsCache = new Map();
function tts(text) {
  text = String(text || "").trim(); if (!text) return Promise.resolve(null);
  const vg = voiceGender(), key = $("tone").value + "|" + vg + "|" + $("lang").value + "|" + text;
  if (!ttsCache.has(key)) ttsCache.set(key, fetch("/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, tone: $("tone").value, language: $("lang").value, voice_gender: vg }) })
    .then((r) => r.json()).then((d) => d.audio_url || null).catch(() => null));
  return ttsCache.get(key);
}
function startRec() {
  $("tdl").hidden = true; lastVideoBlob = null; savedVideoAssetId = null;
  if (!window.MediaRecorder || !cv.captureStream || !dest) return;
  const ms = new MediaStream([...cv.captureStream(30).getVideoTracks(), ...dest.stream.getAudioTracks()]); chunks = [];
  rec = new MediaRecorder(ms, { mimeType: MediaRecorder.isTypeSupported("video/webm;codecs=vp9,opus") ? "video/webm;codecs=vp9,opus" : "video/webm" });
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  rec.onstop = async () => {
    lastVideoBlob = new Blob(chunks, { type: "video/webm" });
    const meta = window.Studio && window.Studio.getMeta ? window.Studio.getMeta() : { title: "ClassMitra-Lecture" };
    const vName = window.LectureBridge ? window.LectureBridge.makeFilename(meta.title, "-Lecture-Video.webm") : "lesson.webm";
    $("tdl").href = URL.createObjectURL(lastVideoBlob);
    $("tdl").download = vName;
    $("tdl").hidden = false;
    if (window.LectureBridge) {
      try {
        const ctx = window.LectureBridge.getContext();
        const syncChk = $("syncStudentDl");
        const saved = await window.LectureBridge.uploadAsset({
          blob: lastVideoBlob, filename: vName, assetKind: "video", title: meta.title || vName,
          subject: ctx.subject, department: ctx.department, year: ctx.year, division: ctx.division,
          publish: Boolean(syncChk && syncChk.checked), lectureId: meta.savedIds ? meta.savedIds.lectureId : null,
        });
        if (saved) savedVideoAssetId = saved.id;
      } catch (_) {}
    }
  };
  rec.start();
}
async function teachSlide(i, my) {
  L.i = i; L.state = "teaching"; L.q = null; L.fb = null; L.wrong = []; L.revealed = false;
  const s = L.lesson.slides[i] || { parts: [] }; L.parts = s.parts || []; L.reads = s.reads || []; L.pf = 0; let t = 0; L.cum = L.parts.map((p) => (t += p.length + 1)); L.total = t; L.part = 0; L.frac = 0;
  const narr = L.parts.join(" "), nextS = L.lesson.slides[i + 1], urlP = tts(narr);
  tts(s.question); if (nextS) tts((nextS.parts || []).join(" "));
  const url = await urlP; if (my !== runId) return false;
  await speak(url, narr); return my === runId;
}
async function askQuestion(i, my) {
  const s = L.lesson.slides[i]; L.q = { question: s.question, options: s.options, answer: s.answer, hint: s.hint }; L.state = "asking"; L.fb = null; L.wrong = []; L.revealed = false;
  const url = await tts(s.question); if (my !== runId) return false; await speak(url, s.question); if (my !== runId) return false;
  L.state = "answering"; let tries = 0;
  for (;;) {
    const k = await new Promise((r) => (L.pick = r)); if (my !== runId) return false;
    if (k === L.q.answer) { if (!tries) L.score++; L.revealed = true; L.state = "feedback"; L.fb = { ok: true, text: tries ? "Correct! Let us go on." : "Correct! Well done! 🎉" }; await sleep(1700); return my === runId; }
    tries++; L.wrong.push(k);
    if (tries >= 3) { L.revealed = true; L.fb = { ok: false, text: "The correct answer is highlighted in green. Click it to continue." }; }
    else L.fb = { ok: false, text: tries >= 2 && L.q.hint ? "Not quite. Hint: " + L.q.hint : "Not quite, try again." };
  }
}
async function start() {
  const my = ++runId; tau.pause(); audioOn = false; L.pick = null; const msg = $("tmsg"); msg.className = "";
  if (!window.Studio) return;
  if (!window.Studio.lessonData().slides.length) { msg.textContent = "Generate the slides first."; msg.className = "err"; return; }
  $("tplay").disabled = true; L.state = "loading"; msg.textContent = "Loading all slide images and preparing the lesson…";
  try {
    if (window.Studio.waitForImages) await window.Studio.waitForImages();
    if (my !== runId) return;
    const data = window.Studio.lessonData();
    await buildSlides(data);
    L.lesson = await window.Studio.fetchLesson(); if (my !== runId) return;
    if (bestMode && L.lesson && L.lesson.slides) {
      await ensureClips(L.lesson.slides.map((s) => s.parts || []));
      if (my !== runId) return;
    }
    L.score = 0; L.n = data.slides.length; setupAudio(); await ac.resume(); startRec(); msg.textContent = ""; $("tplay").textContent = "↺ Restart lesson video";
    for (let i = 0; i < L.n; i++) { if (!(await teachSlide(i, my))) return; if (!(await askQuestion(i, my))) return; }
    L.state = "done"; if (rec && rec.state !== "inactive") rec.stop();
  } catch (e) { L.state = "idle"; msg.textContent = e.message || "Could not start the lesson."; msg.className = "err"; }
  finally { if (my === runId) $("tplay").disabled = false; }
}
const pt = (e) => { const r = cv.getBoundingClientRect(); return { x: ((e.clientX - r.left) * CW) / r.width, y: ((e.clientY - r.top) * CH) / r.height }; };
const hit = (p) => L.opt.findIndex((r) => r && p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h);
cv.addEventListener("mousemove", (e) => { L.hover = L.state === "answering" ? hit(pt(e)) : -1; cv.style.cursor = L.hover >= 0 ? "pointer" : "default"; });
cv.addEventListener("click", (e) => { if (L.state !== "answering") return; const k = hit(pt(e)); if (k >= 0 && !L.wrong.includes(k) && L.pick) { const f = L.pick; L.pick = null; f(k); } });
document.addEventListener("keydown", (e) => { if (L.state === "answering" && "1234".includes(e.key) && L.pick && !e.target.matches("input,textarea,select")) { const k = +e.key - 1; if (!L.wrong.includes(k) && k < L.q.options.length) { const f = L.pick; L.pick = null; f(k); } } });
$("tplay").onclick = () => start();
if ($("tbest")) {
  $("tbest").onclick = () => {
    bestMode = !bestMode;
    $("tbest").classList.toggle("active", bestMode);
    $("tbest").setAttribute("aria-pressed", String(bestMode));
    $("tbest").textContent = bestMode ? "✨ Best Explanation: ON" : "✨ Best Explanation: OFF";
    if (bestMode) ensureClips(L.lesson && L.lesson.slides ? L.lesson.slides.map((s) => s.parts || []) : null);
  };
}

if ($("pubLecBtn")) {
  $("pubLecBtn").onclick = async () => {
    if (!window.LectureBridge || !window.Studio) return;
    const btn = $("pubLecBtn"), st = $("pubStatus"), old = btn.textContent;
    btn.disabled = true; btn.textContent = "⏳ Publishing to Student Dashboard…";
    if (st) st.hidden = true;
    try {
      const ctx = window.LectureBridge.getContext();
      const meta = window.Studio.getMeta();
      const pptxId = await window.Studio.ensurePptxSaved(true);
      if (!savedVideoAssetId && lastVideoBlob) {
        const vName = window.LectureBridge.makeFilename(meta.title, "-Lecture-Video.webm");
        const vr = await window.LectureBridge.uploadAsset({
          blob: lastVideoBlob, filename: vName, assetKind: "video", title: meta.title || vName,
          subject: ctx.subject, department: ctx.department, year: ctx.year, division: ctx.division,
          publish: true, lectureId: meta.savedIds ? meta.savedIds.lectureId : null,
        });
        if (vr) savedVideoAssetId = vr.id;
      }
      const lec = await window.LectureBridge.publishLecture({
        lecture_id: meta.savedIds ? meta.savedIds.lectureId : null,
        title: meta.title || "ClassMitra Lecture",
        subject: ctx.subject, department: ctx.department, year: ctx.year, division: ctx.division,
        source_kind: "studio_ppt", summary: meta.summary, slides: meta.slides,
        pptx_asset_id: pptxId, video_asset_id: savedVideoAssetId,
        zip_asset_id: meta.savedIds ? meta.savedIds.zipId : null,
        asset_ids: [pptxId, savedVideoAssetId, meta.savedIds ? meta.savedIds.zipId : null].filter(Boolean),
        publish: true,
      });
      if (window.Studio.setLectureId) window.Studio.setLectureId(lec.id);
      if (st) {
        st.hidden = false;
        st.textContent = `✅ Published "${lec.title}" to Student Dashboard Lecture section (${lec.department}/${lec.year}/${lec.division}) & synced files to Admin & Student Storage!`;
      }
      btn.textContent = "✅ Published (Click to Re-publish)";
    } catch (e) {
      if (st) { st.hidden = false; st.textContent = "❌ " + e.message; }
      btn.textContent = old;
    } finally {
      btn.disabled = false;
    }
  };
}

buildFaceGalleries();
window.Teacher = { refresh, voiceGender };
requestAnimationFrame(frame);
})();
