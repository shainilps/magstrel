import json

import pytest

from magstrel import db, refresh
from magstrel.models import Company, Job
from magstrel.sources.job import careers
from magstrel.sources.job.careers import _common, daytona, neysa


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    yield conn
    conn.close()


def _job(external_id: str, source: str = "careers") -> Job:
    return Job(
        raw={},
        source=source,
        external_id=external_id,
        company="Acme",
        role=f"Engineer {external_id}",
        location="Remote",
        official_posting_url=f"https://acme.dev/jobs/{external_id}",
        description="Build things.",  # known_external_ids only counts jobs with a description
    )


def _page(fetch) -> careers.CareerPage:
    return careers.CareerPage(slug="acme", company="Acme", careers_url="https://acme.dev/jobs", website=None, fetch=fetch)


def _open_ids(conn, source: str) -> set[str]:
    rows = conn.execute("SELECT external_id FROM jobs WHERE source = ? AND closed_at IS NULL", (source,))
    return {row["external_id"] for row in rows}


def test_every_module_is_loaded_and_the_template_is_not():
    pages = careers.load()
    slugs = {page.slug for page in pages}
    assert "_template" not in slugs and "_common" not in slugs
    assert {"flyio", "oxide", "daytona"} <= slugs
    assert all(page.company and page.careers_url.startswith("https://") for page in pages)


def test_careers_jobs_get_their_own_source_and_the_company_is_tagged(conn, monkeypatch):
    monkeypatch.setattr(careers, "load", lambda: [_page(lambda known: [_job("1"), _job("2")])])
    refresh.scrape_careers(conn)

    assert _open_ids(conn, "careers:acme") == {"1", "2"}
    company = next(c for c in db.list_companies(conn) if c.name == "Acme")
    assert company.tags == ["custom"]
    assert company.career_site == "https://acme.dev/jobs"


def test_a_job_gone_from_the_page_is_closed_and_known_ids_are_passed(conn, monkeypatch):
    monkeypatch.setattr(careers, "load", lambda: [_page(lambda known: [_job("1"), _job("2")])])
    refresh.scrape_careers(conn)

    seen_known: list[frozenset[str]] = []

    def second(known: frozenset[str]) -> list[Job]:
        seen_known.append(known)
        return [_job("1")]

    monkeypatch.setattr(careers, "load", lambda: [_page(second)])
    refresh.scrape_careers(conn)
    assert seen_known == [frozenset({"1", "2"})]
    assert _open_ids(conn, "careers:acme") == {"1"}


def test_a_broken_scraper_closes_nothing(conn, monkeypatch):
    monkeypatch.setattr(careers, "load", lambda: [_page(lambda known: [_job("1")])])
    refresh.scrape_careers(conn)

    def broken(known: frozenset[str]) -> list[Job]:
        raise ValueError("the careers page layout changed")

    monkeypatch.setattr(careers, "load", lambda: [_page(broken)])
    refresh.scrape_careers(conn)
    assert _open_ids(conn, "careers:acme") == {"1"}


def test_ats_and_careers_jobs_of_one_company_dont_close_each_other(conn, monkeypatch):
    company_id = db.add_company(conn, Company(name="Acme", ats="lever", board="acme"))
    monkeypatch.setattr(careers, "load", lambda: [_page(lambda known: [_job("c1")])])
    refresh.scrape_careers(conn)
    db.save_jobs(conn, company_id, [_job("l1", source="lever")])  # an ats scrape with close_missing

    assert _open_ids(conn, "careers:acme") == {"c1"}
    refresh.scrape_careers(conn)
    assert _open_ids(conn, "lever") == {"l1"}


def test_scrape_targets_filter_by_tag(conn):
    db.add_company(conn, Company(name="Mine", ats="lever", board="mine", tags=["custom"]))
    db.add_company(conn, Company(name="Theirs", ats="lever", board="theirs", tags=["ai"]))
    assert [t.name for t in db.list_scrape_targets(conn, tag="custom")] == ["Mine"]
    assert len(db.list_scrape_targets(conn)) == 2


