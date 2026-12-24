"""AI PPT Studio, Teacher Voice/Lesson Video Engine, and Smart TV Board APIs."""
import asyncio
import base64
import glob
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import edge_tts
from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from google import genai
from google.genai import errors, types

from .config import get_settings
from .offline_ai import offline_diagram_svg, offline_llm, offline_search_images, offline_tts, search_local_images

router = APIRouter(tags=["voice_studio"])

SITE_DIR = Path(__file__).resolve().parents[2]
AUDIO_DIR = SITE_DIR / "static" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

MAX_CHARS = 8000
TONES = {
    "teacher": ("a warm, patient school teacher. Explain step by step, give one simple example, end with a one-line recap.", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"),
    "principal": ("a respectful school principal addressing the students: calm, confident and encouraging. Explain clearly, then close with one motivating line.", "en-IN-PrabhatNeural", "hi-IN-MadhurNeural"),
    "scientist": ("an enthusiastic scientist. Explain using evidence, a simple experiment or observation, and curiosity.", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"),
    "farmer": ("a wise, down-to-earth village farmer. Explain using farming, soil, seasons, crops and rural life examples.", "en-IN-PrabhatNeural", "hi-IN-MadhurNeural"),
    "cricketer": ("an energetic cricketer and commentator. Explain using cricket analogies: batting, bowling, field, match pressure.", "en-IN-PrabhatNeural", "hi-IN-MadhurNeural"),
    "shopkeeper": ("a friendly neighbourhood shopkeeper. Explain using everyday buying, selling, profit and bargaining examples.", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"),
    "storyteller": ("a grandparent telling a short story. Explain the idea through a tiny story with a moral.", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"),
}
LANGS = {"english": "English", "hindi": "Hindi (Devanagari script)"}
VOICE_BY_GENDER = {
    "female": ("en-IN-NeerjaNeural", "hi-IN-SwaraNeural"),
    "male": ("en-IN-PrabhatNeural", "hi-IN-MadhurNeural"),
}


class _LLMResp:
    def __init__(self, text: str):
        self.text = text


def _cloudflare_llm(contents, config=None):
    """Run text/JSON generation on Cloudflare Workers AI using CF_ACCOUNT_ID + CF_API_TOKEN."""
    s = get_settings()
    acct, tok = s.cf_account_id.strip(), s.cf_api_token.strip()
    if not acct or not tok or acct.startswith("paste_") or tok.startswith("paste_"):
        raise HTTPException(503, "Please set a valid GEMINI_API_KEY (AIza...) or CF_ACCOUNT_ID / CF_API_TOKEN in backend/.env.")
    if not isinstance(contents, str):
        raise HTTPException(503, "Image/PDF vision OCR requires a valid GEMINI_API_KEY (AIza...) in backend/.env.")

    sys_inst = getattr(config, "system_instruction", None) or ""
    want_json = getattr(config, "response_mime_type", None) == "application/json"
    msgs = []
    if sys_inst:
        msgs.append({"role": "system", "content": sys_inst + (" Output strict valid JSON ONLY with no extra prose." if want_json else "")})
    msgs.append({"role": "user", "content": contents})

    last_err = None
    for model in ("@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct"):
        req = urllib.request.Request(
            f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
            data=json.dumps({"messages": msgs, "max_tokens": 2500}).encode("utf-8"),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                res = json.loads(r.read().decode("utf-8"))
            res_obj = res.get("result") or {}
            txt = res_obj.get("response") or ""
            if not txt and res_obj.get("choices"):
                txt = (res_obj["choices"][0].get("message") or {}).get("content") or ""
            if isinstance(txt, (dict, list)):
                txt = json.dumps(txt, ensure_ascii=False)
            txt = str(txt).strip()
            if want_json and txt:
                m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", txt)
                if m:
                    txt = m.group(1)
            if txt:
                return _LLMResp(txt)
        except Exception as e:
            last_err = e
    raise HTTPException(502, f"AI generation fallback failed: {str(last_err)[:160]}")


def _client():
    s = get_settings()
    key = s.gemini_api_key.strip()
    if not key or key.lower().startswith("fake") or not key.startswith("AIza"):
        return None, s
    return genai.Client(api_key=key), s


def gemini_call(**kw):
    client, s = _client()
    cfg = kw.get("config")
    contents = kw.get("contents")
    kw.pop("model", None)
    last = None
    if client is not None:
        base_model = (s.gemini_model or "gemini-2.5-flash").strip()
        fb = [m.strip() for m in (s.gemini_fallback_models or "gemini-2.5-flash,gemini-2.0-flash").split(",") if m.strip()]
        models = [base_model] + [m for m in fb if m != base_model]
        net_offline = False
        for mi, m in enumerate(models):
            if net_offline:
                break
            for attempt in range(3 if mi == 0 else 2):
                try:
                    return client.models.generate_content(model=m, **kw)
                except errors.APIError as e:
                    last = e
                    if e.code in (500, 502, 503, 504):
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    if e.code in (400, 401, 403, 404, 429):
                        break
                    raise
                except Exception as e:
                    last = e
                    net_offline = True
                    break
    # Automatic Cloudflare Workers AI fallback, then offline local AI/template fallback
    if isinstance(contents, str):
        try:
            return _cloudflare_llm(contents, cfg)
        except Exception:
            sys_inst = getattr(cfg, "system_instruction", None) or ""
            want_json = getattr(cfg, "response_mime_type", None) == "application/json"
            return _LLMResp(offline_llm(contents, sys_inst, want_json))
    if last is not None:
        raise last
    raise HTTPException(503, "Please set a valid GEMINI_API_KEY (starts with AIza...) in backend/.env.")


def pick_voice(tone, lang, gender=None):
    pair = VOICE_BY_GENDER.get(str(gender or "").lower())
    if pair:
        return pair[0] if lang == "english" else pair[1]
    return TONES[tone][1] if lang == "english" else TONES[tone][2]


def clean_for_tts(text):
    return re.sub(r"[*_#`>~|]+", " ", str(text)).strip()


def cleanup_old_audio(max_age=3600):
    for pat in ("*.mp3", "*.wav"):
        for f in glob.glob(str(AUDIO_DIR / pat)):
            if time.time() - os.path.getmtime(f) > max_age:
                try:
                    os.remove(f)
                except OSError:
                    pass


async def make_audio(script, voice, path):
    await edge_tts.Communicate(script, voice).save(path)


def gtts_fallback(script, lang, path):
    from gtts import gTTS
    gTTS(script, lang="hi" if lang == "hindi" else "en", tld="co.in").save(path)


def make_audio_retry(script, voice, path, lang="english"):
    last = None
    for _ in range(2):
        try:
            asyncio.run(make_audio(script, voice, path))
            if os.path.exists(path) and os.path.getsize(path) > 500:
                return str(path)
            last = RuntimeError("the voice service returned an empty file")
        except Exception as e:
            last = e
        time.sleep(0.4)
    try:
        gtts_fallback(script, lang, path)
        if os.path.exists(path) and os.path.getsize(path) > 500:
            return str(path)
    except Exception:
        pass
    try:
        return offline_tts(script, voice, path)
    except Exception as e:
        raise RuntimeError(f"Offline & online voice failed: {str(e)[:90]} | {str(last)[:80]}")


def api_error_response(e):
    msg = str(getattr(e, "message", "") or e)
    key = get_settings().gemini_api_key.strip()
    if key:
        msg = msg.replace(key, "***")
    if e.code in (400, 401, 403) and ("API key" in msg or "API_KEY" in msg or e.code == 401):
        return JSONResponse(
            {"error": "Invalid GEMINI_API_KEY in backend/.env. Paste a valid Google AI Studio key (starts with AIza...) in backend/.env and restart the server."},
            status_code=401,
        )
    if e.code == 429:
        return JSONResponse({"error": "Free limit reached. Wait a minute and try again."}, status_code=429)
    if e.code == 404:
        return JSONResponse({"error": "Model not available. Check GEMINI_MODEL in backend/.env."}, status_code=500)
    return JSONResponse({"error": f"Gemini says ({e.code}): {msg[:220]}"}, status_code=500)


def make_script(text, tone, lang):
    persona = TONES[tone][0]
    system = (
        f"You are {persona} Re-explain the user's text in your own voice, in {LANGS[lang]}. "
        "Keep the facts correct. Keep it under 150 words. "
        "Output plain spoken text only: no markdown, no bullet points, no emojis, no stage directions."
    )
    resp = gemini_call(contents=text, config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=2048))
    return (resp.text or "").strip()


@router.post("/generate")
def generate(data: dict = Body(default={})):
    text = (data.get("text") or "").strip()
    tone = data.get("tone", "teacher")
    lang = data.get("language", "english")
    if not text:
        return JSONResponse({"error": "Please enter some text."}, status_code=400)
    if len(text) > MAX_CHARS:
        return JSONResponse({"error": f"Text is too long. Keep it under {MAX_CHARS} characters."}, status_code=400)
    if tone not in TONES or lang not in LANGS:
        return JSONResponse({"error": "Invalid tone or language."}, status_code=400)
    try:
        script = text if data.get("raw") else make_script(text, tone, lang)
        script = re.sub(r"[*_#`>~|]+", " ", script).strip() or text
        voice = pick_voice(tone, lang, data.get("voice_gender"))
        cleanup_old_audio()
        name = f"{uuid.uuid4().hex}.mp3"
        actual_path = make_audio_retry(script, voice, str(AUDIO_DIR / name), lang) or str(AUDIO_DIR / name)
        return {"script": script, "audio_url": f"/static/audio/{Path(actual_path).name}"}
    except errors.APIError as e:
        return api_error_response(e)
    except Exception as e:
        return JSONResponse({"error": f"Voice/AI problem ({type(e).__name__}): {str(e)[:160]}"}, status_code=500)


IMG_KEYS = ("cover", "key_points", "advantages", "disadvantages", "applications", "example")


def _img_item(v):
    if isinstance(v, str):
        v = {"query": v}
    v = v if isinstance(v, dict) else {}
    return {
        "query": str(v.get("query") or "").strip()[:60],
        "prompt": str(v.get("prompt") or "").strip()[:300],
        "emoji": str(v.get("emoji") or "").strip()[:8],
    }


@router.post("/analyze")
def analyze(data: dict = Body(default={})):
    text = (data.get("text") or "").strip()
    lang = data.get("language", "english")
    if not text:
        return JSONResponse({"error": "Please enter some text."}, status_code=400)
    if len(text) > MAX_CHARS:
        return JSONResponse({"error": f"Text is too long. Keep it under {MAX_CHARS} characters."}, status_code=400)
    if lang not in LANGS:
        lang = "english"

    system = (
        "Analyse the user's text for a student slide deck. Write in " + LANGS[lang] + ". "
        "Return ONLY JSON with these keys: "
        '"title" (string, max 8 words), '
        '"context" (string, 2-5 English words naming the subject field, e.g. \"Java programming language\"), '
        '"important_line" (string, one-sentence definition or core idea of the concept), '
        '"key_points" (list), "advantages" (list), "disadvantages" (list), "applications" (list), "example" (string). '
        "Every list item: max 14 words, starting with one fitting emoji. "
        'Also add "images": an object with keys cover, key_points, advantages, disadvantages, applications, example. '
        "CRITICAL: Every slide key MUST have its OWN DIFFERENT, UNIQUE query and prompt matching THAT specific section's content (never reuse the same image prompt across slides!). "
        'Each value is an object {"query": ..., "prompt": ..., "emoji": ...}. '
        "query = 2-4 English words for ONE concrete subject for that slide. "
        "prompt = ONE English sentence (max 30 words) describing ONE simple, clean, uncluttered visual scene with ONE main subject (or at most two clearly separated subjects) and accurate anatomy: "
        "name the concrete objects, setting and action. Avoid cluttered crowds or merged animals. For abstract or technical topics show a friendly everyday scene (people, devices, tools), never an abstract concept. "
        "Every query and prompt must LITERALLY show the subject of that slide in its own field. NEVER use metaphors, symbols or puns. "
        "NEVER include signs, banners, labels, posters, book covers, charts, screens with writing, text, letters, numbers or logos in the picture. "
        "emoji = ONE emoji that best represents that slide. Max 5 items per list."
    )
    try:
        resp = gemini_call(contents=text, config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=4096, response_mime_type="application/json"))
        raw = (resp.text or "").strip().removeprefix("```json").removesuffix("```").strip()
        d = json.loads(raw)
    except errors.APIError as e:
        return api_error_response(e)
    except (json.JSONDecodeError, ValueError):
        return JSONResponse({"error": "Could not read the AI result. Please try again."}, status_code=500)
    except Exception as e:
        return JSONResponse({"error": f"Something went wrong: {str(e)[:140]}"}, status_code=500)

    def lst(k):
        v = d.get(k) or []
        return [str(x).strip() for x in v if str(x).strip()][:5] if isinstance(v, list) else []

    title_v = str(d.get("title") or "").strip()
    ctx_v = str(d.get("context") or "").strip()[:60]
    imp_v = str(d.get("important_line") or "").strip()
    secs = {
        "cover": imp_v or title_v,
        "key_points": "; ".join(lst("key_points")[:2]),
        "advantages": "; ".join(lst("advantages")[:2]),
        "disadvantages": "; ".join(lst("disadvantages")[:2]),
        "applications": "; ".join(lst("applications")[:2]),
        "example": str(d.get("example") or "").strip(),
    }
    raw_imgs = d.get("images") or {}
    imgs_out, seen_p = {}, set()
    for k in IMG_KEYS:
        item = _img_item(raw_imgs.get(k))
        sec_txt = re.sub(r"[^\w\s,.-]", "", secs.get(k) or "").strip()
        if not item["prompt"] or item["prompt"] in seen_p:
            item["prompt"] = (f"{ctx_v} {k.replace('_', ' ')}: {sec_txt[:180]}" if sec_txt else f"{ctx_v} {k.replace('_', ' ')}").strip()
        if not item["query"] or item["query"] in seen_p:
            words = [w for w in re.split(r"\s+", sec_txt) if len(w) > 2][:4]
            item["query"] = (" ".join(words) or f"{title_v} {k.replace('_', ' ')}").strip()[:60]
        seen_p.add(item["prompt"])
        seen_p.add(item["query"])
        imgs_out[k] = item

    return {
        "title": title_v, "context": ctx_v, "important_line": imp_v,
        "key_points": lst("key_points"), "advantages": lst("advantages"),
        "disadvantages": lst("disadvantages"), "applications": lst("applications"),
        "example": secs["example"], "images": imgs_out,
    }


@router.post("/tts")
def tts(data: dict = Body(default={})):
    text = clean_for_tts((data.get("text") or ""))[:1500]
    tone, lang = data.get("tone", "teacher"), data.get("language", "english")
    if not text:
        return JSONResponse({"error": "Nothing to say."}, status_code=400)
    if tone not in TONES or lang not in LANGS:
        tone, lang = "teacher", "english"
    try:
        voice = pick_voice(tone, lang, data.get("voice_gender"))
        cleanup_old_audio()
        name = f"{uuid.uuid4().hex}.mp3"
        actual_path = make_audio_retry(text, voice, str(AUDIO_DIR / name), lang) or str(AUDIO_DIR / name)
        return {"audio_url": f"/static/audio/{Path(actual_path).name}"}
    except Exception as e:
        return JSONResponse({"error": f"Voice problem ({type(e).__name__}): {str(e)[:160]}"}, status_code=500)


@router.post("/lesson")
def lesson(data: dict = Body(default={})):
    points = data.get("points") or []
    tone, lang = data.get("tone", "teacher"), data.get("language", "english")
    if not points or not isinstance(points, list):
        return JSONResponse({"error": "There are no slides to teach."}, status_code=400)
    if tone not in TONES or lang not in LANGS:
        tone, lang = "teacher", "english"
    outline = [{"slide": i + 1, "points": [{"n": j + 1, "type": p.get("kind", "point"), "text": str(p.get("text", ""))[:300]} for j, p in enumerate(sl)]}
               for i, sl in enumerate(points[:20])]
    system = (
        "You are " + TONES[tone][0] + " You are teaching a slide show to students, speaking in " + LANGS[lang] + ". "
        "The user sends a JSON list of slides; each slide has numbered points (type title, point or image). "
        'Return ONLY JSON: {"slides":[{"explain":[...],"question":"...","options":["...","...","...","..."],"answer":0,"hint":"..."}]}. '
        "Rules: exactly one entry per input slide, in order. explain = one short spoken sentence per point (max 20 words) explaining meaning. "
        "No markdown, no emojis, no stage directions. question = ONE MCQ about that slide. options = 4 short options. answer = index 0-3. hint = one short sentence."
    )
    try:
        resp = gemini_call(contents=json.dumps(outline, ensure_ascii=False),
                           config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=8192, response_mime_type="application/json"))
        raw = (resp.text or "").strip().removeprefix("```json").removesuffix("```").strip()
        d = json.loads(raw)
    except errors.APIError as e:
        return api_error_response(e)
    except (json.JSONDecodeError, ValueError):
        return JSONResponse({"error": "Could not read the lesson from the AI. Please try again."}, status_code=500)
    except Exception as e:
        return JSONResponse({"error": f"Lesson problem: {str(e)[:140]}"}, status_code=500)

    out = []
    items = d.get("slides") if isinstance(d, dict) else d
    for i, sl in enumerate(outline):
        it = (items[i] if isinstance(items, list) and i < len(items) else {}) or {}
        ex = [clean_for_tts(p) for p in (it.get("explain") or it.get("parts") or [])]
        parts, reads = [], []
        for j, p in enumerate(sl["points"]):
            rd = "" if p.get("type") == "image" else re.sub(r"\s+", " ", clean_for_tts(p.get("text", ""))).strip()
            if rd and rd[-1] not in ".!?:;।":
                rd += "."
            e = ex[j] if j < len(ex) else ""
            parts.append((rd + " " + e).strip())
            reads.append(len(rd))
        opts = [str(o).strip()[:90] for o in (it.get("options") or []) if str(o).strip()][:4]
        try:
            ans = int(it.get("answer", 0))
        except (TypeError, ValueError):
            ans = 0
        if len(opts) < 2 or not (0 <= ans < len(opts)):
            opts, ans = ["True", "False"], 0
            question = "Was this slide about: " + (sl["points"][0]["text"] if sl["points"] else "this topic") + "?"
        else:
            question = str(it.get("question") or "").strip()[:260] or "Which answer is correct?"
        order = list(range(len(opts)))
        random.shuffle(order)
        out.append({"parts": parts, "reads": reads, "question": question, "options": [opts[k] for k in order],
                    "answer": order.index(ans), "hint": str(it.get("hint") or "").strip()[:200]})
    return {"slides": out}


VALID_SCENES = {
    "pet_love", "pet_play", "protect_guard", "care_health", "cycle",
    "flow", "network", "nature_grow", "chart_up", "teamwork", "warning_fix",
    "science_lab", "space_cosmos", "code_build", "learn_book", "custom_illust",
}
VALID_MOODS = {"love", "joy", "energy", "flow", "alert", "nature", "sparkle"}


@router.post("/explain_clips")
def explain_clips(data: dict = Body(default={})):
    slides = data.get("slides") or []
    topic = str(data.get("topic") or "").strip()[:120]
    if not slides or not isinstance(slides, list):
        return JSONResponse({"error": "No slides provided."}, status_code=400)
    payload = {"topic": topic, "slides": [{"slide": i + 1, "points": [str(p)[:240] for p in (sl or [])[:10]]} for i, sl in enumerate(slides[:20])]}
    system = (
        "You are a visual animation director for a classroom explainer video. "
        "For EVERY spoken sentence in each slide, produce an EXACT visual storyboard directly illustrating THAT sentence's exact words and meaning. "
        'Return ONLY JSON: {"slides":[[{"scene":"...","label":"2-4 exact words","mood":"...","nodes":["emoji + exact word",...],"prompt":"exact 2D scene"}]]}. '
        "IMPORTANT RULE: Default to 'custom_illust' for almost ALL sentences so each spoken sentence gets an exact, high-quality custom 2D illustration generated specifically for THAT sentence's real meaning! "
        "Only use a diagram scene when the sentence LITERALLY describes that abstract diagram: "
        "cycle (3-stage repeating loop), flow (3-step input->process->output), network (connected nodes/servers), chart_up (rising bar chart/stats), "
        "science_lab (chemistry flask & atom), space_cosmos (planets & rocket), code_build (code editor & gear). "
        "For everything else ALWAYS choose 'custom_illust'. "
        "Allowed mood values ONLY: love, joy, energy, flow, alert, nature, sparkle. "
        "label: 2-4 exact words summarizing THAT specific sentence. nodes: 2 or 3 exact key words taken DIRECTLY from THAT spoken sentence with 1 emoji each. "
        "prompt: ONE crisp English 2D vector illustration scene (max 24 words) literally depicting THAT exact spoken sentence with accurate anatomy and NO text, letters, or numbers."
    )
    try:
        resp = gemini_call(contents=json.dumps(payload, ensure_ascii=False),
                           config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=6144, response_mime_type="application/json"))
        raw = (resp.text or "").strip().removeprefix("```json").removesuffix("```").strip()
        d = json.loads(raw)
        raw_slides = d.get("slides") if isinstance(d, dict) else d
    except Exception:
        raw_slides = []

    out = []
    for i, sl in enumerate(payload["slides"]):
        entry = raw_slides[i] if isinstance(raw_slides, list) and i < len(raw_slides) else []
        src_sl = entry.get("points", []) if isinstance(entry, dict) else (entry if isinstance(entry, list) else [])
        sl_out = []
        for j, pt in enumerate(sl["points"]):
            item = src_sl[j] if j < len(src_sl) and isinstance(src_sl[j], dict) else None
            if not item or item.get("scene") not in VALID_SCENES:
                sl_out.append(None)
                continue
            sc = item["scene"]
            md = item.get("mood") if item.get("mood") in VALID_MOODS else "sparkle"
            lbl = str(item.get("label") or "Visual Story").strip()[:28]
            nodes = [str(n).strip()[:20] for n in (item.get("nodes") or []) if str(n).strip()][:3]
            pr = str(item.get("prompt") or pt).strip()[:180]
            sl_out.append({"scene": sc, "label": lbl, "mood": md, "nodes": nodes, "prompt": pr})
        out.append(sl_out)
    return {"slides": out}


ALLOWED_EXT = {".pptx", ".docx", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".md"}
IMG_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _text_from_pptx(raw):
    from pptx import Presentation
    prs, out = Presentation(io.BytesIO(raw)), []
    for i, sl in enumerate(prs.slides, 1):
        parts = []
        for sh in sl.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                parts.append(sh.text_frame.text.strip())
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
            parts.append(sl.notes_slide.notes_text_frame.text.strip())
        if parts:
            out.append(f"Slide {i}:\n" + "\n".join(parts))
    return "\n\n".join(out)


def _text_from_docx(raw):
    import docx
    d, out = docx.Document(io.BytesIO(raw)), []
    out += [p.text.strip() for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)


def _text_from_pdf(raw):
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(raw))
    return "\n".join((p.extract_text() or "") for p in rd.pages[:40]).strip()


