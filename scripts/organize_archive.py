import csv
import html
import json
import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT = REPO_ROOT / "data"
STATE_FILE = ROOT / ".scraper_state.json"
INDEX_CSV = ROOT / "INDEX.csv"
README_MD = REPO_ROOT / "ARCHIVE_SUMMARY.md"
BROWSE_HTML = REPO_ROOT / "Browse_Archive.html"


def classify_record(rec: dict) -> tuple[str, list[str]]:
    dept = rec["department"]
    prog = rec["program_or_sub"]
    sem = rec["semester"]
    parts = [p for p in [dept, prog, sem] if p]
    joined = " / ".join(parts).lower()

    # 1. Syllabus
    if "syllabus" in joined or "model curriculam" in joined:
        sub = [p for p in parts if p.lower() not in ("syllabus",)]
        return "02_Syllabus", sub or ["General"]

    # 2. Dissertations & Publications
    if any(k in joined for k in ["dissertation", "faculty publications", "university publications", "in-house publication", "gangdhara", "गंगधारा"]):
        return "03_Dissertations_and_Publications", parts

    # 3. E-Books, Journals & Constitution
    if any(k in joined for k in ["e-books", "journals", "indian constitution", "meri yojana", "approved journals"]):
        return "04_EBooks_Journals_and_Constitution", parts

    # 4. University News, Reports & Misc
    if any(k in joined for k in [
        "doon university in news",
        "monthly report",
        "conferences",
        "reports",
        "anti-plagiarism",
        "central library",
        "newspaper and articles",
        "german newspaper",
        "ucc",
    ]):
        return "05_University_News_Reports_and_Misc", parts

    # 5. Everything else is PYQs!
    return "01_Question_Papers (PYQs)", parts


