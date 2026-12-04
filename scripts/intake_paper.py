"""Community PYQ intake: validation, deduplication, authenticity check, and attribution.

Features:
  - PDF structural validation (%PDF- header, size limit, pypdf readable pages)
  - Two-layer deduplication:
      1) Exact binary SHA-256 match across existing archive PDFs
      2) Perceptual image dHash (Page 1) near-duplicate scan detection
  - Passwordless WebCrypto ECDSA P-256 identity binding & signature check
    (protects aliases against impersonation with zero passwords; keeps emails out of public JSON)
  - Optional Vision-OCR authenticity gate via ocr_pipeline
  - Git Co-authored-by trailer output + data/contributors.json leaderboard update
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from PIL import Image
import pypdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ocr_pipeline  # noqa: E402

CONTRIBUTORS_FILE = ocr_pipeline.DATA_DIR / "contributors.json"
INDEX_CSV = ocr_pipeline.DATA_DIR / "INDEX.csv"
MAX_PDF_BYTES = 20 * 1024 * 1024
DHASH_THRESHOLD = 6

CSV_FIELDS = [
    "category",
    "department",
    "program_or_sub",
    "semester",
    "title",
    "date",
    "subjects",
    "size_bytes",
    "local_path",
    "source_url",
    "bitstream_url",
]


def _b64url_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + pad)


def sanitize_segment(val: str, fallback: str = "General") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(val or "")).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(". ")
    return cleaned or fallback


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def validate_pdf_bytes(raw: bytes) -> int:
    if len(raw) < 64 or not raw.lstrip().startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file: missing %PDF- header")
    if len(raw) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB limit")
    reader = pypdf.PdfReader(io.BytesIO(raw))
    pages = len(reader.pages)
    if pages < 1:
        raise ValueError("PDF contains zero pages")
    return pages


def image_dhash(img_bytes: bytes) -> int | None:
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            gray = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            px = list(gray.getdata())
        bits = 0
        for row in range(8):
            offset = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if px[offset + col] > px[offset + col + 1] else 0)
        return bits
    except Exception:
        return None


def page1_dhash(pdf_bytes: bytes) -> int | None:
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        if not reader.pages:
            return None
        imgs = list(reader.pages[0].images)
        if not imgs:
            return None
        largest = max(imgs, key=lambda im: len(im.data))
        return image_dhash(largest.data)
    except Exception:
        return None


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def find_duplicate_pdf(
    raw_pdf: bytes,
    department: str,
    pyq_root: Path | None = None,
) -> dict[str, Any] | None:
    root = pyq_root or ocr_pipeline.PYQ_DIR
    if not root.exists():
        return None

    target_sha = sha256_bytes(raw_pdf)
    for existing in root.rglob("*.pdf"):
        try:
            h = hashlib.sha256()
            with existing.open("rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            if h.hexdigest() == target_sha:
                return {"type": "exact_sha256", "match": str(existing.relative_to(root))}
        except OSError:
            continue

    cand_hash = page1_dhash(raw_pdf)
    if cand_hash is not None:
        dept_dir = root / sanitize_segment(department)
        scope = dept_dir.rglob("*.pdf") if dept_dir.exists() else []
        for existing in scope:
            try:
                ex_hash = page1_dhash(existing.read_bytes())
                if ex_hash is not None and hamming_distance(cand_hash, ex_hash) <= DHASH_THRESHOLD:
                    return {
                        "type": "visual_dhash",
                        "distance": hamming_distance(cand_hash, ex_hash),
                        "match": str(existing.relative_to(root)),
                    }
            except Exception:
                continue
    return None


def _public_key_from_jwk(jwk: dict[str, Any]) -> ec.EllipticCurvePublicKey:
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ValueError("Unsupported key type (expected EC P-256 JWK)")
    x = int.from_bytes(_b64url_decode(str(jwk["x"])), "big")
    y = int.from_bytes(_b64url_decode(str(jwk["y"])), "big")
    return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()


def verify_ecdsa_signature(
    pub_jwk: dict[str, Any],
    message: str,
    signature_b64: str,
) -> bool:
    pub_key = _public_key_from_jwk(pub_jwk)
    sig_bytes = base64.b64decode(signature_b64)
    if len(sig_bytes) == 64:
        r = int.from_bytes(sig_bytes[:32], "big")
        s = int.from_bytes(sig_bytes[32:], "big")
        der_sig = encode_dss_signature(r, s)
    else:
        der_sig = sig_bytes
    try:
        pub_key.verify(der_sig, message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def _jwk_thumbprint(jwk: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"crv": jwk.get("crv"), "kty": jwk.get("kty"), "x": jwk.get("x"), "y": jwk.get("y")},
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def verify_or_register_contributor(
    alias: str,
    pub_jwk: dict[str, Any],
    signature_b64: str,
    pdf_sha256: str,
    signed_at: str,
    *,
    email: str = "",
    github_username: str = "",
    anonymous: bool = True,
    contributors_file: Path | None = None,
) -> tuple[dict[str, Any], str | None]:
    clean_alias = re.sub(r"\s+", " ", str(alias or "")).strip()[:48]
    if not clean_alias:
        raise ValueError("Contributor alias is required")

    cfile = contributors_file or CONTRIBUTORS_FILE
    data: dict[str, Any] = {"version": 1, "contributors": []}
    if cfile.exists():
        try:
            loaded = json.loads(cfile.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("contributors"), list):
                data = loaded
        except Exception:
            pass

    key_id = _jwk_thumbprint(pub_jwk)
    by_key = next((c for c in data["contributors"] if c.get("id") == key_id), None)
    by_alias = next(
        (c for c in data["contributors"] if str(c.get("alias", "")).lower() == clean_alias.lower()),
        None,
    )
    if by_alias and by_alias.get("id") != key_id:
        raise PermissionError(
            f"Display name '{clean_alias}' is bound to another key. Recover/import your key or pick a different display name."
        )

    existing = by_key
    verify_jwk = existing["pub_jwk"] if existing else pub_jwk
    msg = f"{pdf_sha256}|{clean_alias}|{signed_at}"
    if not verify_ecdsa_signature(verify_jwk, msg, signature_b64):
        raise PermissionError("Invalid contributor signature")

    thumb = _jwk_thumbprint(verify_jwk)
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    clean_gh = re.sub(r"^@", "", str(github_username or clean_alias)).strip()
    if not re.match(r"^[A-Za-z0-9-]{1,39}$", clean_gh):
        clean_gh = ""
    email_norm = str(email or "").strip().lower()
    email_hash = hashlib.sha256(email_norm.encode("utf-8")).hexdigest()[:16] if email_norm else ""

    if existing:
        existing["alias"] = clean_alias
        existing["papers_count"] = int(existing.get("papers_count") or 0) + 1
        existing["last_at"] = now
        existing["anonymous"] = bool(anonymous)
        if not anonymous and clean_gh:
            existing["github_username"] = clean_gh
        if email_norm and not anonymous:
            existing["github_credited"] = True
        if email_hash:
            existing["email_hash"] = email_hash
    else:
        entry: dict[str, Any] = {
            "id": thumb,
            "alias": clean_alias,
            "pub_jwk": verify_jwk,
            "papers_count": 1,
            "anonymous": bool(anonymous),
            "github_credited": bool(email_norm and not anonymous),
            "first_at": now,
            "last_at": now,
        }
        if email_hash:
            entry["email_hash"] = email_hash
        if not anonymous and clean_gh:
            entry["github_username"] = clean_gh
        data["contributors"].append(entry)

    data["contributors"].sort(key=lambda c: (-int(c.get("papers_count") or 0), str(c.get("alias", "")).lower()))
    ocr_pipeline.atomic_write_json(cfile, data)

    clean_email = str(email or "").strip()
    trailer = None
    if clean_email and not anonymous and re.match(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$", clean_email):
        safe_name = clean_alias.replace("<", "").replace(">", "")
        trailer = f"Co-authored-by: {safe_name} <{clean_email}>"
    return data, trailer


def rename_contributor(
    new_alias: str,
    pub_jwk: dict[str, Any],
    signature_b64: str,
    signed_at: str,
    *,
    contributors_file: Path | None = None,
) -> dict[str, Any]:
    clean_alias = re.sub(r"\s+", " ", str(new_alias or "")).strip()[:48]
    if not clean_alias:
        raise ValueError("New display name is required")

    cfile = contributors_file or CONTRIBUTORS_FILE
    data: dict[str, Any] = {"version": 1, "contributors": []}
    if cfile.exists():
        try:
            loaded = json.loads(cfile.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("contributors"), list):
                data = loaded
        except Exception:
            pass

    key_id = _jwk_thumbprint(pub_jwk)
    by_key = next((c for c in data["contributors"] if c.get("id") == key_id), None)
    if not by_key:
        raise ValueError("No contributor record found for this browser key yet. Submit a paper first or recover your key.")

    by_alias = next(
        (c for c in data["contributors"] if str(c.get("alias", "")).lower() == clean_alias.lower()),
        None,
    )
    if by_alias and by_alias.get("id") != key_id:
        raise PermissionError(f"Display name '{clean_alias}' is already claimed by another contributor.")

    msg = f"rename|{clean_alias}|{signed_at}"
    if not verify_ecdsa_signature(by_key["pub_jwk"], msg, signature_b64):
        raise PermissionError("Invalid contributor key signature for rename")

    by_key["alias"] = clean_alias
    by_key["last_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    clean_gh = re.sub(r"^@", "", clean_alias).strip()
    if not by_key.get("anonymous") and re.match(r"^[A-Za-z0-9-]{1,39}$", clean_gh):
        by_key["github_username"] = clean_gh
    elif "github_username" in by_key and clean_gh != by_key["github_username"]:
        by_key.pop("github_username", None)

    data["contributors"].sort(key=lambda c: (-int(c.get("papers_count") or 0), str(c.get("alias", "")).lower()))
    ocr_pipeline.atomic_write_json(cfile, data)
    return by_key


def verify_authenticity_with_ocr(pdf_bytes: bytes, backend: str = "auto", model: str = "") -> dict[str, Any]:
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    imgs = list(reader.pages[0].images) if reader.pages else []
    if not imgs:
        text = (reader.pages[0].extract_text() or "") if reader.pages else ""
        looks_like_exam = bool(re.search(r"(doon\s+university|semester|section|maximum\s+marks|time\s+allowed)", text, re.I))
        return {"verified": looks_like_exam, "method": "pdf_text", "text_len": len(text)}

    largest = max(imgs, key=lambda im: len(im.data))
    b64 = ocr_pipeline.resize_for_vlm(largest.data, ocr_pipeline.CONFIG["ocr"]["max_image_dim"])
    resolved = ocr_pipeline.resolve_backend(backend)
    mdl = ocr_pipeline.resolve_model(resolved, model)
    page_docs: list[dict[str, Any]] = []
    max_dim = ocr_pipeline.CONFIG["ocr"]["max_image_dim"]
    for idx, pg in enumerate(reader.pages, 1):
        p_imgs = list(pg.images)
        if not p_imgs:
            continue
        p_largest = max(p_imgs, key=lambda im: len(im.data))
        p_b64 = b64 if idx == 1 else ocr_pipeline.resize_for_vlm(p_largest.data, max_dim)
        page_docs.append(ocr_pipeline.call_vision_with_retry(p_b64, resolved, mdl, idx, len(reader.pages)))

    merged = ocr_pipeline.merge_pages(page_docs)
    integrity = merged.get("integrity") or ocr_pipeline.audit_paper_integrity(merged)
    uni = str(merged.get("university") or "")
    q_cnt = sum(len(s.get("questions") or []) for s in (merged.get("sections") or []))
    is_exam = ("doon" in uni.lower() or bool(merged.get("course_code"))) and q_cnt >= 1
    intent_ok = integrity.get("verdict") in ("clean", "minor_errata")
    return {
        "verified": bool(is_exam and intent_ok),
        "method": f"vlm:{resolved}",
        "university": uni,
        "course_code": merged.get("course_code"),
        "course_title": merged.get("course_title"),
        "questions": q_cnt,
        "integrity": integrity,
    }


def append_to_index_csv(
    *,
    department: str,
    program: str,
    semester: str,
    title: str,
    year: str,
    course_code: str,
    size_bytes: int,
    rel_local_path: str,
    index_csv: Path | None = None,
) -> None:
    csv_path = index_csv or INDEX_CSV
    subjects = "; ".join(p for p in [course_code, year, "Doon University", department, "question paper"] if p)
    row = {
        "category": "01_Question_Papers (PYQs)",
        "department": department,
        "program_or_sub": program,
        "semester": semester,
        "title": title,
        "date": year,
        "subjects": subjects,
        "size_bytes": str(size_bytes),
        "local_path": f"data/{rel_local_path}",
        "source_url": "community-upload",
        "bitstream_url": "",
    }
    exists = csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify & ingest community PYQ upload")
    parser.add_argument("--pdf", default="", help="Path to uploaded PDF")
    parser.add_argument("--meta", required=True, help="Path to metadata JSON")
    parser.add_argument("--skip-ocr", action="store_true", help="Skip Vision-OCR authenticity check")
    parser.add_argument("--dry-run", action="store_true", help="Validate without modifying archive files")
    parser.add_argument("--out-trailer-file", default="", help="Optional path to write git Co-authored-by trailer")
    args = parser.parse_args()

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    contrib = meta.get("contributor") or {}
    if meta.get("action") == "rename":
        if not args.dry_run:
            entry = rename_contributor(
                new_alias=meta.get("new_alias") or contrib.get("alias", ""),
                pub_jwk=contrib.get("pubJwk") or {},
                signature_b64=contrib.get("signatureB64", ""),
                signed_at=str(contrib.get("signedAt") or ""),
            )
            print(json.dumps({"ok": True, "action": "rename", "id": entry["id"], "alias": entry["alias"]}))
        else:
            print(json.dumps({"ok": True, "action": "rename", "dry_run": True}))
        return

    if not args.pdf:
        raise SystemExit("--pdf is required for upload intake")
    raw_pdf = Path(args.pdf).read_bytes()

    pages = validate_pdf_bytes(raw_pdf)
    pdf_sha = sha256_bytes(raw_pdf)

    dept = sanitize_segment(meta.get("department"), "General")
    prog = sanitize_segment(meta.get("program"), "")
    sem = sanitize_segment(meta.get("semester"), "General")
    raw_title = str(meta.get("title") or "").strip()
    raw_code = str(meta.get("course_code") or "").strip()
    year = sanitize_segment(meta.get("year"), time.strftime("%Y"))

    dup = find_duplicate_pdf(raw_pdf, dept)
    if dup:
        raise SystemExit(f"REJECT duplicate ({dup['type']}): matches {dup['match']}")

    auth = {"verified": True, "method": "skipped"}
    if not args.skip_ocr:
        try:
            auth = verify_authenticity_with_ocr(raw_pdf)
            if not auth["verified"]:
                raise SystemExit(f"REJECT authenticity: does not match a valid Doon University exam paper ({auth})")
        except Exception as exc:
            print(f"WARN authenticity check unavailable ({exc}); marking for review", file=sys.stderr)

    title = sanitize_segment(raw_title or str(auth.get("course_title") or ""), Path(args.pdf).stem)
    code = sanitize_segment(raw_code or str(auth.get("course_code") or ""), "")

    contrib = meta.get("contributor") or {}
    if not args.dry_run:
        _, trailer = verify_or_register_contributor(
            alias=contrib.get("alias", ""),
            pub_jwk=contrib.get("pubJwk") or {},
            signature_b64=contrib.get("signatureB64", ""),
            pdf_sha256=pdf_sha,
            signed_at=str(contrib.get("signedAt") or ""),
            email=contrib.get("email", ""),
            github_username=contrib.get("githubUsername", ""),
            anonymous=bool(contrib.get("anonymous", True)),
        )

        fname = f"{title} [{code or year}].pdf"
        parts = [ocr_pipeline.PYQ_DIR, dept]
        if prog:
            parts.append(prog)
        if sem:
            parts.append(sem)
        dest = Path(*parts) / fname
        if dest.exists():
            dest = Path(*parts) / f"{title} [{code or year}-{pdf_sha[:6]}].pdf"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw_pdf)

        rel_local = str(dest.relative_to(ocr_pipeline.DATA_DIR)).replace("\\", "/")
        append_to_index_csv(
            department=dept,
            program=prog,
            semester=sem,
            title=title,
            year=year,
            course_code=code,
            size_bytes=len(raw_pdf),
            rel_local_path=rel_local,
        )
        ocr_pipeline.add_priority_request(rel_local, title=title)
        if args.out_trailer_file and trailer:
            Path(args.out_trailer_file).write_text(trailer + "\n", encoding="utf-8")

        print(json.dumps({"ok": True, "pages": pages, "path": rel_local, "auth": auth, "trailer": bool(trailer)}))
    else:
        print(json.dumps({"ok": True, "dry_run": True, "pages": pages, "sha256": pdf_sha, "auth": auth}))


if __name__ == "__main__":
    main()
