from __future__ import annotations

import os
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class PlaywrightSource:
    """Shared Chromium lifecycle for the JS-heavy Indian job boards."""

    def __init__(self, headless: bool | None = None, timeout_ms: int = 60000):
        if headless is None:
            headless = os.getenv("HEADLESS", "true").strip().lower() not in {
                "0",
                "false",
                "no",
            }
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._playwright: Any = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "PlaywrightSource":
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context = self._browser.new_context(
            user_agent=USER_AGENT,
            locale="en-IN",
            viewport={"width": 1366, "height": 900},
        )
        self.page = self._context.new_page()
        self.page.set_default_timeout(self.timeout_ms)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._context is not None:
            self._context.close()
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
