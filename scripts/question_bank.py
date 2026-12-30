"""Build a source-linked question bank from the current OCR revision only."""
import csv
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from . import ocr_pipeline as o
else:
    import ocr_pipeline as o


def records(doc, row):
    year = str(doc.get("exam_year") or "").strip()
    semester = doc.get("semester") or row.get("semester") or None
    issues = []
    if not re.fullmatch(r"(?:19|20)\d\d", year):
        year = None
        issues.append("missing or ambiguous exam year")
    if not semester:
        issues.append("missing semester")
    if doc.get("semester") and row.get("semester"):
        def sem(value):
            words = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
            return {int(v) for v in re.findall(r"\d+", value)} | {
                i for i, w in enumerate(words, 1) if w in value.lower()}
        if sem(semester) != sem(row["semester"]):
            issues.append("semester conflict")
    if doc.get("unplaced_figures"):
        issues.append("unplaced image")
    for si, section in enumerate(doc["sections"], 1):
        previous = None
        alternative = False
        for qi, q in enumerate(section.get("questions") or [], 1):
            if str(q.get("num") or "").strip().upper() == "OR" and not q.get("text"):
                alternative = True
                continue
            page = q.get("pdf_page")
            flags = issues.copy()
            for flag in doc.get("review_flags", []):
                if flag.get("pdf_page") == page:
                    flags.extend(flag["issues"])
            if not page:
                flags.append("missing source page")
            parts = q.get("subquestions") or []
            stem = o.clean_question_stem(str(q.get("text") or ""), parts)
            if not stem and not parts and not q.get("table_markdown"):
                flags.append("empty question")
            uid = f"{doc['id']}-s{si}-q{qi}"
            yield {
                "id": uid, "paper_id": doc["id"], "paper": row["title"],
                "course_code": doc.get("course_code"), "course_title": doc.get("course_title"),
                "year": year, "academic_year": doc.get("academic_year"),
                "semester": semester, "printed_semester": doc.get("semester"),
                "catalog_semester": row.get("semester"), "exam": doc.get("exam_title"),
                "department": row["department"], "program": doc.get("program") or row["program_or_sub"],
                "paper_instructions": doc.get("general_instructions"), "max_marks": doc.get("max_marks"),
                "time_allowed": doc.get("time_allowed"), "section_index": si,
                "section": section.get("heading"), "subheading": section.get("subheading"),
                "instructions": section.get("instructions"), "number": q.get("num"),
                "alternative_to": previous if alternative else None,
                "question": stem, "subquestions": parts, "marks": q.get("marks"),
                "table_markdown": q.get("table_markdown"), "figures": q.get("figures") or [],
                "pdf_page": page, "printed_page": q.get("printed_page"),
                "source_path": row["local_path"], "source_url": row.get("source_url"),
                "pdf_url": row.get("bitstream_url"), "sha256": doc["source_sha256"],
                "verified": False, "review_flags": flags,
                "paper_warnings": (doc.get("integrity") or {}).get("warnings", []),
                "ocr_revision": doc["ocr_revision"], "processed_at": doc.get("processed_at"),
            }
            previous, alternative = uid, False


def main():
    with (o.DATA_DIR / "INDEX.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = {r["local_path"].removeprefix("data/"): r for r in csv.DictReader(stream)}
    state = json.loads(o.STATE_FILE.read_text(encoding="utf8"))["papers"]
    output = o.OCR_DIR / "questions.jsonl"
    count = papers = flagged = 0
    tmp = output.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8", newline="\n") as out:
        for rel, rec in sorted(state.items()):
            if rec.get("ocr_revision") != o.OCR_REVISION or rec["status"] != "done":
                continue
            doc = json.loads((o.PAPERS_DIR / (rec["id"] + ".json")).read_text(encoding="utf8"))
            if doc["source_path"] != rel or doc["source_sha256"] != hashlib.sha256((o.DATA_DIR / rel).read_bytes()).hexdigest():
                raise ValueError(f"Source mismatch: {rel}")
            for item in records(doc, rows[rel]):
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
                count += 1
                flagged += bool(item["review_flags"] or item["paper_warnings"])
            papers += 1
    tmp.replace(output)
    print(f"{papers} fresh papers, {count} questions, {flagged} flagged")


if __name__ == "__main__":
    main()
