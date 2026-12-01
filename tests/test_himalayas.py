import urllib.error
from datetime import UTC, datetime, timedelta

import pytest

from magstrel import db, refresh
from magstrel.models import Company
from magstrel.sources.job import himalayas


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    yield conn
    conn.close()


def _raw(guid: str, company: str = "Colonist", **extra) -> dict:
    return {
        "title": " DevOps Engineer ",
        "companyName": company,
        "locationRestrictions": [],
        "description": "<p>Run our <strong>Go</strong> services.</p>",
        "pubDate": 1796001481,
        "expiryDate": 1801185481,
        "minSalary": None,
        "maxSalary": None,
        "salaryPeriod": "annual",
        "currency": None,
        "applicationLink": f"https://himalayas.app/companies/x/jobs/{guid}?utm_source=api",
        "guid": f"https://himalayas.app/companies/x/jobs/{guid}",
    } | extra


def _open_ids(conn) -> set[str]:
    rows = conn.execute("SELECT external_id FROM jobs WHERE source = 'himalayas' AND closed_at IS NULL")
    return {row["external_id"].rsplit("/", 1)[-1] for row in rows}


def test_a_job_with_no_country_list_is_worldwide():
    company, job = himalayas.to_job(_raw("a"))
    assert company == "Colonist"
    assert (job.role, job.location, job.work_type) == ("DevOps Engineer", "Remote (Worldwide)", "remote")
    assert job.description == "Run our Go services."
    assert job.published == datetime.fromtimestamp(1796001481, UTC)
    assert job.official_posting_url.endswith("?utm_source=api")


def test_country_restrictions_go_in_the_location():
    _, job = himalayas.to_job(_raw("a", locationRestrictions=["India", "Singapore"]))
    assert job.location == "Remote (India, Singapore)"


@pytest.mark.parametrize(
    ("low", "high", "period", "currency", "expected"),
    [
        (50, 150, "hourly", "USD", "USD 50–150/hour"),
        (150, 150, "hourly", "USD", "USD 150/hour"),
        (1200000, 2400000, "annual", "INR", "INR 1,200,000–2,400,000/year"),
        (None, 90000, "annual", None, "USD 90,000/year"),
        (None, None, "annual", None, None),
    ],
)
def test_salary(low, high, period, currency, expected):
    _, job = himalayas.to_job(_raw("a", minSalary=low, maxSalary=high, salaryPeriod=period, currency=currency))
    assert job.salary == expected


def test_reads_every_page_and_drops_repeats(monkeypatch):
    pages = {
        1: {"jobs": [_raw("a"), _raw("b")], "offset": 0, "totalCount": 3},
        2: {"jobs": [_raw("b"), _raw("c")], "offset": 2, "totalCount": 3},  # "b" was pushed down
    }
    asked = []

    def fake_get(url):
        page = int(url.rsplit("=", 1)[-1])
        asked.append(page)
        return pages[page]

    monkeypatch.setattr(himalayas, "_get", fake_get)
    monkeypatch.setattr(himalayas, "MIN_INTERVAL", 0)
    found, complete = himalayas.fetch_latest()
    assert asked == [1, 2] and complete
    assert sorted(job.external_id.rsplit("/", 1)[-1] for _, job in found) == ["a", "b", "c"]


def test_companies_we_scrape_directly_are_skipped(conn, monkeypatch):
    db.add_company(conn, Company(name="Grafana Labs", ats="greenhouse", board="grafanalabs"))
    monkeypatch.setattr(
        himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("a")), himalayas.to_job(_raw("b", "grafana labs"))], True)
    )
    assert refresh.scrape_himalayas(conn) == 1
    assert _open_ids(conn) == {"a"}
    colonist = next(c for c in db.list_companies(conn) if c.name == "Colonist")
    assert colonist.tags == ["himalayas"]


def test_a_missing_job_closes_only_after_the_grace_period(conn, monkeypatch):
    monkeypatch.setattr(himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("a")), himalayas.to_job(_raw("b"))], True))
    refresh.scrape_himalayas(conn)

    monkeypatch.setattr(himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("a"))], True))
    refresh.scrape_himalayas(conn)
    assert _open_ids(conn) == {"a", "b"}  # one missed crawl is not enough

    old = (datetime.now(UTC) - refresh.HIMALAYAS_GRACE - timedelta(hours=1)).isoformat()
    conn.execute("UPDATE jobs SET last_seen = ? WHERE external_id LIKE '%/b'", (old,))
    conn.commit()
    refresh.scrape_himalayas(conn)
    assert _open_ids(conn) == {"a"}


def test_a_failed_crawl_closes_nothing(conn, monkeypatch):
    monkeypatch.setattr(himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("a"))], True))
    refresh.scrape_himalayas(conn)
    conn.execute("UPDATE jobs SET last_seen = '2000-01-01T00:00:00+00:00'")
    conn.commit()

    def broken():
        raise TimeoutError("himalayas is down")

    monkeypatch.setattr(himalayas, "fetch_latest", broken)
    assert refresh.scrape_himalayas(conn) == 0
    assert _open_ids(conn) == {"a"}


def test_a_crawl_that_breaks_halfway_keeps_its_pages(monkeypatch):
    def fake_get(url):
        if url.endswith("page=2"):
            raise urllib.error.HTTPError(url, 429, "too many requests", None, None)  # type: ignore[arg-type]
        return {"jobs": [_raw("a")], "offset": 0, "totalCount": 40}

    monkeypatch.setattr(himalayas, "_get", fake_get)
    monkeypatch.setattr(himalayas, "MIN_INTERVAL", 0)
    found, complete = himalayas.fetch_latest()
    assert len(found) == 1 and not complete


def test_a_partial_crawl_saves_jobs_but_closes_nothing(conn, monkeypatch):
    monkeypatch.setattr(himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("a")), himalayas.to_job(_raw("b"))], True))
    refresh.scrape_himalayas(conn)
    conn.execute("UPDATE jobs SET last_seen = '2000-01-01T00:00:00+00:00'")
    conn.commit()

    monkeypatch.setattr(himalayas, "fetch_latest", lambda: ([himalayas.to_job(_raw("c"))], False))
    assert refresh.scrape_himalayas(conn) == 1
    assert _open_ids(conn) == {"a", "b", "c"}


def test_the_api_key_is_sent_when_set(monkeypatch):
    sent = {}
    monkeypatch.setenv(himalayas.API_KEY_ENV, "secret")
    monkeypatch.setattr(himalayas.net, "get_json", lambda url, headers=None: sent.update(headers or {}) or {})
    himalayas._get("https://himalayas.app/jobs/api/search?page=1")
    assert sent == {"Authorization": "Bearer secret"}
