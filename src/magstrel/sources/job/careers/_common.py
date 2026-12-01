import html
import json
import re
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime

from magstrel import net
from magstrel.utils import html_to_text

_ATOM = "{http://www.w3.org/2005/Atom}"
_NOISE = re.compile(r"<(script|style|nav|header|footer|svg|noscript)\b.*?</\1>", re.S | re.I)


def atom_entries(xml: str) -> list[dict]:
    entries = []
    for entry in ET.fromstring(xml).iter(f"{_ATOM}entry"):
        link = entry.find(f"{_ATOM}link")
        published = entry.findtext(f"{_ATOM}published") or entry.findtext(f"{_ATOM}updated")
        entries.append(
            {
                "id": entry.findtext(f"{_ATOM}id") or "",
                "title": (entry.findtext(f"{_ATOM}title") or "").strip(),
                "link": link.get("href") if link is not None else "",
                "content": entry.findtext(f"{_ATOM}content") or entry.findtext(f"{_ATOM}summary") or "",
                "published": datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None,
            }
        )
    return entries


def page_text(url: str) -> str:
    # the readable text of a job's own page, for sites whose listing has no description.
    # "" on failure: the upsert keeps what was stored, and the next scrape tries again
    try:
        page = net.get_text(url)
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError):
        return ""
    main = re.search(r"<main\b.*?</main>", page, re.S | re.I)
    return html_to_text(_NOISE.sub(" ", main.group(0) if main else page))


def plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(fragment))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def job_postings(page: str) -> list[dict]:
    # schema.org JobPosting blocks, which some careers sites embed for google jobs
    found = []
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        found += [item for item in items if isinstance(item, dict) and item.get("@type") == "JobPosting"]
    return found


def posting_location(posting: dict) -> str:
    places = posting.get("jobLocation") or []
    places = places if isinstance(places, list) else [places]
    names = []
    for place in places:
        address = place.get("address") or {}
        parts = (address.get(key) for key in ("addressLocality", "addressRegion", "addressCountry"))
        names.append(", ".join(dict.fromkeys(p for p in parts if isinstance(p, str) and p)))
    return " | ".join(n for n in names if n)
