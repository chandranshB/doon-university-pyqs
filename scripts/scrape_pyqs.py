import csv
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup

BASE_URL = "http://14.139.238.229:8080"
REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = REPO_ROOT / "data"
STATE_FILE = OUTPUT_ROOT / ".scraper_state.json"
INDEX_CSV = OUTPUT_ROOT / "INDEX.csv"
README_MD = REPO_ROOT / "ARCHIVE_SUMMARY.md"

MAX_WORKERS = 12
TIMEOUT = 30

SEM_MAP = {
    "1st": "01", "first": "01", "1": "01",
    "2nd": "02", "second": "02", "2": "02",
    "3rd": "03", "third": "03", "3": "03",
    "4th": "04", "fourth": "04", "4": "04",
    "5th": "05", "fifth": "05", "5": "05",
    "6th": "06", "sixth": "06", "6": "06",
    "7th": "07", "seventh": "07", "7": "07",
    "8th": "08", "eighth": "08", "8": "08",
    "9th": "09", "ninth": "09", "9": "09",
    "10th": "10", "tenth": "10", "10": "10",
}

_thread_local = threading.local()
_state_lock = threading.Lock()
_print_lock = threading.Lock()


def get_session() -> requests.Session:
    if not hasattr(_thread_local, "session"):
        s = requests.Session()
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (Educational Repository Archiver)",
            "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
        })
        _thread_local.session = s
    return _thread_local.session


def sanitize_name(name: str, max_len: int = 90) -> str:
    name = re.sub(r"\s+", " ", name).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.strip(" .")
    if len(name) > max_len:
        name = name[:max_len].strip(" .")
    return name or "Untitled"


def normalize_segment(seg: str) -> str | None:
    s = re.sub(r"\s+", " ", seg).strip()
    low = s.lower()

    # Keep PYQs clean by flattening redundant "Old Question Papers" wrapper
    if re.fullmatch(r"(old\s+)?question\s+papers?", low):
        return None
    if "old question papers (m.tech)" in low:
        return "M.Tech"

    replacements = {
        "AECC and Value added courses": "AECC and Value Added Courses",
        "Department of Computer Sc.": "Department of Computer Science",
        "School of Social Science- (old do not submit)": "School of Social Science",
        "Phychology": "Psychology",
        "B.A./ B.Sc. in Geography": "B.A. & B.Sc. Geography",
    }
    if s in replacements:
        return sanitize_name(replacements[s])

    if "semester 1 & 3" in low:
        return "Semester 01 & 03"

    m = re.match(
        r"^(10th|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)[.,\s]*semester$",
        low,
    )
    if m:
        return f"Semester {SEM_MAP[m.group(1)]}"

    m2 = re.match(r"^semester\s*(\d+)$", low)
    if m2 and m2.group(1) in SEM_MAP:
        return f"Semester {SEM_MAP[m2.group(1)]}"

    return sanitize_name(s)


def get_soup(url: str) -> BeautifulSoup:
    session = get_session()
    for attempt in range(4):
        try:
            resp = session.get(url, timeout=TIMEOUT)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError("Unreachable")


def fetch_all_collections():
    soup = get_soup(f"{BASE_URL}/xmlui/community-list")
    root = soup.find("div", id="aspect_artifactbrowser_CommunityBrowser_div_comunity-browser")
    collections = []

    def walk(ul, path):
        for li in ul.find_all("li", recursive=False):
            a = li.find("a", href=True)
            name = a.get_text(strip=True) if a else ""
            href = a["href"] if a else ""
            cls = li.get("class", [])
            cur_path = path + [name]
            if "collection" in cls and href:
                norm_parts = [p for p in (normalize_segment(x) for x in cur_path) if p]
                if not norm_parts:
                    norm_parts = ["General"]
                collections.append((cur_path, norm_parts, href))
            for sub_ul in li.find_all("ul", recursive=False):
                walk(sub_ul, cur_path)

    for ul in root.find_all("ul", recursive=False):
        walk(ul, [])
    return collections


