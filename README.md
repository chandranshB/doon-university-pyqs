# Doon University PYQs Archive & Vision-OCR Pipeline

A complete, self-contained digital archive, resumable **Qwen 3.5 Vision-OCR** pipeline, and ultra-lightweight **Material Design 3** web portal for Doon University Previous Year Question Papers (PYQs).

## Project Structure

```text
├── .github/workflows/
│   ├── ocr-cron.yml          # Resumable scheduled OCR cronjob (every 3h)
│   ├── pages-deploy.yml      # Builds _site/ and deploys to GitHub Pages
│   └── ci.yml                # Automated unit & archive integrity tests
├── assets/
│   └── doon_university_crest.png
├── config/
│   └── project.json          # Centralized project configuration
├── data/
│   ├── 01_Question_Papers (PYQs)/   # 2,289 archived PYQ files (~530 MB)
│   ├── 02_Syllabus/                 # Local-only (gitignored for Pages 1 GB limit)
│   ├── 03_Dissertations_and_Publications/   # Local-only (gitignored)
│   ├── 04_EBooks_Journals_and_Constitution/ # Local-only (gitignored)
│   ├── 05_University_News_Reports_and_Misc/ # Local-only (gitignored)
│   ├── ocr_data/
│   │   ├── ocr_state.json    # Atomic checkpoint ledger for resumable OCR
│   │   ├── ocr_index.json    # Combined search & metadata index
│   │   ├── ocr_index.js      # Offline file:// index bundle
│   │   ├── papers/           # Structured JSON per transcribed paper
│   │   └── html/             # Printable A4 crest-headed HTML sheets
│   ├── INDEX.csv             # Canonical catalog of all 3,729 archived files
│   └── .scraper_state.json   # DSpace scraper checkpoint state
├── scripts/
│   ├── scrape_pyqs.py        # Multi-threaded DSpace repository archiver
│   ├── organize_archive.py   # Category normalizer & duplicate cleaner
│   ├── verify_completeness.py# Checks archive against live repository handles
│   ├── ocr_pipeline.py       # Resumable Vision-OCR engine (Ollama / Gemini / OpenAI-compat)
│   ├── build_site.py         # Builds lightweight sharded static site into _site/
│   ├── build_archive.py      # Compiles offline Browse_Archive.html fallback
│   └── serve_archive.py      # Local dev server with live on-demand OCR
├── tests/
│   └── test_pipeline.py      # Unit & archive integrity test suite
├── Browse_Archive.html       # Offline single-file browser (double-click ready)
├── Start_Archive.bat         # Windows launcher for local server + live OCR
├── DESIGN.md                 # Material Design 3 design system specification
└── PRODUCT.md                # Product specification
```

## Quick Start (Local)

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Launch the local archive server + on-demand Vision OCR UI
python scripts/serve_archive.py
# Or double-click Start_Archive.bat on Windows
```

## Resumable Vision-OCR Pipeline

Every processed paper is atomically recorded in `data/ocr_data/ocr_state.json` (with PDF SHA-256 hash, retry count, and model metadata). Interrupted runs resume cleanly from the next pending paper.

```powershell
# Check completion progress across all 22 departments
python scripts/ocr_pipeline.py --status

# Process priority department (Computer Science) locally using Ollama qwen3.5:4b
python scripts/ocr_pipeline.py --dept "Department of Computer Science"

# Process any remaining papers within a 45-minute time budget
python scripts/ocr_pipeline.py --max-minutes 45

# Re-render printable HTML sheets from cached JSON without re-running OCR
python scripts/ocr_pipeline.py --rerender-html

# Run automated test suite
python -m unittest discover -s tests -v
```

### Supported Vision Backends
- **`ollama` (default):** Local GPU (e.g. RTX 4050) or Linux CPU in CI (`PYQ_OCR_MODEL=qwen3.5:4b`).
- **`gemini`:** Set `GEMINI_API_KEY` for high-speed batch OCR in GitHub Actions.
- **`openai-compat`:** Set `OCR_API_BASE` + `OCR_API_KEY` (DashScope Qwen-VL, OpenRouter, Together, vLLM).

## GitHub Actions Cronjob & Pages Deployment

1. **Automated OCR Cron (`.github/workflows/ocr-cron.yml`)**:
   - Wakes up every 3 hours (`0 */3 * * *`) or on manual dispatch.
   - **Runner Note:** Defaults to `ubuntu-latest` (4 vCPU, 16 GB RAM, Ollama `qwen3.5:4b` cached) rather than `macos-latest` because GitHub-hosted macOS VMs lack Metal GPU passthrough and offer less RAM. For maximum speed, either:
     - Set repository variable `OCR_RUNNER = self-hosted` and register your Windows/RTX 4050 PC as a GitHub Actions runner, **or**
     - Set repository secret `GEMINI_API_KEY` / `OCR_API_KEY` for cloud Vision inference on `ubuntu-latest`.
   - Safely stops before timeout (`--max-minutes 35`), commits `data/ocr_data/`, and triggers GitHub Pages redeployment.

2. **GitHub Pages Deployment (`.github/workflows/pages-deploy.yml`)**:
   - Builds the sharded static site (`python scripts/build_site.py --out _site` — ~31 KB gzipped core shell + lazy per-department JSON shards) and publishes via `actions/deploy-pages@v4`.
   - Hosts `01_Question_Papers (PYQs)` + `ocr_data` (~532 MB total, 0 files > 50 MB), staying well under GitHub Pages' 1 GB site limit.

### Publishing to GitHub
```powershell
git init -b main
git add .
git commit -m "Organize Doon University PYQs archive, OCR pipeline, and CI/CD"
gh repo create chandranshB/doon-university-pyqs --public --source=. --remote=origin --push
```
Then enable **Settings → Pages → Source: GitHub Actions** in your repository settings.
