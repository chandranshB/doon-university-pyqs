"""Build the ultra-lightweight, Apple/Google-calm sharded GitHub Pages site.

Outputs into: W:/Downloads/Doon_University_PYQs/_site/ (or --out <dir>)
Design philosophy:
  - Radical progressive disclosure: serene search-first Home -> clean centered paper list -> distraction-free Paper Reader
  - ~30 KB gzipped core shell + lazy per-department JSON shards
  - WCAG AA/AAA accessibility, keyboard navigation, 44px touch targets, Light & Dark tonal themes
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT = ROOT / "_site"
WEB_DIR = ROOT / "web"
INDEX_CSV = DATA_DIR / "INDEX.csv"
OCR_PAPERS_DIR = DATA_DIR / "ocr_data" / "papers"
OCR_HTML_DIR = DATA_DIR / "ocr_data" / "html"
OCR_FIGURES_DIR = DATA_DIR / "ocr_data" / "figures"
CREST_SRC = ROOT / "assets" / "doon_university_crest.png"
FAVICON_SRC = ROOT / "assets" / "favicon.png"

CODE_RE = re.compile(r"\b([A-Z]{2,5}[\s\-]?\d{2,4}[A-Z]?)\b")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "general"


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


def hardlink_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.stat().st_size == src.stat().st_size:
            return
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def sync_tree(src_root: Path, dst_root: Path) -> int:
    count = 0
    for fp in src_root.rglob("*"):
        if fp.is_file():
            rel = fp.relative_to(src_root)
            hardlink_or_copy(fp, dst_root / rel)
            count += 1
    return count


def build_data() -> dict:
    ledger = DATA_DIR / "ocr_data" / "ocr_state.json"
    records = json.loads(ledger.read_text(encoding="utf-8"))["papers"] if ledger.exists() else {}
    ocr_by_path: dict[str, dict] = {}
    ocr_search: dict[str, str] = {}
    if OCR_PAPERS_DIR.exists():
        for jf in sorted(OCR_PAPERS_DIR.glob("*.json")):
            doc = json.loads(jf.read_text(encoding="utf-8"))
            src_path = (doc.get("source_path") or "").replace("\\", "/")
            if not src_path:
                continue
            record = records.get(src_path, {})
            if record.get("status") == "failed":
                continue
            expected = record.get("sha256")
            source = DATA_DIR / src_path
            if expected and (not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()[:16] != expected):
                continue
            fid = doc.get("id") or jf.stem
            ocr_by_path[src_path] = {"id": fid}
            ocr_search[fid] = doc.get("plain_text") or ""

    rows: list[dict] = []
    with INDEX_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("category") or "").strip() != "01_Question_Papers (PYQs)":
                continue
            raw_path = (r.get("local_path") or "").replace("\\", "/")
            path = raw_path[5:] if raw_path.startswith("data/") else raw_path
            title = (r.get("title") or "").strip()
            sub = (r.get("subjects") or "").strip()
            dept = (r.get("department") or "").strip() or "General"
            prog = (r.get("program_or_sub") or "").strip()
            sem = (r.get("semester") or "").strip()
            dt = (r.get("date") or "").strip()
            sz = int(r.get("size_bytes") or 0)
            ext = Path(path).suffix.lower().lstrip(".") or "pdf"
            ocr_meta = ocr_by_path.get(path)
            pid = hashlib.sha1(path.encode("utf-8")).hexdigest()[:10]
            rows.append(
                {
                    "id": pid,
                    "d": dept,
                    "dSlug": slugify(dept),
                    "p": prog,
                    "s": sem,
                    "t": title,
                    "dt": dt,
                    "sub": sub,
                    "sz": sz,
                    "path": path,
                    "code": extract_code(title, sub, path),
                    "ext": ext,
                    "oid": ocr_meta["id"] if ocr_meta else "",
                }
            )

    data_dir = OUT / "data"
    depts_dir = data_dir / "depts"
    depts_dir.mkdir(parents=True, exist_ok=True)

    by_dept: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_dept[row["d"]].append(row)

    dept_list = []
    for dept_name in sorted(by_dept.keys()):
        items = by_dept[dept_name]
        slug = slugify(dept_name)
        ocr_cnt = sum(1 for x in items if x["oid"])
        dept_list.append(
            {
                "name": dept_name,
                "slug": slug,
                "count": len(items),
                "ocrCount": ocr_cnt,
            }
        )
        (depts_dir / f"{slug}.json").write_text(
            json.dumps(items, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    manifest = {
        "total": len(rows),
        "ocrTotal": sum(1 for x in rows if x["oid"]),
        "departments": dept_list,
    }
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    dept_to_idx = {d["name"]: i for i, d in enumerate(dept_list)}
    compact_rows = [
        [
            dept_to_idx[r["d"]],
            r["p"],
            r["s"],
            r["t"],
            r["dt"],
            r["sub"],
            r["sz"],
            r["path"],
            r["code"],
            r["ext"],
            r["oid"],
        ]
        for r in rows
    ]
    (data_dir / "all_pyqs.json").write_text(
        json.dumps(compact_rows, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (data_dir / "ocr_search.json").write_text(
        json.dumps(ocr_search, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return manifest, rows, ocr_search


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#22488A">
<meta name="description" content="Doon University Previous Year Question Papers — Fast, calm, accessible exam archive.">
<title>Doon University PYQs</title>
<link rel="icon" type="image/png" href="assets/doon_university_crest.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&display=swap" rel="stylesheet" media="print" onload="this.media='all'">
<noscript><link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&display=swap" rel="stylesheet"></noscript>
<script>
(function(){var t=localStorage.getItem("du_pyq_theme");if(t==="dark"||(!t&&matchMedia("(prefers-color-scheme:dark)").matches))document.documentElement.setAttribute("data-theme","dark");})();
</script>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<a class="skip-link" href="#qInput">Skip to search</a>

<main class="stage" id="stage">
  <!-- VIEW 1: SERENE SEARCH-FIRST HOME -->
  <section class="home-view" id="homeView" aria-label="Archive Home">
    <div class="home-corner-bar">
      <button class="pill-btn subtle js-saved-btn" id="savedBtnHome" type="button" aria-pressed="false">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
        <span class="saved-label">Saved</span>
        <span class="saved-count js-saved-count">0</span>
      </button>
      <button class="icon-circle js-theme-btn" id="themeBtnHome" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
        <svg class="icon js-theme-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
      </button>
    </div>

    <div class="hero">
      <img class="hero-crest" src="assets/doon_university_crest.png" alt="Doon University Crest" width="68" height="68">
      <h1 class="hero-title">Question Paper Archive</h1>
      <p class="hero-sub" id="heroSub">Search 2,357 past exam papers across 22 departments.</p>

      <div class="search-pill hero-search">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>
        <label class="sr-only" for="qInput">Search course code, subject, or question text</label>
        <input id="qInput" type="search" placeholder="Try CSS-101, Discrete Mathematics, or a question..." autocomplete="off">
        <kbd class="kbd-hint" aria-hidden="true">/</kbd>
      </div>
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
        <h2 class="block-title">Browse by department</h2>
        <button class="text-btn" id="allDeptsToggle" type="button">Show all 22</button>
      </div>
      <div class="dept-grid" id="deptGrid"></div>
    </div>
  </section>

  <!-- VIEW 2: CALM CENTERED PAPER LIST -->
  <section class="browse-view" id="browseView" hidden aria-label="Question papers">
    <div class="browse-head">
      <button class="pill-btn subtle" id="backHomeBtn" type="button">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z"/></svg>
        <span>Home</span>
      </button>
      <div class="browse-title-wrap">
        <h1 class="browse-title" id="browseTitle">All Papers</h1>
        <p class="browse-sub" id="statsText" aria-live="polite"></p>
      </div>
      <div class="view-actions">
        <button class="pill-btn subtle js-saved-btn" id="savedBtnBrowse" type="button" aria-pressed="false">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
          <span class="saved-label">Saved</span>
          <span class="saved-count js-saved-count">0</span>
        </button>
        <button class="icon-circle js-theme-btn" id="themeBtnBrowse" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
          <svg class="icon js-theme-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
        </button>
      </div>
    </div>

    <div class="search-pill compact">
      <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>
      <label class="sr-only" for="qTop">Search question papers</label>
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
      <select class="clean-select" id="sortSel" aria-label="Sort papers">
        <option value="date_desc">Newest First</option>
        <option value="code_asc">Course Code</option>
        <option value="title_asc">Title A–Z</option>
        <option value="ocr_first">OCR Ready First</option>
      </select>
    </div>

    <div class="paper-list" id="paperList" role="list"></div>

    <div class="empty-state" id="emptyState" hidden>
      <h2>No matching papers</h2>
      <p>Try a different keyword or reset your filters.</p>
      <button class="pill-btn primary" id="emptyResetBtn" type="button">Show all papers</button>
    </div>

    <nav class="pager" id="pager" aria-label="Pages" hidden>
      <button class="pill-btn subtle" id="prevBtn" type="button">Previous</button>
      <span class="pager-info" id="pageInfo"></span>
      <button class="pill-btn subtle" id="nextBtn" type="button">Next</button>
    </nav>
  </section>

  <!-- VIEW 3: DISTRACTION-FREE PAPER READER -->
  <section class="reader-view" id="readerView" hidden aria-label="Question paper reader">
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
          <button class="seg-btn" type="button" role="tab" aria-selected="false" data-mode="clean" id="segClean">OCR draft</button>
          <button class="seg-btn" type="button" role="tab" aria-selected="false" data-mode="split" id="segSplit">Side by Side</button>
          <button class="seg-btn active" type="button" role="tab" aria-selected="true" data-mode="scan" id="segScan">Original PDF</button>
        </div>
        <button class="icon-circle" id="readerStarBtn" type="button" aria-label="Bookmark this paper" aria-pressed="false">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2z"/></svg>
        </button>
        <button class="pill-btn subtle" id="copyBtn" type="button">Copy</button>
        <button class="pill-btn subtle" id="printBtn" type="button">Print</button>
        <a class="pill-btn primary" id="openRawLink" target="_blank" rel="noopener">Open PDF</a>
        <button class="icon-circle js-theme-btn" id="themeBtnReader" type="button" aria-label="Switch light or dark theme" aria-pressed="false">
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
<script src="app.js" defer></script>
</body>
</html>
"""

