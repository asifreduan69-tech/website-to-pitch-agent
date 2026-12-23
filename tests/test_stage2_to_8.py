"""Stages 2-8 tests: robots.txt crawler, extractor, auditor, top-3 gaps, grounded noindex demo, <80w outreach, dashboard & Sheets."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import threading

import pytest
from fastapi.testclient import TestClient

from pitch_agent.auditor import audit_website
from pitch_agent.config import Settings
from pitch_agent.crawler import crawl_website
from pitch_agent.demo_chat import answer_demo_question
from pitch_agent.extractor import extract_site_knowledge
from pitch_agent.outreach import count_words, draft_outreach
from pitch_agent.pipeline import run_pitch_pipeline
from pitch_agent.prioritizer import prioritize_gaps
from pitch_agent.store import PitchStore
from pitch_agent.tracker import InMemorySheetsTracker, sanitize_cell
from pitch_agent.web import create_app


class _DentalSiteHandler(BaseHTTPRequestHandler):
    block_robots = False

    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            body = b"User-agent: *\nDisallow: /\n" if self.block_robots else b"User-agent: *\nDisallow: /private\n"
            self.wfile.write(body)
            return

        pages = {
            "/": """<html><head><title>BrightSmile Dental</title></head>
                <body>
                  <h1>BrightSmile Dental Clinic</h1>
                  <p>Open Monday to Saturday 9 AM to 7 PM. Call us at +8801711223344 or email hello@brightsmile.test</p>
                  <img src="/chair.jpg" />
                  <a href="/services">Services</a>
                  <a href="/private">Private</a>
                </body></html>""",
            "/services": """<html><head><title>Services | BrightSmile Dental</title></head>
                <body>
                  <h1>Our Dental Services</h1>
                  <h2>Teeth Cleaning</h2>
                  <p>Scaling and polishing: BDT 2,500</p>
                  <h2>Root Canal</h2>
                  <p>Single sitting root canal: BDT 8,000</p>
                  <details><summary>Do you accept walk-ins?</summary>Yes, walk-ins are welcome before 6 PM.</details>
                </body></html>""",
            "/private": "<html><body><h1>Secret Admin Page</h1></body></html>",
        }
        if self.path in pages:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(pages[self.path].encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


@pytest.fixture()
def mock_site():
    _DentalSiteHandler.block_robots = False
    srv = HTTPServer(("127.0.0.1", 0), _DentalSiteHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}", _DentalSiteHandler
    srv.shutdown()
    srv.server_close()


def test_crawler_respects_robots_txt_and_extracts_knowledge(mock_site) -> None:
    base_url, handler = mock_site
    pages, err = crawl_website(base_url, max_pages=15)
    assert err is None
    urls = [p.url for p in pages]
    assert f"{base_url}/" in urls
    assert f"{base_url}/services" in urls
    assert f"{base_url}/private" not in urls  # Disallowed by robots.txt

    knowledge = extract_site_knowledge(pages, domain="127.0.0.1", niche="dental clinic", llm=None)
    assert knowledge.business_name == "BrightSmile Dental"
    assert any("2,500" in p.price for p in knowledge.prices)
    assert any("+8801711223344" in ph for ph in knowledge.contact.phones)
    assert len(knowledge.faqs) == 1

    # When robots.txt disallows '/', crawler stops politely
    handler.block_robots = True
    blocked_pages, blocked_err = crawl_website(base_url, max_pages=15)
    assert blocked_pages == []
    assert "robots.txt" in (blocked_err or "").lower()


def test_audit_prioritize_demo_chat_and_outreach_under_80_words(mock_site) -> None:
    base_url, _ = mock_site
    pages, _ = crawl_website(base_url, max_pages=15)
    knowledge = extract_site_knowledge(pages, domain="brightsmile.test", niche="dental clinic", llm=None)

    findings = audit_website(pages, knowledge)
    failed_keys = {f.key for f in findings if not f.passed}
    # Site has no booking, no live chat, no viewport meta, no meta description
    assert {"online_booking", "live_chat", "mobile_viewport", "seo_meta"} <= failed_keys

    top_gaps = prioritize_gaps(findings, niche="dental clinic", limit=3)
    assert len(top_gaps) == 3
    assert all(g.evidence_url.startswith(base_url) and g.business_benefit for g in top_gaps)

    # Demo chatbot answers strictly from crawled content and admits when it doesn't know
    r_price = answer_demo_question(knowledge, "How much is teeth cleaning?", llm=None)
    assert r_price.answered is True and "2,500" in r_price.reply

    r_unknown = answer_demo_question(knowledge, "Do you offer helicopter parking on the roof?", llm=None)
    assert r_unknown.answered is False
    assert "don't have that information" in r_unknown.reply.lower()

    # Outreach LinkedIn message MUST be under 80 words and include demo link + question
    demo_url = "http://127.0.0.1:8000/demo/brightsmile-test"
    outreach = draft_outreach(knowledge, top_gaps, demo_url=demo_url, llm=None)
    assert outreach.linkedin_word_count < 80
    assert count_words(outreach.linkedin_message) < 80
    assert demo_url in outreach.linkedin_message
    assert "?" in outreach.linkedin_message
    assert demo_url in outreach.email_body


def test_dashboard_approval_demo_noindex_and_sheets_tracking(tmp_path: Path, mock_site) -> None:
    base_url, _ = mock_site
    cfg = Settings(
        _env_file=None,
        gemini_api_key="",
        public_base_url="http://127.0.0.1:8000",
        db_path=str(tmp_path / "pitches.db"),
    )
    store = PitchStore(cfg.db_file)
    tracker = InMemorySheetsTracker()
    app = create_app(settings=cfg, store=store, tracker=tracker, llm=None, allow_local_for_tests=True)
    client = TestClient(app)

    # Run full pipeline through dashboard form
    resp = client.post("/pitches/run", data={"url": base_url, "niche": "dental clinic"}, follow_redirects=True)
    assert resp.status_code == 200
    assert "BrightSmile Dental" in resp.text

    pitches = store.list_all()
    assert len(pitches) == 1
    pitch = pitches[0]
    assert pitch.status == "pending_review"
    assert len(tracker.get_rows()) == 2  # header + 1 pitch

    # Demo chatbot page has mandatory Agentic Stack label AND noindex header + meta
    demo_resp = client.get(f"/demo/{pitch.slug}")
    assert demo_resp.status_code == 200
    assert "Unofficial demo by Agentic Stack" in demo_resp.text
    assert 'content="noindex, nofollow, noarchive"' in demo_resp.text
    assert "noindex" in demo_resp.headers.get("x-robots-tag", "").lower()

    # Demo chat API works
    chat_resp = client.post(f"/api/demo/{pitch.slug}/chat", json={"question": "What are your hours?"})
    assert chat_resp.status_code == 200
    assert "9 AM to 7 PM" in chat_resp.json()["reply"]

    # Approve pitch on dashboard -> updates store & Sheets tracker (never auto-sends)
    app_resp = client.post(
        f"/pitches/{pitch.pitch_id}/action",
        data={"action": "approve", "reply_status": "replied"},
        follow_redirects=True,
    )
    assert app_resp.status_code == 200
    updated = store.get_by_id(pitch.pitch_id)
    assert updated.status == "approved" and updated.reply_status == "replied"
    assert tracker.get_rows()[1][6] == "approved"
    assert tracker.get_rows()[1][7] == "replied"
    assert sanitize_cell("=CMD()") == "'=CMD()"
    store.close()
