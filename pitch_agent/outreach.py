"""Stage 6: Outreach drafter — Email + LinkedIn DM strictly under 80 words."""

from __future__ import annotations

import json
from typing import Optional

from pitch_agent.llm import LLMClient, load_prompt
from pitch_agent.models import OutreachDraft, PrioritizedGap, SiteKnowledge

MAX_LINKEDIN_WORDS = 79


def count_words(text: str) -> int:
    return len(text.split())


def _enforce_linkedin_limit(msg: str, demo_url: str, fallback_msg: str) -> str:
    cleaned = " ".join(msg.split())
    if count_words(cleaned) <= MAX_LINKEDIN_WORDS and demo_url in cleaned:
        return cleaned
    return fallback_msg


def draft_outreach(
    knowledge: SiteKnowledge,
    top_gaps: list[PrioritizedGap],
    demo_url: str,
    llm: Optional[LLMClient] = None,
) -> OutreachDraft:
    """Draft a cold email and a <80-word LinkedIn message referencing 1 verified gap + demo link + 1 question."""
    featured = top_gaps[0] if top_gaps else PrioritizedGap(
        key="live_chat",
        title="Adding instant 24/7 visitor Q&A on the website",
        severity="medium",
        evidence_url=knowledge.homepage_url,
        evidence_detail="Public site pages are ready for an instant Q&A assistant.",
        business_benefit=f"Helps {knowledge.niche} visitors get immediate answers after hours.",
    )

    fallback_subject = f"Quick idea for {knowledge.business_name} (+ unofficial demo)"
    fallback_email = (
        f"Hi {knowledge.business_name} team,\n\n"
        f"While reviewing {knowledge.domain}, I noticed one gap: {featured.title.lower()} ({featured.evidence_detail}). "
        f"{featured.business_benefit}\n\n"
        f"To show how this could look using only your public pages, I built a quick unofficial demo assistant here: {demo_url}\n\n"
        f"Would you be open to a 10-minute look this week to see if it fits your workflow?\n\n"
        f"Best,\nAgentic Stack"
    )
    fallback_linkedin = (
        f"Hi {knowledge.business_name} team — reviewing {knowledge.domain}, I spotted one gap: "
        f"{featured.title.lower()}. I put together a quick unofficial demo assistant from your public pages so visitors "
        f"can get instant answers: {demo_url} — open to a quick 10-minute look this week?"
    )
    # Trim fallback defensively if a business name is unusually long
    if count_words(fallback_linkedin) > MAX_LINKEDIN_WORDS:
        fallback_linkedin = (
            f"Hi — reviewing {knowledge.domain}, I noticed: {featured.title.lower()}. "
            f"I built a quick unofficial demo from your public pages: {demo_url} — open to a quick look this week?"
        )

    email_subject = fallback_subject
    email_body = fallback_email
    linkedin_msg = fallback_linkedin

    if llm is not None and llm.is_configured:
        payload = json.dumps(
            {
                "business_name": knowledge.business_name,
                "domain": knowledge.domain,
                "niche": knowledge.niche,
                "featured_gap": featured.model_dump(),
                "demo_url": demo_url,
            },
            ensure_ascii=False,
        )
        try:
            res = llm.complete_json(load_prompt("outreach_draft.md"), payload)
            if res.get("email_subject") and res.get("email_body"):
                email_subject = str(res["email_subject"]).strip()
                email_body = str(res["email_body"]).strip()
            if res.get("linkedin_message"):
                linkedin_msg = _enforce_linkedin_limit(
                    str(res["linkedin_message"]), demo_url, fallback_linkedin
                )
        except Exception:
            pass

    linkedin_msg = _enforce_linkedin_limit(linkedin_msg, demo_url, fallback_linkedin)

    return OutreachDraft(
        email_subject=email_subject,
        email_body=email_body,
        linkedin_message=linkedin_msg,
        linkedin_word_count=count_words(linkedin_msg),
        featured_gap_title=featured.title,
        demo_url=demo_url,
    )