def fetch_collection_items(col_href: str):
    items = []
    offset = 0
    rpp = 100
    while True:
        url = f"{BASE_URL}{col_href}/browse?type=dateissued&rpp={rpp}&offset={offset}"
        soup = get_soup(url)
        ul = soup.find("ul", class_="ds-artifact-list")
        if not ul:
            break
        batch = []
        for li in ul.find_all("li", class_="ds-artifact-item", recursive=False):
            a = li.find("a", href=True)
            if a and "/handle/" in a["href"]:
                batch.append((a["href"], a.get_text(strip=True)))
        items.extend(batch)

        p_info = soup.find("p", class_="pagination-info")
        if p_info:
            m = re.search(r"of\s+(\d+)", p_info.get_text(strip=True))
            if m and offset + rpp < int(m.group(1)):
                offset += rpp
                continue
        break
    return items


def fetch_item_details(item_href: str):
    url = f"{BASE_URL}{item_href}"
    soup = get_soup(url)

    title = ""
    date = ""
    subjects = []
    for m in soup.find_all("meta"):
        name = m.get("name", "")
        content = (m.get("content") or "").strip()
        if not content:
            continue
        if name == "DC.title" and not title:
            title = content
        elif name == "citation_date" and not date:
            date = content
        elif name == "DC.subject":
            subjects.append(content)

    bitstreams = []
    seen_urls = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/bitstream/" in href:
            clean_href = href.split("?")[0]
            if clean_href not in seen_urls:
                seen_urls.add(clean_href)
                bitstreams.append(href)

    return {
        "title": title,
        "date": date,
        "subjects": subjects,
        "bitstreams": bitstreams,
        "url": url,
    }


def build_filename(title: str, bitstream_href: str, idx: int, total_bs: int) -> str:
    raw_name = unquote(bitstream_href.split("?")[0].rsplit("/", 1)[-1])
    stem, ext = os.path.splitext(raw_name)
    if not ext:
        ext = ".pdf"
    clean_title = sanitize_name(title, max_len=85)
    clean_stem = sanitize_name(stem, max_len=35)

    if clean_stem.lower() in clean_title.lower():
        base = clean_title
    else:
        base = f"{clean_title} [{clean_stem}]"

    if total_bs > 1:
        base = f"{base}_part{idx+1}"

    return f"{base}{ext}"


def download_file(url: str, dest: Path) -> int:
    session = get_session()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + f".part_{threading.get_ident()}")
    for attempt in range(4):
        try:
            with session.get(url, stream=True, timeout=TIMEOUT) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
            tmp.replace(dest)
            return dest.stat().st_size
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            if attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))
    return 0


def process_item(norm_parts, col_dir: Path, item_href: str, item_text: str, state: dict):
    details = fetch_item_details(item_href)
    title = details["title"] or item_text
    bitstreams = details["bitstreams"]
    if not bitstreams:
        return [], 0, 0

    item_records = []
    dl_count = 0
    skip_count = 0

    for idx, bs_href in enumerate(bitstreams):
        bs_key = f"{item_href}::{bs_href.split('?')[0]}"
        with _state_lock:
            existing = state["downloaded"].get(bs_key)
        if existing:
            prev_path = OUTPUT_ROOT / existing["local_path"]
            if prev_path.exists() and prev_path.stat().st_size > 0:
                skip_count += 1
                item_records.append(existing)
                continue

        filename = build_filename(title, bs_href, idx, len(bitstreams))
        dest = col_dir / filename
        if dest.exists():
            stem, ext = os.path.splitext(filename)
            handle_id = item_href.rstrip("/").rsplit("/", 1)[-1]
            dest = col_dir / f"{stem}_{handle_id}{ext}"

        dl_url = f"{BASE_URL}{bs_href}"
        size = download_file(dl_url, dest)
        dl_count += 1
        rec = {
            "department": norm_parts[0] if len(norm_parts) > 0 else "",
            "program_or_sub": "/".join(norm_parts[1:-1]) if len(norm_parts) > 2 else "",
            "semester": norm_parts[-1] if len(norm_parts) > 1 else "",
            "title": title,
            "date": details["date"],
            "subjects": "; ".join(details["subjects"]),
            "size_bytes": size,
            "local_path": str(dest.relative_to(OUTPUT_ROOT)).replace("\\", "/"),
            "source_url": details["url"],
            "bitstream_url": dl_url,
        }
        with _state_lock:
            state["downloaded"][bs_key] = rec
        item_records.append(rec)

    return item_records, dl_count, skip_count


