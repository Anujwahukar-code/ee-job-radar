from __future__ import annotations

import html
import logging
import os
from typing import Any

import requests

from src.models import Job

logger = logging.getLogger(__name__)

MAX_JOBS = 20


def _esc(value: str) -> str:
    return html.escape(value or "", quote=False)


def _job_line(job: Job) -> str:
    matched = ", ".join(job.matched[:6]) or "-"
    missing = ", ".join(job.missing[:6]) or "-"
    reason = f"\n   <i>{_esc(job.reason)}</i>" if job.reason else ""
    return (
        f"<b>{job.score:.0f}</b> - <a href=\"{_esc(job.url)}\">{_esc(job.title)}</a>\n"
        f"   {_esc(job.company)} - {_esc(job.location)}\n"
        f"   Matched: {_esc(matched)}\n"
        f"   Missing: {_esc(missing)}{reason}"
    )


def format_digest(jobs: list[Job], profile: dict[str, Any]) -> str:
    scoring = profile.get("scoring", {})
    strong_threshold = float(scoring.get("strong_threshold", 85))
    alert_threshold = float(scoring.get("alert_threshold", 70))

    strong = [job for job in jobs if job.score >= strong_threshold]
    good = [job for job in jobs if alert_threshold <= job.score < strong_threshold]

    lines = ["<b>EE Job Radar</b>", f"<i>{len(jobs)} new match(es)</i>", ""]
    if strong:
        lines.append("<b>Strong matches</b>")
        lines.extend(_job_line(job) for job in strong[:MAX_JOBS])
        lines.append("")
    if good:
        lines.append("<b>Worth a look</b>")
        lines.extend(_job_line(job) for job in good[:MAX_JOBS])
        lines.append("")
    if not strong and not good:
        lines.append("No roles crossed the alert threshold this run.")

    total_shown = min(len(strong), MAX_JOBS) + min(len(good), MAX_JOBS)
    if len(jobs) > total_shown:
        lines.append(f"<i>...and {len(jobs) - total_shown} more.</i>")
    return "\n".join(lines).strip()


def _split(text: str, limit: int = 4000) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.splitlines():
        if size + len(line) + 1 > limit and current:
            chunks.append("\n".join(current))
            current = []
            size = 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def send_digest(jobs: list[Job], profile: dict[str, Any]) -> None:
    text = format_digest(jobs, profile)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if not token or not chat_id:
        logger.warning("Telegram is not configured; printing the digest instead.")
        print(text)
        return

    for chunk in _split(text):
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=30,
        )
        if response.status_code == 429:
            logger.warning("Telegram rate limited: %s", response.text)
            continue
        response.raise_for_status()
