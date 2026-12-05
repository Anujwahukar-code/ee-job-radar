#!/usr/bin/env python3
"""Debug helper: inspect Shine card DOM for the first few jobs."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.sources.browser import PlaywrightSource  # noqa: E402


def main() -> None:
    with PlaywrightSource(headless=True) as source:
        page = source.page
        assert page is not None
        page.goto(
            "https://www.shine.com/job-search/embedded-software-engineer-jobs-in-bengaluru",
            wait_until="domcontentloaded",
        )
        page.wait_for_timeout(5000)
        anchors = page.query_selector_all("a[href*='/jobs/']")
        print("anchors:", len(anchors))
        shown = 0
        for anchor in anchors:
            href = anchor.get_attribute("href") or ""
            if "/job-search/" in href:
                continue
            title = anchor.inner_text().strip()
            if len(title) < 4:
                continue
            print("\n=== TITLE:", title)
            print("HREF:", href)
            print(
                "TEXT:",
                anchor.evaluate(
                    """el => {
                        const c = el.closest('article')
                            || el.closest('div[class*=card]')
                            || el.parentElement;
                        return c ? c.innerText : el.innerText;
                    }"""
                )[:800].replace("\n", " | "),
            )
            print(
                "HTML:",
                anchor.evaluate(
                    """el => {
                        const c = el.closest('article')
                            || el.closest('div[class*=card]')
                            || el.parentElement;
                        return c ? c.outerHTML.slice(0, 1200) : '';
                    }"""
                ),
            )
            shown += 1
            if shown >= 3:
                break


if __name__ == "__main__":
    main()
