(() => {
const $ = (id) => document.getElementById(id);
// colour frames: [bg1, bg2, title, text, accent, frame]
const PALS = [
  ["Navy & Gold", ["#1b2a49", "#0d1730", "#ffffff", "#dbe3f0", "#c8a24a", "#2a3d66"]],
  ["Slate & Teal", ["#2b3a4a", "#16212c", "#ffffff", "#d5dee8", "#1aa6a6", "#3a4d61"]],
  ["Corporate Blue", ["#1e40af", "#172554", "#ffffff", "#dbe7ff", "#93c5fd", "#2f55c4"]],
  ["Emerald", ["#14532d", "#0a2a18", "#ffffff", "#d8f0e1", "#f2c14e", "#1f7a50"]],
  ["Burgundy", ["#6b1f2e", "#3a0e19", "#ffffff", "#f3dde1", "#e8b86a", "#8f2f45"]],
  ["Clean White", ["#ffffff", "#eef2f7", "#14213d", "#334155", "#d97706", "#cbd5e1"]],
  ["Cream & Brown", ["#faf5ea", "#f1e7d3", "#2b2118", "#4a3b2c", "#b45309", "#d9c7a6"]],
  ["Charcoal & Amber", ["#2f3136", "#121316", "#ffffff", "#d1d5db", "#f0a43c", "#3b3e45"]],
];
const LABELS = ["Background 1", "Background 2", "Title", "Text", "Accent", "Frame"];
const ROLE = { title: 2, head: 4, body: 3, free: 3 };
let scriptText = "";
let pal = PALS[0][1].slice(), deck = [], selS = null, selE = null, uid = 0, nodes = {}, fileFor = null;
let lectureTitle = "ClassMitra-Lecture", savedIds = { lectureId: null, pptxId: null, zipId: null }, workStartTs = Date.now();

const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };
const allEls = () => deck.flatMap((s) => s.els);
const curEl = () => allEls().find((e) => e.id === selE);
const ro = new ResizeObserver((es) => es.forEach((e) => e.target.style.setProperty("--u", e.target.clientWidth / 100 + "px")));

/* ---------- colours ---------- */
function mark(i) { [...$("frames").children].forEach((b, j) => b.classList.toggle("active", j === i)); }
function syncPal() { pal.forEach((c, i) => ($("cp" + i).value = c)); }
LABELS.forEach((l, i) => {
  const w = el("label", "cl", l), inp = el("input");
  inp.type = "color"; inp.id = "cp" + i;
  inp.oninput = () => { pal[i] = inp.value; mark(-1); draw(); };
  w.append(inp); $("custom").append(w);
});
PALS.forEach(([name, c], i) => {
  const b = el("button", "frame"), sw = el("div", "sw");
  b.type = "button";
  c.forEach((col) => { const s = el("span"); s.style.background = col; sw.append(s); });
  b.append(sw, el("small", "", name));
  b.onclick = () => { pal = c.slice(); deck.forEach((s) => delete s.bg); syncPal(); mark(i); draw(); };
  $("frames").append(b);
});
syncPal(); mark(0);


/* ---------- build deck from AI result ---------- */
function fitSize(txt, w, h, hindi, max = 3.8, min = 2.0, bold = false) {
  const cw = (hindi ? 0.58 : 0.5) + (bold ? 0.14 : 0);
  for (let s = max; s >= min; s -= 0.1) {
    const cpl = Math.max(4, w / (s * cw));
    let lines = 0;
    txt.split("\n").forEach((l) => (lines += Math.max(1, Math.ceil(l.length / cpl))));
    if (lines * s * 1.5 <= h * 0.92) return +s.toFixed(1);
  }
  return min;
}
const T = (role, x, y, w, h, text, size) => ({ id: ++uid, type: "text", role, x, y, w, h, text, size, bold: role === "title" || role === "head", align: "left" });
const P = (q, p, x, y, w, h, fit) => ({ id: ++uid, type: "img", x, y, w, h, q, p: p || "", n: 0, src: null, fit: fit || "cover", state: q || p ? "load" : "empty" });

const EMO = /\p{Extended_Pictographic}(\uFE0F|\u200d\p{Extended_Pictographic})*/u;
const strip = (t) => String(t).replace(/\p{Extended_Pictographic}\uFE0F?/gu, "").replace(/\s+/g, " ").trim();
const firstEmoji = (t) => (String(t).match(EMO) || ["📚"])[0];

function build(d) {
  const withImg = $("imgstyle").value !== "none", hindi = $("lang").value === "hindi", I = d.images || {};
  const w = withImg ? 57 : 91, H = 56.25;
  const ctx = d.context || d.title || "";
  Object.keys(I).forEach((k) => {
    const o = I[k] || {};
    const q = (o.query || "").trim();
    const p = (o.prompt || "").trim();
    I[k] = {
      query: q ? `${ctx} ${q}`.trim() : "",
      prompt: p ? `${ctx}: ${p}` : "",
      emoji: o.emoji || "",
    };
  });
  deck = [];
  const title = d.title || "Your topic", line = d.important_line || "";
  lectureTitle = title;
  savedIds = { lectureId: null, pptxId: null, zipId: null };
  const cover = [
    T("title", 4.5, 16, withImg ? 58 : 91, 34, title, fitSize(title, withImg ? 58 : 91, 0.34 * H, hindi, 6.8, 3.6, true)),
    T("body", 4.5, 54, withImg ? 58 : 91, 30, line, fitSize(line, withImg ? 58 : 91, 0.30 * H, hindi, 3.8, 2.2)),
  ];
  if (withImg) { const c = I.cover || {}, pc = P(c.query || title, (c.prompt || `${ctx} ${strip(line).slice(0, 120)}`).slice(0, 600), 65, 11, 31, 78); pc.emoji = c.emoji || "🎓"; pc.n = 0; cover.push(pc); }
  deck.push({ els: cover });
  const content = (head, txt, q) => {
    const els = [T("head", 4.5, 6, w, 12, head, 5.2), T("body", 4.5, 23, w, 67, txt, fitSize(txt, w, 0.67 * H, hindi, 3.8, 2.0))];
    q = q || {};
    if (withImg) {
      const snippet = txt.split("\n").slice(0, 2).map((x) => strip(x).slice(0, 75)).join(", ");
      const pr = (q.prompt || `${ctx} ${head}: ${snippet}`).slice(0, 600);
      const qr = (q.query || `${title} ${head} ${strip(txt).split(/\s+/).slice(0, 3).join(" ")}`).slice(0, 80);
      const pi = P(qr, pr, 64, 15, 32, 70);
      pi.emoji = q.emoji || firstEmoji(txt);
      pi.n = deck.length;
      els.push(pi);
    }
    deck.push({ els });
  };
  [["Key points", "key_points"], ["Advantages", "advantages"], ["Disadvantages", "disadvantages"], ["Applications", "applications"]]
    .forEach(([h, k]) => d[k].length && content(h, d[k].join("\n"), I[k]));
  if (d.example) content("Example", d.example, I.example);
  selS = deck[0]; selE = null;
}

/* ---------- drawing ---------- */
function fillImg(e, n) {
  const emo = false;
  n.style.color = pal[3]; n.style.borderColor = emo ? pal[4] : pal[5]; n.style.background = "";
  n.classList.toggle("emo", emo); n.classList.toggle("ph", !e.src && !emo);
  if (e.src) { n.style.backgroundImage = `url("${e.src}")`; n.style.backgroundSize = e.fit; }
  else if (emo) { n.style.backgroundImage = `linear-gradient(135deg,${pal[5]},${pal[1]})`; n.style.backgroundSize = "cover"; n.dataset.t = e.emoji; }
  else { n.style.backgroundImage = "none"; n.dataset.t = e.state === "load" ? "Finding image…" : "Click to add image"; }
}

function mkNode(e, r, s) {
  const n = el("div", "el " + e.type);
  const place = () => (n.style.cssText += `;left:${e.x}%;top:${e.y}%;width:${e.w}%;height:${e.h}%`);
  nodes[e.id] = n;
  if (e.type === "text") {
    n.style.fontSize = `calc(var(--u)*${e.size})`;
    n.style.color = e.custom ? e.color : pal[ROLE[e.role]];
    n.style.fontWeight = e.bold ? 800 : 500; n.style.textAlign = e.align;
    n.textContent = e.text;
    n.ondblclick = () => { n.contentEditable = "true"; n.focus(); };
    n.onblur = () => (n.contentEditable = "false");
    n.oninput = () => (e.text = n.innerText.replace(/\n$/, ""));
  } else {
    fillImg(e, n);
    n.onclick = () => { if (!n._moved && n.classList.contains("ph") && e.state !== "load") pick(e); };
  }
  const rz = el("div", "rz"); n.append(rz);
  n.addEventListener("pointerdown", (ev) => {
    if (n.isContentEditable) return;
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    selE = e.id; selS = s; paint();
    const rect = r.getBoundingClientRect(), sx = ev.clientX, sy = ev.clientY, o = { x: e.x, y: e.y, w: e.w, h: e.h }, rs = ev.target === rz;
    n._moved = false; ev.preventDefault();
    try { n.setPointerCapture(ev.pointerId); } catch (_) {}
    const mv = (m) => {
      const dx = ((m.clientX - sx) / rect.width) * 100, dy = ((m.clientY - sy) / rect.height) * 100;
      if (Math.abs(dx) + Math.abs(dy) > 0.4) n._moved = true;
      if (rs) { e.w = Math.max(5, Math.min(100 - e.x, o.w + dx)); e.h = Math.max(4, Math.min(100 - e.y, o.h + dy)); }
      else { e.x = Math.max(0, Math.min(100 - e.w, o.x + dx)); e.y = Math.max(0, Math.min(100 - e.h, o.y + dy)); }
      place();
    };
    const up = () => { n.removeEventListener("pointermove", mv); n.removeEventListener("pointerup", up); };
    n.addEventListener("pointermove", mv); n.addEventListener("pointerup", up);
  });
  place();
  return n;
}

function draw() {
  const box = $("slides"); box.innerHTML = ""; nodes = {};
  if (!deck.includes(selS)) selS = deck[0];
  deck.forEach((s, i) => {
    const r = el("div", "slide"), bar = el("div", "bar"), foot = el("div", "foot", `ClassMitra  ${i + 1}/${deck.length}`);
    r.style.background = s.bg || `linear-gradient(135deg,${pal[0]},${pal[1]})`;
    bar.style.background = pal[4]; foot.style.color = pal[3];
    r.append(bar);
    s.els.forEach((e) => r.append(mkNode(e, r, s)));
    r.append(foot);
    r.addEventListener("pointerdown", (ev) => { selS = s; if (ev.target === r || ev.target === bar || ev.target === foot) selE = null; paint(); });
    box.append(r); ro.observe(r);
  });
  paint();
}

function paint() {
  document.querySelectorAll(".slide").forEach((r, i) => r.classList.toggle("cur", deck[i] === selS));
  Object.entries(nodes).forEach(([id, n]) => n.classList.toggle("sel", +id === selE));
  const e = curEl();
  $("bar").dataset.k = e ? e.type : "none";
  if (e && e.type === "text") $("tc").value = e.custom ? e.color : pal[ROLE[e.role]];
  $("bgc").value = (selS && selS.bg) || pal[0];
}

/* ---------- editing tools ---------- */
function pick(e) { fileFor = e || null; $("file").click(); }
$("file").onchange = () => {
  const f = $("file").files[0]; if (!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    if (fileFor) { fileFor.src = rd.result; fileFor.state = "ok"; }
    else if (selS) { const e = P("", "", 34, 24, 30, 50, "contain"); e.src = rd.result; e.state = "ok"; selS.els.push(e); selE = e.id; }
    draw();
  };
  rd.readAsDataURL(f); $("file").value = "";
};
$("addI").onclick = () => pick(null);
$("rep").onclick = () => { const e = curEl(); if (e) pick(e); };
$("fit").onclick = () => { const e = curEl(); if (e) { e.fit = e.fit === "cover" ? "contain" : "cover"; draw(); } };
$("addT").onclick = () => { if (!selS) return; const e = T("free", 30, 40, 40, 12, "Double-click to edit", 3); selS.els.push(e); selE = e.id; draw(); };
$("addS").onclick = () => {
  const i = deck.indexOf(selS) + 1;
  deck.splice(i, 0, { els: [T("head", 6, 8, 88, 12, "New slide", 4.6), T("body", 6, 26, 88, 64, "Double-click to edit this text", 2.8)] });
  selS = deck[i]; selE = null; draw();
};
$("delS").onclick = () => {
  if (deck.length < 2) return;
  const i = deck.indexOf(selS); deck.splice(i, 1); selS = deck[Math.min(i, deck.length - 1)]; selE = null; draw();
};
const delSel = () => { if (!selS) return; selS.els = selS.els.filter((e) => e.id !== selE); selE = null; draw(); };
$("del").onclick = delSel;
document.addEventListener("keydown", (ev) => {
  const t = ev.target;
  if (ev.key === "Delete" && selE && !t.isContentEditable && t.tagName !== "INPUT" && t.tagName !== "TEXTAREA") delSel();
});
const sz = (d) => { const e = curEl(); if (e) { e.size = Math.max(1, Math.min(12, +(e.size + d).toFixed(1))); draw(); } };
$("szU").onclick = () => sz(0.3); $("szD").onclick = () => sz(-0.3);
$("bold").onclick = () => { const e = curEl(); if (e) { e.bold = !e.bold; draw(); } };
$("aln").onclick = () => { const e = curEl(); if (e) { e.align = { left: "center", center: "right", right: "left" }[e.align]; draw(); } };
$("tc").oninput = () => { const e = curEl(); if (e) { e.color = $("tc").value; e.custom = true; draw(); } };
$("bgc").oninput = () => { if (selS) { selS.bg = $("bgc").value; draw(); } };

/* ---------- generate ---------- */
async function fetchOne(e) {
  e.state = "load"; if (nodes[e.id]) fillImg(e, nodes[e.id]);
  let why = "";
  try {
    const d = await (await fetch(`/image?style=${$("imgstyle").value}&n=${e.n}&q=${encodeURIComponent(e.q || "")}&p=${encodeURIComponent(e.p || "")}`)).json();
    if (d.url) { e.src = d.url; e.state = "ok"; } else { e.state = "empty"; why = d.why || ""; }
  } catch (_) { e.state = "empty"; why = "server not reachable"; }
  if (nodes[e.id]) fillImg(e, nodes[e.id]);
  return why;
}

let imgPromise = null;
async function getImgs() {
  if ($("imgstyle").value === "none") return;
  if (imgPromise) return imgPromise;
  imgPromise = (async () => {
    const list = allEls().filter((x) => x.type === "img" && (x.q || x.p) && !x.src), msg = $("msg");
    if (!list.length) return;
    let failed = 0, why = "", done = 0;
    const worker = async (item) => {
      const w = await fetchOne(item);
      done++;
      msg.className = ""; msg.textContent = `Making image ${done} of ${list.length}…`;
      if (w) { failed++; why = w; }
      if (window.Teacher && window.Teacher.refresh) window.Teacher.refresh();
    };
    for (let i = 0; i < list.length; i += 2) {
      await Promise.all(list.slice(i, i + 2).map(worker));
    }
    msg.className = failed ? "err" : "";
    msg.textContent = failed ? `${failed} image(s) failed (${why}). Add the free keys in .env, then click "Retry images".` : "";
  })();
  try { await imgPromise; } finally { imgPromise = null; }
}
async function waitForImages() {
  if (imgPromise) await imgPromise;
  if ($("imgstyle").value !== "none" && allEls().some((x) => x.type === "img" && (x.q || x.p) && !x.src)) {
    await getImgs();
  }
}
$("imgstyle").onchange = () => {
  if (!deck.length) return;
  const st = $("imgstyle").value;
  if (st === "none") return;
  allEls().forEach((x) => { if (x.type === "img" && (x.q || x.p)) { x.src = null; x.state = "load"; } });
  draw(); getImgs();
};
$("retry").onclick = () => getImgs();
$("newimg").onclick = async () => {
  const e = curEl(); if (!e || e.type !== "img") return;
  e.n++; e.src = null; $("msg").className = ""; $("msg").textContent = "Making a new image…";
  const w = await fetchOne(e); $("msg").className = w ? "err" : ""; $("msg").textContent = w ? `Failed (${w})` : "";
};
$("descimg").onclick = async () => {
  const e = curEl(); if (!e || e.type !== "img") return;
  const t = prompt("Describe the image you want for this slide:", e.p || e.q || ""); if (!t) return;
  e.p = t; e.q = t.split(/\s+/).slice(0, 4).join(" "); e.n++; e.src = null; $("msg").className = ""; $("msg").textContent = "Making your image…";
  const w = await fetchOne(e); $("msg").className = w ? "err" : ""; $("msg").textContent = w ? `Failed (${w})` : "";
};

/* ---------- one click: file/text -> slides + audio + teacher ---------- */
async function post(url, obj) {
  let lastErr = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj) });
      let d = {}; try { d = await res.json(); } catch (_) {}
      if (!res.ok) throw new Error(d.error || "Request failed (" + res.status + ")");
      return d;
    } catch (e) {
      lastErr = e;
      if (attempt < 2 && /fetch|network|reset|refused/i.test(String(e && e.message || e))) {
        await new Promise((r) => setTimeout(r, 800));
        continue;
      }
      throw e;
    }
  }
  throw new Error(lastErr ? lastErr.message : "Cannot reach server on http://127.0.0.1:8000");
}
$("go").addEventListener("click", async () => {
  const msg = $("msg"); msg.className = "";
  let text = $("text").value.trim(); const f = $("upload").files[0];
  if (!text && !f) { msg.textContent = "Please type some text or upload a file."; msg.className = "err"; return; }
  $("go").disabled = true;
  try {
    if (f) {
      msg.textContent = "Reading your file…";
      const fd = new FormData(); fd.append("file", f);
      const r = await fetch("/extract", { method: "POST", body: fd }); let d = {}; try { d = await r.json(); } catch (_) {}
      if (!r.ok) throw new Error(d.error || "Could not read the file");
      text = (text ? text + "\n\n" : "") + d.text;
    }
    text = text.slice(0, 8000);
    msg.textContent = "Creating the slides and the spoken explanation… (about 20 seconds)";
    const language = $("lang").value, tone = $("tone").value, voice_gender = window.Teacher && window.Teacher.voiceGender ? window.Teacher.voiceGender() : "";
    const [sl, au] = await Promise.allSettled([post("/analyze", { text, language }), post("/generate", { text, tone, language, voice_gender })]);
    if (au.status === "fulfilled") {
      $("script").textContent = au.value.script; $("audioSec").hidden = false; scriptText = au.value.script;
      $("au").src = au.value.audio_url;
    }
    if (sl.status === "fulfilled") {
      build(sl.value); draw(); $("slidesSec").hidden = false; $("teacherSec").hidden = false;
      window.Teacher.refresh(); fetchLesson().catch(() => {});                  // the lesson (what the teacher says + the questions) is prepared in the background
      const spentSecs = Math.max(1, Math.round((Date.now() - workStartTs) / 1000));
      workStartTs = Date.now();
      if (window.LectureBridge && window.LectureBridge.trackWork) {
        window.LectureBridge.trackWork("create_ppt", `Generated PPT slides & audio: ${lectureTitle}`, spentSecs);
      }
    }
    if (sl.status === "rejected" && au.status === "rejected") throw sl.reason;
    const problems = [];
    if (sl.status === "rejected") problems.push("Slides: " + sl.reason.message);
    if (au.status === "rejected") problems.push("Audio/teacher: " + au.reason.message);
    msg.textContent = problems.join("  |  "); msg.className = problems.length ? "err" : "";
    $("slidesSec").scrollIntoView({ behavior: "smooth", block: "start" });
    if (sl.status === "fulfilled") { await getImgs(); window.Teacher.refresh(); }
  } catch (err) { msg.textContent = err.message; msg.className = "err"; }
  finally { $("go").disabled = false; }
});

