import json
import re
from datetime import datetime

from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import job_postings, posting_location
from magstrel.utils import html_to_text

COMPANY = "E2E Networks"
WEBSITE = "https://www.e2enetworks.com"
CAREERS_URL = "https://www.e2enetworks.com/careers/jobs/all"


def fetch(known_ids: frozenset[str]) -> list[Job]:
    # the listing embeds a schema.org ItemList of job urls; each job page has a full JobPosting.
    # every page is read on every run: the location only lives there, and there are few of them
    page = net.get_text(CAREERS_URL)
    urls = []
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S):
        data = json.loads(block)
        if data.get("@type") == "ItemList":
            urls += [item["url"] for item in data["itemListElement"]]
    return [job for url in urls if (job := _job(url))]


def _job(url: str) -> Job | None:
    postings = job_postings(net.get_text(url))
    if not postings:
        return None
    posting = postings[0]
    posted = posting.get("datePosted")
    return Job(
        raw=posting,
        source="careers",
        external_id=url,
        company=COMPANY,
        role=posting["title"].strip(),
        location=posting_location(posting),
        official_posting_url=url,
        description=html_to_text(posting.get("description") or ""),
        published=datetime.fromisoformat(posted) if posted else None,
    )
