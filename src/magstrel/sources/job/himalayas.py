import logging
import os
import time
import urllib.error
from datetime import UTC, datetime
from urllib.parse import quote

from magstrel import net
from magstrel.models import Job
from magstrel.utils import html_to_text

# himalayas.app: a remote-only job board. Its search api is public, 20 jobs a page,
# and a country filter also returns the worldwide jobs open to that country
SEARCH_URL = "https://himalayas.app/jobs/api/search?country={country}&page={page}"
COUNTRY = "India"  # where you'd work from

MIN_INTERVAL = 0.5  # pages are served from their cache mostly, but stay polite
RETRIES = 8  # a rate limited page says how long to wait (Retry-After), so keep waiting
# optional, free from himalayas.app/api: 60 requests a minute instead of a shared allowance
API_KEY_ENV = "HIMALAYAS_API_KEY"

log = logging.getLogger("magstrel")

_PERIODS = {"hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month", "annual": "year"}


def fetch_latest(country: str = COUNTRY) -> tuple[list[tuple[str, Job]], bool]:
    # returns the jobs and whether every page was read. A crawl that breaks halfway keeps
    # what it got: those jobs are still worth saving, but can't tell which jobs are gone
    # keyed by id: a job can show up on two pages when new ones push the list down mid-crawl
    found: dict[str, tuple[str, Job]] = {}
    page = 1
    while True:
        try:
            data = _get(SEARCH_URL.format(country=quote(country), page=page))
        except (urllib.error.URLError, TimeoutError) as err:
            if not found:
                raise
            log.warning("Himalayas: stopped at page %d (%s), keeping %d jobs", page, err, len(found))
            return list(found.values()), False
        for raw in data["jobs"]:
            company, job = to_job(raw)
            found[job.external_id] = (company, job)
        if not data["jobs"] or data["offset"] + len(data["jobs"]) >= data["totalCount"]:
            return list(found.values()), True
        page += 1
        time.sleep(MIN_INTERVAL)


def to_job(raw: dict) -> tuple[str, Job]:
    company = raw["companyName"].strip()
    countries = raw.get("locationRestrictions") or []
    job = Job(
        raw=raw,
        source="himalayas",
        external_id=raw["guid"],
        company=company,
        role=raw["title"].strip(),
        # "Remote (India, Singapore)" or "Remote (Worldwide)": the location rules read both
        location=f"Remote ({', '.join(countries) or 'Worldwide'})"[:150],
        official_posting_url=raw.get("applicationLink") or raw["guid"],
        description=html_to_text(raw.get("description") or ""),
        published=_timestamp(raw.get("pubDate")),
        deadline=_timestamp(raw.get("expiryDate")),
        work_type="remote",
        salary=_salary(raw),
    )
    return company, job


def _get(url: str) -> dict:
    key = os.environ.get(API_KEY_ENV)
    headers = {"Authorization": f"Bearer {key}"} if key else None
    for attempt in range(RETRIES + 1):
        try:
            return net.get_json(url, headers=headers)
        except urllib.error.HTTPError as err:
            if err.code not in (429, 503) or attempt == RETRIES:
                raise
            time.sleep(_retry_after(err))
    raise AssertionError("unreachable")


def _retry_after(err: urllib.error.HTTPError) -> float:
    try:
        return float(err.headers.get("Retry-After") or 30) + 1
    except ValueError:
        return 30  # it may also be an http date: not worth parsing


def _timestamp(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value else None


def _salary(raw: dict) -> str | None:
    low, high = raw.get("minSalary"), raw.get("maxSalary")
    if not low and not high:
        return None
    amount = f"{low:,}–{high:,}" if low and high and low != high else f"{low or high:,}"
    period = _PERIODS.get(raw.get("salaryPeriod") or "", "year")
    currency = raw.get("currency") or "USD"
    return f"{currency} {amount}/{period}"
