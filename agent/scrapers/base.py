"""
Base scraper class with shared Playwright browser management.
All platform scrapers inherit from this.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Optional

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    sync_playwright,
)

from agent.utils.helpers import random_delay

logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """Shared browser lifecycle and navigation helpers."""

    USER_AGENTS = [
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.2 Safari/605.1.15"
        ),
        (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/121.0.0.0 Safari/537.36"
        ),
    ]

    def __init__(self, headless: bool = True, proxy: Optional[str] = None) -> None:
        self.headless = headless
        self.proxy = proxy
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Launch browser and create a stealth context."""
        import random

        self._playwright = sync_playwright().start()
        launch_kwargs: dict = {"headless": self.headless}
        if self.proxy:
            launch_kwargs["proxy"] = {"server": self.proxy}

        self._browser = self._playwright.chromium.launch(**launch_kwargs)

        ua = random.choice(self.USER_AGENTS)
        self._context = self._browser.new_context(
            user_agent=ua,
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            timezone_id="America/New_York",
            # Mask automation signals
            java_script_enabled=True,
        )
        # Mask webdriver flag
        self._context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self.page = self._context.new_page()
        logger.info("Browser started (headless=%s)", self.headless)

    def stop(self) -> None:
        """Close browser and playwright cleanly."""
        try:
            if self._context:
                self._context.close()
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception as exc:
            logger.warning("Error during browser teardown: %s", exc)

    def __enter__(self) -> "BaseScraper":
        self.start()
        return self

    def __exit__(self, *_) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Navigation helpers
    # ------------------------------------------------------------------

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 30_000) -> bool:
        """Navigate to a URL; return False on error."""
        try:
            self.page.goto(url, wait_until=wait_until, timeout=timeout)
            random_delay(1.0, 2.5)
            return True
        except Exception as exc:
            logger.warning("Navigation failed for %s: %s", url, exc)
            return False

    def get_text(self, selector: str, default: str = "") -> str:
        """Return inner text of first matching element or default."""
        try:
            el = self.page.query_selector(selector)
            if el:
                return el.inner_text().strip()
        except Exception:
            pass
        return default

    def get_attribute(self, selector: str, attr: str, default: str = "") -> str:
        try:
            el = self.page.query_selector(selector)
            if el:
                return el.get_attribute(attr) or default
        except Exception:
            pass
        return default

    def page_html(self) -> str:
        try:
            return self.page.content()
        except Exception:
            return ""

    def page_text(self) -> str:
        try:
            return self.page.inner_text("body")
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abstractmethod
    def search(self, keywords: list[str], max_results: int) -> list[dict]:
        """
        Search for leads matching keywords.
        Returns a list of raw lead dicts.
        """
        ...
