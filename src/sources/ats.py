from __future__ import annotations

import logging
import time
from typing import Any, Iterator

import requests

from src.models import Job
from src.normalize import clean_text

logger = logging.getLogger(__name__)

USER_AGENT = "ee-job-radar/0.1 (+https://github.com/Anujwahukar-code/ee-job-radar)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
_WORKDAY_LAST_REQUEST = 0.0
_WORKDAY_INDIA_FACET: dict[tuple[str, str, str], str | None] = {}
_WORKDAY_BLOCKED = False


def _get(url: str, **kwargs: Any) -> requests.Response:
    response = SESSION.get(url, timeout=30, **kwargs)
    response.raise_for_status()
    return response


def _job(**kwargs: Any) -> Job:
    if "description" in kwargs:
        kwargs["description"] = clean_text(kwargs["description"])
    return Job(**kwargs)


def _entry_value(entry: Any, key: str) -> str:
    if isinstance(entry, dict):
        return str(entry.get(key, ""))
    return str(entry)


def _entry_name(entry: Any, fallback: str) -> str:
    if isinstance(entry, dict):
        name = str(entry.get("name", "") or "").strip()
        if name:
            return name
    return fallback


def greenhouse(token: str, company_name: str | None = None) -> Iterator[Job]:
    data = _get(
        f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
        params={"content": "true"},
    ).json()
    for item in data.get("jobs", []):
        location = (item.get("location") or {}).get("name", "")
        yield _job(
            source="greenhouse",
            source_id=str(item.get("id", "")),
            title=item.get("title", ""),
            company=company_name or item.get("company_name") or token,
            location=location,
            url=item.get("absolute_url", ""),
            description=item.get("content", ""),
            posted_at=item.get("first_published") or item.get("updated_at"),
        )


def lever(slug: str, company_name: str | None = None) -> Iterator[Job]:
    data = _get(
        f"https://api.lever.co/v0/postings/{slug}",
        params={"mode": "json"},
    ).json()
    for item in data:
        categories = item.get("categories") or {}
        yield _job(
            source="lever",
            source_id=str(item.get("id", "")),
            title=item.get("text", ""),
            company=company_name or slug,
            location=categories.get("location") or "",
            url=item.get("hostedUrl", ""),
            description=item.get("descriptionPlain") or item.get("description") or "",
            posted_at=item.get("createdAt"),
        )


def ashby(slug: str, company_name: str | None = None) -> Iterator[Job]:
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").json()
    for item in data.get("jobs", []):
        yield _job(
            source="ashby",
            source_id=str(item.get("id", "")),
            title=item.get("title", ""),
            company=company_name or item.get("companyName") or slug,
            location=item.get("location", ""),
            url=item.get("jobUrl", ""),
            description=item.get("descriptionHtml") or item.get("descriptionPlain") or "",
            posted_at=item.get("publishedAt"),
        )


def smartrecruiters(company: str, company_name: str | None = None) -> Iterator[Job]:
    data = _get(
        f"https://api.smartrecruiters.com/v1/companies/{company}/postings",
        params={"limit": 100},
    ).json()
    for item in data.get("content", []):
        location = item.get("location") or {}
        location_text = ", ".join(
            part
            for part in (location.get("city"), location.get("region"), location.get("country"))
            if part
        )
        yield _job(
            source="smartrecruiters",
            source_id=str(item.get("id", "")),
            title=item.get("name", ""),
            company=company_name or company,
            location=location_text,
            url=f"https://jobs.smartrecruiters.com/{company}/{item.get('id', '')}",
            posted_at=item.get("releasedDate"),
        )


