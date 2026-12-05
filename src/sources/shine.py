from __future__ import annotations

import logging
import re

from src.models import Job
from src.normalize import clean_text
from src.sources.browser import PlaywrightSource

logger = logging.getLogger(__name__)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


class ShineSource(PlaywrightSource):
    def search(self, keyword: str, location: str, max_pages: int = 1) -> list[Job]:
        assert self.page is not None
        jobs: list[Job] = []

        for page_number in range(1, max_pages + 1):
            url = f"https://www.shine.com/job-search/{_slug(keyword)}-jobs-in-{_slug(location)}"
            if page_number > 1:
                url += f"-{page_number}"

            try:
                self.page.goto(url, wait_until="domcontentloaded")
                self.page.wait_for_timeout(4000)
                self.page.mouse.wheel(0, 2200)
                self.page.wait_for_timeout(1200)
                cards = self.page.query_selector_all(
                    "article[class*='result-card_card'], "
                    "article[itemtype='https://schema.org/ListItem']"
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Shine search failed for %s / %s: %s", keyword, location, exc)
                continue

            if not cards:
                logger.warning(
                    "Shine returned 0 cards for %s / %s (page %d).",
                    keyword,
                    location,
                    page_number,
                )

            for card in cards:
                job = self._parse_card(card, keyword, location)
                if job is not None:
                    jobs.append(job)

        logger.info("shine/%s/%s: %d jobs", keyword, location, len(jobs))
        return jobs

    @staticmethod
    def _text(element) -> str:  # noqa: ANN001
        return clean_text(element.inner_text()) if element else ""

    def _parse_card(self, card, keyword: str, location: str) -> Job | None:  # noqa: ANN001
        title_link = card.query_selector(
            "h2[itemprop='name'] a, a[class*='result-card_hit']"
        )
        if title_link is None:
            return None

        title = self._text(title_link) or (title_link.get_attribute("aria-label") or "").strip()
        href = title_link.get_attribute("href") or ""
        if not title or not href:
            return None
        if href.startswith("/"):
            href = f"https://www.shine.com{href}"

        company = self._text(card.query_selector("[class*='result-card_company']"))
        posted_at = self._text(card.query_selector("[class*='result-card_posted']"))
        meta = self._text(card.query_selector("[class*='result-card_meta']"))

        parts = [part.strip() for part in meta.split("|") if part.strip()]
        experience = parts[0] if parts else ""
        salary = parts[1] if len(parts) > 1 else ""
        job_location = parts[2] if len(parts) > 2 else location
        if not job_location or job_location.lower() == "not disclosed":
            job_location = location

        description = self._text(card)
        source_id_match = re.search(r"/(\d+)(?:\?|$)", href)
        source_id = source_id_match.group(1) if source_id_match else href

        return Job(
            source="shine",
            source_id=source_id,
            title=title,
            company=company or "Unknown",
            location=job_location,
            url=href,
            description=description,
            posted_at=posted_at or None,
            salary=salary or None,
            experience=experience or None,
            meta={"search_keyword": keyword, "search_location": location},
        )