STYLES_CSS = """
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
body {
  font-family: var(--font-sans);
  background: var(--md-surface);
  color: var(--md-on-surface);
  -webkit-font-smoothing: antialiased;
  line-height: 1.45;
}
::selection { background: var(--md-primary-container); color: var(--md-on-primary-container); }
*:focus-visible { outline: 2px solid var(--md-primary); outline-offset: 2px; }
[hidden] { display: none !important; }

.sr-only {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
}
.skip-link {
  position: fixed; top: -60px; left: 16px; z-index: 100;
  background: var(--md-primary); color: var(--md-on-primary);
  padding: 10px 18px; border-radius: 999px; font-weight: 600; text-decoration: none;
}
.skip-link:focus { top: 14px; }
.icon { width: 18px; height: 18px; fill: currentColor; flex-shrink: 0; }

/* Context-Aware Corner / View Bars (No global top navbar) */
.home-corner-bar { display: flex; justify-content: flex-end; align-items: center; gap: 8px; }
.view-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }

.pill-btn {
  min-height: 40px; padding: 0 15px; border-radius: 999px; border: 1px solid var(--md-outline-variant);
  background: var(--md-surface-container-lowest); color: var(--md-on-surface);
  font-family: inherit; font-size: 13.5px; font-weight: 600; text-decoration: none;
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  cursor: pointer; white-space: nowrap; flex-shrink: 0; transition: background-color 130ms ease, border-color 130ms ease;
}
.pill-btn:hover { background: var(--md-state-hover); }
.pill-btn:disabled { opacity: 0.42; cursor: not-allowed; }
.pill-btn.subtle { background: var(--md-surface-container-low); border-color: transparent; }
.pill-btn.primary { background: var(--md-primary); color: var(--md-on-primary); border-color: transparent; }
.pill-btn.primary:hover { filter: brightness(1.07); }
.pill-btn.toggle[aria-pressed="true"] {
  background: var(--md-tertiary-container); color: var(--md-on-tertiary-container); border-color: transparent;
}
.saved-count {
  font-size: 12px; font-variant-numeric: tabular-nums;
  padding: 1px 7px; border-radius: 999px; background: var(--md-surface-container-high);
}
.pill-btn[aria-pressed="true"] .saved-count { background: var(--md-primary); color: var(--md-on-primary); }

.icon-circle {
  width: 42px; height: 42px; min-width: 42px; border-radius: 50%;
  border: 1px solid var(--md-outline-variant); background: var(--md-surface-container-lowest);
  color: var(--md-on-surface); display: inline-grid; place-items: center; cursor: pointer; flex-shrink: 0;
}
.icon-circle:hover { background: var(--md-state-hover); }
.icon-circle.saved { color: #D97706; border-color: #D97706; }

.text-btn {
  border: none; background: transparent; color: var(--md-primary); font-family: inherit;
  font-size: 13.5px; font-weight: 600; cursor: pointer; padding: 6px 10px; border-radius: 8px;
}
.text-btn:hover { background: var(--md-state-hover); }

.search-pill {
  width: 100%; min-height: 54px; border-radius: 999px;
  background: var(--md-surface-container-lowest);
  border: 1px solid var(--md-outline-variant);
  box-shadow: var(--md-elev-1);
  display: flex; align-items: center; gap: 12px; padding: 6px 18px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.search-pill.compact { min-height: 42px; padding: 4px 14px; box-shadow: none; background: var(--md-surface-container-low); }
.search-pill:focus-within { border-color: var(--md-primary); box-shadow: var(--md-elev-2); background: var(--md-surface-container-lowest); }
.search-pill input {
  flex: 1; min-width: 0; border: none; background: transparent; color: var(--md-on-surface);
  font-family: inherit; font-size: 15px; outline: none;
}
.search-pill.compact input { font-size: 14px; }
.search-pill input::placeholder { color: var(--md-on-surface-variant); }
.clear-btn {
  width: 32px; height: 32px; border-radius: 50%; border: none; background: transparent;
  color: var(--md-on-surface-variant); display: inline-grid; place-items: center; cursor: pointer;
}
.clear-btn:hover { background: var(--md-state-hover); }
.kbd-hint {
  font-family: var(--font-mono); font-size: 11px; padding: 2px 7px; border-radius: 6px;
  background: var(--md-surface-container-low); color: var(--md-on-surface-variant); border: 1px solid var(--md-outline-variant);
}

/* Main Stage */
.stage { max-width: 1180px; margin: 0 auto; padding: 18px 20px 64px; }

/* View 1: Serene Home */
.home-view { max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 36px; padding-top: 4px; }
.hero { text-align: center; display: flex; flex-direction: column; align-items: center; gap: 12px; }
.hero-crest { width: 68px; height: 68px; border-radius: 50%; background: #FFFFFF; padding: 5px; box-shadow: var(--md-elev-1); }
.hero-title { margin: 4px 0 0; font-size: clamp(1.75rem, 3.2vw, 2.25rem); font-weight: 700; letter-spacing: -0.025em; line-height: 1.15; }
.hero-sub { margin: 0 0 10px; font-size: 15.5px; color: var(--md-on-surface-variant); }
.hero-search { max-width: 600px; }

.home-block { display: flex; flex-direction: column; gap: 14px; }
.block-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.block-title { margin: 0; font-size: 15px; font-weight: 600; color: var(--md-on-surface-variant); }

.spot-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.spot-card {
  background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant);
  border-radius: 16px; padding: 16px; text-align: left; cursor: pointer; font-family: inherit;
  color: var(--md-on-surface); display: flex; flex-direction: column; gap: 8px;
  transition: border-color 140ms ease, box-shadow 140ms ease, transform 140ms ease;
}
.spot-card:hover { border-color: var(--md-primary); box-shadow: var(--md-elev-1); transform: translateY(-1px); }
.spot-title { font-size: 14.5px; font-weight: 600; line-height: 1.35; }
.spot-meta { font-size: 12.5px; color: var(--md-on-surface-variant); display: flex; align-items: center; justify-content: space-between; gap: 8px; }

.dept-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; }
.dept-card {
  background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant);
  border-radius: 14px; padding: 14px 16px; text-align: left; cursor: pointer; font-family: inherit;
  color: var(--md-on-surface); display: flex; align-items: center; justify-content: space-between; gap: 10px;
  min-height: 54px; transition: background-color 130ms ease, border-color 130ms ease;
}
.dept-card:hover { background: var(--md-surface-container-low); border-color: var(--md-primary); }
.dept-name { font-size: 14px; font-weight: 600; line-height: 1.3; }
.dept-count { font-size: 12.5px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; white-space: nowrap; }

/* View 2: Calm Centered Paper List */
.browse-view { max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.browse-head { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.browse-title-wrap { min-width: 0; flex: 1; }
.browse-title { margin: 0; font-size: 22px; font-weight: 700; letter-spacing: -0.015em; line-height: 1.25; }
.browse-sub { margin: 2px 0 0; font-size: 13.5px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; }

.controls-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.clean-select {
  height: 40px; border-radius: 999px; border: 1px solid var(--md-outline-variant);
  background: var(--md-surface-container-lowest); color: var(--md-on-surface);
  font-family: inherit; font-size: 13.5px; font-weight: 500; padding: 0 14px; cursor: pointer; max-width: 240px;
}
.more-panel {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  padding: 12px 14px; background: var(--md-surface-container-low); border-radius: 16px;
}

.paper-list {
  background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant);
  border-radius: 18px; overflow: hidden; box-shadow: var(--md-elev-1);
}
.paper-row {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  padding: 15px 18px; border-bottom: 1px solid var(--md-surface-container-high);
  cursor: pointer; transition: background-color 110ms ease;
}
.paper-row:last-child { border-bottom: none; }
.paper-row:hover { background: var(--md-state-hover); }
.paper-main { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 4px; }
.paper-title-line { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.paper-title { font-size: 15px; font-weight: 600; color: var(--md-on-surface); line-height: 1.35; }
.paper-sub { font-size: 13px; color: var(--md-on-surface-variant); }
.paper-snippet {
  margin-top: 4px; font-size: 12.5px; color: var(--md-on-tertiary-container);
  background: var(--md-tertiary-container); padding: 4px 9px; border-radius: 8px; display: inline-block; max-width: 100%;
}
.paper-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.code-tag {
  font-family: var(--font-mono); font-size: 11.5px; font-weight: 700;
  color: var(--md-on-surface-variant); background: var(--md-surface-container-low);
  padding: 2px 7px; border-radius: 6px;
}
.ocr-tag {
  font-size: 11.5px; font-weight: 700; padding: 3px 9px; border-radius: 999px;
  background: var(--md-tertiary-container); color: var(--md-on-tertiary-container); white-space: nowrap;
}
.star-btn {
  width: 38px; height: 38px; border-radius: 50%; border: none; background: transparent;
  color: var(--md-on-surface-variant); display: inline-grid; place-items: center; cursor: pointer;
}
.star-btn:hover { background: var(--md-state-hover); color: var(--md-primary); }
.star-btn.saved { color: #D97706; }
mark { background: #FDE047; color: #111827; border-radius: 2px; padding: 0 2px; }

.pager { display: flex; align-items: center; justify-content: center; gap: 16px; padding-top: 8px; }
.pager-info { font-size: 13px; color: var(--md-on-surface-variant); font-variant-numeric: tabular-nums; }

.empty-state {
  text-align: center; padding: 56px 24px; background: var(--md-surface-container-lowest);
  border: 1px solid var(--md-outline-variant); border-radius: 18px;
}
.empty-state h2 { margin: 0 0 6px; font-size: 18px; }
.empty-state p { margin: 0 0 18px; color: var(--md-on-surface-variant); font-size: 14px; }

/* View 3: Distraction-Free Paper Reader */
.reader-view { display: flex; flex-direction: column; gap: 16px; }
.reader-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
  padding-bottom: 14px; border-bottom: 1px solid var(--md-outline-variant);
}
.reader-meta-head { flex: 1; min-width: 200px; }
.reader-title { margin: 0; font-size: 18px; font-weight: 700; line-height: 1.3; }
.reader-sub { margin: 2px 0 0; font-size: 13px; color: var(--md-on-surface-variant); }
.reader-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.seg-group { display: inline-flex; background: var(--md-surface-container); padding: 3px; border-radius: 999px; gap: 2px; }
.seg-btn {
  min-height: 34px; border: none; background: transparent; color: var(--md-on-surface-variant);
  font-family: inherit; font-size: 12.5px; font-weight: 600; padding: 0 13px; border-radius: 999px; cursor: pointer;
}
.seg-btn.active { background: var(--md-surface-container-lowest); color: var(--md-primary); box-shadow: var(--md-elev-1); }

.reader-body { display: grid; gap: 18px; align-items: start; }
.reader-body.mode-clean { grid-template-columns: 1fr; }
.reader-body.mode-clean .scan-pane { display: none; }
.reader-body.mode-scan { grid-template-columns: 1fr; }
.reader-body.mode-scan .ocr-pane { display: none; }
.reader-body.mode-split { grid-template-columns: 1fr 1fr; }

.scan-pane {
  background: var(--md-surface-container-lowest); border: 1px solid var(--md-outline-variant);
  border-radius: 16px; overflow: hidden; height: 76vh; min-height: 460px; display: flex; flex-direction: column;
}
.pdf-frame { width: 100%; height: 100%; border: none; flex: 1; background: #525659; }
.img-scan { max-width: 100%; max-height: 100%; object-fit: contain; margin: auto; }
.mobile-pdf-banner {
  display: none; padding: 10px 14px; background: var(--md-surface-container-low);
  border-bottom: 1px solid var(--md-outline-variant); justify-content: space-between; align-items: center; gap: 10px; font-size: 13px;
}

.exam-sheet {
  background: #FFFFFF; color: #111827; font-family: var(--font-serif);
  padding: 36px 40px; border-radius: 14px; border: 1px solid var(--md-outline-variant);
  box-shadow: var(--md-elev-1); max-width: 760px; margin: 0 auto; line-height: 1.55;
}
.exam-sheet-head { text-align: center; margin-bottom: 12px; }
.exam-sheet-crest { width: 68px; height: auto; display: block; margin: 0 auto 8px; }
.exam-uni { font-size: 15.5px; font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; }
.exam-meta-line { font-size: 13.5px; font-weight: 600; color: #1F2937; margin-top: 2px; }
.exam-course-line { font-size: 14px; font-weight: 700; color: #0F172A; margin-top: 6px; }
.exam-rule {
  display: flex; justify-content: space-between; border-top: 1.5px solid #111827; border-bottom: 1px solid #CBD5E1;
  padding: 7px 0; margin: 12px 0 16px; font-size: 13px; font-style: italic; font-weight: 600; gap: 12px; flex-wrap: wrap;
}
.exam-sec-head { text-align: center; font-size: 14px; font-weight: 700; margin: 18px 0 4px; }
.exam-sec-sub { text-align: center; font-size: 13px; font-weight: 700; margin-bottom: 6px; }
.exam-sec-inst { text-align: center; font-size: 12.5px; font-style: italic; color: #475569; margin-bottom: 8px; }
.exam-q { display: flex; justify-content: space-between; gap: 14px; font-size: 13.5px; margin: 7px 0; }
.exam-sq { display: flex; justify-content: space-between; gap: 14px; font-size: 13px; margin: 4px 0 4px 22px; }
.exam-marks { font-weight: 600; white-space: nowrap; font-variant-numeric: tabular-nums; }
.exam-table { border-collapse: collapse; margin: 8px 0 10px 22px; max-width: calc(100% - 22px); font-size: 13px; font-variant-numeric: tabular-nums; display: block; overflow-x: auto; }
.exam-table th, .exam-table td { border: 1px solid #475569; padding: 4px 10px; text-align: left; }
.exam-table th { background: #F1F5F9; font-weight: 700; }
.exam-q-split { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; margin: 6px 0 10px; flex-wrap: wrap; }
.exam-sq-col { flex: 1; min-width: 190px; }
.exam-tbl-col { flex-shrink: 1; max-width: 100%; overflow-x: auto; }
.exam-tbl-col .exam-table { margin: 0; max-width: 100%; }
.reader-body.mode-split .exam-sheet { padding: 24px 22px; }
.reader-body.mode-split .exam-table th,
.reader-body.mode-split .exam-table td { padding: 3px 6px; font-size: 11.5px; }
.exam-or { text-align: center; font-weight: 700; font-size: 13px; margin: 7px 0; letter-spacing: 0.06em; }
.math-inline { font-style: italic; }

.ocr-empty {
  text-align: center; padding: 48px 24px; background: var(--md-surface-container-lowest);
  border: 1px solid var(--md-outline-variant); border-radius: 16px; color: var(--md-on-surface-variant);
}
.ocr-empty h2 { margin: 0 0 6px; font-size: 17px; color: var(--md-on-surface); }
.ocr-empty p { margin: 0 0 18px; font-size: 14px; }

.toast {
  position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%) translateY(80px);
  background: #141820; color: #F7F9FC; padding: 10px 18px; border-radius: 999px;
  font-size: 13px; font-weight: 500; box-shadow: var(--md-elev-2); transition: transform 180ms ease; z-index: 90; pointer-events: none;
}
.toast.show { transform: translateX(-50%) translateY(0); }

@media (max-width: 960px) {
  .reader-body.mode-split { grid-template-columns: 1fr; }
  .spot-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .topbar-inner { padding: 8px 12px; gap: 8px; }
  .brand-name { display: none; }
  .saved-label { display: none; }
  .stage { padding: 16px 14px 48px; }
  .home-view { padding-top: 12px; gap: 28px; }
  .kbd-hint { display: none; }
  .dept-grid { grid-template-columns: 1fr; }
  .paper-row { padding: 14px; }
  .exam-sheet { padding: 20px 16px; }
  .exam-sq { margin-left: 10px; }
  .mobile-pdf-banner { display: flex; }
  #segSplit { display: none; }
  .pill-btn, .clean-select, .seg-btn { min-height: 40px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition-duration: 0.01ms !important; animation-duration: 0.01ms !important; }
}
"""

