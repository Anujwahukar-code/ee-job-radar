from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    source: str
    source_id: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    posted_at: str | None = None
    salary: str | None = None
    experience: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    # Filled in by the scorer.
    score: float = 0.0
    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    reason: str = ""

    def fingerprint(self) -> str:
        """Stable cross-source identity: company + normalized title + city."""
        from src.normalize import normalize_company, normalize_location, normalize_title

        raw = "|".join(
            [
                normalize_company(self.company),
                normalize_title(self.title),
                normalize_location(self.location),
            ]
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()
