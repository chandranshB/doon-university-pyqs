"""Unit and integration tests for the Doon University PYQs OCR & site pipeline."""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
import intake_paper  # noqa: E402
import ocr_pipeline  # noqa: E402


class TestOCRFormatting(unittest.TestCase):
    def test_markdown_table_colspan_and_numeric_header(self) -> None:
        md = "| 200 | LOAD | mode | 500 |\n|---|---|---|---|\n| 201 | Next Instruction |\n| | |\n| 399 | 450 |"
        html_out = ocr_pipeline.render_markdown_table(md)
        self.assertIn('colspan="3"', html_out)
        self.assertNotIn("<th>", html_out)
        self.assertIn("<td>200</td>", html_out)
        self.assertIn("<td></td>", html_out)

    def test_normalize_doc_fields_cleans_prefixes_and_dups(self) -> None:
        doc = {
            "exam_title": "END Semester Examination, 2024 Semester, 2024",
            "program": "Programme Name: B. Tech (CSE)",
            "course_code": "Course Code with Title: CEC152/ CSC152, Discrete Mathematics",
            "course_title": None,
            "general_instructions": ["Attempt all questions.", "Note: (Each question carry 3 marks)."],
            "sections": [{"heading": "SECTION: A", "instructions": "Note: (Each question carry 3 marks).", "questions": []}],
        }
        norm = ocr_pipeline.normalize_doc_fields(doc)
        self.assertEqual(norm["exam_title"], "END Semester Examination, 2024")
        self.assertEqual(norm["program"], "B. Tech (CSE)")
        self.assertEqual(norm["course_code"], "CEC152/ CSC152")
        self.assertEqual(norm["course_title"], "Discrete Mathematics")
        self.assertEqual(norm["general_instructions"], ["Attempt all questions."])

    def test_integrity_distinguishes_genuine_errata_incomplete_and_tampering(self) -> None:
        genuine = {
            "max_marks": "30",
            "academic_year": "Academic Year 2023-24 (Odd Semester)",
            "handwritten_notes": ["23/12/23"],
            "general_instructions": ["निम्नलिखितेषु षड् प्रश्नाः समाधेयाः:"],
            "sections": [
                {"heading": "SECTION A", "instructions": "7×2=14", "questions": [{"num": "1.", "text": "Q1"}]},
                {"heading": "SECTION B", "instructions": "8×2=16", "questions": [{"num": "2.", "text": "Q2"}]},
            ],
            "corrections": [
                {"location": "header", "printed_text": "100523", "corrected_text": "100525", "kind": "handwritten_override", "likely_intent": "genuine_correction"}
            ],
        }
        norm_g = ocr_pipeline.normalize_doc_fields(genuine)
        self.assertEqual(norm_g["general_instructions"], [])
        self.assertEqual(norm_g["integrity"]["verdict"], "minor_errata")
        self.assertEqual(norm_g["integrity"]["accounted_marks"], 30)

        cropped = {
            "max_marks": "80",
            "sections": [
                {"heading": "SECTION A", "instructions": "7×2=14", "questions": [{"num": "1.", "text": "Q1"}]},
                {"heading": "SECTION B", "instructions": "5×6=30", "questions": [{"num": "8.", "text": "Q8"}]},
            ],
        }
        audit_c = ocr_pipeline.audit_paper_integrity(cropped)
        self.assertEqual(audit_c["verdict"], "incomplete")
        self.assertEqual(audit_c["accounted_marks"], 44)

        tampered = {
            "max_marks": "30",
            "sections": [{"heading": "A", "instructions": "30", "questions": [{"num": "1.", "text": "Q1 [unclear]"}, {"num": "3.", "text": "Q3 [unclear]"}]}],
            "corrections": [{"location": "question", "printed_text": "Q2 text", "corrected_text": None, "kind": "obscured", "likely_intent": "possible_tampering"}],
        }
        audit_t = ocr_pipeline.audit_paper_integrity(tampered)
        self.assertEqual(audit_t["verdict"], "suspicious_tampering")

    def test_resolve_model_matches_backend(self) -> None:
        self.assertEqual(ocr_pipeline.resolve_model("gemini", "qwen3.5:9b"), "gemini-2.5-pro")
        self.assertEqual(ocr_pipeline.resolve_model("gemini", "gemini-2.5-flash"), "gemini-2.5-flash")
        self.assertEqual(ocr_pipeline.resolve_model("nvidia", "qwen3.5:9b"), "nvidia/nemotron-3.5-super-vl-120b-a12b")
        self.assertEqual(ocr_pipeline.resolve_model("openai-compat", "qwen3.5:9b"), "qwen/qwen2.5-vl-72b-instruct")
        self.assertEqual(ocr_pipeline.resolve_model("ollama", "qwen3.5:9b"), "qwen3.5:9b")

    def test_cloud_rotation_falls_back_to_ollama_on_429(self) -> None:
        calls: list[str] = []
        fake_ok = {"sections": [{"heading": "A", "questions": [{"num": "Q1", "text": "Ok"}]}]}
        err_429 = ocr_pipeline.urllib.error.HTTPError("https://api.example.com", 429, "Rate limited", {}, None)

        orig_env = {k: ocr_pipeline.os.environ.get(k) for k in ("GEMINI_API_KEY", "NVIDIA_API_KEY")}
        orig_gem, orig_nv, orig_ol = ocr_pipeline._call_gemini, ocr_pipeline._call_nvidia, ocr_pipeline._call_ollama
        try:
            ocr_pipeline.os.environ["GEMINI_API_KEY"] = "test-gem"
            ocr_pipeline.os.environ["NVIDIA_API_KEY"] = "test-nv"
            ocr_pipeline._call_gemini = lambda *a, **k: (calls.append(f"gemini:{a[1]}"), (_ for _ in ()).throw(err_429))[1]
            ocr_pipeline._call_nvidia = lambda *a, **k: (calls.append(f"nvidia:{a[1]}"), (_ for _ in ()).throw(err_429))[1]
            ocr_pipeline._call_ollama = lambda *a, **k: (calls.append(f"ollama:{a[1]}"), fake_ok)[1]

            res = ocr_pipeline.call_vision_with_retry("abc", "gemini", "gemini-2.5-pro", 1, 1)
            self.assertEqual(res, fake_ok)
            self.assertEqual(
                calls,
                [
                    "gemini:gemini-2.5-pro",
                    "gemini:gemini-2.5-flash",
                    "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b",
                    "nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
                    f"ollama:{ocr_pipeline.resolve_model('ollama', '')}",
                ],
            )
        finally:
            ocr_pipeline._call_gemini, ocr_pipeline._call_nvidia, ocr_pipeline._call_ollama = orig_gem, orig_nv, orig_ol
            for k, v in orig_env.items():
                if v is None:
                    ocr_pipeline.os.environ.pop(k, None)
                else:
                    ocr_pipeline.os.environ[k] = v

    def test_merge_pages_repairs_scrambled_3_1_2_page_order(self) -> None:
        # Case A: [Page 3, Page 1 (cover), Page 2] sorted using cover + section + question continuity
        p3 = {"is_cover_header_page": False, "sections": [{"heading": "SECTION C", "questions": [{"num": "Q7.", "text": "Last"}]}]}
        p1 = {"is_cover_header_page": True, "university": "DOON UNIVERSITY", "exam_title": "End Sem", "course_code": "DUA-105", "max_marks": "80", "sections": [{"heading": "SECTION A", "questions": [{"num": "Q1.", "text": "First"}]}]}
        p2 = {"is_cover_header_page": False, "sections": [{"heading": "SECTION B", "questions": [{"num": "Q4.", "text": "Middle"}]}]}
        merged = ocr_pipeline.merge_pages([p3, p1, p2])
        self.assertEqual(merged["page_order_repaired"], {"reordered": True, "scan_order": [2, 3, 1]})
        self.assertEqual([s["heading"] for s in merged["sections"]], ["SECTION A", "SECTION B", "SECTION C"])
        self.assertTrue(any("scrambled" in e.lower() or "out-of-order" in e.lower() for e in merged["integrity"]["header_errata"]))

        # Case B: Per-section question resets (each section starts at 1.) still resolve A -> B -> C
        sb = {"is_cover_header_page": False, "sections": [{"heading": "SECTION B", "questions": [{"num": "1.", "text": "B1"}]}]}
        sc = {"is_cover_header_page": False, "sections": [{"heading": "SECTION C", "questions": [{"num": "1.", "text": "C1"}]}]}
        sa = {"is_cover_header_page": True, "university": "DOON UNIVERSITY", "sections": [{"heading": "SECTION A", "questions": [{"num": "1.", "text": "A1"}]}]}
        merged_reset = ocr_pipeline.merge_pages([sc, sa, sb])
        self.assertEqual([s["heading"] for s in merged_reset["sections"]], ["SECTION A", "SECTION B", "SECTION C"])

    def test_cross_page_diagram_and_fallback_crop(self) -> None:
        from PIL import ImageDraw

        # Synthesize a scan page with thin top text + tall bottom graphic block (e.g. illustration)
        im = Image.new("RGB", (400, 600), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle([100, 40, 280, 210], outline="black", fill="gray", width=4)  # top-of-page diagram
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        img_bytes = buf.getvalue()

        box = ocr_pipeline.detect_fallback_figure_box(img_bytes, avoid_crest=False)
        self.assertIsNotNone(box)
        self.assertLess(box[0], 120)

        with tempfile.TemporaryDirectory() as tmp:
            fig_dir = Path(tmp) / "figures"
            p1 = {
                "is_cover_header_page": True,
                "university": "DOON UNIVERSITY",
                "sections": [{"heading": "Bereich- A", "questions": [{"num": "4.", "text": "Körperteil"}]}],
            }
            p2 = {
                "is_cover_header_page": False,
                "has_diagrams": True,
                "diagram_notes": ["Boy with body part labels"],
                "sections": [{"heading": "5.", "questions": [{"num": "1.", "text": "Subq 1"}]}],
            }
            with mock.patch.object(ocr_pipeline, "FIGURES_DIR", fig_dir):
                ocr_pipeline.extract_and_attach_figures([p2, p1], [img_bytes, img_bytes], "testfid")
                merged = ocr_pipeline.merge_pages([p2, p1])

            self.assertEqual([s["heading"] for s in merged["sections"]], ["Bereich- A"])
            q4 = merged["sections"][0]["questions"][0]
            self.assertEqual(q4["num"], "4.")
            self.assertEqual(len(q4.get("figures") or []), 1)
            self.assertTrue((fig_dir / "testfid_p1_f1.jpg").exists())
            q5 = merged["sections"][0]["questions"][1]
            self.assertEqual(q5["num"], "5.")
            self.assertEqual(q5["subquestions"][0]["label"], "1.")

    def test_markdown_table_text_header(self) -> None:
        md = "| Jobs | J1 | J2 |\n|---|---|---|\n| Profit | 100 | 10 |"
        html_out = ocr_pipeline.render_markdown_table(md)
        self.assertIn("<th>Jobs</th>", html_out)
        self.assertIn("<td>100</td>", html_out)

    def test_latex_and_bold_formatting(self) -> None:
        txt = "Compare $Y_i = \\beta_1 + \\beta_2 X_i^2$ with **Reciprocal** model"
        out = ocr_pipeline.format_rich_text(txt)
        self.assertNotIn("$", out)
        self.assertIn("β<sub>1</sub>", out)
        self.assertIn("X<sub>i</sub><sup>2</sup>", out)
        self.assertIn("<strong>Reciprocal</strong>", out)

    def test_clean_question_stem_removes_duplicate_subquestions(self) -> None:
        stem = "Interpret the operands for the modes. (PC=200) a) Indirect b) Relative"
        subqs = [{"label": "a)", "text": "Indirect"}, {"label": "b)", "text": "Relative"}]
        cleaned = ocr_pipeline.clean_question_stem(stem, subqs)
        self.assertEqual(cleaned, "Interpret the operands for the modes. (PC=200)")

    def test_parse_json_payload_handles_fenced_blocks(self) -> None:
        raw = '```json\n{"sections": [{"heading": "A", "questions": []}]}\n```'
        parsed = ocr_pipeline.parse_json_payload(raw)
        self.assertEqual(len(parsed["sections"]), 1)

    def test_parse_json_payload_rejects_missing_sections(self) -> None:
        with self.assertRaises(ValueError):
            ocr_pipeline.parse_json_payload('{"university": "Doon"}')

    def test_process_single_pdf_emits_ordered_progress(self) -> None:
        buf = io.BytesIO()
        Image.new("RGB", (60, 80), "white").save(buf, format="PNG")
        img_bytes = buf.getvalue()
        events: list[dict] = []

        def fake_vision(b64_img, backend, model, page_num, total_pages, on_token=None, on_retry=None):
            if on_token is not None:
                on_token(12)
                on_token(48)
            return {"sections": [{"heading": "A", "questions": [{"num": "Q1", "text": f"Page {page_num}"}]}]}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            papers_dir = tmp_path / "papers"
            html_dir = tmp_path / "html"
            data_dir.mkdir()
            pdf = data_dir / "sample.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            with (
                mock.patch.object(ocr_pipeline, "DATA_DIR", data_dir),
                mock.patch.object(ocr_pipeline, "PAPERS_DIR", papers_dir),
                mock.patch.object(ocr_pipeline, "HTML_DIR", html_dir),
                mock.patch.object(ocr_pipeline, "extract_pdf_page_images", return_value=[img_bytes, img_bytes]),
                mock.patch.object(ocr_pipeline, "call_vision_with_retry", side_effect=fake_vision),
            ):
                merged = ocr_pipeline.process_single_pdf(pdf, "ollama", "qwen3.5:4b", progress_cb=events.append)

        stages = [e["stage"] for e in events]
        self.assertEqual(stages[0], "extracting")
        self.assertEqual(stages[1], "pages_ready")
        self.assertIn("transcribing", stages)
        self.assertEqual(stages.count("page_done"), 2)
        self.assertEqual(stages[-1], "rendering")
        percents = [e["percent"] for e in events]
        self.assertEqual(percents, sorted(percents))
        self.assertEqual(merged["page_count"], 2)


