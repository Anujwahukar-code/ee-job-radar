from __future__ import annotations

import re
from typing import Any

from src.models import Job
from src.normalize import days_old, is_remote, normalize_location


def _lower_set(values: list[str]) -> set[str]:
    return {value.strip().lower() for value in values if value and value.strip()}


def _contains(text: str, term: str) -> bool:
    term = term.strip().lower()
    if not term:
        return False
    if len(term) <= 4 and term.isalnum():
        return re.search(rf"\b{re.escape(term)}\b", text) is not None
    return term in text


def _has_skill(text: str, skill: str) -> bool:
    skill = skill.strip().lower()
    if not skill:
        return False
    if len(skill) <= 2:
        return (
            re.search(
                rf"(?<![a-z0-9+#]){re.escape(skill)}(?![a-z0-9+#])",
                text,
            )
            is not None
        )
    return skill in text


def location_ok(job: Job, profile: dict[str, Any]) -> bool:
    location = normalize_location(job.location)
    if not location:
        return False
    if is_remote(location) and profile.get("remote_ok", True):
        return True
    preferred = [normalize_location(item) for item in profile.get("preferred_locations", [])]
    for city in preferred:
        if not city:
            continue
        # Word boundaries keep "India" from matching "Indiana".
        if re.search(rf"\b{re.escape(city)}\b", location) or location in city:
            return True
    return False


def title_ok(job: Job, profile: dict[str, Any]) -> bool:
    title = job.title.lower()
    if any(word.lower() in title for word in profile.get("exclude_titles", [])):
        return False
    targets = [item.lower() for item in profile.get("target_titles", [])]
    if any(_contains(title, target) for target in targets):
        return True
    keywords = [item.lower() for item in profile.get("title_keywords", [])]
    return any(_contains(title, keyword) for keyword in keywords)


def experience_ok(job: Job, profile: dict[str, Any]) -> bool:
    max_years = profile.get("max_experience_years")
    if max_years is None:
        return True
    text = f"{job.experience or ''} {job.description[:800]}"
    range_match = re.search(r"(\d+)\s*(?:-|to)\s*(\d+)\s*(?:years|yrs)", text, re.IGNORECASE)
    if range_match:
        return int(range_match.group(1)) <= int(max_years)
    single_match = re.search(r"(\d+)\s*\+?\s*(?:years|yrs)", text, re.IGNORECASE)
    if single_match:
        return int(single_match.group(1)) <= int(max_years)
    return True


def hard_filter(job: Job, profile: dict[str, Any]) -> bool:
    blacklist = _lower_set(profile.get("blacklist_companies", []))
    if job.company.strip().lower() in blacklist:
        return False
    if not location_ok(job, profile):
        return False
    if not title_ok(job, profile):
        return False
    if not experience_ok(job, profile):
        return False
    age = days_old(job.posted_at)
    max_age = int(profile.get("max_age_days", 7))
    if age is not None and age > max_age:
        return False
    return True


def _title_score(job: Job, profile: dict[str, Any]) -> float:
    title = job.title.lower()
    targets = [item.lower() for item in profile.get("target_titles", [])]
    if any(_contains(title, target) for target in targets):
        return 100.0
    keywords = [item.lower() for item in profile.get("title_keywords", [])]
    if any(_contains(title, keyword) for keyword in keywords):
        return 65.0
    return 20.0


def _recency_score(job: Job) -> float:
    age = days_old(job.posted_at)
    if age is None:
        return 50.0
    if age <= 1:
        return 100.0
    if age <= 3:
        return 80.0
    if age <= 7:
        return 60.0
    return 30.0


def keyword_score(job: Job, profile: dict[str, Any]) -> tuple[float, list[str], list[str]]:
    text = f"{job.title} {job.description}".lower()
    core = [item for item in profile.get("skills", {}).get("core", []) if item]
    nice = [item for item in profile.get("skills", {}).get("nice", []) if item]

    matched_core = [item for item in core if _has_skill(text, item)]
    matched_nice = [item for item in nice if _has_skill(text, item)]
    missing_core = [item for item in core if item not in matched_core]

    core_denominator = min(len(core), 6)
    nice_denominator = min(len(nice), 6)
    core_ratio = len(matched_core) / max(1, core_denominator)
    nice_ratio = len(matched_nice) / max(1, nice_denominator)
    skill_score = min(100.0, core_ratio * 70.0 + nice_ratio * 30.0)

    domain_words = [word.lower() for word in profile.get("domain_keywords", [])]
    domain_hits = sum(1 for word in domain_words if _contains(text, word))
    domain_score = min(100.0, (domain_hits / max(1, min(6, len(domain_words)))) * 100.0)

    location = normalize_location(job.location)
    if is_remote(location):
        location_score = 90.0
    elif location_ok(job, profile):
        location_score = 100.0
    else:
        location_score = 45.0

    total = (
        0.35 * _title_score(job, profile)
        + 0.35 * skill_score
        + 0.15 * domain_score
        + 0.10 * _recency_score(job)
        + 0.05 * location_score
    )
    return round(total, 1), matched_core + matched_nice, missing_core