def main():
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    state = {"downloaded": {}, "errors": []}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    print("1. Fetching ALL collections from community-list...")
    collections = fetch_all_collections()
    print(f"   Found {len(collections)} collections total.")

    # Phase 1: Parallel collection listing
    print(f"2. Listing items across {len(collections)} collections ({MAX_WORKERS} workers)...")
    tasks = []
    errors = []

    def list_col(ci, raw_path, norm_parts, col_href):
        items = fetch_collection_items(col_href)
        return ci, norm_parts, col_href, items

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [
            pool.submit(list_col, ci, raw_path, norm_parts, col_href)
            for ci, (raw_path, norm_parts, col_href) in enumerate(collections, 1)
        ]
        for fut in as_completed(futures):
            try:
                ci, norm_parts, col_href, items = fut.result()
                col_dir = OUTPUT_ROOT.joinpath(*norm_parts)
                for item_href, item_text in items:
                    tasks.append((norm_parts, col_dir, item_href, item_text))
            except Exception as e:
                errors.append({"type": "collection", "error": str(e)})

    print(f"   Found {len(tasks)} item entries across all collections! Downloading with {MAX_WORKERS} parallel workers...")

    # Phase 2: Parallel item metadata + bitstream download
    records = []
    downloaded_count = 0
    skipped_count = 0
    error_count = len(errors)
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [
            pool.submit(process_item, norm_parts, col_dir, item_href, item_text, state)
            for (norm_parts, col_dir, item_href, item_text) in tasks
        ]
        for fut in as_completed(futures):
            completed += 1
            try:
                item_recs, dl_c, sk_c = fut.result()
                records.extend(item_recs)
                downloaded_count += dl_c
                skipped_count += sk_c
            except Exception as e:
                error_count += 1
                errors.append({"type": "item", "error": str(e)})

            if completed % 100 == 0 or completed == len(tasks):
                with _print_lock:
                    print(f"   Progress: {completed}/{len(tasks)} items | New: {downloaded_count} | Skipped: {skipped_count} | Errors: {error_count}")
                with _state_lock:
                    state["errors"] = errors
                    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    # Write INDEX.csv
    if records:
        fieldnames = [
            "department", "program_or_sub", "semester", "title",
            "date", "subjects", "size_bytes", "local_path", "source_url", "bitstream_url"
        ]
        with open(INDEX_CSV, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(sorted(records, key=lambda r: r["local_path"]))

    # Write README.md summary
    dept_counts = {}
    total_bytes = 0
    for r in records:
        d = r["department"]
        dept_counts[d] = dept_counts.get(d, 0) + 1
        total_bytes += r.get("size_bytes", 0)

    lines = [
        "# Doon University Digital Repository — Complete Archive",
        "",
        f"- **Source**: {BASE_URL}/xmlui/",
        f"- **Total Files Archived**: {len(records)}",
        f"- **Total Size**: {total_bytes / (1024*1024):.2f} MB",
        f"- **Collections Scanned**: {len(collections)}",
        "",
        "## Breakdown by Department / School / Category",
        "",
        "| Department / School / Category | Files |",
        "| --- | ---: |",
    ]
    for d in sorted(dept_counts):
        lines.append(f"| {d} | {dept_counts[d]} |")
    lines.extend(["", "See `INDEX.csv` for the complete searchable catalog of all files.", ""])
    README_MD.write_text("\n".join(lines), encoding="utf-8")

    print("\n=== DONE ===")
    print(f"Downloaded: {downloaded_count}, Skipped (existing): {skipped_count}, Errors: {error_count}")
    print(f"Total records in INDEX.csv: {len(records)}")
    print(f"Saved to: {OUTPUT_ROOT}")


if __name__ == "__main__":
    main()
