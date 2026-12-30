import argparse
import csv
import hashlib
import json
import os
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

if __package__:
    from .organize_archive import classify_record
else:
    from organize_archive import classify_record

BASE_URL = "http://14.139.238.229:8080"
REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = REPO_ROOT / "data"
STATE_FILE = OUTPUT_ROOT / ".scraper_state.json"
INDEX_CSV = OUTPUT_ROOT / "INDEX.csv"

MAX_WORKERS = 5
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
            if not offset and re.search(r"no items|no results|collection is empty|no entries", soup.get_text(" "), re.I):
                break
            raise ValueError(f"Missing listing at {url}")
        batch = []
        for li in ul.find_all("li", class_="ds-artifact-item", recursive=False):
            a = li.find("a", href=True)
            if a and "/handle/" in a["href"]:
                batch.append((a["href"], a.get_text(strip=True)))
        if not batch or set(dict(batch)) & set(dict(items)):
            raise ValueError(f"Empty or repeated page at {url}")
        items.extend(batch)

        p_info = soup.find("p", class_="pagination-info")
        if p_info:
            m = re.search(r"of\s+([\d,]+)", p_info.get_text(" ", strip=True).replace(",", ""), re.I)
            if not m:
                raise ValueError(f"Unrecognized pagination at {url}")
            if m and len(items) < int(m.group(1)):
                offset += len(batch)
                continue
        elif soup.select_one('a[rel="next"], a.next-page-link'):
            offset += len(batch)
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
        if href.startswith("/xmlui/bitstream/"):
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

    return base + "." + sanitize_name(ext.lstrip("."), 12)


def valid_file(path, suffix):
    if not path.is_file() or not path.stat().st_size:
        return False
    with path.open("rb") as stream:
        head = stream.read(1024).lower()
        if b"<html" in head or b"<!doctype html" in head:
            return False
        if suffix.lower() == ".pdf":
            stream.seek(max(0, path.stat().st_size - 4096))
            if b"%pdf-" not in head or b"%%EOF" not in stream.read():
                return False
            stream.seek(0)
            return len(PdfReader(stream).pages) > 0
    return True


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
            if not valid_file(tmp, dest.suffix):
                raise ValueError(f"Invalid download {url}")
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
        raise ValueError(f"No files at {item_href}")

    item_records = []
    dl_count = 0
    skip_count = 0

    for idx, bs_href in enumerate(bitstreams):
        if "n" in parse_qs(urlsplit(bs_href).query).get("isAllowed", []):
            with _state_lock:
                state["restricted"].append(bs_href)
            continue
        bs_key = f"{item_href}::{bs_href.split('?')[0]}"
        with _state_lock:
            existing = state["downloaded"].get(bs_key)
        if existing:
            prev_path = REPO_ROOT / existing["local_path"]
            if valid_record(existing):
                skip_count += 1
                item_records.append(existing)
                continue

        filename = build_filename(title, bs_href, idx, len(bitstreams))
        stem, ext = os.path.splitext(filename)
        tag = hashlib.sha256(bs_key.encode()).hexdigest()[:12]
        dest = col_dir / f"{stem[:max(10, 228-len(str(col_dir)))]}_{tag}{ext}"
        if existing and prev_path.resolve().is_relative_to(OUTPUT_ROOT):
            dest = prev_path
        dl_url = f"{BASE_URL}{bs_href}"
        size = download_file(dl_url, dest)
        dl_count += 1
        rec = {
            "category": col_dir.relative_to(OUTPUT_ROOT).parts[0],
            "department": norm_parts[0] if len(norm_parts) > 0 else "",
            "program_or_sub": "/".join(norm_parts[1:-1]) if len(norm_parts) > 2 else "",
            "semester": norm_parts[-1] if len(norm_parts) > 1 else "",
            "title": title,
            "date": details["date"],
            "subjects": "; ".join(details["subjects"]),
            "size_bytes": size,
            "local_path": str(dest.relative_to(REPO_ROOT)).replace("\\", "/"),
            "source_url": details["url"],
            "bitstream_url": dl_url,
        }
        with _state_lock:
            state["downloaded"][bs_key] = rec
        item_records.append(rec)

    return item_records, dl_count, skip_count


