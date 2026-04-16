"""Utility helpers for the lead scraper agent."""
import re
import time
import random
import logging
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


def random_delay(min_sec: float = 1.5, max_sec: float = 4.0) -> None:
    """Sleep a random amount of time to mimic human browsing."""
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)


def clean_text(text: str) -> str:
    """Strip extra whitespace and newlines from text."""
    if not text:
        return ""
    return " ".join(text.split())


def is_valid_email(email: str) -> bool:
    """Basic email validation."""
    pattern = r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
    return bool(re.match(pattern, email))


def normalize_url(url: str) -> Optional[str]:
    """Ensure URL has a scheme; return None for clearly invalid values."""
    if not url:
        return None
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        parsed = urlparse(url)
        if parsed.netloc:
            return url
    except Exception:
        pass
    return None


def extract_domain(url: str) -> str:
    """Return the bare domain from a URL."""
    try:
        parsed = urlparse(url)
        return parsed.netloc.lower().replace("www.", "")
    except Exception:
        return ""


def deduplicate_leads(leads: list[dict]) -> list[dict]:
    """Remove duplicate leads based on profile URL or email."""
    seen_urls: set = set()
    seen_emails: set = set()
    unique: list[dict] = []
    for lead in leads:
        url = lead.get("profile_url", "")
        emails = [e.strip().lower() for e in lead.get("emails", "").split(",") if e.strip()]
        # Skip if we've seen both the URL and all emails already
        if url and url in seen_urls:
            continue
        if emails and all(e in seen_emails for e in emails):
            continue
        if url:
            seen_urls.add(url)
        for e in emails:
            seen_emails.add(e)
        unique.append(lead)
    return unique
