"""
LinkedIn lead scraper.

Strategy:
  1. Discover LinkedIn Company Pages via DuckDuckGo (site:linkedin.com/company + keyword).
  2. Visit each company page to extract name, description, website, industry.
  3. Visit the company's external website to harvest contact emails.

NOTE: LinkedIn aggressively blocks automated access.
      This scraper uses public page data only and is intended for
      research / authorized use only. Respect LinkedIn's ToS.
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


class LinkedInScraper(BaseScraper):
    """Scrape LinkedIn Company Pages for clothing/sportswear leads."""

    BASE_URL = "https://www.linkedin.com"
    DDG_URL = "https://duckduckgo.com/html/?q="

    def search(self, keywords: list[str], max_results: int = 30) -> list[dict]:
        """
        Search LinkedIn company pages via DuckDuckGo then visit each.

        Returns:
            List of lead dicts with keys:
            platform, handle, full_name, profile_url, bio,
            category, website, emails, phones
        """
        leads: list[dict] = []
        seen_slugs: set[str] = set()

        for keyword in keywords:
            if len(leads) >= max_results:
                break
            logger.info("[LinkedIn] Searching for: %s", keyword)
            slugs = self._discover_companies_via_ddg(keyword, limit=10)

            for slug in slugs:
                if len(leads) >= max_results:
                    break
                if slug.lower() in seen_slugs:
                    continue
                seen_slugs.add(slug.lower())

                lead = self._scrape_company(slug)
                if lead:
                    leads.append(lead)
                    logger.info(
                        "[LinkedIn] Found lead: %s — emails: %s",
                        slug,
                        lead.get("emails"),
                    )
                random_delay(3.0, 6.0)  # LinkedIn rate-limit avoidance

        logger.info("[LinkedIn] Total leads collected: %d", len(leads))
        return leads

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _discover_companies_via_ddg(self, keyword: str, limit: int = 10) -> list[str]:
        """Use DuckDuckGo to find LinkedIn company page slugs."""
        query = f'site:linkedin.com/company "{keyword}"'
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
            logger.warning("[LinkedIn] DDG parse error: %s", exc)

        return slugs

    def _slug_from_url(self, url: str) -> Optional[str]:
        """Extract LinkedIn company slug from a URL."""
        m = re.search(
            r"linkedin\.com/company/([A-Za-z0-9\-_.]{1,100})(?:/|$|\?|#)", url
        )
        if m:
            return m.group(1).strip("/")
        return None

    def _scrape_company(self, slug: str) -> Optional[dict]:
        """Visit a LinkedIn Company page and extract lead data."""
        company_url = f"{self.BASE_URL}/company/{slug}/"
        if not self.goto(company_url, wait_until="domcontentloaded", timeout=30_000):
            return None

        html = self.page_html()
        text = self.page_text()

        # LinkedIn often redirects to login — detect and fall back to about page
        if "Join LinkedIn" in text or "Sign in" in text[:500]:
            logger.debug("[LinkedIn] Auth wall for %s, trying /about", slug)
            about_url = f"{self.BASE_URL}/company/{slug}/about/"
            if not self.goto(about_url, wait_until="domcontentloaded", timeout=25_000):
                return None
            html = self.page_html()
            text = self.page_text()

        # -- Company name --
        company_name = ""
        name_selectors = [
            'meta[property="og:title"]',
            'h1[class*="org-top-card"]',
            "h1",
            "title",
        ]
        for sel in name_selectors:
            if sel.startswith("meta"):
                company_name = self.get_attribute(sel, "content")
            else:
                company_name = self.get_text(sel)
            if company_name:
                break
        company_name = clean_text(company_name)
        # Remove " | LinkedIn" suffix
        company_name = re.sub(r"\s*[\|\-]\s*LinkedIn.*$", "", company_name).strip()

        # -- Industry / category --
        category = ""
        industry_re = re.search(
            r"(Apparel|Fashion|Sportswear|Athletic|Clothing|Sports|Retail|"
            r"Footwear|Textile)[^\n]{0,50}",
            text,
            re.IGNORECASE,
        )
        if industry_re:
            category = industry_re.group(0).strip()

        # -- Description from meta --
        description = (
            self.get_attribute('meta[name="description"]', "content")
            or self.get_attribute('meta[property="og:description"]', "content")
        )
        description = clean_text(description)[:300]

        # -- External website --
        website_url = ""
        try:
            # LinkedIn places website under "About" section links
            els = self.page.query_selector_all("a[href*='://']")
            for el in els:
                href = el.get_attribute("href") or ""
                if (
                    href.startswith("http")
                    and "linkedin.com" not in href
                    and "microsoft.com" not in href
                    and "lnkd.in" not in href
                ):
                    website_url = href
                    break
        except Exception:
            pass

        if not website_url:
            website_url = extract_website_from_bio(text) or ""

        website_url = normalize_url(website_url) or ""

        # -- Emails & phones from the LinkedIn page text --
        emails: list[str] = []
        phones: list[str] = []
        emails.extend(extract_emails_from_html(html))
        emails.extend(extract_emails_from_text(text))
        phones.extend(extract_phones_from_text(text))

        # -- Visit external website for more contact info --
        if website_url:
            extra_emails, extra_phones = self._scrape_external_site(website_url)
            emails.extend(extra_emails)
            phones.extend(extra_phones)

        emails = list(dict.fromkeys(e.lower() for e in emails))
        phones = list(dict.fromkeys(phones))

        if not emails and not website_url:
            return None

        return {
            "platform": "LinkedIn",
            "handle": slug,
            "full_name": company_name,
            "profile_url": company_url,
            "bio": description,
            "category": category,
            "website": website_url,
            "emails": ", ".join(emails),
            "phones": ", ".join(phones[:3]),
        }

    def _scrape_external_site(self, url: str) -> tuple[list[str], list[str]]:
        """Harvest emails & phones from an external company website."""
        emails: list[str] = []
        phones: list[str] = []

        def _harvest(page_html: str, page_text: str) -> None:
            emails.extend(extract_emails_from_html(page_html))
            phones.extend(extract_phones_from_text(page_text))

        if self.goto(url, wait_until="domcontentloaded", timeout=20_000):
            _harvest(self.page_html(), self.page_text())

        contact_paths = ["/contact", "/contact-us", "/about", "/about-us", "/team"]
        base = url.rstrip("/")
        for path in contact_paths:
            if emails:
                break
            if self.goto(base + path, wait_until="domcontentloaded", timeout=15_000):
                _harvest(self.page_html(), self.page_text())

        emails = list(dict.fromkeys(e.lower() for e in emails))
        phones = list(dict.fromkeys(phones))
        return emails, phones
