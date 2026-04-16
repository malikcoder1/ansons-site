"""
Contact information extractor.
Parses raw HTML / text for emails, phone numbers, and social handles.
"""
import re
import logging
from typing import Optional
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Common junk emails to skip
JUNK_EMAIL_PATTERNS = re.compile(
    r"(example|noreply|no-reply|donotreply|test@|sentry|wix|wordpress|"
    r"support@sentry|privacy@|legal@|postmaster@|bounce@|mailer-daemon)",
    re.IGNORECASE,
)

EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,255}\.[a-zA-Z]{2,10}",
    re.IGNORECASE,
)

PHONE_RE = re.compile(
    r"(?:\+?\d[\d\s\-\(\)\.]{7,}\d)"
)

INSTAGRAM_RE = re.compile(r"(?:instagram\.com/|@)([A-Za-z0-9._]{1,30})")
FACEBOOK_RE  = re.compile(r"facebook\.com/([A-Za-z0-9.\-_]{1,50})")
LINKEDIN_RE  = re.compile(r"linkedin\.com/(?:company|in)/([A-Za-z0-9.\-_]{1,80})")


def extract_emails_from_text(text: str) -> list[str]:
    """Find all emails in a text blob, filtering junk."""
    if not text:
        return []
    found = EMAIL_RE.findall(text)
    clean: list[str] = []
    seen: set = set()
    for email in found:
        email_lower = email.lower()
        if email_lower in seen:
            continue
        seen.add(email_lower)
        if JUNK_EMAIL_PATTERNS.search(email_lower):
            continue
        # Skip image/font file extensions accidentally matched
        if re.search(r"\.(png|jpg|jpeg|gif|svg|woff|ttf|eot|css|js)$", email_lower):
            continue
        clean.append(email)
    return clean


def extract_emails_from_html(html: str) -> list[str]:
    """Extract emails from raw HTML, including mailto: links."""
    soup = BeautifulSoup(html, "html.parser")
    emails: list[str] = []

    # mailto: links
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip()
            if addr:
                emails.append(addr)

    # General text scan
    text = soup.get_text(separator=" ")
    emails.extend(extract_emails_from_text(text))

    # Also scan raw HTML for obfuscated emails like "name [at] domain"
    obfuscated = re.sub(
        r"\s*\[at\]\s*", "@",
        re.sub(r"\s*\(at\)\s*", "@", html),
        flags=re.IGNORECASE,
    )
    emails.extend(extract_emails_from_text(obfuscated))

    # Deduplicate preserving order
    seen: set = set()
    result: list[str] = []
    for e in emails:
        key = e.lower()
        if key not in seen:
            seen.add(key)
            result.append(e)
    return result


def extract_phones_from_text(text: str) -> list[str]:
    """Find phone numbers in text."""
    if not text:
        return []
    found = PHONE_RE.findall(text)
    return [p.strip() for p in found if len(re.sub(r"\D", "", p)) >= 7]


def extract_social_handles(text: str, html: str = "") -> dict[str, str]:
    """Extract social media handles/links from text or HTML."""
    combined = text + " " + html
    handles: dict[str, str] = {}

    ig_match = INSTAGRAM_RE.search(combined)
    if ig_match:
        handles["instagram"] = ig_match.group(1)

    fb_match = FACEBOOK_RE.search(combined)
    if fb_match:
        handles["facebook"] = fb_match.group(1)

    li_match = LINKEDIN_RE.search(combined)
    if li_match:
        handles["linkedin"] = li_match.group(1)

    return handles


def extract_website_from_bio(bio: str) -> Optional[str]:
    """Pull a URL out of a bio string."""
    url_re = re.compile(
        r"(https?://[^\s\'\"\<\>]+|[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?)"
    )
    match = url_re.search(bio)
    if match:
        url = match.group(0)
        if not url.startswith("http"):
            url = "https://" + url
        return url
    return None
