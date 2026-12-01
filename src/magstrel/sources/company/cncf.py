from magstrel import net
from magstrel.models import Company
from magstrel.sources.company.yc import company_type_for, slug

# the CNCF landscape: cloud native projects and products, plus the crunchbase record
# of each organization behind them. Infra companies, many of them Go and Rust shops
LANDSCAPE_URL = "https://landscape.cncf.io/data/full.json"

TAG = "cncf"
# "CNCF Members" lists who pays for membership (Gold, Silver...), not what they build
_SKIP_CATEGORIES = {"CNCF Members"}


def fetch_companies() -> list[Company]:
    data = net.get_json(LANDSCAPE_URL, timeout=120)
    topics = _topics_by_org(data["items"])
    return [
        _to_company(org, topics.get(url, []))
        for url, org in data["crunchbase_data"].items()
        if org.get("company_type") == "for_profit" and org.get("name")  # no foundations
    ]


def _topics_by_org(items: list[dict]) -> dict[str, list[str]]:
    # what each organization builds, from its products: "observability", "service-mesh" ...
    topics: dict[str, list[str]] = {}
    for item in items:
        url = item.get("crunchbase_url")
        if not url or item.get("category") in _SKIP_CATEGORIES:
            continue
        tags = topics.setdefault(url, [])
        topic = slug(item.get("subcategory") or "")
        if topic and topic not in tags:
            tags.append(topic)
    return topics


def _to_company(org: dict, topics: list[str]) -> Company:
    low, high = org.get("num_employees_min"), org.get("num_employees_max")
    return Company(
        name=org["name"].strip(),
        website=org.get("homepage_url") or None,
        description=org.get("description") or "",
        tags=[TAG, *topics],
        employees_min=low,
        employees_max=high,
        company_type=company_type_for(high or low),
    )

