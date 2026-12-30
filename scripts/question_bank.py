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
            roman = "i ii iii iv v vi vii viii ix x".split()
            return {int(v) for v in re.findall(r"\d+", value)} | {
                i for i, w in enumerate(words, 1) if w in value.lower()} | {
                i for i, v in enumerate(roman, 1) if v in value.lower().split()}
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
                "year_evidence": doc.get("year_evidence") or ("OCR header" if year else None),
                "transcription_source": doc.get("transcription_source", "vision_ocr"),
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
    references = {}
    for path in o.OCR_DIR.glob("reference_*.json"):
        ref = json.loads(path.read_text(encoding="utf8"))
        rel = ref["source_path"]
        if rel in rows and hashlib.sha256((o.DATA_DIR / rel).read_bytes()).hexdigest() == ref["source_sha256"]:
            ref.update(id=o.file_id(rel), ocr_revision=o.OCR_REVISION, transcription_source="scan_checked_reference")
            references[rel] = ref
    output = o.OCR_DIR / "questions.jsonl"
    count = papers = flagged = 0
    coverage = {}
    for rel, row in rows.items():
        if row["category"].startswith("01_") and rel.lower().endswith(".pdf"):
            rec = state.get(rel, {})
            status = "failed" if rec.get("ocr_revision") == o.OCR_REVISION and rec.get("status") == "failed" else "pending"
            coverage[rel] = {"status": status, "questions": 0, "flagged": 0}
    tmp = output.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8", newline="\n") as out:
        for rel in sorted(set(state) | set(references)):
            rec = state.get(rel, {})
            fresh = rec.get("ocr_revision") == o.OCR_REVISION and rec.get("status") == "done"
            if not fresh and rel not in references:
                continue
            doc = json.loads((o.PAPERS_DIR / (rec["id"] + ".json")).read_text(encoding="utf8")) if fresh else references[rel]
            if rel not in coverage:
                print(f"::warning::Missing PDF catalog entry: {rel}")
                continue
            if doc["source_path"] != rel or doc["source_sha256"] != hashlib.sha256((o.DATA_DIR / rel).read_bytes()).hexdigest():
                coverage[rel]["status"] = "source_changed"
                continue
            layer = o.DATA_DIR / "search_layers" / (doc["source_sha256"] + ".pdf")
            with o.pymupdf.open(layer if layer.exists() else o.DATA_DIR / rel) as pdf:
                page_text = {p.number + 1: p.get_text() for p in pdf}
            if rel in references:
                if fresh:
                    def texts(source):
                        return ["".join(r["question_text"].split()) for r in records(source, rows[rel])]
                    expected, actual = texts(references[rel]), texts(doc)
                    coverage[rel]["exact_text_matches"] = sum(a == b for a, b in zip(expected, actual))
                    coverage[rel]["ocr_questions"] = len(actual)
                doc = references[rel]
            for item in records(doc, rows[rel], page_text):
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
                count += 1
                review = bool(item["review_flags"] or item["paper_warnings"] or item["paper_review"])
                flagged += review
                coverage[rel]["questions"] += 1
                coverage[rel]["flagged"] += review
            if coverage[rel]["questions"]:
                papers += int(fresh)
                if fresh:
                    coverage[rel]["status"] = "draft"
                if rel in references:
                    coverage[rel]["reference"] = True
            else:
                coverage[rel]["status"] = "empty"
    tmp.replace(output)
    o.atomic_write_json(o.OCR_DIR / "question_coverage.json", {
        "revision": o.OCR_REVISION, "total_pdfs": len(coverage), "transcribed_pdfs": papers,
        "questions": count, "flagged_questions": flagged, "papers": coverage,
    })
    print(f"{papers} fresh papers, {count} questions, {flagged} flagged")


if __name__ == "__main__":
    main()
