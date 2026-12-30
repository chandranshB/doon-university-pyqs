"""Create content-addressed invisible OCR layers. Never modify archive PDFs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import time

import pymupdf as pdf

ROOT = Path(__file__).resolve().parents[1]
PAPERS = ROOT / "data" / "01_Question_Papers (PYQs)"
LAYERS = ROOT / "data" / "search_layers"


def language(path):
    for school, code in (("Chinese", "chi_sim+chi_tra"), ("Japanese", "jpn"),
                         ("German", "deu"), ("Spanish", "spa"), ("French", "fra"),
                         ("Hindi", "hin"), ("Sanskrit", "san")):
        if school in str(path):
            return code + "+eng"
    return "eng+hin"


def layer_path(path):
    return LAYERS / (hashlib.sha256(path.read_bytes()).hexdigest() + ".pdf")


def make_layer(path, target):
    with pdf.open(path) as doc, pdf.open() as layer:
        for page in doc:
            pix = page.get_pixmap(dpi=300, colorspace=pdf.csGRAY)
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "--dpi", "300", "-l", language(path),
                 "-c", "textonly_pdf=1", "pdf"],
                input=pix.tobytes("png"), capture_output=True, timeout=150, check=True)
            with pdf.open(stream=result.stdout, filetype="pdf") as words:
                if len(words) != 1 or words[0].get_images():
                    raise ValueError("Expected a single text-only layer")
                layer.insert_pdf(words)
        if not any(page.get_text().strip() for page in layer):
            raise ValueError("No text recognized")
        layer.save(target, garbage=4, deflate=True)


def apply_layer(path, layer_file, output):
    with pdf.open(path) as doc, pdf.open(layer_file) as layer:
        if len(doc) != len(layer):
            raise ValueError("Page count changed")
        for page, words in zip(doc, layer):
            if words.get_text().strip():
                page.show_pdf_page(page.rect * page.derotation_matrix, layer,
                                   words.number, rotate=page.rotation, keep_proportion=False)
        doc.save(output, deflate=True)
    with pdf.open(path) as original, pdf.open(output) as copy:
        for before, after in zip(original, copy):
            if before.rect != after.rect or before.get_pixmap().digest != after.get_pixmap().digest:
                raise ValueError("Visible page changed")
        if not any(page.get_text().strip() for page in copy):
            raise ValueError("Missing searchable text")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path)
    parser.add_argument("--minutes", type=float, default=18)
    args = parser.parse_args()
    LAYERS.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.minutes * 60
    completed = failed = 0
    for path in sorted(PAPERS.rglob("*"), key=lambda p: p.as_posix()):
        if path.suffix.lower() != ".pdf":
            continue
        target = layer_path(path)
        if args.site:
            if not target.exists():
                continue
            dest = args.site / path.relative_to(ROOT / "data")
            if not dest.is_file():
                raise FileNotFoundError(dest)
        else:
            if target.exists():
                continue
            if time.monotonic() >= deadline:
                break
            dest = target
        tmp = dest.with_suffix(".tmp")
        try:
            if args.site:
                apply_layer(path, target, tmp)
            else:
                make_layer(path, tmp)
                trial = tmp.with_suffix(".check.tmp")
                try:
                    apply_layer(path, tmp, trial)
                finally:
                    trial.unlink(missing_ok=True)
            os.replace(tmp, dest)
            completed += 1
            if completed % 10 == 0:
                print("Verified", completed, flush=True)
        except Exception as exc:
            failed += 1
            print(f"::warning::{path.name}: {exc}", flush=True)
        finally:
            tmp.unlink(missing_ok=True)
    print("Verified", completed, "failed", failed)
    if failed and not completed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
