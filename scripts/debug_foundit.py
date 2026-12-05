#!/usr/bin/env python3
"""Debug helper for the Foundit search page."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.sources.browser import PlaywrightSource  # noqa: E402


def main() -> None:
    with PlaywrightSource(headless=True) as source:
        page = source.page
        assert page is not None
        url = "https://www.foundit.in/srp/results?query=embedded%20engineer&locations=bengaluru"
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        print("title:", page.title())
        print("url:", page.url)
        body = page.inner_text("body")
        print("body length:", len(body))
        print("body preview:", body[:2000].replace("\n", " | "))
        for selector in (
            "div.cardContainer",
            "div[class*='cardContainer']",
            "div[class*='srpResultCard']",
            "a[href*='/job']",
            "a[href*='/job-detail']",
            "div[class*='job']",
            "[data-job-id]",
        ):
            print(selector, "=>", len(page.query_selector_all(selector)))
        page.screenshot(path="foundit_debug.png", full_page=False)
        print("screenshot: foundit_debug.png")


if __name__ == "__main__":
    main()
