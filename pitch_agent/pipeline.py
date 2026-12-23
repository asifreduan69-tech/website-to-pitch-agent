"""End-to-end Website-to-Pitch pipeline (Stages 1-6 + 8)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from pitch_agent.auditor import audit_website
from pitch_agent.config import Settings
from pitch_agent.crawler import crawl_website
from pitch_agent.extractor import extract_site_knowledge
from pitch_agent.intake import run_intake
from pitch_agent.llm import LLMClient
from pitch_agent.models import PitchRecord
from pitch_agent.outreach import draft_outreach
from pitch_agent.prioritizer import prioritize_gaps
from pitch_agent.store import PitchStore, utc_now_iso
from pitch_agent.tracker import SheetsTracker


@dataclass
class PipelineOutcome:
    ok: bool
    record: Optional[PitchRecord] = None
    error: Optional[str] = None


def run_pitch_pipeline(
    url: str,
    niche: str,
    settings: Settings,
    store: PitchStore,
    tracker: SheetsTracker,
    llm: Optional[LLMClient] = None,
    allow_local_for_tests: bool = False,
) -> PipelineOutcome:
    # Stage 1: Intake
    intake = run_intake(
        url,
        niche,
        timeout_seconds=settings.crawl_timeout_seconds,
        user_agent=settings.user_agent,
        allow_local_for_tests=allow_local_for_tests,
    )
    if not intake.ok or not intake.normalized_url or not intake.slug or not intake.domain:
        return PipelineOutcome(ok=False, error=intake.error or "Intake failed.")

    # Stage 2: Polite crawl (<= 15 public pages, respects robots.txt) + Extraction
    pages, crawl_err = crawl_website(
        intake.normalized_url,
        max_pages=settings.max_pages,
        timeout_seconds=settings.crawl_timeout_seconds,
        user_agent=settings.user_agent,
    )
    if crawl_err or not pages:
        return PipelineOutcome(ok=False, error=crawl_err or "Could not crawl any pages.")

    knowledge = extract_site_knowledge(pages, domain=intake.domain, niche=intake.niche, llm=llm)

    # Stage 3: Deterministic Audit
    findings = audit_website(pages, knowledge)

    # Stage 4: Prioritise top 3 verified gaps
    top_gaps = prioritize_gaps(findings, niche=intake.niche, limit=3)

    # Stage 5: Demo URL
    demo_url = f"{settings.public_base_url.rstrip('/')}/demo/{intake.slug}"

    # Stage 6: Outreach drafts (Email + <80-word LinkedIn)
    outreach = draft_outreach(knowledge, top_gaps, demo_url=demo_url, llm=llm)

    # Save in SQLite + track in Google Sheets (status = pending_review; NEVER auto-sends)
    existing = store.get_by_slug(intake.slug)
    now = utc_now_iso()
    record = PitchRecord(
        pitch_id=existing.pitch_id if existing else store.next_pitch_id(),
        slug=intake.slug,
        url=intake.normalized_url,
        domain=intake.domain,
        niche=intake.niche,
        business_name=knowledge.business_name,
        demo_url=demo_url,
        status="pending_review",
        reply_status=existing.reply_status if existing else "none",
        pages_crawled=len(pages),
        knowledge=knowledge,
        audit_findings=findings,
        top_gaps=top_gaps,
        outreach=outreach,
        created_at=existing.created_at if existing else now,
        updated_at=now,
    )
    store.save(record)
    tracker.upsert_pitch(record)
    return PipelineOutcome(ok=True, record=record)