/* ---------- download ---------- */
async function buildZipBlob() {
  const zip = new JSZip(), folder = zip.folder("classmitra-slides"), roots = [...document.querySelectorAll("#slides .slide")];
  for (let i = 0; i < roots.length; i++) {
    const host = el("div"); host.style.cssText = "position:fixed;left:-10000px;top:0;width:1280px;height:720px";
    const c = roots[i].cloneNode(true);
    c.classList.remove("cur");
    c.querySelectorAll(".rz,.ph").forEach((x) => x.remove());
    c.querySelectorAll(".sel").forEach((x) => x.classList.remove("sel"));
    c.querySelectorAll("[contenteditable]").forEach((x) => x.removeAttribute("contenteditable"));
    c.style.cssText += ";width:1280px;height:720px;--u:12.8px;box-shadow:none;border-radius:0";
    host.append(c); document.body.append(host);
    const canvas = await html2canvas(c, { scale: 1, useCORS: true, backgroundColor: null });
    host.remove();
    folder.file(`slide-${i + 1}.png`, await new Promise((r) => canvas.toBlob(r, "image/png")));
  }
  return zip.generateAsync({ type: "blob" });
}

async function saveBlobToStorage(blob, filename, assetKind, forcePublish = null) {
  if (!window.LectureBridge || !blob) return null;
  const ctx = window.LectureBridge.getContext();
  const syncChk = $("syncStudentDl");
  const pub = forcePublish !== null ? forcePublish : Boolean(syncChk && syncChk.checked);
  const res = await window.LectureBridge.uploadAsset({
    blob, filename, assetKind, title: lectureTitle || filename,
    subject: ctx.subject, department: ctx.department, year: ctx.year, division: ctx.division,
    publish: pub, lectureId: savedIds.lectureId,
  });
  if (res) {
    if (assetKind === "pptx") savedIds.pptxId = res.id;
    else if (assetKind === "slides_zip") savedIds.zipId = res.id;
  }
  return res;
}

