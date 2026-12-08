(() => {
const $ = (id) => document.getElementById(id);
const cv = $("tvCanvas"), ctx = cv.getContext("2d");
const titleEl = $("tvTitle"), cardsEl = $("tvCards"), manualEl = $("tvManualText"), interimEl = $("tvInterim"), statusEl = $("sbStatus");

const COLORS = [
  ["White Chalk", "#ffffff"],
  ["Gold Yellow", "#ffd54a"],
  ["Bright Orange", "#ff7a1a"],
  ["Coral Red", "#ff4f64"],
  ["Mint Green", "#43d97b"],
  ["Sky Blue", "#38bdf8"],
  ["Lavender", "#b78bfa"],
  ["Hot Pink", "#f472b6"],
];

const CODING_SUBJECTS = { Python: "python", Java: "java", "C++": "cpp", C: "c", "DSA / Programming": "cpp" };
const STARTERS = {
  python: `# Write Python here (or write with the pencil and click "Pencil -> Code")\nname = "ClassMitra"\nfor i in range(1, 4):\n    print(f"{i}. Hello from {name}!")\n`,
  java: `public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello from ClassMitra Java!");\n        for (int i = 1; i <= 3; i++) {\n            System.out.println("Step " + i);\n        }\n    }\n}\n`,
  cpp: `#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello from ClassMitra C++!" << endl;\n    for (int i = 1; i <= 3; i++) {\n        cout << "Count: " << i << endl;\n    }\n    return 0;\n}\n`,
  c: `#include <stdio.h>\n\nint main() {\n    printf("Hello from ClassMitra C!\\n");\n    for (int i = 1; i <= 3; i++) {\n        printf("Item %d\\n", i);\n    }\n    return 0;\n}\n`,
  javascript: `const name = "ClassMitra";\nfor (let i = 1; i <= 3; i++) {\n  console.log(\`\${i}. Hello from \${name} JS!\`);\n}\n`,
};

let color = COLORS[0][1], brushSize = 5;
let erasing = false, eraserMode = "lasso", eraserSize = 32; // lasso (circle area) or brush
let drawing = false, lastPt = null, downClientPt = null, lassoPts = [], preLassoSnap = null;
let fontSize = 20, smartNotes = true, textEditMode = false, sideMode = "none"; // none | code | visual
let lastStarter = STARTERS.python;
const history = [];

const todayStr = () => new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
$("tvDateBadge").textContent = "📅 " + todayStr();

/* ================= Multi-Page Smart Slides ================= */
const makePage = () => ({
  subject: $("subjectSelect").value,
  talkingAbout: "",
  title: "",
  cards: [],
  manual: "",
  diagramSrc: "",
  diagramCap: "",
  inkDataUrl: "",
  code: $("codeEdit").value || STARTERS.python,
  codeLang: $("codeLang").value || "python",
});

let pages = [makePage()], curIdx = 0;

function saveCurrentPage() {
  const p = pages[curIdx];
  if (!p) return;
  p.subject = $("subjectSelect").value;
  p.title = titleEl.textContent.trim();
  p.manual = manualEl.textContent;
  p.inkDataUrl = cv.toDataURL("image/png");
  p.code = $("codeEdit").value;
  p.codeLang = $("codeLang").value;
}

function renderCards(p) {
  cardsEl.innerHTML = "";
  p.cards.forEach((c) => {
    const d = document.createElement("div");
    const kind = c.kind || "subpoint";
    d.className = "sb-card " + kind;
    if (kind === "subpoint" && c.color) d.style.borderLeftColor = c.color;
    d.style.fontSize = (kind === "common" ? Math.max(15, fontSize - 2.5) : fontSize) + "px";
    if (kind === "common") {
      d.textContent = "• " + c.text;
    } else {
      if (c.label) {
        const kw = document.createElement("span");
        kw.className = "kw";
        kw.style.color = c.color || "#38bdf8";
        kw.textContent = c.label + ":";
        d.append(kw);
      }
      d.append(document.createTextNode(c.text));
    }
    cardsEl.append(d);
  });
}

function loadPage(idx) {
  curIdx = Math.max(0, Math.min(idx, pages.length - 1));
  const p = pages[curIdx];
  $("tvSubjectBadge").textContent = p.subject;
  $("tvSlideBadge").textContent = `Slide ${curIdx + 1}`;
  $("pageLabel").textContent = `Slide ${curIdx + 1} / ${pages.length}`;
  if (p.talkingAbout) { $("tvTopicName").textContent = p.talkingAbout; $("tvTopicPill").hidden = false; }
  else $("tvTopicPill").hidden = true;
  titleEl.textContent = p.title || "";
  manualEl.textContent = p.manual || "";
  renderCards(p);
  if (p.diagramSrc) {
    $("tvDiagramImg").src = p.diagramSrc;
    $("tvDiagramCap").textContent = p.diagramCap || "";
    $("tvDiagramCap").hidden = !p.diagramCap;
    $("tvDiagramWrap").hidden = false;
    $("tvBodyGrid").classList.add("has-diagram");
  } else {
    $("tvDiagramImg").removeAttribute("src");
    $("tvDiagramWrap").hidden = true;
    $("tvBodyGrid").classList.remove("has-diagram");
  }
  hideDiagramDelete();
  ctx.clearRect(0, 0, cv.width, cv.height);
  if (p.inkDataUrl) {
    const im = new Image();
    im.onload = () => ctx.drawImage(im, 0, 0);
    im.src = p.inkDataUrl;
  }
  history.length = 0;
}

function goPage(idx) { saveCurrentPage(); loadPage(idx); }
function createNewPage(autoReason) {
  saveCurrentPage();
  pages.push(makePage());
  loadPage(pages.length - 1);
  if (autoReason) statusEl.textContent = `Slide filled — automatically started Slide ${pages.length}`;
}
$("prevPageBtn").onclick = () => curIdx > 0 && goPage(curIdx - 1);
$("nextPageBtn").onclick = () => curIdx < pages.length - 1 && goPage(curIdx + 1);
$("newPageBtn").onclick = () => createNewPage(false);

function ensureSpaceOrNewPage() {
  const box = $("tvContent");
  if (box.scrollHeight > box.clientHeight + 18 && pages[curIdx].cards.length >= 6) {
    createNewPage(true);
  }
}

/* ================= Side Panel Manager (Subject-Aware: Code vs Visual Storage) ================= */
function setSideMode(mode) {
  sideMode = mode;
  $("codePanel").hidden = mode !== "code";
  $("visualPanel").hidden = mode !== "visual";
  $("tvFrame").classList.toggle("with-side", mode !== "none");
  $("codeBtn").classList.toggle("active", mode === "code");
  $("visualBtn").classList.toggle("active", mode === "visual");
}

function syncSubjectUI(userChanged) {
  const subj = $("subjectSelect").value;
  pages[curIdx].subject = subj;
  $("tvSubjectBadge").textContent = subj;
  const isCoding = subj in CODING_SUBJECTS;
  $("codeBtn").hidden = !isCoding;
  if (!isCoding && sideMode === "code") setSideMode("none");
  if (isCoding) {
    $("codeLang").value = CODING_SUBJECTS[subj];
    $("codeLang").onchange();
  } else if (userChanged && subj !== "General") {
    setSideMode("visual");
  }
  statusEl.textContent = isCoding
    ? `${subj} selected — Coding Studio available (click 💻 Code)`
    : `${subj} selected — use 🎤 Mic or 🗂️ Visual Storage (maps, history, diagrams)`;
}
$("subjectSelect").onchange = () => syncSubjectUI(true);
$("codeBtn").onclick = () => setSideMode(sideMode === "code" ? "none" : "code");
$("closeCodeBtn").onclick = () => setSideMode("none");
$("visualBtn").onclick = () => setSideMode(sideMode === "visual" ? "none" : "visual");
$("closeVisualBtn").onclick = () => setSideMode("none");

/* ================= Colorful Pencils + Thickness Box & Smart TV Area/Brush Eraser ================= */
const pencilBox = $("pencils"), pencilPop = $("pencilPopover"), eraserPop = $("eraserPopover");
function updateLinePreview() {
  $("pencilPreviewLine").style.height = brushSize + "px";
  $("pencilPreviewLine").style.background = color;
  $("pencilSizeVal").textContent = brushSize + " px";
}
updateLinePreview();

COLORS.forEach(([name, hex], idx) => {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "swatch" + (idx === 0 ? " active" : "");
  b.style.background = hex;
  b.title = name;
  b.onclick = (ev) => {
    ev.stopPropagation();
    const same = color === hex && !erasing;
    color = hex; erasing = false;
    $("eraserBtn").classList.remove("active");
    eraserPop.hidden = true;
    if (textEditMode) $("editTxtBtn").click();
    pencilBox.querySelectorAll(".swatch").forEach((s) => s.classList.remove("active"));
    b.classList.add("active");
    updateLinePreview();
    pencilPop.hidden = same ? !pencilPop.hidden : false;
    statusEl.textContent = `Pencil: ${name} (${brushSize} px)`;
  };
  pencilBox.append(b);
});

$("pencilSizeRange").oninput = () => {
  brushSize = +$("pencilSizeRange").value;
  updateLinePreview();
};

$("eraserBtn").onclick = (ev) => {
  ev.stopPropagation();
  pencilPop.hidden = true;
  if (!erasing) {
    erasing = true;
    $("eraserBtn").classList.add("active");
    eraserPop.hidden = false;
  } else {
    eraserPop.hidden = !eraserPop.hidden;
  }
  statusEl.textContent = eraserMode === "lasso"
    ? "Circle Area Eraser — draw around any region to erase it"
    : `Brush Eraser (${eraserSize} px)`;
};

$("erLassoBtn").onclick = () => {
  eraserMode = "lasso"; erasing = true;
  $("erLassoBtn").classList.add("active"); $("erBrushBtn").classList.remove("active");
  $("erBrushCtrl").hidden = true;
  $("erHint").textContent = "Draw a circle around anything on the board to erase that entire area.";
};
$("erBrushBtn").onclick = () => {
  eraserMode = "brush"; erasing = true;
  $("erBrushBtn").classList.add("active"); $("erLassoBtn").classList.remove("active");
  $("erBrushCtrl").hidden = false;
  $("erHint").textContent = "Drag across strokes to erase smoothly with the selected size.";
};
$("erSizeRange").oninput = () => {
  eraserSize = +$("erSizeRange").value;
  $("erSizeVal").textContent = eraserSize + " px";
};

document.addEventListener("click", (ev) => {
  if (!ev.target.closest(".tool-anchor")) { pencilPop.hidden = true; eraserPop.hidden = true; }
});

function pushHistory() {
  if (history.length >= 25) history.shift();
  history.push(ctx.getImageData(0, 0, cv.width, cv.height));
}
$("undoBtn").onclick = () => { if (history.length) { ctx.putImageData(history.pop(), 0, 0); saveCurrentPage(); } };
$("clearDrawBtn").onclick = () => { pushHistory(); ctx.clearRect(0, 0, cv.width, cv.height); saveCurrentPage(); };

function pt(ev) {
  const r = cv.getBoundingClientRect();
  return { x: ((ev.clientX - r.left) * cv.width) / r.width, y: ((ev.clientY - r.top) * cv.height) / r.height };
}

cv.addEventListener("pointerdown", (ev) => {
  ev.preventDefault();
  pencilPop.hidden = true; eraserPop.hidden = true;
  try { cv.setPointerCapture(ev.pointerId); } catch (_) {}
  pushHistory();
  drawing = true; lastPt = pt(ev); downClientPt = { x: ev.clientX, y: ev.clientY };

  if (erasing && eraserMode === "lasso") {
    lassoPts = [lastPt];
    preLassoSnap = ctx.getImageData(0, 0, cv.width, cv.height);
    return;
  }
  ctx.save();
  ctx.globalCompositeOperation = erasing ? "destination-out" : "source-over";
  ctx.fillStyle = color;
  const r = (erasing ? eraserSize : brushSize) / 2;
  ctx.beginPath(); ctx.arc(lastPt.x, lastPt.y, r, 0, Math.PI * 2); ctx.fill();
  ctx.restore();
});

cv.addEventListener("pointermove", (ev) => {
  if (!drawing || !lastPt) return;
  const p = pt(ev);
  if (erasing && eraserMode === "lasso") {
    lassoPts.push(p);
    if (preLassoSnap) ctx.putImageData(preLassoSnap, 0, 0);
    ctx.save();
    ctx.strokeStyle = "#ff7a1a"; ctx.lineWidth = 3; ctx.setLineDash([10, 7]);
    ctx.fillStyle = "rgba(255, 122, 26, 0.14)";
    ctx.beginPath();
    lassoPts.forEach((q, idx) => (idx === 0 ? ctx.moveTo(q.x, q.y) : ctx.lineTo(q.x, q.y)));
    ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
    return;
  }
  ctx.save();
  ctx.globalCompositeOperation = erasing ? "destination-out" : "source-over";
  ctx.strokeStyle = color;
  ctx.lineWidth = erasing ? eraserSize : brushSize;
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  ctx.beginPath(); ctx.moveTo(lastPt.x, lastPt.y); ctx.lineTo(p.x, p.y); ctx.stroke();
  ctx.restore();
  lastPt = p;
});

const stopDraw = (ev) => {
  if (!drawing) return;
  drawing = false; lastPt = null;
  if (erasing && eraserMode === "lasso" && preLassoSnap) {
    ctx.putImageData(preLassoSnap, 0, 0);
    if (lassoPts.length >= 3) {
      ctx.save();
      ctx.beginPath();
      lassoPts.forEach((q, idx) => (idx === 0 ? ctx.moveTo(q.x, q.y) : ctx.lineTo(q.x, q.y)));
      ctx.closePath(); ctx.clip();
      ctx.clearRect(0, 0, cv.width, cv.height);
      ctx.restore();
      statusEl.textContent = "Erased selected circled area";
    }
    lassoPts = []; preLassoSnap = null;
  } else if (ev && downClientPt && !$("tvDiagramWrap").hidden) {
    const dist = Math.hypot(ev.clientX - downClientPt.x, ev.clientY - downClientPt.y);
    const dr = $("tvDiagramWrap").getBoundingClientRect();
    if (dist < 6 && ev.clientX >= dr.left && ev.clientX <= dr.right && ev.clientY >= dr.top && ev.clientY <= dr.bottom) {
      if (history.length) ctx.putImageData(history.pop(), 0, 0);
      toggleDiagramDelete();
    } else if (dist >= 6) {
      hideDiagramDelete();
    }
  }
  downClientPt = null;
  saveCurrentPage();
};
cv.addEventListener("pointerup", stopDraw);
cv.addEventListener("pointercancel", stopDraw);

/* ================= Visual Storage & Web Search ================= */
let savedVisuals = [];
try { savedVisuals = JSON.parse(localStorage.getItem("cm_vis_store") || "[]"); } catch (_) {}

function saveToStorage(item) {
  if (!item || !item.url) return;
  if (savedVisuals.some((x) => x.url === item.url)) return;
  savedVisuals.unshift({ title: item.title || "Visual", url: item.url });
  savedVisuals = savedVisuals.slice(0, 12);
  try { localStorage.setItem("cm_vis_store", JSON.stringify(savedVisuals)); } catch (_) {}
  renderStorage();
}

function hideDiagramDelete() {
  $("tvDiagramDelBtn").hidden = true;
  $("tvDiagramWrap").classList.remove("selected");
}

function toggleDiagramDelete() {
  if ($("tvDiagramWrap").hidden) return;
  const show = $("tvDiagramDelBtn").hidden;
  if (show) {
    const br = $("tvBoardWrap").getBoundingClientRect();
    const dr = $("tvDiagramWrap").getBoundingClientRect();
    $("tvDiagramDelBtn").style.top = Math.max(8, dr.top - br.top + 10) + "px";
    $("tvDiagramDelBtn").style.right = Math.max(8, br.right - dr.right + 10) + "px";
    $("tvDiagramDelBtn").hidden = false;
    $("tvDiagramWrap").classList.add("selected");
  } else {
    hideDiagramDelete();
  }
}

$("tvDiagramWrap").onclick = () => toggleDiagramDelete();
$("tvDiagramDelBtn").onclick = (ev) => {
  ev.stopPropagation();
  pages[curIdx].diagramSrc = "";
  pages[curIdx].diagramCap = "";
  $("tvDiagramImg").removeAttribute("src");
  $("tvDiagramWrap").hidden = true;
  $("tvBodyGrid").classList.remove("has-diagram");
  hideDiagramDelete();
  saveCurrentPage();
  statusEl.textContent = `Deleted image from Slide ${curIdx + 1}`;
};

function insertVisualOnSlide(url, cap) {
  if (!url) return;
  pages[curIdx].diagramSrc = url;
  pages[curIdx].diagramCap = cap || "";
  $("tvDiagramImg").src = url;
  $("tvDiagramCap").textContent = cap || "";
  $("tvDiagramCap").hidden = !cap;
  $("tvDiagramWrap").hidden = false;
  $("tvBodyGrid").classList.add("has-diagram");
  hideDiagramDelete();
  saveToStorage({ title: cap || "Board Visual", url });
  statusEl.textContent = `Added "${cap || "visual"}" onto Slide ${curIdx + 1} (click image to Delete)`;
}

function renderVisualGrid(container, items) {
  container.innerHTML = "";
  items.forEach((it) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "vis-item";
    const im = document.createElement("img"); im.src = it.url; im.alt = it.title || "Visual";
    const sp = document.createElement("span"); sp.textContent = it.title || it.source || "Use visual";
    b.append(im, sp);
    b.onclick = () => insertVisualOnSlide(it.url, it.title);
    container.append(b);
  });
}

function renderStorage() { renderVisualGrid($("visStorage"), savedVisuals); }
renderStorage();
$("visClearStore").onclick = () => { savedVisuals = []; try { localStorage.removeItem("cm_vis_store"); } catch (_) {} renderStorage(); };

async function runVisualSearch(queryText) {
  const q = (queryText || $("visSearchInput").value).trim();
  if (!q) return;
  $("visSearchInput").value = q;
  $("visSearchBtn").disabled = true;
  $("visSummary").hidden = true;
  $("visResults").innerHTML = "";
  statusEl.textContent = `Searching visuals & facts for "${q}"…`;
  try {
    const r = await fetch(`/smart_search?q=${encodeURIComponent(q)}&subject=${encodeURIComponent($("subjectSelect").value)}`);
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Search failed");
    $("visGoogleWeb").href = d.google_url;
    $("visGoogleImg").href = d.google_images_url;
    $("visGoogleRow").hidden = false;
    if (d.summary) {
      $("visSummary").textContent = (d.wiki_title ? d.wiki_title + ": " : "") + d.summary;
      $("visSummary").hidden = false;
    }
    renderVisualGrid($("visResults"), d.images || []);
    (d.images || []).slice(0, 2).forEach(saveToStorage);
    statusEl.textContent = `Found ${(d.images || []).length} visual(s) for "${q}" — click one to put it on the board`;
  } catch (e) {
    statusEl.textContent = e.message;
  } finally {
    $("visSearchBtn").disabled = false;
  }
}
$("visSearchBtn").onclick = () => runVisualSearch();
$("visSearchInput").addEventListener("keydown", (ev) => { if (ev.key === "Enter") runVisualSearch(); });

/* ================= Text Controls & Smart Voice Formatting ================= */
$("smartToggleBtn").onclick = () => {
  smartNotes = !smartNotes;
  $("smartToggleBtn").classList.toggle("active", smartNotes);
  $("smartToggleBtn").textContent = smartNotes ? "✨ Smart Notes: ON" : "✨ Smart Notes: OFF";
};
$("txtUp").onclick = () => { fontSize = Math.min(34, fontSize + 2); manualEl.style.fontSize = (fontSize + 2) + "px"; renderCards(pages[curIdx]); };
$("txtDown").onclick = () => { fontSize = Math.max(15, fontSize - 2); manualEl.style.fontSize = (fontSize + 2) + "px"; renderCards(pages[curIdx]); };
$("clearTxtBtn").onclick = () => {
  const p = pages[curIdx]; p.talkingAbout = ""; p.title = ""; p.cards = []; p.manual = ""; p.diagramSrc = ""; p.diagramCap = "";
  loadPage(curIdx);
};
$("editTxtBtn").onclick = () => {
  textEditMode = !textEditMode;
  $("editTxtBtn").classList.toggle("active", textEditMode);
  cv.style.pointerEvents = textEditMode ? "none" : "auto";
  if (textEditMode) manualEl.focus();
  statusEl.textContent = textEditMode ? "Text edit mode — click any title or note to type" : "Pencil draw mode";
};

async function applySmartSpeech(speech) {
  const subject = $("subjectSelect").value;
  if (!smartNotes) {
    const cur = manualEl.textContent.trim();
    manualEl.textContent = (cur ? cur + " " : "") + speech;
    saveCurrentPage();
    return;
  }
  statusEl.textContent = `Understanding "${speech.slice(0, 42)}…" (${subject})…`;
  try {
    const r = await fetch("/smart_format", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ speech, subject, current_topic: pages[curIdx].talkingAbout || pages[curIdx].title }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Format failed");
    if (d.talking_about) {
      pages[curIdx].talkingAbout = d.talking_about;
      $("tvTopicName").textContent = d.talking_about;
      $("tvTopicPill").hidden = false;
    }
    if (d.title && !pages[curIdx].title) {
      pages[curIdx].title = d.title;
      titleEl.textContent = d.title;
    }
    const toAdd = [];
    (d.points || []).forEach((pt) => toAdd.push({ kind: pt.level === "common" ? "common" : "subpoint", label: pt.label, text: pt.text, color: pt.color || "#38bdf8" }));
    if (d.definition) toAdd.push({ kind: "def", label: "Definition", text: d.definition, color: "#43d97b" });
    if (d.formula) toAdd.push({ kind: "formula", label: "Formula", text: d.formula, color: "#f472b6" });
    if (d.important) toAdd.push({ kind: "imp", label: "Key Fact", text: d.important, color: "#ff7a1a" });

    for (const item of toAdd) {
      pages[curIdx].cards.push(item);
      renderCards(pages[curIdx]);
      ensureSpaceOrNewPage();
    }
    renderCards(pages[curIdx]);

    if (d.image_prompt || d.image_query) {
      const style = d.image_style === "photo" ? "photo" : "2d";
      const targetIdx = curIdx;
      statusEl.textContent = `Generating exact visual for "${d.image_query || d.talking_about || "topic"}"…`;
      fetch(`/image?style=${style}&exact=1&n=${targetIdx}&q=${encodeURIComponent(d.image_query || d.talking_about || "")}&p=${encodeURIComponent(d.image_prompt || d.image_query || "")}`)
        .then((res) => res.json())
        .then((img) => {
          if (!img.url) return;
          pages[targetIdx].diagramSrc = img.url;
          pages[targetIdx].diagramCap = d.image_query || d.talking_about || "";
          if (targetIdx === curIdx) insertVisualOnSlide(img.url, pages[targetIdx].diagramCap);
          else saveToStorage({ title: pages[targetIdx].diagramCap, url: img.url });
        })
        .catch(() => {});
    } else {
      statusEl.textContent = "Listening… organized title & sub-points on board";
    }
  } catch (e) {
    const cur = manualEl.textContent.trim();
    manualEl.textContent = (cur ? cur + " " : "") + speech;
    saveCurrentPage();
  }
}

const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, listening = false;
function stopMic() {
  listening = false;
  if (rec) { try { rec.onend = null; rec.stop(); } catch (_) {} rec = null; }
  $("micBtn").classList.remove("listening");
  $("tvLed").classList.remove("rec");
  interimEl.hidden = true;
  statusEl.textContent = "Mic stopped";
}
function startMic() {
  if (!SpeechRec) { statusEl.textContent = "Speech recognition requires Chrome or Edge. Click ⌨️ Type to write."; return; }
  rec = new SpeechRec();
  rec.lang = $("micLang").value;
  rec.continuous = true;
  rec.interimResults = true;
  listening = true;
  $("micBtn").classList.add("listening");
  $("tvLed").classList.add("rec");
  statusEl.textContent = "Listening… speak naturally and watch hierarchical notes + accurate visuals appear";

  rec.onresult = (ev) => {
    let interim = "";
    for (let i = ev.resultIndex; i < ev.results.length; i++) {
      const tr = ev.results[i][0].transcript.trim();
      if (ev.results[i].isFinal && tr) applySmartSpeech(tr);
      else interim += tr + " ";
    }
    if (interim.trim()) { interimEl.textContent = "🎤 " + interim.trim(); interimEl.hidden = false; }
    else interimEl.hidden = true;
  };
  rec.onerror = (ev) => {
    if (ev.error === "not-allowed") { statusEl.textContent = "Microphone permission blocked."; stopMic(); }
    else statusEl.textContent = "Mic notice: " + ev.error;
  };
  rec.onend = () => { if (listening) { try { rec.start(); } catch (_) { stopMic(); } } };
  try { rec.start(); } catch (_) { stopMic(); }
}
$("micBtn").onclick = () => (listening ? stopMic() : startMic());
$("micLang").onchange = () => { if (listening) { stopMic(); startMic(); } };

/* ================= Download All Smart TV Slides (ZIP) & Publish to Storage ================= */
let savedBoardZipId = null, savedBoardLectureId = null;

function boardTitle() {
  const first = pages[0] || {};
  return (first.title || first.talkingAbout || pages[curIdx].title || pages[curIdx].talkingAbout || $("subjectSelect").value || "SmartBoard").trim();
}

async function buildBoardZipBlob() {
  saveCurrentPage();
  const prevIdx = curIdx;
  try {
    const zip = new JSZip(), folder = zip.folder("classmitra-smartboard");
    const board = $("tvBoardWrap");
    interimEl.hidden = true;
    for (let i = 0; i < pages.length; i++) {
      loadPage(i);
      await new Promise((r) => setTimeout(r, 90));
      const canvas = await html2canvas(board, { scale: 1.5, useCORS: true, backgroundColor: "#0b1629" });
      folder.file(`smart-slide-${i + 1}.png`, await new Promise((r) => canvas.toBlob(r, "image/png")));
    }
    return await zip.generateAsync({ type: "blob" });
  } finally {
    loadPage(prevIdx);
  }
}

$("dlSlidesBtn").onclick = async () => {
  const btn = $("dlSlidesBtn"), old = btn.textContent;
  btn.disabled = true; btn.textContent = "Preparing ZIP…";
  try {
    const blob = await buildBoardZipBlob();
    const title = boardTitle();
    const fname = window.LectureBridge ? window.LectureBridge.makeFilename(title, "-SmartBoard-Slides.zip") : "classmitra-smartboard-slides.zip";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = fname;
    a.click();
    if (window.LectureBridge) {
      const ctx = window.LectureBridge.getContext({ subject: $("subjectSelect").value });
      const saved = await window.LectureBridge.uploadAsset({
        blob, filename: fname, assetKind: "board_zip", title,
        subject: $("subjectSelect").value || ctx.subject,
        department: ctx.department, year: ctx.year, division: ctx.division,
        publish: true, lectureId: savedBoardLectureId,
      });
      if (saved) savedBoardZipId = saved.id;
      statusEl.textContent = `Downloaded "${fname}" & saved to Admin & Student Storage!`;
    } else {
      statusEl.textContent = `Downloaded ${pages.length} slide(s)!`;
    }
  } catch (e) {
    statusEl.textContent = "Slide download failed: " + e.message;
  } finally {
    btn.disabled = false; btn.textContent = old;
  }
};

if ($("pubBoardBtn")) {
  $("pubBoardBtn").onclick = async () => {
    if (!window.LectureBridge) return;
    const btn = $("pubBoardBtn"), old = btn.textContent;
    btn.disabled = true; btn.textContent = "⏳ Publishing…";
    try {
      const title = boardTitle();
      const ctx = window.LectureBridge.getContext({ subject: $("subjectSelect").value });
      const subj = $("subjectSelect").value || ctx.subject;
      if (!savedBoardZipId) {
        const blob = await buildBoardZipBlob();
        const fname = window.LectureBridge.makeFilename(title, "-SmartBoard-Slides.zip");
        const saved = await window.LectureBridge.uploadAsset({
          blob, filename: fname, assetKind: "board_zip", title,
          subject: subj, department: ctx.department, year: ctx.year, division: ctx.division,
          publish: true, lectureId: savedBoardLectureId,
        });
        if (saved) savedBoardZipId = saved.id;
      }
      const slideOutline = pages.map((p, i) => ({
        slide: i + 1,
        items: [p.title, ...p.cards.map((c) => (c.label ? `${c.label}: ${c.text}` : c.text)), p.manual].filter(Boolean),
      }));
      const lec = await window.LectureBridge.publishLecture({
        lecture_id: savedBoardLectureId,
        title,
        subject: subj,
        department: ctx.department,
        year: ctx.year,
        division: ctx.division,
        source_kind: "smartboard",
        summary: slideOutline.flatMap((s) => s.items).slice(0, 5).join(" • "),
        slides: slideOutline,
        zip_asset_id: savedBoardZipId,
        asset_ids: savedBoardZipId ? [savedBoardZipId] : [],
        publish: true,
      });
      savedBoardLectureId = lec.id;
      btn.textContent = "✅ Published!";
      statusEl.textContent = `Published "${title}" (${subj}) to Student Dashboard Lecture section & Storage!`;
    } catch (e) {
      btn.textContent = old;
      statusEl.textContent = "Publish failed: " + e.message;
    } finally {
      btn.disabled = false;
    }
  };
}

/* ================= Code Editor + On-Screen Keypad + Pencil OCR + Runner ================= */
function syncLineNumbers() {
  const n = Math.max(1, $("codeEdit").value.split("\n").length);
  $("codeLines").textContent = Array.from({ length: n }, (_, i) => i + 1).join("\n");
  $("codeLines").scrollTop = $("codeEdit").scrollTop;
}
$("codeEdit").value = STARTERS.python;
syncLineNumbers();
$("codeEdit").addEventListener("input", syncLineNumbers);
$("codeEdit").addEventListener("scroll", () => { $("codeLines").scrollTop = $("codeEdit").scrollTop; });

$("codeLang").onchange = () => {
  const lang = $("codeLang").value;
  if (!$("codeEdit").value.trim() || $("codeEdit").value === lastStarter) {
    $("codeEdit").value = STARTERS[lang] || "";
    syncLineNumbers();
  }
  lastStarter = STARTERS[lang] || "";
};

$("codeEdit").addEventListener("keydown", (ev) => {
  if (ev.key === "Tab") {
    ev.preventDefault();
    insertInEditor("    ");
  }
});

function insertInEditor(txt) {
  const ed = $("codeEdit");
  const s = ed.selectionStart ?? ed.value.length, e = ed.selectionEnd ?? ed.value.length;
  ed.value = ed.value.slice(0, s) + txt + ed.value.slice(e);
  ed.selectionStart = ed.selectionEnd = s + txt.length;
  ed.focus();
  syncLineNumbers();
}

// Build on-screen touchscreen keypad for Code Editor
let kpUpper = false;
const SYMS = ["{", "}", "(", ")", "[", "]", ";", ":", "=", "<", ">", "\"", "'", "+", "-", "*", "/", "#", "//", "Tab", "Enter", "Space", "⌫"];
SYMS.forEach((sym) => {
  const b = document.createElement("button");
  b.type = "button"; b.className = "kp-key" + (sym.length > 2 ? " kp-wide" : "");
  b.textContent = sym;
  b.onclick = () => {
    if (sym === "Tab") insertInEditor("    ");
    else if (sym === "Enter") insertInEditor("\n");
    else if (sym === "Space") insertInEditor(" ");
    else if (sym === "⌫") {
      const ed = $("codeEdit"), s = ed.selectionStart ?? ed.value.length, e = ed.selectionEnd ?? ed.value.length;
      if (s !== e) { ed.value = ed.value.slice(0, s) + ed.value.slice(e); ed.selectionStart = ed.selectionEnd = s; }
      else if (s > 0) { ed.value = ed.value.slice(0, s - 1) + ed.value.slice(s); ed.selectionStart = ed.selectionEnd = s - 1; }
      ed.focus(); syncLineNumbers();
    } else insertInEditor(sym);
  };
  $("kpSymbols").append(b);
});

const ALPHA_ROWS = ["1234567890_.", "qwertyuiop", "asdfghjkl", "zxcvbnm,"];
function buildAlphaKeys() {
  $("kpAlpha").innerHTML = "";
  const sh = document.createElement("button");
  sh.type = "button"; sh.className = "kp-key kp-wide"; sh.textContent = kpUpper ? "CAPS ON" : "Shift";
  sh.onclick = () => { kpUpper = !kpUpper; buildAlphaKeys(); };
  $("kpAlpha").append(sh);
  ALPHA_ROWS.join("").split("").forEach((ch) => {
    const val = kpUpper && /[a-z]/.test(ch) ? ch.toUpperCase() : ch;
    const b = document.createElement("button");
    b.type = "button"; b.className = "kp-key"; b.textContent = val;
    b.onclick = () => insertInEditor(val);
    $("kpAlpha").append(b);
  });
}
buildAlphaKeys();

$("keypadToggleBtn").onclick = () => {
  const show = $("codeKeypad").hidden;
  $("codeKeypad").hidden = !show;
  $("keypadToggleBtn").classList.toggle("active", show);
};

function boardImageForOcr() {
  const tmp = document.createElement("canvas");
  tmp.width = cv.width; tmp.height = cv.height;
  const tx = tmp.getContext("2d");
  tx.fillStyle = "#0b1629"; tx.fillRect(0, 0, tmp.width, tmp.height);
  tx.drawImage(cv, 0, 0);
  return tmp.toDataURL("image/png");
}

async function readPencilCode() {
  const lang = $("codeLang").value;
  $("ocrBtn").disabled = $("ocrRunBtn").disabled = true;
  statusEl.textContent = `Reading your handwritten ${lang.toUpperCase()} code…`;
  try {
    const r = await fetch("/ocr_code", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image: boardImageForOcr(), language: lang }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Could not read handwritten code");
    if (!d.code) throw new Error("No handwritten code detected on the board.");
    $("codeEdit").value = d.code;
    syncLineNumbers();
    statusEl.textContent = "Converted pencil writing into code!";
    return true;
  } catch (e) {
    $("codeOut").className = "code-out err";
    $("codeOut").textContent = e.message;
    statusEl.textContent = e.message;
    return false;
  } finally {
    $("ocrBtn").disabled = $("ocrRunBtn").disabled = false;
  }
}

async function runEditorCode() {
  const lang = $("codeLang").value, code = $("codeEdit").value, stdin = $("codeStdin").value;
  $("runBtn").disabled = true;
  $("codeOut").className = "code-out";
  $("codeOut").textContent = `Running ${lang.toUpperCase()}…`;
  $("codeEngine").textContent = "";
  try {
    const r = await fetch("/run_code", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: lang, code, stdin }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Execution failed");
    $("codeEngine").textContent = d.engine || "";
    const hasErr = Boolean(d.stderr && !d.stdout) || d.code !== 0;
    $("codeOut").className = "code-out" + (hasErr ? " err" : "");
    const parts = [];
    if (d.stdout) parts.push(d.stdout);
    if (d.stderr) parts.push(d.stderr);
    $("codeOut").textContent = parts.join("\n").trim() || "(Program finished with no output)";
    statusEl.textContent = `Executed ${lang.toUpperCase()} code`;
  } catch (e) {
    $("codeOut").className = "code-out err";
    $("codeOut").textContent = e.message;
  } finally {
    $("runBtn").disabled = false;
  }
}

$("ocrBtn").onclick = () => readPencilCode();
$("ocrRunBtn").onclick = async () => { if (await readPencilCode()) await runEditorCode(); };
$("runBtn").onclick = () => runEditorCode();

/* ================= Voice Explainer for Board Text + Code (Range, Tone, Depth) ================= */
$("exScope").onchange = () => { $("rangeControls").hidden = $("exScope").value !== "range"; };
$("exMicBtn").onclick = async () => {
  saveCurrentPage();
  const p = pages[curIdx];
  const textItems = [];
  if (p.title) textItems.push("Topic: " + p.title);
  p.cards.forEach((c) => textItems.push((c.label ? c.label + ": " : "") + c.text));
  if (p.manual && p.manual.trim()) textItems.push(p.manual.trim());

  const btn = $("exMicBtn");
  btn.disabled = true; btn.textContent = "🎙️ Preparing…";
  $("exScript").hidden = true;
  try {
    const r = await fetch("/explain_board", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject: p.subject,
        language: $("exLang").value,
        tone: $("exTone").value,
        depth: $("exDepth").value,
        range_mode: $("exScope").value,
        from_idx: +$("rangeFrom").value || 1,
        to_idx: +$("rangeTo").value || 999,
        text_items: textItems,
        code: $("codeEdit").value,
        code_lang: $("codeLang").value,
      }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Explanation failed");
    $("exScript").textContent = d.script;
    $("exScript").hidden = false;
    $("exAudio").src = d.audio_url;
    $("exAudio").hidden = false;
    await $("exAudio").play();
    statusEl.textContent = "Explaining current slide aloud!";
  } catch (e) {
    $("exScript").textContent = e.message;
    $("exScript").hidden = false;
  } finally {
    btn.disabled = false; btn.textContent = "🎙️ Explain Now";
  }
};

syncSubjectUI(false);
loadPage(0);
})();
