"""Zero-internet offline AI, TTS, diagram, and local image library fallbacks."""
import base64
import html
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parents[2]
OFFLINE_IMG_DIRS = (
    SITE_DIR / "static" / "offline_images",
    SITE_DIR / "static" / "subject_visuals",
)
(SITE_DIR / "static" / "offline_images").mkdir(parents=True, exist_ok=True)


def offline_tts(script: str, voice: str, target_mp3_path: str) -> str:
    """Synthesize speech offline to a WAV file using built-in Windows SAPI5 System.Speech."""
    wav_path = str(Path(target_mp3_path).with_suffix(".wav"))
    want_male = any(k in str(voice or "") for k in ("Prabhat", "Madhur", "Male", "male"))
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { "
        "$g = if ($env:CM_TTS_GENDER -eq 'male') { [System.Speech.Synthesis.VoiceGender]::Male } "
        "else { [System.Speech.Synthesis.VoiceGender]::Female }; "
        "$s.SelectVoiceByHints($g); "
        "} catch {}; "
        "$s.Rate = 0; "
        "$s.SetOutputToWaveFile($env:CM_TTS_OUT); "
        "$s.Speak($env:CM_TTS_TXT); "
        "$s.Dispose()"
    )
    clean_txt = re.sub(r"\s+", " ", str(script or "")).strip()[:2400] or "ClassMitra offline teacher."
    env = {
        **os.environ,
        "CM_TTS_OUT": wav_path,
        "CM_TTS_TXT": clean_txt,
        "CM_TTS_GENDER": "male" if want_male else "female",
    }
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
        check=True,
    )
    if not os.path.exists(wav_path) or os.path.getsize(wav_path) < 400:
        raise RuntimeError("Offline speech engine returned an empty audio file.")
    return wav_path