def _gemini_read(raw, mime):
    resp = gemini_call(
        contents=[types.Part.from_bytes(data=raw, mime_type=mime),
                  "Extract all readable text from this file, in reading order. If it is a diagram, chart or photo, "
                  "describe what it shows in a few clear sentences so it can be taught as a lesson. Plain text only."],
        config=types.GenerateContentConfig(max_output_tokens=4096),
    )
    return (resp.text or "").strip()


@router.post("/extract")
async def extract(file: UploadFile = File(...)):
    if not file or not file.filename:
        return JSONResponse({"error": "No file received."}, status_code=400)
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return JSONResponse({"error": "This file type is not supported."}, status_code=400)
    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        return JSONResponse({"error": "The file is larger than 15 MB."}, status_code=400)
    try:
        if ext == ".pptx":
            text = _text_from_pptx(raw)
        elif ext == ".docx":
            text = _text_from_docx(raw)
        elif ext == ".pdf":
            text = _text_from_pdf(raw)
            if len(text) < 40:
                text = _gemini_read(raw, "application/pdf")
        elif ext in IMG_MIME:
            text = _gemini_read(raw, IMG_MIME[ext])
        else:
            text = raw.decode("utf-8", "ignore")
    except errors.APIError as e:
        return api_error_response(e)
    except Exception as e:
        return JSONResponse({"error": f"Could not read this file: {str(e)[:120]}"}, status_code=500)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return JSONResponse({"error": "No readable text was found in this file."}, status_code=400)
    return {"text": text[:MAX_CHARS], "name": file.filename, "truncated": len(text) > MAX_CHARS}


