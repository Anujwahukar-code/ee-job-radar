from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.models import Job

logger = logging.getLogger(__name__)


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, sort_keys=True)
    tmp.replace(path)


class State:
    def __init__(self, path: Path):
        self.path = path
        self.seen = _load(path)

    def is_empty(self) -> bool:
        return not self.seen

    def is_seen(self, job: Job) -> bool:
        return job.fingerprint() in self.seen

    def mark_seen(self, jobs: list[Job]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        for job in jobs:
            key = job.fingerprint()
            entry = self.seen.get(key, {})
            entry.setdefault("first_seen", now)
            entry["last_seen"] = now
            entry["source"] = job.source
            entry["title"] = job.title
            entry["company"] = job.company
            self.seen[key] = entry

    def prune(self, days: int = 45) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        keep: dict[str, Any] = {}
        for key, entry in self.seen.items():
            last_seen = entry.get("last_seen")
            try:
                parsed = datetime.fromisoformat(last_seen)
            except (TypeError, ValueError):
                continue
            if parsed >= cutoff:
                keep[key] = entry
        removed = len(self.seen) - len(keep)
        if removed:
            logger.info("Pruned %d stale seen jobs", removed)
        self.seen = keep

    def save(self) -> None:
        _save(self.path, self.seen)