def _try_ollama(contents: str, system_inst: str, want_json: bool) -> str | None:
    """Use a local Ollama daemon on 127.0.0.1:11434 if running (100% offline)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.2) as r:
            tags = json.loads(r.read().decode("utf-8"))
        models = [m.get("name") for m in (tags.get("models") or []) if m.get("name")]
        if not models:
            return None
        msgs = []
        if system_inst:
            msgs.append({"role": "system", "content": system_inst})
        msgs.append({"role": "user", "content": contents})
        body = {"model": models[0], "messages": msgs, "stream": False}
        if want_json:
            body["format"] = "json"
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.loads(r.read().decode("utf-8"))
        txt = ((res.get("message") or {}).get("content") or "").strip()
        return txt or None
    except Exception:
        return None


def _sentences(text: str) -> list[str]:
    parts = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"(?<=[.!?।])\s+|\n+", str(text or ""))]
    return [p for p in parts if len(p) >= 4]


def _keywords(text: str, limit: int = 5) -> list[str]:
    stop = {"this", "that", "with", "from", "have", "they", "will", "what", "when", "where", "which", "about", "there", "their", "into", "also", "been", "being", "than", "then", "your", "some", "very", "used", "using"}
    words = re.findall(r"[A-Za-z0-9]+", str(text or ""))
    out, seen = [], set()
    for w in words:
        lw = w.lower()
        if len(lw) >= 3 and lw not in stop and lw not in seen:
            seen.add(lw)
            out.append(w)
            if len(out) >= limit:
                break
    return out


def _offline_analyze(text: str) -> str:
    sents = _sentences(text)
    first = sents[0] if sents else text[:80]
    kws = _keywords(text, 6)
    title = " ".join(first.split()[:6]).strip(" .,:;") or "Class Topic"
    ctx = " ".join(kws[:3]) or title
    imp = (sents[0][:180] if sents else title)
    kp = [f"📌 {s[:110]}" for s in (sents[:4] or [title])]
    adv = [f"✅ Clear understanding of {kws[0] if kws else title}", "⚡ Improves practical problem solving", "🎯 Useful in exams and real projects"]
    dis = [f"⚠️ Needs careful attention to {kws[1] if len(kws) > 1 else 'edge cases'}", "⏱️ Takes practice to master completely"]
    app = [f"💻 Used in {ctx} systems", f"📚 Applied across student lab work and {kws[0] if kws else 'assignments'}"]
    ex = sents[-1][:180] if len(sents) > 1 else f"For example, think of how {title} works step by step in everyday classroom practice."
    imgs = {
        "cover": {"query": " ".join(kws[:3]) or title, "prompt": f"Clean classroom visual representing {title}", "emoji": "📘"},
        "key_points": {"query": " ".join(kws[1:4]) or title, "prompt": f"Structured visual showing key concepts of {title}", "emoji": "📌"},
        "advantages": {"query": f"{title} benefits", "prompt": f"Positive real-world benefit scene of {title}", "emoji": "✅"},
        "disadvantages": {"query": f"{title} caution", "prompt": f"Careful troubleshooting scene for {title}", "emoji": "⚠️"},
        "applications": {"query": f"{title} practical", "prompt": f"Real-world engineering application of {title}", "emoji": "💡"},
        "example": {"query": f"{title} example", "prompt": f"Simple everyday demonstration of {title}", "emoji": "🎯"},
    }
    return json.dumps({
        "title": title, "context": ctx, "important_line": imp,
        "key_points": kp, "advantages": adv, "disadvantages": dis,
        "applications": app, "example": ex, "images": imgs,
    }, ensure_ascii=False)


def _offline_lesson(contents: str) -> str:
    try:
        outline = json.loads(contents)
    except Exception:
        outline = []
    slides_out = []
    for sl in outline:
        pts = sl.get("points") or []
        explain = []
        topic_words = []
        for p in pts:
            t = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()
            topic_words.extend(_keywords(t, 3))
            if t:
                explain.append(f"Let us understand this carefully: {t[:120]}.")
            else:
                explain.append("Notice how this visual connects with the point on the slide.")
        main_kw = topic_words[0] if topic_words else "this concept"
        q = f"Which key idea was just covered on Slide {sl.get('slide', 1)}?"
        opts = [
            f"{main_kw} & its core working",
            "Unrelated historical dates only",
            "Skipping fundamentals completely",
            "Hardware cable color codes",
        ]
        slides_out.append({
            "explain": explain,
            "question": q,
            "options": opts,
            "answer": 0,
            "hint": f"Focus on {main_kw} from Slide {sl.get('slide', 1)}.",
        })
    return json.dumps({"slides": slides_out}, ensure_ascii=False)


def _offline_clips(contents: str) -> str:
    try:
        payload = json.loads(contents)
    except Exception:
        payload = {}
    slides_out = []
    for sl in (payload.get("slides") or []):
        row = []
        for pt in (sl.get("points") or []):
            low = str(pt).lower()
            scene = "custom_illust"
            if any(k in low for k in ("cycle", "loop", "repeat", "stage")):
                scene = "cycle"
            elif any(k in low for k in ("flow", "step", "input", "output", "pipeline")):
                scene = "flow"
            elif any(k in low for k in ("network", "server", "node", "internet", "graph")):
                scene = "network"
            elif any(k in low for k in ("chart", "growth", "data", "percent", "metric")):
                scene = "chart_up"
            elif any(k in low for k in ("code", "program", "python", "java", "c++", "array")):
                scene = "code_build"
            elif any(k in low for k in ("lab", "atom", "physics", "chem", "science")):
                scene = "science_lab"
            kws = _keywords(pt, 3) or ["Concept"]
            row.append({
                "scene": scene,
                "label": " ".join(kws[:3]),
                "mood": "sparkle",
                "nodes": [f"🔹 {k[:16]}" for k in kws[:3]],
                "prompt": f"Educational classroom illustration of {' '.join(kws[:3])}",
            })
        slides_out.append(row)
    return json.dumps({"slides": slides_out}, ensure_ascii=False)


def _offline_file_sections(contents: str) -> str:
    chunks = [c.strip() for c in re.split(r"\[([^\]]+)\]", contents) if c.strip()]
    sections = []
    i = 0
    while i + 1 < len(chunks) and len(sections) < 10:
        hd = chunks[i].strip()[:100]
        body = chunks[i + 1].strip()
        sents = _sentences(body)
        narration = " ".join(sents[:3])[:420] or body[:320]
        kps = [s[:120] for s in sents[:3]] or [hd]
        sections.append({"heading": hd, "narration": narration, "key_points": kps})
        i += 2
    if not sections:
        sents = _sentences(contents)
        sections = [{
            "heading": "Lesson Overview",
            "narration": " ".join(sents[:4])[:450] or contents[:350],
            "key_points": [s[:120] for s in sents[:3]] or ["Core Concept"],
        }]
    return json.dumps({"title": sections[0]["heading"][:80], "sections": sections}, ensure_ascii=False)


def _offline_board_explain(contents: str) -> str:
    try:
        d = json.loads(contents)
    except Exception:
        return re.sub(r"[*_#`>~|]+", " ", str(contents or "")).strip()[:600]
    parts = []
    btxt = [str(x).strip() for x in (d.get("board_text") or []) if str(x).strip()]
    if btxt:
        parts.append("Let us go through what is written on the board. " + ". ".join(btxt[:6]) + ".")
    code = str(d.get("code") or "").strip()
    if code:
        lang = d.get("code_language") or "code"
        lines = [ln.strip() for ln in code.splitlines() if ln.strip()][:12]
        parts.append(f"Now look at the {lang} code step by step. It has {len(lines)} active lines: " + "; ".join(lines[:5]) + ".")
    return " ".join(parts) or "Everything on the board is ready for practice."


def _offline_smart_format(contents: str) -> str:
    try:
        d = json.loads(contents)
    except Exception:
        d = {"speech": str(contents), "subject": "General", "current_topic": ""}
    speech = str(d.get("speech") or "").strip()
    subj = str(d.get("subject") or "General").strip()
    cur = str(d.get("current_topic") or "").strip()
    kws = _keywords(speech, 5)
    cleaned = re.sub(r"\b(okay|let's see|now look|hello|students|basically|you know|actually)\b", "", speech, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.!?")
    if len(cleaned.split()) < 2:
        return json.dumps({"ignore": True, "talking_about": "", "title": "", "points": [], "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "", "image_style": "2d"})
    is_real = subj in ("History", "Geography")
    return json.dumps({
        "ignore": False,
        "talking_about": cur or (" ".join(kws[:3]) or subj),
        "title": "" if cur else (" ".join(kws[:4]) or subj),
        "points": [{"level": "subpoint", "label": kws[0] if kws else "Key Point", "text": cleaned[:150], "color": "#38bdf8"}],
        "definition": cleaned[:140] if any(w in speech.lower() for w in (" is ", " means ", " defined ")) else "",
        "formula": "",
        "important": "",
        "image_query": " ".join(kws[:4]),
        "image_prompt": f"{subj} classroom visual of {' '.join(kws[:4])}",
        "image_style": "photo" if is_real else "2d",
    }, ensure_ascii=False)


def offline_llm(contents: str, system_inst: str = "", want_json: bool = False) -> str:
    """Offline AI generator: uses local Ollama if running, else crisp structured offline engines."""
    ol = _try_ollama(contents, system_inst, want_json)
    if ol:
        return ol
    sys_low = (system_inst or "").lower()
    if want_json:
        if "teaching a slide show" in sys_low or '"question"' in sys_low:
            return _offline_lesson(contents)
        if "visual animation director" in sys_low or '"custom_illust"' in sys_low:
            return _offline_clips(contents)
        if "smart tv classroom board assistant" in sys_low or '"talking_about"' in sys_low:
            return _offline_smart_format(contents)
        if '"sections"' in sys_low and '"narration"' in sys_low:
            return _offline_file_sections(contents)
        if '"important_line"' in sys_low and '"advantages"' in sys_low:
            return _offline_analyze(contents)
        if "strict" in sys_low and "compiler" in sys_low:
            return json.dumps({"compile_error": "Offline execution requires local compiler (Python/Node/g++/javac) installed on this PC.", "stdout": "", "stderr": ""})
    if "board_text" in contents and "code_language" in contents:
        return _offline_board_explain(contents)
    sents = _sentences(contents)
    return " ".join(sents[:4])[:450] or re.sub(r"[*_#`>~|]+", " ", str(contents or "")).strip()[:450]


def _mime_for(ext: str) -> str:
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"}.get(ext.lower(), "image/png")


def search_local_images(query: str, limit: int = 5) -> list[dict]:
    """Find matching offline images stored locally under static/offline_images or static/subject_visuals."""
    kws = [k.lower() for k in _keywords(query, 6)]
    matches: list[tuple[int, Path]] = []
    for folder in OFFLINE_IMG_DIRS:
        if not folder.is_dir():
            continue
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
                continue
            stem_low = p.stem.lower().replace("_", " ").replace("-", " ")
            score = sum(1 for k in kws if k in stem_low)
            if score > 0 or not kws:
                matches.append((score, p))
    matches.sort(key=lambda x: (-x[0], x[1].name))
    out = []
    for _, p in matches[:limit]:
        try:
            raw = p.read_bytes()
            uri = f"data:{_mime_for(p.suffix)};base64,{base64.b64encode(raw).decode('ascii')}"
            out.append({"title": p.stem.replace("_", " ").replace("-", " ").title(), "url": uri, "source": "Offline Library"})
        except Exception:
            continue
    return out


_PALETTES = [
    ("#0f172a", "#1e3a8a", "#38bdf8", "#fde047"),
    ("#14212b", "#1f4d4a", "#34d399", "#fbbf24"),
    ("#1e1b4b", "#4338ca", "#a78bfa", "#f472b6"),
    ("#1c1917", "#7c2d12", "#fb923c", "#facc15"),
    ("#064e3b", "#047857", "#6ee7b7", "#93c5fd"),
]


def offline_diagram_svg(topic: str, subject: str = "General", style: str = "2d", variant: int = 0) -> str:
    """Create a crisp offline 2D educational SVG visual with zero external network requests."""
    bg1, bg2, c1, c2 = _PALETTES[variant % len(_PALETTES)]
    clean_topic = html.escape((topic or subject or "Concept").strip()[:34])
    clean_subj = html.escape((subject or "ClassMitra").strip()[:24])
    kws = [html.escape(k[:14]) for k in _keywords(topic, 3)]
    while len(kws) < 3:
        kws.append(["Concept", "Structure", "Flow"][len(kws)])
    mode = variant % 3
    if mode == 0:
        shapes = (
            f'<circle cx="400" cy="280" r="105" fill="{bg2}" stroke="{c1}" stroke-width="5"/>'
            f'<circle cx="170" cy="180" r="56" fill="{bg2}" stroke="{c2}" stroke-width="4"/>'
            f'<circle cx="630" cy="180" r="56" fill="{bg2}" stroke="{c2}" stroke-width="4"/>'
            f'<circle cx="400" cy="485" r="52" fill="{bg2}" stroke="{c1}" stroke-width="4"/>'
            f'<line x1="220" y1="200" x2="305" y2="240" stroke="{c1}" stroke-width="4" stroke-dasharray="8 6"/>'
            f'<line x1="580" y1="200" x2="495" y2="240" stroke="{c1}" stroke-width="4" stroke-dasharray="8 6"/>'
            f'<line x1="400" y1="385" x2="400" y2="433" stroke="{c2}" stroke-width="4"/>'
            f'<text x="400" y="286" text-anchor="middle" fill="#ffffff" font-size="22" font-weight="700">{kws[0]}</text>'
            f'<text x="170" y="186" text-anchor="middle" fill="{c2}" font-size="18" font-weight="700">{kws[1]}</text>'
            f'<text x="630" y="186" text-anchor="middle" fill="{c2}" font-size="18" font-weight="700">{kws[2]}</text>'
            f'<text x="400" y="492" text-anchor="middle" fill="#e2e8f0" font-size="16" font-weight="600">{clean_subj}</text>'
        )
    elif mode == 1:
        shapes = (
            f'<rect x="75" y="190" width="180" height="170" rx="18" fill="{bg2}" stroke="{c1}" stroke-width="4"/>'
            f'<rect x="310" y="190" width="180" height="170" rx="18" fill="{bg2}" stroke="{c2}" stroke-width="4"/>'
            f'<rect x="545" y="190" width="180" height="170" rx="18" fill="{bg2}" stroke="{c1}" stroke-width="4"/>'
            f'<path d="M258 275 L306 275 M493 275 L541 275" stroke="{c2}" stroke-width="5" stroke-linecap="round"/>'
            f'<text x="165" y="280" text-anchor="middle" fill="#ffffff" font-size="20" font-weight="700">{kws[0]}</text>'
            f'<text x="400" y="280" text-anchor="middle" fill="{c2}" font-size="20" font-weight="700">{kws[1]}</text>'
            f'<text x="635" y="280" text-anchor="middle" fill="#ffffff" font-size="20" font-weight="700">{kws[2]}</text>'
        )
    else:
        shapes = (
            f'<rect x="130" y="340" width="90" height="140" rx="10" fill="{c1}" opacity="0.9"/>'
            f'<rect x="270" y="260" width="90" height="220" rx="10" fill="{c2}" opacity="0.9"/>'
            f'<rect x="410" y="200" width="90" height="280" rx="10" fill="{c1}" opacity="0.9"/>'
            f'<rect x="550" y="150" width="90" height="330" rx="10" fill="{c2}" opacity="0.95"/>'
            f'<line x1="90" y1="485" x2="700" y2="485" stroke="#94a3b8" stroke-width="4"/>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="800" height="600" font-family="Segoe UI, Arial, sans-serif">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="{bg1}"/><stop offset="100%" stop-color="{bg2}"/></linearGradient></defs>'
        f'<rect width="800" height="600" fill="url(#g)" rx="24"/>'
        f'<text x="400" y="72" text-anchor="middle" fill="{c2}" font-size="28" font-weight="800">{clean_topic}</text>'
        f'<text x="400" y="106" text-anchor="middle" fill="#cbd5e1" font-size="16" font-weight="600">{clean_subj} · Offline Visual</text>'
        + shapes
        + "</svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def offline_search_images(query: str, subject: str = "General", style: str = "2d") -> list[dict]:
    """Return local images from static/offline_images plus generated 2D SVG visuals so >=5 results always appear offline."""
    out = search_local_images(query, limit=5)
    v = 0
    while len(out) < 5:
        out.append({
            "title": f"{(query or subject).strip()[:32]} (Offline Visual {v + 1})",
            "url": offline_diagram_svg(query or subject, subject, style, variant=v),
            "source": "Offline Diagram",
        })
        v += 1
    return out[:6]
