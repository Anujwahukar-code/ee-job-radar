from __future__ import annotations

import logging
from typing import Any

from src.filter import keyword_score
from src.llm import LLMClient
from src.models import Job

logger = logging.getLogger(__name__)


def score_jobs(
    jobs: list[Job],
    profile: dict[str, Any],
    llm: LLMClient | None,
    top_n: int = 40,
) -> list[Job]:
    """Score every job with keywords, then rerank the best candidates with an LLM."""
    for job in jobs:
        score, matched, missing = keyword_score(job, profile)
        job.score = score
        job.matched = matched
        job.missing = missing

    ranked = sorted(jobs, key=lambda item: item.score, reverse=True)

    if llm is not None and llm.enabled and top_n > 0:
        weight = float(profile.get("scoring", {}).get("llm_weight", 0.7))
        for job in ranked[:top_n]:
            result = llm.rerank(job, profile)
            if not result:
                continue
            try:
                llm_score = float(result.get("score", job.score))
            except (TypeError, ValueError):
                continue

            job.score = round(weight * llm_score + (1 - weight) * job.score, 1)
            if isinstance(result.get("matched"), list):
                job.matched = [str(item) for item in result["matched"]]
            if isinstance(result.get("missing"), list):
                job.missing = [str(item) for item in result["missing"]]
            job.reason = str(result.get("reason", ""))
            logger.info("LLM reranked %s @ %s: %.1f", job.title, job.company, job.score)

    return sorted(jobs, key=lambda item: item.score, reverse=True)
