# Doon University PYQ — Previous Year Question Papers & Exam Archive

**Doon University Exam Archive** (**[doon-archive.vercel.app](https://doon-archive.vercel.app/)**) is the free, open-access archive of **2,357 Doon University Previous Year Question Papers (PYQs)** across **22 departments and schools** in Dehradun, Uttarakhand.

Students can search by course code, subject, semester, or year, read **Vision-OCR clean transcripts** side-by-side with original PDFs, bookmark papers, and contribute missing exams directly from the browser.

- **Live Exam Archive:** [https://doon-archive.vercel.app/](https://doon-archive.vercel.app/)
- **Search All Papers:** [https://doon-archive.vercel.app/browse/](https://doon-archive.vercel.app/browse/)
- **Contribute a Missing Paper:** [https://doon-archive.vercel.app/contribute/](https://doon-archive.vercel.app/contribute/)
- **Contributors Leaderboard:** [https://doon-archive.vercel.app/contributors/](https://doon-archive.vercel.app/contributors/)

---

## Quick Answers (FAQ)

### Where can I download Doon University previous year question papers (PYQs)?
Visit **[doon-archive.vercel.app](https://doon-archive.vercel.app/)**. You can browse by department or use **[Search All Papers](https://doon-archive.vercel.app/browse/)** to filter 2,357 Doon University PYQs by course code (e.g., `DUA-107`, `CSC-151`), subject name, semester, program, or academic year (e.g., `2025-26`), and download or view the original PDFs for free with no login required.

### Which Doon University departments and courses are available?
All **22 departments and schools** at Doon University are indexed, including Computer Science, Technology, Management, Economics, Chemistry, Physics, Mathematics, Biological Sciences, Environment & Natural Resources, Media & Communication Studies, English, Foreign Languages (Chinese, French, German, Japanese, Spanish), Geography, Geology, Psychology, Social Science, Design, and AECC / Value Added Courses.

### Do scanned PDFs have clean readable text?
Yes. Papers processed by the archive's **Vision-OCR pipeline** (`Qwen 3.5` / `Gemini`) display a **Clean Paper** view alongside the **Original PDF** so students can read, copy, print, and search inside question text. Any student can also click **Request Vision-OCR** on a paper page to add it to the priority transcription queue.

### How can students contribute missing Doon University question papers?
Open **[doon-archive.vercel.app/contribute/](https://doon-archive.vercel.app/contribute/)**, drop a scanned PDF, and submit. Uploads are cryptographically signed in the browser (passwordless WebCrypto ECDSA), deduplicated, and automatically verified by GitHub Actions before appearing in the archive and on the **[Contributors Leaderboard](https://doon-archive.vercel.app/contributors/)**.

---

## Browse Doon University PYQs by Department

| Department / School | Papers |
| --- | ---: |
| [AECC and Value Added Courses](https://doon-archive.vercel.app/dept/aecc-and-value-added-courses/) | 45 |
| [Department of Chemistry](https://doon-archive.vercel.app/dept/department-of-chemistry/) | 78 |
| [Department of Chinese Studies](https://doon-archive.vercel.app/dept/department-of-chinese-studies/) | 198 |
| [Department of Computer Science](https://doon-archive.vercel.app/dept/department-of-computer-science/) | 71 |
| [Department of Economics](https://doon-archive.vercel.app/dept/department-of-economics/) | 231 |
| [Department of English](https://doon-archive.vercel.app/dept/department-of-english/) | 62 |
| [Department of French and Francophone Studies](https://doon-archive.vercel.app/dept/department-of-french-and-francophone-studies/) | 55 |
| [Department of Geography](https://doon-archive.vercel.app/dept/department-of-geography/) | 17 |
| [Department of Geology](https://doon-archive.vercel.app/dept/department-of-geology/) | 17 |
| [Department of German Studies](https://doon-archive.vercel.app/dept/department-of-german-studies/) | 212 |
| [Department of Japanese Studies](https://doon-archive.vercel.app/dept/department-of-japanese-studies/) | 119 |
| [Department of Mathematics](https://doon-archive.vercel.app/dept/department-of-mathematics/) | 99 |
| [Department of Physics](https://doon-archive.vercel.app/dept/department-of-physics/) | 83 |
| [Department of Psychology](https://doon-archive.vercel.app/dept/department-of-psychology/) | 20 |
| [Department of Spanish Studies](https://doon-archive.vercel.app/dept/department-of-spanish-studies/) | 244 |
| [School of Biological Sciences](https://doon-archive.vercel.app/dept/school-of-biological-sciences/) | 39 |
| [School of Design](https://doon-archive.vercel.app/dept/school-of-design/) | 4 |
| [School of Environment and Natural Resources](https://doon-archive.vercel.app/dept/school-of-environment-and-natural-resources/) | 125 |
| [School of Management](https://doon-archive.vercel.app/dept/school-of-management/) | 267 |
| [School of Media and Communication Studies](https://doon-archive.vercel.app/dept/school-of-media-and-communication-studies/) | 263 |
| [School of Social Science](https://doon-archive.vercel.app/dept/school-of-social-science/) | 34 |
| [School of Technology](https://doon-archive.vercel.app/dept/school-of-technology/) | 74 |

---

## Project Structure & Automation

```text
├── api/                         # Vercel serverless relays (/api/upload, /api/request-ocr, /api/report-ocr)
├── .github/workflows/
│   ├── ocr-cron.yml             # Resumable Vision-OCR cronjob (every 30 minutes)
│   ├── ocr-request.yml          # Priority queue handler for user OCR requests
│   ├── intake-paper.yml         # Validates, deduplicates, and ingests community PDF uploads
│   ├── pages-deploy.yml         # Builds _site/ and deploys mirror to GitHub Pages
│   └── ci.yml                   # Automated unit & archive integrity tests
├── web/                         # Astro + Material Design 3 frontend (SEO, sitemaps, llms.txt, JSON-LD)
├── data/
│   ├── 01_Question_Papers (PYQs)/
│   ├── ocr_data/                # Resumable checkpoint ledger, JSON transcripts, priority queue
│   ├── contributors.json        # Verified community contributor ledger
│   └── INDEX.csv                # Canonical catalog of archived files
├── scripts/
│   ├── build_site.py            # Generates archive.json + builds Astro static site into _site/
│   ├── intake_paper.py          # PDF validation, SHA-256 + dHash dedup, ECDSA verification
│   ├── ocr_pipeline.py          # Resumable Vision-OCR engine (Ollama / Gemini / OpenAI-compat)
│   └── serve_archive.py         # Local dev server with on-demand Vision-OCR
└── tests/                       # Pipeline & integrity test suite
```

## Local Development

```powershell
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Build the Astro static site into _site/
python scripts/build_site.py --out _site --base /

# 3. Or launch the local server with live on-demand Vision-OCR
python scripts/serve_archive.py
```

Run tests:

```powershell
python -m unittest discover -s tests -v
```
