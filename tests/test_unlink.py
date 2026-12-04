import socket
import urllib.error

import pytest

from magstrel import db, net, refresh
from magstrel.models import Company, Job
from magstrel.sources.company import discover


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    yield conn
    conn.close()


def _job(external_id: str, source: str) -> Job:
    return Job(
        raw={},
        source=source,
        external_id=external_id,
        company="Accor",
        role=f"Role {external_id}",
        location="Paris",
        official_posting_url=f"https://example.com/{external_id}",
        description="A job.",
    )


def _open_sources(conn, company_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT source FROM jobs WHERE company_id = ? AND closed_at IS NULL ORDER BY source", (company_id,)
    )
    return [row["source"] for row in rows]


def test_discovery_skips_companies_that_only_posted_on_himalayas(conn):
    db.add_company(conn, Company(name="Accor", tags=["himalayas"]))
    db.add_company(conn, Company(name="Startup", tags=["yc-backed", "himalayas"]))
    db.add_company(conn, Company(name="Poster", tags=["hn-hiring", "himalayas"]))
    db.add_company(conn, Company(name="Handmade", tags=[]))

    names = [c.name for c in db.companies_to_discover(conn, "9999")]
    assert names == ["Handmade", "Poster", "Startup"]


def test_unlink_closes_only_the_boards_jobs(conn):
    company_id = db.add_company(
        conn, Company(name="Accor", ats="smartrecruiters", board="accorhotel", tags=["himalayas"])
    )
    db.save_jobs(conn, company_id, [_job("s1", "smartrecruiters"), _job("s2", "smartrecruiters")])
    db.save_jobs(conn, company_id, [_job("h1", "himalayas"), _job("hn1", "hn")], close_missing=False)

    assert db.unlink_board(conn, company_id) == 2
    assert _open_sources(conn, company_id) == ["himalayas", "hn"]


def test_unlink_himalayas_only_lists_first_and_changes_nothing_without_apply(conn):
    accor = db.add_company(conn, Company(name="Accor", ats="smartrecruiters", board="accorhotel", tags=["himalayas"]))
    stripe = db.add_company(conn, Company(name="Stripe", ats="greenhouse", board="stripe", tags=["yc-backed", "himalayas"]))
    db.save_jobs(conn, accor, [_job("s1", "smartrecruiters"), _job("h1", "himalayas")])
    db.save_jobs(conn, stripe, [_job("g1", "greenhouse")])

    found = refresh.unlink_himalayas_only(conn)
    assert [(c.name, n) for c, n in found] == [("Accor", 1)]
    assert _open_sources(conn, accor) == ["himalayas", "smartrecruiters"]  # dry run

    refresh.unlink_himalayas_only(conn, apply=True)
    assert _open_sources(conn, accor) == ["himalayas"]
    assert _open_sources(conn, stripe) == ["greenhouse"]  # a company we track keeps its board
    assert db.himalayas_only_boards(conn) == []


def test_unlinked_himalayas_companies_are_never_rediscovered(conn):
    company_id = db.add_company(conn, Company(name="Accor", ats="smartrecruiters", board="accorhotel", tags=["himalayas"]))
    db.unlink_board(conn, company_id)
    assert db.companies_to_discover(conn, "9999") == []  # not even after RECHECK_BOARDS_AFTER


def test_overlong_board_names_are_not_tried():
    name = "America First Policy Institute Office for Fiscal and Regulatory Analysis"
    assert all(len(board) <= discover.MAX_BOARD_LENGTH for board in discover.candidate_boards(name, None))


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError("u", 404, "Not Found", None, None),  # type: ignore[arg-type]
        urllib.error.HTTPError("u", 403, "Forbidden", None, None),  # type: ignore[arg-type]
        urllib.error.URLError(socket.gaierror(-5, "No address associated with hostname")),
    ],
)
def test_probe_treats_missing_boards_as_none(monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(net, "get_json", fail)
    assert discover._probe("https://nordicrecruiters.recruitee.com/api/offers/") is None


def test_probe_still_raises_on_server_errors(monkeypatch):
    def fail(*args, **kwargs):
        raise urllib.error.HTTPError("u", 502, "Bad Gateway", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(net, "get_json", fail)
    with pytest.raises(urllib.error.HTTPError):
        discover._probe("https://api.lever.co/v0/postings/bcwgroup")
