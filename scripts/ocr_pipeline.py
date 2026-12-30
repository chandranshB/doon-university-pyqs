"""Resumable, checkpointed Vision-OCR pipeline for Doon University PYQs.

Supports:
  - Backends: Ollama (local GPU / CI CPU), OpenAI-compatible Vision APIs (DashScope/OpenRouter), Gemini API
  - Atomic checkpointing in data/ocr_data/ocr_state.json (resumes safely after interruption or cron timeout)
  - Time-budgeted (--max-minutes) and count-limited (--limit) batch execution for GitHub Actions cronjobs
  - Automatic schema validation, retry with exponential backoff, and table/math/OR formatting
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageFilter
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config" / "project.json").read_text(encoding="utf-8"))

DATA_DIR = ROOT / CONFIG["paths"]["data_dir"]
PYQ_DIR = ROOT / CONFIG["paths"]["pyqs_dir"]
OCR_DIR = ROOT / CONFIG["paths"]["ocr_dir"]
PAPERS_DIR = OCR_DIR / "papers"
HTML_DIR = OCR_DIR / "html"
FIGURES_DIR = OCR_DIR / "figures"
STATE_FILE = OCR_DIR / "ocr_state.json"
PRIORITY_FILE = OCR_DIR / "priority_queue.json"
REPORTS_FILE = OCR_DIR / "reports.json"
CREST_PATH = ROOT / CONFIG["paths"]["crest_png"]

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
DEFAULT_MODEL = os.environ.get("PYQ_OCR_MODEL", CONFIG["ocr"]["default_model"])
OCR_REVISION = 2

PAGE_PROMPT = """You are a meticulous academic archivist creating an exact 1:1 transcription of a scanned university question paper page.
Transcribe EVERY visible word, equation, table, code snippet, and mark weight faithfully.
Rules:
- Read the printed exam year and semester verbatim from the header only. Never infer them from course codes, handwritten dates or filenames. Use null when absent. Keep all OR alternatives, question labels, continuations and subparts, including their marks. Do not solve or paraphrase.
- Preserve exact question numbering, sub-questions (a, b, i, ii, OR choices), and right-aligned marks.
- Preserve Indic scripts (Sanskrit/Hindi Devanagari with exact matras, visarga, halant), Urdu/foreign languages, and math notation faithfully — NEVER substitute similar words.
- Handle handwritten pen edits and strikethroughs carefully:
  * If printed header text is neatly struck out or fixed in pen (e.g. wrong semester crossed out, typo digit in course code corrected), record BOTH "printed_text" and "corrected_text" in "corrections" with "kind": "struck_through"|"handwritten_override" and "likely_intent": "genuine_correction", and put the CORRECTED value in the main header field.
  * If a question body, marks, or paper margin is scribbled out, whited out, covered, cut off/cropped mid-section, or digitally spliced, report it in "corrections" with "kind": "obscured"|"cropped" and "likely_intent": "possible_tampering" (or "damaged_scan").
- Extract clean metadata WITHOUT field-label prefixes (omit "Course Code with Title:", "Programme Name:", "Department Name:") and do NOT repeat words in "exam_title".
- Put paper-wide notes in "general_instructions"; put section-specific rules (e.g. "Attempt any 4", "निम्नलिखितेषु षड् प्रश्नाः समाधेयाः", "(7×2=14)") inside THAT section's "instructions" ONLY (do NOT copy them into "general_instructions").
- Preserve mathematical notation cleanly (plain Unicode ≤, ≥, ×, ÷, Σ, ∫, √, subscripts/superscripts or clear LaTeX $...$).
- Include a source_regions entry for EACH table and displayed equation with all labels and borders, in normalized [ymin,xmin,ymax,xmax] coordinates (0..1000). Use [] if none. Transcribe these regions too. Check every sign, decimal, exponent, Greek letter and unit against the scan. Escape literal pipes within cells with a backslash.
- Preserve tables as clean markdown pipe tables including any blank spacer rows ("| | |") exactly as printed.
- Preserve page & table layout accurately:
  * Never place a numbered question ("1.", "2.", "Q.1") into section "heading"/"subheading" — use "heading": null when a paper has no SECTION/PART dividers, and put numbered items in "questions".
  * Keep full-width tables directly under their question prompt ("subquestions": [], "table_markdown": "..."); use both "subquestions" and "table_markdown" ONLY when a compact table sits side-by-side beside sub-questions.
- Identify page reading order cues accurately: set "is_cover_header_page": true if this page has the main university header / exam title / course code / Maximum Marks block; extract any printed page number ("Page 2", "- 3 -", etc.) as integer "printed_page_number" (or null if none).
- NEVER invent, complete, or guess missing/unreadable text. Mark anything illegible as [unclear].
- Set "has_diagrams": true ONLY if an actual drawn figure, graph, cartoon/body illustration, circuit, map, or diagram is printed on the scanned page itself (do NOT set it true merely because text asks the student to draw one). For EVERY such visual graphic (excluding the Doon University crest), also include an entry in "figures" with its normalized [ymin, xmin, ymax, xmax] bounding box (0..1000 scale), its "question_num" (or null if orphaned at the top of a continuation page), and a brief "caption".
- If a question has subquestions (a, b, c...), keep ONLY the stem in "text" and put individual parts in "subquestions".
- ALWAYS extract university, exam_title, academic_year, school_department, program, course_code, course_title, time_allowed, and max_marks whenever a university header is visible on THIS image (even if scan index > 1, since PDF scan pages may be out of order). Leave header fields null ONLY when this image has no university header.