class TestArchiveIntegrity(unittest.TestCase):
    def test_project_paths_and_pyq_files_exist(self) -> None:
        self.assertTrue(ocr_pipeline.CREST_PATH.exists(), "Missing university crest asset")
        index_csv = ocr_pipeline.DATA_DIR / "INDEX.csv"
        self.assertTrue(index_csv.exists(), "Missing data/INDEX.csv")

        missing = 0
        pyq_count = 0
        with index_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("category") == "01_Question_Papers (PYQs)":
                    pyq_count += 1
                    lp = row["local_path"]
                    rel = lp[5:] if lp.startswith("data/") else lp
                    if not (ocr_pipeline.DATA_DIR / rel).exists():
                        missing += 1
        self.assertGreater(pyq_count, 2000)
        self.assertEqual(missing, 0, f"{missing} PYQ files referenced in INDEX.csv are missing on disk")

    def test_site_manifest_has_ocr_papers(self) -> None:
        manifest_path = ROOT / "_site" / "data" / "manifest.json"
        self.assertTrue(manifest_path.exists(), "Missing _site/data/manifest.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertGreater(manifest["total"], 2000)
        self.assertGreaterEqual(manifest["ocrTotal"], 12)

    def test_ocr_state_and_index_consistency(self) -> None:
        state = ocr_pipeline.load_state()
        done_items = [k for k, v in state["papers"].items() if v.get("status") == "done"]
        self.assertGreaterEqual(len(done_items), 12)
        idx_file = ocr_pipeline.OCR_DIR / "ocr_index.json"
        self.assertTrue(idx_file.exists())
        idx = json.loads(idx_file.read_text(encoding="utf-8"))
        for k in done_items:
            self.assertIn(k, idx)


class TestCommunityIntakeAndQueue(unittest.TestCase):
    @staticmethod
    def _make_sample_pdf(color: str = "white") -> bytes:
        import pypdf
        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), color).save(img_buf, format="PNG")
        pdf_buf = io.BytesIO()
        Image.open(img_buf).convert("RGB").save(pdf_buf, format="PDF")
        reader = pypdf.PdfReader(io.BytesIO(pdf_buf.getvalue()))
        writer = pypdf.PdfWriter()
        writer.add_page(reader.pages[0])
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    @staticmethod
    def _p1363_sign(priv, msg: str) -> tuple[dict, str]:
        import base64
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        nums = priv.public_key().public_numbers()
        b64u = lambda n: base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode("ascii")
        pub_jwk = {"kty": "EC", "crv": "P-256", "x": b64u(nums.x), "y": b64u(nums.y)}
        der_sig = priv.sign(msg.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der_sig)
        raw_sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return pub_jwk, base64.b64encode(raw_sig).decode("ascii")

    def test_priority_queue_add_vote_and_remove(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qfile = Path(tmp) / "priority_queue.json"
            with mock.patch.object(ocr_pipeline, "PRIORITY_FILE", qfile):
                r1 = ocr_pipeline.add_priority_request("data/01_Question_Papers (PYQs)/CS/a.pdf", "Algorithms")
                self.assertEqual(r1["votes"], 1)
                r2 = ocr_pipeline.add_priority_request("01_Question_Papers (PYQs)/CS/a.pdf", "Algorithms")
                self.assertEqual(r2["votes"], 2)
                self.assertEqual(len(ocr_pipeline.load_priority_queue()), 1)
                ocr_pipeline.remove_priority_request("01_Question_Papers (PYQs)/CS/a.pdf")
                self.assertEqual(ocr_pipeline.load_priority_queue(), [])

    def test_save_ocr_report_persists_and_queues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rfile = Path(tmp) / "reports.json"
            qfile = Path(tmp) / "priority_queue.json"
            with mock.patch.object(ocr_pipeline, "REPORTS_FILE", rfile), mock.patch.object(ocr_pipeline, "PRIORITY_FILE", qfile):
                rep = ocr_pipeline.save_ocr_report(
                    "data/01_Question_Papers (PYQs)/CS/x.pdf",
                    "Missing diagram or wrong figure crop",
                    notes="Q3 figure missing",
                    title="Algorithms",
                )
                self.assertEqual(rep["status"], "open")
                self.assertEqual(len(json.loads(rfile.read_text("utf-8"))["reports"]), 1)
                self.assertEqual(len(ocr_pipeline.load_priority_queue()), 1)

    def test_pdf_validation_and_dedup(self) -> None:
        with self.assertRaises(ValueError):
            intake_paper.validate_pdf_bytes(b"not a pdf")
        import pypdf  # noqa: F401
        raw = self._make_sample_pdf("white")
        self.assertEqual(intake_paper.validate_pdf_bytes(raw), 1)
        with tempfile.TemporaryDirectory() as tmp:
            pyq_dir = Path(tmp)
            dept_dir = pyq_dir / "Department of Computer Science"
            dept_dir.mkdir()
            (dept_dir / "existing.pdf").write_bytes(raw)
            dup = intake_paper.find_duplicate_pdf(raw, "Department of Computer Science", pyq_root=pyq_dir)
            self.assertIsNotNone(dup)
            self.assertEqual(dup["type"], "exact_sha256")

    def test_passwordless_ecdsa_binding_and_privacy(self) -> None:
        from cryptography.hazmat.primitives.asymmetric import ec

        priv1 = ec.generate_private_key(ec.SECP256R1())
        priv2 = ec.generate_private_key(ec.SECP256R1())
        sha = "a" * 64
        ts = "2026-12-03T18:00:00Z"
        msg = f"{sha}|Scholar_CS|{ts}"
        pub1, sig1 = self._p1363_sign(priv1, msg)
        pub2, sig2 = self._p1363_sign(priv2, msg)

        with tempfile.TemporaryDirectory() as tmp:
            cfile = Path(tmp) / "contributors.json"
            data, trailer = intake_paper.verify_or_register_contributor(
                "Scholar_CS",
                pub1,
                sig1,
                sha,
                ts,
                email="private@example.com",
                github_username="@scholarcs",
                anonymous=False,
                contributors_file=cfile,
            )
            self.assertEqual(trailer, "Co-authored-by: Scholar_CS <private@example.com>")
            self.assertNotIn("private@example.com", cfile.read_text(encoding="utf-8"))
            self.assertEqual(data["contributors"][0]["papers_count"], 1)

            # Same key can upload anonymously without revealing email
            data2, trailer2 = intake_paper.verify_or_register_contributor(
                "Scholar_CS", pub1, sig1, sha, ts, email="private@example.com", anonymous=True, contributors_file=cfile
            )
            self.assertIsNone(trailer2)
            self.assertEqual(data2["contributors"][0]["papers_count"], 2)

            # Different key trying to impersonate Scholar_CS must be rejected
            with self.assertRaises(PermissionError):
                intake_paper.verify_or_register_contributor(
                    "Scholar_CS", pub2, sig2, sha, ts, contributors_file=cfile
                )

            # Proper key (priv1) can rename Scholar_CS -> Ananya_CSE while keeping papers_count
            ren_ts = "2026-12-04T08:00:00Z"
            pub1_r, sig1_r = self._p1363_sign(priv1, f"rename|Ananya_CSE|{ren_ts}")
            renamed = intake_paper.rename_contributor(
                "Ananya_CSE", pub1_r, sig1_r, ren_ts, contributors_file=cfile
            )
            self.assertEqual(renamed["alias"], "Ananya_CSE")
            self.assertEqual(renamed["papers_count"], 2)

            # Wrong key (priv2) cannot rename priv1's record
            pub2_r, sig2_r = self._p1363_sign(priv2, f"rename|Hijack|{ren_ts}")
            with self.assertRaises(ValueError):
                intake_paper.rename_contributor(
                    "Hijack", pub2_r, sig2_r, ren_ts, contributors_file=cfile
                )

            # priv2 registers as AnotherUser, then cannot rename itself to Ananya_CSE
            pub2_u, sig2_u = self._p1363_sign(priv2, f"{sha}|AnotherUser|{ts}")
            intake_paper.verify_or_register_contributor(
                "AnotherUser", pub2_u, sig2_u, sha, ts, contributors_file=cfile
            )
            pub2_steal, sig2_steal = self._p1363_sign(priv2, f"rename|Ananya_CSE|{ren_ts}")
            with self.assertRaises(PermissionError):
                intake_paper.rename_contributor(
                    "Ananya_CSE", pub2_steal, sig2_steal, ren_ts, contributors_file=cfile
                )

    def test_verify_authenticity_with_ocr_extracts_title(self) -> None:
        raw = self._make_sample_pdf("white")
        sample_page = {
            "has_university_crest": True,
            "is_cover_header_page": True,
            "printed_page_number": 1,
            "university": "Doon University, Dehradun",
            "exam_title": "End Semester Examination, 2026",
            "academic_year": "2025-26",
            "school_department": "Department of Computer Science",
            "program": "B.Sc.",
            "course_code": "CSC-201",
            "course_title": "Operating Systems",
            "time_allowed": "3 Hours",
            "max_marks": "5",
            "general_instructions": [],
            "sections": [{"heading": "SECTION A", "subheading": None, "instructions": None, "questions": [{"num": "1.", "text": "Define process.", "marks": "5", "table_markdown": None, "subquestions": []}]}],
            "corrections": [],
            "handwritten_notes": [],
            "has_diagrams": False,
            "diagram_notes": [],
            "figures": [],
        }
        with mock.patch("ocr_pipeline.resolve_backend", return_value="ollama"), \
             mock.patch("ocr_pipeline.resolve_model", return_value="qwen3.5:9b"), \
             mock.patch("ocr_pipeline.call_vision_with_retry", return_value=sample_page):
            res = intake_paper.verify_authenticity_with_ocr(raw)
        self.assertTrue(res["verified"])
        self.assertEqual(res["course_title"], "Operating Systems")
        self.assertEqual(res["course_code"], "CSC-201")

    def test_round_robin_skips_failed_until_all_tracked_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            papers_dir = data_dir / "ocr_data" / "papers"
            pyq_dir = data_dir / "01_Question_Papers (PYQs)" / "Dept"
            pyq_dir.mkdir(parents=True)
            papers_dir.mkdir(parents=True)

            names = [
                "untouched_small.pdf",
                "untouched_big.pdf",
                "failed_recent.pdf",
                "failed_older.pdf",
                "failed_twice.pdf",
                "exhausted.pdf",
                "done.pdf",
            ]
            paths: dict[str, Path] = {}
            shas: dict[str, str] = {}
            for i, name in enumerate(names):
                p = pyq_dir / name
                p.write_bytes(b"%PDF-1.4\n" + (b"x" * (100 + i * 20)))
                paths[name] = p
                shas[name] = ocr_pipeline.pdf_sha256_short(p)

            done_rel = str(paths["done.pdf"].relative_to(data_dir)).replace("\\", "/")
            done_id = ocr_pipeline.file_id(done_rel)
            (papers_dir / f"{done_id}.json").write_text("{}", encoding="utf-8")

            def rel(name: str) -> str:
                return str(paths[name].relative_to(data_dir)).replace("\\", "/")

            state = {
                "version": 1,
                "papers": {
                    rel("done.pdf"): {"id": done_id, "sha256": shas["done.pdf"], "status": "done", "attempts": 1},
                    rel("failed_recent.pdf"): {
                        "id": "f1",
                        "sha256": shas["failed_recent.pdf"],
                        "status": "failed",
                        "attempts": 1,
                        "updated_at": "2026-12-03T12:00:00",
                    },
                    rel("failed_older.pdf"): {
                        "id": "f2",
                        "sha256": shas["failed_older.pdf"],
                        "status": "failed",
                        "attempts": 1,
                        "updated_at": "2026-12-03T10:00:00",
                    },
                    rel("failed_twice.pdf"): {
                        "id": "f3",
                        "sha256": shas["failed_twice.pdf"],
                        "status": "failed",
                        "attempts": 2,
                        "updated_at": "2026-12-03T08:00:00",
                    },
                    rel("exhausted.pdf"): {
                        "id": "f4",
                        "sha256": shas["exhausted.pdf"],
                        "status": "failed",
                        "attempts": 3,
                        "updated_at": "2026-12-03T07:00:00",
                    },
                },
            }

            # Even if failed_recent has priority votes, untouched PDFs must run first,
            # followed by round-robin (fewer attempts & oldest updated_at first).
            queue = ocr_pipeline.build_ocr_queue(
                list(paths.values()),
                state,
                prio_votes={rel("failed_recent.pdf"): 9},
                max_retries=3,
                data_dir=data_dir,
                papers_dir=papers_dir,
            )
            ordered = [p.name for p, _, _ in queue]
            self.assertEqual(
                ordered,
                ["untouched_small.pdf", "untouched_big.pdf", "failed_older.pdf", "failed_recent.pdf", "failed_twice.pdf"],
            )

            # Updating an exhausted PDF resets it as fresh Tier-0 work.
            paths["exhausted.pdf"].write_bytes(b"%PDF-1.4\nrepaired-file-content")
            queue2 = ocr_pipeline.build_ocr_queue(
                [paths["exhausted.pdf"], paths["failed_older.pdf"]],
                state,
                max_retries=3,
                data_dir=data_dir,
                papers_dir=papers_dir,
            )
            self.assertEqual([p.name for p, _, _ in queue2], ["exhausted.pdf", "failed_older.pdf"])

    def test_ensure_failed_review_issues_creates_and_dedups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "ocr_state.json"
            rel_retry = "01_Question_Papers (PYQs)/Dept/still_retrying.pdf"
            rel_fail = "01_Question_Papers (PYQs)/Dept/broken_paper.pdf"
            state = {
                "version": 1,
                "papers": {
                    rel_retry: {"id": "aaa111222333", "sha256": "sha1", "status": "failed", "attempts": 2},
                    rel_fail: {
                        "id": "bbb444555666",
                        "sha256": "sha2",
                        "status": "failed",
                        "attempts": 3,
                        "backend": "ollama",
                        "model": "qwen3.5:9b",
                        "last_error": "Corrupt xref table",
                        "updated_at": "2026-12-03T18:00:00",
                    },
                },
            }

            remote_issues: list[dict[str, object]] = []
            calls: list[str] = []

            def fake_api(url: str, token: str, *, method: str = "GET", payload=None, timeout: int = 20):
                calls.append(f"{method} {url}")
                if method == "GET":
                    return remote_issues if "page=1" in url else []
                if method == "POST":
                    created = {
                        "number": 42,
                        "html_url": "https://github.com/owner/repo/issues/42",
                        "title": payload["title"],
                        "body": payload["body"],
                    }
                    remote_issues.append(created)
                    return created
                raise AssertionError(method)

            res1 = ocr_pipeline.ensure_failed_review_issues(
                state,
                max_retries=3,
                repo="owner/repo",
                token="test-token",
                state_file=state_file,
                api_fn=fake_api,
            )
            self.assertEqual(len(res1), 1)
            self.assertEqual(res1[0]["action"], "created")
            self.assertEqual(res1[0]["issue_number"], 42)
            self.assertEqual(len(remote_issues), 1)
            self.assertIn("ocr-manual-review", str(remote_issues[0]["title"]) + " " + ocr_pipeline.REVIEW_ISSUE_LABEL)
            self.assertTrue(state["papers"][rel_fail]["manual_review"])
            self.assertEqual(state["papers"][rel_fail]["issue_number"], 42)
            self.assertNotIn("issue_number", state["papers"][rel_retry])

            # Second run should skip without calling POST again
            res2 = ocr_pipeline.ensure_failed_review_issues(
                state, max_retries=3, repo="owner/repo", token="test-token", state_file=state_file, api_fn=fake_api
            )
            self.assertEqual(res2, [])
            self.assertEqual(len(remote_issues), 1)

            # Even if issue_number is stripped locally, remote scan deduplicates and backfills
            state["papers"][rel_fail].pop("issue_number", None)
            res3 = ocr_pipeline.ensure_failed_review_issues(
                state, max_retries=3, repo="owner/repo", token="test-token", state_file=state_file, api_fn=fake_api
            )
            self.assertEqual(res3[0]["action"], "linked_existing")
            self.assertEqual(state["papers"][rel_fail]["issue_number"], 42)
            self.assertEqual(len(remote_issues), 1)


if __name__ == "__main__":
    unittest.main()