def _workday_post(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Workday rate-limits aggressive clients; space calls out and back off on 429."""
    global _WORKDAY_LAST_REQUEST, _WORKDAY_BLOCKED
    if _WORKDAY_BLOCKED:
        raise RuntimeError("Workday is rate-limiting this runner; skipping")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    last_response: requests.Response | None = None

    for attempt in range(3):
        wait = 2.0 - (time.time() - _WORKDAY_LAST_REQUEST)
        if wait > 0:
            time.sleep(wait)
        response = SESSION.post(endpoint, json=payload, headers=headers, timeout=30)
        _WORKDAY_LAST_REQUEST = time.time()
        if response.status_code == 429:
            last_response = response
            # Respect Retry-After when the server sends it, else back off.
            try:
                delay = float(response.headers.get("Retry-After", ""))
            except ValueError:
                delay = 2.0 * (attempt + 1)
            time.sleep(min(delay, 10.0))
            continue
        response.raise_for_status()
        return response.json()

    if last_response is not None:
        if last_response.status_code == 429:
            _WORKDAY_BLOCKED = True
        last_response.raise_for_status()
    raise RuntimeError("Workday request failed without a response")


def _workday_india_facet(tenant: str, site: str, wd: str) -> str | None:
    """Resolve the tenant-specific country facet id for India (cached per run)."""
    key = (tenant, site, wd)
    if key in _WORKDAY_INDIA_FACET:
        return _WORKDAY_INDIA_FACET[key]

    endpoint = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    india_id: str | None = None
    try:
        data = _workday_post(
            endpoint,
            {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""},
        )
    except Exception as exc:  # noqa: BLE001 - fall back to unfiltered search
        logger.warning("workday/%s: could not read facets: %s", tenant, exc)
        _WORKDAY_INDIA_FACET[key] = None
        return None

    for facet in data.get("facets", []) or []:
        parameter = str(facet.get("facetParameter", "")).lower()
        if parameter not in {"country", "locationcountry", "location_country"}:
            continue
        for value in facet.get("values", []) or []:
            if str(value.get("descriptor", "")).strip().lower() == "india":
                india_id = str(value.get("id", "")) or None
                break
        if india_id:
            break

    if india_id is None:
        logger.info("workday/%s: no India country facet found", tenant)
    _WORKDAY_INDIA_FACET[key] = india_id
    return india_id


def workday(
    tenant: str,
    site: str,
    wd: str = "wd1",
    search_text: str = "",
    limit: int = 20,
    max_pages: int = 2,
    company_name: str | None = None,
    country: str = "India",
) -> Iterator[Job]:
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    endpoint = f"{base}/wday/cxs/{tenant}/{site}/jobs"

    applied_facets: dict[str, list[str]] = {}
    if country:
        india_id = _workday_india_facet(tenant, site, wd)
        if india_id:
            applied_facets = {"Country": [india_id]}

    for page in range(max_pages):
        payload = {
            "appliedFacets": applied_facets,
            "limit": limit,
            "offset": page * limit,
            "searchText": search_text,
        }
        try:
            data = _workday_post(endpoint, payload)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if applied_facets and page == 0 and status in (400, 422):
                # Some tenants reject the country facet key; retry unfiltered.
                logger.warning(
                    "workday/%s: country facet rejected, retrying unfiltered", tenant
                )
                applied_facets = {}
                payload["appliedFacets"] = {}
                data = _workday_post(endpoint, payload)
            else:
                raise

        postings = data.get("jobPostings", [])
        if not postings:
            break

        for item in postings:
            path = item.get("externalPath", "")
            if path and not path.startswith("/"):
                path = "/" + path
            yield _job(
                source="workday",
                source_id=path or item.get("title", ""),
                title=item.get("title", ""),
                company=company_name or tenant,
                location=item.get("locationsText", ""),
                url=f"{base}/en-US/{site}{path}",
                posted_at=item.get("postedOn"),
                meta={
                    "tenant": tenant,
                    "site": site,
                    "wd": wd,
                    "external_path": path,
                },
            )

        if len(postings) < limit:
            break


def enrich_workday(job: Job) -> None:
    """Fetch the full Workday description for a job that passed the hard filters."""
    if job.source != "workday" or job.description:
        return

    meta = job.meta
    tenant = meta.get("tenant")
    site = meta.get("site")
    wd = meta.get("wd")
    path = meta.get("external_path")
    if not all([tenant, site, wd, path]):
        return

    url = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{path}"
    try:
        data = _get(url, headers={"Accept": "application/json"}).json()
    except requests.RequestException as exc:
        logger.debug("Workday detail failed for %s: %s", job.title, exc)
        return

    info = data.get("jobPostingInfo") or {}
    job.description = clean_text(info.get("jobDescription", ""))


def fetch_all(companies: dict[str, Any]) -> list[Job]:
    jobs: list[Job] = []

    for entry in companies.get("greenhouse", []):
        token = _entry_value(entry, "token")
        if not token:
            continue
        try:
            batch = list(greenhouse(token, _entry_name(entry, token)))
            logger.info("greenhouse/%s: %d jobs", token, len(batch))
            jobs.extend(batch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("greenhouse/%s failed: %s", token, exc)

    for entry in companies.get("lever", []):
        slug = _entry_value(entry, "slug")
        if not slug:
            continue
        try:
            batch = list(lever(slug, _entry_name(entry, slug)))
            logger.info("lever/%s: %d jobs", slug, len(batch))
            jobs.extend(batch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("lever/%s failed: %s", slug, exc)

    for entry in companies.get("ashby", []):
        slug = _entry_value(entry, "slug")
        if not slug:
            continue
        try:
            batch = list(ashby(slug, _entry_name(entry, slug)))
            logger.info("ashby/%s: %d jobs", slug, len(batch))
            jobs.extend(batch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ashby/%s failed: %s", slug, exc)

    for entry in companies.get("smartrecruiters", []):
        company = _entry_value(entry, "company")
        if not company:
            continue
        try:
            batch = list(smartrecruiters(company, _entry_name(entry, company)))
            logger.info("smartrecruiters/%s: %d jobs", company, len(batch))
            jobs.extend(batch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("smartrecruiters/%s failed: %s", company, exc)

    for entry in companies.get("workday", []):
        if _WORKDAY_BLOCKED:
            logger.warning(
                "workday: skipping remaining tenants after repeated 429s"
            )
            break
        if isinstance(entry, str):
            entry = {"tenant": entry, "site": "External", "wd": "wd1"}
        tenant = entry.get("tenant")
        site = entry.get("site")
        if not tenant or not site:
            continue
        wd = entry.get("wd", "wd1")
        name = entry.get("name")
        max_pages = int(entry.get("max_pages", 2))
        search_terms = entry.get("searches") or [entry.get("search", "")]
        failures = 0
        for search_text in search_terms:
            try:
                batch = list(
                    workday(
                        tenant=tenant,
                        site=site,
                        wd=wd,
                        search_text=search_text,
                        max_pages=max_pages,
                        company_name=name,
                    )
                )
                logger.info("workday/%s/%s: %d jobs", tenant, search_text or "*", len(batch))
                jobs.extend(batch)
                failures = 0
            except Exception as exc:  # noqa: BLE001
                failures += 1
                logger.warning("workday/%s/%s failed: %s", tenant, search_text, exc)
                if failures >= 2:
                    # The host is throttling this runner; stop hammering it.
                    logger.warning(
                        "workday/%s skipped for the rest of this run after %d failures",
                        tenant,
                        failures,
                    )
                    break

    return jobs
