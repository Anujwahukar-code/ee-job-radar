#!/usr/bin/env python3
"""Debug helper: inspect Shine parsing and scores."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_config  # noqa: E402
from src.filter import hard_filter, keyword_score  # noqa: E402
from src.sources.shine import ShineSource  # noqa: E402


def main() -> None:
    config = load_config()
    profile = config["profile"]
    with ShineSource(headless=True) as source:
        jobs = source.search("embedded software engineer", "Bengaluru", 1)
    print(f"parsed: {len(jobs)}")
    for job in jobs:
        passed = hard_filter(job, profile)
        score, matched, missing = keyword_score(job, profile)
        print(
            f"{passed!s:5} | {score:5.1f} | {job.title[:55]:55} | "
            f"{job.company[:25]:25} | {job.location[:25]:25} | matched={matched[:4]}"
        )


if __name__ == "__main__":
    main()
