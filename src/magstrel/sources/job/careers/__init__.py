import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass

from magstrel.models import Job

# every careers-page company is on the user's own watchlist, not the general crawl
TAG = "custom"

# one module per company, each scraping that company's own careers page.
# a module is picked up automatically if it defines COMPANY, CAREERS_URL and fetch(known_ids);
# files starting with "_" (like _template.py) are skipped


@dataclass(frozen=True)
class CareerPage:
    slug: str
    company: str
    careers_url: str
    website: str | None
    fetch: Callable[[frozenset[str]], list[Job]]

    @property
    def source(self) -> str:
        return f"careers:{self.slug}"


def load() -> list[CareerPage]:
    pages = []
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        pages.append(
            CareerPage(
                slug=info.name,
                company=module.COMPANY,
                careers_url=module.CAREERS_URL,
                website=getattr(module, "WEBSITE", None),
                fetch=module.fetch,
            )
        )
    return pages