@router.post("/pptx")
def pptx_export(data: dict = Body(default={})):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt
    from PIL import Image

    slides = data.get("slides") or []
    pal = data.get("pal") or ["#1b2a49", "#0d1730", "#ffffff", "#dbe3f0", "#c8a24a", "#2a3d66"]
    if not slides:
        return JSONResponse({"error": "There are no slides to export."}, status_code=400)
    WI, HI = 13.333, 7.5
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(WI), Inches(HI)

    def rgb(h):
        h = str(h or "#000000").lstrip("#")
        return RGBColor.from_string((h + "000000")[:6].upper())

    for n, s in enumerate(slides, 1):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        fill = sl.background.fill
        if s.get("bg"):
            fill.solid()
            fill.fore_color.rgb = rgb(s["bg"])
        else:
            fill.gradient()
            fill.gradient_angle = 315
            st = fill.gradient_stops
            st[0].color.rgb, st[0].position = rgb(pal[0]), 0
            st[1].color.rgb, st[1].position = rgb(pal[1]), 1
        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.14), prs.slide_height)
        bar.fill.solid()
        bar.fill.fore_color.rgb = rgb(pal[4])
        bar.line.fill.background()
        for e in s.get("els", []):
            x, y, w, h = [float(e.get(k, 0) or 0) for k in ("x", "y", "w", "h")]
            L, T, W, H = Inches(WI * x / 100), Inches(HI * y / 100), Inches(WI * w / 100), Inches(HI * h / 100)
            if e.get("type") == "text":
                tb = sl.shapes.add_textbox(L, T, W, H)
                tf = tb.text_frame
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                for i, line in enumerate(str(e.get("text", "")).split("\n")):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(e.get("align"), PP_ALIGN.LEFT)
                    p.space_after = Pt(6)
                    r = p.add_run()
                    r.text = line
                    r.font.size = Pt(max(8, float(e.get("size", 3) or 3) * 9.6))
                    r.font.bold = bool(e.get("bold"))
                    r.font.color.rgb = rgb(e.get("color"))
                    r.font.name = "Segoe UI"
            elif e.get("type") == "img" and e.get("src"):
                try:
                    im = Image.open(io.BytesIO(base64.b64decode(e["src"].split(",", 1)[1])))
                    im = im.convert("RGBA" if e.get("fit") == "contain" else "RGB")
                    bw, bh = W / 914400 * 150, H / 914400 * 150
                    if e.get("fit") == "contain":
                        im.thumbnail((int(bw), int(bh)))
                        pw, ph = im.size
                        L2, T2 = L + int((W - Inches(pw / 150)) / 2), T + int((H - Inches(ph / 150)) / 2)
                        W2, H2 = Inches(pw / 150), Inches(ph / 150)
                    else:
                        ar, iw, ih = bw / bh, im.width, im.height
                        if iw / ih > ar:
                            nw = int(ih * ar)
                            im = im.crop(((iw - nw) // 2, 0, (iw - nw) // 2 + nw, ih))
                        else:
                            nh = int(iw / ar)
                            im = im.crop((0, (ih - nh) // 2, iw, (ih - nh) // 2 + nh))
                        L2, T2, W2, H2 = L, T, W, H
                    buf = io.BytesIO()
                    im.save(buf, "PNG" if im.mode == "RGBA" else "JPEG", **({} if im.mode == "RGBA" else {"quality": 92}))
                    buf.seek(0)
                    pic = sl.shapes.add_picture(buf, L2, T2, W2, H2)
                    pic.line.color.rgb = rgb(pal[5])
                    pic.line.width = Pt(3)
                except Exception:
                    pass
        ft = sl.shapes.add_textbox(Inches(WI - 3.3), Inches(HI - 0.5), Inches(3), Inches(0.3))
        fr = ft.text_frame.paragraphs[0]
        fr.alignment = PP_ALIGN.RIGHT
        bgc = str(s.get("bg") or "").lstrip("#")
        light = len(bgc) == 6 and (0.299 * int(bgc[0:2], 16) + 0.587 * int(bgc[2:4], 16) + 0.114 * int(bgc[4:6], 16)) > 150
        r = fr.add_run()
        r.text = f"ClassMitra  {n}/{len(slides)}"
        r.font.size = Pt(10)
        r.font.color.rgb = rgb("#555555" if light else pal[3])
    if data.get("script"):
        prs.slides[0].notes_slide.notes_text_frame.text = str(data["script"])[:4000]
    bio = io.BytesIO()
    prs.save(bio)
    return Response(
        content=bio.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": 'attachment; filename="classmitra-slides.pptx"'},
    )


_img_cache = {}
STYLES = {
    "photo": ("Real-life DSLR photograph, natural daylight, authentic real-world photo of: ",
              ", realistic photography, anatomically accurate, single clear subject, completely blank with zero text, no words, no letters, no signs, no labels, no watermark"),
    "2d": ("Flat 2D vector illustration artwork, clean cartoon drawing, crisp shapes, soft cel-shaded colors, NOT a photograph, NOT realistic: ",
           ", flat 2D vector illustration style, anatomically accurate, single clear subject, no photorealism, completely blank with zero text, no words, no letters, no signs, no labels, no typography, no watermark"),
    "3d": ("Stylized 3D clay render artwork, smooth 3D models, soft studio lighting, NOT a real photograph: ",
           ", 3D digital render style, anatomically accurate, single clear subject, completely blank with zero text, no words, no letters, no signs, no labels, no watermark"),
    "cinematic": ("Cinematic stylized 4K digital artwork, dramatic lighting, rich depth of field: ",
                  ", cinematic artwork style, anatomically accurate, single clear subject, completely blank with zero text, no words, no letters, no signs, no labels, no watermark"),
}


def _get(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=dict({"User-Agent": "ClassMitra/1.0 (student project; github.com/Ankita2005899)"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "image/jpeg").split(";")[0]


def _data_uri(raw, ctype):
    if not ctype.startswith("image/") or len(raw) < 1000:
        raise ValueError("not an image")
    return f"data:{ctype};base64,{base64.b64encode(raw).decode()}"


_poll_lock, _poll_last = threading.Lock(), 0.0


def _pollinations(prompt):
    global _poll_last
    qs = urllib.parse.quote(prompt)
    pkey = get_settings().pollinations_api_key.strip()
    if pkey and not pkey.startswith("paste_"):
        return _data_uri(*_get(f"https://gen.pollinations.ai/image/{qs}?width=800&height=800&key={pkey}", timeout=60))
    url = f"https://image.pollinations.ai/prompt/{qs}?width=640&height=640&nologo=true"
    with _poll_lock:
        for _ in range(2):
            wait = 5 - (time.time() - _poll_last)
            if wait > 0:
                time.sleep(wait)
            _poll_last = time.time()
            try:
                return _data_uri(*_get(url, timeout=30))
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise
        raise RuntimeError("image service busy")


def _gemini_svg(desc, style):
    style_hint = {
        "2d": "flat 2D vector cartoon illustration with vibrant soft gradients and clean shapes",
        "3d": "stylized 3D-shaded vector illustration with radial highlights and soft drop shadows",
        "cinematic": "dramatic moody vector artwork with rich lighting gradients and depth",
    }.get(style, "colourful 2D vector illustration")
    prompt = (
        f"Create a rich, expressive, colourful {style_hint} as valid SVG (viewBox='0 0 800 600', width='800', height='600') "
        f"showing: {desc}. Include a pleasant background, main subject(s) with accurate shapes and warm colours. "
        "CRITICAL: Do NOT include ANY <text> elements, letters, words, or numbers in the SVG. Return ONLY raw <svg ...>...</svg> XML without markdown fences."
    )
    resp = gemini_call(contents=prompt, config=types.GenerateContentConfig(max_output_tokens=4096))
    m = re.search(r"<svg[\s\S]*?</svg>", (resp.text or "").strip(), flags=re.I)
    if not m:
        raise ValueError("Gemini did not return valid SVG")
    svg = m.group(0)
    if "xmlns=" not in svg:
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


_MEDIA_NOISE = {
    "image", "images", "photo", "photos", "picture", "pictures", "pic", "pics",
    "hd", "png", "jpg", "jpeg", "wallpaper", "visual", "visuals", "the", "of",
    "in", "on", "at", "to", "for", "and", "or", "a", "an", "with", "about", "by", "from",
}
_GENERIC_LOC_WORDS = {"state", "country", "city", "town", "district", "region", "province"}
_OFFTOPIC_WORDS = {
    "election", "legislative", "assembly", "census", "constituency", "tabler", "icon",
    "icons", "logo", "favicon", "admiralty", "periodic", "album", "song", "stub",
    "selfie", "portrait", "signature", "seal", "emblem", "coat", "war", "anglo",
    "tiefenthaler", "old man", "woman",
}


def _series_key(title: str) -> str:
    """Collapse numbered/Roman-numeral photo series (e.g. '... Bihar, I', '... II') into one unique key."""
    s = re.sub(r"\.[a-z0-9]{2,5}$", "", str(title or ""), flags=re.I)
    s = re.sub(r"[,(\[\-_]+\s*(?:I|II|III|IV|V|VI|VII|VIII|IX|X|\d{1,3})\s*[)\]]*\s*$", "", s, flags=re.I)
    words = [w.lower() for w in re.findall(r"[a-zA-Z0-9]+", s) if w.lower() not in _MEDIA_NOISE]
    return " ".join(words[:5])


def _clean_search_kws(q: str) -> tuple[str, list[str], bool]:
    norm_q = re.sub(r"['’]s\b", "", q, flags=re.I)
    norm_q = re.sub(r"[^\w\s-]", " ", norm_q)
    norm_q = re.sub(r"\s+", " ", norm_q).strip()
    kws = list(dict.fromkeys(
        (w.lower().rstrip("s") if len(w) > 3 else w.lower())
        for w in norm_q.split()
        if w.lower() not in _MEDIA_NOISE
    ))
    if not kws:
        kws = list(dict.fromkeys(w.lower() for w in norm_q.split() if w))
    wants_map = "map" in kws
    return norm_q, kws, wants_map


def _commons(q):
    _, kws, wants_map = _clean_search_kws(q)
    core_kws = [k for k in kws if k not in _GENERIC_LOC_WORDS] or kws
    search_q = " ".join(kws[:5]) or q

    # Prefer canonical Wikipedia hero thumbnail when no specific Commons series query dominates
    if not wants_map and core_kws:
        try:
            wapi = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
                "action": "query", "list": "search", "srsearch": " ".join(core_kws[:4]), "srlimit": 4, "format": "json"
            })
            hits = json.loads(_get(wapi, timeout=8)[0]).get("query", {}).get("search") or []
            for h in hits:
                tl = h.get("title", "").lower()
                if any(b in tl.split() for b in _OFFTOPIC_WORDS if b not in kws):
                    continue
                if any(k in tl for k in core_kws):
                    s_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(h["title"].replace(" ", "_"))
                    sdata = json.loads(_get(s_url, timeout=8)[0])
                    thumb = (sdata.get("thumbnail") or {}).get("source")
                    if thumb and not thumb.lower().endswith(".svg"):
                        return _data_uri(*_get(thumb, timeout=12))
        except Exception:
            pass

    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": search_q, "gsrnamespace": 6,
        "gsrlimit": 10, "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": 800, "format": "json"})
    pages = json.loads(_get(url, timeout=10)[0]).get("query", {}).get("pages", {})
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        ftitle = str(p.get("title") or "").lower()
        if any(b in ftitle for b in _OFFTOPIC_WORDS if b not in kws):
            continue
        ii = (p.get("imageinfo") or [{}])[0]
        if ii.get("mime") in ("image/jpeg", "image/png", "image/svg+xml") and ii.get("thumburl"):
            try:
                return _data_uri(*_get(ii["thumburl"], timeout=15))
            except Exception:
                continue
    return None


class NoKeys(Exception):
    pass


VARIANTS = ["", ", centered framing", ", wide view", ", detailed composition", ", clean layout"]


def _cloudflare(prompt):
    s = get_settings()
    acct, tok = s.cf_account_id.strip(), s.cf_api_token.strip()
    if not acct or not tok or acct.startswith("paste_") or tok.startswith("paste_"):
        raise NoKeys("no CF_ACCOUNT_ID / CF_API_TOKEN in backend/.env")
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell",
        data=json.dumps({"prompt": prompt[:1500], "steps": 4}).encode(),
        headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {e.read().decode('utf-8', 'ignore')[:200]}")
    b64 = (data.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"no image in reply: {str(data)[:200]}")
    return "data:image/jpeg;base64," + b64


@router.get("/image")
def image(q: str = Query(default=""), p: str = Query(default=""), style: str = Query(default="photo"), n: int = Query(default=0), exact: str = Query(default="")):
    q, p = q.strip()[:80], p.strip()[:600]
    n = max(0, min(n, 20))
    if style not in STYLES:
        style = "photo"
    if not (q or p):
        return {"url": None, "why": "empty prompt"}
    ck = (q, p, style, n, exact)
    if ck in _img_cache:
        return {"url": _img_cache[ck]}
    uri, why = None, []
    if exact == "1" and style == "photo" and q:
        try:
            uri = _commons(q)
            if not uri:
                why.append("commons(exact): no photo found")
        except Exception as e:
            why.append(f"commons(exact): {e}")

    s = get_settings()
    key = s.pexels_api_key.strip()
    if style == "photo" and not uri and key and not key.startswith("paste_"):
        try:
            raw, _ = _get(f"https://api.pexels.com/v1/search?per_page=1&page={n + 1}&orientation=landscape&query={urllib.parse.quote(q or p)}", {"Authorization": key}, 8)
            photos = json.loads(raw).get("photos") or []
            if photos:
                uri = _data_uri(*_get(photos[0]["src"]["large"], timeout=10))
        except Exception as e:
            why.append(f"pexels: {e}")

    base_desc = re.sub(r"\b(sign|signboard|poster|banner|label|caption|title|text|letter|letters|word|words|typography|written)\b", "", p or q, flags=re.I)
    if style != "photo":
        base_desc = re.sub(r"\b(photo|photograph|photorealistic|realistic|camera|dslr|real[- ]life)\b", "", base_desc, flags=re.I)
    base_desc = re.sub(r"\s+", " ", base_desc).strip(" ,.;:") or q
    pre, suf = STYLES[style]
    scene = f"{pre}{base_desc}{suf}"

    if not uri:
        try:
            uri = _cloudflare(scene + VARIANTS[n % len(VARIANTS)])
        except NoKeys as e:
            why.append(f"cloudflare: {e}")
        except Exception as e:
            why.append(f"cloudflare: {e}")
    if not uri and style == "photo":
        try:
            uri = _commons(q or base_desc)
        except Exception as e:
            why.append(f"commons: {e}")
    if not uri and style != "photo":
        try:
            uri = _gemini_svg(base_desc, style)
        except Exception as e:
            why.append(f"svg: {e}")
    if not uri:
        try:
            uri = _pollinations(scene)
        except Exception as e:
            why.append(f"pollinations: {e}")
    if not uri:
        loc = search_local_images(q or p, limit=1)
        if loc:
            uri = loc[0]["url"]
        else:
            uri = offline_diagram_svg(q or base_desc, "ClassMitra", style, variant=n)
    if uri:
        _img_cache[ck] = uri
    return {"url": uri, "why": "; ".join(why)[:300]}


_WHISPER_NOISE_RE = re.compile(
    r"^(thank\s+you(\s+very\s+much|\s+all)?|thanks(\s+for\s+watching)?|you|bye+|ok(ay)?|um+|uh+|ah+|hmm+|"
    r"music|applause|silence|subtitles?\s+by.*|amara\.org.*|mbc.*|please\s+subscribe.*)\W*$",
    re.I,
)
_CHATTER_RE = re.compile(
    r"^(hello+|hi+|hey|good\s+(morning|afternoon|evening)|can\s+you\s+hear\s+me|am\s+i\s+audible|"
    r"sit\s+down|open\s+your\s+(book|notebook)|wait\s+a\s+(second|minute)|one\s+minute|"
    r"let'?s\s+start|are\s+you\s+ready|did\s+you\s+understand|any\s+doubt\??|ok(ay)?\s+(then|students|everyone))\W*$",
    re.I,
)
_FILLER_WORDS_RE = re.compile(
    r"\b(okay|ok|let's see|lets see|now we can start|today's topic|which is related to|and all|basically|"
    r"you know|so yeah|actually|listen carefully|look at the board|pay attention|all of you)\b",
    re.I,
)


def _transcribe_whisperflow(audio_bytes: bytes, lang: str = "en-IN", subject: str = "General", current_topic: str = "") -> tuple[str, dict]:
    """Transcribe classroom speech cleanly (near or far-field) via Cloudflare WhisperFlow models."""
    s = get_settings()
    acct, tok = (s.cf_account_id or "").strip(), (s.cf_api_token or "").strip()
    if not acct or not tok or acct.startswith("paste_") or tok.startswith("paste_"):
        raise HTTPException(503, "WhisperFlow requires CF_ACCOUNT_ID and CF_API_TOKEN in backend/.env.")

    short_lang = "hi" if str(lang).lower().startswith("hi") else "en"
    hint = f"Classroom lecture on {subject}."
    if current_topic:
        hint += f" Current topic: {current_topic}."
    hint += " Crisp technical terms, formulas, definitions, and academic keywords."

    b64 = base64.b64encode(audio_bytes).decode("ascii")
    attempts = [
        ("@cf/openai/whisper-large-v3-turbo", json.dumps({"audio": b64, "task": "transcribe", "language": short_lang, "initial_prompt": hint[:220]}).encode("utf-8"), "application/json"),
        ("@cf/openai/whisper", audio_bytes, "application/octet-stream"),
    ]
    last_err = None
    for model, payload, ctype in attempts:
        req = urllib.request.Request(
            f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
            data=payload,
            headers={"Authorization": "Bearer " + tok, "Content-Type": ctype},
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                res = json.loads(r.read().decode("utf-8"))
            info = res.get("result") or {}
            txt = re.sub(r"\s+", " ", str(info.get("text") or "")).strip()
            meta = info.get("transcription_info") or {}
            return txt, {"model": model, "duration_after_vad": meta.get("duration_after_vad"), "duration": meta.get("duration")}
        except Exception as e:
            last_err = e
    raise HTTPException(502, f"WhisperFlow transcription error: {str(last_err)[:160]}")


def _is_non_content_speech(text: str, meta: dict | None = None) -> bool:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean or len(clean) < 3:
        return True
    if _WHISPER_NOISE_RE.match(clean) or _CHATTER_RE.match(clean):
        return True
    vad = (meta or {}).get("duration_after_vad")
    if isinstance(vad, (int, float)) and vad <= 0.14 and len(clean.split()) <= 3:
        return True
    return False


def _run_smart_format(speech: str, subject: str = "General", current_topic: str = "") -> dict:
    """Filter conversational noise and extract ONLY key titles, sub-points, definitions, formulas, and accurate visual cues."""
    is_real_subj = subject in ("History", "Geography")
    if _is_non_content_speech(speech):
        return {
            "ignore": True, "talking_about": "", "title": "", "points": [],
            "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "",
            "image_style": "photo" if is_real_subj else "2d",
        }

    system = (
        f"You are an ultra-selective Smart TV classroom board assistant. Subject: {subject}. "
        f"Current active topic on board: {current_topic or 'None yet'}. "
        "The teacher just spoke aloud (possibly from across the classroom). "
        "RULE 1 — STRICTLY NO UNNECESSARY TEXT: Strip ALL filler phrases, greetings, mic tests, classroom instructions "
        "('okay', 'let's see', 'students write this down', 'can you hear me', 'now look here', 'hello', 'thank you', 'basically', 'you know'). "
        "If the spoken utterance contains ONLY conversational chatter/filler and NO concrete academic title, concept, sub-point, definition, formula, or exam fact, "
        'return {"ignore": true, "talking_about": "", "title": "", "points": [], "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "", "image_style": "2d"}. '
        "RULE 2 — IMPORTANT TITLES & CONDENSED SUB-POINTS ONLY: "
        "Set 'title' (2-6 word bold topic heading) ONLY if NO 'Current active topic on board' is set yet, or the teacher explicitly announces a brand-new topic/chapter; otherwise keep 'title' EMPTY (''). "
        "Set 'talking_about' (2-4 word active concept pill). "
        "Put ONLY important key sub-points / main details in 'points' (max 3 concise items, each 'text' <= 14 words, telegraphic textbook style, NO conversational sentences!). Give each a sharp 1-2 word 'label' and set 'level' to 'subpoint'. "
        "RULE 3 — CORE DETAIL: Populate 'definition' (<= 16 words) if a term was defined, 'formula' (clean Unicode symbols like ∂f/∂x, ∫, ∑, √, x², → — NEVER LaTeX backslashes or $) if math/science formula spoken, and 'important' (key exam rule/year/fact) ONLY when directly relevant. Leave unused fields ''. "
        "RULE 4 — EXACT VISUAL CUE: Provide 'image_query' (3-5 crisp keywords for the specific concept spoken, or '' if no visual needed) and 'image_prompt' (<= 25 words, concrete visual scene, zero text/labels inside image) ONLY when a concrete visual helps explain the concept. "
        f"Set 'image_style' to '{'photo' if is_real_subj else '2d'}'. "
        'Return ONLY JSON: {"ignore":false,"talking_about":"...","title":"...","points":[{"level":"subpoint","label":"...","text":"...","color":"#38bdf8|#ffd54a|#43d97b|#ff9e55|#f472b6"}],'
        '"definition":"...","formula":"...","important":"...","image_query":"...","image_prompt":"...","image_style":"2d|photo"}.'
    )
    try:
        resp = gemini_call(contents=json.dumps({"subject": subject, "current_topic": current_topic, "speech": speech}),
                           config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=1600, response_mime_type="application/json"))
        d = json.loads((resp.text or "").strip().removeprefix("```json").removesuffix("```").strip())
        if d.get("ignore"):
            return {
                "ignore": True, "talking_about": "", "title": "", "points": [],
                "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "",
                "image_style": "photo" if is_real_subj else "2d",
            }
        pts = []
        for p in (d.get("points") or [])[:4]:
            if isinstance(p, dict) and str(p.get("text") or "").strip():
                pts.append({
                    "level": "subpoint" if p.get("level") != "common" else "common",
                    "label": re.sub(r"[*_`]+", "", str(p.get("label") or "")).strip()[:24],
                    "text": re.sub(r"[*_`]+", "", str(p.get("text") or "")).strip()[:160],
                    "color": str(p.get("color") or "#38bdf8")[:16],
                })
        title_out = re.sub(r"[*_`#]+", "", str(d.get("title") or "")).strip()[:90]
        defn = re.sub(r"[*_`]+", "", str(d.get("definition") or "")).strip()[:220]
        form = str(d.get("formula") or "").strip()[:180]
        imp = re.sub(r"[*_`]+", "", str(d.get("important") or "")).strip()[:200]
        if not title_out and not pts and not defn and not form and not imp:
            return {
                "ignore": True, "talking_about": "", "title": "", "points": [],
                "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "",
                "image_style": "photo" if is_real_subj else "2d",
            }
        return {
            "ignore": False,
            "talking_about": str(d.get("talking_about") or "").strip()[:60],
            "title": title_out,
            "points": pts,
            "definition": defn,
            "formula": form,
            "important": imp,
            "image_query": str(d.get("image_query") or "").strip()[:80],
            "image_prompt": str(d.get("image_prompt") or "").strip()[:240],
            "image_style": "photo" if d.get("image_style") == "photo" else "2d",
        }
    except Exception:
        cleaned = _FILLER_WORDS_RE.sub("", speech)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.!?")
        if _is_non_content_speech(cleaned) or len(cleaned.split()) < 2:
            return {
                "ignore": True, "talking_about": "", "title": "", "points": [],
                "definition": "", "formula": "", "important": "", "image_query": "", "image_prompt": "",
                "image_style": "photo" if is_real_subj else "2d",
            }
        return {
            "ignore": False,
            "talking_about": current_topic or subject,
            "title": "" if current_topic else " ".join(cleaned.split()[:5]),
            "points": [{"level": "subpoint", "label": "Key Point", "text": cleaned[:160], "color": "#38bdf8"}],
            "definition": "", "formula": "", "important": "",
            "image_query": cleaned[:60], "image_prompt": cleaned[:180],
            "image_style": "photo" if is_real_subj else "2d",
        }


@router.post("/smart_format")
def smart_format(data: dict = Body(default={})):
    speech = str(data.get("speech") or "").strip()[:2000]
    subject = str(data.get("subject") or "General").strip()[:60]
    current_topic = str(data.get("current_topic") or "").strip()[:120]
    if not speech:
        return JSONResponse({"error": "No speech text received."}, status_code=400)
    return _run_smart_format(speech, subject, current_topic)


@router.post("/whisperflow")
async def whisperflow_transcribe(
    audio: UploadFile = File(...),
    subject: str = Form("General"),
    lang: str = Form("en-IN"),
    current_topic: str = Form(""),
    smart: bool = Form(True),
):
    raw = await audio.read()
    if len(raw) < 600 or len(raw) > 8_000_000:
        return {"transcript": "", "ignored": True, "formatted": None, "engine": "whisperflow"}

    transcript, meta = _transcribe_whisperflow(raw, lang=lang, subject=subject, current_topic=current_topic)
    if _is_non_content_speech(transcript, meta):
        return {"transcript": transcript, "ignored": True, "formatted": None, "engine": "whisperflow", "meta": meta}

    formatted = _run_smart_format(transcript, subject=subject, current_topic=current_topic) if smart else None
    ignored = bool(formatted and formatted.get("ignore"))
    return {
        "transcript": transcript,
        "ignored": ignored,
        "formatted": None if ignored else formatted,
        "engine": "whisperflow",
        "meta": meta,
    }


def _math_table_svgs(num: int) -> list[dict]:
    """Generate crisp, 100%-accurate SVG multiplication table charts for Mathematics searches."""
    themes = [
        ("Table of {n} (Board View)", "#0c1b33", "#152b4f", "#ffd54a", "#eef5ff", "#38bdf8"),
        ("Table of {n} (Textbook Card)", "#fdfbf7", "#ffffff", "#1f4d4a", "#14212b", "#e8a317"),
        ("Table of {n} (Grid Chart)", "#161b2e", "#1e2742", "#43d97b", "#f3f6fc", "#ff7a1a"),
        ("Table of {n} (Flash Sheet)", "#1f162e", "#2b1e42", "#f472b6", "#f8f4ff", "#ffd54a"),
    ]
    out = []
    for idx, (lbl, bg, card, head, ink, acc) in enumerate(themes):
        rows_svg = []
        if idx % 2 == 0:
            for k in range(1, 11):
                y = 104 + (k - 1) * 44
                rows_svg.append(f'<rect x="64" y="{y - 26}" width="472" height="36" rx="8" fill="{card}" opacity="0.92"/>')
                rows_svg.append(f'<text x="150" y="{y}" font-size="24" font-weight="700" fill="{ink}" text-anchor="middle">{num}  ×  {k}</text>')
                rows_svg.append(f'<text x="300" y="{y}" font-size="24" font-weight="800" fill="{acc}" text-anchor="middle">=</text>')
                rows_svg.append(f'<text x="440" y="{y}" font-size="26" font-weight="800" fill="{head}" text-anchor="middle">{num * k}</text>')
        else:
            for k in range(1, 11):
                col = 0 if k <= 5 else 1
                row = (k - 1) % 5
                bx = 42 + col * 268
                by = 115 + row * 82
                rows_svg.append(f'<rect x="{bx}" y="{by}" width="248" height="66" rx="12" fill="{card}" stroke="{acc}" stroke-width="2"/>')
                rows_svg.append(f'<text x="{bx + 124}" y="{by + 42}" font-size="24" font-weight="800" fill="{ink}" text-anchor="middle">{num} × {k} = <tspan fill="{acc}">{num * k}</tspan></text>')
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 560" width="600" height="560" font-family="Segoe UI, Arial, sans-serif">'
            f'<rect width="600" height="560" rx="20" fill="{bg}"/>'
            f'<rect x="24" y="20" width="552" height="52" rx="12" fill="{acc}" opacity="0.18"/>'
            f'<text x="300" y="54" font-size="28" font-weight="800" fill="{head}" text-anchor="middle">Multiplication Table of {num}</text>'
            + "".join(rows_svg) + "</svg>"
        )
        uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
        out.append({"title": lbl.format(n=num), "url": uri, "source": "ClassMitra Math"})
    return out


@router.get("/smart_search")
def smart_search(q: str = Query(default=""), subject: str = Query(default="General")):
    q, subject = q.strip()[:120], subject.strip()[:60]
    if not q:
        return JSONResponse({"error": "Please enter something to search."}, status_code=400)

    norm_q, kws, wants_map = _clean_search_kws(q)
    core_kws = [k for k in kws if k not in _GENERIC_LOC_WORDS] or kws

    banned_words = set(_OFFTOPIC_WORDS)
    if wants_map:
        banned_words |= {"roadway", "wind", "highway", "railway", "metro", "sunset", "sunrise", "bridge", "beach"}
    banned_active = {b for b in banned_words if b not in kws}

    def rel_score(text, is_wiki_title=False):
        tl = re.sub(r"[^\w\s]", " ", str(text or "").lower())
        tokens = tl.split()
        stems = {w.rstrip("s") if len(w) > 3 else w for w in tokens}
        if any(b in tl or b in stems or b in tokens for b in banned_active):
            return -15
        if is_wiki_title:
            hits = sum(2 if k in stems or k in tokens else 0 for k in core_kws)
            # Prefer exact canonical title matches over verbose sub-topic/year pages
            exact_bonus = 3 if stems <= set(kws) or len(tokens) <= len(core_kws) else 0
            return hits + exact_bonus - max(0, len(tokens) - 4)
        if wants_map and not ({"map", "drainage", "basin", "geography", "location", "locator", "political"} & stems):
            return -5
        base = sum(1 for k in core_kws if k in stems or k in tokens)
        if wants_map and "map" in stems:
            base += 1
        return base

    summary, wiki_title, wiki_url = "", "", ""
    results, seen_urls, seen_series = [], set(), set()

    def add_result(title, url, source, series_id=None):
        if not url or url in seen_urls:
            return
        sk = series_id if series_id is not None else _series_key(title)
        if sk and sk in seen_series:
            return
        if sk:
            seen_series.add(sk)
        seen_urls.add(url)
        results.append({"title": title[:60], "url": url, "source": source})

    # Special accurate handling for Mathematics multiplication / times table charts
    m_tbl = re.search(r"\b(\d{1,2})\s*(?:times|ka|x|\*)?\s*table\b|\btable\s*(?:of\s*)?(\d{1,2})\b", norm_q, re.I)
    if subject in ("Mathematics", "General") and m_tbl:
        num = int(m_tbl.group(1) or m_tbl.group(2))
        if 1 <= num <= 30:
            summary = f"Multiplication table of {num}: " + ", ".join(f"{num}×{i}={num*i}" for i in range(1, 11))
            wiki_title = f"Table of {num}"
            for idx_m, item in enumerate(_math_table_svgs(num)):
                add_result(item["title"], item["url"], item["source"], series_id=f"math_{num}_{idx_m}")

    # Also check any local offline saved visuals matching this query first
    for loc_item in search_local_images(q, limit=4):
        add_result(loc_item["title"], loc_item["url"], loc_item["source"], series_id=f"loc_{loc_item['title']}")

    # Wikipedia canonical article lookup + article media-list diverse images
    pop_noise = re.compile(r"\b(studio album|album by|song by|singer|discography|film|television series|video game|elections? were held)\b", re.I)
    if not summary:
        try:
            search_str = " ".join(core_kws[:4]) or norm_q
            if subject not in ("General", "English") and subject.lower() not in kws and len(core_kws) <= 2:
                search_str = f"{search_str} {subject}"
            wapi = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": search_str, "srlimit": 6, "format": "json"})
            hits = json.loads(_get(wapi, timeout=8)[0]).get("query", {}).get("search") or []
            for h in sorted(hits, key=lambda x: rel_score(x.get("title"), is_wiki_title=True), reverse=True):
                if rel_score(h.get("title"), is_wiki_title=True) < 1:
                    continue
                cand_title = h["title"]
                s_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(cand_title.replace(" ", "_"))
                sdata = json.loads(_get(s_url, timeout=8)[0])
                ext = str(sdata.get("extract") or "").strip()
                desc = str(sdata.get("description") or "")
                if pop_noise.search(ext) or pop_noise.search(desc):
                    continue
                wiki_title, summary = cand_title, ext[:360]
                wiki_url = (sdata.get("content_urls") or {}).get("desktop", {}).get("page", "")
                thumb = (sdata.get("thumbnail") or {}).get("source")
                if thumb and not any(b in thumb.lower() for b in ("commons-logo", "wikidata", "edit-icon")):
                    try:
                        add_result(f"{wiki_title} (Overview)", _data_uri(*_get(thumb, timeout=10)), "Wikipedia", series_id=f"wiki_hero_{wiki_title}")
                    except Exception:
                        pass
                # Pull up to 4 diverse images curated inside the canonical Wikipedia article itself
                try:
                    m_url = "https://en.wikipedia.org/api/rest_v1/page/media-list/" + urllib.parse.quote(cand_title.replace(" ", "_"))
                    mitems = json.loads(_get(m_url, timeout=8)[0]).get("items") or []
                    for mi in mitems:
                        if len(results) >= 4:
                            break
                        if mi.get("type") != "image" or not mi.get("srcset"):
                            continue
                        mtitle = str(mi.get("title") or "").removeprefix("File:").rsplit(".", 1)[0]
                        if rel_score(mtitle) < 0:
                            continue
                        src = mi["srcset"][-1].get("src") or mi["srcset"][0].get("src") or ""
                        if src.startswith("//"):
                            src = "https:" + src
                        if not src or src.lower().endswith(".svg") and "map" not in mtitle.lower():
                            continue
                        cap = ((mi.get("caption") or {}).get("text") or mtitle or wiki_title).strip()
                        try:
                            add_result(cap[:60] or wiki_title, _data_uri(*_get(src, timeout=10)), "Wikipedia")
                        except Exception:
                            continue
                except Exception:
                    pass
                break
        except Exception:
            pass

    # Wikimedia Commons diverse scored search (excluding series duplicates)
    min_req = len(core_kws) if (wants_map and len(core_kws) <= 3) else max(1, len(core_kws) - 1)
    candidates = []
    search_variants = ([] if (subject in ("Mathematics", "General") and m_tbl) else list(dict.fromkeys([
        " ".join(core_kws),
        (f"{wiki_title} map" if (wiki_title and wants_map) else wiki_title or " ".join(kws)),
    ])))
    for sq in [x for x in search_variants if x]:
        try:
            capi = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
                "action": "query", "generator": "search", "gsrsearch": sq, "gsrnamespace": 6,
                "gsrlimit": 24, "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": 800, "format": "json",
            })
            pages = json.loads(_get(capi, timeout=10)[0]).get("query", {}).get("pages", {})
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                if ii.get("mime") in ("image/jpeg", "image/png", "image/svg+xml") and ii.get("thumburl"):
                    ftitle = str(p.get("title") or q).removeprefix("File:").rsplit(".", 1)[0]
                    sc = rel_score(ftitle)
                    if sc >= min_req:
                        candidates.append((sc, -p.get("index", 99), ftitle, ii["thumburl"]))
        except Exception:
            pass
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for _, _, ftitle, turl in candidates:
        sk = _series_key(ftitle)
        if sk and sk in seen_series:
            continue
        try:
            add_result(ftitle, _data_uri(*_get(turl, timeout=10)), "Wikimedia", series_id=sk)
            if len(results) >= 6:
                break
        except Exception:
            continue

    # Fill up to >=5 accurate visual results using Cloudflare FLUX (or SVG fallback)
    clean_topic = wiki_title or (" ".join(core_kws) if core_kws else norm_q)
    ai_variants = [
        "",
        ", clean educational diagram view",
        ", textbook illustration perspective",
        ", high-clarity classroom visual",
        ", bright crisp educational graphic",
    ]
    style_hint = "realistic detailed geographic map or historical landmark visual" if (subject in ("History", "Geography") or wants_map or wiki_title) else "clear colorful 2D classroom diagram"
    vi = 0
    while len(results) < 5 and vi < len(ai_variants):
        uri = None
        try:
            uri = _cloudflare(f"{clean_topic} ({subject}), {style_hint}{ai_variants[vi]}, accurate educational visual, no blurry text, no watermark")
        except Exception:
            if vi == 0:
                try:
                    uri = _gemini_svg(f"{clean_topic} ({subject})", "2d")
                except Exception:
                    uri = None
        if uri:
            add_result(f"{clean_topic} ({vi + 1})", uri, "ClassMitra AI", series_id=f"ai_{vi}_{clean_topic}")
        vi += 1

    if len(results) < 5:
        for off_it in offline_search_images(q, subject, style_hint):
            add_result(off_it["title"], off_it["url"], off_it["source"], series_id=f"off_{len(results)}_{off_it['title']}")
            if len(results) >= 5:
                break

    return {
        "query": q, "wiki_title": wiki_title, "summary": summary, "wiki_url": wiki_url,
        "google_url": "https://www.google.com/search?" + urllib.parse.urlencode({"q": f"{q} {subject}".strip()}),
        "google_images_url": "https://www.google.com/search?" + urllib.parse.urlencode({"tbm": "isch", "q": f"{q} {subject}".strip()}),
        "images": results[:6],
    }


