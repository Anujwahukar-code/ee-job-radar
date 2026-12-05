#!/usr/bin/env python3
"""Debug helper for the Naukri search page."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.sources.browser import PlaywrightSource  # noqa: E402


def main() -> None:
    with PlaywrightSource(headless=True) as source:
        page = source.page
        assert page is not None
        url = "https://www.naukri.com/embedded-software-engineer-jobs-in-bengaluru"
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        print("title:", page.title())
        print("url:", page.url)
        body = page.inner_text("body")
        print("body length:", len(body))
        print("body preview:", body[:2500].replace("\n", " | "))
        for selector in (
            "div.srp-jobtuple-wrapper",
            "article.jobTuple",
            "div.cust-job-tuple",
            "div[class*='jobTuple']",
            "a.title",
            "a[href*='job-listings']",
            "div[class*='srp-jobtuple']",
        ):
            print(selector, "=>", len(page.query_selector_all(selector)))
        page.screenshot(path="naukri_debug.png", full_page=False)
        print("screenshot: naukri_debug.png")


if __name__ == "__main__":
    main()
