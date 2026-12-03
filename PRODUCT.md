# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Hybrid local delivery: a lightweight Python HTTP server (`serve_archive.py`, zero external framework build step) paired with a self-contained offline HTML fallback (`Browse_Archive.html` working directly over `file://`).

## Users

Doon University students revising for end-semester and mid-semester examinations (primary), plus students and faculty browsing syllabi, dissertations, e-books, and university records (secondary).

## Product Purpose

Turn a 3,729-file static repository (`W:\Downloads\Doon_University_PYQs`) into a fast, clear exam-preparation archive where students locate question papers by department, program, semester, course code, and question text—and inspect both the original scanned PDF and a clean, layout-preserved Vision-OCR digital reconstruction bearing the Doon University crest.

## Positioning

Unlike generic file-table indexes or raw scanned PDF dumps, this archive pairs every scanned question paper with a structured, copy-ready digital paper that preserves the official Doon University crest, exam metadata, section hierarchy, marks distribution, and mathematical/multilingual content while keeping the original scan one click (or side-by-side pane) away.

## Operating Context

- Local archive root: `W:\Downloads\Doon_University_PYQs` with `INDEX.csv` (3,729 items across 5 categories; 2,357 PYQ entries across 22 departments/schools; 2,276 PYQ `.pdf` files on disk).
- Sampled PYQ PDFs are pure image scans (high-resolution embedded JPEGs, e.g., 1642×2330) without embedded font/text layers, typically featuring the centered Doon University crest (`DOON UNIVERSITY 2005`) at top center, exam header, Time Allowed / Maximum Marks rule, and `SECTION: A / B / C` with right-aligned marks.
- Local inference environment: Windows workstation with NVIDIA RTX 4050 Laptop GPU (6,141 MiB VRAM), Python 3.13.17, Pillow 13.0.0, and Ollama with vision-capable models (`qwen3.5:4b`, `ornith-1.5:9b`, `razoring/bonsai-2.5:9b`).
- Must work both offline via `file://` double-click of `Browse_Archive.html` and via `serve_archive.py` for full-text OCR search, live side-by-side Original Scan vs. Reconstructed Paper inspection, and print-ready export.

## Capabilities and Constraints

- PYQs (`01_Question_Papers (PYQs)`) are the primary surface; `02_Syllabus`, `03_Dissertations_and_Publications`, `04_EBooks_Journals_and_Constitution`, and `05_University_News_Reports_and_Misc` remain accessible in secondary tabs.
- Pilot OCR batch targets `Department of Computer Science` (65 PDFs on disk) first, producing structured JSON + clean layout-intact HTML reconstructions + extracted Doon University emblem asset, indexed for search in the archive UI.
- Reconstructed papers must never fabricate questions, marks, or metadata; unreadable regions must be flagged explicitly rather than guessed.
- Existing files and folder structure in `W:\Downloads\Doon_University_PYQs` must remain intact and non-destructively referenced.

## Brand Commitments

- Authentic Doon University identity: preserve the official Doon University crest (`DOON UNIVERSITY 2005`) extracted cleanly from archival scans at the top of reconstructed question papers and reflected respectfully in the archive header.

## Evidence on Hand

- `W:\Downloads\Doon_University_PYQs\INDEX.csv` (3,729 rows)
- `W:\Downloads\Doon_University_PYQs\README.md`
- `W:\Downloads\Doon_University_PYQs\Browse_Archive.html` (incumbent table-only browser)
- `W:\Downloads\Doon_University_PYQs\01_Question_Papers (PYQs)\...` (2,276 PDFs, 9 DOCs, 4 JPEGs/JPGs; 65 PDFs in Department of Computer Science)

## Product Principles

1. **Zero-friction exam lookup:** Department, semester, course code, and question search respond immediately without page reloads.
2. **Dual-truth inspection:** Original scan pixels and Vision-OCR reconstructions live side by side so students get clean copy/print utility without losing scan fidelity.
3. **Resilient offline core:** Even without running the local server, `Browse_Archive.html` opens cleanly from disk (`file://`) with full filtering and access to processed OCR reconstructions.
4. **Faithful academic typography:** Reconstructed papers honor the exact examination paper anatomy—crest, university header, time/marks bar, sections, and right-aligned mark weights.

## Accessibility & Inclusion

- High-contrast readable typography for extended exam-prep sessions, full keyboard navigation across search, filters, and paper tabs, and print-friendly reconstruction sheets.
