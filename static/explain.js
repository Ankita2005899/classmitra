(() => {
const UIF = "'Segoe UI','Nirmala UI',sans-serif";
const lim = (v, a, b) => Math.max(a, Math.min(b, v));
const rr = (c, x, y, w, h, r) => {
  c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r);
  c.arcTo(x + w, y + h, x, y + h, r); c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath();
};

const clipImgCache = new Map();
let lastKey = "", enterT = 0;

function getClipImg(prompt) {
  if (!prompt) return null;
  if (!clipImgCache.has(prompt)) {
    const rec = { img: null };
    clipImgCache.set(prompt, rec);
    fetch(`/image?style=2d&n=0&q=${encodeURIComponent(prompt.slice(0, 75))}&p=${encodeURIComponent(prompt)}`)
      .then((r) => r.json())
      .then((d) => {
        if (!d.url) return;
        const im = new Image();
        im.onload = () => { rec.img = im; };
        im.src = d.url;
      })
      .catch(() => {});
  }
  return clipImgCache.get(prompt).img;
}

function inferClip(text, topic) {
  const pt = String(text || "").trim();
  const low = pt.toLowerCase();
  const stop = new Set(["this", "that", "with", "from", "they", "them", "their", "have", "will", "been", "being", "about", "which", "when", "where", "there", "these", "those", "because", "through", "into", "very", "also", "more", "most", "such", "some", "many", "your", "each", "other", "make", "makes"]);
  const words = pt.replace(/[^\w\s]/g, " ").split(/\s+/).filter((w) => w.length > 3 && !stop.has(w.toLowerCase()));
  const uniq = [];
  words.forEach((w) => { if (!uniq.some((u) => u.toLowerCase() === w.toLowerCase())) uniq.push(w); });
  const label = uniq.slice(0, 2).map((w) => w[0].toUpperCase() + w.slice(1)).join(" ") || "Live Concept";
  const nodes = uniq.length ? uniq.slice(0, 3).map((w) => "✨ " + w.slice(0, 14)) : ["💡 Concept", "✨ Explained"];

  let mood = "sparkle";
  if (/love|care|affection|heart|warm|friend|bond|compassion|loyal/.test(low)) mood = "love";
  else if (/play|joy|happy|fun|smile|enjoy|celebrate/.test(low)) mood = "joy";
  else if (/risk|warn|danger|problem|cost|harm|disadvantage|error/.test(low)) mood = "alert";
  else if (/plant|tree|rain|sun|nature|river|forest|earth|green/.test(low)) mood = "nature";
  else if (/energy|electric|speed|power|fast|process|system/.test(low)) mood = "energy";

  let scene = "custom_illust";
  if (/\b(atom|molecule|flask|chemical reaction|beaker|acid)\b/.test(low)) scene = "science_lab";
  else if (/\b(planet|solar system|orbit|rocket|galaxy|astronaut)\b/.test(low)) scene = "space_cosmos";
  else if (/\b(water cycle|life cycle|repeating cycle)\b/.test(low)) scene = "cycle";
  else if (/\b(network topology|server cluster|connected nodes)\b/.test(low)) scene = "network";

  const prompt = pt
    ? `Clean 2D educational illustration literally depicting: ${pt.slice(0, 160)}, clear main subject, accurate anatomy, vibrant colors, zero text or letters`
    : "Clean 2D educational visual diagram, zero text";
  return { scene, label: label.slice(0, 24), mood, nodes, prompt };
}

function drawHeart(c, x, y, sz, alpha, col) {
  c.save(); c.translate(x, y); c.scale(sz, sz); c.globalAlpha = alpha;
  c.fillStyle = col || "#ff5c7a";
  c.beginPath();
  c.moveTo(0, 4);
  c.bezierCurveTo(-6, -2, -10, 4, 0, 12);
  c.bezierCurveTo(10, 4, 6, -2, 0, 4);
  c.fill(); c.restore();
}

function drawParticles(c, x, y, w, h, mood, t) {
  if (mood === "love") {
    for (let k = 0; k < 6; k++) {
      const p = (t * 0.44 + k * 0.17) % 1;
      const hx = x + w * (0.30 + 0.36 * Math.sin(k * 2.1 + p * 3.1));
      const hy = y + h * (0.76 - p * 0.62);
      drawHeart(c, hx, hy, 0.72 + 0.36 * Math.sin(k + t), (1 - p) * 0.92, k % 2 ? "#ff5c7a" : "#ff85a1");
    }
  } else if (mood === "nature") {
    c.strokeStyle = "rgba(120, 210, 255, 0.68)"; c.lineWidth = 1.8;
    for (let k = 0; k < 8; k++) {
      const p = (t * 0.95 + k * 0.14) % 1;
      const rx = x + w * (0.16 + ((k * 0.11) % 0.68)), ry = y + h * (0.18 + p * 0.58);
      c.beginPath(); c.moveTo(rx, ry); c.lineTo(rx - 2, ry + 7); c.stroke();
    }
  } else {
    for (let k = 0; k < 7; k++) {
      const p = (t * 0.55 + k * 0.15) % 1;
      const sx = x + w * (0.12 + ((k * 0.16) % 0.78)), sy = y + h * (0.76 - p * 0.56);
      c.fillStyle = mood === "alert" ? `rgba(255,190,70,${(1 - p) * 0.85})` : `rgba(255,230,120,${(1 - p) * 0.88})`;
      c.beginPath(); c.arc(sx, sy, 2.4 + Math.sin(t * 4 + k) * 1.1, 0, Math.PI * 2); c.fill();
    }
  }
}

function drawCuteDog(c, dx, dy, sc, t, happy) {
  c.save(); c.translate(dx, dy); c.scale(sc, sc);
  const wag = Math.sin(t * (happy ? 14 : 6)) * 0.48;
  c.save(); c.translate(-26, -6); c.rotate(-0.55 + wag);
  c.strokeStyle = "#d9944a"; c.lineWidth = 8; c.lineCap = "round";
  c.beginPath(); c.moveTo(0, 0); c.quadraticCurveTo(-14, -14, -8, -26); c.stroke();
  c.restore();

  c.fillStyle = "#e6a456"; rr(c, -28, -14, 52, 32, 15); c.fill();
  c.fillStyle = "#f7d49c"; c.beginPath(); c.ellipse(18, 2, 12, 14, 0.2, 0, 7); c.fill();
  c.fillStyle = "#d9944a";
  for (const lx of [-20, -8, 12, 22]) { rr(c, lx - 4, 12, 8, 16, 4); c.fill(); }

  const bob = Math.sin(t * 5) * 1.5;
  c.save(); c.translate(24, -22 + bob);
  c.fillStyle = "#e6a456"; c.beginPath(); c.arc(0, 0, 19, 0, 7); c.fill();
  c.fillStyle = "#b8732d";
  c.beginPath(); c.ellipse(-15, 2, 6, 13, 0.35, 0, 7); c.fill();
  c.beginPath(); c.ellipse(15, 2, 6, 13, -0.35, 0, 7); c.fill();
  c.fillStyle = "#fce4be"; c.beginPath(); c.ellipse(3, 6, 11, 8, 0, 0, 7); c.fill();
  c.fillStyle = "#2b1d14"; c.beginPath(); c.ellipse(4, 2, 4, 2.8, 0, 0, 7); c.fill();
  if (happy) {
    c.fillStyle = "rgba(255, 110, 125, 0.35)";
    c.beginPath(); c.ellipse(-9, 3, 4, 2.5, 0, 0, 7); c.ellipse(13, 3, 4, 2.5, 0, 0, 7); c.fill();
  }
  if (happy && Math.sin(t * 2.6) > -0.35) {
    c.strokeStyle = "#2b1d14"; c.lineWidth = 2.2; c.lineCap = "round";
    c.beginPath(); c.arc(-6, -4, 3.5, Math.PI, 0); c.stroke();
    c.beginPath(); c.arc(9, -4, 3.5, Math.PI, 0); c.stroke();
  } else {
    c.fillStyle = "#2b1d14"; c.beginPath(); c.arc(-6, -4, 2.6, 0, 7); c.arc(9, -4, 2.6, 0, 7); c.fill();
    c.fillStyle = "#fff"; c.beginPath(); c.arc(-7, -5, 1, 0, 7); c.arc(8, -5, 1, 0, 7); c.fill();
  }
  c.fillStyle = "#ff6b81"; c.beginPath(); c.ellipse(4, 12, 3.5, 4.5 + Math.sin(t * 9) * 0.8, 0, 0, 7); c.fill();
  c.strokeStyle = "#d93848"; c.lineWidth = 4; c.beginPath(); c.moveTo(-10, 16); c.quadraticCurveTo(0, 20, 12, 16); c.stroke();
  c.restore();
  c.restore();
}

function drawParkBg(c, x, y, w, h, t) {
  const sky = c.createLinearGradient(0, y, 0, y + h * 0.68);
  sky.addColorStop(0, "#7ec8ff"); sky.addColorStop(1, "#daf4ff");
  c.fillStyle = sky; c.fillRect(x, y, w, h * 0.68);
  c.fillStyle = "#ffd95a"; c.beginPath(); c.arc(x + w * 0.84, y + h * 0.22, 18, 0, 7); c.fill();
  const cx = x + ((w * 0.25 + t * 10) % (w + 40)) - 20;
  c.fillStyle = "rgba(255,255,255,.88)";
  c.beginPath(); c.arc(cx, y + h * 0.22, 12, 0, 7); c.arc(cx + 12, y + h * 0.20, 15, 0, 7); c.arc(cx + 25, y + h * 0.23, 11, 0, 7); c.fill();
  // Distant bush silhouette for depth
  c.fillStyle = "#7bc96f";
  c.beginPath(); c.arc(x + 36, y + h * 0.62, 24, 0, 7); c.arc(x + 62, y + h * 0.61, 20, 0, 7); c.arc(x + w - 34, y + h * 0.62, 22, 0, 7); c.fill();
  const gr = c.createLinearGradient(0, y + h * 0.62, 0, y + h);
  gr.addColorStop(0, "#62b955"); gr.addColorStop(1, "#3b8736");
  c.fillStyle = gr; c.fillRect(x, y + h * 0.62, w, h * 0.38);
}

function drawNodesBar(c, x, y, w, h, nodes, t) {
  if (!nodes || !nodes.length) return;
  const n = nodes.length, bw = Math.min(104, (w - 24 - (n - 1) * 8) / n), tot = n * bw + (n - 1) * 8;
  const x0 = x + (w - tot) / 2, by = y + h - 32;
  nodes.forEach((lbl, idx) => {
    const active = Math.floor((t * 0.8) % n) === idx;
    const bx = x0 + idx * (bw + 8);
    c.fillStyle = active ? "rgba(255, 138, 42, 0.96)" : "rgba(16, 26, 52, 0.86)";
    rr(c, bx, by, bw, 22, 11); c.fill();
    c.strokeStyle = active ? "#fff2c6" : "rgba(255,255,255,.22)"; c.lineWidth = 1.2; c.stroke();
    c.fillStyle = active ? "#1a0f05" : "#eef3ff";
    c.font = `700 11px ${UIF}`; c.textAlign = "center"; c.textBaseline = "middle";
    let tt = lbl; while (c.measureText(tt).width > bw - 10 && tt.length > 3) tt = tt.slice(0, -1);
    c.fillText(tt, bx + bw / 2, by + 11);
  });
}

/* ================= scene renderers ================= */
function scenePetLove(c, x, y, w, h, ct, clip) {
  drawParkBg(c, x, y, w, h, ct);
  const enter = lim(ct / 1.1, 0, 1);
  const dogX = x + w * (0.86 - 0.25 * enter);
  const dogY = y + h * 0.68;

  const px = x + w * 0.34, py = y + h * 0.66;
  c.save();
  c.fillStyle = "#2d64b8"; c.beginPath(); c.ellipse(px - 8, py - 18, 22, 26, 0.28, 0, 7); c.fill();
  c.fillStyle = "#263147"; rr(c, px - 28, py - 2, 34, 16, 8); c.fill();
  const nod = Math.sin(ct * 2.5) * 1.5;
  c.fillStyle = "#f0c29c"; c.beginPath(); c.arc(px + 4, py - 50 + nod, 16, 0, 7); c.fill();
  c.fillStyle = "#2b1d14"; c.beginPath(); c.arc(px + 1, py - 54 + nod, 16, Math.PI * 0.85, Math.PI * 2.05); c.fill();
  // Happy curved eye + warm smile looking down at dog
  c.strokeStyle = "#2b1d14"; c.lineWidth = 2; c.lineCap = "round";
  c.beginPath(); c.arc(px + 11, py - 50 + nod, 3, Math.PI, 0); c.stroke();
  c.strokeStyle = "#b54852"; c.lineWidth = 2; c.beginPath(); c.arc(px + 10, py - 45 + nod, 5, 0.1, 1.5); c.stroke();

  const strokeOff = enter > 0.82 ? Math.sin(ct * 5.2) * 9 : 0;
  const hx = dogX + 12 + strokeOff, hy = dogY - 39 + Math.abs(strokeOff) * 0.22;
  c.strokeStyle = "#2d64b8"; c.lineWidth = 11; c.lineCap = "round";
  c.beginPath(); c.moveTo(px + 2, py - 26); c.quadraticCurveTo(px + 34, py - 34, hx - 8, hy); c.stroke();
  c.fillStyle = "#f0c29c"; c.beginPath(); c.ellipse(hx, hy, 9, 5.5, 0.15, 0, 7); c.fill();
  c.restore();

  drawCuteDog(c, dogX, dogY, 1.05, ct, enter > 0.8);
  drawParticles(c, x, y, w, h, "love", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function scenePetPlay(c, x, y, w, h, ct, clip) {
  drawParkBg(c, x, y, w, h, ct);
  const bx = x + w * (0.28 + 0.44 * (0.5 + 0.5 * Math.sin(ct * 2.2)));
  const by = y + h * 0.68 - Math.abs(Math.sin(ct * 4.4)) * 42;
  c.fillStyle = "#ff7a1a"; c.beginPath(); c.arc(bx, by, 10, 0, 7); c.fill();
  c.strokeStyle = "#ffe699"; c.lineWidth = 2; c.beginPath(); c.arc(bx - 2, by - 2, 5, 0, 3); c.stroke();
  const leap = Math.abs(Math.sin(ct * 3.6)) * 18;
  drawCuteDog(c, x + w * 0.44 + Math.sin(ct * 2) * 18, y + h * 0.68 - leap, 1.0, ct, true);
  drawParticles(c, x, y, w, h, "joy", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneProtectGuard(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#172b52"); bg.addColorStop(1, "#0f1c38");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  c.fillStyle = "#2b4270"; c.fillRect(x + 28, y + h * 0.44, 72, 52);
  c.fillStyle = "#c8a24a"; c.beginPath(); c.moveTo(x + 20, y + h * 0.44); c.lineTo(x + 64, y + h * 0.24); c.lineTo(x + 108, y + h * 0.44); c.closePath(); c.fill();
  c.fillStyle = "#ffe58f"; c.fillRect(x + 54, y + h * 0.56, 20, 22);
  const sx = x + w * 0.58, sy = y + h * 0.46;
  for (let k = 0; k < 3; k++) {
    const r = 18 + ((ct * 36 + k * 24) % 64);
    c.strokeStyle = `rgba(67, 196, 106, ${1 - r / 84})`; c.lineWidth = 2.2;
    c.beginPath(); c.arc(sx, sy, r, 0, 7); c.stroke();
  }
  drawCuteDog(c, x + w * 0.58, y + h * 0.64, 0.96, ct, false);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneCareHealth(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#163547"); bg.addColorStop(1, "#0e2230");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const pulse = 1 + Math.pow(Math.max(0, Math.sin(ct * 4)), 6) * 0.16;
  drawHeart(c, x + w * 0.26, y + h * 0.34, 2.2 * pulse, 0.95, "#ff5c7a");
  c.strokeStyle = "#43c46a"; c.lineWidth = 3; c.beginPath();
  for (let i = 0; i <= 42; i++) {
    const px = x + w * 0.40 + i * 4.2, ph = ((i / 42) - (ct * 0.65) % 1 + 1) % 1;
    const py = y + h * 0.46 - (ph < 0.08 ? Math.sin((ph / 0.08) * Math.PI) * 22 : ph < 0.14 ? -10 : 0);
    if (i === 0) c.moveTo(px, py); else c.lineTo(px, py);
  }
  c.stroke();
  drawParticles(c, x, y, w, h, "love", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneScienceLab(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#172244"); bg.addColorStop(1, "#0d142b");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  // Bubbling flask on left
  const fx = x + w * 0.32, fy = y + h * 0.68;
  c.fillStyle = "rgba(86, 210, 255, 0.22)";
  c.beginPath(); c.moveTo(fx - 10, fy - 48); c.lineTo(fx + 10, fy - 48); c.lineTo(fx + 28, fy); c.lineTo(fx - 28, fy); c.closePath(); c.fill();
  c.fillStyle = "#39d99a";
  c.beginPath(); c.moveTo(fx - 18, fy - 20); c.lineTo(fx + 18, fy - 20); c.lineTo(fx + 26, fy); c.lineTo(fx - 26, fy); c.closePath(); c.fill();
  c.strokeStyle = "#a3d8ff"; c.lineWidth = 2.5;
  c.beginPath(); c.moveTo(fx - 10, fy - 52); c.lineTo(fx - 10, fy - 42); c.lineTo(fx - 28, fy); c.lineTo(fx + 28, fy); c.lineTo(fx + 10, fy - 42); c.lineTo(fx + 10, fy - 52); c.stroke();
  for (let k = 0; k < 4; k++) {
    const bp = (ct * 0.85 + k * 0.26) % 1;
    c.fillStyle = `rgba(140, 255, 220, ${1 - bp})`;
    c.beginPath(); c.arc(fx + Math.sin(k * 2 + bp * 4) * 8, fy - 10 - bp * 44, 3.2, 0, 7); c.fill();
  }
  // Orbiting atom on right
  const ax = x + w * 0.68, ay = y + h * 0.45;
  c.fillStyle = "#ff8c3a"; c.beginPath(); c.arc(ax, ay, 8, 0, 7); c.fill();
  for (let k = 0; k < 3; k++) {
    c.save(); c.translate(ax, ay); c.rotate((k * Math.PI) / 3);
    c.strokeStyle = "rgba(120, 200, 255, 0.5)"; c.lineWidth = 1.6;
    c.beginPath(); c.ellipse(0, 0, 34, 13, 0, 0, 7); c.stroke();
    const ea = ct * 3.2 + k * 2.1;
    c.fillStyle = "#5ef2ff"; c.beginPath(); c.arc(Math.cos(ea) * 34, Math.sin(ea) * 13, 3.5, 0, 7); c.fill();
    c.restore();
  }
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneSpaceCosmos(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#0b1128"); bg.addColorStop(1, "#181d42");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  for (let k = 0; k < 16; k++) {
    const sx = x + ((k * 67) % (w - 20)) + 10, sy = y + ((k * 43) % (h - 50)) + 15;
    c.fillStyle = `rgba(255,255,255,${0.35 + 0.5 * Math.sin(ct * 3 + k)})`;
    c.beginPath(); c.arc(sx, sy, 1.5, 0, 7); c.fill();
  }
  // Ringed planet + orbiting moon
  const px = x + w * 0.5, py = y + h * 0.45;
  c.fillStyle = "#f2a64a"; c.beginPath(); c.arc(px, py, 24, 0, 7); c.fill();
  c.strokeStyle = "rgba(255, 226, 150, 0.78)"; c.lineWidth = 4;
  c.beginPath(); c.ellipse(px, py, 42, 11, -0.25, 0, 7); c.stroke();
  const ma = ct * 1.4;
  c.fillStyle = "#9fd8ff"; c.beginPath(); c.arc(px + Math.cos(ma) * 68, py + Math.sin(ma) * 30, 7, 0, 7); c.fill();
  // Cute rocket gliding
  const rx = x + w * (0.15 + ((ct * 0.22) % 0.72)), ry = y + h * 0.34 - Math.sin(ct * 2) * 12;
  c.save(); c.translate(rx, ry); c.rotate(0.45);
  c.fillStyle = "#ff5b4a"; c.beginPath(); c.moveTo(-12, 6); c.lineTo(-22 - Math.sin(ct * 20) * 4, 0); c.lineTo(-12, -6); c.closePath(); c.fill();
  c.fillStyle = "#f5f7fc"; rr(c, -12, -7, 24, 14, 7); c.fill();
  c.fillStyle = "#3a84e8"; c.beginPath(); c.arc(4, 0, 3.5, 0, 7); c.fill();
  c.restore();
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneCodeBuild(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#121a30"); bg.addColorStop(1, "#0b1020");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  // Dark code editor card on left
  rr(c, x + 22, y + 38, 168, 108, 10); c.fillStyle = "#1b2642"; c.fill();
  c.strokeStyle = "#3b4f82"; c.lineWidth = 1.5; c.stroke();
  const cols = ["#ff7a59", "#5ee68a", "#5ec8ff", "#ffd56a", "#b48eff"];
  for (let k = 0; k < 5; k++) {
    const prog = lim((ct * 1.2 - k * 0.25) % 2.4, 0.1, 1);
    const lw = (45 + ((k * 37) % 80)) * prog;
    c.fillStyle = cols[k]; rr(c, x + 36, y + 54 + k * 17, lw, 7, 3.5); c.fill();
  }
  // Spinning gear + output sparkle on right
  const gx = x + w * 0.76, gy = y + h * 0.48;
  c.save(); c.translate(gx, gy); c.rotate(ct * 1.4);
  c.fillStyle = "#ff8a2a";
  for (let k = 0; k < 8; k++) { c.rotate(Math.PI / 4); rr(c, -5, -30, 10, 12, 3); c.fill(); }
  c.beginPath(); c.arc(0, 0, 22, 0, 7); c.fill();
  c.fillStyle = "#121a30"; c.beginPath(); c.arc(0, 0, 9, 0, 7); c.fill();
  c.restore();
  drawParticles(c, x, y, w, h, "sparkle", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneLearnBook(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#1f2a4c"); bg.addColorStop(1, "#121932");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const bx = x + w * 0.5, by = y + h * 0.58;
  c.fillStyle = "#c8a24a"; rr(c, bx - 72, by - 40, 144, 72, 8); c.fill();
  c.fillStyle = "#fff9ef";
  rr(c, bx - 66, by - 36, 63, 64, 5); c.fill();
  rr(c, bx + 3, by - 36, 63, 64, 5); c.fill();
  // Animated turning page
  const flip = Math.sin(ct * 1.8);
  c.fillStyle = "#f2e6cf";
  c.beginPath(); c.moveTo(bx, by - 36); c.lineTo(bx + flip * 60, by - 32); c.lineTo(bx + flip * 60, by + 26); c.lineTo(bx, by + 28); c.closePath(); c.fill();
  drawParticles(c, x, y, w, h, "sparkle", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneNatureGrow(c, x, y, w, h, ct, clip) {
  drawParkBg(c, x, y, w, h, ct);
  const sx = x + w * 0.84, sy = y + h * 0.22;
  c.strokeStyle = "rgba(255, 224, 102, 0.85)"; c.lineWidth = 2.5;
  for (let k = 0; k < 8; k++) {
    const a = ct * 0.8 + (k * Math.PI) / 4;
    c.beginPath(); c.moveTo(sx + Math.cos(a) * 22, sy + Math.sin(a) * 22); c.lineTo(sx + Math.cos(a) * 30, sy + Math.sin(a) * 30); c.stroke();
  }
  const grow = lim(0.45 + ct * 0.25, 0.45, 1.0);
  const sway = Math.sin(ct * 2) * 5;
  const px = x + w * 0.48, py = y + h * 0.72;
  c.strokeStyle = "#2b7a38"; c.lineWidth = 6; c.lineCap = "round";
  c.beginPath(); c.moveTo(px, py); c.quadraticCurveTo(px + sway * 0.5, py - 35 * grow, px + sway, py - 68 * grow); c.stroke();
  c.fillStyle = "#48c75a";
  c.beginPath(); c.ellipse(px - 14 + sway * 0.5, py - 42 * grow, 15 * grow, 8 * grow, -0.5, 0, 7); c.fill();
  c.beginPath(); c.ellipse(px + 14 + sway * 0.6, py - 52 * grow, 15 * grow, 8 * grow, 0.5, 0, 7); c.fill();
  drawParticles(c, x, y, w, h, "nature", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneFlowOrCycle(c, x, y, w, h, ct, isCycle, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#192647"); bg.addColorStop(1, "#0e172e");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const nodes = (clip.nodes && clip.nodes.length ? clip.nodes : ["💡 Step 1", "⚙️ Process", "✅ Result"]).slice(0, 3);
  const cy = y + h * 0.52;
  if (isCycle) {
    const cx = x + w * 0.5, R = 52;
    c.strokeStyle = "rgba(255,213,74,.35)"; c.lineWidth = 3; c.setLineDash([7, 5]);
    c.beginPath(); c.arc(cx, cy + 4, R, 0, 7); c.stroke(); c.setLineDash([]);
    const orbA = ct * 1.6;
    c.fillStyle = "#ff7a1a"; c.beginPath(); c.arc(cx + Math.cos(orbA) * R, cy + 4 + Math.sin(orbA) * R, 6.5, 0, 7); c.fill();
    nodes.forEach((lbl, k) => {
      const a = -Math.PI / 2 + (k * Math.PI * 2) / nodes.length;
      const nx = cx + Math.cos(a) * R, ny = cy + 4 + Math.sin(a) * R;
      const act = Math.abs(((orbA - a + Math.PI * 3) % (Math.PI * 2)) - Math.PI) > 2.3;
      c.fillStyle = act ? "#ff7a1a" : "#253966"; rr(c, nx - 46, ny - 14, 92, 28, 12); c.fill();
      c.strokeStyle = act ? "#fff" : "#5b79b8"; c.lineWidth = 1.5; c.stroke();
      c.fillStyle = act ? "#1a0f05" : "#f2f5fc"; c.font = `700 12px ${UIF}`; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText(lbl, nx, ny);
    });
  } else {
    const n = nodes.length, bw = 92, gap = 22, tot = n * bw + (n - 1) * gap, x0 = x + (w - tot) / 2;
    const prog = (ct * 0.65) % 1;
    c.strokeStyle = "rgba(255,213,74,.45)"; c.lineWidth = 3;
    c.beginPath(); c.moveTo(x0 + bw / 2, cy); c.lineTo(x0 + tot - bw / 2, cy); c.stroke();
    c.fillStyle = "#ff7a1a"; c.beginPath(); c.arc(x0 + bw / 2 + prog * (tot - bw), cy, 6.5, 0, 7); c.fill();
    nodes.forEach((lbl, k) => {
      const bx = x0 + k * (bw + gap), act = Math.floor(prog * n) === k;
      c.fillStyle = act ? "#ff7a1a" : "#243763"; rr(c, bx, cy - 22, bw, 44, 12); c.fill();
      c.strokeStyle = act ? "#fff4d1" : "#5c7bc2"; c.lineWidth = 2; c.stroke();
      c.fillStyle = act ? "#1a0f05" : "#eef3ff"; c.font = `700 12px ${UIF}`; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText(lbl, bx + bw / 2, cy);
    });
  }
}

function sceneNetwork(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#11243e"); bg.addColorStop(1, "#0a1628");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const pts = [[0.22, 0.34], [0.5, 0.5], [0.78, 0.34], [0.28, 0.66], [0.72, 0.66]].map(([px, py]) => [x + w * px, y + h * py]);
  const hub = pts[1];
  pts.forEach((pt, idx) => {
    if (idx === 1) return;
    c.strokeStyle = "rgba(86, 180, 255, 0.45)"; c.lineWidth = 2;
    c.beginPath(); c.moveTo(hub[0], hub[1]); c.lineTo(pt[0], pt[1]); c.stroke();
    const q = (ct * 0.9 + idx * 0.23) % 1;
    c.fillStyle = "#5ef2d6"; c.beginPath(); c.arc(hub[0] + (pt[0] - hub[0]) * q, hub[1] + (pt[1] - hub[1]) * q, 4, 0, 7); c.fill();
  });
  pts.forEach((pt, idx) => {
    c.fillStyle = idx === 1 ? "#ff7a1a" : "#27518a"; c.beginPath(); c.arc(pt[0], pt[1], idx === 1 ? 15 : 10, 0, 7); c.fill();
    c.strokeStyle = "#8ce0ff"; c.lineWidth = 1.8; c.stroke();
  });
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneChartUp(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#172b46"); bg.addColorStop(1, "#0d1a2e");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const base = y + h * 0.72, hs = [34, 52, 72, 96];
  const grow = lim(ct * 1.1, 0.15, 1), wave = 0.94 + 0.06 * Math.sin(ct * 2.4);
  hs.forEach((bh, k) => {
    const bx = x + 64 + k * 56, hNow = bh * grow * wave;
    c.fillStyle = k === 3 ? "#ff7a1a" : "#3a84e8";
    rr(c, bx, base - hNow, 34, hNow, 6); c.fill();
  });
  c.strokeStyle = "#5ee68a"; c.lineWidth = 3.5; c.lineCap = "round";
  c.beginPath(); c.moveTo(x + 56, base - 28 * grow); c.quadraticCurveTo(x + 150, base - 58 * grow, x + 266, base - 104 * grow); c.stroke();
  drawParticles(c, x, y, w, h, "sparkle", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneTeamwork(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#242c54"); bg.addColorStop(1, "#131936");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const drawPerson = (px, py, col, dir) => {
    const bob = Math.sin(ct * 3 + dir) * 2;
    c.fillStyle = col; rr(c, px - 18, py - 10, 36, 44, 14); c.fill();
    c.fillStyle = "#f0c29c"; c.beginPath(); c.arc(px, py - 24 + bob, 14, 0, 7); c.fill();
    c.fillStyle = "#2b1d14"; c.beginPath(); c.arc(px, py - 28 + bob, 14, Math.PI, 0); c.fill();
    c.strokeStyle = col; c.lineWidth = 9; c.lineCap = "round";
    c.beginPath(); c.moveTo(px + dir * 10, py + 4); c.lineTo(px + dir * 32, py - 10 + Math.sin(ct * 4) * 6); c.stroke();
  };
  drawPerson(x + w * 0.34, y + h * 0.56, "#3a84e8", 1);
  drawPerson(x + w * 0.66, y + h * 0.56, "#e8684a", -1);
  drawParticles(c, x, y, w, h, "sparkle", ct);
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function sceneWarningFix(c, x, y, w, h, ct, clip) {
  const bg = c.createLinearGradient(0, y, 0, y + h); bg.addColorStop(0, "#331e28"); bg.addColorStop(1, "#1c1218");
  c.fillStyle = bg; c.fillRect(x, y, w, h);
  const pulse = 1 + Math.sin(ct * 5) * 0.08;
  c.save(); c.translate(x + w * 0.32, y + h * 0.48); c.scale(pulse, pulse);
  c.fillStyle = "#ffb830";
  c.beginPath(); c.moveTo(0, -28); c.lineTo(28, 22); c.lineTo(-28, 22); c.closePath(); c.fill();
  c.fillStyle = "#1a0f05"; c.font = `800 26px ${UIF}`; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText("!", 0, 4);
  c.restore();
  c.strokeStyle = "rgba(255,255,255,.55)"; c.lineWidth = 3; c.beginPath(); c.moveTo(x + w * 0.46, y + h * 0.48); c.lineTo(x + w * 0.58, y + h * 0.48); c.stroke();
  c.fillStyle = "#43c46a"; c.beginPath(); c.arc(x + w * 0.72, y + h * 0.48, 24, 0, 7); c.fill();
  c.strokeStyle = "#fff"; c.lineWidth = 4; c.beginPath(); c.moveTo(x + w * 0.68, y + h * 0.48); c.lineTo(x + w * 0.71, y + h * 0.52); c.lineTo(x + w * 0.77, y + h * 0.43); c.stroke();
  drawNodesBar(c, x, y, w, h, clip.nodes, ct);
}

function drawSpokenStrip(c, x, y, w, h, spoken, nodes, frac, t) {
  const sy = y + h - 36;
  c.fillStyle = "rgba(10, 16, 36, 0.88)";
  c.fillRect(x, sy, w, 36);
  c.strokeStyle = "rgba(255, 145, 48, 0.4)"; c.lineWidth = 1;
  c.beginPath(); c.moveTo(x, sy); c.lineTo(x + w, sy); c.stroke();

  const raw = String(spoken || "").replace(/\s+/g, " ").trim();
  const words = raw ? raw.split(" ") : [];
  if (words.length >= 2) {
    const activeIdx = Math.min(words.length - 1, Math.floor(lim(frac || 0, 0, 0.999) * words.length));
    const winStart = Math.max(0, Math.min(words.length - 6, activeIdx - 2));
    const slice = words.slice(winStart, winStart + 6);
    c.font = `700 12px ${UIF}`; c.textBaseline = "middle";
    const widths = slice.map((wd) => c.measureText(wd + " ").width);
    const totalW = widths.reduce((a, b) => a + b, 0);
    let cx = x + Math.max(12, (w - totalW) / 2);
    const cy = sy + 17;
    slice.forEach((wd, k) => {
      const isCur = (winStart + k) === activeIdx;
      const isPast = (winStart + k) < activeIdx;
      if (isCur) {
        c.fillStyle = "rgba(255, 145, 48, 0.28)";
        rr(c, cx - 4, cy - 10, widths[k] + 4, 20, 6); c.fill();
        c.fillStyle = "#ffd54a";
      } else {
        c.fillStyle = isPast ? "#e2ebff" : "rgba(200, 214, 240, 0.58)";
      }
      c.textAlign = "left";
      c.fillText(wd, cx, cy);
      cx += widths[k];
    });
  } else {
    drawNodesBar(c, x, y, w, h, nodes, t);
  }
}

function sceneCustomIllust(c, x, y, w, h, ct, clip, frac, spoken) {
  const im = getClipImg(clip.prompt);
  if (im) {
    const z = 1.04 + 0.09 * (0.5 + 0.5 * Math.sin(ct * 0.85));
    const sw = im.width / z, sh = (sw * h) / w;
    const sx = (im.width - sw) * (0.5 + 0.16 * Math.sin(ct * 0.55));
    const sy = lim((im.height - sh) * 0.42, 0, Math.max(0, im.height - sh));
    c.drawImage(im, sx, sy, sw, Math.min(sh, im.height), x, y, w, h);
    // Subtle dark gradient at bottom so live spoken words stay super readable
    const shade = c.createLinearGradient(0, y + h * 0.55, 0, y + h);
    shade.addColorStop(0, "rgba(10, 16, 36, 0)");
    shade.addColorStop(1, "rgba(10, 16, 36, 0.72)");
    c.fillStyle = shade; c.fillRect(x, y + h * 0.55, w, h * 0.45);
    drawParticles(c, x, y, w, h, clip.mood, ct);
    drawSpokenStrip(c, x, y, w, h, spoken, clip.nodes, frac, ct);
  } else {
    // Rich visual flow while the custom 2D artwork loads
    sceneFlowOrCycle(c, x, y, w, h, ct, false, clip);
    drawSpokenStrip(c, x, y, w, h, spoken, clip.nodes, frac, ct);
  }
}

function drawBox(c, x, y, w, h, clip, t, frac, spoken) {
  const data = clip || { scene: "custom_illust", label: "Visual Story", mood: "sparkle", nodes: ["💡 Topic", "✨ Visual"] };
  const key = `${data.scene}|${data.label}|${(data.nodes || []).join()}`;
  if (key !== lastKey) { lastKey = key; enterT = t; }
  const ct = Math.max(0, t - enterT);
  const fade = lim(ct / 0.28, 0.25, 1);

  c.save();
  c.shadowColor = "rgba(0,0,0,0.55)"; c.shadowBlur = 18;
  rr(c, x, y, w, h, 18); c.fillStyle = "#101a34"; c.fill();
  c.shadowBlur = 0;

  c.save(); rr(c, x, y, w, h, 18); c.clip();
  c.globalAlpha = fade;
  const sc = data.scene;
  if (sc === "science_lab") sceneScienceLab(c, x, y, w, h, ct, data);
  else if (sc === "space_cosmos") sceneSpaceCosmos(c, x, y, w, h, ct, data);
  else if (sc === "code_build") sceneCodeBuild(c, x, y, w, h, ct, data);
  else if (sc === "learn_book") sceneLearnBook(c, x, y, w, h, ct, data);
  else if (sc === "nature_grow") sceneNatureGrow(c, x, y, w, h, ct, data);
  else if (sc === "cycle") sceneFlowOrCycle(c, x, y, w, h, ct, true, data);
  else if (sc === "network") sceneNetwork(c, x, y, w, h, ct, data);
  else if (sc === "chart_up") sceneChartUp(c, x, y, w, h, ct, data);
  else sceneCustomIllust(c, x, y, w, h, ct, data, frac, spoken);
  if (sc !== "custom_illust" && sc !== "flow") drawSpokenStrip(c, x, y, w, h, spoken, data.nodes, frac, ct);
  c.globalAlpha = 1;

  const badge = `✨ ${data.label || "Live Visual"}`;
  c.font = `700 12px ${UIF}`;
  const bw = Math.min(w - 20, c.measureText(badge).width + 22);
  c.fillStyle = "rgba(13, 21, 42, 0.88)"; rr(c, x + 10, y + 8, bw, 24, 12); c.fill();
  c.fillStyle = "#ffd56a"; c.textAlign = "left"; c.textBaseline = "middle";
  c.fillText(badge, x + 21, y + 20);

  // Synced timeline progress strip at bottom of corner card
  if (frac > 0) {
    c.fillStyle = "rgba(255, 145, 48, 0.95)";
    c.fillRect(x, y + h - 3.5, w * lim(frac, 0, 1), 3.5);
  }
  c.restore();

  c.strokeStyle = "#ff9130"; c.lineWidth = 3.5; rr(c, x, y, w, h, 18); c.stroke();
  c.restore();
}

window.Explain = { inferClip, drawBox, preload: (clip) => { if (clip && clip.prompt) getClipImg(clip.prompt); } };
})();