Return ONLY valid JSON matching this schema:
{
  "has_university_crest": boolean,
  "is_cover_header_page": boolean,
  "printed_page_number": integer | null,
  "university": string | null,
  "exam_title": string | null,
  "academic_year": string | null,
  "exam_year": string | null,
  "semester": string | null,
  "school_department": string | null,
  "program": string | null,
  "course_code": string | null,
  "course_title": string | null,
  "time_allowed": string | null,
  "max_marks": string | null,
  "general_instructions": [string],
  "sections": [
    {
      "heading": string | null,
      "subheading": string | null,
      "instructions": string | null,
      "questions": [
        {
          "num": string,
          "text": string,
          "marks": string | null,
          "table_markdown": string | null,
          "source_regions": [{"kind": "table" | "equation", "bbox_1000": [integer, integer, integer, integer]}],
          "subquestions": [
            {
              "label": string,
              "text": string,
              "marks": string | null
            }
          ]
        }
      ]
    }
  ],
  "corrections": [
    {
      "location": "header" | "question" | "marks" | "margin",
      "printed_text": string,
      "corrected_text": string | null,
      "kind": "struck_through" | "handwritten_override" | "cropped" | "obscured" | "illegible",
      "likely_intent": "genuine_correction" | "possible_tampering" | "damaged_scan"
    }
  ],
  "has_diagrams": boolean,
  "diagram_notes": [string],
  "figures": [
    {
      "question_num": string | null,
      "caption": string,
      "bbox_1000": [integer, integer, integer, integer]
    }
  ],
  "handwritten_notes": [string]
}"""

_LATEX_MAP = {
    r"\\alpha": "α", r"\\beta": "β", r"\\gamma": "γ", r"\\delta": "δ", r"\\theta": "θ",
    r"\\lambda": "λ", r"\\mu": "μ", r"\\sigma": "σ", r"\\Sigma": "Σ", r"\\pi": "π",
    r"\\sum": "∑", r"\\int": "∫", r"\\prod": "∏", r"\\infty": "∞", r"\\sqrt": "√",
    r"\\le": "≤", r"\\leq": "≤", r"\\ge": "≥", r"\\geq": "≥", r"\\neq": "≠",
    r"\\approx": "≈", r"\\times": "×", r"\\cdot": "·", r"\\div": "÷", r"\\pm": "±",
    r"\\leftarrow": "←", r"\\rightarrow": "→", r"\\to": "→", r"\\implies": "⇒",
    r"\\ln": "ln", r"\\log": "log", r"\\sin": "sin", r"\\cos": "cos", r"\\tan": "tan",
}


def file_id(rel_path: str) -> str:
    return hashlib.sha1(rel_path.replace("\\", "/").encode("utf-8")).hexdigest()[:12]


def pdf_sha256_short(pdf_path: Path) -> str:
    h = hashlib.sha256()
    with pdf_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_json(path: Path, data: Any, indent: int | None = 2) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent))


def load_priority_queue() -> list[dict[str, Any]]:
    if PRIORITY_FILE.exists():
        try:
            data = json.loads(PRIORITY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("requests"), list):
                return [x for x in data["requests"] if isinstance(x, dict) and x.get("path")]
        except Exception:
            pass
    return []


def add_priority_request(rel_path: str, title: str = "") -> dict[str, Any]:
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm.startswith("data/"):
        norm = norm[5:]
    reqs = load_priority_queue()
    found = next((r for r in reqs if r.get("path") == norm), None)
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if found:
        found["votes"] = int(found.get("votes") or 1) + 1
        found["updated_at"] = now
    else:
        found = {"path": norm, "title": title, "votes": 1, "requested_at": now, "updated_at": now}
        reqs.append(found)
    atomic_write_json(PRIORITY_FILE, {"requests": reqs})
    return found


def remove_priority_request(rel_path: str) -> None:
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm.startswith("data/"):
        norm = norm[5:]
    reqs = load_priority_queue()
    kept = [r for r in reqs if r.get("path") != norm]
    if len(kept) != len(reqs):
        atomic_write_json(PRIORITY_FILE, {"requests": kept})


def save_ocr_report(
    rel_path: str,
    category: str,
    notes: str = "",
    title: str = "",
    request_reocr: bool = True,
) -> dict[str, Any]:
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm.startswith("data/"):
        norm = norm[5:]
    reports: list[dict[str, Any]] = []
    if REPORTS_FILE.exists():
        try:
            loaded = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("reports"), list):
                reports = loaded["reports"]
        except Exception:
            pass
    entry = {
        "id": hashlib.sha1(f"{norm}|{time.time()}".encode("utf-8")).hexdigest()[:10],
        "path": norm,
        "title": str(title or "").strip()[:140],
        "category": str(category or "OCR mismatch").strip()[:80],
        "notes": str(notes or "").strip()[:1000],
        "status": "open",
        "reported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    reports.append(entry)
    atomic_write_json(REPORTS_FILE, {"reports": reports})
    if request_reocr:
        add_priority_request(norm, title=title)
    return entry


def load_state() -> dict[str, Any]:
    state: dict[str, Any] = {"version": 1, "papers": {}}
    if STATE_FILE.exists():
        try:
            loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("papers"), dict):
                state = loaded
        except Exception:
            pass

    # Bootstrap any existing JSON papers in PAPERS_DIR not yet recorded in state
    changed = False
    if PAPERS_DIR.exists():
        for jf in PAPERS_DIR.glob("*.json"):
            try:
                doc = json.loads(jf.read_text(encoding="utf-8"))
                rel = (doc.get("source_path") or "").replace("\\", "/")
                if rel and rel not in state["papers"]:
                    pdf_path = DATA_DIR / rel
                    sha = pdf_sha256_short(pdf_path) if pdf_path.exists() else ""
                    q_cnt = sum(len(s.get("questions") or []) for s in doc.get("sections") or [])
                    state["papers"][rel] = {
                        "id": doc.get("id") or jf.stem,
                        "sha256": sha,
                        "status": "done",
                        "attempts": 1,
                        "backend": doc.get("backend", "ollama"),
                        "model": doc.get("model", DEFAULT_MODEL),
                        "pages": doc.get("page_count", 1),
                        "questions": q_cnt,
                        "updated_at": doc.get("processed_at") or time.strftime("%Y-%m-%dT%H:%M:%S"),
                    }
                    changed = True
            except Exception:
                continue
    if changed or not STATE_FILE.exists():
        atomic_write_json(STATE_FILE, state)
    return state


def resize_for_vlm(img_bytes: bytes, max_dim: int = 2560) -> str:
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = im.convert("RGB")
        w, h = im.size
        scale = min(1.0, max_dim / max(w, h))
        if scale < 1.0:
            im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")


def extract_pdf_page_images(pdf_path: Path) -> list[bytes]:
    # Render the complete composited page, including rotation, vectors and masks.
    pages_bytes = []
    with pymupdf.open(pdf_path) as pdf:
        for page in pdf:
            scale = min(300 / 72, 4096 / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            pages_bytes.append(pix.tobytes("png"))
    return pages_bytes


def parse_json_payload(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # Remove trailing commas before } or ] that VLMs occasionally emit
        cleaned = re.sub(r",\s*([}\]])", r"\1", text)
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        candidate = m.group(0) if m else cleaned
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            # Salvage cleanly if JSON truncated mid-stream or unescaped newline inside string
            fixed = re.sub(r'[\x00-\x1f]+', " ", candidate)
            fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
            obj = json.loads(fixed)
    if not isinstance(obj, dict) or not isinstance(obj.get("sections"), list):
        raise ValueError("JSON missing 'sections' list")
    return obj


def _call_ollama(
    b64_img: str,
    model: str,
    prompt: str,
    num_predict: int,
    on_token: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    use_stream = on_token is not None
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt, "images": [b64_img]}],
        "stream": use_stream,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.05, "num_ctx": 8192, "num_predict": num_predict},
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    if not use_stream:
        with urllib.request.urlopen(req, timeout=480) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        return parse_json_payload(raw.get("message", {}).get("content", ""))

    chunks: list[str] = []
    tokens = 0
    last_emit = 0.0
    with urllib.request.urlopen(req, timeout=480) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            pkt = json.loads(line)
            delta = (pkt.get("message") or {}).get("content") or ""
            if delta:
                chunks.append(delta)
                tokens += 1
                now = time.monotonic()
                if tokens == 1 or (now - last_emit) >= 0.2 or pkt.get("done"):
                    on_token(tokens)
                    last_emit = now
            if pkt.get("done"):
                break
    return parse_json_payload("".join(chunks))


def _call_openai_compat(
    b64_img: str,
    model: str,
    prompt: str,
    num_predict: int,
    *,
    api_base: str = "",
    api_key: str = "",
) -> dict[str, Any]:
    api_base = (api_base or os.environ.get("OCR_API_BASE", "")).rstrip("/")
    api_key = api_key or os.environ.get("OCR_API_KEY", "")
    if not api_base or not api_key:
        raise RuntimeError("API base and API key must be set for openai-compat backend")
    payload = {
        "model": model,
        "temperature": 0.05,
        "max_tokens": num_predict,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}},
                ],
            }
        ],
    }
    req = urllib.request.Request(
        f"{api_base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    return parse_json_payload(raw["choices"][0]["message"]["content"])


def _call_nvidia(b64_img: str, model: str, prompt: str, num_predict: int) -> dict[str, Any]:
    api_base = os.environ.get("NVIDIA_API_BASE", "https://integrate.api.nvidia.com/v1")
    api_key = os.environ.get("NVIDIA_API_KEY", "")
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY must be set for nvidia backend")
    return _call_openai_compat(b64_img, model, prompt, num_predict, api_base=api_base, api_key=api_key)


def _call_gemini(b64_img: str, model: str, prompt: str, num_predict: int) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("OCR_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY must be set for gemini backend")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": b64_img}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.05,
            "maxOutputTokens": num_predict,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    text = raw["candidates"][0]["content"]["parts"][0]["text"]
    return parse_json_payload(text)


def available_cloud_backends() -> list[str]:
    clouds: list[str] = []
    if os.environ.get("GEMINI_API_KEY"):
        clouds.append("gemini")
    if os.environ.get("NVIDIA_API_KEY"):
        clouds.append("nvidia")
    if os.environ.get("OCR_API_BASE") and os.environ.get("OCR_API_KEY"):
        clouds.append("openai-compat")
    return clouds


def resolve_backend(requested: str) -> str:
    if requested != "auto":
        return requested
    clouds = available_cloud_backends()
    return clouds[0] if clouds else "ollama"


def resolve_model(backend: str, requested: str | None = None) -> str:
    req = (requested or "").strip()
    ocr_cfg = CONFIG.get("ocr", {})
    if backend == "gemini":
        if req.startswith("gemini-"):
            return req
        return os.environ.get("PYQ_GEMINI_MODEL") or ocr_cfg.get("gemini_model") or "gemini-2.5-pro"
    if backend == "nvidia":
        if "/" in req:
            return req
        return os.environ.get("PYQ_NVIDIA_MODEL") or ocr_cfg.get("nvidia_model") or "nvidia/nemotron-3.5-super-vl-120b-a12b"
    if backend == "openai-compat":
        if "/" in req:
            return req
        return os.environ.get("PYQ_OPENAI_MODEL") or ocr_cfg.get("openai_model") or "qwen/qwen2.5-vl-72b-instruct"
    if req:
        return req
    if os.environ.get("GITHUB_ACTIONS"):
        return os.environ.get("PYQ_OCR_MODEL") or ocr_cfg.get("ci_model") or "qwen3.5:9b"
    return os.environ.get("PYQ_OCR_MODEL") or DEFAULT_MODEL


def call_vision_with_retry(
    b64_img: str,
    backend: str,
    model: str,
    page_num: int,
    total_pages: int,
    on_token: Callable[[int], None] | None = None,
    on_retry: Callable[[int, str], None] | None = None,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    prompt = f"{PAGE_PROMPT}\n\nNote: This is PDF scan image {page_num} of {total_pages} (scan order may be shuffled; transcribe whatever is printed on THIS image)."
    callers = {
        "ollama": _call_ollama,
        "openai-compat": _call_openai_compat,
        "nvidia": _call_nvidia,
        "gemini": _call_gemini,
    }

    # Build ordered (backend, model) chain: primary -> other cloud providers -> local Ollama fallback
    chain: list[tuple[str, str]] = [(backend, model)]
    if backend == "gemini" and model == "gemini-2.5-pro":
        chain.append(("gemini", "gemini-2.5-flash"))
    elif backend == "nvidia" and model == "nvidia/nemotron-3.5-super-vl-120b-a12b":
        chain.append(("nvidia", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"))
        chain.append(("nvidia", "google/gemma-3-12b-it"))
    if allow_fallback and backend != "ollama":
        for cb in available_cloud_backends():
            if cb != backend:
                chain.append((cb, resolve_model(cb, "")))
                if cb == "gemini":
                    chain.append(("gemini", "gemini-2.5-flash"))
                elif cb == "nvidia":
                    chain.append(("nvidia", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"))
        chain.append(("ollama", resolve_model("ollama", "")))

    last_err: Exception | None = None
    for idx, (cur_backend, cur_model) in enumerate(chain):
        call_fn = callers[cur_backend]
        max_tries = 2 if idx < len(chain) - 1 else 3
        for attempt in range(max_tries):
            num_predict = 4096 if attempt == 0 else 6144
            try:
                if cur_backend == "ollama" and on_token is not None:
                    return _call_ollama(b64_img, cur_model, prompt, num_predict, on_token=on_token)
                return call_fn(b64_img, cur_model, prompt, num_predict)
            except Exception as exc:
                last_err = exc
                is_rate_or_quota = isinstance(exc, urllib.error.HTTPError) and exc.code in (402, 403, 404, 429, 503)
                if is_rate_or_quota and idx < len(chain) - 1:
                    if on_retry is not None:
                        on_retry(attempt + 2, f"{cur_backend}/{cur_model} hit {exc.code}; switching provider")
                    break
                if attempt < max_tries - 1:
                    wait_sec = 2.0 * (attempt + 1)
                    if isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 503):
                        ra = exc.headers.get("Retry-After") if exc.headers else None
                        try:
                            wait_sec = min(60.0, float(ra)) if ra else 15.0 * (attempt + 1)
                        except ValueError:
                            wait_sec = 15.0 * (attempt + 1)
                    if on_retry is not None:
                        on_retry(attempt + 2, str(exc))
                    time.sleep(wait_sec)
    raise RuntimeError(f"Vision call failed after exhausting providers: {last_err}")


def _parse_section_or_q_marks(expr: str) -> float:
    txt = str(expr or "").strip()
    if not txt:
        return 0.0
    m_prod = re.search(r"(\d+(?:\.\d+)?)\s*[Qq]?\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*(?:=\s*(\d+(?:\.\d+)?))?", txt)
    if m_prod:
        if m_prod.group(3):
            return float(m_prod.group(3))
        return float(m_prod.group(1)) * float(m_prod.group(2))
    m_num = re.search(r"(\d+(?:\.\d+)?)", txt)
    return float(m_num.group(1)) if m_num else 0.0


def _parse_exam_month(doc: dict[str, Any]) -> int | None:
    sources = [str(doc.get("exam_title") or ""), *(str(n) for n in (doc.get("handwritten_notes") or []))]
    for src in sources:
        m = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](?:\d{2,4})\b", src)
        if m:
            mo = int(m.group(2))
            if 1 <= mo <= 12:
                return mo
    return None


def audit_paper_integrity(doc: dict[str, Any]) -> dict[str, Any]:
    """Forensically separate genuine header/typo fixes from cropping, missing pages, or question tampering."""
    warnings: list[str] = []
    header_errata: list[str] = []
    tampering_hits = 0
    unclear_count = 0

    for corr in doc.get("corrections") or []:
        if not isinstance(corr, dict):
            continue
        loc = str(corr.get("location") or "header").lower()
        kind = str(corr.get("kind") or "").lower()
        intent = str(corr.get("likely_intent") or "").lower()
        printed = str(corr.get("printed_text") or "").strip()
        fixed = str(corr.get("corrected_text") or "").strip()

        if intent == "possible_tampering" or (loc == "question" and kind in ("obscured", "cropped")):
            tampering_hits += 1
            warnings.append(
                f"Possible tampering or obscured {loc}: '{printed[:60]}' ({kind})."
            )
        elif kind == "cropped" or intent == "damaged_scan":
            warnings.append(
                f"Damaged or cropped scan area in {loc}: '{printed[:60]}'."
            )
        elif intent == "genuine_correction" or loc in ("header", "marks"):
            if printed and fixed:
                header_errata.append(f"'{printed}' corrected to '{fixed}' in scan ({loc})")
            elif printed:
                header_errata.append(f"'{printed}' struck out in scan ({loc})")

    declared_max = 0.0
    if doc.get("max_marks"):
        m_mm = re.search(r"(\d+(?:\.\d+)?)", str(doc["max_marks"]))
        if m_mm:
            declared_max = float(m_mm.group(1))

    accounted = 0.0
    prev_qnum: int | None = None
    missing_nums: list[int] = []
    for sec in doc.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_marks = _parse_section_or_q_marks(str(sec.get("instructions") or ""))
        q_sum = 0.0
        for q in sec.get("questions") or []:
            if not isinstance(q, dict):
                continue
            qtxt = str(q.get("text") or "")
            if "[unclear]" in qtxt.lower():
                unclear_count += qtxt.lower().count("[unclear]")
            m_q = re.match(r"^Q?\s*(\d+)\b", str(q.get("num") or "").strip(), re.I)
            if m_q:
                num = int(m_q.group(1))
                if prev_qnum is not None and num > prev_qnum + 1 and (num - prev_qnum) <= 5:
                    missing_nums.extend(range(prev_qnum + 1, num))
                prev_qnum = num
            qm = _parse_section_or_q_marks(str(q.get("marks") or ""))
            if qm == 0.0:
                qm = sum(_parse_section_or_q_marks(str(sq.get("marks") or "")) for sq in (q.get("subquestions") or []) if isinstance(sq, dict))
            q_sum += qm
        accounted += sec_marks if sec_marks > 0 else q_sum

    if declared_max > 0 and 0 < accounted < declared_max - 2:
        warnings.append(
            f"Incomplete marks coverage: visible sections total {int(accounted)} of {int(declared_max)} marks (a section or page may be missing or cropped)."
        )
    if missing_nums:
        warnings.append(
            f"Non-contiguous question sequence: skipped Q{', Q'.join(str(n) for n in missing_nums[:6])}."
        )
    if unclear_count >= 2:
        warnings.append(f"{unclear_count} illegible [unclear] segments detected in question text.")

    month = _parse_exam_month(doc)
    ay_lower = str(doc.get("academic_year") or "").lower()
    if month is not None and ay_lower:
        if month >= 11 and "even semester" in ay_lower:
            header_errata.append(f"Date suggests Odd Semester (month {month:02d}), whereas printed template reads '{doc.get('academic_year')}'.")
        elif 4 <= month <= 6 and "odd semester" in ay_lower:
            header_errata.append(f"Date suggests Even Semester (month {month:02d}), whereas printed template reads '{doc.get('academic_year')}'.")

    order_info = doc.get("page_order_repaired") or {}
    if order_info.get("reordered") and order_info.get("scan_order"):
        seq = " → ".join(str(x) for x in order_info["scan_order"])
        header_errata.append(f"Out-of-order scan pages automatically repaired (original PDF order [{seq}] sorted into reading order).")

    if tampering_hits > 0 or (missing_nums and unclear_count >= 2):
        verdict = "suspicious_tampering"
        score = max(15, 70 - tampering_hits * 25 - len(missing_nums) * 10)
    elif (declared_max > 0 and 0 < accounted < declared_max - 2) or missing_nums or warnings:
        verdict = "incomplete"
        score = max(40, 85 - len(warnings) * 15)
    elif header_errata:
        verdict = "minor_errata"
        score = 94
    else:
        verdict = "clean"
        score = 100

    return {
        "verdict": verdict,
        "score": score,
        "accounted_marks": int(accounted) if accounted.is_integer() else accounted,
        "declared_max_marks": int(declared_max) if declared_max.is_integer() else declared_max,
        "header_errata": header_errata,
        "warnings": warnings,
    }


def normalize_doc_fields(doc: dict[str, Any]) -> dict[str, Any]:
    """Clean redundant VLM label prefixes and duplicate section instructions for 1:1 exam layout."""
    if doc.get("exam_title"):
        et = str(doc["exam_title"]).strip()
        et = re.sub(r"(Semester\b[^,]*,\s*(\d{4}))\s+Semester,?\s*\2\b", r"\1", et, flags=re.I)
        doc["exam_title"] = re.sub(r"\s{2,}", " ", et).strip()

    if doc.get("school_department"):
        sd = re.sub(r"\bDepartment\s*Name\s*:\s*", "", str(doc["school_department"]), flags=re.I).strip()
        doc["school_department"] = sd

    if doc.get("program"):
        doc["program"] = re.sub(r"^Programme\s*Name\s*:\s*", "", str(doc["program"]), flags=re.I).strip()

    if doc.get("course_code"):
        cc = re.sub(r"^Course\s*Code(?:\s*with\s*Title)?\s*:\s*", "", str(doc["course_code"]), flags=re.I).strip()
        if not doc.get("course_title") and "," in cc:
            left, right = cc.split(",", 1)
            doc["course_code"] = left.rstrip("-: ").strip()
            doc["course_title"] = right.strip()
        else:
            doc["course_code"] = cc.rstrip("-: ").strip()
    for corr in doc.get("corrections") or []:
        if not isinstance(corr, dict) or corr.get("location") != "header" or corr.get("likely_intent") != "genuine_correction":
            continue
        p_txt = str(corr.get("printed_text") or "").strip()
        c_txt = str(corr.get("corrected_text") or "").strip()
        if p_txt and c_txt and doc.get("course_code") and p_txt.lower() in str(doc["course_code"]).lower():
            if re.match(r"^[A-Z]{2,5}[\s\-]?\d{2,4}[A-Z]?$", c_txt, re.I):
                doc["course_code"] = c_txt
    if not doc.get("course_code"):
        for corr in doc.get("corrections") or []:
            if isinstance(corr, dict) and corr.get("location") == "header" and corr.get("corrected_text"):
                cand = str(corr["corrected_text"]).strip()
                if re.match(r"^[A-Z]{2,5}[\s\-]?\d{2,4}[A-Z]?$", cand, re.I):
                    doc["course_code"] = cand
                    break

    sec_insts = {
        re.sub(r"[\s.:]+$", "", str(sec.get("instructions") or "").strip()).lower()
        for sec in (doc.get("sections") or [])
        if isinstance(sec, dict) and sec.get("instructions")
    }
    clean_gen: list[str] = []
    num_secs = len(doc.get("sections") or [])
    for inst in doc.get("general_instructions") or []:
        s = str(inst).strip()
        norm = re.sub(r"[\s.:]+$", "", s).lower()
        # Drop leaked per-section Sanskrit/Hindi/English "Attempt N questions" directives when sections exist
        if num_secs >= 2 and re.match(r"^(?:निम्नलिखितेषु|निम्नलिखित|attempt\s+any)\b", s, flags=re.I):
            continue
        if s and norm not in sec_insts:
            clean_gen.append(s)
    doc["general_instructions"] = clean_gen
    doc["integrity"] = audit_paper_integrity(doc)
    return doc


def _section_order_rank(heading: str) -> int | None:
    txt = str(heading or "").strip().upper()
    if not txt:
        return None
    romans = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
    m = re.search(r"\b(?:SECTION|PART|UNIT|GROUP)\s*[:\-]?\s*([A-F]|IV|VI|I{1,3}|V|\d)\b", txt)
    if not m:
        return None
    tok = m.group(1)
    if tok in romans:
        return romans[tok]
    if tok.isdigit():
        return int(tok)
    if "A" <= tok <= "F":
        return ord(tok) - ord("A") + 1
    return None


def _page_structural_signals(p: dict[str, Any], total_pages: int) -> dict[str, Any]:
    is_cover = bool(p.get("is_cover_header_page")) or bool(
        p.get("has_university_crest")
        or p.get("time_allowed")
        or p.get("max_marks")
        or (p.get("university") and p.get("exam_title"))
    )
    printed_raw = p.get("printed_page_number")
    printed: int | None = None
    if isinstance(printed_raw, int) and 1 <= printed_raw <= total_pages + 2:
        printed = printed_raw
    elif isinstance(printed_raw, str) and printed_raw.strip().isdigit():
        val = int(printed_raw.strip())
        if 1 <= val <= total_pages + 2:
            printed = val

    sec_rank: int | None = None
    first_q: int | None = None
    for sec in p.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        if sec_rank is None and sec.get("heading"):
            sec_rank = _section_order_rank(str(sec["heading"]))
        if first_q is None:
            for q in sec.get("questions") or []:
                if not isinstance(q, dict):
                    continue
                m_q = re.match(r"^(?:Q\.?\s*|#)?(\d+)\b", str(q.get("num") or "").strip(), re.I)
                if m_q:
                    first_q = int(m_q.group(1))
                    break
    return {"is_cover": is_cover, "printed": printed, "sec_rank": sec_rank, "first_q": first_q}


def sort_pages_by_logical_order(pages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Detect and repair scrambled multi-page PDF scan order without changing layout."""
    if len(pages) <= 1:
        return pages, {"reordered": False}

    sig_rows = [(idx, p, _page_structural_signals(p, len(pages))) for idx, p in enumerate(pages)]
    valid_printed = [s["printed"] for _, _, s in sig_rows if s["printed"] is not None]
    non_cover_qs = [s["first_q"] for _, _, s in sig_rows if s["first_q"] is not None]
    q_resets = len(non_cover_qs) >= 2 and len(set(non_cover_qs)) < len(non_cover_qs)

    def _key(item: tuple[int, dict[str, Any], dict[str, Any]]) -> tuple[int, int, int, int]:
        idx, _p, s = item
        cover_rank = 0 if s["is_cover"] else 1
        # If >=2 pages carry distinct printed page numbers consistent with cover, trust printed numbers
        if len(valid_printed) >= 2 and len(set(valid_printed)) == len(valid_printed):
            pr = s["printed"] if s["printed"] is not None else (1 if s["is_cover"] else 999)
            return (cover_rank if s["printed"] is None else 0, pr, s["sec_rank"] or 999, idx)
        if q_resets:
            return (
                cover_rank,
                s["sec_rank"] if s["sec_rank"] is not None else 999,
                s["first_q"] if s["first_q"] is not None else 999,
                idx,
            )
        # Continuous question numbering across pages (Section B/C may start mid-page or omit heading on contd.)
        q_ord = s["first_q"] if s["first_q"] is not None else (s["sec_rank"] * 100 if s["sec_rank"] is not None else 9999)
        return (cover_rank, q_ord, s["sec_rank"] if s["sec_rank"] is not None else 999, idx)

    ordered = sorted(sig_rows, key=_key)
    scan_order = [idx + 1 for idx, _, _ in ordered]
    reordered = scan_order != list(range(1, len(pages) + 1))
    return [p for _, p, _ in ordered], {"reordered": reordered, "scan_order": scan_order}