APP_JS = r"""
const el = id => document.getElementById(id);
const esc = s => String(s || "").replace(/[&<>"]/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;" }[c]));
const encodePath = p => String(p || "").split("/").map(encodeURIComponent).join("/");

let manifest = { total: 0, ocrTotal: 0, departments: [] };
let allRowsCache = null;
let deptCache = new Map();
let ocrSearchMap = {};
let ocrPaperCache = new Map();
let currentRows = [];
let currentDept = "";
let onlyOCR = false;
let onlySaved = false;
let showAllDepts = false;
let currentPage = 0;
const PAGE_SIZE = 50;
let selectedItem = null;
let viewMode = "scan";
let savedPaths = new Set(JSON.parse(localStorage.getItem("du_pyq_saved") || "[]"));
let loadGen = 0;

function showToast(msg) {
  const t = el("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._tid);
  showToast._tid = setTimeout(() => t.classList.remove("show"), 2400);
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
    .filter(l => l.includes("|") && !/^[\|\s:-]+$/.test(l))
    .map(l => l.replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim()));
  if (!rows.length) return `<pre>${esc(md)}</pre>`;
  const maxCols = Math.max(...rows.map(r => r.length));
  const firstNumeric = /^\d+$/.test((rows[0][0] || "").trim());
  let out = `<table class="exam-table">`;
  rows.forEach((r, rIdx) => {
    const tag = (rIdx === 0 && !firstNumeric) ? "th" : "td";
    out += "<tr>";
    r.forEach((cell, cIdx) => {
      const colspan = (cIdx === r.length - 1 && r.length < maxCols) ? (maxCols - r.length + 1) : 1;
      out += `<${tag}${colspan > 1 ? ` colspan="${colspan}"` : ""}>${formatRichText(cell, term)}</${tag}>`;
    });
    out += "</tr>";
  });
  return out + "</table>";
}

function renderCleanPaperHtml(doc, term) {
  const cleanTime = (doc.time_allowed || "").replace(/^time\s*allowed\s*[:\-]?\s*/i, "");
  const cleanMarks = (doc.max_marks || "").replace(/^(?:maximum|max\.?)\s*marks\s*[:\-]?\s*/i, "");
  const cleanCode = (doc.course_code || "").replace(/[-:\s]+$/, "");
  const courseLine = [cleanCode, doc.course_title].filter(Boolean).join(" — ");
  let sectionsHtml = "";
  (doc.sections || []).forEach(sec => {
    sectionsHtml += "<div>";
    if (sec.heading) sectionsHtml += `<div class="exam-sec-head">${formatRichText(sec.heading, term)}</div>`;
    if (sec.subheading) sectionsHtml += `<div class="exam-sec-sub">${formatRichText(sec.subheading, term)}</div>`;
    if (sec.instructions) sectionsHtml += `<div class="exam-sec-inst">${formatRichText(sec.instructions, term)}</div>`;
    (sec.questions || []).forEach(q => {
      const subqs = q.subquestions || [];
      const stem = cleanStem(q.text || "", subqs);
      const marksHtml = q.marks ? `<span class="exam-marks">${esc(q.marks)}</span>` : "";
      if (/\bOR\s+Q?\d+/i.test(stem)) {
        const splitIdx = stem.search(/\s+\bOR\b\s+Q?\d+/i);
        const firstPart = stem.slice(0, splitIdx);
        const secondPart = stem.slice(splitIdx).replace(/^\s+\bOR\b\s+/i, "");
        sectionsHtml += `<div class="exam-q"><div><strong>${esc(q.num || "")}</strong> ${formatRichText(firstPart, term)}</div>${marksHtml}</div>`;
        sectionsHtml += `<div class="exam-or">OR</div>`;
        sectionsHtml += `<div class="exam-q"><div>${formatRichText(secondPart, term)}</div>${marksHtml}</div>`;
      } else {
        sectionsHtml += `<div class="exam-q"><div><strong>${esc(q.num || "")}</strong> ${formatRichText(stem, term)}</div>${marksHtml}</div>`;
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
        : sqHtml + (q.table_markdown ? renderMdTable(q.table_markdown, term) : "");
    });
    sectionsHtml += "</div>";
  });

  const diagHtml = doc.has_diagrams && (doc.diagram_notes || []).length
    ? `<div style="margin-top:16px;padding:10px 14px;background:#FFFBEB;border:1px solid #FDE68A;border-radius:8px;font-family:var(--font-sans);font-size:12.5px;color:#78350F;"><strong>Figure / Diagram in Original Scan:</strong> ${esc(doc.diagram_notes.join("; "))}</div>`
    : "";

  return `<article class="exam-sheet">
    <div class="exam-sheet-head">
      <img class="exam-sheet-crest" src="assets/doon_university_crest.png" alt="Doon University Crest">
      <div class="exam-uni">${esc(doc.university || "DOON UNIVERSITY, DEHRADUN")}</div>
      ${doc.exam_title ? `<div class="exam-meta-line">${esc(doc.exam_title)}</div>` : ""}
      ${doc.academic_year ? `<div class="exam-meta-line">${esc(doc.academic_year)}</div>` : ""}
      ${doc.school_department ? `<div class="exam-meta-line">${esc(doc.school_department)}</div>` : ""}
      ${doc.program ? `<div class="exam-meta-line">${esc(doc.program)}</div>` : ""}
      ${courseLine ? `<div class="exam-course-line">${esc(courseLine)}</div>` : ""}
    </div>
    <div class="exam-rule">
      <span>${cleanTime ? "Time Allowed: " + esc(cleanTime) : ""}</span>
      <span>${cleanMarks ? "Maximum Marks: " + esc(cleanMarks) : ""}</span>
    </div>
    ${sectionsHtml}
    ${diagHtml}
  </article>`;
}

function getQuery() { return el("qTop").value || el("qInput").value || ""; }
function setQuery(v) {
  el("qInput").value = v;
  el("qTop").value = v;
  el("clearTopBtn").hidden = !v.trim();
}

function showScreen(name) {
  el("homeView").hidden = name !== "home";
  el("browseView").hidden = name !== "browse";
  el("readerView").hidden = name !== "reader";
  window.scrollTo({ top: 0, behavior: "instant" });
}

function updateSavedBadge() {
  document.querySelectorAll(".js-saved-count").forEach(n => { n.textContent = savedPaths.size; });
  document.querySelectorAll(".js-saved-btn").forEach(b => b.setAttribute("aria-pressed", onlySaved ? "true" : "false"));
}

function renderHome() {
  showScreen("home");
  const list = showAllDepts ? manifest.departments : manifest.departments.slice(0, 9);
  el("allDeptsToggle").textContent = showAllDepts ? "Show fewer" : `Show all ${manifest.departments.length}`;
  el("deptGrid").innerHTML = list.map(d => `
    <button class="dept-card" type="button" data-dept="${esc(d.name)}" data-slug="${esc(d.slug)}">
      <span class="dept-name">${esc(d.name.replace(/^(?:Department of |School of )/, ""))}</span>
      <span class="dept-count">${d.count}</span>
    </button>
  `).join("");
  el("deptGrid").querySelectorAll("[data-dept]").forEach(btn => {
    btn.onclick = () => openDepartment(btn.dataset.dept, btn.dataset.slug);
  });
}

async function ensureAllRows() {
  if (allRowsCache) return allRowsCache;
  const res = await fetch("data/all_pyqs.json");
  if (!res.ok) throw new Error("Failed to load archive index");
  const raw = await res.json();
  const depts = manifest.departments;
  allRowsCache = raw.map(a => ({
    d: depts[a[0]] ? depts[a[0]].name : "General",
    p: a[1], s: a[2], t: a[3], dt: a[4], sub: a[5],
    sz: a[6], path: a[7], code: a[8], ext: a[9], oid: a[10]
  }));
  return allRowsCache;
}

async function loadSpotlight() {
  const cs = manifest.departments.find(d => d.ocrCount > 0);
  if (!cs) return;
  try {
    const res = await fetch(`data/depts/${encodeURIComponent(cs.slug)}.json`);
    if (!res.ok) return;
    const rows = await res.json();
    deptCache.set(cs.slug, rows);
    const featured = rows.filter(r => r.oid).slice(0, 3);
    if (!featured.length) return;
    el("spotlightBlock").hidden = false;
    el("spotGrid").innerHTML = featured.map((r, i) => `
      <button class="spot-card" type="button" data-spot="${i}">
        <div class="spot-title">${esc(r.t)}</div>
        <div class="spot-meta">
          <span>${esc(r.code || "PYQ")} · ${esc((r.s || "").replace(/^Semester\s+0?/i, "Sem "))}</span>
          <span class="ocr-tag">OCR</span>
        </div>
      </button>
    `).join("");
    el("spotGrid").querySelectorAll("[data-spot]").forEach(btn => {
      btn.onclick = () => { currentRows = rows; openReader(featured[Number(btn.dataset.spot)]); };
    });
  } catch (_) {}
}

async function openDepartment(deptName, slug) {
  const gen = ++loadGen;
  onlySaved = false;
  currentDept = deptName;
  currentPage = 0;
  updateSavedBadge();
  showScreen("browse");
  el("browseTitle").textContent = deptName ? deptName.replace(/^(?:Department of |School of )/, "") : "All Papers";
  el("statsText").textContent = "Loading...";

  try {
    let rows;
    if (!deptName) rows = await ensureAllRows();
    else if (deptCache.has(slug)) rows = deptCache.get(slug);
    else {
      const res = await fetch(`data/depts/${encodeURIComponent(slug)}.json`);
      if (!res.ok) throw new Error("Failed to load department");
      rows = await res.json();
      deptCache.set(slug, rows);
    }
    if (gen !== loadGen) return;
    currentRows = rows;
    populateFilters();
    renderList();
    syncHash();
  } catch (err) {
    if (gen !== loadGen) return;
    el("statsText").textContent = "Could not load papers: " + err.message;
  }
}

function populateFilters() {
  const base = onlySaved ? currentRows.filter(r => savedPaths.has(r.path)) : currentRows;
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

  const res = currentRows.filter(r => {
    if (onlySaved && !savedPaths.has(r.path)) return false;
    if (sem && r.s !== sem) return false;
    if (prog && r.p !== prog) return false;
    if (yr && extractYear(r.dt) !== yr) return false;
    if (onlyOCR && !r.oid) return false;
    if (term) {
      const ocrText = r.oid && ocrSearchMap[r.oid] ? ocrSearchMap[r.oid] : "";
      const hay = `${r.code} ${r.t} ${r.sub} ${r.d} ${r.p} ${r.s} ${ocrText}`.toLowerCase();
      if (!hay.includes(term)) return false;
    }
    return true;
  });

  res.sort((a, b) => {
    if (sort === "code_asc") return (a.code || "ZZZ").localeCompare(b.code || "ZZZ") || a.t.localeCompare(b.t);
    if (sort === "title_asc") return a.t.localeCompare(b.t);
    if (sort === "ocr_first") {
      if (!!a.oid !== !!b.oid) return a.oid ? -1 : 1;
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
  el("browseTitle").textContent = onlySaved ? "Saved Papers" : (term && !currentDept ? `Results for "${term}"` : (currentDept ? currentDept.replace(/^(?:Department of |School of )/, "") : "All Question Papers"));
  el("statsText").textContent = `${rows.length.toLocaleString()} ${rows.length === 1 ? "paper" : "papers"}`;

  const list = el("paperList");
  if (!slice.length) {
    list.hidden = true;
    list.innerHTML = "";
    el("emptyState").hidden = false;
    el("pager").hidden = true;
    return;
  }
  el("emptyState").hidden = true;
  list.hidden = false;
  el("pager").hidden = totalPages <= 1;
  el("pageInfo").textContent = `${currentPage + 1} / ${totalPages}`;
  el("prevBtn").disabled = currentPage === 0;
  el("nextBtn").disabled = currentPage >= totalPages - 1;

  list.innerHTML = slice.map((r, i) => {
    const isSaved = savedPaths.has(r.path);
    const ocrText = r.oid && ocrSearchMap[r.oid] ? ocrSearchMap[r.oid] : "";
    const snip = term && ocrText ? findSnippet(ocrText, term) : "";
    const metaParts = [
      currentDept ? "" : r.d.replace(/^(?:Department of |School of )/, ""),
      r.p,
      (r.s || "").replace(/^Semester\s+0?/i, "Sem "),
      extractYear(r.dt)
    ].filter(Boolean);
    return `<div class="paper-row" role="listitem" tabindex="0" data-idx="${i}">
      <div class="paper-main">
        <div class="paper-title-line">
          <span class="paper-title">${highlight(r.t, term)}</span>
          ${r.code ? `<span class="code-tag">${highlight(r.code, term)}</span>` : ""}
        </div>
        <div class="paper-sub">${esc(metaParts.join(" · "))}</div>
        ${snip ? `<div class="paper-snippet">${highlight(snip, term)}</div>` : ""}
      </div>
      <div class="paper-right">
        ${r.oid ? `<span class="ocr-tag">OCR</span>` : ""}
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
  if (window.innerWidth <= 640 && mode === "split") mode = selectedItem && selectedItem.oid ? "clean" : "scan";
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

async function openReader(item, skipHash) {
  selectedItem = item;
  showScreen("reader");
  window.scrollTo({ top: 0, behavior: "instant" });

  const url = encodePath(item.path);
  el("inspTitle").textContent = (item.code ? `${item.code} · ` : "") + item.t;
  el("inspMeta").textContent = [item.d.replace(/^(?:Department of |School of )/, ""), item.p, (item.s || "").replace(/^Semester\s+0?/i, "Sem "), item.dt].filter(Boolean).join(" · ");
  el("openRawLink").href = url;
  const isSaved = savedPaths.has(item.path);
  el("readerStarBtn").classList.toggle("saved", isSaved);
  el("readerStarBtn").setAttribute("aria-pressed", isSaved ? "true" : "false");

  const scanBox = el("scanContainer");
  if (item.ext === "pdf") {
    scanBox.innerHTML = `<div class="mobile-pdf-banner"><span>Tap to view PDF full screen:</span><a class="pill-btn primary" href="${url}" target="_blank" rel="noopener">Open PDF</a></div><iframe class="pdf-frame" src="${url}" title="Original PDF scan"></iframe>`;
  } else if (item.ext === "jpg" || item.ext === "jpeg" || item.ext === "png") {
    scanBox.innerHTML = `<img class="img-scan" src="${url}" alt="${esc(item.t)}">`;
  } else {
    scanBox.innerHTML = `<div class="ocr-empty"><h2>${esc(item.ext.toUpperCase())} File</h2><p>Inline preview is unavailable for .${esc(item.ext)} files.</p><a class="pill-btn primary" href="${url}" download>Download</a></div>`;
  }

  if (item.oid) {
    el("segClean").hidden = false;
    el("segSplit").hidden = window.innerWidth <= 640;
    el("copyBtn").hidden = false;
    el("printBtn").hidden = false;
    el("ocrContent").innerHTML = `<div class="ocr-empty"><p>Loading clean paper...</p></div>`;
    setViewMode("scan");
    try {
      let doc = ocrPaperCache.get(item.oid);
      if (!doc) {
        const res = await fetch(`ocr_data/papers/${encodeURIComponent(item.oid)}.json`);
        if (!res.ok) throw new Error("Failed to load OCR sheet");
        doc = await res.json();
        ocrPaperCache.set(item.oid, doc);
      }
      if (selectedItem && selectedItem.path === item.path) {
        el("ocrContent").innerHTML = renderCleanPaperHtml(doc, getQuery().trim());
      }
    } catch (err) {
      el("ocrContent").innerHTML = `<div class="ocr-empty"><h2>Could not load clean paper</h2><p>${esc(err.message)}</p></div>`;
    }
  } else {
    el("segClean").hidden = true;
    el("segSplit").hidden = true;
    el("copyBtn").hidden = true;
    el("printBtn").hidden = true;
    el("ocrContent").innerHTML = "";
    setViewMode("scan");
  }
  if (!skipHash) syncHash();
}

function syncHash() {
  const p = new URLSearchParams();
  if (currentDept) p.set("dept", currentDept);
  if (el("semSel").value) p.set("sem", el("semSel").value);
  const q = getQuery().trim();
  if (q) p.set("q", q);
  if (selectedItem) p.set("paper", selectedItem.path);
  const h = p.toString();
  history.replaceState(null, "", h ? "#" + h : location.pathname);
}

function resetFilters() {
  setQuery("");
  el("semSel").value = "";
  el("progSel").value = "";
  el("yearSel").value = "";
  onlyOCR = false;
  currentPage = 0;
  renderList();
  syncHash();
}

el("backHomeBtn").onclick = () => {
  selectedItem = null;
  if (onlySaved || !currentDept) { onlySaved = false; setQuery(""); updateSavedBadge(); renderHome(); syncHash(); }
  else { currentDept = ""; renderHome(); syncHash(); }
};
el("allDeptsToggle").onclick = () => { showAllDepts = !showAllDepts; renderHome(); };
el("viewAllOcrBtn").onclick = async () => {
  onlyOCR = true;
  await openDepartment("", "");
};
document.querySelectorAll(".js-saved-btn").forEach(btn => {
  btn.onclick = async () => {
    onlySaved = !onlySaved;
    updateSavedBadge();
    if (onlySaved) {
      currentRows = await ensureAllRows();
      populateFilters();
      showScreen("browse");
      renderList();
    } else {
      renderHome();
    }
  };
});

let searchTimer = null;
function onSearchInput(val) {
  setQuery(val);
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const q = val.trim();
    if (!q && !currentDept && !onlySaved && !onlyOCR) { renderHome(); syncHash(); return; }
    if (!currentRows.length || (!currentDept && currentRows.length < manifest.total)) {
      currentRows = await ensureAllRows();
      populateFilters();
    }
    showScreen("browse");
    currentPage = 0;
    renderList();
    syncHash();
  }, 120);
}
el("qInput").addEventListener("input", e => onSearchInput(e.target.value));
el("qTop").addEventListener("input", e => onSearchInput(e.target.value));
el("clearTopBtn").onclick = () => { onSearchInput(""); el("qTop").focus(); };

el("ocrToggle").onclick = () => { onlyOCR = !onlyOCR; currentPage = 0; renderList(); };
el("moreBtn").onclick = () => {
  const open = el("morePanel").hidden;
  el("morePanel").hidden = !open;
  el("moreBtn").setAttribute("aria-expanded", open ? "true" : "false");
};
[el("semSel"), el("progSel"), el("yearSel"), el("sortSel")].forEach(s => s.addEventListener("change", () => { currentPage = 0; renderList(); syncHash(); }));
el("clearFiltersBtn").onclick = resetFilters;
el("emptyResetBtn").onclick = resetFilters;
el("prevBtn").onclick = () => { if (currentPage > 0) { currentPage--; window.scrollTo(0, 0); renderList(); } };
el("nextBtn").onclick = () => { currentPage++; window.scrollTo(0, 0); renderList(); };

el("closeReaderBtn").onclick = () => {
  selectedItem = null;
  el("scanContainer").innerHTML = "";
  if (currentRows.length) { showScreen("browse"); renderList(); syncHash(); }
  else { renderHome(); syncHash(); }
};
el("viewSeg").querySelectorAll(".seg-btn").forEach(b => b.onclick = () => setViewMode(b.dataset.mode));
el("readerStarBtn").onclick = () => {
  if (!selectedItem) return;
  const p = selectedItem.path;
  if (savedPaths.has(p)) savedPaths.delete(p); else savedPaths.add(p);
  localStorage.setItem("du_pyq_saved", JSON.stringify([...savedPaths]));
  const isSaved = savedPaths.has(p);
  el("readerStarBtn").classList.toggle("saved", isSaved);
  el("readerStarBtn").setAttribute("aria-pressed", isSaved ? "true" : "false");
  updateSavedBadge();
  showToast(isSaved ? "Saved to your list" : "Removed from saved");
};
el("copyBtn").onclick = async () => {
  if (!selectedItem || !selectedItem.oid) return;
  const doc = ocrPaperCache.get(selectedItem.oid);
  if (!doc) return;
  await navigator.clipboard.writeText(doc.plain_text || "");
  showToast("Copied question text");
};
el("printBtn").onclick = () => {
  if (!selectedItem || !selectedItem.oid) return;
  const w = window.open(`ocr_data/html/${encodeURIComponent(selectedItem.oid)}.html`, "_blank");
  if (w) setTimeout(() => w.print(), 450);
};

function syncThemeBtn() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  const path = dark
    ? '<path d="M12 7c-2.76 0-5 2.24-5 5s2.24 5 5 5 5-2.24 5-5-2.24-5-5-5zM2 13h2c.55 0 1-.45 1-1s-.45-1-1-1H2c-.55 0-1 .45-1 1s.45 1 1 1zm18 0h2c.55 0 1-.45 1-1s-.45-1-1-1h-2c-.55 0-1 .45-1 1s.45 1 1 1zM11 2v2c0 .55.45 1 1 1s1-.45 1-1V2c0-.55-.45-1-1-1s-1 .45-1 1zm0 18v2c0 .55.45 1 1 1s1-.45 1-1v-2c0-.55-.45-1-1-1s-1 .45-1 1zM5.99 4.58a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0s.39-1.03 0-1.41L5.99 4.58zm12.37 12.37a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0a.996.996 0 0 0 0-1.41l-1.06-1.06zm1.06-10.96a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06zM7.05 18.36a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06z"/>'
    : '<path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/>';
  document.querySelectorAll(".js-theme-btn").forEach(b => b.setAttribute("aria-pressed", dark ? "true" : "false"));
  document.querySelectorAll(".js-theme-icon").forEach(i => { i.innerHTML = path; });
}
syncThemeBtn();
document.querySelectorAll(".js-theme-btn").forEach(b => {
  b.onclick = () => {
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

async function init() {
  updateSavedBadge();
  try {
    const res = await fetch("data/manifest.json");
    manifest = await res.json();
    el("heroSub").textContent = `Search ${manifest.total.toLocaleString()} past exam papers across ${manifest.departments.length} departments.`;

    const params = new URLSearchParams(location.hash.slice(1));
    const deptParam = params.get("dept") || "";
    const semParam = params.get("sem") || "";
    const qParam = params.get("q") || "";
    const paperParam = params.get("paper") || "";

    if (qParam) setQuery(qParam);
    if (deptParam || qParam || paperParam) {
      const dObj = manifest.departments.find(d => d.name === deptParam);
      await openDepartment(dObj ? dObj.name : "", dObj ? dObj.slug : "");
      if (semParam) { el("semSel").value = semParam; renderList(); }
      if (paperParam) {
        const match = currentRows.find(r => r.path === paperParam);
        if (match) openReader(match, true);
      }
    } else {
      renderHome();
      loadSpotlight();
    }

    fetch("data/ocr_search.json").then(r => r.ok ? r.json() : {}).then(m => {
      ocrSearchMap = m || {};
      if (getQuery().trim() && !el("browseView").hidden) renderList();
    }).catch(() => {});
  } catch (err) {
    el("heroSub").textContent = "Could not load archive: " + err.message;
  }
}

init();
"""

