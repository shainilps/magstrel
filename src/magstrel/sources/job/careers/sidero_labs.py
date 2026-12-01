import re
from urllib.parse import urljoin

from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import page_text, plain

COMPANY = "Sidero Labs"
WEBSITE = "https://www.siderolabs.com"
CAREERS_URL = "https://www.siderolabs.com/careers"

_ROW = re.compile(
    r'<a class="careers-positions__row" href="([^"]+)">.*?'
    r'careers-positions__job-title">(.*?)</span>.*?careers-positions__job-meta[^"]*">(.*?)</span>',
    re.S,
)


def fetch(known_ids: frozenset[str]) -> list[Job]:
    jobs = []
    for href, title, meta in _ROW.findall(net.get_text(CAREERS_URL)):
        url = urljoin(CAREERS_URL, href)
        # meta reads "Full-Time · Remote — North America or Europe"
        location = plain(meta).split("·")[-1].strip()
        jobs.append(
            Job(
                raw={"url": url, "title": plain(title), "meta": plain(meta)},
                source="careers",
                external_id=url,
                company=COMPANY,
                role=plain(title),
                location=location,
                official_posting_url=url,
                description="" if url in known_ids else page_text(url),
            )
        )
    return jobs
