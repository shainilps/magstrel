import re

from magstrel import net
from magstrel.models import Job
from magstrel.sources.job.careers._common import plain, slug

# a framer site with no per-job pages for most roles: the list is plain text, an <h6> team
# heading ("Engineering") followed by "role, team, location" paragraphs for each of its roles
COMPANY = "Daytona"
WEBSITE = "https://www.daytona.io"
CAREERS_URL = "https://www.daytona.io/careers"

_TEXT = re.compile(r'<(p|h6)\b[^>]*class="framer-text[^"]*"[^>]*>(.*?)</\1>', re.S)


def fetch(known_ids: frozenset[str]) -> list[Job]:
    page = net.get_text(CAREERS_URL)
    start, end = page.find("Explore our open positions"), page.find("find a position")
    if start < 0 or end < 0:
        raise ValueError("the careers page layout changed")
    sections: list[list[str]] = []
    for tag, inner in _TEXT.findall(page[start:end]):
        if tag == "h6":
            sections.append([])
        elif sections and (text := plain(inner)):
            sections[-1].append(text)

    jobs = []
    for texts in sections:
        for role, team, location in zip(texts[0::3], texts[1::3], texts[2::3]):
            jobs.append(
                Job(
                    raw={"role": role, "team": team, "location": location},
                    source="careers",
                    external_id=slug(role),
                    company=COMPANY,
                    role=role,
                    location=location,
                    official_posting_url=CAREERS_URL,
                )
            )
    return jobs
