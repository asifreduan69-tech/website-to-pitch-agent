"""Stage 4: Select the top 3 most useful verified gaps with niche-tailored business benefits."""

from __future__ import annotations

from pitch_agent.models import AuditFinding, PrioritizedGap

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}

KEY_ORDER = {
    "online_booking": 100,
    "live_chat": 95,
    "contact_visibility": 90,
    "mobile_viewport": 85,
    "faqs": 75,
    "page_speed": 70,
    "seo_meta": 65,
    "seo_headings_alt": 50,
}


def _benefit_for_gap(key: str, niche: str) -> str:
    n = niche.strip().lower() or "your business"
    benefits = {
        "online_booking": f"Lets {n} visitors book appointments 24/7 instead of calling or leaving for a competitor.",
        "live_chat": f"Answers {n} visitors' questions instantly after hours and captures leads before they bounce.",
        "contact_visibility": f"Makes it effortless for mobile {n} visitors to call or message you in one tap.",
        "mobile_viewport": f"Prevents mobile visitors from pinching and zooming, improving trust and conversion for {n}.",
        "faqs": f"Cuts repetitive phone/DM questions and helps {n} prospects decide faster.",
        "page_speed": f"Faster page loads reduce drop-off and improve local Google visibility for {n}.",
        "seo_meta": f"Clear titles and meta descriptions improve click-through rates from local Google searches for {n}.",
        "seo_headings_alt": f"Proper H1 headings and image alt text strengthen search indexing and accessibility.",
    }
    return benefits.get(key, f"Improves visitor experience and lead conversion for {n}.")


def prioritize_gaps(findings: list[AuditFinding], niche: str, limit: int = 3) -> list[PrioritizedGap]:
    """Pick up to `limit` (default 3) verified FAILED audit findings ranked by business impact."""
    failed = [f for f in findings if not f.passed]
    failed.sort(
        key=lambda f: (SEVERITY_RANK.get(f.severity, 0), KEY_ORDER.get(f.key, 0)),
        reverse=True,
    )
    return [
        PrioritizedGap(
            key=f.key,
            title=f.title,
            severity=f.severity,
            evidence_url=f.evidence_url,
            evidence_detail=f.evidence_detail,
            screenshot_path=f.screenshot_path,
            business_benefit=_benefit_for_gap(f.key, niche),
        )
        for f in failed[:limit]
    ]
