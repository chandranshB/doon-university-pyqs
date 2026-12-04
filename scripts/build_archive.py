"""Compile offline/local Browse_Archive.html with Apple/Google calm progressive disclosure.

Works both:
  1. Directly via file:// double-click (reads embedded DATA + data/ocr_data/ocr_index.js)
  2. Via scripts/serve_archive.py on http://127.0.0.1:8765 (live /api/ocr/index & on-demand Vision OCR)
"""

from __future__ import annotations

import base64
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
INDEX_CSV = DATA_DIR / "INDEX.csv"
CREST_PNG = ROOT / "assets" / "doon_university_crest.png"
OUT_HTML = ROOT / "Browse_Archive.html"

CODE_RE = re.compile(r"\b([A-Z]{2,5}[\s\-]?\d{2,4}[A-Z]?)\b")


def extract_code(title: str, subjects: str, path: str) -> str:
    for src in (path, subjects, title):
        if not src:
            continue
        m = CODE_RE.search(src.upper())
        if m:
            raw = m.group(1).replace(" ", "")
            m2 = re.match(r"^([A-Z]+)(\d+[A-Z]?)$", raw)
            return f"{m2.group(1)}-{m2.group(2)}" if m2 else raw
    return ""


def load_rows() -> list[dict]:
    rows: list[dict] = []
    with INDEX_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            path = (r.get("local_path") or "").replace("\\", "/")
            title = (r.get("title") or "").strip()
            sub = (r.get("subjects") or "").strip()
            sz = int(r.get("size_bytes") or 0)
            ext = Path(path).suffix.lower().lstrip(".") or "file"
            rows.append(
                {
                    "c": (r.get("category") or "").strip(),
                    "d": (r.get("department") or "").strip() or "General",
                    "p": (r.get("program_or_sub") or "").strip(),
                    "s": (r.get("semester") or "").strip(),
                    "t": title,
                    "dt": (r.get("date") or "").strip(),
                    "sub": sub,
                    "sz": sz,
                    "path": path,
                    "code": extract_code(title, sub, path),
                    "ext": ext,
                }
            )
    return rows