$("dl").addEventListener("click", async () => {
  const empty = document.querySelectorAll("#slides .el.ph").length;
  if (empty && !confirm(`${empty} image box(es) are still empty and will be left blank. Download anyway?`)) return;
  const btn = $("dl"), old = btn.textContent; btn.disabled = true; btn.textContent = "Preparing…";
  try {
    const blob = await buildZipBlob();
    const fname = window.LectureBridge ? window.LectureBridge.makeFilename(lectureTitle, "-Slides-Images.zip") : "classmitra-slides.zip";
    const a = el("a"); a.href = URL.createObjectURL(blob); a.download = fname; a.click();
    const saved = await saveBlobToStorage(blob, fname, "slides_zip");
    $("msg").className = "";
    $("msg").textContent = saved
      ? `Downloaded "${fname}" and saved to ${saved.is_published ? "Admin & Student" : "Admin"} Storage!`
      : `Downloaded "${fname}"!`;
  } catch (e) { $("msg").textContent = "Download failed. Check your internet and try again."; $("msg").className = "err"; }
  finally { btn.disabled = false; btn.textContent = old; }
});

const toPng = (src) => (!src || !src.startsWith("data:image/svg+xml")) ? Promise.resolve(src) : new Promise((res) => {
  const im = new Image();
  im.onload = () => { const c = el("canvas"); c.width = 1280; c.height = 960; c.getContext("2d").drawImage(im, 0, 0, 1280, 960); res(c.toDataURL("image/png")); };
  im.onerror = () => res(null);
  im.src = src;
});

