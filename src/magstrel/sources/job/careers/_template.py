# copy this to careers/<company>.py (lowercase, underscores) and fill it in.
# the file name becomes the slug; refresh stamps every job with source "careers:<slug>"

from magstrel import net
from magstrel.models import Job
from magstrel.utils import html_to_text

COMPANY = "Acme"
WEBSITE = "https://acme.com"
CAREERS_URL = "https://acme.com/careers"


def fetch(known_ids: frozenset[str]) -> list[Job]:
    # known_ids: external ids already stored, so a slow per-job detail fetch can skip them
    # many "custom" careers pages load their jobs from a JSON endpoint: check the browser's
    # network tab first, it's far sturdier than parsing HTML
    data = net.get_json(CAREERS_URL)
    return [_to_job(raw) for raw in data]


def _to_job(raw: dict) -> Job:
    return Job(
        raw=raw,
        source="careers",
        external_id=str(raw["id"]),
        company=COMPANY,
        role=raw["title"].strip(),
        location=raw.get("location", ""),
        official_posting_url=raw["url"],
        description=html_to_text(raw.get("description", "")),
    )