def main():
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    downloaded = state["downloaded"]

    print(f"Loaded {len(downloaded)} records from state.")

    moved = 0
    missing = 0
    new_records = []
    kept_paths = set()

    for bs_key, rec in downloaded.items():
        old_rel = rec["local_path"]
        old_path = ROOT / old_rel
        if not old_path.exists():
            # Check if already moved in a previous run
            cat, subparts = classify_record(rec)
            new_rel = "/".join([cat] + subparts + [old_path.name])
            new_path = ROOT / new_rel
            if new_path.exists():
                rec["category"] = cat
                rec["local_path"] = new_rel
                new_records.append(rec)
                kept_paths.add(new_path.resolve())
                continue
            missing += 1
            continue

        cat, subparts = classify_record(rec)
        dest_dir = ROOT.joinpath(cat, *subparts)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / old_path.name

        if old_path.resolve() != dest_path.resolve():
            if dest_path.exists():
                stem, ext = os.path.splitext(old_path.name)
                handle_id = bs_key.split("::")[0].rstrip("/").rsplit("/", 1)[-1]
                dest_path = dest_dir / f"{stem}_{handle_id}{ext}"
            shutil.move(str(old_path), str(dest_path))
            moved += 1

        new_rel = str(dest_path.relative_to(ROOT)).replace("\\", "/")
        rec["category"] = cat
        rec["local_path"] = new_rel
        new_records.append(rec)
        kept_paths.add(dest_path.resolve())

    # Remove any leftover unindexed duplicate files from earlier interrupted runs
    removed_dupes = 0
    special = {STATE_FILE.resolve(), INDEX_CSV.resolve(), README_MD.resolve(), BROWSE_HTML.resolve()}
    for p in list(ROOT.rglob("*")):
        if p.is_file() and p.resolve() not in kept_paths and p.resolve() not in special:
            p.unlink()
            removed_dupes += 1

    # Remove empty directories bottom-up
    removed_dirs = 0
    for d in sorted([x for x in ROOT.rglob("*") if x.is_dir()], key=lambda x: len(x.parts), reverse=True):
        try:
            if not any(d.iterdir()):
                d.rmdir()
                removed_dirs += 1
        except Exception:
            pass

    # Save updated state
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    # Write updated INDEX.csv
    new_records.sort(key=lambda r: r["local_path"])
    fieldnames = [
        "category", "department", "program_or_sub", "semester", "title",
        "date", "subjects", "size_bytes", "local_path", "source_url", "bitstream_url"
    ]
    with open(INDEX_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(new_records)

    # Write updated README.md
    cat_counts = {}
    pyq_dept_counts = {}
    total_bytes = 0
    for r in new_records:
        c = r["category"]
        cat_counts[c] = cat_counts.get(c, 0) + 1
        total_bytes += r.get("size_bytes", 0)
        if c == "01_Question_Papers (PYQs)":
            d = r["department"]
            pyq_dept_counts[d] = pyq_dept_counts.get(d, 0) + 1

    lines = [
        "# Doon University Digital Repository — Organized Archive",
        "",
        "Open **`Browse_Archive.html`** in your browser for instant search, filtering by department/semester, and one-click PDF opening.",
        "",
        f"- **Total Files**: {len(new_records)}",
        f"- **Total Size**: {total_bytes / (1024*1024):.2f} MB",
        f"- **Missing**: {missing}",
        "",
        "## Top-Level Categories",
        "",
        "| Folder | Files |",
        "| --- | ---: |",
    ]
    for c in sorted(cat_counts):
        lines.append(f"| `{c}` | {cat_counts[c]} |")

    lines.extend([
        "",
        "## Question Papers (PYQs) by Department / School",
        "",
        "| Department / School | Papers |",
        "| --- | ---: |",
    ])
    for d in sorted(pyq_dept_counts):
        lines.append(f"| {d} | {pyq_dept_counts[d]} |")

    README_MD.write_text("\n".join(lines), encoding="utf-8")

    # Generate offline Browse_Archive.html
    compact_rows = [
        {
            "c": r["category"],
            "d": r["department"],
            "p": r["program_or_sub"],
            "s": r["semester"],
            "t": r["title"],
            "dt": r["date"],
            "sub": r["subjects"],
            "sz": r["size_bytes"],
            "path": r["local_path"],
        }
        for r in new_records
    ]
    data_json = json.dumps(compact_rows, ensure_ascii=False)

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Doon University Archive Browser</title>
<style>
  :root {{ --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); padding: 24px; }}
  .wrap {{ max-width: 1280px; margin: 0 auto; }}
  h1 {{ margin: 0 0 6px; font-size: 1.6rem; }}
  .sub {{ color: var(--muted); margin-bottom: 20px; font-size: 0.95rem; }}
  .controls {{ display: grid; grid-template-columns: 2fr 1fr 1fr 1fr; gap: 12px; margin-bottom: 16px; }}
  input, select {{ width: 100%; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--card); color: var(--text); font-size: 0.95rem; }}
  .stats {{ color: var(--muted); font-size: 0.9rem; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; background: var(--card); border-radius: 10px; overflow: hidden; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); font-size: 0.9rem; vertical-align: top; }}
  th {{ background: #0b1324; color: var(--muted); font-weight: 600; position: sticky; top: 0; }}
  tr:hover td {{ background: #263349; }}
  a {{ color: var(--accent); text-decoration: none; font-weight: 500; }}
  a:hover {{ text-decoration: underline; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: #0f172a; border: 1px solid var(--border); font-size: 0.78rem; color: var(--muted); }}
  @media (max-width: 860px) {{ .controls {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Doon University Digital Repository — Offline Browser</h1>
  <div class="sub">Search across all {len(new_records)} archived PYQs, syllabi, dissertations, journals, and documents. Click any title to open the local file.</div>
  <div class="controls">
    <input id="q" type="search" placeholder="Search title, course code (e.g. CYS-101), or keyword..." autofocus>
    <select id="cat"><option value="">All Categories</option></select>
    <select id="dept"><option value="">All Departments</option></select>
    <select id="sem"><option value="">All Semesters</option></select>
  </div>
  <div class="stats" id="stats"></div>
  <table>
    <thead>
      <tr>
        <th>Title (Click to Open)</th>
        <th>Department</th>
        <th>Program</th>
        <th>Semester</th>
        <th>Date</th>
        <th>Size</th>
      </tr>
    </thead>
    <tbody id="tbody"></tbody>
  </table>
</div>
<script>
const DATA = {data_json};
const q = document.getElementById('q');
const cat = document.getElementById('cat');
const dept = document.getElementById('dept');
const sem = document.getElementById('sem');
const tbody = document.getElementById('tbody');
const stats = document.getElementById('stats');

function fillSelect(el, vals) {{
  [...new Set(vals.filter(Boolean))].sort().forEach(v => {{
    const o = document.createElement('option');
    o.value = v; o.textContent = v;
    el.appendChild(o);
  }});
}}
fillSelect(cat, DATA.map(r => r.c));
fillSelect(dept, DATA.map(r => r.d));
fillSelect(sem, DATA.map(r => r.s));

function fmtSize(b) {{
  if (b > 1048576) return (b / 1048576).toFixed(1) + ' MB';
  return Math.max(1, Math.round(b / 1024)) + ' KB';
}}

function render() {{
  const term = q.value.trim().toLowerCase();
  const cVal = cat.value, dVal = dept.value, sVal = sem.value;
  const filtered = DATA.filter(r => {{
    if (cVal && r.c !== cVal) return false;
    if (dVal && r.d !== dVal) return false;
    if (sVal && r.s !== sVal) return false;
    if (term) {{
      const hay = (r.t + ' ' + r.sub + ' ' + r.d + ' ' + r.p + ' ' + r.s).toLowerCase();
      if (!hay.includes(term)) return false;
    }}
    return true;
  }});
  stats.textContent = `Showing ${{Math.min(filtered.length, 300)}} of ${{filtered.length}} matching files (total archived: ${{DATA.length}})`;
  const slice = filtered.slice(0, 300);
  tbody.innerHTML = slice.map(r => `
    <tr>
      <td><a href="${{encodeURI(r.path)}}" target="_blank">${{r.t.replace(/</g,'&lt;')}}</a></td>
      <td>${{r.d.replace(/</g,'&lt;')}}</td>
      <td>${{(r.p || '-').replace(/</g,'&lt;')}}</td>
      <td><span class="badge">${{(r.s || '-').replace(/</g,'&lt;')}}</span></td>
      <td>${{r.dt || '-'}}</td>
      <td>${{fmtSize(r.sz)}}</td>
    </tr>
  `).join('');
}}

[q, cat, dept, sem].forEach(el => el.addEventListener('input', render));
cat.value = '01_Question_Papers (PYQs)';
render();
</script>
</body>
</html>
"""
    BROWSE_HTML.write_text(html_content, encoding="utf-8")

    print(f"Moved: {moved}, Removed old dupes: {removed_dupes}, Removed empty dirs: {removed_dirs}, Missing: {missing}")
    print(f"Final indexed files: {len(new_records)}")
    for c in sorted(cat_counts):
        print(f"  {c}: {cat_counts[c]}")


if __name__ == "__main__":
    main()
