from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import atom_entries
from magstrel.utils import html_to_text

# some fly roles are on lever (lever/fly), the rest only here
COMPANY = "Fly.io"
WEBSITE = "https://fly.io"
CAREERS_URL = "https://fly.io/jobs/"
FEED = "https://fly.io/jobs/feed.xml"


def fetch(known_ids: frozenset[str]) -> list[Job]:
    return [
        Job(
            raw=entry | {"published": str(entry["published"])},
            source="careers",
            external_id=entry["id"],
            company=COMPANY,
            role=entry["title"],
            location="",  # not in the feed: the enrichment reads it from the description
            official_posting_url=entry["link"],
            description=html_to_text(entry["content"]),
            published=entry["published"],
        )
        for entry in atom_entries(net.get_text(FEED))
    ]