def valid_record(row):
    path = REPO_ROOT / row["local_path"]
    try:
        return path.is_file() and path.stat().st_size == int(row["size_bytes"]) and valid_file(path, path.suffix)
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--papers-only", action="store_true", help="Only sync question-paper collections")
    parser.add_argument("--cached", action="store_true", help="Skip attachment discovery for valid cached items")
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {"downloaded": {}}
    cached = {}
    for key, rec in state["downloaded"].items():
        cached.setdefault(key.split("::")[0], []).append(rec)
    if not args.papers_only:
        state["restricted"] = []
    state.setdefault("restricted", [])
    errors = state["paper_errors" if args.papers_only else "errors"] = []
    collections = fetch_all_collections()
    if not collections:
        raise ValueError("No collections discovered")
    tasks = {}
    print("Collections", len(collections))
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        jobs = [(parts, href, pool.submit(fetch_collection_items, href)) for _, parts, href in collections]
        for parts, href, job in jobs:
            try:
                for handle, title in job.result():
                    tasks.setdefault(handle, (parts, title))
            except Exception as exc:
                errors.append({"collection": href, "error": str(exc)})
    site = dict(fetch_collection_items("/xmlui"))
    missing = sorted(site.keys() - tasks.keys())
    if missing:
        errors.append({"unclassified": missing})
    print("Site-wide", len(site), "unclassified", len(missing))
    print("Discovered", len(tasks), "errors", len(errors))

    # Legacy parallel downloads could share a case-insensitive Windows path.
    # Fetch every conflicting attachment independently, including equal-size files.
    groups = defaultdict(list)
    for key, row in state["downloaded"].items():
        if args.papers_only and not row["category"].startswith("01_"):
            continue
        groups[row["local_path"].casefold()].append((key, row))
    collisions = [entries for entries in groups.values() if len(entries) > 1]
    print("Shared paths", len(collisions))
    def repair(entries):
        for idx, (key, row) in enumerate(entries):
            path = REPO_ROOT / row["local_path"]
            if idx:
                tag = hashlib.sha256(key.encode()).hexdigest()[:12]
                path = path.with_name(f"{path.stem[:max(10, 228-len(str(path.parent)))]}_{tag}{path.suffix}")
            try:
                if "n" in parse_qs(urlsplit(row["bitstream_url"]).query).get("isAllowed", []):
                    raise ValueError("Restricted attachment")
                size = download_file(row["bitstream_url"], path)
                row.update(local_path=path.relative_to(REPO_ROOT).as_posix(), size_bytes=size)
            except Exception as exc:
                errors.append({"attachment": key, "error": str(exc)})

    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        list(pool.map(repair, collisions))

    def sync(handle):
        parts, title = tasks[handle]
        rows = cached.get(handle)
        if rows and args.cached and all(map(valid_record, rows)):
            return 0
        category, folders = classify_record(dict(department=parts[0], program_or_sub="/".join(parts[1:-1]), semester=parts[-1] if len(parts)>1 else ""))
        if args.papers_only and not category.startswith("01_"):
            return 0
        return process_item(parts, OUTPUT_ROOT.joinpath(category, *folders), handle, title, state)[1]

    def checkpoint():
        with _state_lock:
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(STATE_FILE)

    count = 0
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        futures = {pool.submit(sync, h): h for h in tasks}
        for i, future in enumerate(as_completed(futures), 1):
            try:
                count += future.result()
            except Exception as exc:
                errors.append({"item": futures[future], "error": str(exc)})
            if i % 250 == 0:
                print(i, "downloads", count, "errors", len(errors))
                checkpoint()
    for row in state["downloaded"].values():
        path = REPO_ROOT / row["local_path"]
        if path.is_file():
            row["local_path"] = path.resolve().relative_to(REPO_ROOT).as_posix()
    checkpoint()
    rows = dict(state["downloaded"])
    paths = {r["local_path"].casefold() for r in rows.values()}
    if INDEX_CSV.exists():
        with INDEX_CSV.open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                if row["local_path"].casefold() not in paths and (REPO_ROOT / row["local_path"]).is_file():
                    rows.setdefault(row["local_path"], row)
    if rows and tasks:
        fields = "category department program_or_sub semester title date subjects size_bytes local_path source_url bitstream_url".split()
        tmp = INDEX_CSV.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(sorted(rows.values(), key=lambda r: r["local_path"]))
        tmp.replace(INDEX_CSV)
    print("Downloaded", count, "indexed", len(rows), "errors", len(errors))
    if errors or not tasks:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