def detect_diagram_candidates(img_bytes: bytes, avoid_crest: bool = False) -> list[list[int]]:
    """Locate true diagram/graph/illustration boxes using 2D connected components and vertical continuity."""
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            gray = im.convert("L")
            w0, h0 = gray.size
            sw = 360
            sh = max(60, int(sw * h0 / max(1, w0)))
            small = gray.resize((sw, sh), Image.Resampling.BILINEAR)
    except Exception:
        return []

    bin_im = small.point(lambda p: 0 if p < 210 else 255)
    px = list(bin_im.get_flattened_data() if hasattr(bin_im, "get_flattened_data") else bin_im.getdata())
    # Strip horizontal paper rules spanning >52% width
    for y in range(sh):
        off = y * sw
        if sum(1 for x in range(sw) if px[off + x] == 0) > sw * 0.52:
            for x in range(sw):
                px[off + x] = 255
    mx, my = max(3, int(sw * 0.02)), max(3, int(sh * 0.02))
    for y in range(sh):
        for x in range(sw):
            if x < mx or x >= sw - mx or y < my or y >= sh - my:
                px[y * sw + x] = 255

    clean_im = Image.new("L", (sw, sh))
    clean_im.putdata(px)
    dil = clean_im.filter(ImageFilter.MinFilter(7))
    dpx = list(dil.get_flattened_data() if hasattr(dil, "get_flattened_data") else dil.getdata())

    vis = bytearray(sw * sh)
    cands: list[tuple[int, float, list[int]]] = []
    for sy in range(sh):
        for sx in range(sw):
            s0 = sy * sw + sx
            if dpx[s0] != 0 or vis[s0]:
                continue
            q = [(sx, sy)]
            vis[s0] = 1
            minx = maxx = sx
            miny = maxy = sy
            ink = 0
            qi = 0
            while qi < len(q):
                cx, cy = q[qi]
                qi += 1
                if px[cy * sw + cx] == 0:
                    ink += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < sw and 0 <= ny < sh:
                        ni = ny * sw + nx
                        if dpx[ni] == 0 and not vis[ni]:
                            vis[ni] = 1
                            q.append((nx, ny))

            bw, bh = (maxx - minx + 1) / sw, (maxy - miny + 1) / sh
            if bh < 0.055 or bw < 0.06 or ink < 35:
                continue

            # Measure longest vertical inked run on un-dilated pixels (diagrams lack per-line white gutters)
            max_run = cur_run = 0
            for y in range(miny, maxy + 1):
                if sum(1 for x in range(minx, maxx + 1) if px[y * sw + x] == 0) >= 2:
                    cur_run += 1
                    if cur_run > max_run:
                        max_run = cur_run
                else:
                    cur_run = 0
            max_run_norm = int(max_run * 1000 / sh)
            ymin, xmin, ymax, xmax = int(miny * 1000 / sh), int(minx * 1000 / sw), int(maxy * 1000 / sh), int(maxx * 1000 / sw)
            xc = (xmin + xmax) / 2
            if avoid_crest and ymax < 200 and 350 < xc < 650:
                continue
            if max_run_norm >= 38:
                cands.append((max_run_norm, bh * bw, [ymin, xmin, ymax, xmax]))

    cands.sort(key=lambda item: (-item[0], -item[1]))
    return [b for _, _, b in cands]


