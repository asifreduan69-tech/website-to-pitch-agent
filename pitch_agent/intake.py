"""Stage 1: URL intake, normalization, SSRF protection, and reachability pre-check."""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from pitch_agent.models import IntakeResult

TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def normalize_url(raw_url: str) -> str:
    """Normalize a user-entered business URL and reject non-HTTP(S) schemes."""
    s = (raw_url or "").strip()
    if not s:
        raise ValueError("Website URL is required.")
    if "://" not in s:
        s = "https://" + s
    parsed = urlparse(s)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'. Use http or https.")
    if not parsed.hostname:
        raise ValueError("URL must include a valid domain name.")

    clean_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    path = parsed.path or "/"
    netloc = parsed.hostname.lower()
    if parsed.port and not (
        (parsed.scheme == "http" and parsed.port == 80)
        or (parsed.scheme == "https" and parsed.port == 443)
    ):
        netloc = f"{netloc}:{parsed.port}"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", urlencode(clean_query), ""))


def make_slug(url: str) -> str:
    host = (urlparse(url).hostname or "site").lower()
    if host.startswith("www."):
        host = host[4:]
    slug = re.sub(r"[^a-z0-9]+", "-", host).strip("-")
    return slug or "site"


def _is_private_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def assert_public_host(hostname: str, allow_local_for_tests: bool = False) -> None:
    """Prevent SSRF by blocking localhost, .local domains, and private/loopback IP addresses."""
    if allow_local_for_tests:
        return
    h = hostname.lower().strip(".")
    if h in ("localhost", "ip6-localhost") or h.endswith(".local") or h.endswith(".internal"):
        raise ValueError(f"Refusing to crawl local/internal host '{hostname}'.")

    # Direct IP literal check
    try:
        if _is_private_ip(h):
            raise ValueError(f"Refusing to crawl private or loopback IP '{hostname}'.")
        return
    except ValueError as exc:
        if "Refusing to crawl" in str(exc):
            raise

    # Resolve DNS and ensure no resolved IP is private/loopback
    try:
        infos = socket.getaddrinfo(h, None)
    except socket.gaierror as exc:
        raise ConnectionError(f"Could not resolve domain '{hostname}'. Check the spelling and try again.") from exc

    for info in infos:
        addr = info[4][0]
        if _is_private_ip(addr):
            raise ValueError(f"Domain '{hostname}' resolves to a private/internal IP and cannot be crawled.")


def run_intake(
    raw_url: str,
    niche: str,
    timeout_seconds: float = 12.0,
    user_agent: str = "AgenticStackPitchBot/1.0",
    allow_local_for_tests: bool = False,
) -> IntakeResult:
    """Validate URL + niche, check SSRF safety, and verify site reachability."""
    clean_niche = (niche or "").strip()
    if not clean_niche:
        return IntakeResult(ok=False, niche="", error="Please provide a business niche (e.g. dental clinic, coaching centre).")

    try:
        norm = normalize_url(raw_url)
    except ValueError as exc:
        return IntakeResult(ok=False, niche=clean_niche, error=str(exc))

    parsed = urlparse(norm)
    hostname = parsed.hostname or ""

    try:
        assert_public_host(hostname, allow_local_for_tests=allow_local_for_tests)
    except (ValueError, ConnectionError) as exc:
        return IntakeResult(ok=False, normalized_url=norm, domain=hostname, niche=clean_niche, error=str(exc))

    t0 = time.perf_counter()
    try:
        with httpx.Client(
            timeout=timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": user_agent},
        ) as client:
            resp = client.get(norm)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
    except httpx.TimeoutException:
        return IntakeResult(
            ok=False,
            normalized_url=norm,
            domain=hostname,
            niche=clean_niche,
            error=f"The website '{hostname}' timed out after {timeout_seconds:.0f}s.",
        )
    except httpx.ConnectError as exc:
        return IntakeResult(
            ok=False,
            normalized_url=norm,
            domain=hostname,
            niche=clean_niche,
            error=f"Could not connect to '{hostname}': {exc}",
        )
    except httpx.HTTPError as exc:
        return IntakeResult(
            ok=False,
            normalized_url=norm,
            domain=hostname,
            niche=clean_niche,
            error=f"Network error reaching '{hostname}': {exc}",
        )

    final_url = str(resp.url)
    final_host = (urlparse(final_url).hostname or hostname).lower()

    if resp.status_code == 403:
        return IntakeResult(
            ok=False,
            normalized_url=final_url,
            domain=final_host,
            niche=clean_niche,
            http_status=403,
            load_time_ms=elapsed_ms,
            error=f"The website '{final_host}' blocked automated access (HTTP 403).",
        )
    if resp.status_code >= 400:
        return IntakeResult(
            ok=False,
            normalized_url=final_url,
            domain=final_host,
            niche=clean_niche,
            http_status=resp.status_code,
            load_time_ms=elapsed_ms,
            error=f"The website '{final_host}' returned HTTP {resp.status_code}.",
        )

    return IntakeResult(
        ok=True,
        normalized_url=final_url,
        domain=final_host,
        slug=make_slug(final_url),
        niche=clean_niche,
        http_status=resp.status_code,
        load_time_ms=elapsed_ms,
    )
