#!/usr/bin/env python3
"""Detect the ATS behind a company careers URL and print a companies.yaml snippet."""
from __future__ import annotations

import re
import sys

import requests

USER_AGENT = "Mozilla/5.0 (compatible; ee-job-radar/0.1)"

PATTERNS = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([A-Za-z0-9_-]+)")),
    ("lever", re.compile(r"jobs\.lever\.co/([A-Za-z0-9_-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)")),
    ("smartrecruiters", re.compile(r"careers\.smartrecruiters\.com/([A-Za-z0-9_-]+)")),
]
WORKDAY = re.compile(
    r"https?://([A-Za-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/"
    r"(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)"
)


def detect(text: str) -> tuple[str | None, object]:
    for name, pattern in PATTERNS:
        match = pattern.search(text)
        if match:
            return name, match.group(1)

    match = WORKDAY.search(text)
    if match:
        return "workday", {
            "tenant": match.group(1),
            "wd": match.group(2),
            "site": match.group(3),
        }
    return None, None


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python scripts/discover_ats.py <careers-url>")
        raise SystemExit(1)

    url = sys.argv[1]
    kind, value = detect(url)
    if not kind:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        kind, value = detect(response.text)

    if not kind:
        print("No known ATS detected. Check the page source or the browser network tab.")
        return

    print(f"Detected: {kind}")
    if kind == "workday":
        assert isinstance(value, dict)
        print("workday:")
        print(f'  - tenant: "{value["tenant"]}"')
        print(f'    wd: "{value["wd"]}"')
        print(f'    site: "{value["site"]}"')
        print('    searches: [embedded, firmware]')
        print("    max_pages: 1")
    elif kind == "greenhouse":
        print("greenhouse:")
        print(f'  - token: "{value}"')
    elif kind in {"lever", "ashby"}:
        print(f"{kind}:")
        print(f'  - slug: "{value}"')
    else:
        print("smartrecruiters:")
        print(f'  - company: "{value}"')


if __name__ == "__main__":
    main()
