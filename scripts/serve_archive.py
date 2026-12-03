"""Local HTTP server for Doon University PYQs Archive.

Serves the repository root on http://127.0.0.1:8765 and provides:
  - GET  /api/health      -> server status & OCR count
  - GET  /api/ocr/index   -> latest data/ocr_data/ocr_index.json
  - GET  /api/ocr/status  -> per-department OCR completion counts from ocr_state.json
  - POST /api/ocr/run     -> on-demand Vision OCR for a single PDF via ocr_pipeline
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ocr_pipeline  # noqa: E402

OCR_LOCK = threading.Lock()


class ArchiveHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _write_ndjson(self, payload: dict) -> None:
        line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            self.wfile.write(line)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/health":
            idx_path = ocr_pipeline.OCR_DIR / "ocr_index.json"
            count = 0
            if idx_path.exists():
                try:
                    count = len(json.loads(idx_path.read_text(encoding="utf-8")))
                except Exception:
                    count = 0
            self.send_json(200, {"ok": True, "ocr_count": count, "model": ocr_pipeline.DEFAULT_MODEL})
            return

        if parsed.path == "/api/ocr/index":
            idx_path = ocr_pipeline.OCR_DIR / "ocr_index.json"
            if idx_path.exists():
                data = idx_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_json(200, {})
            return

        if parsed.path == "/api/ocr/status":
            state = ocr_pipeline.load_state()
            papers = state.get("papers", {})
            done = sum(1 for v in papers.values() if v.get("status") == "done")
            failed = sum(1 for v in papers.values() if v.get("status") == "failed")
            self.send_json(200, {"done": done, "failed": failed, "tracked": len(papers)})
            return

        if parsed.path == "/":
            self.path = "/Browse_Archive.html"
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path not in ("/api/ocr/run", "/api/ocr/report"):
            self.send_json(404, {"error": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            req = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self.send_json(400, {"error": "Invalid JSON body"})
            return

        if parsed.path == "/api/ocr/report":
            rel = str(req.get("path") or "").strip()
            if not rel:
                self.send_json(400, {"error": "Missing paper path"})
                return
            entry = ocr_pipeline.save_ocr_report(
                rel,
                category=str(req.get("category") or "OCR mismatch"),
                notes=str(req.get("notes") or ""),
                title=str(req.get("title") or ""),
                request_reocr=bool(req.get("requestReocr", True)),
            )
            self.send_json(200, {"ok": True, "report": entry})
            return

        rel_path = str(req.get("path") or "").replace("\\", "/").lstrip("/")
        if rel_path.startswith("data/"):
            rel_path = rel_path[len("data/"):]
        target = (ocr_pipeline.DATA_DIR / rel_path).resolve()
        if not rel_path or ocr_pipeline.DATA_DIR.resolve() not in target.parents or not target.exists():
            self.send_json(400, {"error": "Invalid or missing PDF path"})
            return
        if target.suffix.lower() != ".pdf":
            self.send_json(400, {"error": "Only PDF files are supported for Vision OCR"})
            return

        backend = ocr_pipeline.resolve_backend(str(req.get("backend") or "auto"))
        model = str(req.get("model") or ocr_pipeline.DEFAULT_MODEL)
        want_stream = "stream=1" in parsed.query or bool(req.get("stream"))

        if want_stream:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            queued = OCR_LOCK.locked()
            self._write_ndjson({
                "type": "progress",
                "stage": "queued" if queued else "starting",
                "percent": 2,
                "model": model,
                "message": "Waiting for active OCR job to finish..." if queued else f"Starting {model} ({backend})...",
            })
            progress_cb = lambda evt: self._write_ndjson({"type": "progress", **evt})
        else:
            progress_cb = None

        with OCR_LOCK:
            try:
                t0 = time.time()
                merged = ocr_pipeline.process_single_pdf(target, backend, model, progress_cb=progress_cb)
                dt = time.time() - t0
                if want_stream:
                    self._write_ndjson({"type": "progress", "stage": "indexing", "percent": 97, "model": model, "message": "Saving checkpoint & updating index..."})
                state = ocr_pipeline.load_state()
                q_cnt = sum(len(s.get("questions") or []) for s in merged.get("sections") or [])
                state["papers"][rel_path] = {
                    "id": merged["id"],
                    "sha256": ocr_pipeline.pdf_sha256_short(target),
                    "status": "done",
                    "attempts": (state["papers"].get(rel_path) or {}).get("attempts", 0) + 1,
                    "backend": backend,
                    "model": model,
                    "pages": merged.get("page_count", 1),
                    "questions": q_cnt,
                    "duration_sec": round(dt, 1),
                    "updated_at": merged["processed_at"],
                }
                ocr_pipeline.atomic_write_json(ocr_pipeline.STATE_FILE, state)
                ocr_pipeline.rebuild_index()
                idx_all = json.loads((ocr_pipeline.OCR_DIR / "ocr_index.json").read_text(encoding="utf-8"))
                payload = {"ok": True, "entry": idx_all.get(rel_path), "ocr_count": len(idx_all)}
                if want_stream:
                    self._write_ndjson({"type": "done", "percent": 100, **payload})
                else:
                    self.send_json(200, payload)
            except Exception as exc:
                if want_stream:
                    self._write_ndjson({"type": "error", "error": str(exc)})
                else:
                    self.send_json(500, {"error": str(exc)})


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> None:
    port = int(os.environ.get("ARCHIVE_PORT", "8765"))
    handler = functools.partial(ArchiveHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/Browse_Archive.html"
    print(f"Doon University PYQs Archive Server running at {url}")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