def test_add_tag_is_idempotent(conn):
    company_id = db.add_company(conn, Company(name="Acme", tags=["ai"]))
    db.add_tag(conn, company_id, "custom")
    db.add_tag(conn, company_id, "custom")
    assert db.list_companies(conn)[0].tags == ["ai", "custom"]


def test_atom_entries():
    xml = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title type="html"><![CDATA[Kernel Engineer]]></title>
        <id>https://acme.dev/jobs/kernel</id>
        <link href="https://acme.dev/jobs/kernel"/>
        <updated>2026-11-12T00:00:00.000Z</updated>
        <content type="html">&lt;p&gt;Write a scheduler&lt;/p&gt;</content>
      </entry>
    </feed>"""
    [entry] = _common.atom_entries(xml)
    assert (entry["title"], entry["link"], entry["content"]) == (
        "Kernel Engineer", "https://acme.dev/jobs/kernel", "<p>Write a scheduler</p>",
    )
    assert entry["published"].year == 2026


def test_posting_location_joins_every_place():
    posting = {
        "jobLocation": [
            {"address": {"addressLocality": "Mumbai", "addressCountry": "IN"}},
            {"address": {"addressLocality": "Bangalore", "addressRegion": "Karnataka", "addressCountry": "IN"}},
        ]
    }
    assert _common.posting_location(posting) == "Mumbai, IN | Bangalore, Karnataka, IN"


def test_daytona_groups_roles_under_their_team(monkeypatch):
    p = '<p class="framer-text x">{}</p>'.format
    h6 = '<h6 class="framer-text y">{}</h6>'.format
    page = (
        p("Explore our open positions and join us.")
        + h6("Engineering") + p("Team Lead, GPU Sandboxes") + p("Engineering") + p("SF") + p("")
        + p("Senior Software Engineer") + p("Engineering") + p("SF or Croatia")
        + h6("People") + p("Technical Recruiting Lead") + p("People") + p("SF")
        + p("Didn't find a position?")
    )
    monkeypatch.setattr(daytona.net, "get_text", lambda url: page)
    jobs = daytona.fetch(frozenset())
    assert [(j.role, j.location, j.raw["team"]) for j in jobs] == [
        ("Team Lead, GPU Sandboxes", "SF", "Engineering"),
        ("Senior Software Engineer", "SF or Croatia", "Engineering"),
        ("Technical Recruiting Lead", "SF", "People"),
    ]
    assert jobs[0].external_id == "team-lead-gpu-sandboxes"


def test_daytona_fails_loudly_when_the_layout_changes(monkeypatch):
    monkeypatch.setattr(daytona.net, "get_text", lambda url: "<html>new design</html>")
    with pytest.raises(ValueError):
        daytona.fetch(frozenset())


def test_neysa_reads_jobs_out_of_the_next_js_payload():
    job = {
        "id": 51661, "account_id": 1517, "title": "Threat Detection Engineer", "listed": True, "on_career_page": True,
        "launch_at": "2026-07-22T08:38:02.000Z",
        "ats_job": {"workplace": "office", "offices": [{"location": "Chennai, Tamil Nadu, India"}]},
    }
    hidden = job | {"id": 7, "title": "Secret Role", "on_career_page": False}
    compact = {"separators": (",", ":")}  # how next.js writes it
    payload = "1:[" + ",".join(json.dumps(j, **compact) for j in (job, job, hidden)) + "]"
    page = f"<script>self.__next_f.push([1,{json.dumps(payload)}])</script>"
    assert [raw["title"] for raw in neysa._listed(page)] == ["Threat Detection Engineer"]


def test_a_bare_date_is_stored_as_utc():
    from datetime import UTC, datetime

    from magstrel.utils import age, to_iso

    stored = to_iso(datetime(2026, 3, 24))
    assert stored == "2026-03-24T00:00:00+00:00"
    assert age(stored) != "?"  # comparing with datetime.now(UTC) works
    assert to_iso(datetime(2026, 3, 24, tzinfo=UTC)) == stored