async function buildPptxBlob() {
  const col = (e) => (e.custom ? e.color : pal[ROLE[e.role]]);
  const slides = await Promise.all(deck.map(async (s) => ({ bg: s.bg || null, els: await Promise.all(s.els.map(async (e) => e.type === "text"
    ? { type: "text", x: e.x, y: e.y, w: e.w, h: e.h, text: e.text, size: e.size, bold: e.bold, align: e.align, color: col(e) }
    : { type: "img", x: e.x, y: e.y, w: e.w, h: e.h, src: (await toPng(e.src)) || null, fit: e.fit })) })));
  const res = await fetch("/pptx", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slides, pal, script: scriptText }) });
  if (!res.ok) { let d = {}; try { d = await res.json(); } catch (_) {} throw new Error(d.error || "PowerPoint export failed"); }
  return res.blob();
}

$("dlp").addEventListener("click", async () => {
  const btn = $("dlp"), old = btn.textContent, msg = $("msg"); btn.disabled = true; btn.textContent = "Building PowerPoint…"; msg.className = "";
  try {
    const blob = await buildPptxBlob();
    const fname = window.LectureBridge ? window.LectureBridge.makeFilename(lectureTitle, "-Slides.pptx") : "classmitra-slides.pptx";
    const a = el("a"); a.href = URL.createObjectURL(blob); a.download = fname; a.click();
    const saved = await saveBlobToStorage(blob, fname, "pptx");
    msg.textContent = saved
      ? `Downloaded "${fname}" and saved to ${saved.is_published ? "Admin & Student" : "Admin"} Storage!`
      : `Downloaded "${fname}"!`;
  } catch (e) { msg.textContent = e.message; msg.className = "err"; }
  finally { btn.disabled = false; btn.textContent = old; }
});


