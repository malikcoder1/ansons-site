"""
Facebook lead scraper.

Strategy:
  1. Discover Facebook Pages via DuckDuckGo (site:facebook.com + keyword).
  2. Visit each page's About section (facebook.com/<page>/about) to extract
     contact info, website, email, and phone.
  3. Visit the external website for additional email harvesting.

NOTE: Intended for research / authorized use only.
      Respect Facebook's Terms of Service and applicable laws.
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


class FacebookScraper(BaseScraper):
    """Scrape Facebook Pages for clothing/sportswear leads."""

    BASE_URL = "https://www.facebook.com"
    DDG_URL = "https://duckduckgo.com/html/?q="

    def search(self, keywords: list[str], max_results: int = 30) -> list[dict]:
        """
        Search Facebook Pages via DuckDuckGo then visit each page.

        Returns:
            List of lead dicts with keys:
            platform, page_name, profile_url, category, about,
            website, emails, phones, address
        """
        leads: list[dict] = []
        seen_pages: set[str] = set()

        for keyword in keywords:
            if len(leads) >= max_results:
                break
            logger.info("[Facebook] Searching for: %s", keyword)
            page_slugs = self._discover_pages_via_ddg(keyword, limit=10)

            for slug in page_slugs:
                if len(leads) >= max_results:
                    break
                if slug.lower() in seen_pages:
                    continue
                seen_pages.add(slug.lower())

                lead = self._scrape_page(slug)
                if lead:
                    leads.append(lead)
                    logger.info(
                        "[Facebook] Found lead: %s — emails: %s",
                        slug,
                        lead.get("emails"),
                    )
                random_delay(2.5, 5.0)

        logger.info("[Facebook] Total leads collected: %d", len(leads))
        return leads

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _discover_pages_via_ddg(self, keyword: str, limit: int = 10) -> list[str]:
        """Use DuckDuckGo to find Facebook Page URLs."""
        query = f'site:facebook.com "{keyword}" -"login" -"signup"'
        url = self.DDG_URL + quote_plus(query)

        if not self.goto(url, wait_until="domcontentloaded", timeout=20_000):
            return []

        slugs: list[str] = []
        try:
            links = self.page.query_selector_all("a.result__url, a.result__a")
            for link in links:
                href = link.get_attribute("href") or ""
                slug = self._slug_from_url(href)
                if slug and slug not in slugs:
                    slugs.append(slug)
                if len(slugs) >= limit:
                    break
        except Exception as exc:
            logger.warning("[Facebook] DDG parse error: %s", exc)

        return slugs

    def _slug_from_url(self, url: str) -> Optional[str]:
        """Extract a Facebook page slug from a URL."""
        # Matches facebook.com/<slug> — skips login, signup, groups, events, etc.
        skip = {
            "login", "signup", "sharer", "share", "groups",
            "events", "pages", "photo", "video", "watch", "marketplace",
            "help", "privacy", "legal", "policies", "about", "",
        }
        m = re.search(
            r"facebook\.com/([A-Za-z0-9.\-_]{2,80})(?:/|$|\?|#)", url
        )
        if m:
            slug = m.group(1)
            if slug.lower() not in skip and not slug.startswith("pg/"):
                return slug
        return None

    def _scrape_page(self, slug: str) -> Optional[dict]:
        """Visit a Facebook Page About section and extract contact data."""
        about_url = f"{self.BASE_URL}/{slug}/about"
        if not self.goto(about_url, wait_until="domcontentloaded", timeout=30_000):
            return None

        html = self.page_html()
        text = self.page_text()

        # Skip login walls
        if "You must log in" in text or "log in to Facebook" in text.lower():
            logger.debug("[Facebook] Login wall hit for: %s", slug)
            # Try the public page instead
            if not self.goto(f"{self.BASE_URL}/{slug}", wait_until="domcontentloaded", timeout=25_000):
                return None
            html = self.page_html()
            text = self.page_text()

        # -- Page name --
        page_name = ""
        name_selectors = ['meta[property="og:title"]', "h1", "title"]
        for sel in name_selectors:
            if sel.startswith("meta"):
                page_name = self.get_attribute(sel, "content")
            else:
                page_name = self.get_text(sel)
            if page_name:
                break
        page_name = clean_text(page_name)

        # -- Category --
        category = self.get_text('[data-testid="page-category"], div[class*="category"]')

        # -- About / description --
        about = self.get_attribute('meta[name="description"]', "content") or \
                self.get_attribute('meta[property="og:description"]', "content")
        about = clean_text(about)[:300]

        # -- Website --
        website_url = ""
        # Look for external links in the about section
        try:
            link_els = self.page.query_selector_all("a[href*='://']")
            for el in link_els:
                href = el.get_attribute("href") or ""
                if (
                    "facebook.com" not in href
                    and "instagram.com" not in href
                    and href.startswith("http")
                ):
                    website_url = href
                    break
        except Exception:
            pass

        if not website_url:
            website_url = extract_website_from_bio(text) or ""

        website_url = normalize_url(website_url) or ""

        # -- Emails --
        emails: list[str] = []
        emails.extend(extract_emails_from_html(html))
        emails.extend(extract_emails_from_text(text))

        # -- Phones --
        phones = extract_phones_from_text(text)

        # -- Address (basic) --
        address = ""
        addr_re = re.search(
            r"(\d+\s[\w\s,\.]+(?:Street|St|Avenue|Ave|Road|Rd|Blvd|Drive|Dr|Lane|Ln)[^\n]*)",
            text,
            re.IGNORECASE,
        )
        if addr_re:
            address = addr_re.group(0).strip()[:150]

        # -- Visit external website for more emails --
        if website_url:
            extra_emails, extra_phones = self._scrape_external_site(website_url)
            emails.extend(extra_emails)
            phones.extend(extra_phones)

        emails = list(dict.fromkeys(e.lower() for e in emails))
        phones = list(dict.fromkeys(phones))

        if not emails and not website_url:
            return None

        return {
            "platform": "Facebook",
            "handle": slug,
            "full_name": page_name,
            "profile_url": f"{self.BASE_URL}/{slug}",
            "bio": about,
            "category": category,
            "website": website_url,
            "emails": ", ".join(emails),
            "phones": ", ".join(phones[:3]),
        }

    def _scrape_external_site(self, url: str) -> tuple[list[str], list[str]]:
        """Harvest emails & phones from an external website."""
        emails: list[str] = []
        phones: list[str] = []

        def _harvest(page_html: str, page_text: str) -> None:
            emails.extend(extract_emails_from_html(page_html))
            phones.extend(extract_phones_from_text(page_text))

        if self.goto(url, wait_until="domcontentloaded", timeout=20_000):
            _harvest(self.page_html(), self.page_text())

        contact_paths = ["/contact", "/contact-us", "/about", "/about-us"]
        base = url.rstrip("/")
        for path in contact_paths:
            if emails:
                break
            if self.goto(base + path, wait_until="domcontentloaded", timeout=15_000):
                _harvest(self.page_html(), self.page_text())

        emails = list(dict.fromkeys(e.lower() for e in emails))
        phones = list(dict.fromkeys(phones))
        return emails, phones
