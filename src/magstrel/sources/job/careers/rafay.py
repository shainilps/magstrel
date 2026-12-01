import re
from urllib.parse import urljoin

from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import page_text, plain

# their bamboohr board is empty: the roles live on their own (webflow) site
COMPANY = "Rafay Systems"
WEBSITE = "https://rafay.co"
CAREERS_URL = "https://rafay.co/company/careers"

_ROW = re.compile(
    r'<h4[^>]*>(.*?)</h4>\s*<div class="text-size-medium">(.*?)</div>\s*</div>\s*<div>\s*<a href="(/careers/[^"]+)"',
    re.S,
)


def fetch(known_ids: frozenset[str]) -> list[Job]:
    jobs = []
    for title, location, href in _ROW.findall(net.get_text(CAREERS_URL)):
        url = urljoin(CAREERS_URL, href)
        jobs.append(
            Job(
                raw={"url": url, "title": plain(title), "location": plain(location)},
                source="careers",
                external_id=url,
                company=COMPANY,
                role=plain(title),
                location=plain(location),
                official_posting_url=url,
                description="" if url in known_ids else page_text(url),
            )
        )
    return jobs