@router.post("/explain_board")
def explain_board(data: dict = Body(default={})):
    subject = str(data.get("subject") or "General").strip()[:60]
    lang = data.get("language", "english")
    tone = data.get("tone", "friend")
    depth = data.get("depth", "medium")
    range_mode = data.get("range_mode", "all")
    from_idx = int(data.get("from_idx") or 1)
    to_idx = int(data.get("to_idx") or 999)
    text_items = [str(x).strip() for x in (data.get("text_items") or []) if str(x).strip()]
    code = str(data.get("code") or "")
    code_lang = str(data.get("code_lang") or "python")

    if not text_items and not code.strip():
        return JSONResponse({"error": "The current slide has no text or code to explain yet."}, status_code=400)
    if lang not in LANGS:
        lang = "english"
    tone_desc = {
        "friend": "a warm, encouraging close friend talking casually and clearly, using everyday examples",
        "teacher": "a friendly, patient classroom teacher explaining clearly step by step",
        "simple": "a super simple beginner mentor who avoids jargon and explains as if to a complete beginner",
    }.get(tone, "a friendly, helpful guide")
    depth_desc = {
        "short": "Keep it brief and crisp (around 60-90 words): quick big-picture summary only.",
        "medium": "Give a clear step-by-step walkthrough (around 120-180 words) covering each key idea and line.",
        "deep": "Give a thorough, deep step-by-step explanation (around 220-320 words) explaining every single detail, why it works, and how data flows.",
    }.get(depth, "Give a clear step-by-step explanation.")

    selected_text, selected_code = text_items, code
    if range_mode == "text":
        selected_code = ""
    elif range_mode == "code":
        selected_text = []
    elif range_mode == "range":
        s_i, e_i = max(1, from_idx), max(max(1, from_idx), to_idx)
        if code.strip():
            sliced = code.splitlines()[s_i - 1:e_i]
            selected_code = "\n".join(f"Line {s_i + k}: {ln}" for k, ln in enumerate(sliced))
            selected_text = []
        else:
            selected_text = text_items[s_i - 1:e_i]

    system = (
        f"You are {tone_desc}. Subject: {subject}. Speak in {LANGS[lang]}. {depth_desc} "
        "If BOTH board text and code are provided, ALWAYS start by explaining the board text cleanly first, and THEN walk through the code step by step. "
        "Output plain spoken text ONLY: no markdown symbols (* # `), no bullet symbols, no emojis."
    )
    payload = json.dumps({"board_text": selected_text, "code_language": code_lang if selected_code.strip() else "", "code": selected_code[:6000]}, ensure_ascii=False)
    try:
        resp = gemini_call(contents=payload, config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=2048))
        script = clean_for_tts(resp.text or "")
        if not script:
            return JSONResponse({"error": "Could not generate explanation."}, status_code=500)
        voice = pick_voice("teacher", lang, "female")
        cleanup_old_audio()
        name = f"{uuid.uuid4().hex}.mp3"
        actual_path = make_audio_retry(script, voice, str(AUDIO_DIR / name), lang) or str(AUDIO_DIR / name)
        return {"script": script, "audio_url": f"/static/audio/{Path(actual_path).name}"}
    except errors.APIError as e:
        return api_error_response(e)
    except Exception as e:
        return JSONResponse({"error": f"Explanation failed: {str(e)[:160]}"}, status_code=500)


