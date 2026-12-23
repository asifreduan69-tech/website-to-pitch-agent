"""Stage 1 tests: URL normalization, SSRF blocking, and reachability error handling."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

import pytest

from pitch_agent.intake import make_slug, normalize_url, run_intake


class _SimpleHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/403":
            self.send_response(403)
            self.end_headers()
            return
        if self.path == "/404":
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><head><title>Test Clinic</title></head><body><h1>Hello</h1></body></html>")

    def log_message(self, format, *args):
        return


@pytest.fixture()
def local_server():
    srv = HTTPServer(("127.0.0.1", 0), _SimpleHandler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()
    srv.server_close()


def test_normalize_url_and_slug() -> None:
    assert normalize_url("example.com/services?utm_source=ig&id=2#top") == "https://example.com/services?id=2"
    assert make_slug("https://www.BrightSmile-Dental.com/book") == "brightsmile-dental-com"
    with pytest.raises(ValueError):
        normalize_url("ftp://example.com")
    with pytest.raises(ValueError):
        normalize_url("   ")


def test_ssrf_blocks_localhost_and_private_ips() -> None:
    for bad in ("http://localhost:8000", "http://127.0.0.1", "http://192.168.1.1", "http://169.254.169.254"):
        res = run_intake(bad, "dental clinic", allow_local_for_tests=False)
        assert res.ok is False
        assert "refusing to crawl" in (res.error or "").lower()


def test_intake_requires_niche() -> None:
    res = run_intake("https://example.com", "   ")
    assert res.ok is False
    assert "niche" in (res.error or "").lower()


def test_intake_reachability_success_and_http_errors(local_server: str) -> None:
    ok = run_intake(local_server, "dental clinic", allow_local_for_tests=True)
    assert ok.ok is True
    assert ok.http_status == 200
    assert ok.slug == "127-0-0-1"

    r403 = run_intake(f"{local_server}/403", "dental clinic", allow_local_for_tests=True)
    assert r403.ok is False and r403.http_status == 403 and "blocked" in (r403.error or "").lower()

    r404 = run_intake(f"{local_server}/404", "dental clinic", allow_local_for_tests=True)
    assert r404.ok is False and r404.http_status == 404
