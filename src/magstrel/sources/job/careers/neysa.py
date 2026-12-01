import json
import re
import urllib.error
from datetime import datetime

from magstrel import net
from magstrel.models import Job, WorkType
from magstrel.sources.job.careers._common import job_postings
from magstrel.utils import html_to_text

# neysa.ai/careers embeds a kula.ai job board
COMPANY = "Neysa"
WEBSITE = "https://neysa.ai"
CAREERS_URL = "https://careers.kula.ai/neysa"

_WORK_TYPES: dict[str, WorkType] = {"remote": "remote", "hybrid": "hybrid", "office": "in-office"}


def fetch(known_ids: frozenset[str]) -> list[Job]:
    jobs = []
    for raw in _listed(net.get_text(CAREERS_URL)):
        url = f"{CAREERS_URL}/{raw['id']}"
        ats_job = raw.get("ats_job") or {}
        offices = ats_job.get("offices") or []
        launched = raw.get("launch_at")
        jobs.append(
            Job(
                raw=raw,
                source="careers",
                external_id=str(raw["id"]),
                company=COMPANY,
                role=raw["title"].strip(),
                location=" | ".join(dict.fromkeys(o["location"] for o in offices if o.get("location"))),
                official_posting_url=url,
                description="" if str(raw["id"]) in known_ids else _description(url),
                published=datetime.fromisoformat(launched.replace("Z", "+00:00")) if launched else None,
                work_type=_WORK_TYPES.get(ats_job.get("workplace") or ""),
            )
        )
    return jobs


def _listed(page: str) -> list[dict]:
    # a next.js page: the jobs sit as json inside the self.__next_f.push([1, "..."]) chunks
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', page)
    payload = "".join(json.loads(chunk) for chunk in chunks)
    decoder = json.JSONDecoder()
    found: dict[int, dict] = {}
    for match in re.finditer(r'\{"id":\d+,"account_id":', payload):
        raw, _ = decoder.raw_decode(payload, match.start())
        if raw.get("title") and raw.get("listed", True) and raw.get("on_career_page", True):
            found[raw["id"]] = raw
    return list(found.values())


def _description(url: str) -> str:
    try:
        postings = job_postings(net.get_text(url))
    except (urllib.error.URLError, TimeoutError):
        return ""
    return html_to_text(postings[0].get("description") or "") if postings else ""
