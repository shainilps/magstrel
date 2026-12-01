import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from magstrel import net
from magstrel.models import Job
from magstrel.utils import html_to_text

# a teamtailor careers site: every one has this rss feed
COMPANY = "Unikraft"
WEBSITE = "https://unikraft.com"
CAREERS_URL = "https://careers.unikraft.com/jobs"
FEED = "https://careers.unikraft.com/jobs.rss"

_TT = "{https://teamtailor.com/locations}"


def fetch(known_ids: frozenset[str]) -> list[Job]:
    return [_to_job(item) for item in ET.fromstring(net.get_text(FEED)).iter("item")]


def _to_job(item: ET.Element) -> Job:
    places = [
        ", ".join(t for t in (loc.findtext(f"{_TT}name"), loc.findtext(f"{_TT}city"), loc.findtext(f"{_TT}country")) if t)
        for loc in item.iter(f"{_TT}location")
    ]
    remote = item.findtext("remoteStatus")
    pub_date = item.findtext("pubDate")
    return Job(
        raw={child.tag: child.text for child in item if child.tag != "description"},
        source="careers",
        external_id=item.findtext("guid") or item.findtext("link") or "",
        company=COMPANY,
        role=(item.findtext("title") or "").strip(),
        location=" | ".join(places),
        official_posting_url=item.findtext("link") or CAREERS_URL,
        description=html_to_text(item.findtext("description") or ""),
        published=parsedate_to_datetime(pub_date) if pub_date else None,
        work_type="remote" if remote == "fully" else "hybrid" if remote == "hybrid" else None,
    )
