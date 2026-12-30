"""Cross-check live handles, recorded attachments, and local question paper PDFs."""
import csv
import hashlib
import json
from pathlib import Path

import pymupdf

if __package__:
    from . import scrape_pyqs as scraper
else:
    import scrape_pyqs as scraper


def main():
    state = json.loads(scraper.STATE_FILE.read_text(encoding="utf8"))
    live = dict(scraper.fetch_collection_items("/xmlui"))
    handles = {key.split("::")[0] for key in state["downloaded"]}
    missing = sorted(live.keys() - handles)
    print("Live items", len(live), "missing", missing)
    print("Restricted", state.get("restricted", []), "errors", state["errors"])
    with scraper.INDEX_CSV.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    failures = []
    hashes = set()
    pages = papers = 0
    for row in rows:
        path = scraper.REPO_ROOT / row["local_path"]
        try:
            key = row["local_path"].casefold()
            if key in seen or path.stat().st_size != int(row["size_bytes"]):
                raise ValueError("path collision or size mismatch")
            seen.add(key)
            if row["category"].startswith("01_") and path.suffix.lower() == ".pdf":
                with pymupdf.open(path) as pdf:
                    if not pdf.page_count or pdf.needs_pass:
                        raise ValueError("empty or locked")
                    for page in pdf:
                        if page.rect.is_empty:
                            raise ValueError("empty page geometry")
                    pages += pdf.page_count
                hashes.add(hashlib.sha256(path.read_bytes()).digest())
                papers += 1
        except Exception as exc:
            failures.append((row["local_path"], str(exc)))
    print("Files", len(rows), "paper PDFs", papers, "distinct PDF contents", len(hashes), "pages", pages)
    print("Local failures", failures)
    if failures or missing or state["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
