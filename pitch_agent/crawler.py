"""Stage 2a: Polite robots.txt-compliant BFS crawler (up to 15 same-origin public pages)."""

from __future__ import annotations

import time
from collections import deque
from urllib.parse import urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from pitch_agent.models import CrawledPage

PRIORITY_PATH_HINTS = (
    "service", "treatment", "course", "program", "pricing", "price", "fee",
    "faq", "question", "about", "contact", "book", "appointment", "hour", "schedule",
)
SKIP_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".css", ".js", ".xml", ".json", ".zip", ".mp4", ".mp3", ".woff", ".woff2",
)


def _canonical(url: str) -> str:
    p = urlparse(url)
    path = p.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", "", ""))


def _priority_score(url: str) -> int:
    path = urlparse(url).path.lower()
    if path in ("", "/"):
        return 100
    for idx, hint in enumerate(PRIORITY_PATH_HINTS):
        if hint in path:
            return 50 - idx
    return 10


def _load_robots(client: httpx.Client, base_url: str, user_agent: str) -> RobotFileParser:
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = client.get(robots_url)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
        else:
            rp.parse([])  # No robots.txt -> allowed
    except httpx.HTTPError:
        rp.parse([])
    return rp


def crawl_website(
    start_url: str,
    max_pages: int = 15,
    timeout_seconds: float = 12.0,
    user_agent: str = "AgenticStackPitchBot/1.0",
) -> tuple[list[CrawledPage], Optional[str]]:
    """Crawl up to `max_pages` public same-origin pages while strictly respecting robots.txt.

    Returns (pages, warning_or_error_message).
    """
    start_canonical = _canonical(start_url)
    origin_host = (urlparse(start_canonical).hostname or "").lower()

    pages: list[CrawledPage] = []
    visited: set[str] = set()
    queue: list[str] = [start_canonical]

    with httpx.Client(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": user_agent},
    ) as client:
        rp = _load_robots(client, start_canonical, user_agent)
        if not rp.can_fetch(user_agent, start_canonical):
            return [], f"Crawling '{start_canonical}' is disallowed by robots.txt."

        while queue and len(pages) < max_pages:
            # Pop highest-priority URL so services/pricing/faq/contact/booking are visited first
            queue.sort(key=_priority_score, reverse=True)
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)

            if not rp.can_fetch(user_agent, url):
                continue

            t0 = time.perf_counter()
            try:
                resp = client.get(url)
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
            except httpx.HTTPError:
                continue

            ctype = (resp.headers.get("content-type") or "").lower()
            if resp.status_code >= 400 or ("text/html" not in ctype and "application/xhtml" not in ctype):
                continue

            html = resp.text
            soup = BeautifulSoup(html, "lxml")

            title = soup.title.get_text(" ", strip=True) if soup.title else ""
            meta_desc_tag = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "description"})
            meta_desc = (meta_desc_tag.get("content") or "").strip() if meta_desc_tag else ""
            viewport_tag = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "viewport"})
            h1_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h1") if h.get_text(strip=True)]

            imgs = soup.find_all("img")
            missing_alt = sum(1 for img in imgs if not (img.get("alt") or "").strip())

            # Collect same-origin links before stripping nav/footer for clean body text
            for a in soup.find_all("a", href=True):
                href = (a.get("href") or "").strip()
                if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                    continue
                abs_url = _canonical(urljoin(url, href))
                p = urlparse(abs_url)
                if p.scheme not in ("http", "https") or (p.hostname or "").lower() != origin_host:
                    continue
                if any(p.path.lower().endswith(ext) for ext in SKIP_EXTENSIONS):
                    continue
                if abs_url not in visited and abs_url not in queue:
                    queue.append(abs_url)

            # Extract clean visible text
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            clean_text = " ".join(soup.get_text(" ", strip=True).split())

            pages.append(
                CrawledPage(
                    url=url,
                    status_code=resp.status_code,
                    load_time_ms=elapsed_ms,
                    title=title,
                    meta_description=meta_desc,
                    h1_tags=h1_tags,
                    total_images=len(imgs),
                    images_missing_alt=missing_alt,
                    has_viewport_meta=viewport_tag is not None,
                    html=html,
                    text=clean_text[:12000],
                )
            )

    if not pages:
        return [], f"No readable HTML pages could be crawled from '{start_url}'."
    return pages, None