def detect_fallback_figure_box(img_bytes: bytes, avoid_crest: bool = False) -> list[int] | None:
    boxes = detect_diagram_candidates(img_bytes, avoid_crest=avoid_crest)
    return boxes[0] if boxes else None


def crop_figure_from_scan(img_bytes: bytes, bbox_1000: list[Any], out_path: Path) -> bool:
    if not isinstance(bbox_1000, (list, tuple)) or len(bbox_1000) != 4:
        return False
    try:
        vals = [int(float(v)) for v in bbox_1000]
    except (TypeError, ValueError):
        return False
    ymin, xmin, ymax, xmax = [max(0, min(1000, v)) for v in vals]
    if ymax <= ymin + 25 or xmax <= xmin + 25:
        return False
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            im = im.convert("RGB")
            w, h = im.size
            x0 = max(0, int((xmin - 12) * w / 1000))
            y0 = max(0, int((ymin - 6) * h / 1000))
            x1 = min(w, int((xmax + 12) * w / 1000))
            y1 = min(h, int((ymax + 6) * h / 1000))
            if (x1 - x0) < 40 or (y1 - y0) < 40:
                return False
            crop = im.crop((x0, y0, x1, y1))
            g = crop.convert("L").resize((40, 40), Image.Resampling.BILINEAR)
            g_px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
            if sum(1 for p in g_px if p < 200) < 8:
                return False
            out_path.parent.mkdir(parents=True, exist_ok=True)
            crop.save(out_path, format="PNG")
            return True
    except Exception:
        return False


def extract_and_attach_figures(page_docs: list[dict[str, Any]], page_imgs: list[bytes], fid: str) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    for scan_idx, (doc, img_bytes) in enumerate(zip(page_docs, page_imgs), 1):
        figs_raw = [f for f in (doc.get("figures") or []) if isinstance(f, dict)]
        has_diag = bool(doc.get("has_diagrams")) or bool(doc.get("diagram_notes")) or bool(figs_raw)
        for section in doc.get("sections", []):
            for q in section.get("questions", []):
                for region in q.get("source_regions") or []:
                    if region.get("kind") in ("table", "equation"):
                        figs_raw.append(dict(region, question_num=q.get("num"),
                                             caption="Original " + region["kind"]))
        if not has_diag and not figs_raw:
            doc["_cropped_figures"] = []
            continue

        avoid_crest = bool(doc.get("is_cover_header_page") or doc.get("has_university_crest"))
        det_boxes = detect_diagram_candidates(img_bytes, avoid_crest=avoid_crest) if has_diag else []

        if not figs_raw and det_boxes:
            note = str((doc.get("diagram_notes") or ["Diagram from original scan"])[0])
            m_q = re.match(r"^(Q?\d+(?:\([a-z0-9]+\))?)[:\.\s]", note, re.I)
            figs_raw = [{"question_num": m_q.group(1) if m_q else None, "caption": note, "bbox_1000": candidate} for candidate in det_boxes]

        cropped_list: list[dict[str, Any]] = []
        used_det: set[int] = set()
        for f_idx, fg in enumerate(figs_raw, 1):
            box: list[int] | None = None
            vlm_box = fg.get("bbox_1000")
            # Match both axes. A detector may cover only a fragment of a labelled plot.
            try:
                y0, x0, y1, x1 = [int(float(v)) for v in vlm_box]
                if 0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000:
                    box = [y0, x0, y1, x1]
            except (TypeError, ValueError, OverflowError):
                pass
            # Some models transpose coordinates. Reject narrow text strips.
            if box and (y1-y0) > 2.5 * (x1-x0):
                box = None
                doc.setdefault("_crop_warnings", []).append("check coordinates against scan")
            for idx, (a, b, c, d) in enumerate(det_boxes):
                if fg.get("kind") or idx in used_det:
                    continue
                if box and not (y0 <= (a+c)/2 <= y1 and x0 <= (b+d)/2 <= x1):
                    continue
                used_det.add(idx)
                if not box:
                    box = [a, b, c, d]
                break
            if not box:
                continue
            fname = f"{fid}_p{scan_idx}_f{f_idx}.png"
            out_path = FIGURES_DIR / fname
            if not crop_figure_from_scan(img_bytes, box, out_path):
                continue
            cropped_list.append({
                "path": f"data/{OCR_DIR.name}/figures/{fname}",
                "pdf_page": scan_idx,
                "bbox_1000": box,
                "caption": str(fg.get("caption") or "Figure from original question paper scan").strip(),
                "question_num": str(fg.get("question_num") or "").strip() or None,
                "top_pct": int(float(box[0])),
            })
        doc["_cropped_figures"] = cropped_list