@router.post("/ocr_code")
def ocr_code(data: dict = Body(default={})):
    img_uri = str(data.get("image") or "")
    lang = str(data.get("language") or "python").lower()
    if "," not in img_uri:
        return JSONResponse({"error": "No canvas image received."}, status_code=400)
    try:
        raw = base64.b64decode(img_uri.split(",", 1)[1])
    except Exception:
        return JSONResponse({"error": "Invalid image data."}, status_code=400)
    prompt = (
        f"You are reading handwritten programming code written with a stylus/pencil on a Smart Board. Target programming language: {lang}. "
        "Transcribe the handwritten code accurately into clean, properly indented, runnable source code in that language. "
        "Return ONLY the raw source code text with NO markdown code fences and NO explanation."
    )
    try:
        resp = gemini_call(contents=[types.Part.from_bytes(data=raw, mime_type="image/png"), prompt], config=types.GenerateContentConfig(max_output_tokens=2048))
        code = re.sub(r"^```[a-zA-Z0-9+#]*\s*", "", (resp.text or "").strip())
        code = re.sub(r"\s*```$", "", code).strip()
        return {"code": code}
    except errors.APIError as e:
        return api_error_response(e)
    except Exception as e:
        return JSONResponse({"error": f"Could not read handwritten code: {str(e)[:160]}"}, status_code=500)