/* ---------- data for the teacher: the slides as they are now + the lesson (speech and questions) ---------- */
const EMOJI = /\p{Extended_Pictographic}\uFE0F?/gu;
function lessonData() {
  const col = (e) => (e.custom ? e.color : pal[ROLE[e.role]]);
  const slides = deck.map((s) => ({ bg: s.bg || null, els: s.els.map((e) => e.type === "text"
    ? { type: "text", role: e.role, x: e.x, y: e.y, w: e.w, h: e.h, text: e.text, size: e.size, bold: e.bold, align: e.align, color: col(e) }
    : { type: "img", x: e.x, y: e.y, w: e.w, h: e.h, src: e.src || null, fit: e.fit, q: e.q || "" }) }));
  const clean = (t) => t.replace(EMOJI, "").replace(/\s+/g, " ").trim() || t.trim();
  const points = slides.map((s) => {                                         // same order as the pointer targets the teacher builds from the same slides
    const out = [];
    s.els.forEach((e) => {
      if (e.type === "img") out.push({ kind: "image", text: e.q || "the picture" });
      else if (e.role === "title" || e.role === "head") { if (e.text.trim()) out.push({ kind: "title", text: clean(e.text) }); }
      else e.text.split("\n").forEach((l) => { if (l.trim()) out.push({ kind: "point", text: clean(l) }); });
    });
    return out;
  });
  return { pal, slides, points };
}
let lessonCache = null;
async function fetchLesson() {
  const d = lessonData(), tone = $("tone").value, language = $("lang").value, key = JSON.stringify([d.points, tone, language]);
  if (lessonCache && lessonCache.key === key) return lessonCache.promise;
  const promise = post("/lesson", { points: d.points, tone, language });
  lessonCache = { key, promise }; promise.catch(() => { if (lessonCache && lessonCache.key === key) lessonCache = null; });
  return promise;
}
window.Studio = {
  lessonData,
  fetchLesson,
  waitForImages,
  invalidateLesson: () => { lessonCache = null; },
  getMeta: () => ({
    title: lectureTitle,
    summary: scriptText || "",
    slides: lessonData().points.map((pts, i) => ({ slide: i + 1, items: pts.map((p) => p.text) })),
    savedIds,
  }),
  ensurePptxSaved: async (publishFlag = true) => {
    if (savedIds.pptxId) return savedIds.pptxId;
    if (!deck.length) return null;
    const blob = await buildPptxBlob();
    const fname = window.LectureBridge ? window.LectureBridge.makeFilename(lectureTitle, "-Slides.pptx") : "classmitra-slides.pptx";
    const res = await saveBlobToStorage(blob, fname, "pptx", publishFlag);
    return res ? res.id : null;
  },
  setLectureId: (id) => { savedIds.lectureId = id; },
};
})();

