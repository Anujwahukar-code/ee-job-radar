#!/usr/bin/env python3
"""Debug helper: show why ATS jobs pass or fail the hard filters."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_config  # noqa: E402
from src.filter import experience_ok, location_ok, title_ok  # noqa: E402
from src.normalize import days_old, normalize_location  # noqa: E402
from src.sources import ats  # noqa: E402


def main() -> None:
    config = load_config()
    profile = config["profile"]
    jobs = ats.fetch_all(config["companies"])
    print(f"total fetched: {len(jobs)}")

    for job in jobs:
        location = normalize_location(job.location)
        if not any(
            token in location
            for token in ("india", "bengaluru", "bangalore", "hyderabad", "pune", "chennai")
        ):
            continue
        reasons = []
        if not location_ok(job, profile):
            reasons.append("location")
        if not title_ok(job, profile):
            reasons.append("title")
        if not experience_ok(job, profile):
            reasons.append("experience")
        age = days_old(job.posted_at)
        if age is not None and age > int(profile.get("max_age_days", 7)):
            reasons.append(f"age={age}")
        print(f"{job.source:12} | {job.title[:70]:70} | {job.location[:35]:35} | {job.posted_at} | {reasons}")


if __name__ == "__main__":
    main()