@router.post("/run_code")
def run_code(data: dict = Body(default={})):
    lang = str(data.get("language") or "python").lower()
    code = str(data.get("code") or "")
    stdin = str(data.get("stdin") or "")
    if not code.strip():
        return JSONResponse({"error": "Code editor is empty."}, status_code=400)
    if len(code) > 20000:
        return JSONResponse({"error": "Code is too long."}, status_code=400)

    with tempfile.TemporaryDirectory() as tmp:
        try:
            if lang == "python":
                fp = os.path.join(tmp, "main.py")
                Path(fp).write_text(code, encoding="utf-8")
                p = subprocess.run([sys.executable, fp], input=stdin, capture_output=True, text=True, timeout=6)
                return {"stdout": p.stdout, "stderr": p.stderr, "code": p.returncode, "engine": "Python (local)"}
            if lang in ("javascript", "js") and shutil.which("node"):
                fp = os.path.join(tmp, "main.js")
                Path(fp).write_text(code, encoding="utf-8")
                p = subprocess.run([shutil.which("node"), fp], input=stdin, capture_output=True, text=True, timeout=6)
                return {"stdout": p.stdout, "stderr": p.stderr, "code": p.returncode, "engine": "Node.js (local)"}
            if lang in ("cpp", "c") and shutil.which("g++" if lang == "cpp" else "gcc"):
                comp = shutil.which("g++" if lang == "cpp" else "gcc")
                src = os.path.join(tmp, "main." + ("cpp" if lang == "cpp" else "c"))
                exe = os.path.join(tmp, "main.exe")
                Path(src).write_text(code, encoding="utf-8")
                c = subprocess.run([comp, src, "-o", exe], capture_output=True, text=True, timeout=10)
                if c.returncode != 0:
                    return {"stdout": "", "stderr": c.stderr, "code": c.returncode, "engine": f"{lang.upper()} (local)"}
                p = subprocess.run([exe], input=stdin, capture_output=True, text=True, timeout=6)
                return {"stdout": p.stdout, "stderr": p.stderr, "code": p.returncode, "engine": f"{lang.upper()} (local)"}
            if lang == "java" and shutil.which("javac") and shutil.which("java"):
                m = re.search(r"public\s+class\s+([A-Za-z_]\w*)", code)
                cls = m.group(1) if m else "Main"
                src = os.path.join(tmp, f"{cls}.java")
                Path(src).write_text(code, encoding="utf-8")
                c = subprocess.run([shutil.which("javac"), src], capture_output=True, text=True, timeout=12)
                if c.returncode != 0:
                    return {"stdout": "", "stderr": c.stderr, "code": c.returncode, "engine": "Java (local)"}
                p = subprocess.run([shutil.which("java"), "-cp", tmp, cls], input=stdin, capture_output=True, text=True, timeout=6)
                return {"stdout": p.stdout, "stderr": p.stderr, "code": p.returncode, "engine": "Java (local)"}
        except subprocess.TimeoutExpired:
            return {"stdout": "", "stderr": "Execution timed out (limit: 6 seconds).", "code": 1, "engine": "Local"}

    try:
        sys_msg = (
            f"Act as a strict {lang.upper()} compiler and runtime. Check the user's code for syntax/type/compile errors first. "
            'If valid, trace execution using stdin and return exact stdout. Return ONLY JSON: {"compile_error":"","stdout":"","stderr":""}.'
        )
        resp = gemini_call(contents=json.dumps({"language": lang, "code": code, "stdin": stdin}),
                           config=types.GenerateContentConfig(system_instruction=sys_msg, max_output_tokens=2048, response_mime_type="application/json"))
        res = json.loads((resp.text or "").strip().removeprefix("```json").removesuffix("```").strip())
        err = res.get("compile_error") or res.get("stderr") or ""
        return {"stdout": res.get("stdout") or "", "stderr": err, "code": 1 if err else 0, "engine": f"{lang.upper()} (Smart Compiler)"}
    except Exception as e:
        return JSONResponse({"error": f"Compiler error: {str(e)[:160]}"}, status_code=500)
