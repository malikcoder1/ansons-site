"""
Instagram lead scraper.

Strategy:
  1. Search Instagram via DuckDuckGo (avoids login wall for initial discovery).
  2. For each profile found, visit instagram.com/<handle> to read bio + external link.
  3. Visit the external website (if any) to extract contact emails.
  4. Extract any email addresses directly from the bio text.

NOTE: This scraper is intended for research / authorized use only.
      Respect Instagram's Terms of Service and applicable laws.
"""
from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

from agent.extractors.contact import (
    extract_emails_from_html,
    extract_emails_from_text,
    extract_phones_from_text,
    extract_website_from_bio,
)
from agent.scrapers.base import BaseScraper
from agent.utils.helpers import clean_text, normalize_url, random_delay

logger = logging.getLogger(__name__)

# Hashtags/search terms we use to find clothing brands & sports clubs
DEFAULT_IG_QUERIES = [
    "clothing brand Instagram",
    "sportswear brand Instagram",
    "sports club official Instagram",
    "athletic wear brand Instagram",
    "activewear brand Instagram",
]


class InstagramScraper(BaseScraper):
    """Scrape Instagram profiles for clothing/sportswear leads."""

    BASE_URL = "https://www.instagram.com"
    DDG_URL = "https://duckduckgo.com/html/?q="

    def search(self, keywords: list[str], max_results: int = 30) -> list[dict]:
        """
        Search Instagram profiles via DuckDuckGo then visit each profile.

        Args:
            keywords: list of niche keywords (e.g. ["sportswear brand", "football club"])
            max_results: max number of leads to collect across all keywords

        Returns:
            List of lead dicts with keys:
            platform, handle, profile_url, full_name, bio, website,
            emails, phones, category
        """
        leads: list[dict] = []
        seen_handles: set[str] = set()

        for keyword in keywords:
            if len(leads) >= max_results:
                break
            logger.info("[Instagram] Searching for: %s", keyword)
            handles = self._discover_handles_via_ddg(keyword, limit=10)
            for handle in handles:
                if len(leads) >= max_results:
                    break
                if handle.lower() in seen_handles:
                    continue
                seen_handles.add(handle.lower())
                lead = self._scrape_profile(handle)
                if lead:
                    leads.append(lead)
                    logger.info(
                        "[Instagram] Found lead: @%s — emails: %s",
                        handle,
                        lead.get("emails"),
                    )
                random_delay(2.0, 4.5)

        logger.info("[Instagram] Total leads collected: %d", len(leads))
        return leads

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _discover_handles_via_ddg(self, keyword: str, limit: int = 10) -> list[str]:
        """Use DuckDuckGo HTML search to find Instagram profile URLs."""
        query = f'site:instagram.com {keyword}'
        url = self.DDG_URL + quote_plus(query)

        if not self.goto(url, wait_until="domcontentloaded", timeout=20_000):
            return []

        handles: list[str] = []
        try:
            # DuckDuckGo HTML results
            links = self.page.query_selector_all("a.result__url, a.result__a")
            for link in links:
                href = link.get_attribute("href") or ""
                handle = self._handle_from_url(href)
                if handle and handle not in handles:
                    handles.append(handle)
                if len(handles) >= limit:
                    break
        except Exception as exc:
            logger.warning("[Instagram] DDG parse error: %s", exc)

        return handles

    def _handle_from_url(self, url: str) -> Optional[str]:
        """Extract Instagram handle from a URL string."""
        # Match instagram.com/<handle> — skip special pages
        m = re.search(r"instagram\.com/([A-Za-z0-9._]{1,30})/?(?:\?|$|#)", url)
        if m:
            handle = m.group(1)
            skip = {"p", "reel", "stories", "explore", "accounts", "tv", "direct", ""}
            if handle.lower() not in skip:
                return handle
        return None

    def _scrape_profile(self, handle: str) -> Optional[dict]:
        """Visit an Instagram profile page and extract lead data."""
        profile_url = f"{self.BASE_URL}/{handle}/"
        if not self.goto(profile_url, wait_until="domcontentloaded", timeout=25_000):
            return None

        # Check for login wall / "page not found"
        html = self.page_html()
        page_text = self.page_text()

        if "Page Not Found" in page_text or "isn't available" in page_text:
            logger.debug("[Instagram] Profile not found: %s", handle)
            return None

        # -- Extract bio --
        bio = ""
        bio_selectors = [
            "div.-vDIg span",       # older layout
            "span._ap3a",           # newer layout
            'meta[name="description"]',  # fallback: meta description
        ]
        for sel in bio_selectors:
            if sel.startswith("meta"):
                bio = self.get_attribute(sel, "content")
            else:
                bio = self.get_text(sel)
            if bio:
                break

        bio = clean_text(bio)

        # -- Full name --
        full_name = ""
        name_selectors = ["h2._aacl", "h1", 'meta[property="og:title"]']
        for sel in name_selectors:
            if sel.startswith("meta"):
                full_name = self.get_attribute(sel, "content")
            else:
                full_name = self.get_text(sel)
            if full_name:
                break
        full_name = clean_text(full_name)

        # -- Category --
        category = ""
        cat_selectors = ["div._aa_o", "div[class*='category']"]
        for sel in cat_selectors:
            category = self.get_text(sel)
            if category:
                break

        # -- External website from bio --
        website_url = ""
        # Try dedicated link element first
        website_link_sel = "a[href*='://'][rel*='nofollow'], a[class*='_a6hd'], div._aa_c a"
        try:
            els = self.page.query_selector_all(website_link_sel)
            for el in els:
                href = el.get_attribute("href") or ""
                if href.startswith("http") and "instagram.com" not in href:
                    website_url = href
                    break
        except Exception:
            pass

        if not website_url:
            website_url = extract_website_from_bio(bio) or ""

        website_url = normalize_url(website_url) or ""

        # -- Emails from bio --
        emails_from_bio = extract_emails_from_text(bio)
        emails_from_bio.extend(extract_emails_from_text(page_text))

        # -- Visit external website to find more contact info --
        emails_from_site: list[str] = []
        phones: list[str] = []
        if website_url:
            emails_from_site, phones = self._scrape_external_site(website_url)

        all_emails = list(dict.fromkeys(
            [e.lower() for e in emails_from_bio + emails_from_site]
        ))

        if not all_emails and not website_url:
            # No useful contact info — skip
            return None

        return {
            "platform": "Instagram",
            "handle": handle,
            "full_name": full_name,
            "profile_url": profile_url,
            "bio": bio[:300],
            "category": category,
            "website": website_url,
            "emails": ", ".join(all_emails),
            "phones": ", ".join(phones[:3]),
        }

    def _scrape_external_site(self, url: str) -> tuple[list[str], list[str]]:
        """
        Visit an external website and its contact page to harvest emails & phones.
        Returns (emails, phones).
        """
        emails: list[str] = []
        phones: list[str] = []

        def _harvest(page_html: str, page_text: str) -> None:
            emails.extend(extract_emails_from_html(page_html))
            phones.extend(extract_phones_from_text(page_text))

        # Main page
        if self.goto(url, wait_until="domcontentloaded", timeout=20_000):
            _harvest(self.page_html(), self.page_text())

        # Try /contact page
        contact_paths = ["/contact", "/contact-us", "/about", "/about-us"]
        base = url.rstrip("/")
        for path in contact_paths:
            if emails:
                break
            contact_url = base + path
            if self.goto(contact_url, wait_until="domcontentloaded", timeout=15_000):
                _harvest(self.page_html(), self.page_text())

        # Deduplicate
        emails = list(dict.fromkeys(e.lower() for e in emails))
        phones = list(dict.fromkeys(phones))

        return emails, phones