def _norm_qkey(num: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", str(num or "").lower().lstrip("q"))


def merge_pages(pages: list[dict[str, Any]]) -> dict[str, Any]:
    for number, page in enumerate(pages, 1):
        page["_pdf_page"] = number
    pages, order_info = sort_pages_by_logical_order(pages)
    merged: dict[str, Any] = {
        "has_university_crest": any(bool(p.get("has_university_crest")) for p in pages),
        "page_order_repaired": order_info if order_info.get("reordered") else None,
        "university": None,
        "exam_title": None,
        "academic_year": None,
        "school_department": None,
        "program": None,
        "course_code": None,
        "course_title": None,
        "time_allowed": None,
        "max_marks": None,
        "general_instructions": [],
        "sections": [],
        "corrections": [],
        "has_diagrams": any(bool(p.get("has_diagrams")) for p in pages),
        "diagram_notes": [],
        "unplaced_figures": [],
        "handwritten_notes": [],
        "page_count": len(pages),
    }
    header_keys = [
        "university", "exam_title", "academic_year", "exam_year", "semester", "school_department",
        "program", "course_code", "course_title", "time_allowed", "max_marks",
    ]
    prev_last_q: dict[str, Any] | None = None
    all_questions: list[dict[str, Any]] = []

    for pg_idx, p in enumerate(pages):
        for k in header_keys:
            if not merged.get(k) and p.get(k):
                val = str(p[k]).strip()
                if k == "course_code":
                    val = val.rstrip("-: ").strip()
                elif k == "time_allowed":
                    val = re.sub(r"^time\s*allowed\s*[:\-]?\s*", "", val, flags=re.I).strip()
                elif k == "max_marks":
                    val = re.sub(r"^(?:maximum|max\.?)\s*marks\s*[:\-]?\s*", "", val, flags=re.I).strip()
                merged[k] = val
        seen_inst = {x.rstrip(".").lower() for x in merged["general_instructions"]}
        for inst in p.get("general_instructions") or []:
            s = str(inst).strip()
            if s and s.rstrip(".").lower() not in seen_inst:
                merged["general_instructions"].append(s)
                seen_inst.add(s.rstrip(".").lower())
        for note in p.get("diagram_notes") or []:
            s = str(note).strip()
            if s and s not in merged["diagram_notes"]:
                merged["diagram_notes"].append(s)
        for hw in p.get("handwritten_notes") or []:
            s = str(hw).strip()
            if s and s not in merged["handwritten_notes"]:
                merged["handwritten_notes"].append(s)
        for corr in p.get("corrections") or []:
            if isinstance(corr, dict) and corr not in merged["corrections"]:
                merged["corrections"].append(corr)

        page_questions: list[dict[str, Any]] = []
        for sec in p.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            heading = (sec.get("heading") or "").strip() or None
            qs_in_sec = [q for q in (sec.get("questions") or []) if isinstance(q, dict)]
            # Fix VLMs emitting numbered questions (e.g., heading="5.") as fake section headings
            m_qhead = re.match(r"^(Q?\.?\s*\d+\.?)(?:\s+(.*))?$", heading or "", re.I)
            if m_qhead and merged["sections"] and _section_order_rank(heading or "") is None:
                q_obj = {
                    "num": m_qhead.group(1).strip(),
                    "text": (m_qhead.group(2) or (sec.get("instructions") or "")).strip(),
                    "marks": None,
                    "table_markdown": None,
                    "subquestions": qs_in_sec,
                }
                if len(qs_in_sec) == 1 and str(qs_in_sec[0].get("num") or "").strip().rstrip(".") == q_obj["num"].rstrip("."):
                    merged["sections"][-1]["questions"].append(qs_in_sec[0])
                    page_questions.append(qs_in_sec[0])
                else:
                    # Normalize subquestions labels if nested questions acted as subquestions
                    sub_norm = []
                    for sq in qs_in_sec:
                        sub_norm.append({
                            "label": sq.get("label") or sq.get("num") or "",
                            "text": sq.get("text") or "",
                            "marks": sq.get("marks"),
                        })
                    q_obj["subquestions"] = sub_norm
                    merged["sections"][-1]["questions"].append(q_obj)
                    page_questions.append(q_obj)
                continue

            prev_heading = (merged["sections"][-1].get("heading") or "").strip() if merged["sections"] else ""
            same_sec = heading and prev_heading and re.sub(r"\s*\(contd\.?\)\s*$", "", heading, flags=re.I).lower() == prev_heading.lower()
            if (heading is None or same_sec) and merged["sections"] and not sec.get("subheading") and not sec.get("instructions"):
                merged["sections"][-1]["questions"].extend(qs_in_sec)
                page_questions.extend(qs_in_sec)
            else:
                merged["sections"].append({
                    "heading": heading,
                    "subheading": sec.get("subheading"),
                    "instructions": sec.get("instructions"),
                    "questions": qs_in_sec,
                })
                page_questions.extend(qs_in_sec)

        for question in page_questions:
            question["pdf_page"] = p["_pdf_page"]
            question["printed_page"] = p.get("printed_page_number")
        all_questions.extend(page_questions)
        for fg in p.get("_cropped_figures") or []:
            fig_entry = {k: fg[k] for k in ("path", "caption", "pdf_page", "bbox_1000") if k in fg}
            target_q: dict[str, Any] | None = None
            qkey = _norm_qkey(fg.get("question_num"))
            if qkey:
                matches = [q for q in page_questions if _norm_qkey(q.get("num")) == qkey]
                if len(matches) > 1:
                    merged["unplaced_figures"].append(fig_entry)
                    continue
                target_q = matches[0] if matches else next((q for q in reversed(all_questions) if _norm_qkey(q.get("num")) == qkey), None)
            if target_q is None and pg_idx > 0 and fg.get("top_pct", 999) < 380 and prev_last_q is not None:
                target_q = prev_last_q
            if target_q is None and len(page_questions) == 1 and not qkey:
                target_q = page_questions[0]
            if target_q is not None:
                target_q.setdefault("figures", []).append(fig_entry)
            else:
                merged["unplaced_figures"].append(fig_entry)

        if page_questions:
            prev_last_q = page_questions[-1]

    for p in pages:
        p.pop("_cropped_figures", None)
    return normalize_doc_fields(merged)


def flatten_plain_text(doc: dict[str, Any]) -> str:
    parts: list[str] = []
    for k in [
        "university", "exam_title", "academic_year", "school_department",
        "program", "course_code", "course_title", "time_allowed", "max_marks",
    ]:
        if doc.get(k):
            parts.append(str(doc[k]))
    parts.extend(str(x) for x in (doc.get("general_instructions") or []))
    for sec in doc.get("sections") or []:
        for key in ("heading", "subheading", "instructions"):
            if sec.get(key):
                parts.append(str(sec[key]))
        for q in sec.get("questions") or []:
            if not isinstance(q, dict):
                continue
            stem = clean_question_stem(str(q.get("text") or ""), q.get("subquestions") or [])
            parts.append(f"{q.get('num', '')} {stem}".strip())
            if q.get("table_markdown"):
                parts.append(str(q["table_markdown"]))
            for sq in q.get("subquestions") or []:
                if isinstance(sq, dict):
                    parts.append(f"{sq.get('label', '')} {sq.get('text', '')}".strip())
    return "\n".join(p for p in parts if p)


def format_rich_text(text: str) -> str:
    s = html.escape(text)
    def _clean_math(m: re.Match[str]) -> str:
        expr = m.group(1)
        expr = re.sub(r"\\frac\{([^}]+)\}\{([^}]+)\}", r"(\1)/(\2)", expr)
        for pat, rep in _LATEX_MAP.items():
            expr = re.sub(pat + r"(?![a-zA-Z])", rep, expr)
        expr = re.sub(r"_\{([^}]+)\}", r"<sub>\1</sub>", expr)
        expr = re.sub(r"_([A-Za-z0-9]+)", r"<sub>\1</sub>", expr)
        expr = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", expr)
        expr = re.sub(r"\^([A-Za-z0-9])", r"<sup>\1</sup>", expr)
        return f'<span class="math-inline">{expr}</span>'
    s = re.sub(r"\$\$(.+?)\$\$", _clean_math, s)
    s = re.sub(r"\$(.+?)\$", _clean_math, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def clean_question_stem(text: str, subquestions: list[dict[str, Any]]) -> str:
    if not subquestions or not text:
        return text
    first_label = str(subquestions[0].get("label") or "").strip()
    if not first_label:
        return text
    idx = text.find(first_label)
    if idx == 0 and all(str(s.get("text") or "").strip() in text for s in subquestions):
        return ""
    if idx > 15 and len(subquestions) >= 2 and str(subquestions[1].get("label") or "").strip() in text[idx:]:
        return text[:idx].rstrip(" :-")
    return text


def render_markdown_table(md: str) -> str:
    lines = [ln.strip() for ln in md.strip().splitlines() if ln.strip()]
    rows = [
        [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", ln.removeprefix("|").removesuffix("|"))]
        for ln in lines
        if "|" in ln and not (re.match(r"^[\|\s:\-]+$", ln) and "-" in ln)
    ]
    if not rows:
        return f"<pre class='ocr-pre'>{html.escape(md)}</pre>"
    max_cols = max(len(r) for r in rows)
    def _is_index_col(ci: int) -> bool:
        vals = [r[ci].strip() for r in rows if ci < len(r) and r[ci].strip()]
        return bool(vals) and all(re.match(r"^(?:\d{1,2}|[A-Za-z])[.)]?$", v) for v in vals)
    index_cols = [_is_index_col(ci) for ci in range(max_cols)]
    has_content_col = any(not idx for idx in index_cols)
    narrow_cols = [has_content_col and idx for idx in index_cols]
    first_is_numeric = bool(rows[0] and re.match(r"^\d+$", rows[0][0].strip()))
    out = ["<table class='q-table'>"]
    if any(narrow_cols):
        out.append("<colgroup>" + "".join('<col class="col-narrow">' if n else "<col>" for n in narrow_cols) + "</colgroup>")
    for r_idx, r in enumerate(rows):
        tag = "th" if (r_idx == 0 and not first_is_numeric) else "td"
        out.append("<tr>")
        for c_idx, cell in enumerate(r):
            colspan = (max_cols - len(r) + 1) if (c_idx == len(r) - 1 and len(r) < max_cols) else 1
            cs_attr = f' colspan="{colspan}"' if colspan > 1 else ""
            out.append(f"<{tag}{cs_attr}>{format_rich_text(cell)}</{tag}>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def crest_data_uri() -> str:
    if CREST_PATH.exists():
        return f"data:image/png;base64,{base64.b64encode(CREST_PATH.read_bytes()).decode('ascii')}"
    return ""


def render_paper_html(doc: dict[str, Any], rel_path: str, crest_uri: str) -> str:
    doc = normalize_doc_fields(dict(doc))
    esc = html.escape
    uni = esc(doc.get("university") or "DOON UNIVERSITY, DEHRADUN")
    exam = esc(doc.get("exam_title") or "")
    ay = esc(doc.get("academic_year") or "")
    dept = esc(doc.get("school_department") or "")
    prog = esc(doc.get("program") or "")
    code = esc((doc.get("course_code") or "").rstrip("-: "))
    ctitle = esc(doc.get("course_title") or "")
    course_line = " — ".join(p for p in [code, ctitle] if p)
    time_allowed = esc(doc.get("time_allowed") or "")
    max_marks = esc(doc.get("max_marks") or "")
    crest_html = f'<img src="{crest_uri}" alt="Doon University Crest" class="du-crest">' if crest_uri else ""

    inst_html = ""
    if doc.get("general_instructions"):
        items = "".join(f"<li>{esc(str(x))}</li>" for x in doc["general_instructions"])
        inst_html = f'<div class="gen-inst"><strong>Note / Instructions:</strong><ul>{items}</ul></div>'

    sec_blocks: list[str] = []
    for sec in doc.get("sections") or []:
        parts = ['<section class="exam-section">']
        if sec.get("heading"):
            parts.append(f'<h2 class="sec-head">{format_rich_text(str(sec["heading"]))}</h2>')
        if sec.get("subheading"):
            parts.append(f'<div class="sec-sub">{format_rich_text(str(sec["subheading"]))}</div>')
        if sec.get("instructions"):
            parts.append(f'<div class="sec-inst">{format_rich_text(str(sec["instructions"]))}</div>')
        for q in sec.get("questions") or []:
            if not isinstance(q, dict):
                continue
            qnum_raw = str(q.get("num") or "").strip()
            if qnum_raw.upper() == "OR":
                parts.append('<div class="or-sep">OR</div>')
                continue
            qnum = esc(qnum_raw)
            subqs = [sq for sq in (q.get("subquestions") or []) if isinstance(sq, dict)]
            raw_txt = clean_question_stem(str(q.get("text") or ""), subqs)
            qmarks = esc(str(q.get("marks") or ""))
            marks_span = f'<span class="q-marks">{qmarks}</span>' if qmarks else ""
            or_parts = re.split(r"\s+\bOR\b\s+(?=(?:Q?\d+[\.\):]|$))", raw_txt, maxsplit=1)
            if len(or_parts) == 2:
                parts.append(f'<div class="q-row"><div class="q-main"><span class="q-num">{qnum}</span> <span class="q-text">{format_rich_text(or_parts[0])}</span></div>{marks_span}</div>')
                parts.append('<div class="or-sep">OR</div>')
                parts.append(f'<div class="q-row"><div class="q-main"><span class="q-text">{format_rich_text(or_parts[1])}</span></div>{marks_span}</div>')
            else:
                parts.append(f'<div class="q-row"><div class="q-main"><span class="q-num">{qnum}</span> <span class="q-text">{format_rich_text(raw_txt)}</span></div>{marks_span}</div>')
            sq_html = ""
            if subqs:
                sq_items = []
                for sq in subqs:
                    slbl = esc(str(sq.get("label") or ""))
                    stxt = format_rich_text(str(sq.get("text") or ""))
                    smrk = f'<span class="q-marks">{esc(str(sq["marks"]))}</span>' if sq.get("marks") else ""
                    sq_items.append(f'<div class="sq-row"><div class="q-main"><span class="sq-label">{slbl}</span> <span class="q-text">{stxt}</span></div>{smrk}</div>')
                sq_html = f'<div class="sq-col">{"".join(sq_items)}</div>'
            tbl_html = render_markdown_table(str(q["table_markdown"])) if q.get("table_markdown") else ""
            if sq_html and tbl_html:
                parts.append(f'<div class="q-split">{sq_html}<div class="tbl-col">{tbl_html}</div></div>')
            else:
                parts.append(sq_html + (f'<div class="q-table-wrap">{tbl_html}</div>' if tbl_html else ""))
            for fg in q.get("figures") or []:
                fpath_rel = str(fg.get("path") or "")
                fpath = DATA_DIR / (fpath_rel[5:] if fpath_rel.startswith("data/") else fpath_rel)
                if fpath.exists():
                    b64f = base64.b64encode(fpath.read_bytes()).decode("ascii")
                    cap = esc(str(fg.get("caption") or ""))
                    parts.append(f'<figure class="q-figure"><img src="data:image/{"png" if b64f.startswith("iVBOR") else "jpeg"};base64,{b64f}" alt="{cap}">' + (f'<figcaption>{cap}</figcaption>' if cap else "") + '</figure>')
        parts.append("</section>")
        sec_blocks.append("".join(parts))

    diag_banner = ""
    for fg in doc.get("unplaced_figures") or []:
        fpath_rel = str(fg.get("path") or "")
        fpath = DATA_DIR / (fpath_rel[5:] if fpath_rel.startswith("data/") else fpath_rel)
        if fpath.exists():
            b64f = base64.b64encode(fpath.read_bytes()).decode("ascii")
            cap = esc(str(fg.get("caption") or ""))
            diag_banner += f'<figure class="q-figure"><img src="data:image/{"png" if b64f.startswith("iVBOR") else "jpeg"};base64,{b64f}" alt="{cap}">' + (f'<figcaption>{cap}</figcaption>' if cap else "") + '</figure>'
    if doc.get("has_diagrams") and doc.get("diagram_notes"):
        notes = "; ".join(esc(str(n)) for n in doc["diagram_notes"])
        diag_banner += f'<div class="scan-note"><strong>Diagram / Figure in Original Scan:</strong> {notes}</div>'
    if doc.get("verified") is False:
        diag_banner += '<div class="scan-note">Machine transcription. Check symbols, values and labels against the original PDF.</div>'
    for flag in doc.get("review_flags") or []:
        diag_banner += f'<div class="scan-note">PDF page {int(flag["pdf_page"])} — {esc(", ".join(flag["issues"]))}</div>'
    integrity = doc.get("integrity") or {}
    if integrity.get("warnings"):
        wtxt = "; ".join(esc(str(w)) for w in integrity["warnings"])
        diag_banner += f'<div class="scan-note"><strong>Scan Completeness / Integrity Alert:</strong> {wtxt}</div>'
    if integrity.get("header_errata"):
        etxt = "; ".join(esc(str(e)) for e in integrity["header_errata"])
        diag_banner += f'<div class="scan-note" style="background:#EFF6FF;border-color:#BFDBFE;color:#1E3A8A;"><strong>Scan Errata / Pen Correction:</strong> {etxt}</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{course_line or esc(Path(rel_path).stem)} — Doon University PYQ</title>
<style>
  @page {{ size: A4; margin: 16mm; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #EEF2F7; color: #111827; font-family: "Source Serif 4", Georgia, "Times New Roman", serif; line-height: 1.52; padding: 24px 16px; }}
  .sheet {{ max-width: 794px; margin: 0 auto; background: #FFFFFF; padding: 40px 48px; border-radius: 8px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.08); }}
  .paper-header {{ text-align: center; margin-bottom: 14px; }}
  .du-crest {{ width: 76px; height: auto; display: block; margin: 0 auto 8px; }}
  .uni-name {{ font-size: 16px; font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; margin: 0 0 3px; }}
  .meta-line {{ font-size: 14px; font-weight: 600; margin: 2px 0; color: #1F2937; }}
  .course-line {{ font-size: 14.5px; font-weight: 700; margin: 6px 0 0; color: #0F172A; }}
  .time-marks {{ display: flex; justify-content: space-between; align-items: baseline; border-top: 1.5px solid #111827; border-bottom: 1px solid #CBD5E1; padding: 7px 0; margin: 12px 0 18px; font-size: 13.5px; font-style: italic; font-weight: 600; }}
  .gen-inst {{ background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 10px 14px; font-size: 13px; margin-bottom: 18px; }}
  .gen-inst ul {{ margin: 4px 0 0 18px; padding: 0; }}
  .exam-section {{ margin-top: 20px; }}
  .sec-head {{ text-align: center; font-size: 14.5px; font-weight: 700; margin: 0 0 4px; letter-spacing: 0.02em; }}
  .sec-sub {{ text-align: center; font-size: 13.5px; font-weight: 700; margin-bottom: 8px; }}
  .sec-inst {{ text-align: center; font-size: 12.5px; font-style: italic; color: #374151; margin-bottom: 10px; }}
  .q-row, .sq-row {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 18px; margin: 7px 0; font-size: 14px; }}
  .sq-row {{ padding-left: 28px; font-size: 13.5px; }}
  .q-main {{ flex: 1; }}
  .q-num, .sq-label {{ font-weight: 700; }}
  .q-marks {{ font-weight: 600; white-space: nowrap; font-variant-numeric: tabular-nums; min-width: 38px; text-align: right; }}
  .q-table-wrap {{ margin: 8px 0 10px 24px; max-width: calc(100% - 24px); overflow-x: auto; }}
  .q-table {{ border-collapse: collapse; width: 100%; font-size: 13px; font-variant-numeric: tabular-nums; display: table; }}
  .q-table th, .q-table td {{ border: 1px solid #475569; padding: 4px 10px; text-align: left; vertical-align: top; }}
  .q-table th {{ background: #F1F5F9; font-weight: 700; }}
  .q-table .col-narrow {{ width: 1%; white-space: nowrap; }}
  .q-split {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin: 6px 0 10px; flex-wrap: wrap; }}
  .sq-col {{ flex: 1; min-width: 220px; }}
  .tbl-col {{ flex-shrink: 0; max-width: 100%; overflow-x: auto; }}
  .tbl-col .q-table {{ margin: 0; width: auto; max-width: 100%; }}
  .or-sep {{ text-align: center; font-weight: 700; font-size: 13px; margin: 6px 0; letter-spacing: 0.06em; }}
  .q-figure {{ margin: 10px 0 12px 24px; padding: 8px; border: 1px solid #CBD5E1; border-radius: 6px; background: #FFFFFF; text-align: center; max-width: 520px; }}
  .q-figure img {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
  .q-figure figcaption {{ margin-top: 6px; font-family: system-ui, sans-serif; font-size: 11.5px; color: #475569; }}
  .math-inline {{ font-style: italic; }}
  .ocr-pre {{ background: #F8FAFC; border: 1px solid #CBD5E1; padding: 8px 12px; font-family: monospace; font-size: 12px; overflow-x: auto; }}
  .scan-note {{ margin-top: 18px; padding: 10px 14px; background: #FFFBEB; border: 1px solid #FDE68A; border-radius: 6px; font-size: 12.5px; font-family: system-ui, sans-serif; color: #78350F; }}
  .provenance {{ margin-top: 28px; padding-top: 10px; border-top: 1px dashed #CBD5E1; font-family: system-ui, sans-serif; font-size: 11px; color: #64748B; display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }}
  @media print {{ body {{ background: #FFFFFF; padding: 0; }} .sheet {{ box-shadow: none; padding: 0; max-width: none; }} .provenance {{ display: none; }} }}
</style>
</head>
<body>
  <article class="sheet">
    <header class="paper-header">
      {crest_html}
      <h1 class="uni-name">{uni}</h1>
      {f'<div class="meta-line">{exam}</div>' if exam else ''}
      {f'<div class="meta-line">{ay}</div>' if ay else ''}
      {f'<div class="meta-line">{dept}</div>' if dept else ''}
      {f'<div class="meta-line">{prog}</div>' if prog else ''}
      {f'<div class="course-line">{course_line}</div>' if course_line else ''}
    </header>
    <div class="time-marks">
      <span>{f'Time Allowed: {time_allowed}' if time_allowed else ''}</span>
      <span>{f'Maximum Marks: {max_marks}' if max_marks else ''}</span>
    </div>
    {inst_html}
    {''.join(sec_blocks)}
    {diag_banner}
    <footer class="provenance">
      <span>Vision-OCR Reconstruction · Model: {esc(doc.get("model", DEFAULT_MODEL))}</span>
      <span>Source: {esc(rel_path)}</span>
    </footer>
  </article>
</body>
</html>
"""


def rebuild_index() -> int:
    OCR_DIR.mkdir(parents=True, exist_ok=True)
    records = json.loads(STATE_FILE.read_text(encoding="utf-8"))["papers"] if STATE_FILE.exists() else {}
    index: dict[str, Any] = {}
    for jf in sorted(PAPERS_DIR.glob("*.json")):
        try:
            doc = json.loads(jf.read_text(encoding="utf-8"))
            rel = doc.get("source_path")
            if not rel:
                continue
            record = records.get(rel, {})
            if record.get("status") == "failed":
                continue
            expected = record.get("sha256")
            if expected and (not (DATA_DIR / rel).is_file() or pdf_sha256_short(DATA_DIR / rel) != expected):
                continue
            index[rel] = {
                "id": doc.get("id", jf.stem),
                "html_path": f"data/{OCR_DIR.name}/html/{jf.stem}.html",
                "course_code": doc.get("course_code"),
                "course_title": doc.get("course_title"),
                "exam_title": doc.get("exam_title"),
                "time_allowed": doc.get("time_allowed"),
                "max_marks": doc.get("max_marks"),
                "page_count": doc.get("page_count", 1),
                "has_diagrams": bool(doc.get("has_diagrams")),
                "model": doc.get("model"),
                "plain_text": doc.get("plain_text", ""),
                "doc": {
                    k: doc.get(k)
                    for k in [
                        "university", "exam_title", "academic_year", "school_department",
                        "program", "course_code", "course_title", "time_allowed",
                        "max_marks", "general_instructions", "sections", "corrections",
                        "integrity", "verified", "review_flags", "has_diagrams", "diagram_notes", "unplaced_figures", "handwritten_notes",
                    ]
                },
            }
        except Exception as exc:
            print(f"Index skip {jf.name}: {exc}", file=sys.stderr)

    atomic_write_text(OCR_DIR / "ocr_index.json", json.dumps(index, ensure_ascii=False))
    atomic_write_text(OCR_DIR / "ocr_index.js", "window.OCR_INDEX = " + json.dumps(index, ensure_ascii=False) + ";\n")
    print(f"Rebuilt OCR index: {len(index)} papers -> {OCR_DIR / 'ocr_index.json'}", flush=True)
    return len(index)


def process_single_pdf(
    pdf_path: Path,
    backend: str,
    model: str,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    def emit(payload: dict[str, Any]) -> None:
        if progress_cb is not None:
            progress_cb(payload)

    pdf_path = pdf_path.resolve()
    rel = str(pdf_path.relative_to(DATA_DIR.resolve())).replace("\\", "/")
    fid = file_id(rel)
    emit({"stage": "extracting", "percent": 6, "page": 0, "total_pages": 0, "model": model, "message": "Rendering complete pages from PDF..."})
    page_imgs = extract_pdf_page_images(pdf_path)
    if not page_imgs:
        raise RuntimeError("No pages found in PDF")

    total = len(page_imgs)
    emit({"stage": "pages_ready", "percent": 14, "page": 0, "total_pages": total, "model": model, "message": f"Found {total} page{'s' if total != 1 else ''}. Preparing {model}..."})
    max_dim = CONFIG["ocr"]["max_image_dim"]
    page_docs: list[dict[str, Any]] = []
    for i, img_bytes in enumerate(page_imgs, 1):
        start_pct = 14 + int(((i - 1) / total) * 74)
        end_pct = 14 + int((i / total) * 74)
        emit({"stage": "transcribing", "percent": start_pct, "page": i, "total_pages": total, "tokens": 0, "model": model, "message": f"Transcribing page {i} of {total} with {model}..."})
        b64_img = resize_for_vlm(img_bytes, max_dim)

        def on_tok(tok_count: int, _i: int = i, _s: int = start_pct, _e: int = end_pct) -> None:
            frac = 1.0 - 1.0 / (1.0 + tok_count / 180.0)
            pct = min(_e - 1, _s + int((_e - _s) * frac))
            emit({"stage": "transcribing", "percent": pct, "page": _i, "total_pages": total, "tokens": tok_count, "model": model, "message": f"Transcribing page {_i} of {total} ({tok_count} tokens)..."})

        def on_ret(next_attempt: int, _err: str, _i: int = i, _s: int = start_pct) -> None:
            emit({"stage": "retrying", "percent": _s, "page": _i, "total_pages": total, "model": model, "message": f"Page {_i} of {total} retry {next_attempt}: {_err[:140]}"})

        cache_key = hashlib.sha256(f"{backend}:{model}:{i}/{total}:{PAGE_PROMPT}:{b64_img}".encode()).hexdigest()
        cache = OCR_DIR / "checkpoints" / fid / f"{i}-{cache_key}.json"
        if cache.exists():
            doc = parse_json_payload(cache.read_text(encoding="utf-8"))
        else:
            doc = call_vision_with_retry(
                b64_img, backend, model, i, total,
                on_token=on_tok if progress_cb is not None else None,
                on_retry=on_ret if progress_cb is not None else None,
            )
            if any(sec.get("questions") for sec in doc["sections"]):
                atomic_write_json(cache, doc)
        page_docs.append(doc)
        q_so_far = sum(len(s.get("questions") or []) for pd in page_docs for s in (pd.get("sections") or []))
        emit({"stage": "page_done", "percent": end_pct, "page": i, "total_pages": total, "questions": q_so_far, "model": model, "message": f"Completed page {i} of {total} ({q_so_far} questions extracted)."})

    emit({"stage": "rendering", "percent": 92, "page": total, "total_pages": total, "model": model, "message": "Cropping diagrams, formatting tables, and Doon University crest..."})
    extract_and_attach_figures(page_docs, page_imgs, fid)
    review = []
    for number, page in enumerate(page_docs, 1):
        questions = [q for sec in page["sections"] for q in sec["questions"]]
        issues = list(page.get("_crop_warnings", []))
        if not questions:
            issues.append("no questions detected")
        if "[unclear]" in json.dumps(page).lower():
            issues.append("unclear text")
        expected = max(int(bool(page.get("has_diagrams"))), len(page.get("figures") or []))
        for q in questions:
            regions = q.get("source_regions") or []
            expected += len(regions)
            if q.get("table_markdown") and not any(r.get("kind") == "table" for r in regions):
                issues.append("table without scan crop")
        if len(page["_cropped_figures"]) < expected:
            issues.append("missing crop")
        if issues:
            review.append({"pdf_page": number, "issues": issues})
    merged = merge_pages(page_docs)
    if not any(s.get("questions") for s in merged.get("sections", [])):
        raise ValueError("Empty transcription, retry required")
    merged["ocr_revision"] = OCR_REVISION
    merged["source_sha256"] = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    previous = PAPERS_DIR / f"{fid}.json"
    if previous.is_file():
        old = json.loads(previous.read_text(encoding="utf-8"))
        old_count = sum(len(s.get("questions") or []) for s in old.get("sections") or [])
        new_count = sum(len(s.get("questions") or []) for s in merged["sections"])
        if new_count < old_count:
            review.append({"pdf_page": 1, "issues": [
                f"check paper coverage: previous OCR had {old_count} questions, new OCR has {new_count}"]})
    for figure in merged.get("unplaced_figures", []):
        review.append({"pdf_page": figure["pdf_page"], "issues": ["confirm diagram placement"]})
    merged["review_flags"] = review
    merged["verified"] = False
    merged["id"] = fid
    merged["source_path"] = rel
    merged["backend"] = backend
    merged["model"] = model
    merged["processed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    merged["plain_text"] = flatten_plain_text(merged)

    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    HTML_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write_json(PAPERS_DIR / f"{fid}.json", merged)
    sheet = render_paper_html(merged, rel, crest_data_uri())
    if OCR_DIR.name == "ocr_drafts":
        source = "../../" + quote(rel)
        sheet = sheet.replace("<body>", f'<body><p style="text-align:center"><a href="{source}" target="_blank">Open original PDF to verify this draft</a></p>')
    atomic_write_text(HTML_DIR / f"{fid}.html", sheet)
    for completed in (OCR_DIR / "checkpoints" / fid).glob("*.json"):
        completed.unlink(missing_ok=True)
    return merged


def print_status(state: dict[str, Any]) -> None:
    pdfs = sorted(PYQ_DIR.rglob("*.pdf"))
    by_dept: dict[str, dict[str, int]] = {}
    manual_reviews: list[tuple[str, dict[str, Any]]] = []
    max_retries = int(CONFIG["ocr"].get("max_retries", 3))
    for p in pdfs:
        rel = str(p.relative_to(DATA_DIR)).replace("\\", "/")
        dept = rel.split("/")[1] if "/" in rel else "General"
        bucket = by_dept.setdefault(dept, {"total": 0, "done": 0, "failed": 0, "pending": 0})
        bucket["total"] += 1
        rec = state["papers"].get(rel)
        if not rec:
            bucket["pending"] += 1
        elif rec.get("status") == "done":
            bucket["done"] += 1
        else:
            bucket["failed"] += 1
            if rec.get("manual_review") or int(rec.get("attempts") or 0) >= max_retries:
                manual_reviews.append((rel, rec))
    tot = len(pdfs)
    done = sum(v["done"] for v in by_dept.values())
    fail = sum(v["failed"] for v in by_dept.values())
    pend = sum(v["pending"] for v in by_dept.values())
    print(
        f"PYQ OCR Status: {done}/{tot} done ({done*100/max(1,tot):.1f}%), "
        f"{pend} pending, {fail} failed ({len(manual_reviews)} manual review)"
    )
    for d in sorted(by_dept):
        v = by_dept[d]
        print(f"  {d:45s} {v['done']:>4}/{v['total']:<4} (fail={v['failed']})")
    if manual_reviews:
        print(f"Manual review queue ({len(manual_reviews)}):")
        for rel, rec in manual_reviews[:10]:
            iss = f" issue=#{rec['issue_number']}" if rec.get("issue_number") else ""
            print(f"  - {rel} (attempts={rec.get('attempts', 0)}{iss}): {rec.get('last_error', '')[:80]}")


REVIEW_ISSUE_LABEL = "ocr-manual-review"


def _github_api_request(
    url: str,
    token: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: int = 20,
) -> Any:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "doon-university-pyqs-ocr",
    }
    if body is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw else {}


def build_ocr_queue(
    pdfs: list[Path],
    state: dict[str, Any],
    *,
    prio_votes: dict[str, int] | None = None,
    priority_dept: str = "",
    max_retries: int = 3,
    force: bool = False,
    limit: int | None = None,
    data_dir: Path | None = None,
    papers_dir: Path | None = None,
    sha_fn: Callable[[Path], str] | None = None,
) -> list[tuple[Path, str, str]]:
    """Build OCR work queue: all untried/changed PDFs first, then round-robin failed retries."""
    root_data = data_dir or DATA_DIR
    p_dir = papers_dir or PAPERS_DIR
    hash_pdf = sha_fn or pdf_sha256_short
    prio = (priority_dept or "").lower()
    votes = prio_votes or {}
    papers = state.get("papers") or {}

    ranked: list[tuple[tuple[Any, ...], Path, str, str]] = []
    for p in pdfs:
        rel = str(p.relative_to(root_data)).replace("\\", "/")
        sha = hash_pdf(p)
        rec = papers.get(rel)
        same_sha = bool(rec and rec.get("sha256") == sha)

        if not force and rec and same_sha:
            if rec.get("status") == "done" and (p_dir / f"{rec['id']}.json").exists():
                continue
            if rec.get("status") == "failed" and int(rec.get("attempts") or 0) >= max_retries:
                continue

        # Tier 0: never tracked (or PDF changed) -> processed before ANY failed retry.
        # Tier 1: previously failed -> round-robin by (attempts asc, oldest updated_at asc).
        is_failed_retry = bool(rec and same_sha and rec.get("status") == "failed")
        tier = 1 if is_failed_retry else 0
        attempts = int(rec.get("attempts") or 0) if is_failed_retry else 0
        last_ts = str(rec.get("updated_at") or "") if is_failed_retry else ""

        sort_key = (
            tier,
            attempts,
            last_ts,
            0 if rel in votes else 1,
            -votes.get(rel, 0),
            0 if prio and prio in rel.lower() else 1,
            p.stat().st_size,
            rel,
        )
        ranked.append((sort_key, p, rel, sha))

    ranked.sort(key=lambda item: item[0])
    queue = [(p, rel, sha) for _, p, rel, sha in ranked]
    if limit:
        queue = queue[:limit]
    return queue


def ensure_failed_review_issues(
    state: dict[str, Any],
    *,
    max_retries: int = 3,
    repo: str = "",
    token: str = "",
    state_file: Path | None = None,
    api_fn: Callable[..., Any] | None = None,
    max_new_issues: int = 15,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Open deduplicated GitHub issues for PDFs that exhausted OCR retries."""
    target_repo = (repo or os.environ.get("GITHUB_REPOSITORY") or CONFIG.get("repository", "")).strip()
    gh_token = (token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    st_file = state_file or STATE_FILE
    request_fn = api_fn or _github_api_request
    papers = state.setdefault("papers", {})

    candidates: list[tuple[str, dict[str, Any]]] = []
    state_dirty = False
    for rel, rec in sorted(papers.items()):
        if not isinstance(rec, dict) or rec.get("status") != "failed":
            continue
        if int(rec.get("attempts") or 0) < max_retries:
            continue
        if not rec.get("manual_review"):
            rec["manual_review"] = True
            state_dirty = True
        same_issue_sha = rec.get("issue_sha256", rec.get("sha256")) == rec.get("sha256")
        if rec.get("issue_number") and same_issue_sha:
            continue
        candidates.append((rel, rec))

    if not candidates:
        if state_dirty and not dry_run:
            atomic_write_json(st_file, state)
        return []

    if not dry_run and (not gh_token or not target_repo):
        print(
            f"{len(candidates)} failed PDF(s) queued for manual review "
            "(set GITHUB_TOKEN to auto-create GitHub issues).",
            flush=True,
        )
        if state_dirty:
            atomic_write_json(st_file, state)
        return []

    existing_by_fid: dict[str, dict[str, Any]] = {}
    existing_by_path: dict[str, dict[str, Any]] = {}
    if not dry_run:
        for page in range(1, 4):
            list_url = (
                f"https://api.github.com/repos/{target_repo}/issues"
                f"?state=all&labels={REVIEW_ISSUE_LABEL}&per_page=100&page={page}"
            )
            try:
                items = request_fn(list_url, gh_token, method="GET")
            except Exception as exc:
                print(f"Could not query existing GitHub review issues: {exc}", flush=True)
                items = []
                break
            if not isinstance(items, list) or not items:
                break
            for iss in items:
                if not isinstance(iss, dict) or "pull_request" in iss:
                    continue
                body = str(iss.get("body") or "")
                title = str(iss.get("title") or "")
                m_fid = re.search(r"<!--\s*ocr-review:fid=([0-9a-fA-F]+);", body)
                if m_fid:
                    existing_by_fid[m_fid.group(1)] = iss
                m_t_fid = re.search(r"\(([0-9a-fA-F]{12})\)\s*$", title)
                if m_t_fid:
                    existing_by_fid.setdefault(m_t_fid.group(1), iss)
                m_path = re.search(r"\*\*Archive Path:\*\*\s*`([^`]+)`", body)
                if m_path:
                    existing_by_path[m_path.group(1)] = iss
            if len(items) < 100:
                break

    results: list[dict[str, Any]] = []
    created = 0
    for rel, rec in candidates:
        fid = str(rec.get("id") or file_id(rel))
        sha = str(rec.get("sha256") or "")
        matched = existing_by_fid.get(fid) or existing_by_path.get(rel)
        if matched:
            rec["issue_number"] = matched.get("number")
            rec["issue_url"] = matched.get("html_url", "")
            rec["issue_sha256"] = sha
            state_dirty = True
            results.append({"path": rel, "id": fid, "action": "linked_existing", "issue_number": rec["issue_number"]})
            continue

        if dry_run:
            results.append({"path": rel, "id": fid, "action": "would_create"})
            continue

        if created >= max_new_issues:
            break

        pdf_name = Path(rel).name
        dept = rel.split("/")[1] if "/" in rel else "Unknown"
        issue_title = f"[OCR Manual Review] {pdf_name} ({fid})"[:240]
        issue_body = "\n".join(
            [
                "### Vision-OCR Repeated Failure — Manual Review Required",
                "",
                f"This PDF kept failing across **{rec.get('attempts', max_retries)}/{max_retries}** round-robin attempts and has been paused so it does not block the archive queue.",
                "",
                f"- **Archive Path:** `{rel}`",
                f"- **Department:** {dept}",
                f"- **Paper ID:** `{fid}`",
                f"- **PDF SHA-256:** `{sha}`",
                f"- **Backend / Model:** `{rec.get('backend', '')}` / `{rec.get('model', '')}`",
                f"- **Last Updated:** `{rec.get('updated_at', '')}`",
                "",
                "#### Last Error",
                "```",
                str(rec.get("last_error") or "Unknown error").strip()[:1000],
                "```",
                "",
                "#### Suggested Triage",
                "- Inspect whether the PDF is password-protected, corrupted, or unusually formatted.",
                "- If replaced/repaired (new SHA-256), the pipeline automatically treats it as fresh.",
                "- To force a manual retry after fixing the parser/model, run `python scripts/ocr_pipeline.py --retry-failed`.",
                "",
                f"<!-- ocr-review:fid={fid};sha={sha} -->",
            ]
        )
        post_url = f"https://api.github.com/repos/{target_repo}/issues"
        try:
            opened = request_fn(
                post_url,
                gh_token,
                method="POST",
                payload={"title": issue_title, "body": issue_body, "labels": [REVIEW_ISSUE_LABEL]},
            )
            rec["issue_number"] = opened.get("number")
            rec["issue_url"] = opened.get("html_url", "")
            rec["issue_sha256"] = sha
            rec["issue_opened_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            state_dirty = True
            created += 1
            remove_priority_request(rel)
            results.append(
                {
                    "path": rel,
                    "id": fid,
                    "action": "created",
                    "issue_number": rec["issue_number"],
                    "issue_url": rec["issue_url"],
                }
            )
            print(f"Opened GitHub manual review issue #{rec['issue_number']} for {rel}", flush=True)
        except Exception as exc:
            print(f"Failed to open GitHub issue for {rel}: {exc}", flush=True)

    if state_dirty and not dry_run:
        atomic_write_json(st_file, state)
    return results


def run_batch(args: argparse.Namespace) -> None:
    state = load_state()
    if args.status:
        print_status(state)
        return
    if args.file_review_issues:
        res = ensure_failed_review_issues(state, max_retries=args.max_retries, dry_run=args.dry_run)
        print(f"Manual review issue sync: {len(res)} item(s) processed.")
        return
    if args.rerender_html:
        crest = crest_data_uri()
        for jf in sorted(PAPERS_DIR.glob("*.json")):
            doc = normalize_doc_fields(json.loads(jf.read_text(encoding="utf-8")))
            doc["plain_text"] = flatten_plain_text(doc)
            atomic_write_json(jf, doc)
            rel = doc.get("source_path") or ""
            atomic_write_text(HTML_DIR / f"{jf.stem}.html", render_paper_html(doc, rel, crest))
        rebuild_index()
        return
    if args.rebuild_index_only:
        rebuild_index()
        return

    backend = resolve_backend(args.backend)
    model = resolve_model(backend, args.model)
    pdfs = sorted(PYQ_DIR.rglob("*.pdf"))
    if args.dept:
        pdfs = [p for p in pdfs if args.dept.lower() in str(p.relative_to(DATA_DIR)).lower()]

    if args.retry_failed:
        for rec in state["papers"].values():
            if rec.get("status") == "failed":
                rec["attempts"] = 0
                rec["manual_review"] = False
        atomic_write_json(STATE_FILE, state)

    # Order all untracked PDFs first (by priority votes desc -> priority dept -> size asc),
    # then round-robin previously failed PDFs only after every PDF is tracked at least once.
    prio_votes = {r["path"]: int(r.get("votes") or 1) for r in load_priority_queue()}
    queue_state = state
    if getattr(args, "refresh_revision", False):
        queue_state = {"papers": {k: v for k, v in state["papers"].items()
                                  if v.get("ocr_revision") == OCR_REVISION}}
    queue = build_ocr_queue(
        pdfs,
        queue_state,
        prio_votes=prio_votes,
        priority_dept=args.priority_dept or "",
        max_retries=args.max_retries,
        force=args.force,
        limit=args.limit,
    )

    print(f"Queue: {len(queue)} PDFs | backend={backend} | model={model} | max_minutes={args.max_minutes}", flush=True)
    t_start = time.time()
    processed_ok = 0

    for idx, (pdf_path, rel, sha) in enumerate(queue, 1):
        if (OCR_DIR / "PAUSE").exists():
            print("Paused before next PDF.", flush=True)
            break
        if args.max_minutes and (time.time() - t_start) >= args.max_minutes * 60:
            print(f"Time budget reached ({args.max_minutes}m). Stopping gracefully for next cron run.", flush=True)
            break

        clouds = available_cloud_backends() if args.backend == "auto" else []
        cur_backend = clouds[(idx - 1) % len(clouds)] if clouds else backend
        cur_model = resolve_model(cur_backend, args.model if not clouds else "")

        t0 = time.time()
        elapsed_min = (t0 - t_start) / 60.0
        size_kb = max(1, pdf_path.stat().st_size // 1024)
        is_prio = rel in prio_votes
        print(
            f"[{idx}/{len(queue)} | {elapsed_min:.1f}m/{args.max_minutes}m | {cur_backend}/{cur_model}] "
            f"START {pdf_path.name} ({size_kb} KB{' | PRIORITY' if is_prio else ''})",
            flush=True,
        )
        last_tok_logged = [0]

        def log_progress(ev: dict[str, Any]) -> None:
            st = ev.get("stage", "")
            if st == "transcribing":
                tok = int(ev.get("tokens") or 0)
                if tok == 0 or tok - last_tok_logged[0] >= 80:
                    last_tok_logged[0] = tok
                    print(f"    [{ev.get('percent', 0):3d}%] {ev.get('message', '')}", flush=True)
            elif st in ("pages_ready", "page_done", "retrying", "rendering"):
                last_tok_logged[0] = 0
                print(f"    [{ev.get('percent', 0):3d}%] {ev.get('message', '')}", flush=True)

        prev_rec = state["papers"].get(rel) or {}
        prev_attempts = int(prev_rec.get("attempts") or 0) if prev_rec.get("sha256") == sha else 0
        if getattr(args, "refresh_revision", False) and prev_rec.get("ocr_revision") != OCR_REVISION:
            prev_attempts = 0
        try:
            merged = process_single_pdf(pdf_path, cur_backend, cur_model, progress_cb=log_progress)
            dt = time.time() - t0
            q_cnt = sum(len(s.get("questions") or []) for s in merged.get("sections") or [])
            state["papers"][rel] = {
                "id": merged["id"],
                "ocr_revision": OCR_REVISION,
                "sha256": sha,
                "status": "done",
                "attempts": prev_attempts + 1,
                "backend": backend,
                "model": model,
                "review_flags": merged.get("review_flags", []),
                "pages": merged.get("page_count", 1),
                "questions": q_cnt,
                "duration_sec": round(dt, 1),
                "updated_at": merged["processed_at"],
            }
            atomic_write_json(STATE_FILE, state)
            remove_priority_request(rel)
            processed_ok += 1
            print(f"[{idx}/{len(queue)}] OK {pdf_path.name} ({merged['page_count']}p, {q_cnt}q, {dt:.1f}s)", flush=True)
            if processed_ok % 5 == 0:
                rebuild_index()
            if backend == "gemini" and len(clouds) <= 1 and idx < len(queue):
                time.sleep(2.0)
        except Exception as exc:
            dt = time.time() - t0
            new_attempts = prev_attempts + 1
            exhausted = new_attempts >= args.max_retries
            err_rec: dict[str, Any] = {
                "id": file_id(rel),
                "ocr_revision": OCR_REVISION,
                "sha256": sha,
                "status": "failed",
                "attempts": new_attempts,
                "manual_review": exhausted,
                "backend": backend,
                "model": model,
                "duration_sec": round(dt, 1),
                "last_error": str(exc)[:300],
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            if prev_rec.get("sha256") == sha and prev_rec.get("issue_number"):
                err_rec["issue_number"] = prev_rec["issue_number"]
                err_rec["issue_url"] = prev_rec.get("issue_url", "")
                err_rec["issue_sha256"] = prev_rec.get("issue_sha256", sha)
            state["papers"][rel] = err_rec
            atomic_write_json(STATE_FILE, state)
            if exhausted:
                remove_priority_request(rel)
            print(
                f"[{idx}/{len(queue)}] FAIL {pdf_path.name} "
                f"(attempt {new_attempts}/{args.max_retries}; "
                f"{'queued for manual review' if exhausted else 'moved to back of queue'}): {exc}",
                flush=True,
            )

    rebuild_index()
    ensure_failed_review_issues(state, max_retries=args.max_retries)


def main() -> None:
    global OCR_DIR, PAPERS_DIR, HTML_DIR, FIGURES_DIR, STATE_FILE, PRIORITY_FILE
    parser = argparse.ArgumentParser(description="Resumable Vision-OCR pipeline for Doon University PYQs")
    parser.add_argument("--dept", default="", help="Process only PDFs matching department substring")
    parser.add_argument("--priority-dept", default=CONFIG["ocr"]["priority_department"], help="Department to process first")
    parser.add_argument("--backend", choices=["auto", "ollama", "openai-compat", "gemini"], default="auto")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--limit", type=int, default=None, help="Max PDFs per run")
    parser.add_argument("--max-minutes", type=float, default=None, help="Soft time budget in minutes (for CI cronjobs)")
    parser.add_argument("--max-retries", type=int, default=CONFIG["ocr"]["max_retries"])
    parser.add_argument("--retry-failed", action="store_true", help="Reset retry counts on previously failed PDFs")
    parser.add_argument("--force", action="store_true", help="Reprocess already completed PDFs")
    parser.add_argument("--refresh-revision", action="store_true", help="Reprocess older OCR once per revision")
    parser.add_argument("--status", action="store_true", help="Print OCR progress across all departments")
    parser.add_argument("--rerender-html", action="store_true", help="Re-render HTML sheets from cached JSON")
    parser.add_argument("--rebuild-index-only", action="store_true", help="Rebuild OCR index only")
    parser.add_argument("--file-review-issues", action="store_true", help="Create GitHub issues for repeatedly failed PDFs")
    parser.add_argument("--dry-run", action="store_true", help="Preview --file-review-issues without calling GitHub API")
    parser.add_argument("--drafts", action="store_true", help="Isolate unverified OCR under data/ocr_drafts")
    args = parser.parse_args()
    if args.drafts:
        OCR_DIR = DATA_DIR / "ocr_drafts"
        PAPERS_DIR = OCR_DIR / "papers"
        HTML_DIR = OCR_DIR / "html"
        FIGURES_DIR = OCR_DIR / "figures"
        STATE_FILE = OCR_DIR / "ocr_state.json"
        PRIORITY_FILE = OCR_DIR / "priority_queue.json"
    run_batch(args)


if __name__ == "__main__":
    main()