FOUR_OH_FOUR = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Redirecting — Doon University PYQs</title>
<meta http-equiv="refresh" content="0; url=./">
</head>
<body><p>Redirecting to <a href="./">Doon University PYQs</a>...</p></body>
</html>
"""

SITE_README = """# Doon University PYQs

Ultra-lightweight static web archive for Doon University Previous Year Question Papers (PYQs).
"""


def prepare_astro_assets(manifest: dict, rows: list[dict], ocr_search: dict[str, str]) -> int:
    pub_dir = WEB_DIR / "public"
    pub_data = pub_dir / "data"
    src_data = WEB_DIR / "src" / "data"
    pub_data.mkdir(parents=True, exist_ok=True)
    src_data.mkdir(parents=True, exist_ok=True)

    (pub_dir / ".nojekyll").write_text("", encoding="utf-8")
    if CREST_SRC.exists():
        hardlink_or_copy(CREST_SRC, pub_dir / "crest.png")
    if FAVICON_SRC.exists():
        hardlink_or_copy(FAVICON_SRC, pub_dir / "favicon.png")

    if OCR_PAPERS_DIR.exists():
        sync_tree(OCR_PAPERS_DIR, pub_dir / "ocr_data" / "papers")
    if OCR_HTML_DIR.exists():
        sync_tree(OCR_HTML_DIR, pub_dir / "ocr_data" / "html")
    if OCR_FIGURES_DIR.exists():
        sync_tree(OCR_FIGURES_DIR, pub_dir / "ocr_data" / "figures")

    pyq_src = DATA_DIR / "01_Question_Papers (PYQs)"
    for filename in ("questions.jsonl", "question_coverage.json"):
        bank = DATA_DIR / "ocr_data" / filename
        if bank.is_file():
            shutil.copyfile(bank, pub_data / filename)
    pyq_cnt = sync_tree(pyq_src, pub_dir / "01_Question_Papers (PYQs)")

    active_ids = {row["oid"] for row in rows if row.get("oid")}
    ocr_docs: dict[str, dict] = {}
    if OCR_PAPERS_DIR.exists():
        for jf in sorted(OCR_PAPERS_DIR.glob("*.json")):
            doc = json.loads(jf.read_text(encoding="utf-8"))
            fid = doc.get("id") or jf.stem
            if fid not in active_ids:
                continue
            ocr_docs[fid] = {
                k: doc.get(k)
                for k in (
                    "university", "exam_title", "academic_year", "school_department",
                    "program", "course_code", "course_title", "time_allowed",
                    "max_marks", "general_instructions", "sections", "corrections",
                    "integrity", "has_diagrams", "diagram_notes", "unplaced_figures", "plain_text",
                )
            }

    depts_out = [
        {
            "name": d["name"],
            "shortName": re.sub(r"^(?:Department of |School of )", "", d["name"]),
            "slug": d["slug"],
            "count": d["count"],
            "ocrCount": d["ocrCount"],
        }
        for d in manifest["departments"]
    ]
    contrib_path = DATA_DIR / "contributors.json"
    contributors_out: list[dict] = []
    if contrib_path.exists():
        try:
            raw_c = json.loads(contrib_path.read_text(encoding="utf-8")).get("contributors") or []
            for c in raw_c:
                contributors_out.append({
                    "id": c.get("id", ""),
                    "alias": c.get("alias", ""),
                    "papersCount": int(c.get("papers_count") or 0),
                    "anonymous": bool(c.get("anonymous", True)),
                    "githubCredited": bool(c.get("github_credited", False)),
                    "githubUsername": c.get("github_username", ""),
                    "lastAt": c.get("last_at", ""),
                })
        except Exception:
            pass

    prio_path = DATA_DIR / "ocr_data" / "priority_queue.json"
    prio_paths: list[str] = []
    if prio_path.exists():
        try:
            prio_paths = [r.get("path", "") for r in (json.loads(prio_path.read_text(encoding="utf-8")).get("requests") or []) if r.get("path")]
        except Exception:
            pass

    archive_payload = {
        "total": manifest["total"],
        "ocrTotal": manifest["ocrTotal"],
        "departments": depts_out,
        "papers": rows,
        "ocrDocs": ocr_docs,
        "contributors": contributors_out,
        "priorityQueue": prio_paths,
    }
    (src_data / "archive.json").write_text(
        json.dumps(archive_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (pub_data / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (pub_data / "all_pyqs.json").write_text(
        json.dumps(rows, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (pub_data / "ocr_search.json").write_text(
        json.dumps(ocr_search, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return pyq_cnt


def main() -> None:
    global OUT
    parser = argparse.ArgumentParser(description="Build lightweight Astro PYQs static site")
    parser.add_argument("--out", default=str(ROOT / "_site"), help="Output directory")
    parser.add_argument("--base", default=os.environ.get("ASTRO_BASE", "/"), help="Base URL path for GitHub Pages")
    args = parser.parse_args()
    OUT = Path(args.out).resolve()

    OUT.mkdir(parents=True, exist_ok=True)
    manifest, rows, ocr_search = build_data()
    pyq_cnt = prepare_astro_assets(manifest, rows, ocr_search)

    env = os.environ.copy()
    env["ASTRO_BASE"] = args.base
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run([npm_cmd, "run", "build"], cwd=str(WEB_DIR), env=env, check=True)
    print(f"Built Astro GitHub Pages site at: {OUT} (base={args.base})")
    print(f"  PYQ files linked: {pyq_cnt}")
    print(f"  Indexed records:  {manifest['total']} ({manifest['ocrTotal']} Vision-OCR ready)")
    for fn in ["index.html", "data/manifest.json", "data/all_pyqs.json", "data/ocr_search.json"]:
        fp = OUT / fn
        if fp.exists():
            print(f"  {fn:24s} {fp.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
