import urllib.error
from datetime import datetime

from magstrel import net
from magstrel.models import Job, WorkType
from magstrel.utils import html_to_text

# board is "<tenant>.<wdN>/<site>", read off the careers url:
# https://redhat.wd5.myworkdayjobs.com/en-US/jobs -> "redhat.wd5/jobs"
PAGE_SIZE = 20  # workday refuses anything bigger
_WORK_TYPES: dict[str, WorkType] = {"Remote": "remote", "Hybrid": "hybrid", "On-site": "in-office", "Onsite": "in-office"}


def fetch(board: str, company: str, known_ids: frozenset[str] = frozenset()) -> list[Job]:
    api, site_url = _urls(board)
    postings, offset, total = [], 0, None
    while True:
        page = net.post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": PAGE_SIZE, "offset": offset, "searchText": ""})
        total = page["total"] if total is None else total  # later pages answer total = 0
        postings += [raw for raw in page["jobPostings"] if raw.get("externalPath")]  # now and then one has no link
        offset += PAGE_SIZE
        if not page["jobPostings"] or offset >= total:
            break
    # the list has no descriptions: fetch each one, but only for postings we don't have yet
    return [
        _to_job(raw, company, site_url, None if _id(raw) in known_ids else _detail(api, raw["externalPath"]))
        for raw in postings
    ]


def _urls(board: str) -> tuple[str, str]:
    host, site = board.split("/")
    tenant = host.split(".")[0]
    return (
        f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}",
        f"https://{host}.myworkdayjobs.com/en-US/{site}",
    )


def _id(raw: dict) -> str:
    return raw["externalPath"].rsplit("/", 1)[-1]


def _detail(api: str, path: str) -> dict | None:
    try:
        return net.get_json(api + path)["jobPostingInfo"]
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        return None  # description left empty, so the next scrape tries again


def _to_job(raw: dict, company: str, site_url: str, detail: dict | None) -> Job:
    detail = detail or {}
    start = detail.get("startDate")
    return Job(
        raw=raw,
        source="workday",
        external_id=_id(raw),
        company=company,
        role=raw["title"].strip(),
        location=detail.get("location") or raw.get("locationsText") or "",
        official_posting_url=detail.get("externalUrl") or site_url + raw["externalPath"],
        description=html_to_text(detail.get("jobDescription") or ""),
        published=datetime.fromisoformat(start) if start else None,
        work_type=_WORK_TYPES.get(raw.get("remoteType") or ""),
    )
