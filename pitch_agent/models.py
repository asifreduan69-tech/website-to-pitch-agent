"""Pydantic schemas shared across all 8 stages of the Website-to-Pitch Agent."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

PitchStatus = Literal["pending_review", "approved", "edited", "rejected"]
ReplyStatus = Literal["none", "replied", "booked", "not_interested"]


class IntakeResult(BaseModel):
    ok: bool
    normalized_url: Optional[str] = None
    domain: Optional[str] = None
    slug: Optional[str] = None
    niche: str = ""
    http_status: Optional[int] = None
    load_time_ms: Optional[int] = None
    error: Optional[str] = None


class CrawledPage(BaseModel):
    url: str
    status_code: int
    load_time_ms: int
    title: str = ""
    meta_description: str = ""
    h1_tags: list[str] = Field(default_factory=list)
    total_images: int = 0
    images_missing_alt: int = 0
    has_viewport_meta: bool = False
    html: str = ""
    text: str = ""


class PriceItem(BaseModel):
    item: str
    price: str
    source_url: str


class FAQItem(BaseModel):
    question: str
    answer: str
    source_url: str


class ContactInfo(BaseModel):
    phones: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)
    addresses: list[str] = Field(default_factory=list)
    whatsapp: Optional[str] = None
    contact_page_url: Optional[str] = None


class SiteKnowledge(BaseModel):
    business_name: str
    domain: str
    niche: str
    homepage_url: str
    services: list[str] = Field(default_factory=list)
    prices: list[PriceItem] = Field(default_factory=list)
    faqs: list[FAQItem] = Field(default_factory=list)
    hours: Optional[str] = None
    contact: ContactInfo = Field(default_factory=ContactInfo)
    booking_urls: list[str] = Field(default_factory=list)
    page_summaries: list[dict[str, str]] = Field(default_factory=list)


class AuditFinding(BaseModel):
    key: str
    category: str
    title: str
    passed: bool
    severity: Literal["high", "medium", "low"]
    evidence_url: str
    evidence_detail: str
    screenshot_path: Optional[str] = None


class PrioritizedGap(BaseModel):
    key: str
    title: str
    severity: Literal["high", "medium", "low"]
    evidence_url: str
    evidence_detail: str
    screenshot_path: Optional[str] = None
    business_benefit: str


class OutreachDraft(BaseModel):
    email_subject: str
    email_body: str
    linkedin_message: str
    linkedin_word_count: int
    featured_gap_title: str
    demo_url: str


class PitchRecord(BaseModel):
    pitch_id: str
    slug: str
    url: str
    domain: str
    niche: str
    business_name: str
    demo_url: str
    status: PitchStatus = "pending_review"
    reply_status: ReplyStatus = "none"
    pages_crawled: int = 0
    knowledge: SiteKnowledge
    audit_findings: list[AuditFinding] = Field(default_factory=list)
    top_gaps: list[PrioritizedGap] = Field(default_factory=list)
    outreach: OutreachDraft
    created_at: str
    updated_at: str
