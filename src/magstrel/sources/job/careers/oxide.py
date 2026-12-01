import re

from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import atom_entries, plain
from magstrel.utils import html_to_text

COMPANY = "Oxide Computer"
WEBSITE = "https://oxide.computer"
CAREERS_URL = "https://oxide.computer/careers"
FEED = "https://oxide.computer/careers/feed"

_EMPLOYMENT = re.compile(r"^(?:full|part)-time\s*", re.I)


def fetch(known_ids: frozenset[str]) -> list[Job]:
    # the feed has the descriptions, the listing page has the locations
    locations = _locations(net.get_text(CAREERS_URL))
    return [
        Job(
            raw=entry | {"published": str(entry["published"])},
            source="careers",
            external_id=entry["id"],
            company=COMPANY,
            role=entry["title"],
            location=locations.get(entry["link"].rstrip("/"), ""),
            official_posting_url=entry["link"],
            description=html_to_text(entry["content"]),
            published=entry["published"],
        )
        for entry in atom_entries(net.get_text(FEED))
    ]


def _locations(page: str) -> dict[str, str]:
    # each row reads "Control Plane Engineer  Full-time  Remote / Emeryville, CA"
    found = {}
    for path, inner in re.findall(r'<a[^>]+href="(/careers/[a-z0-9-]+)"[^>]*>(.*?)</a>', page, re.S):
        parts = re.findall(r">([^<>]+)<", f">{inner}<")
        texts = [plain(t) for t in parts if plain(t)]
        if len(texts) >= 2:
            found[f"https://oxide.computer{path}"] = _EMPLOYMENT.sub("", " ".join(texts[1:])).strip()
    return found
