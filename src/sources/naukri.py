from __future__ import annotations

import logging
import os
import re
from urllib.parse import urlencode

from src.models import Job
from src.normalize import clean_text
from src.sources.browser import PlaywrightSource

logger = logging.getLogger(__name__)


class NaukriSource(PlaywrightSource):
    def __enter__(self) -> "NaukriSource":
        super().__enter__()
        cookie = os.getenv("NAUKRI_COOKIE", "").strip()
        if cookie and self._context is not None:
            cookies = []
            for part in cookie.split(";"):
                if "=" not in part:
                    continue
                name, value = part.split("=", 1)
                cookies.append(
                    {
                        "name": name.strip(),
                        "value": value.strip(),
                        "domain": ".naukri.com",
                        "path": "/",
                    }
                )
            if cookies:
                self._context.add_cookies(cookies)
                logger.info("Loaded %d Naukri cookies from NAUKRI_COOKIE", len(cookies))
        return self

    def search(self, keyword: str, location: str, max_pages: int = 1) -> list[Job]:
        assert self.page is not None
        jobs: list[Job] = []

        for page_number in range(1, max_pages + 1):
            url = self._search_url(keyword, location, page_number)
            try:
                self.page.goto(url, wait_until="domcontentloaded")
                self.page.wait_for_timeout(3500)
                self.page.mouse.wheel(0, 1800)
                self.page.wait_for_timeout(1200)
                cards = self.page.query_selector_all(
                    "div.srp-jobtuple-wrapper, article.jobTuple, div.cust-job-tuple"
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Naukri search failed for %s / %s: %s", keyword, location, exc)
                continue

            if not cards:
                logger.warning(
                    "Naukri returned 0 cards for %s / %s (page %d). "
                    "It may be showing a captcha or a changed layout.",
                    keyword,
                    location,
                    page_number,
                )

            for card in cards:
                job = self._parse_card(card, keyword, location)
                if job is not None:
                    jobs.append(job)

        logger.info("naukri/%s/%s: %d jobs", keyword, location, len(jobs))
        return jobs

    @staticmethod
    def _search_url(keyword: str, location: str, page: int) -> str:
        keyword_slug = re.sub(r"[^a-z0-9]+", "-", keyword.lower()).strip("-")
        location_slug = re.sub(r"[^a-z0-9]+", "-", location.lower()).strip("-")
        params = {"k": keyword, "l": location}
        if page > 1:
            params["page"] = str(page)
        return (
            f"https://www.naukri.com/{keyword_slug}-jobs-in-{location_slug}"
            f"?{urlencode(params)}"
        )

    @staticmethod
    def _text(element) -> str:  # noqa: ANN001
        return clean_text(element.inner_text()) if element else ""

    def _parse_card(self, card, keyword: str, location: str) -> Job | None:  # noqa: ANN001
        title_link = card.query_selector("a.title, a.jobTitle, h2 a")
        if title_link is None:
            title_link = card.query_selector("a[href*='job-listings']")
        if title_link is None:
            return None

        title = self._text(title_link)
        href = title_link.get_attribute("href") or ""
        if not title or not href or href.startswith(("javascript:", "#")):
            return None

        if href.startswith("/"):
            href = f"https://www.naukri.com{href}"

        company = self._text(card.query_selector("a.comp-name, span.comp-name, .comp-name"))
        job_location = (
            self._text(card.query_selector(".locWdth, .loc-wrap, .location, span.loc"))
            or location
        )
        experience = self._text(card.query_selector(".expwdth, .exp-wrap, .experience"))
        posted_at = self._text(
            card.query_selector(".job-post-day, .posted-day, span.job-post-day")
        )
        description = self._text(card.query_selector(".job-desc, .job-description"))

        source_id_match = re.search(r"-(\d+)(?:\?|$)", href)
        source_id = source_id_match.group(1) if source_id_match else href

        return Job(
            source="naukri",
            source_id=source_id,
            title=title,
            company=company or "Unknown",
            location=job_location,
            url=href,
            description=description,
            posted_at=posted_at or None,
            experience=experience or None,
            meta={"search_keyword": keyword, "search_location": location},
        )
