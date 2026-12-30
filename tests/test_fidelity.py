import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ocr_pipeline as ocr
import scrape_pyqs as scraper


class ArchiveTests(unittest.TestCase):
    def test_mixed_pages_rotation_and_invalid_downloads(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page(width=300, height=400)
                page.insert_text((20, 30), "Vector-only page")
                page.set_rotation(90)
                page = doc.new_page(width=300, height=400)
                for y in (0, 200):
                    buf = io.BytesIO()
                    Image.new("RGB", (20, 20), "black").save(buf, "PNG")
                    page.insert_image((10, y, 110, y+100), stream=buf.getvalue())
                doc.save(path)
            self.assertTrue(scraper.valid_file(path, ".pdf"))
            one, two = [Image.open(io.BytesIO(p)) for p in ocr.extract_pdf_page_images(path)]
            self.assertGreater(one.width, one.height)
            self.assertEqual(one.convert("L").getextrema()[0], 0)
            for y in (100, 950):
                self.assertEqual(two.getpixel((100, y)), (0, 0, 0))
            for bad in (b"<html>Login", b"%PDF-1.4 truncated"):
                path.write_bytes(bad)
                self.assertFalse(scraper.valid_file(path, ".pdf"))

    def test_actual_page_size_and_repeated_page(self):
        def listing(i):
            return BeautifulSoup(f'<ul class="ds-artifact-list"><li class="ds-artifact-item"><a href="/xmlui/handle/1/{i}">Title</a></li></ul><p class="pagination-info">of 2</p>', "html.parser")
        with patch.object(scraper, "get_soup", side_effect=[listing(1), listing(2)]) as get:
            self.assertEqual(len(scraper.fetch_collection_items("/xmlui")), 2)
            self.assertTrue(get.call_args.args[0].endswith("offset=1"))
        with patch.object(scraper, "get_soup", return_value=listing(1)):
            with self.assertRaises(ValueError):
                scraper.fetch_collection_items("/xmlui")

    def test_table_and_exponent(self):
        table = ocr.render_markdown_table(r"| | a\|b | |")
        self.assertEqual(table.count("<th>"), 3)
        self.assertIn("a|b", table)
        self.assertIn("<sup>2</sup>+1", ocr.format_rich_text("$x^2+1$"))

    def test_search_layer_preserves_visible_page(self):
        import searchable
        with tempfile.TemporaryDirectory() as tmp:
            source, layer, copy = [Path(tmp) / name for name in ("source.pdf", "layer.pdf", "trial.tmp")]
            with pymupdf.open() as doc:
                for rotation in (0, 90, 180, 270):
                    page = doc.new_page(width=250, height=320)
                    page.draw_rect((25, 35, 95, 130))
                    page.set_rotation(rotation)
                doc.save(source)
            with pymupdf.open(source) as original, pymupdf.open() as doc:
                for page in original:
                    words = doc.new_page(width=page.rect.width, height=page.rect.height)
                    words.insert_text((30, 50), "Searchable", render_mode=3)
                doc.save(layer)
            searchable.apply_layer(source, layer, copy)
            with pymupdf.open(copy) as result:
                for p in result:
                    bounds = p.search_for("Searchable")[0] * p.rotation_matrix
                    self.assertAlmostEqual(bounds.x0, 30, delta=1)
                    self.assertAlmostEqual(bounds.y0, 38, delta=1)

    def test_question_metadata_and_source_order(self):
        import question_bank
        pages = [{"printed_page_number": n, "sections": [{"heading": "B", "questions": [
            {"num": str(n), "text": "Find α.", "marks": "2", "table_markdown": "| α | β |"}]}]}
                 for n in (2, 1)]
        pages[1].update(exam_year="2018", semester="Third Semester", is_cover_header_page=True)
        doc = ocr.merge_pages(pages)
        doc.update(id="abc", source_sha256="test", ocr_revision=2)
        row = dict(title="Paper", local_path="data/test.pdf", department="Math",
                   program_or_sub="", semester="Semester 04", date="2026")
        first, second = question_bank.records(doc, row)
        self.assertEqual(first["pdf_page"], 2)
        self.assertEqual(first["printed_page"], 1)
        self.assertEqual(first["year"], "2018")
        self.assertIn("semester conflict", first["review_flags"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertIn("β", first["table_markdown"])
        doc.pop("exam_year")
        self.assertIsNone(next(question_bank.records(doc, row))["year"])

    def test_cross_check_symbols_and_decimals(self):
        from question_bank import cross_check
        self.assertEqual(cross_check("α = 0.25", "α=0.25"), [])
        self.assertIn("check numerical values or symbols", cross_check("β = 0.25", "α=0.35"))
        self.assertIn("independent page text unavailable", cross_check("α", ""))
