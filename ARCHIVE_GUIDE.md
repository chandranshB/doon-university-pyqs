# Local archive and OCR

The [offline browser](Browse_Archive.html) reads the rebuilt catalog. The source files live under data, grouped by category, department, program and semester where provided. Preserve source identities even where two records have identical bytes.

## December 2026 audit

The 291 collection listings and the repository-wide listing returned the same 3,406 handles. Local validation found 3,774 indexed files with distinct Windows paths and matching sizes. The question-paper category contains 2,345 PDFs (2,221 unique byte sequences, 3,851 pages), nine Word files and four images. The OCR queue covers PDFs only.

Two non-exam exceptions remain. The repository marks Linux_Basics.pdf as restricted. The 97th Constitution Amendment PDF at handle 2788 fails strict PDF parsing with a missing startxref. The existing file remains in place. The verifier exits with an error while a recorded sync failure remains.

## Run from PowerShell in this folder

    .venv\Scripts\python.exe scripts/scrape_pyqs.py
    .venv\Scripts\python.exe scripts/verify_completeness.py
    .venv\Scripts\python.exe scripts/build_archive.py
    .venv\Scripts\python.exe -m unittest discover -s tests

The default sync revisits item pages and checks existing attachments locally. Use --cached for a quicker pass that can miss newly added attachments. Existing valid files with unchanged URLs are reused, so this does not detect every possible upstream replacement. The remote source uses HTTP. Local hashes establish duplicate content, not remote authenticity.

## Local OCR drafts

Open data/ocr_drafts/html for generated sheets. Use the original PDF link on each sheet to compare the scan. Check page order, repeated question numbers, tables, charges, exponents, decimal points, labels, diagrams and marks. Automated integrity scores check structure and cannot establish transcription accuracy. Crops are lossless PNGs of rendered regions. Regions depend on model coordinates and may need correction. The original PDF remains the visual reference.

Check the current batch and pause after the current paper with these commands, respectively.

    Get-Content data/ocr_drafts/progress.log -Tail 10
    New-Item -ItemType File data/ocr_drafts/PAUSE

After the batch stops, remove the PAUSE file if present. With Ollama running locally, resume from this directory using the following command. Avoid running two writers at once.

    .venv\Scripts\python.exe -u scripts/ocr_pipeline.py --drafts --backend ollama --model qwen3.5:4b

Successful papers are skipped on resume. Intermediate page JSON survives interruption until a sheet is saved. Drafts are ignored by Git and do not replace existing transcripts. The corrected [chemistry example](data/ocr_data/html/8b216435cfe7.html) includes manually checked crops. The full batch may take days on a laptop GPU.

## GitHub Actions

Archive sync and searchable PDFs checks exam collections daily at 02:23 UTC. At 00:08 UTC and every three hours thereafter, it also processes missing searchable layers. Text-only layers are keyed by the original file SHA-256. GitHub Pages merges layers into deployment copies and compares each rendered page at 72 dpi with its original. A failed check leaves the original in place. This verifies appearance at that resolution, not text accuracy. The unchanged originals remain in Git. The independent Vercel build serves originals without this deployment step.

Vision-OCR Cron Pipeline runs at minutes 15 and 45 on GitHub-hosted Linux. It caches unfinished pages between runs. The reader opens the PDF by default. OCR draft and Side by Side expose the automated transcription for comparison. Do not treat a structural integrity score as an accuracy grade.

## Question bank

The scheduled Vision-OCR job uses --refresh-revision. Revision 2 includes all PDFs, even ones already processed before this change. Run python scripts/question_bank.py after a batch to regenerate data/ocr_data/questions.jsonl. Each line holds one top-level question with nested subparts, marks, source PDF page, catalog and printed metadata, tables, figures and review flags. The file grows as new papers finish. Only fresh successful records with matching PDF hashes are eligible. A null year means there was no unambiguous printed exam year. The repository date is never used as the exam year. Each automated record starts unverified. Preserve source paths and IDs when building a future question browser.

The coverage file data/ocr_data/question_coverage.json tracks pending, failed, changed, empty and draft papers. A scan-checked reference can supply questions before OCR finishes without marking that paper done. References are pinned to the source PDF hash and remain preferred for the question bank. The CSC 253 example uses the handwritten date corroborated by the catalog subject. Automated exam years use header text only. The report compares reference and OCR question text in order, ignoring whitespace. Each question retains verification flags, including missing independent text. GitHub Pages builds expose both files under data/.