def crest_uri() -> str:
    if CREST_PNG.exists():
        b64 = base64.b64encode(CREST_PNG.read_bytes()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    return ""


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#22488A">
<title>Doon University Digital Archive</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&display=swap" rel="stylesheet" media="print" onload="this.media='all'">
<script>
(function(){var t=localStorage.getItem("du_pyq_theme");if(t==="dark"||(!t&&matchMedia("(prefers-color-scheme:dark)").matches))document.documentElement.setAttribute("data-theme","dark");})();
</script>
<style>
  :root {
    --md-primary: #22488A;
    --md-on-primary: #FFFFFF;
    --md-primary-container: #D9E2FF;
    --md-on-primary-container: #081C46;
    --md-secondary-container: #E3E9F4;
    --md-on-secondary-container: #141D2C;
    --md-tertiary: #0F6D60;
    --md-tertiary-container: #BEEFE4;
    --md-on-tertiary-container: #00201B;
    --md-surface: #F7F9FC;
    --md-surface-container-lowest: #FFFFFF;
    --md-surface-container-low: #F0F3F8;
    --md-surface-container: #E8EDF5;
    --md-surface-container-high: #E0E6F0;
    --md-on-surface: #141820;
    --md-on-surface-variant: #4A5160;
    --md-outline-variant: #D0D5DF;
    --md-state-hover: rgba(34, 72, 138, 0.06);
    --md-elev-1: 0 1px 3px rgba(16, 24, 40, 0.06), 0 1px 2px rgba(16, 24, 40, 0.04);
    --md-elev-2: 0 10px 30px rgba(16, 24, 40, 0.08);
    --font-sans: "Figtree", system-ui, -apple-system, "Segoe UI", sans-serif;
    --font-serif: "Source Serif 4", Georgia, "Times New Roman", serif;
    --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, monospace;
  }
  [data-theme="dark"] {
    --md-primary: #AFC6FF;
    --md-on-primary: #0B2E66;
    --md-primary-container: #193C7A;
    --md-on-primary-container: #DCE5FF;
    --md-secondary-container: #262D3B;
    --md-on-secondary-container: #DCE3F2;
    --md-tertiary: #6DD7C5;
    --md-tertiary-container: #004E44;
    --md-on-tertiary-container: #C4F4E9;
    --md-surface: #0E1117;
    --md-surface-container-lowest: #161A23;
    --md-surface-container-low: #1B202B;
    --md-surface-container: #222836;
    --md-surface-container-high: #2A3142;
    --md-on-surface: #E6E9F2;
    --md-on-surface-variant: #B8C0D0;
    --md-outline-variant: #32394A;
    --md-state-hover: rgba(175, 198, 255, 0.08);
    --md-elev-1: 0 1px 3px rgba(0, 0, 0, 0.35);
    --md-elev-2: 0 12px 32px rgba(0, 0, 0, 0.48);
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; min-height: 100%; }
  body { font-family: var(--font-sans); background: var(--md-surface); color: var(--md-on-surface); -webkit-font-smoothing: antialiased; line-height: 1.45; }
  ::selection { background: var(--md-primary-container); color: var(--md-on-primary-container); }
  *:focus-visible { outline: 2px solid var(--md-primary); outline-offset: 2px; }
  [hidden] { display: none !important; }
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap; border: 0; }
  .skip-link { position: fixed; top: -60px; left: 16px; z-index: 100; background: var(--md-primary); color: var(--md-on-primary); padding: 10px 18px; border-radius: 999px; font-weight: 600; text-decoration: none; }
  .skip-link:focus { top: 14px; }
  .icon { width: 18px; height: 18px; fill: currentColor; flex-shrink: 0; }

  .home-corner-bar { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
  .view-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }

  .pill-btn { min-height: 40px; padding: 0 15px; border-radius: 999px; border: 1px solid var(--md-outline-variant); background: var(--md-surface-container-lowest); color: var(--md-on-surface); font-family: inherit; font-size: 13.5px; font-weight: 600; text-decoration: none; display: inline-flex; align-items: center; justify-content: center; gap: 7px; cursor: pointer; white-space: nowrap; flex-shrink: 0; transition: background-color 130ms ease; }
  .pill-btn:hover { background: var(--md-state-hover); }
  .pill-btn:disabled { opacity: 0.42; cursor: not-allowed; }
  .pill-btn.subtle { background: var(--md-surface-container-low); border-color: transparent; }
  .pill-btn.primary { background: var(--md-primary); color: var(--md-on-primary); border-color: transparent; }
  .pill-btn.primary:hover { filter: brightness(1.07); }
  .pill-btn.toggle[aria-pressed="true"] { background: var(--md-tertiary-container); color: var(--md-on-tertiary-container); border-color: transparent; }
  .live-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--md-tertiary); display: inline-block; flex-shrink: 0; }
  .saved-count { font-size: 12px; font-variant-numeric: tabular-nums; padding: 1px 7px; border-radius: 999px; background: var(--md-surface-container-high); }
  .pill-btn[aria-pressed="true"] .saved-count { background: var(--md-primary); color: var(--md-on-primary); }

  .icon-circle { width: 42px; height: 42px; min-width: 42px; border-radius: 50%; border: 1px solid var(--md-outline-variant); background: var(--md-surface-container-lowest); color: var(--md-on-surface); display: inline-grid; place-items: center; cursor: pointer; flex-shrink: 0; }
  .icon-circle:hover { background: var(--md-state-hover); }
  .icon-circle.saved { color: #D97706; border-color: #D97706; }
  .text-btn { border: none; background: transparent; color: var(--md-primary); font-family: inherit; font-size: 13.5px; font-weight: 600; cursor: pointer; padding: 6px 10px; border-radius: 8px; }
  .text-btn:hover { background: var(--md-state-hover); }

  .search-pill { width: 100%; min-height: 54px; border-radius: 999px; background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); box-shadow: var(--md-elev-1); display: flex; align-items: center; gap: 12px; padding: 6px 18px; transition: border-color 140ms ease, box-shadow 140ms ease; }
  .search-pill.compact { min-height: 42px; padding: 4px 14px; box-shadow: none; background: var(--md-surface-container-low); }
  .search-pill:focus-within { border-color: var(--md-primary); box-shadow: var(--md-elev-2); background: var(--md-surface-container-lowest); }
  .search-pill input { flex: 1; min-width: 0; border: none; background: transparent; color: var(--md-on-surface); font-family: inherit; font-size: 15px; outline: none; }
  .search-pill.compact input { font-size: 14px; }
  .search-pill input::placeholder { color: var(--md-on-surface-variant); }
  .clear-btn { width: 32px; height: 32px; border-radius: 50%; border: none; background: transparent; color: var(--md-on-surface-variant); display: inline-grid; place-items: center; cursor: pointer; }
  .clear-btn:hover { background: var(--md-state-hover); }
  .kbd-hint { font-family: var(--font-mono); font-size: 11px; padding: 2px 7px; border-radius: 6px; background: var(--md-surface-container-low); color: var(--md-on-surface-variant); border: 1px solid var(--md-outline-variant); }

  .stage { max-width: 1180px; margin: 0 auto; padding: 18px 20px 64px; }
  .home-view { max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 32px; padding-top: 4px; }
  .hero { text-align: center; display: flex; flex-direction: column; align-items: center; gap: 12px; }
  .hero-crest { width: 68px; height: 68px; border-radius: 50%; background: #FFFFFF; padding: 5px; box-shadow: var(--md-elev-1); }
  .hero-title { margin: 4px 0 0; font-size: clamp(1.75rem, 3.2vw, 2.25rem); font-weight: 700; letter-spacing: -0.025em; line-height: 1.15; }
  .hero-sub { margin: 0 0 8px; font-size: 15.5px; color: var(--md-on-surface-variant); }
  .hero-search { max-width: 600px; }

  .cat-seg { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px; margin-top: 4px; }
  .cat-pill { min-height: 36px; padding: 0 14px; border-radius: 999px; border: 1px solid var(--md-outline-variant); background: var(--md-surface-container-lowest); color: var(--md-on-surface-variant); font-family: inherit; font-size: 13px; font-weight: 600; cursor: pointer; }
  .cat-pill[aria-pressed="true"] { background: var(--md-primary-container); color: var(--md-on-primary-container); border-color: transparent; }

  .home-block { display: flex; flex-direction: column; gap: 14px; }
  .block-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .block-title { margin: 0; font-size: 15px; font-weight: 600; color: var(--md-on-surface-variant); }
  .spot-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
  .spot-card { background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 16px; padding: 16px; text-align: left; cursor: pointer; font-family: inherit; color: var(--md-on-surface); display: flex; flex-direction: column; gap: 8px; transition: border-color 140ms ease, box-shadow 140ms ease, transform 140ms ease; }
  .spot-card:hover { border-color: var(--md-primary); box-shadow: var(--md-elev-1); transform: translateY(-1px); }
  .spot-title { font-size: 14.5px; font-weight: 600; line-height: 1.35; }
  .spot-meta { font-size: 12.5px; color: var(--md-on-surface-variant); display: flex; align-items: center; justify-content: space-between; gap: 8px; }

  .dept-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; }
  .dept-card { background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 14px; padding: 14px 16px; text-align: left; cursor: pointer; font-family: inherit; color: var(--md-on-surface); display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 54px; transition: background-color 130ms ease, border-color 130ms ease; }
  .dept-card:hover { background: var(--md-surface-container-low); border-color: var(--md-primary); }
  .dept-name { font-size: 14px; font-weight: 600; line-height: 1.3; }
  .dept-count { font-size: 12.5px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; white-space: nowrap; }

  .browse-view { max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
  .browse-head { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  .browse-title-wrap { min-width: 0; flex: 1; }
  .browse-title { margin: 0; font-size: 22px; font-weight: 700; letter-spacing: -0.015em; line-height: 1.25; }
  .browse-sub { margin: 2px 0 0; font-size: 13.5px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; }

  .controls-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .clean-select {
    appearance: none; -webkit-appearance: none;
    height: 40px; line-height: 38px; border-radius: 999px; border: 1px solid var(--md-outline-variant);
    background-color: var(--md-surface-container-lowest); color: var(--md-on-surface);
    font-family: inherit; font-size: 13.5px; font-weight: 500; padding: 0 34px 0 14px; cursor: pointer; max-width: 240px;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%234A5160'%3E%3Cpath d='M7 10l5 5 5-5z'/%3E%3C/svg%3E");
    background-repeat: no-repeat; background-position: right 10px center; background-size: 18px 18px;
  }
  [data-theme="dark"] .clean-select {
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%23B8C0D0'%3E%3Cpath d='M7 10l5 5 5-5z'/%3E%3C/svg%3E");
  }
  .more-panel { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 12px 14px; background: var(--md-surface-container-low); border-radius: 16px; }

  .paper-list { background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 18px; overflow: hidden; box-shadow: var(--md-elev-1); }
  .paper-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 15px 18px; border-bottom: 1px solid var(--md-surface-container-high); cursor: pointer; transition: background-color 110ms ease; }
  .paper-row:last-child { border-bottom: none; }
  .paper-row:hover { background: var(--md-state-hover); }
  .paper-main { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 4px; }
  .paper-title-line { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .paper-title { font-size: 15.5px; font-weight: 600; color: var(--md-on-surface); line-height: 1.38; letter-spacing: -0.01em; }
  .paper-sub { font-size: 12.5px; color: var(--md-on-surface-variant); letter-spacing: 0.01em; opacity: 0.9; }
  .paper-snippet { margin-top: 4px; font-size: 12.5px; color: var(--md-on-tertiary-container); background: var(--md-tertiary-container); padding: 4px 9px; border-radius: 8px; display: inline-block; max-width: 100%; }
  .paper-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .code-tag { font-family: var(--font-mono); font-size: 11px; font-weight: 700; letter-spacing: 0.02em; color: var(--md-on-surface-variant); background: var(--md-surface-container-low); padding: 2px 6px; border-radius: 6px; }
  .ocr-tag { font-size: 11.5px; font-weight: 700; padding: 3px 9px; border-radius: 999px; background: var(--md-tertiary-container); color: var(--md-on-tertiary-container); white-space: nowrap; }
  .ocr-tick {
    display: none; width: 17px; height: 17px; flex-shrink: 0; vertical-align: middle;
    background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='%230095F6' d='M22.5 12.5c0-1.58-.875-2.95-2.148-3.6.154-.435.238-.905.238-1.4 0-2.21-1.71-3.998-3.818-3.998-.47 0-.92.084-1.336.25C14.818 2.415 13.51 1.5 12 1.5s-2.816.917-3.437 2.25c-.415-.165-.866-.25-1.336-.25-2.11 0-3.818 1.79-3.818 4 0 .494.083.964.237 1.4-1.272.65-2.147 2.018-2.147 3.6 0 1.495.782 2.798 1.942 3.486-.02.17-.032.34-.032.514 0 2.21 1.708 4 3.818 4 .47 0 .92-.086 1.335-.25.62 1.334 1.926 2.25 3.437 2.25 1.512 0 2.818-.916 3.437-2.25.415.163.865.248 1.336.248 2.11 0 3.818-1.79 3.818-4 0-.174-.012-.344-.033-.513 1.158-.687 1.943-1.99 1.943-3.484z'/%3E%3Cpath fill='%23FFFFFF' d='M10.95 15.8c-.14 0-.29-.04-.42-.13l-.11-.09-2.42-2.42a.75.75 0 0 1 1.06-1.06l1.77 1.77 3.83-5.74a.75.75 0 1 1 1.25.83l-4.33 6.5a.75.75 0 0 1-.63.34z'/%3E%3C/svg%3E") center/contain no-repeat;
  }
  .star-btn { width: 38px; height: 38px; border-radius: 50%; border: none; background: transparent; color: var(--md-on-surface-variant); display: inline-grid; place-items: center; cursor: pointer; }
  .star-btn:hover { background: var(--md-state-hover); color: var(--md-primary); }
  .star-btn.saved { color: #D97706; }
  mark { background: #FDE047; color: #111827; border-radius: 2px; padding: 0 2px; }

  .pager { display: flex; align-items: center; justify-content: center; gap: 16px; padding-top: 8px; }
  .pager-info { font-size: 13px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; }
  .empty-state { text-align: center; padding: 56px 24px; background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 18px; }
  .empty-state h2 { margin: 0 0 6px; font-size: 18px; }
  .empty-state p { margin: 0 0 18px; color: var(--md-on-surface-variant); font-size: 14px; }

  .reader-view { display: flex; flex-direction: column; gap: 16px; }
  .reader-bar { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; padding-bottom: 14px; border-bottom: 1px solid var(--md-outline-variant); }
  .reader-meta-head { flex: 1; min-width: 200px; }
  .reader-title { margin: 0; font-size: 18px; font-weight: 700; line-height: 1.3; }
  .reader-sub { margin: 2px 0 0; font-size: 13px; color: var(--md-on-surface-variant); }
  .reader-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .seg-group { display: inline-flex; background: var(--md-surface-container); padding: 3px; border-radius: 999px; gap: 2px; }
  .seg-btn { min-height: 34px; border: none; background: transparent; color: var(--md-on-surface-variant); font-family: inherit; font-size: 12.5px; font-weight: 600; padding: 0 13px; border-radius: 999px; cursor: pointer; }
  .seg-btn.active { background: var(--md-surface-container-lowest); color: var(--md-primary); box-shadow: var(--md-elev-1); }

  .reader-body { display: grid; gap: 18px; align-items: start; }
  .reader-body.mode-clean { grid-template-columns: 1fr; }
  .reader-body.mode-clean .scan-pane { display: none; }
  .reader-body.mode-scan { grid-template-columns: 1fr; }
  .reader-body.mode-scan .ocr-pane { display: none; }
  .reader-body.mode-split { grid-template-columns: 1fr 1fr; }

  .scan-pane { background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 16px; overflow: hidden; height: 76vh; min-height: 460px; display: flex; flex-direction: column; }
  .pdf-frame { width: 100%; height: 100%; border: none; flex: 1; background: #525659; }
  .img-scan { max-width: 100%; max-height: 100%; object-fit: contain; margin: auto; }
  .mobile-pdf-banner { display: none; padding: 10px 14px; background: var(--md-surface-container-low); border-bottom: 1px solid var(--md-outline-variant); justify-content: space-between; align-items: center; gap: 10px; font-size: 13px; }

  .exam-sheet { background: #FFFFFF; color: #111827; font-family: var(--font-serif); padding: 36px 40px; border-radius: 14px; border: 1px solid var(--md-outline-variant); box-shadow: var(--md-elev-1); max-width: 760px; margin: 0 auto; line-height: 1.55; }
  .exam-sheet-head { text-align: center; margin-bottom: 12px; }
  .exam-sheet-crest { width: 68px; height: auto; display: block; margin: 0 auto 8px; }
  .exam-uni { font-size: 15.5px; font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; }
  .exam-meta-line { font-size: 13.5px; font-weight: 600; color: #1F2937; margin-top: 2px; }
  .exam-course-line { font-size: 14px; font-weight: 700; color: #0F172A; margin-top: 6px; }
  .exam-rule { display: flex; justify-content: space-between; border-top: 1.5px solid #111827; border-bottom: 1px solid #CBD5E1; padding: 7px 0; margin: 12px 0 16px; font-size: 13px; font-style: italic; font-weight: 600; gap: 12px; flex-wrap: wrap; }
  .exam-sec-head { text-align: center; font-size: 14px; font-weight: 700; margin: 18px 0 4px; }
  .exam-sec-sub { text-align: center; font-size: 13px; font-weight: 700; margin-bottom: 6px; }
  .exam-sec-inst { text-align: center; font-size: 12.5px; font-style: italic; color: #475569; margin-bottom: 8px; }
  .exam-q { display: flex; justify-content: space-between; gap: 14px; font-size: 13.5px; margin: 7px 0; }
  .exam-sq { display: flex; justify-content: space-between; gap: 14px; font-size: 13px; margin: 4px 0 4px 22px; }
  .exam-marks { font-weight: 600; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .exam-table-wrap { margin: 8px 0 10px 22px; max-width: calc(100% - 22px); overflow-x: auto; }
  .exam-table { border-collapse: collapse; width: 100%; font-size: 13px; font-variant-numeric: tabular-nums; display: table; }
  .exam-table th, .exam-table td { border: 1px solid #475569; padding: 4px 10px; text-align: left; min-height: 24px; vertical-align: top; }
  .exam-table th { background: #F1F5F9; font-weight: 700; }
  .exam-table .col-narrow { width: 1%; white-space: nowrap; }
  .exam-inst { background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 8px 12px; font-size: 12.5px; margin: 0 0 14px; color: #1F2937; }
  .exam-inst ul { margin: 4px 0 0 18px; padding: 0; }
  .exam-q-split { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; margin: 6px 0 10px; flex-wrap: wrap; }
  .exam-sq-col { flex: 1; min-width: 190px; }
  .exam-tbl-col { flex-shrink: 1; max-width: 100%; overflow-x: auto; }
  .exam-tbl-col .exam-table { margin: 0; width: auto; max-width: 100%; }
  .reader-body.mode-split .exam-sheet { padding: 24px 22px; }
  .reader-body.mode-split .exam-table th, .reader-body.mode-split .exam-table td { padding: 3px 6px; font-size: 11.5px; }
  .exam-or { text-align: center; font-weight: 700; font-size: 13px; margin: 7px 0; letter-spacing: 0.06em; }
  .exam-figure { margin: 10px 0 12px 22px; padding: 8px; border: 1px solid #CBD5E1; border-radius: 8px; background: #FFFFFF; text-align: center; max-width: 520px; }
  .exam-figure img { max-width: 100%; height: auto; display: block; margin: 0 auto; border-radius: 8px; }
  .exam-figure figcaption { margin-top: 6px; font-family: var(--font-sans); font-size: 12px; color: #475569; }
  .math-inline { font-style: italic; }

  .ocr-empty { text-align: center; padding: 48px 24px; background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant); border-radius: 16px; color: var(--md-on-surface-variant); }
  .ocr-empty h2 { margin: 0 0 6px; font-size: 17px; color: var(--md-on-surface); }
  .ocr-empty p { margin: 0 0 18px; font-size: 14px; }
  .ocr-progress { max-width: 480px; margin: 20px auto 0; text-align: left; background: var(--md-surface-container-low); border: 1px solid var(--md-outline-variant); border-radius: 14px; padding: 16px 18px; display: flex; flex-direction: column; gap: 10px; }
  .ocr-prog-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 13px; font-weight: 600; color: var(--md-on-surface); }
  .ocr-prog-stats { font-variant-numeric: tabular-nums; color: var(--md-on-surface-variant); font-size: 12.5px; white-space: nowrap; }
  .ocr-prog-track { width: 100%; height: 8px; border-radius: 999px; background: var(--md-surface-container-high); overflow: hidden; }
  .ocr-prog-fill { height: 100%; width: 0%; border-radius: 999px; background: var(--md-primary); transition: width 240ms cubic-bezier(0.2, 0.8, 0.2, 1); }
  .ocr-prog-msg { font-size: 13px; color: var(--md-on-surface-variant); min-height: 19px; }
  .ocr-steps { display: flex; gap: 6px; flex-wrap: wrap; }
  .ocr-step { font-size: 11.5px; font-weight: 600; padding: 3px 9px; border-radius: 999px; background: var(--md-surface-container-lowest); color: var(--md-on-surface-variant); border: 1px solid var(--md-outline-variant); transition: background-color 180ms ease, color 180ms ease, border-color 180ms ease; }
  .ocr-step.active { background: var(--md-primary-container); color: var(--md-on-primary-container); border-color: transparent; }
  .ocr-step.done { background: var(--md-tertiary-container); color: var(--md-on-tertiary-container); border-color: transparent; }
  .cmd-box { display: inline-block; font-family: var(--font-mono); font-size: 12px; background: var(--md-surface-container-high); padding: 8px 12px; border-radius: 8px; color: var(--md-on-surface); }

  .toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%) translateY(80px) scale(0.96); background: #141820; color: #F7F9FC; padding: 10px 18px; border-radius: 999px; font-size: 13px; font-weight: 500; box-shadow: var(--md-elev-2); transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1), opacity 180ms ease; opacity: 0; z-index: 90; pointer-events: none; }
  .toast.show { transform: translateX(-50%) translateY(0) scale(1); opacity: 1; }
  .clean-textarea { min-height: 88px; border-radius: 14px; border: 1px solid var(--md-outline-variant); background: var(--md-surface-container-lowest); color: var(--md-on-surface); font-family: inherit; font-size: 14px; padding: 10px 14px; resize: vertical; }
  .report-modal { border: 1px solid var(--md-outline-variant); border-radius: 18px; padding: 22px; background: var(--md-surface-container-lowest); color: var(--md-on-surface); box-shadow: var(--md-elev-2); width: min(460px, calc(100vw - 28px)); max-width: 100%; }
  .report-modal::backdrop { background: rgba(0, 0, 0, 0.48); }
  .report-modal h2 { margin: 0 0 4px; font-size: 18px; }
  .report-form { display: flex; flex-direction: column; gap: 12px; margin-top: 12px; }
  .modal-actions { display: flex; justify-content: flex-end; gap: 8px; }

  .pill-btn:active:not(:disabled) { transform: scale(0.97); }
  .icon-circle { transition: background-color 140ms ease, border-color 140ms ease, transform 140ms cubic-bezier(0.2, 0.8, 0.2, 1); }
  .icon-circle:active { transform: scale(0.94); }
  .icon-circle.saved .icon, .star-btn.saved .icon { animation: popIn 240ms cubic-bezier(0.2, 0.8, 0.2, 1); }
  .star-btn { transition: background-color 140ms ease, color 140ms ease, transform 140ms cubic-bezier(0.2, 0.8, 0.2, 1); }
  .star-btn:active { transform: scale(0.9); }
  .paper-title { transition: transform 160ms cubic-bezier(0.2, 0.8, 0.2, 1); display: inline-block; }
  .paper-row:hover .paper-title { transform: translateX(2px); }
  .spot-card:active, .dept-card:active { transform: scale(0.985); }
  .seg-btn { transition: background-color 150ms ease, color 150ms ease, box-shadow 150ms ease, transform 120ms ease; }
  .seg-btn:active { transform: scale(0.96); }
  .home-view:not([hidden]), .browse-view:not([hidden]), .reader-view:not([hidden]), .more-panel:not([hidden]) { animation: fadeSlideUp 180ms cubic-bezier(0.2, 0.8, 0.2, 1); }
  @keyframes popIn { 0% { transform: scale(0.8); } 55% { transform: scale(1.18); } 100% { transform: scale(1); } }
  @keyframes fadeSlideUp { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

  @media (max-width: 960px) { .reader-body.mode-split { grid-template-columns: 1fr; } .spot-grid { grid-template-columns: 1fr; } }
  @media (max-width: 640px) {
    .saved-label { display: none; }
    .stage { padding: 12px 12px 36px; }
    .browse-view { gap: 12px; }
    .browse-head { gap: 8px; justify-content: space-between; }
    .browse-title-wrap { order: 3; flex: 1 0 100%; min-width: 0; }
    .browse-title { font-size: 20px; }
    .browse-head .pill-btn { min-height: 36px; padding: 0 12px; font-size: 13px; }
    .browse-head .icon-circle { width: 36px; height: 36px; min-width: 36px; }
    .paper-right .ocr-tag, .spot-meta .ocr-tag { display: none; }
    .ocr-tick { display: inline-block; }
    .home-view { padding-top: 2px; gap: 24px; }
    .kbd-hint { display: none; }
    .dept-grid { grid-template-columns: 1fr; }
    .paper-list { background: transparent; border: none; border-radius: 0; box-shadow: none; }
    .paper-row { padding: 13px 2px; gap: 10px; border-bottom-color: color-mix(in srgb, var(--md-outline-variant) 55%, transparent); }
    .exam-sheet { padding: 20px 16px; }
    .exam-sq { margin-left: 10px; }
    .mobile-pdf-banner { display: flex; }
    #segSplit { display: none; }
    .pill-btn, .clean-select, .seg-btn { min-height: 40px; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition-duration: 0.01ms !important; animation-duration: 0.01ms !important; }
  }
</style>
</head>
<body>
<a class="skip-link" href="#qInput">Skip to search</a>

<main class="stage">
  <section class="home-view" id="homeView" aria-label="Archive Home">
    <div class="home-corner-bar">
      <button class="pill-btn subtle js-server-pill" type="button" hidden title="Local Vision-OCR server active">
        <span class="live-dot" aria-hidden="true"></span>
        <span class="js-server-label">Live</span>
      </button>
      <button class="pill-btn subtle js-saved-btn" type="button" aria-pressed="false" aria-label="Saved papers">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
        <span class="saved-label">Saved</span>
        <span class="saved-count js-saved-count">0</span>
      </button>
      <button class="icon-circle js-theme-btn" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
        <svg class="icon js-theme-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
      </button>
    </div>
    <div class="hero">
      <img class="hero-crest" src="__CREST_URI__" alt="Doon University Crest" width="68" height="68">
      <h1 class="hero-title">Digital Exam Archive</h1>
      <p class="hero-sub" id="heroSub">Search 3,729 question papers, syllabi, and university documents.</p>
      <div class="search-pill hero-search">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>
        <label class="sr-only" for="qInput">Search course code, subject, or question text</label>
        <input id="qInput" type="search" placeholder="Try CSS-101, Discrete Mathematics, or a question..." autocomplete="off">
        <kbd class="kbd-hint" aria-hidden="true">/</kbd>
      </div>
      <div class="cat-seg" id="catSeg" role="group" aria-label="Archive section"></div>
    </div>

    <div class="home-block" id="spotlightBlock" hidden>
      <div class="block-head">
        <h2 class="block-title">Cleanly transcribed papers</h2>
        <button class="text-btn" id="viewAllOcrBtn" type="button">Browse all OCR</button>
      </div>
      <div class="spot-grid" id="spotGrid"></div>
    </div>

    <div class="home-block">
      <div class="block-head">
        <h2 class="block-title" id="deptBlockTitle">Browse by department</h2>
        <button class="text-btn" id="allDeptsToggle" type="button">Show all</button>
      </div>
      <div class="dept-grid" id="deptGrid"></div>
    </div>
  </section>

  <section class="browse-view" id="browseView" hidden aria-label="Document list">
    <div class="browse-head">
      <button class="pill-btn subtle" id="backHomeBtn" type="button">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z"/></svg>
        <span>Home</span>
      </button>
      <div class="browse-title-wrap">
        <h1 class="browse-title" id="browseTitle">Question Papers</h1>
        <p class="browse-sub" id="statsText" aria-live="polite"></p>
      </div>
      <div class="view-actions">
        <button class="pill-btn subtle js-server-pill" type="button" hidden title="Local Vision-OCR server active">
          <span class="live-dot" aria-hidden="true"></span>
          <span class="js-server-label">Live</span>
        </button>
        <button class="pill-btn subtle js-saved-btn" type="button" aria-pressed="false" aria-label="Saved papers">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
          <span class="saved-label">Saved</span>
          <span class="saved-count js-saved-count">0</span>
        </button>
        <button class="icon-circle js-theme-btn" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
          <svg class="icon js-theme-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
        </button>
      </div>
    </div>
    <div class="search-pill compact">
      <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>
      <label class="sr-only" for="qTop">Search within results</label>
      <input id="qTop" type="search" placeholder="Filter by code, subject, or question..." autocomplete="off">
      <button class="clear-btn" id="clearTopBtn" type="button" aria-label="Clear search" hidden>
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
      </button>
    </div>
    <div class="controls-row">
      <select class="clean-select" id="semSel" aria-label="Filter by semester"><option value="">All Semesters</option></select>
      <button class="pill-btn toggle" id="ocrToggle" type="button" aria-pressed="false">OCR Ready</button>
      <button class="pill-btn subtle" id="moreBtn" type="button" aria-expanded="false" aria-controls="morePanel">More filters</button>
      <button class="text-btn" id="clearFiltersBtn" type="button" hidden>Reset</button>
    </div>
    <div class="more-panel" id="morePanel" hidden>
      <select class="clean-select" id="progSel" aria-label="Filter by program"><option value="">All Programs</option></select>
      <select class="clean-select" id="yearSel" aria-label="Filter by year"><option value="">All Years</option></select>
      <select class="clean-select" id="sortSel" aria-label="Sort items">
        <option value="date_desc">Newest First</option>
        <option value="code_asc">Course Code</option>
        <option value="title_asc">Title A–Z</option>
        <option value="ocr_first">OCR Ready First</option>
      </select>
    </div>
    <div class="paper-list" id="paperList" role="list"></div>
    <div class="empty-state" id="emptyState" hidden>
      <h2>No matching documents</h2>
      <p>Try a different keyword or reset your filters.</p>
      <button class="pill-btn primary" id="emptyResetBtn" type="button">Reset filters</button>
    </div>
    <nav class="pager" id="pager" aria-label="Pages" hidden>
      <button class="pill-btn subtle" id="prevBtn" type="button">Previous</button>
      <span class="pager-info" id="pageInfo"></span>
      <button class="pill-btn subtle" id="nextBtn" type="button">Next</button>
    </nav>
  </section>

  <section class="reader-view" id="readerView" hidden aria-label="Document reader">
    <div class="reader-bar">
      <button class="pill-btn subtle" id="closeReaderBtn" type="button">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z"/></svg>
        <span>Back</span>
      </button>
      <div class="reader-meta-head">
        <h1 class="reader-title" id="inspTitle"></h1>
        <p class="reader-sub" id="inspMeta"></p>
      </div>
      <div class="reader-controls">
        <div class="seg-group" id="viewSeg" role="tablist" aria-label="View mode">
          <button class="seg-btn active" type="button" role="tab" aria-selected="true" data-mode="clean" id="segClean">Clean Paper</button>
          <button class="seg-btn" type="button" role="tab" aria-selected="false" data-mode="split" id="segSplit">Side by Side</button>
          <button class="seg-btn" type="button" role="tab" aria-selected="false" data-mode="scan" id="segScan">Original PDF</button>
        </div>
        <button class="icon-circle" id="readerStarBtn" type="button" aria-label="Bookmark this document" aria-pressed="false">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
        </button>
        <button class="pill-btn subtle" id="copyBtn" type="button">Copy</button>
        <button class="pill-btn subtle" id="printBtn" type="button">Print</button>
        <button class="pill-btn subtle" id="reportOcrBtn" type="button">Report</button>
        <a class="pill-btn primary" id="openRawLink" target="_blank" rel="noopener">Open PDF</a>
        <button class="icon-circle js-theme-btn" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
          <svg class="icon js-theme-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
        </button>
      </div>
    </div>
    <div class="reader-body mode-clean" id="inspBody">
      <div class="pane scan-pane" id="scanContainer"></div>
      <div class="pane ocr-pane" id="ocrContent"></div>
    </div>
  </section>
</main>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<dialog class="report-modal" id="reportModal" aria-labelledby="reportModalTitle">
  <h2 id="reportModalTitle">Report OCR Mismatch</h2>
  <p class="browse-sub">Flag a discrepancy vs. Original PDF to queue a review.</p>
  <form class="report-form" id="reportForm">
    <select class="clean-select" id="repCategory" style="max-width:none;border-radius:14px;" aria-label="Issue category">
      <option value="Text typo / missing question">Text typo / missing question</option>
      <option value="Missing diagram or wrong figure crop">Missing diagram or wrong figure crop</option>
      <option value="Wrong page order / split sections">Wrong page order / split sections</option>
      <option value="Table or math formatting mismatch">Table or math formatting mismatch</option>
      <option value="Incomplete / cropped scan or errata">Incomplete / cropped scan or errata</option>
    </select>
    <textarea class="clean-textarea" id="repNotes" placeholder="Describe what differs from the Original PDF..."></textarea>
    <div class="modal-actions">
      <button class="pill-btn subtle" id="repCancelBtn" type="button">Cancel</button>
      <button class="pill-btn primary" id="repSubmitBtn" type="submit">Submit Report</button>
    </div>
  </form>
</dialog>

<script src="data/ocr_data/ocr_index.js" onerror="window.OCR_INDEX = window.OCR_INDEX || {};"></script>
<script>
const DATA = __DATA_JSON__;
const CREST_URI = "__CREST_URI__";
const el = id => document.getElementById(id);
const esc = s => String(s || "").replace(/[&<>"]/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;" }[c]));
const encodePath = p => String(p || "").split("/").map(encodeURIComponent).join("/");

let OCR_INDEX = window.OCR_INDEX || {};
let isLiveServer = false;
let currentCat = "01_Question_Papers (PYQs)";
let currentDept = "";
let onlyOCR = false;
let onlySaved = false;
let showAllDepts = false;
let currentPage = 0;
const PAGE_SIZE = 50;
let selectedItem = null;
let viewMode = "clean";
let savedPaths = new Set(JSON.parse(localStorage.getItem("du_pyq_saved") || "[]"));

function showToast(msg) {
  const t = el("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._tid);
  showToast._tid = setTimeout(() => t.classList.remove("show"), 2400);
}

function getOcrEntry(item) {
  const norm = item.path.startsWith("data/") ? item.path.slice(5) : item.path;
  return OCR_INDEX[item.path] || OCR_INDEX[norm] || null;
}

function extractYear(dt) {
  const m = String(dt || "").match(/(20\d{2}|19\d{2})/);
  return m ? m[1] : "";
}

function highlight(text, term) {
  const safe = esc(text);
  if (!term) return safe;
  const re = new RegExp("(" + term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi");
  return safe.replace(re, "<mark>$1</mark>");
}

function findSnippet(plainText, term) {
  if (!plainText || !term) return "";
  const idx = plainText.toLowerCase().indexOf(term.toLowerCase());
  if (idx === -1) return "";
  const start = Math.max(0, idx - 32);
  const end = Math.min(plainText.length, idx + term.length + 68);
  return (start > 0 ? "..." : "") + plainText.slice(start, end).replace(/\s+/g, " ") + (end < plainText.length ? "..." : "");
}

function formatRichText(text, term) {
  let s = highlight(text || "", term);
  const mathMap = {
    "\\\\alpha":"α","\\\\beta":"β","\\\\gamma":"γ","\\\\delta":"δ","\\\\theta":"θ",
    "\\\\lambda":"λ","\\\\mu":"μ","\\\\sigma":"σ","\\\\Sigma":"Σ","\\\\pi":"π",
    "\\\\sum":"∑","\\\\int":"∫","\\\\prod":"∏","\\\\infty":"∞","\\\\sqrt":"√",
    "\\\\le":"≤","\\\\leq":"≤","\\\\ge":"≥","\\\\geq":"≥","\\\\neq":"≠",
    "\\\\approx":"≈","\\\\times":"×","\\\\cdot":"·","\\\\div":"÷","\\\\pm":"±",
    "\\\\leftarrow":"←","\\\\rightarrow":"→","\\\\to":"→","\\\\implies":"⇒",
    "\\\\ln":"ln","\\\\log":"log","\\\\sin":"sin","\\\\cos":"cos","\\\\tan":"tan"
  };
  const cleanMath = (_, expr) => {
    let e = expr.replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, "($1)/($2)");
    for (const [pat, rep] of Object.entries(mathMap)) {
      e = e.replace(new RegExp(pat + "(?![a-zA-Z])", "g"), rep);
    }
    e = e.replace(/_\{([^}]+)\}/g, "<sub>$1</sub>").replace(/_([A-Za-z0-9]+)/g, "<sub>$1</sub>");
    e = e.replace(/\^\{([^}]+)\}/g, "<sup>$1</sup>").replace(/\^([A-Za-z0-9*+]+)/g, "<sup>$1</sup>");
    return `<span class="math-inline">${e.replace(/[{}]/g, "")}</span>`;
  };
  s = s.replace(/\$\$(.+?)\$\$/g, cleanMath).replace(/\$(.+?)\$/g, cleanMath);
  return s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
}

function cleanStem(text, subqs) {
  if (!text || !subqs || !subqs.length) return text || "";
  const l0 = String(subqs[0].label || "").trim();
  if (!l0) return text;
  const idx = text.indexOf(l0);
  if (idx > 15 && subqs.length >= 2 && text.slice(idx).includes(String(subqs[1].label || "").trim())) {
    return text.slice(0, idx).replace(/[\s:-]+$/, "");
  }
  return text;
}

function renderMdTable(md, term) {
  const lines = String(md || "").trim().split(/\r?\n/).map(l => l.trim()).filter(Boolean);
  const rows = lines
    .filter(l => l.includes("|") && !( /^[\|\s:-]+$/.test(l) && l.includes("-") ))
    .map(l => l.replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim()));
  if (!rows.length) return `<pre>${esc(md)}</pre>`;
  const maxCols = Math.max(...rows.map(r => r.length));
  const indexCols = Array.from({ length: maxCols }, (_, ci) => {
    const vals = rows.map(r => (r[ci] || "").trim()).filter(Boolean);
    return vals.length > 0 && vals.every(v => /^(?:\d{1,2}|[A-Za-z])[.)]?$/.test(v));
  });
  const hasContentCol = indexCols.some(x => !x);
  const narrowCols = indexCols.map(x => hasContentCol && x);
  const firstNumeric = /^\d+$/.test((rows[0][0] || "").trim());
  let out = `<table class="exam-table">`;
  if (narrowCols.some(Boolean)) {
    out += `<colgroup>${narrowCols.map(n => n ? `<col class="col-narrow">` : `<col>`).join("")}</colgroup>`;
  }
  rows.forEach((r, rIdx) => {
    const tag = (rIdx === 0 && !firstNumeric) ? "th" : "td";
    out += "<tr>";
    r.forEach((cell, cIdx) => {
      const colspan = (cIdx === r.length - 1 && r.length < maxCols) ? (maxCols - r.length + 1) : 1;
      out += `<${tag}${colspan > 1 ? ` colspan="${colspan}"` : ""}>${cell ? formatRichText(cell, term) : "&nbsp;"}</${tag}>`;
    });
    out += "</tr>";
  });
  return out + "</table>";
}

function renderCleanPaperHtml(doc, term) {
  const cleanTime = (doc.time_allowed || "").replace(/^time\s*allowed\s*[:\-]?\s*/i, "").trim();
  const cleanMarks = (doc.max_marks || "").replace(/^(?:maximum|max\.?)\s*marks\s*[:\-]?\s*/i, "").trim();
  const cleanExam = (doc.exam_title || "").replace(/(Semester\b[^,]*,\s*(\d{4}))\s+Semester,?\s*\2\b/i, "$1").trim();
  const cleanDept = (doc.school_department || "").replace(/\bDepartment\s*Name\s*:\s*/i, "").trim();
  const cleanProg = (doc.program || "").replace(/^Programme\s*Name\s*:\s*/i, "").trim();
  let cleanCode = (doc.course_code || "").replace(/^Course\s*Code(?:\s*with\s*Title)?\s*:\s*/i, "").replace(/[-:\s]+$/, "").trim();
  let cleanCourseTitle = (doc.course_title || "").trim();
  if (!cleanCourseTitle && cleanCode.includes(",")) {
    const idx = cleanCode.indexOf(",");
    cleanCourseTitle = cleanCode.slice(idx + 1).trim();
    cleanCode = cleanCode.slice(0, idx).replace(/[-:\s]+$/, "").trim();
  }
  const courseLine = [cleanCode, cleanCourseTitle].filter(Boolean).join(" — ");

  const secInsts = new Set((doc.sections || []).map(s => String(s.instructions || "").trim().replace(/[\s.:]+$/, "").toLowerCase()).filter(Boolean));
  const numSecs = (doc.sections || []).length;
  const genInst = (doc.general_instructions || []).map(x => String(x || "").trim()).filter(x => {
    if (!x) return false;
    if (numSecs >= 2 && /^(?:निम्नलिखितेषु|निम्नलिखित|attempt\s+any)\b/i.test(x)) return false;
    return !secInsts.has(x.replace(/[\s.:]+$/, "").toLowerCase());
  });
  const instHtml = genInst.length
    ? `<div class="exam-inst"><strong>Note / Instructions:</strong><ul>${genInst.map(x => `<li>${formatRichText(x, term)}</li>`).join("")}</ul></div>`
    : "";

  let sectionsHtml = "";
  (doc.sections || []).forEach(sec => {
    sectionsHtml += "<div>";
    if (sec.heading) sectionsHtml += `<div class="exam-sec-head">${formatRichText(sec.heading, term)}</div>`;
    if (sec.subheading) sectionsHtml += `<div class="exam-sec-sub">${formatRichText(sec.subheading, term)}</div>`;
    if (sec.instructions) sectionsHtml += `<div class="exam-sec-inst">${formatRichText(sec.instructions, term)}</div>`;
    (sec.questions || []).forEach(q => {
      const qnum = String(q.num || "").trim();
      if (qnum.toUpperCase() === "OR") {
        sectionsHtml += `<div class="exam-or">OR</div>`;
        return;
      }
      const subqs = q.subquestions || [];
      const stem = cleanStem(q.text || "", subqs);
      const marksHtml = q.marks ? `<span class="exam-marks">${esc(q.marks)}</span>` : "";
      if (/\bOR\s+Q?\d+/i.test(stem)) {
        const splitIdx = stem.search(/\s+\bOR\b\s+Q?\d+/i);
        const firstPart = stem.slice(0, splitIdx);
        const secondPart = stem.slice(splitIdx).replace(/^\s+\bOR\b\s+/i, "");
        sectionsHtml += `<div class="exam-q"><div><strong>${esc(qnum)}</strong> ${formatRichText(firstPart, term)}</div>${marksHtml}</div>`;
        sectionsHtml += `<div class="exam-or">OR</div>`;
        sectionsHtml += `<div class="exam-q"><div>${formatRichText(secondPart, term)}</div>${marksHtml}</div>`;
      } else {
        sectionsHtml += `<div class="exam-q"><div><strong>${esc(qnum)}</strong> ${formatRichText(stem, term)}</div>${marksHtml}</div>`;
      }
      let sqHtml = "";
      if (subqs.length) {
        sqHtml = `<div class="exam-sq-col">` + subqs.map(sq =>
          `<div class="exam-sq"><div><strong>${esc(sq.label || "")}</strong> ${formatRichText(sq.text || "", term)}</div>${sq.marks ? `<span class="exam-marks">${esc(sq.marks)}</span>` : ""}</div>`
        ).join("") + `</div>`;
      }
      const tblHtml = q.table_markdown ? `<div class="exam-tbl-col">${renderMdTable(q.table_markdown, term)}</div>` : "";
      sectionsHtml += (sqHtml && tblHtml)
        ? `<div class="exam-q-split">${sqHtml}${tblHtml}</div>`
        : sqHtml + (q.table_markdown ? `<div class="exam-table-wrap">${renderMdTable(q.table_markdown, term)}</div>` : "");
      (q.figures || []).forEach(fg => {
        if (!fg || !fg.path) return;
        const fp = fg.path.startsWith("data/") ? fg.path : "data/" + fg.path;
        sectionsHtml += `<figure class="exam-figure"><img src="${encodePath(fp)}" alt="${esc(fg.caption || "Diagram from original scan")}" loading="lazy">${fg.caption ? `<figcaption>${esc(fg.caption)}</figcaption>` : ""}</figure>`;
      });
    });
    sectionsHtml += "</div>";
  });
  let diagHtml = "";
  (doc.unplaced_figures || []).forEach(fg => {
    if (!fg || !fg.path) return;
    const fp = fg.path.startsWith("data/") ? fg.path : "data/" + fg.path;
    diagHtml += `<figure class="exam-figure"><img src="${encodePath(fp)}" alt="${esc(fg.caption || "Diagram from original scan")}" loading="lazy">${fg.caption ? `<figcaption>${esc(fg.caption)}</figcaption>` : ""}</figure>`;
  });
  if (doc.has_diagrams && (doc.diagram_notes || []).length) {
    diagHtml += `<div style="margin-top:16px;padding:10px 14px;background:#FFFBEB;border:1px solid #FDE68A;border-radius:8px;font-family:var(--font-sans);font-size:12.5px;color:#78350F;"><strong>Figure / Diagram in Original Scan:</strong> ${esc(doc.diagram_notes.join("; "))}</div>`;
  }
  const integ = doc.integrity || {};
  if (integ.warnings && integ.warnings.length) {
    diagHtml += `<div style="margin-top:10px;padding:10px 14px;background:#FFFBEB;border:1px solid #FDE68A;border-radius:8px;font-family:var(--font-sans);font-size:12.5px;color:#78350F;"><strong>Scan Completeness / Integrity Alert:</strong> ${esc(integ.warnings.join("; "))}</div>`;
  }
  if (integ.header_errata && integ.header_errata.length) {
    diagHtml += `<div style="margin-top:10px;padding:10px 14px;background:var(--md-primary-container);border-radius:8px;font-family:var(--font-sans);font-size:12.5px;color:var(--md-on-primary-container);"><strong>Scan Errata / Pen Correction:</strong> ${esc(integ.header_errata.join("; "))}</div>`;
  }
  return `<article class="exam-sheet">
    <div class="exam-sheet-head">
      <img class="exam-sheet-crest" src="${CREST_URI}" alt="Doon University Crest">
      <div class="exam-uni">${esc(doc.university || "DOON UNIVERSITY, DEHRADUN")}</div>
      ${cleanExam ? `<div class="exam-meta-line">${esc(cleanExam)}</div>` : ""}
      ${doc.academic_year ? `<div class="exam-meta-line">${esc(doc.academic_year)}</div>` : ""}
      ${cleanDept ? `<div class="exam-meta-line">${esc(cleanDept)}</div>` : ""}
      ${cleanProg ? `<div class="exam-meta-line">${esc(cleanProg)}</div>` : ""}
      ${courseLine ? `<div class="exam-course-line">${esc(courseLine)}</div>` : ""}
    </div>
    <div class="exam-rule">
      <span>${cleanTime ? "Time Allowed: " + esc(cleanTime) : ""}</span>
      <span>${cleanMarks ? "Maximum Marks: " + esc(cleanMarks) : ""}</span>
    </div>
    ${instHtml}
    ${sectionsHtml}
    ${diagHtml}
  </article>`;
}

function getQuery() { return el("qTop").value || el("qInput").value || ""; }
function setQuery(v, sourceEl) {
  const qi = el("qInput"), qt = el("qTop");
  if (qi && qi !== sourceEl && qi.value !== v) qi.value = v;
  if (qt && qt !== sourceEl && qt.value !== v) qt.value = v;
  el("clearTopBtn").hidden = !v.trim();
}
function showScreen(name) {
  const changed = el(name + "View").hidden;
  el("homeView").hidden = name !== "home";
  el("browseView").hidden = name !== "browse";
  el("readerView").hidden = name !== "reader";
  if (changed) window.scrollTo({ top: 0, behavior: "instant" });
}

let isApplyingHistory = false;
function syncHistory(push = true) {
  if (isApplyingHistory) return;
  const p = new URLSearchParams();
  if (currentCat !== "01_Question_Papers (PYQs)") p.set("cat", currentCat);
  if (currentDept) p.set("dept", currentDept);
  if (onlyOCR) p.set("ocr", "1");
  if (onlySaved) p.set("saved", "1");
  const q = getQuery().trim();
  if (q) p.set("q", q);
  if (selectedItem) p.set("paper", selectedItem.path);
  const hash = p.toString() ? "#" + p.toString() : location.pathname + location.search;
  if (location.hash === (p.toString() ? "#" + p.toString() : "")) return;
  try {
    if (push) history.pushState(null, "", hash);
    else history.replaceState(null, "", hash);
  } catch (_) {}
}

function applyHashRoute() {
  isApplyingHistory = true;
  try {
    const p = new URLSearchParams((location.hash || "").replace(/^#/, ""));
    currentCat = p.get("cat") || "01_Question_Papers (PYQs)";
    currentDept = p.get("dept") || "";
    onlyOCR = p.get("ocr") === "1";
    onlySaved = p.get("saved") === "1";
    setQuery(p.get("q") || "");
    updateSavedBadge();
    const paperPath = p.get("paper");
    if (paperPath) {
      const found = DATA.find(r => r.path === paperPath);
      if (found) { openReader(found); return; }
    }
    selectedItem = null;
    el("scanContainer").innerHTML = "";
    if (currentDept || onlyOCR || onlySaved || getQuery().trim()) {
      showScreen("browse"); populateFilters(); renderList();
    } else {
      renderHome();
    }
  } finally {
    isApplyingHistory = false;
  }
}
function updateSavedBadge() {
  document.querySelectorAll(".js-saved-count").forEach(n => { n.textContent = savedPaths.size; });
  document.querySelectorAll(".js-saved-btn").forEach(b => b.setAttribute("aria-pressed", onlySaved ? "true" : "false"));
}

function renderHome() {
  showScreen("home");
  const cats = [
    ["01_Question_Papers (PYQs)", "Question Papers"],
    ["02_Syllabus", "Syllabus"],
    ["03_Dissertations_and_Publications", "Dissertations"],
    ["04_EBooks_Journals_and_Constitution", "E-Books"],
    ["05_University_News_Reports_and_Misc", "News & Misc"]
  ];
  el("catSeg").innerHTML = cats.map(([k, lbl]) =>
    `<button class="cat-pill" type="button" data-cat="${esc(k)}" aria-pressed="${currentCat === k}">${esc(lbl)}</button>`
  ).join("");
  el("catSeg").querySelectorAll("[data-cat]").forEach(b => {
    b.onclick = () => { currentCat = b.dataset.cat; showAllDepts = false; renderHome(); };
  });

  const catItems = DATA.filter(r => r.c === currentCat);
  const depts = {};
  catItems.forEach(r => { depts[r.d] = (depts[r.d] || 0) + 1; });
  const deptNames = Object.keys(depts).sort();
  el("heroSub").textContent = `Search ${catItems.length.toLocaleString()} items across ${deptNames.length} sections.`;

  const ocrRows = currentCat === "01_Question_Papers (PYQs)" ? catItems.filter(r => getOcrEntry(r)).slice(0, 3) : [];
  el("spotlightBlock").hidden = !ocrRows.length;
  if (ocrRows.length) {
    el("spotGrid").innerHTML = ocrRows.map((r, i) => `
      <button class="spot-card" type="button" data-spot="${i}">
        <div class="spot-title">${esc(r.t)}</div>
        <div class="spot-meta">
          <span>${esc(r.code || "PYQ")} · ${esc((r.s || "").replace(/^Semester\s+0?/i, "Sem "))}</span>
          <span class="ocr-tag">OCR</span>
        </div>
      </button>
    `).join("");
    el("spotGrid").querySelectorAll("[data-spot]").forEach(btn => {
      btn.onclick = () => openReader(ocrRows[Number(btn.dataset.spot)]);
    });
  }

  const visDepts = showAllDepts ? deptNames : deptNames.slice(0, 9);
  el("allDeptsToggle").hidden = deptNames.length <= 9;
  el("allDeptsToggle").textContent = showAllDepts ? "Show fewer" : `Show all ${deptNames.length}`;
  el("deptGrid").innerHTML = visDepts.map(d => `
    <button class="dept-card" type="button" data-dept="${esc(d)}">
      <span class="dept-name">${esc(d.replace(/^(?:Department of |School of )/, ""))}</span>
      <span class="dept-count">${depts[d]}</span>
    </button>
  `).join("");
  el("deptGrid").querySelectorAll("[data-dept]").forEach(btn => {
    btn.onclick = () => { currentDept = btn.dataset.dept; onlySaved = false; currentPage = 0; showScreen("browse"); populateFilters(); renderList(); syncHistory(true); };
  });
}

function populateFilters() {
  const base = DATA.filter(r => onlySaved ? savedPaths.has(r.path) : (r.c === currentCat && (!currentDept || r.d === currentDept)));
  const sems = [...new Set(base.map(r => r.s).filter(Boolean))].sort();
  const progs = [...new Set(base.map(r => r.p).filter(Boolean))].sort();
  const years = [...new Set(base.map(r => extractYear(r.dt)).filter(Boolean))].sort().reverse();

  const prevS = el("semSel").value;
  el("semSel").innerHTML = `<option value="">All Semesters</option>` + sems.map(s => `<option value="${esc(s)}">${esc(s.replace(/^Semester\s+0?/i, "Semester "))}</option>`).join("");
  if (sems.includes(prevS)) el("semSel").value = prevS;

  const prevP = el("progSel").value;
  el("progSel").innerHTML = `<option value="">All Programs</option>` + progs.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
  if (progs.includes(prevP)) el("progSel").value = prevP;

  const prevY = el("yearSel").value;
  el("yearSel").innerHTML = `<option value="">All Years</option>` + years.map(y => `<option value="${esc(y)}">${esc(y)}</option>`).join("");
  if (years.includes(prevY)) el("yearSel").value = prevY;
}

function getFiltered() {
  const term = getQuery().trim().toLowerCase();
  const sem = el("semSel").value;
  const prog = el("progSel").value;
  const yr = el("yearSel").value;
  const sort = el("sortSel").value;

  const res = DATA.filter(r => {
    if (onlySaved && !savedPaths.has(r.path)) return false;
    if (!onlySaved && r.c !== currentCat) return false;
    if (!onlySaved && currentDept && r.d !== currentDept) return false;
    if (sem && r.s !== sem) return false;
    if (prog && r.p !== prog) return false;
    if (yr && extractYear(r.dt) !== yr) return false;
    const ocr = getOcrEntry(r);
    if (onlyOCR && !ocr) return false;
    if (term) {
      const hay = `${r.code} ${r.t} ${r.sub} ${r.d} ${r.p} ${r.s} ${ocr ? ocr.plain_text : ""}`.toLowerCase();
      if (!hay.includes(term)) return false;
    }
    return true;
  });

  res.sort((a, b) => {
    if (sort === "code_asc") return (a.code || "ZZZ").localeCompare(b.code || "ZZZ") || a.t.localeCompare(b.t);
    if (sort === "title_asc") return a.t.localeCompare(b.t);
    if (sort === "ocr_first") {
      const ao = getOcrEntry(a) ? 0 : 1, bo = getOcrEntry(b) ? 0 : 1;
      if (ao !== bo) return ao - bo;
      return (b.dt || "").localeCompare(a.dt || "");
    }
    return (b.dt || "").localeCompare(a.dt || "");
  });
  return res;
}

function renderList() {
  const term = getQuery().trim();
  const rows = getFiltered();
  const totalPages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (currentPage >= totalPages) currentPage = totalPages - 1;
  const slice = rows.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE);

  const hasFilters = !!(term || el("semSel").value || el("progSel").value || el("yearSel").value || onlyOCR);
  el("clearFiltersBtn").hidden = !hasFilters;
  el("ocrToggle").setAttribute("aria-pressed", onlyOCR ? "true" : "false");
  el("browseTitle").textContent = onlySaved ? "Saved Papers" : (term && !currentDept ? `Results for "${term}"` : (currentDept ? currentDept.replace(/^(?:Department of |School of )/, "") : "All Documents"));
  el("statsText").textContent = `${rows.length.toLocaleString()} ${rows.length === 1 ? "item" : "items"}`;

  const list = el("paperList");
  if (!slice.length) {
    list.hidden = true; list.innerHTML = ""; el("emptyState").hidden = false; el("pager").hidden = true; return;
  }
  el("emptyState").hidden = true;
  list.hidden = false;
  el("pager").hidden = totalPages <= 1;
  el("pageInfo").textContent = `${currentPage + 1} / ${totalPages}`;
  el("prevBtn").disabled = currentPage === 0;
  el("nextBtn").disabled = currentPage >= totalPages - 1;

  list.innerHTML = slice.map((r, i) => {
    const ocr = getOcrEntry(r);
    const isSaved = savedPaths.has(r.path);
    const snip = term && ocr ? findSnippet(ocr.plain_text, term) : "";
    const metaParts = [currentDept ? "" : r.d.replace(/^(?:Department of |School of )/, ""), r.p, (r.s || "").replace(/^Semester\s+0?/i, "Sem "), extractYear(r.dt)].filter(Boolean);
    return `<div class="paper-row" role="listitem" tabindex="0" data-idx="${i}">
      <div class="paper-main">
        <div class="paper-title-line">
          <span class="paper-title">${highlight(r.t, term)}</span>
          ${ocr ? '<span class="ocr-tick" aria-label="OCR ready"></span>' : ""}
          ${r.code ? `<span class="code-tag">${highlight(r.code, term)}</span>` : ""}
        </div>
        <div class="paper-sub">${esc(metaParts.join(" · "))}</div>
        ${snip ? `<div class="paper-snippet">${highlight(snip, term)}</div>` : ""}
      </div>
      <div class="paper-right">
        ${ocr ? `<span class="ocr-tag">OCR</span>` : ""}
        <button class="star-btn ${isSaved ? "saved" : ""}" type="button" data-star="${esc(r.path)}" aria-pressed="${isSaved}" aria-label="${isSaved ? "Remove bookmark for " : "Bookmark "} ${esc(r.t)}">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${isSaved ? "M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z" : "M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2zm0 15l-5-2.18L7 18V5h10v13z"}"/></svg>
        </button>
      </div>
    </div>`;
  }).join("");

  const rowEls = [...list.querySelectorAll(".paper-row")];
  rowEls.forEach((rowEl, idx) => {
    rowEl.onclick = e => { if (!e.target.closest("[data-star]")) openReader(slice[idx]); };
    rowEl.onkeydown = e => {
      if (e.key === "Enter" || e.key === " ") {
        if (!e.target.closest("[data-star]")) { e.preventDefault(); openReader(slice[idx]); }
      } else if (e.key === "ArrowDown" && rowEls[idx + 1]) { e.preventDefault(); rowEls[idx + 1].focus(); }
      else if (e.key === "ArrowUp" && rowEls[idx - 1]) { e.preventDefault(); rowEls[idx - 1].focus(); }
    };
  });
  list.querySelectorAll("[data-star]").forEach(btn => {
    btn.onclick = e => {
      e.stopPropagation();
      const p = btn.dataset.star;
      if (savedPaths.has(p)) savedPaths.delete(p); else savedPaths.add(p);
      localStorage.setItem("du_pyq_saved", JSON.stringify([...savedPaths]));
      updateSavedBadge();
      renderList();
    };
  });
}

function setViewMode(mode) {
  if (window.innerWidth <= 640 && mode === "split") mode = selectedItem && getOcrEntry(selectedItem) ? "clean" : "scan";
  viewMode = mode;
  const body = el("inspBody");
  body.classList.remove("mode-clean", "mode-scan", "mode-split");
  body.classList.add("mode-" + mode);
  el("viewSeg").querySelectorAll(".seg-btn").forEach(b => {
    const on = b.dataset.mode === mode;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
}

function openReader(item) {
  selectedItem = item;
  showScreen("reader");
  syncHistory(true);

  const rawUrl = encodePath(item.path.startsWith("data/") ? item.path : "data/" + item.path);
  el("inspTitle").textContent = (item.code ? `${item.code} · ` : "") + item.t;
  el("inspMeta").textContent = [item.d.replace(/^(?:Department of |School of )/, ""), item.p, (item.s || "").replace(/^Semester\s+0?/i, "Sem "), item.dt].filter(Boolean).join(" · ");
  el("openRawLink").href = rawUrl;
  const isSaved = savedPaths.has(item.path);
  el("readerStarBtn").classList.toggle("saved", isSaved);
  el("readerStarBtn").setAttribute("aria-pressed", isSaved ? "true" : "false");

  const scanBox = el("scanContainer");
  if (item.ext === "pdf") {
    scanBox.innerHTML = `<div class="mobile-pdf-banner"><span>Tap to view PDF full screen:</span><a class="pill-btn primary" href="${rawUrl}" target="_blank" rel="noopener">Open PDF</a></div><iframe class="pdf-frame" src="${rawUrl}" title="Original PDF scan"></iframe>`;
  } else if (item.ext === "jpg" || item.ext === "jpeg" || item.ext === "png") {
    scanBox.innerHTML = `<img class="img-scan" src="${rawUrl}" alt="${esc(item.t)}">`;
  } else {
    scanBox.innerHTML = `<div class="ocr-empty"><h2>${esc(item.ext.toUpperCase())} File</h2><p>Inline preview is unavailable for .${esc(item.ext)} files.</p><a class="pill-btn primary" href="${rawUrl}" download>Download</a></div>`;
  }

  const ocr = getOcrEntry(item);
  if (ocr && ocr.doc) {
    el("segClean").hidden = false;
    el("segSplit").hidden = window.innerWidth <= 640;
    el("copyBtn").hidden = false;
    el("printBtn").hidden = false;
    el("reportOcrBtn").hidden = false;
    el("ocrContent").innerHTML = renderCleanPaperHtml(ocr.doc, getQuery().trim());
    setViewMode(window.innerWidth <= 960 ? "clean" : (viewMode === "scan" ? "clean" : viewMode));
  } else {
    el("segClean").hidden = item.ext !== "pdf" || !isLiveServer;
    el("segSplit").hidden = true;
    el("copyBtn").hidden = true;
    el("printBtn").hidden = true;
    el("reportOcrBtn").hidden = true;
    if (item.ext === "pdf" && isLiveServer) {
      el("ocrContent").innerHTML = `<div class="ocr-empty">
        <h2>Clean OCR not generated yet</h2>
        <p>Run Vision-OCR locally with Qwen 3.5 to transcribe this paper with the Doon University crest.</p>
        <button class="pill-btn primary" id="runOcrNowBtn" type="button">Generate Clean Paper</button>
        <div class="ocr-progress" id="ocrProgressBox" hidden>
          <div class="ocr-prog-top">
            <span id="ocrProgStage">Starting Vision-OCR...</span>
            <span class="ocr-prog-stats" id="ocrProgStats">0% · 0.0s</span>
          </div>
          <div class="ocr-prog-track" id="ocrProgTrack" role="progressbar" aria-label="Vision-OCR transcription progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
            <div class="ocr-prog-fill" id="ocrProgFill"></div>
          </div>
          <div class="ocr-prog-msg" id="ocrProgMsg" aria-live="polite">Initializing pipeline...</div>
          <div class="ocr-steps">
            <span class="ocr-step" id="ocrStepScan">1. Scan PDF</span>
            <span class="ocr-step" id="ocrStepOcr">2. Vision OCR</span>
            <span class="ocr-step" id="ocrStepFormat">3. Format Sheet</span>
          </div>
        </div>
      </div>`;
      el("runOcrNowBtn").onclick = () => runOnDemandOCR(item);
      if (activeOcrJobs.has(item.path)) {
        syncOcrProgressUI(item.path);
        setViewMode("clean");
      } else {
        setViewMode("scan");
      }
    } else {
      el("ocrContent").innerHTML = "";
      setViewMode("scan");
    }
  }
}

const activeOcrJobs = new Map();

function syncOcrProgressUI(path) {
  const job = activeOcrJobs.get(path);
  if (!job || !selectedItem || selectedItem.path !== path) return;
  const btn = el("runOcrNowBtn");
  const box = el("ocrProgressBox");
  if (!box) return;
  if (btn) {
    btn.disabled = true;
    btn.textContent = job.error ? "Retry Clean Paper" : "Transcribing with Vision-OCR...";
    if (job.error) btn.disabled = false;
  }
  box.hidden = false;
  const elapsed = ((Date.now() - job.startedAt) / 1000).toFixed(1);
  const pct = Math.max(0, Math.min(100, Math.round(job.percent || 0)));
  el("ocrProgStage").textContent = job.stageLabel || "Working...";
  el("ocrProgStats").textContent = `${pct}% · ${elapsed}s`;
  el("ocrProgTrack").setAttribute("aria-valuenow", String(pct));
  el("ocrProgFill").style.width = `${pct}%`;
  el("ocrProgMsg").textContent = job.message || "";

  const st = job.stage || "starting";
  const sScan = el("ocrStepScan");
  const sOcr = el("ocrStepOcr");
  const sFmt = el("ocrStepFormat");
  if (sScan && sOcr && sFmt) {
    sScan.className = "ocr-step " + (["extracting", "starting", "queued"].includes(st) ? "active" : "done");
    sOcr.className = "ocr-step " + (["pages_ready", "transcribing", "retrying", "page_done"].includes(st) ? "active" : (["rendering", "indexing", "done"].includes(st) ? "done" : ""));
    sFmt.className = "ocr-step " + (["rendering", "indexing"].includes(st) ? "active" : (st === "done" ? "done" : ""));
  }
}

function applyOcrProgressEvent(path, evt) {
  const job = activeOcrJobs.get(path);
  if (!job) return;
  if (typeof evt.percent === "number") job.percent = evt.percent;
  if (evt.stage) job.stage = evt.stage;
  if (evt.message) job.message = evt.message;
  if (evt.stage === "queued") job.stageLabel = "Queued";
  else if (evt.stage === "starting" || evt.stage === "extracting") job.stageLabel = "Preparing Scan";
  else if (evt.stage === "pages_ready" || evt.stage === "transcribing" || evt.stage === "retrying" || evt.stage === "page_done") {
    job.stageLabel = evt.total_pages ? `Page ${Math.max(1, evt.page || 1)} of ${evt.total_pages}` : "Running Vision-OCR";
  } else if (evt.stage === "rendering" || evt.stage === "indexing") {
    job.stageLabel = "Finalizing Clean Sheet";
  } else if (evt.type === "done") {
    job.stage = "done";
    job.percent = 100;
    job.stageLabel = "Complete";
    job.message = "Vision-OCR complete. Rendering paper...";
  }
  syncOcrProgressUI(path);
}

async function runOnDemandOCR(item) {
  if (activeOcrJobs.has(item.path) && !activeOcrJobs.get(item.path).error) return;
  const job = {
    startedAt: Date.now(),
    percent: 2,
    stage: "starting",
    stageLabel: "Connecting",
    message: "Contacting local Vision-OCR server...",
    error: null,
  };
  activeOcrJobs.set(item.path, job);
  setViewMode("clean");
  syncOcrProgressUI(item.path);
  const ticker = setInterval(() => syncOcrProgressUI(item.path), 100);

  try {
    const resp = await fetch("/api/ocr/run?stream=1", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: item.path, stream: true })
    });
    const ctype = (resp.headers.get("content-type") || "").toLowerCase();
    let finalData = null;

    if (ctype.includes("ndjson") && resp.body) {
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) continue;
          const evt = JSON.parse(line);
          if (evt.type === "error") throw new Error(evt.error || "OCR failed");
          applyOcrProgressEvent(item.path, evt);
          if (evt.type === "done") finalData = evt;
        }
      }
      if (buf.trim()) {
        const evt = JSON.parse(buf.trim());
        if (evt.type === "error") throw new Error(evt.error || "OCR failed");
        applyOcrProgressEvent(item.path, evt);
        if (evt.type === "done") finalData = evt;
      }
    } else {
      const data = await resp.json();
      if (!resp.ok || !data.entry) throw new Error(data.error || "OCR failed");
      finalData = data;
    }

    if (!finalData || !finalData.entry) throw new Error("OCR returned no paper data");
    const norm = item.path.startsWith("data/") ? item.path.slice(5) : item.path;
    OCR_INDEX[norm] = finalData.entry;
    if (typeof finalData.ocr_count === "number") {
      document.querySelectorAll(".js-server-label").forEach(l => { l.textContent = `${finalData.ocr_count} OCR`; });
    }
    activeOcrJobs.delete(item.path);
    showToast("Clean OCR paper ready!");
    if (selectedItem && selectedItem.path === item.path) {
      openReader(item);
    }
  } catch (err) {
    job.error = err.message;
    job.stageLabel = "Failed";
    job.message = err.message;
    syncOcrProgressUI(item.path);
    showToast("OCR error: " + err.message);
  } finally {
    clearInterval(ticker);
  }
}

el("backHomeBtn").onclick = () => { selectedItem = null; onlySaved = false; currentDept = ""; setQuery(""); updateSavedBadge(); renderHome(); syncHistory(true); };
el("allDeptsToggle").onclick = () => { showAllDepts = !showAllDepts; renderHome(); };
el("viewAllOcrBtn").onclick = () => { onlyOCR = true; currentDept = ""; showScreen("browse"); populateFilters(); renderList(); syncHistory(true); };
document.querySelectorAll(".js-saved-btn").forEach(btn => {
  btn.onclick = () => {
    onlySaved = !onlySaved; updateSavedBadge();
    if (onlySaved) { showScreen("browse"); populateFilters(); renderList(); }
    else renderHome();
    syncHistory(true);
  };
});

let searchTimer = null;
function focusInputWithCaret(target, selStart, selEnd) {
  if (!target) return;
  target.focus({ preventScroll: true });
  try {
    const len = target.value.length;
    const s = typeof selStart === "number" ? Math.min(selStart, len) : len;
    const e = typeof selEnd === "number" ? Math.min(selEnd, len) : s;
    target.setSelectionRange(s, e);
  } catch (_) {}
}
function applySearch(val, sourceEl) {
  const q = val.trim();
  const active = document.activeElement;
  const wasHomeFocused = active === el("qInput");
  const wasBrowseFocused = active === el("qTop");
  const selStart = active && typeof active.selectionStart === "number" ? active.selectionStart : null;
  const selEnd = active && typeof active.selectionEnd === "number" ? active.selectionEnd : selStart;
  if (!q && !currentDept && !onlySaved && !onlyOCR) {
    const wasBrowseOpen = !el("browseView").hidden;
    renderHome();
    syncHistory(false);
    if (wasBrowseOpen && (wasBrowseFocused || sourceEl === el("clearTopBtn"))) {
      focusInputWithCaret(el("qInput"), selStart, selEnd);
    }
    return;
  }
  const wasHomeOpen = !el("homeView").hidden;
  showScreen("browse"); populateFilters(); currentPage = 0; renderList(); syncHistory(false);
  if (wasHomeOpen && wasHomeFocused) {
    focusInputWithCaret(el("qTop"), selStart, selEnd);
  }
}
function onSearchInput(val, sourceEl) {
  setQuery(val, sourceEl);
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => applySearch(val, sourceEl), 100);
}
el("qInput").addEventListener("input", e => onSearchInput(e.target.value, e.target));
el("qTop").addEventListener("input", e => onSearchInput(e.target.value, e.target));
el("clearTopBtn").onclick = () => {
  clearTimeout(searchTimer);
  setQuery("");
  applySearch("", el("clearTopBtn"));
  if (!el("browseView").hidden) el("qTop").focus({ preventScroll: true });
};

el("ocrToggle").onclick = () => { onlyOCR = !onlyOCR; currentPage = 0; renderList(); };
el("moreBtn").onclick = () => { const open = el("morePanel").hidden; el("morePanel").hidden = !open; el("moreBtn").setAttribute("aria-expanded", open ? "true" : "false"); };
[el("semSel"), el("progSel"), el("yearSel"), el("sortSel")].forEach(s => s.addEventListener("change", () => { currentPage = 0; renderList(); }));
function resetFilters() { setQuery(""); el("semSel").value = ""; el("progSel").value = ""; el("yearSel").value = ""; onlyOCR = false; currentPage = 0; renderList(); }
el("clearFiltersBtn").onclick = resetFilters;
el("emptyResetBtn").onclick = resetFilters;
el("prevBtn").onclick = () => { if (currentPage > 0) { currentPage--; window.scrollTo(0,0); renderList(); } };
el("nextBtn").onclick = () => { currentPage++; window.scrollTo(0,0); renderList(); };

el("closeReaderBtn").onclick = () => { selectedItem = null; el("scanContainer").innerHTML = ""; showScreen("browse"); renderList(); syncHistory(true); };
el("viewSeg").querySelectorAll(".seg-btn").forEach(b => b.onclick = () => setViewMode(b.dataset.mode));
el("readerStarBtn").onclick = () => {
  if (!selectedItem) return;
  const p = selectedItem.path;
  if (savedPaths.has(p)) savedPaths.delete(p); else savedPaths.add(p);
  localStorage.setItem("du_pyq_saved", JSON.stringify([...savedPaths]));
  const isSaved = savedPaths.has(p);
  el("readerStarBtn").classList.toggle("saved", isSaved);
  el("readerStarBtn").setAttribute("aria-pressed", isSaved ? "true" : "false");
  updateSavedBadge(); showToast(isSaved ? "Saved" : "Removed");
};
el("copyBtn").onclick = async () => {
  const ocr = selectedItem && getOcrEntry(selectedItem);
  if (!ocr) return;
  await navigator.clipboard.writeText(ocr.plain_text || "");
  showToast("Copied question text");
};
el("printBtn").onclick = () => {
  const ocr = selectedItem && getOcrEntry(selectedItem);
  if (!ocr || !ocr.html_path) return;
  const p = ocr.html_path.startsWith("data/") ? ocr.html_path : "data/" + ocr.html_path;
  const w = window.open(encodePath(p), "_blank");
  if (w) setTimeout(() => w.print(), 450);
};
el("reportOcrBtn").onclick = () => el("reportModal").showModal();
el("repCancelBtn").onclick = () => el("reportModal").close();
el("reportModal").onclick = e => { if (e.target === el("reportModal")) el("reportModal").close(); };
el("reportForm").onsubmit = async e => {
  e.preventDefault();
  if (!selectedItem) return;
  const btn = el("repSubmitBtn");
  const cat = el("repCategory").value;
  const notes = el("repNotes").value.trim();
  btn.disabled = true; btn.textContent = "Submitting...";
  try {
    if (isLiveServer) {
      const resp = await fetch("/api/ocr/report", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: selectedItem.path, title: selectedItem.t, category: cat, notes, requestReocr: true })
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.error || "Report failed");
      el("reportModal").close();
      el("repNotes").value = "";
      showToast("Issue saved & queued for review!");
    } else {
      const url = "https://github.com/chandranshB/doon-university-pyqs/issues/new?template=ocr-report.yml"
        + "&title=" + encodeURIComponent(`[OCR Bug] ${selectedItem.code ? selectedItem.code + " · " : ""}${selectedItem.t}`)
        + "&paper_path=" + encodeURIComponent(selectedItem.path)
        + "&category=" + encodeURIComponent(cat)
        + "&details=" + encodeURIComponent(notes);
      el("reportModal").close();
      window.open(url, "_blank", "noopener");
    }
  } catch (err) {
    showToast("Report error: " + err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Submit Report";
  }
};

function syncThemeBtn() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  const path = dark
    ? '<path d="M12 7c-2.76 0-5 2.24-5 5s2.24 5 5 5 5-2.24 5-5-2.24-5-5-5zM2 13h2c.55 0 1-.45 1-1s-.45-1-1-1H2c-.55 0-1 .45-1 1s.45 1 1 1zm18 0h2c.55 0 1-.45 1-1s-.45-1-1-1h-2c-.55 0-1 .45-1 1s.45 1 1 1zM11 2v2c0 .55.45 1 1 1s1-.45 1-1V2c0-.55-.45-1-1-1s-1 .45-1 1zm0 18v2c0 .55.45 1 1 1s1-.45 1-1v-2c0-.55-.45-1-1-1s-1 .45-1 1zM5.99 4.58a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0s.39-1.03 0-1.41L5.99 4.58zm12.37 12.37a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0a.996.996 0 0 0 0-1.41l-1.06-1.06zm1.06-10.96a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06zM7.05 18.36a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06z"/>'
    : '<path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/>';
  document.querySelectorAll(".js-theme-btn").forEach(b => b.setAttribute("aria-pressed", dark ? "true" : "false"));
  document.querySelectorAll(".js-theme-icon").forEach(ic => { ic.innerHTML = path; });
}
syncThemeBtn();
document.querySelectorAll(".js-theme-btn").forEach(btn => {
  btn.onclick = () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("du_pyq_theme", next);
    syncThemeBtn();
  };
});

document.addEventListener("keydown", e => {
  const activeSearch = el("homeView").hidden ? el("qTop") : el("qInput");
  if (e.key === "/" && document.activeElement !== el("qInput") && document.activeElement !== el("qTop")) {
    e.preventDefault(); activeSearch.focus();
  } else if (e.key === "Escape" && selectedItem) {
    el("closeReaderBtn").click();
  }
});

async function checkServer() {
  if (location.protocol === "file:") return;
  try {
    const res = await fetch("/api/health");
    if (res.ok) {
      isLiveServer = true;
      const info = await res.json();
      document.querySelectorAll(".js-server-pill").forEach(p => { p.hidden = false; });
      document.querySelectorAll(".js-server-label").forEach(l => { l.textContent = `${info.ocr_count} OCR`; });
      const idxRes = await fetch("/api/ocr/index");
      if (idxRes.ok) { OCR_INDEX = await idxRes.json(); if (!el("homeView").hidden) renderHome(); }
    }
  } catch (_) {}
}

window.addEventListener("popstate", applyHashRoute);
window.addEventListener("hashchange", applyHashRoute);
updateSavedBadge();
if (location.hash) applyHashRoute();
else renderHome();
checkServer();
</script>
</body>
</html>
"""


def main() -> None:
    rows = load_rows()
    html_out = HTML_TEMPLATE.replace("__DATA_JSON__", json.dumps(rows, ensure_ascii=False))
    html_out = html_out.replace("__CREST_URI__", crest_uri())
    OUT_HTML.write_text(html_out, encoding="utf-8")
    print(f"Built {OUT_HTML} ({len(rows)} records, {OUT_HTML.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
