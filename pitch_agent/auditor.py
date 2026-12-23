"""Stage 3: Deterministic website audit (booking, chat, contact, FAQs, mobile, SEO, speed)."""

from __future__ import annotations

from bs4 import BeautifulSoup

from pitch_agent.models import AuditFinding, CrawledPage, SiteKnowledge

CHAT_WIDGET_SIGNATURES = (
    "intercom", "tawk.to", "crisp.chat", "drift.com", "tidio", "zendesk",
    "livechatinc", "hubspot.com/conversations", "wa.me/", "api.whatsapp.com", "messenger.com/t/",
)


def audit_website(pages: list[CrawledPage], knowledge: SiteKnowledge) -> list[AuditFinding]:
    """Run deterministic checks on crawled pages; every finding has a verified evidence URL."""
    home = pages[0]
    all_html_lower = "\n".join(p.html.lower() for p in pages)
    findings: list[AuditFinding] = []

    # 1. Online Booking
    has_booking = bool(knowledge.booking_urls)
    if not has_booking:
        for p in pages:
            soup = BeautifulSoup(p.html, "lxml")
            for form in soup.find_all("form"):
                ftxt = form.get_text(" ", strip=True).lower()
                if any(w in ftxt for w in ("book", "appointment", "schedule", "consultation", "reserve")):
                    has_booking = True
                    break
            if has_booking:
                break
    findings.append(
        AuditFinding(
            key="online_booking",
            category="Conversion",
            title="No self-serve online booking flow found",
            passed=has_booking,
            severity="high",
            evidence_url=knowledge.booking_urls[0] if knowledge.booking_urls else home.url,
            evidence_detail=(
                f"Booking link detected: {knowledge.booking_urls[0]}"
                if knowledge.booking_urls
                else "Checked all crawled pages; no booking widget or appointment booking form was found."
            ),
        )
    )

    # 2. Live Chat / Instant Support
    detected_chat = next((sig for sig in CHAT_WIDGET_SIGNATURES if sig in all_html_lower), None)
    findings.append(
        AuditFinding(
            key="live_chat",
            category="Conversion",
            title="No instant chat or WhatsApp assistant on the site",
            passed=detected_chat is not None,
            severity="high",
            evidence_url=home.url,
            evidence_detail=(
                f"Chat/messaging integration detected ({detected_chat})."
                if detected_chat
                else "No live chat widget, AI assistant, or WhatsApp quick-chat button detected on any crawled page."
            ),
        )
    )

    # 3. Contact Visibility on Homepage
    home_soup = BeautifulSoup(home.html, "lxml")
    home_has_contact = bool(
        home_soup.find("a", href=lambda h: h and (h.startswith("tel:") or h.startswith("mailto:")))
        or knowledge.contact.phones
        or knowledge.contact.emails
    )
    findings.append(
        AuditFinding(
            key="contact_visibility",
            category="Trust & UX",
            title="Contact details (phone/email) not clearly visible",
            passed=home_has_contact,
            severity="high",
            evidence_url=home.url,
            evidence_detail=(
                f"Found {len(knowledge.contact.phones)} phone(s) and {len(knowledge.contact.emails)} email(s)."
                if home_has_contact
                else "No clickable phone number or email address was found on the crawled pages."
            ),
        )
    )

    # 4. FAQs
    has_faq = bool(knowledge.faqs) or any("faq" in p.url.lower() for p in pages)
    findings.append(
        AuditFinding(
            key="faqs",
            category="Content",
            title="No dedicated FAQ section for common visitor questions",
            passed=has_faq,
            severity="medium",
            evidence_url=home.url,
            evidence_detail=(
                f"Found {len(knowledge.faqs)} FAQ item(s)."
                if has_faq
                else "No FAQ page or structured Q&A section found across the crawled pages."
            ),
        )
    )

    # 5. Mobile Viewport
    findings.append(
        AuditFinding(
            key="mobile_viewport",
            category="Mobile",
            title="Missing mobile viewport meta tag",
            passed=home.has_viewport_meta,
            severity="high",
            evidence_url=home.url,
            evidence_detail=(
                "Homepage includes a responsive <meta name='viewport'> tag."
                if home.has_viewport_meta
                else "Homepage is missing <meta name='viewport'>, causing cramped desktop scaling on phones."
            ),
        )
    )

    # 6. SEO: Title & Meta Description
    title_ok = 10 <= len(home.title) <= 70
    meta_ok = 40 <= len(home.meta_description) <= 170
    findings.append(
        AuditFinding(
            key="seo_meta",
            category="SEO",
            title="Missing or weak SEO title / meta description",
            passed=title_ok and meta_ok,
            severity="medium",
            evidence_url=home.url,
            evidence_detail=(
                f"Title ({len(home.title)} chars) and meta description ({len(home.meta_description)} chars) are present."
                if (title_ok and meta_ok)
                else f"Homepage title length is {len(home.title)} chars; meta description length is {len(home.meta_description)} chars."
            ),
        )
    )

    # 7. SEO: Headings (H1) & Image Alt Text
    h1_ok = len(home.h1_tags) == 1
    total_imgs = sum(p.total_images for p in pages)
    missing_alt = sum(p.images_missing_alt for p in pages)
    alt_ok = total_imgs == 0 or (missing_alt / total_imgs) <= 0.2
    findings.append(
        AuditFinding(
            key="seo_headings_alt",
            category="SEO & Accessibility",
            title="H1 heading or image alt-text gaps",
            passed=h1_ok and alt_ok,
            severity="low",
            evidence_url=home.url,
            evidence_detail=(
                f"Homepage has {len(home.h1_tags)} H1 tag(s); {missing_alt}/{total_imgs} images missing alt text."
            ),
        )
    )

    # 8. Page Speed (Homepage response time)
    speed_ok = home.load_time_ms <= 2000
    findings.append(
        AuditFinding(
            key="page_speed",
            category="Performance",
            title="Slow homepage server response time",
            passed=speed_ok,
            severity="medium",
            evidence_url=home.url,
            evidence_detail=f"Homepage HTML responded in {home.load_time_ms} ms (threshold: 2,000 ms).",
        )
    )

    return findings
