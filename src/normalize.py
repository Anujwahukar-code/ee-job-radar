from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup
from dateutil import parser as date_parser

_WHITESPACE = re.compile(r"\s+")
_SENIORITY = re.compile(
    r"\b(senior|sr|staff|principal|lead|manager|director|head|vp|intern|internship|trainee|fresher)\b",
    re.IGNORECASE,
)
_LOCATION_ALIASES = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "gurgaon": "gurugram",
    "new delhi": "delhi",
    "ncr": "delhi ncr",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "mysore": "mysuru",
}


def clean_text(value: object) -> str:
    if value is None:
        return ""
    soup = BeautifulSoup(str(value), "html.parser")
    text = soup.get_text(" ", strip=True)
    return _WHITESPACE.sub(" ", html.unescape(text)).strip()


def normalize_title(title: str) -> str:
    text = clean_text(title).lower()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^a-z0-9+#. ]+", " ", text)
    text = _SENIORITY.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()


def normalize_company(company: str) -> str:
    text = clean_text(company).lower()
    text = re.sub(
        r"\b(pvt|private|ltd|limited|inc|corp|corporation|technologies|technology)\b",
        " ",
        text,
    )
    return _WHITESPACE.sub(" ", text).strip()


def normalize_location(location: str) -> str:
    text = clean_text(location).lower()
    for old, new in _LOCATION_ALIASES.items():
        text = text.replace(old, new)
    return _WHITESPACE.sub(" ", text).strip()


def parse_datetime(value: object) -> datetime | None:
    if value is None or value == "":
        return None

    now = datetime.now(timezone.utc)
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 1e12:
            timestamp /= 1000.0
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)

    text = str(value).strip()
    lowered = text.lower()
    if lowered in {"today", "just now", "just posted"}:
        return now
    if "yesterday" in lowered:
        return now - timedelta(days=1)

    relative = re.search(
        r"(?:posted\s+)?(\d+)\+?\s*(minute|hour|day|week|month)s?\s*ago",
        text,
        re.IGNORECASE,
    )
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2).lower()
        seconds = {
            "minute": 60,
            "hour": 3600,
            "day": 86400,
            "week": 604800,
            "month": 2592000,
        }[unit]
        return datetime.fromtimestamp(now.timestamp() - amount * seconds, tz=timezone.utc)

    try:
        parsed = date_parser.parse(text)
    except (ValueError, OverflowError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def days_old(value: object) -> int | None:
    parsed = parse_datetime(value)
    if parsed is None:
        return None
    return max(0, (datetime.now(timezone.utc) - parsed).days)


def is_remote(location: str) -> bool:
    text = normalize_location(location)
    return "remote" in text or "work from home" in text
