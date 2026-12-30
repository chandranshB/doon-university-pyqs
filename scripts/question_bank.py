"""Build a source-linked question bank from the current OCR revision only."""
import csv
import hashlib
import json
import re
import unicodedata
from pathlib import Path

if __package__:
    from . import ocr_pipeline as o
else:
    import ocr_pipeline as o


def cross_check(text, source):
    """Flag disagreements, never silently correct scientific content from another OCR."""
    def compact(value):
        return "".join(unicodedata.normalize("NFC", value).casefold().split())
    if not source.strip():
        return ["independent page text unavailable"]
    if compact(text) in compact(source):
        return []
    flags = ["page text differs from independent OCR"]
    critical = re.findall(r"\d+(?:[.,]\d+)?|[α-ωΑ-Ω⁰-₉∂∫∑√±×÷≤≥≠∞−]", text)
    if any(token not in source for token in critical):
        flags.append("check numerical values or symbols")
    return flags


def records(doc, row, page_text=None):
    year = str(doc.get("exam_year") or "").strip()
    semester = doc.get("semester") or row.get("semester") or None
    issues = []
    if not doc.get("course_code"):
        issues.append("missing course code")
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
            if str(q.get("num") or "").strip().upper() == "OR" and not any(
                    q.get(key) for key in ("text", "subquestions", "figures", "table_markdown")):
                alternative = True
                continue
            page = q.get("pdf_page")
            flags = issues.copy()
            for flag in doc.get("review_flags", []):
                if flag.get("pdf_page") == page:
                    flags.extend(flag["issues"])
            if not page:
                flags.append("missing source page")
            if not q.get("num"):
                flags.append("unnumbered or continued question")
            parts = q.get("subquestions") or []
            stem = o.clean_question_stem(str(q.get("text") or ""), parts)
            if not stem and not parts and not q.get("table_markdown"):
                flags.append("empty question")
            check_text = " ".join([stem, *(str(part.get("text") or "") for part in parts)]).strip()
            flags.extend(cross_check(check_text, (page_text or {}).get(page, "")))
            if q.get("table_markdown"):
                flags.append("verify table against source")
            if q.get("figures"):
                flags.append("verify figure placement")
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
                "question": stem, "raw_question": q.get("text"), "subquestions": parts, "marks": q.get("marks"),
                "question_text": "\n".join(filter(None, [stem, *(
                    f"{part.get('label') or ''} {part.get('text') or ''}".strip() for part in parts),
                    q.get("table_markdown")])),
                "table_markdown": q.get("table_markdown"), "figures": q.get("figures") or [],
                "pdf_page": page, "printed_page": q.get("printed_page"),
                "source_path": row["local_path"], "source_url": row.get("source_url"),
                "pdf_url": row.get("bitstream_url"), "sha256": doc["source_sha256"],
                "verified": False, "review_flags": flags,
                "paper_warnings": (doc.get("integrity") or {}).get("warnings", []),
                "paper_review": doc.get("review_flags", []),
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
            layer = o.DATA_DIR / "search_layers" / (doc["source_sha256"] + ".pdf")
            with o.pymupdf.open(layer if layer.exists() else o.DATA_DIR / rel) as pdf:
                page_text = {p.number + 1: p.get_text() for p in pdf}
            for item in records(doc, rows[rel], page_text):
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
                count += 1
                flagged += bool(item["review_flags"] or item["paper_warnings"])
            papers += 1
    tmp.replace(output)
    print(f"{papers} fresh papers, {count} questions, {flagged} flagged")


if __name__ == "__main__":
    main()
