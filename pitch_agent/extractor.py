"""Stage 2b: Extract structured business knowledge strictly from crawled pages."""

from __future__ import annotations

import json
import re
from typing import Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from pitch_agent.llm import LLMClient, load_prompt, wrap_untrusted
from pitch_agent.models import ContactInfo, CrawledPage, FAQItem, PriceItem, SiteKnowledge

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,16}\d)")
PRICE_RE = re.compile(r"(?:BDT|Tk\.?|৳|\$|USD|£|€)\s?\d[\d,]*(?:\.\d{2})?|\d[\d,]+\s?(?:BDT|Taka|USD)", re.IGNORECASE)
HOURS_RE = re.compile(
    r"(?:mon(?:day)?|sun(?:day)?|sat(?:urday)?|open(?:ing)?\s*hours?)[^.\n]{0,90}(?:\d{1,2}\s*(?:am|pm)|24/7)",
    re.IGNORECASE,
)
BOOKING_HINTS = ("calendly.com", "acuityscheduling", "fresha.com", "zocdoc.com", "squareup.com/appointments", "/book", "/appointment")


def _extract_deterministic(pages: list[CrawledPage], domain: str, niche: str) -> SiteKnowledge:
    homepage = pages[0]
    biz_name = (homepage.title.split("|")[0].split("—")[0].split("-")[0].strip() if homepage.title else "") or domain

    phones: list[str] = []
    emails: list[str] = []
    whatsapp: Optional[str] = None
    contact_page_url: Optional[str] = None
    booking_urls: list[str] = []
    services: list[str] = []
    prices: list[PriceItem] = []
    faqs: list[FAQItem] = []
    hours: Optional[str] = None
    page_summaries: list[dict[str, str]] = []

    for page in pages:
        soup = BeautifulSoup(page.html, "lxml")

        if "contact" in urlparse(page.url).path.lower() and not contact_page_url:
            contact_page_url = page.url

        # Contact links & text
        for a in soup.find_all("a", href=True):
            href = (a.get("href") or "").strip()
            low = href.lower()
            if low.startswith("mailto:"):
                em = href[7:].split("?")[0].strip()
                if em and em not in emails:
                    emails.append(em)
            elif low.startswith("tel:"):
                ph = href[4:].strip()
                if ph and ph not in phones:
                    phones.append(ph)
            elif "wa.me/" in low or "whatsapp.com" in low:
                whatsapp = href
            if any(h in low for h in BOOKING_HINTS) and href not in booking_urls:
                booking_urls.append(href)

        for em in EMAIL_RE.findall(page.text):
            if em not in emails and not em.endswith((".png", ".jpg")):
                emails.append(em)
        for ph in PHONE_RE.findall(page.text):
            cleaned_ph = " ".join(ph.split())
            digits = "".join(c for c in cleaned_ph if c.isdigit())
            if 8 <= len(digits) <= 15 and cleaned_ph not in phones:
                phones.append(cleaned_ph)

        if not hours:
            hm = HOURS_RE.search(page.text)
            if hm:
                hours = hm.group(0).strip()

        # Headings / list items on service or pricing pages
        path_low = urlparse(page.url).path.lower()
        if any(k in path_low for k in ("service", "treatment", "course", "pricing", "fee")) or page.url == homepage.url:
            for h in soup.find_all(["h2", "h3"]):
                txt = h.get_text(" ", strip=True)
                if 3 <= len(txt) <= 70 and txt not in services:
                    services.append(txt)

        # Verbatim prices from list items / table rows / paragraphs
        for el in soup.find_all(["li", "tr", "p"]):
            txt = " ".join(el.get_text(" ", strip=True).split())
            if 5 <= len(txt) <= 140:
                pm = PRICE_RE.search(txt)
                if pm:
                    item_label = txt[:80]
                    if all(p.item != item_label for p in prices):
                        prices.append(PriceItem(item=item_label, price=pm.group(0), source_url=page.url))

        # FAQs via <details><summary> or question headings
        for det in soup.find_all("details"):
            summ = det.find("summary")
            if summ:
                q = summ.get_text(" ", strip=True)
                ans = det.get_text(" ", strip=True).replace(q, "", 1).strip()
                if q and ans:
                    faqs.append(FAQItem(question=q, answer=ans[:300], source_url=page.url))
        for h in soup.find_all(["h2", "h3", "h4", "dt"]):
            q = h.get_text(" ", strip=True)
            if q.endswith("?") and len(q) <= 140:
                nxt = h.find_next_sibling(["p", "dd", "div"])
                if nxt:
                    ans = " ".join(nxt.get_text(" ", strip=True).split())
                    if ans and all(f.question != q for f in faqs):
                        faqs.append(FAQItem(question=q, answer=ans[:300], source_url=page.url))

        page_summaries.append(
            {
                "url": page.url,
                "title": page.title or page.url,
                "excerpt": page.text[:2500],
            }
        )

    return SiteKnowledge(
        business_name=biz_name,
        domain=domain,
        niche=niche,
        homepage_url=homepage.url,
        services=services[:15],
        prices=prices[:15],
        faqs=faqs[:15],
        hours=hours,
        contact=ContactInfo(
            phones=phones[:5],
            emails=emails[:5],
            whatsapp=whatsapp,
            contact_page_url=contact_page_url,
        ),
        booking_urls=booking_urls[:5],
        page_summaries=page_summaries,
    )


def extract_site_knowledge(
    pages: list[CrawledPage],
    domain: str,
    niche: str,
    llm: Optional[LLMClient] = None,
) -> SiteKnowledge:
    """Extract verified business knowledge from crawled pages (deterministic + optional Gemini refinement)."""
    knowledge = _extract_deterministic(pages, domain=domain, niche=niche)

    if llm is not None and llm.is_configured:
        packed = json.dumps(
            [{"url": p.url, "title": p.title, "text": p.text[:1500]} for p in pages[:8]],
            ensure_ascii=False,
        )
        try:
            res = llm.complete_json(
                load_prompt("extract_site.md"),
                wrap_untrusted("untrusted_website_content", packed),
            )
            if res.get("business_name"):
                knowledge.business_name = str(res["business_name"]).strip()
            if res.get("services"):
                knowledge.services = [str(s).strip() for s in res["services"] if str(s).strip()][:15]
            if res.get("hours") and not knowledge.hours:
                knowledge.hours = str(res["hours"]).strip()
            if res.get("faqs") and not knowledge.faqs:
                knowledge.faqs = [
                    FAQItem(
                        question=str(f["question"]),
                        answer=str(f["answer"]),
                        source_url=str(f.get("source_url") or knowledge.homepage_url),
                    )
                    for f in res["faqs"]
                    if f.get("question") and f.get("answer")
                ][:15]
        except Exception:
            pass

    return knowledge
