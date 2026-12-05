from __future__ import annotations

import logging
import re
from urllib.parse import quote

from src.models import Job
from src.normalize import clean_text
from src.sources.browser import PlaywrightSource

logger = logging.getLogger(__name__)


class FounditSource(PlaywrightSource):
    def search(self, keyword: str, location: str, max_pages: int = 1) -> list[Job]:
        assert self.page is not None
        jobs: list[Job] = []

        for page_number in range(1, max_pages + 1):
            start = (page_number - 1) * 20
            url = (
                "https://www.foundit.in/srp/results"
                f"?query={quote(keyword)}&locations={quote(location)}&start={start}"
            )
            try:
                self.page.goto(url, wait_until="domcontentloaded")
                self.page.wait_for_timeout(4000)
                self.page.mouse.wheel(0, 2200)
                self.page.wait_for_timeout(1200)
                cards = self.page.query_selector_all("div.cardContainer")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Foundit search failed for %s / %s: %s", keyword, location, exc)
                continue

            if not cards:
                logger.warning(
                    "Foundit returned 0 cards for %s / %s (page %d). "
                    "The page is JS-rendered; check the selectors.",
                    keyword,
                    location,
                    page_number,
                )

            for card in cards:
                job = self._parse_card(card, keyword, location)
                if job is not None:
                    jobs.append(job)

        logger.info("foundit/%s/%s: %d jobs", keyword, location, len(jobs))
        return jobs

    @staticmethod
    def _text(element) -> str:  # noqa: ANN001
        return clean_text(element.inner_text()) if element else ""

    def _parse_card(self, card, keyword: str, location: str) -> Job | None:  # noqa: ANN001
        anchor = card.query_selector("a[href*='/job']") or card.query_selector("a")
        if anchor is None:
            return None

        title = self._text(card.query_selector(".jobTitle")) or self._text(anchor)
        href = anchor.get_attribute("href") or ""
        if not title or not href:
            return None
        if href.startswith("/"):
            href = f"https://www.foundit.in{href}"

        company = self._text(card.query_selector(".companyName")) or self._text(
            card.query_selector(".company-name")
        )
        details = [
            clean_text(element.inner_text())
            for element in card.query_selector_all(".details")
        ]
        job_location = details[0] if details else location
        experience = details[1] if len(details) > 1 else ""

        card_text = self._text(card)
        posted_at = ""
        for line in card_text.splitlines():
            lowered = line.lower()
            if "posted" in lowered or "ago" in lowered:
                posted_at = line
                break

        source_id_match = re.search(r"/(\d+)(?:\?|$)", href)
        source_id = source_id_match.group(1) if source_id_match else href

        return Job(
            source="foundit",
            source_id=source_id,
            title=title,
            company=company or "Unknown",
            location=job_location,
            url=href,
            description=card_text,
            posted_at=posted_at or None,
            experience=experience or None,
            meta={"search_keyword": keyword, "search_location": location},
        )
