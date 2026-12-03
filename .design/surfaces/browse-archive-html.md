---
version: 1
slug: "browse-archive-html"
primary_target: "Browse_Archive.html"
related_targets: []
---

# Surface Brief: Browse_Archive.html

## Scope and Mode

- **Mode:** Operate (primary task is searching, filtering, inspecting, and printing past examination papers, with secondary reading inside the side-by-side paper inspector).
- **Audience:** Doon University students revising for end-semester and mid-semester exams, plus secondary access to syllabi, dissertations, e-books, and misc university records.
- **Constraints:** Works both over `http://localhost` (served by `serve_archive.py` with full-text OCR search and live PDF side-by-side preview) and offline via `file://` double-click of `Browse_Archive.html`.

## Direction contract

- **THESIS:** Material Design 3 tonal surface elevation replaces flat gray tables: an academic workspace where tonal containers, tactile pill indicators, and a sliding side-sheet Dual-Truth Inspector unite scanned Doon University question papers with their crest-headed Vision-OCR digital counterparts.
- **OWN-WORLD:** Material Design 3 (Material You) tonal system seeded from Doon University academic indigo-slate (`#1D3557` / `#284B7E` primary, `#D8E2FF` primary container, `#F5F7FB` surface, `#EDF1F8` / `#E4EAF4` tonal containers, `#0F766E` / `#CCE8E0` tertiary OCR-verified state, `#BA1A1A` error/missing state). Type pairs `Roboto` (UI), `Roboto Serif` (reconstructed exam paper), and `Roboto Mono` (course codes, marks, sizes), with crisp inline Material-style SVG icons, 8dp grid spacing, pill filter chips, M3 segmented view switch (`Split` | `Clean Paper` | `Original Scan`), and soft tonal state layers.
- **STORY:** A student lands directly on PYQs (2,357 papers), narrows by Department rail, Program, Semester chips, or instant keyword/question search, sees `OCR VERIFIED` papers at a glance, and inspects the original scan beside the clean Doon University crest-headed reconstruction for copying or printing.
- **FIRST VIEWPORT:** Left M3 Navigation Rail (88px collapsed / 248px expandable with Doon University crest badge + 5 category destinations + 22 departments list); Top M3 Search App Bar (pill search across titles, codes, and OCR text + Program & Semester dropdowns + dark/light tonal toggle + server/offline status pill); Main Tonal Card Table of matching PYQs with tabular course codes and OCR status chips; Right M3 Side Sheet (Dual-Truth Exam Inspector showing Original PDF scan alongside Reconstructed Paper with Doon University crest).
- **FORM:** User-pinned Material Design 3 (`seed:142007309e204bc1`), translating the roll's topology (department rail + tabular PYQ index + split Scan/OCR inspector) into authentic Material 3 tonal containers, pill indicators, and segmented controls.
- **FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
