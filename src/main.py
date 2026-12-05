from __future__ import annotations

import argparse
import logging
import random
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv

from src.config import ROOT, load_config
from src.filter import hard_filter
from src.llm import LLMClient
from src.models import Job
from src.notify import format_digest, send_digest
from src.score import score_jobs
from src.sources import ats
from src.state import State

logger = logging.getLogger(__name__)

SOURCE_PRIORITY = {
    "greenhouse": 0,
    "lever": 0,
    "ashby": 0,
    "smartrecruiters": 0,
    "workday": 0,
    "naukri": 1,
    "foundit": 2,
    "shine": 3,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Resume-aware EE/embedded job radar")
    parser.add_argument(
        "--source",
        action="append",
        choices=["ats", "naukri", "foundit", "shine"],
        help="Only run this source (can be repeated).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print alerts; do not send or save state.")
    parser.add_argument("--no-llm", action="store_true", help="Skip LLM reranking.")
    parser.add_argument("--limit", type=int, default=None, help="Cap the number of alerts.")
    parser.add_argument("--max-searches", type=int, default=None, help="Override max_searches.")
    parser.add_argument("--max-pages", type=int, default=None, help="Override max_pages.")
    parser.add_argument("--verbose", action="store_true", help="Debug logging.")
    return parser.parse_args()


def _enabled(args: argparse.Namespace, name: str) -> bool:
    return not args.source or name in args.source


def _source_enabled(config: dict[str, Any], name: str) -> bool:
    return bool(config["searches"].get("sources", {}).get(name, True))


def _should_run(config: dict[str, Any], args: argparse.Namespace, name: str) -> bool:
    """An explicit --source flag overrides the config toggle for that run."""
    if not _enabled(args, name):
        return False
    return _source_enabled(config, name) or bool(args.source)


def search_pairs(
    searches_config: dict[str, Any],
    limit_override: int | None = None,
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for entry in searches_config.get("searches", []):
        keyword = str(entry.get("keyword", "")).strip()
        if not keyword:
            continue
        for location in entry.get("locations", []):
            pairs.append((keyword, str(location)))

    max_searches = limit_override or int(searches_config.get("max_searches", 0) or 0)
    if max_searches and len(pairs) > max_searches:
        # Rotate deterministically by day, so every city/keyword is covered over time.
        rng = random.Random(datetime.now(timezone.utc).date().toordinal())
        rng.shuffle(pairs)
        pairs = pairs[:max_searches]
    return pairs


def _run_browser_source(source_class: Any, pairs: list[tuple[str, str]], max_pages: int) -> list[Job]:
    jobs: list[Job] = []
    try:
        with source_class() as source:
            for keyword, location in pairs:
                try:
                    jobs.extend(source.search(keyword, location, max_pages))
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "%s failed for %s / %s: %s",
                        source_class.__name__,
                        keyword,
                        location,
                        exc,
                    )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not start %s: %s", source_class.__name__, exc)
    return jobs


def collect_jobs(config: dict[str, Any], args: argparse.Namespace) -> list[Job]:
    jobs: list[Job] = []

    if _should_run(config, args, "ats"):
        jobs.extend(ats.fetch_all(config["companies"]))

    pairs = search_pairs(config["searches"], args.max_searches)
    max_pages = args.max_pages or int(config["searches"].get("max_pages", 1))

    if _should_run(config, args, "naukri"):
        from src.sources.naukri import NaukriSource

        jobs.extend(_run_browser_source(NaukriSource, pairs, max_pages))

    if _should_run(config, args, "foundit"):
        from src.sources.foundit import FounditSource

        jobs.extend(_run_browser_source(FounditSource, pairs, max_pages))

    if _should_run(config, args, "shine"):
        from src.sources.shine import ShineSource

        jobs.extend(_run_browser_source(ShineSource, pairs, max_pages))

    return jobs


def dedupe_jobs(jobs: list[Job]) -> list[Job]:
    """Keep one copy of a role, preferring ATS/company pages over job boards."""
    best: dict[str, Job] = {}
    for job in jobs:
        key = job.fingerprint()
        if key not in best:
            best[key] = job
            continue
        if SOURCE_PRIORITY.get(job.source, 9) < SOURCE_PRIORITY.get(best[key].source, 9):
            best[key] = job
    return list(best.values())


def enrich_workday_jobs(jobs: list[Job], max_jobs: int = 20) -> None:
    enriched = 0
    for job in jobs:
        if enriched >= max_jobs:
            break
        if job.source == "workday" and not job.description:
            ats.enrich_workday(job)
            enriched += 1


def print_summary(jobs: list[Job], profile: dict[str, Any]) -> None:
    if not jobs:
        print("No new jobs crossed the alert threshold.")
        return
    print(format_digest(jobs, profile))


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    load_dotenv(ROOT / ".env")

    config = load_config()
    profile = config["profile"]
    state = State(ROOT / "state" / "seen.json")
    first_run = state.is_empty()

    jobs = collect_jobs(config, args)
    logger.info("Fetched %d raw jobs", len(jobs))

    unique = dedupe_jobs(jobs)
    logger.info("Unique jobs: %d", len(unique))

    new_jobs = [job for job in unique if not state.is_seen(job)]
    logger.info("New since last run: %d", len(new_jobs))

    filtered = [job for job in new_jobs if hard_filter(job, profile)]
    logger.info("Passed hard filters: %d", len(filtered))

    enrich_workday_jobs(filtered)

    llm = None if args.no_llm else LLMClient(ROOT / "state" / "llm_cache.json")
    top_n = int(profile.get("scoring", {}).get("llm_top_n", 40))
    scored = score_jobs(filtered, profile, llm, top_n=top_n)

    threshold = float(profile.get("scoring", {}).get("alert_threshold", 70))
    alerts = [job for job in scored if job.score >= threshold]

    if args.limit:
        alerts = alerts[: args.limit]

    if first_run and len(alerts) > int(profile.get("scoring", {}).get("first_run_limit", 10)):
        first_limit = int(profile.get("scoring", {}).get("first_run_limit", 10))
        alerts = alerts[:first_limit]
        logger.info("First run: capped alerts to %d", first_limit)

    if args.dry_run:
        print_summary(alerts, profile)
        logger.info("Dry run: state not saved.")
        return

    if alerts:
        send_digest(alerts, profile)
        logger.info("Sent %d alerts", len(alerts))
    else:
        logger.info("No new alerts.")

    # Only jobs that reached the scorer are marked seen. Unfiltered jobs stay
    # eligible, so a profile/age change can surface them on a later run.
    state.mark_seen(filtered)
    state.prune()
    state.save()

    if llm is not None:
        llm.save()


if __name__ == "__main__":
    main()
