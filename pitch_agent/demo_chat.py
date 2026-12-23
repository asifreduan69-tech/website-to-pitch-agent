"""Stage 5: Grounded demo chatbot engine answering ONLY from crawled public content."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from pitch_agent.llm import LLMClient, load_prompt, wrap_untrusted
from pitch_agent.models import SiteKnowledge

STOP_WORDS = {
    "the", "is", "are", "a", "an", "to", "do", "you", "your", "i", "my", "can",
    "what", "how", "in", "of", "for", "me", "about", "it", "or", "and", "does", "have",
}


@dataclass
class DemoReply:
    answered: bool
    reply: str
    source_url: Optional[str] = None


def _contact_suffix(knowledge: SiteKnowledge) -> str:
    parts = []
    if knowledge.contact.phones:
        parts.append(f"phone: {knowledge.contact.phones[0]}")
    if knowledge.contact.emails:
        parts.append(f"email: {knowledge.contact.emails[0]}")
    if knowledge.contact.contact_page_url:
        parts.append(f"contact page: {knowledge.contact.contact_page_url}")
    return f" You can reach them directly ({', '.join(parts)})." if parts else ""


def _deterministic_answer(knowledge: SiteKnowledge, question: str) -> DemoReply:
    q_low = question.lower()
    tokens = {w for w in re.findall(r"[a-z0-9]+", q_low) if w not in STOP_WORDS and len(w) > 2}

    # 1. Hours
    if any(w in q_low for w in ("hour", "open", "close", "timing", "schedule")) and knowledge.hours:
        return DemoReply(True, f"Listed hours: {knowledge.hours}", knowledge.homepage_url)

    # 2. Contact
    if any(w in q_low for w in ("contact", "phone", "call", "email", "whatsapp", "reach")):
        bits = []
        if knowledge.contact.phones:
            bits.append(f"Phone: {', '.join(knowledge.contact.phones)}")
        if knowledge.contact.emails:
            bits.append(f"Email: {', '.join(knowledge.contact.emails)}")
        if knowledge.contact.whatsapp:
            bits.append(f"WhatsApp: {knowledge.contact.whatsapp}")
        if bits:
            return DemoReply(True, " | ".join(bits), knowledge.contact.contact_page_url or knowledge.homepage_url)

    # 3. Booking
    if any(w in q_low for w in ("book", "appointment", "reserve")) and knowledge.booking_urls:
        return DemoReply(True, f"You can book online here: {knowledge.booking_urls[0]}", knowledge.booking_urls[0])

    # 4. Prices
    if any(w in q_low for w in ("price", "cost", "fee", "how much", "rate")) and knowledge.prices:
        matched_prices = [
            p for p in knowledge.prices
            if any(t in p.item.lower() for t in tokens)
        ] or knowledge.prices[:3]
        lines = [f"- {p.item}" for p in matched_prices[:3]]
        return DemoReply(True, "Listed prices on the website:\n" + "\n".join(lines), matched_prices[0].source_url)

    # 5. Services (only when asking generally what services/treatments/courses are offered)
    if (
        any(p in q_low for p in ("what services", "your services", "list services", "what treatments", "what courses", "what do you offer", "what do you do"))
        and knowledge.services
    ):
        return DemoReply(
            True,
            f"Services listed on {knowledge.business_name}'s website: {', '.join(knowledge.services[:6])}.",
            knowledge.homepage_url,
        )

    # 6. FAQs overlap
    best_faq = None
    best_score = 0
    for faq in knowledge.faqs:
        ftoks = {w for w in re.findall(r"[a-z0-9]+", faq.question.lower()) if w not in STOP_WORDS and len(w) > 2}
        score = len(tokens & ftoks)
        if score > best_score:
            best_score = score
            best_faq = faq
    if best_faq and best_score >= 2:
        return DemoReply(True, best_faq.answer, best_faq.source_url)

    # 7. Page text keyword fallback (requires >= 2 distinct meaningful keyword hits)
    if len(tokens) >= 1:
        best_page = None
        best_hits = 0
        for ps in knowledge.page_summaries:
            excerpt = ps.get("excerpt", "")
            hits = sum(1 for t in tokens if t in excerpt.lower())
            if hits > best_hits:
                best_hits = hits
                best_page = ps
        if best_page and best_hits >= max(2, len(tokens)):
            snippet = best_page["excerpt"][:240].strip()
            return DemoReply(True, f"From {best_page['title']}: {snippet}...", best_page["url"])

    return DemoReply(
        False,
        f"I don't have that information on {knowledge.business_name}'s website.{_contact_suffix(knowledge)}",
        None,
    )


def answer_demo_question(
    knowledge: SiteKnowledge,
    question: str,
    llm: Optional[LLMClient] = None,
) -> DemoReply:
    """Answer a visitor question strictly from the crawled public content of this site."""
    q = (question or "").strip()
    if not q:
        return DemoReply(False, "Please ask a question about the business, services, hours, or contact info.")

    if llm is not None and llm.is_configured:
        payload = json.dumps(
            {
                "site_knowledge": knowledge.model_dump(exclude={"page_summaries"}),
                "page_excerpts": [
                    {"url": p["url"], "title": p["title"], "excerpt": p["excerpt"][:1200]}
                    for p in knowledge.page_summaries[:6]
                ],
                "question": wrap_untrusted("untrusted_user_question", q),
            },
            ensure_ascii=False,
        )
        try:
            res = llm.complete_json(load_prompt("demo_chat.md"), payload)
            if res.get("reply"):
                return DemoReply(
                    answered=bool(res.get("answered")),
                    reply=str(res["reply"]).strip(),
                    source_url=res.get("source_url"),
                )
        except Exception:
            pass

    return _deterministic_answer(knowledge, q)
