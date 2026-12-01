import pytest

from magstrel import db, net, refresh
from magstrel.models import Company
from magstrel.sources.company import cncf

GRAFANA = "https://www.crunchbase.com/organization/grafana-labs"
FOUNDATION = "https://www.crunchbase.com/organization/linux-foundation"

LANDSCAPE = {
    "crunchbase_data": {
        GRAFANA: {
            "name": "Grafana Labs",
            "company_type": "for_profit",
            "homepage_url": "https://grafana.com",
            "description": "Observability platform.",
            "num_employees_min": 1001,
            "num_employees_max": 5000,
        },
        FOUNDATION: {"name": "Linux Foundation", "company_type": "non_profit", "homepage_url": "https://linuxfoundation.org"},
    },
    "items": [
        {"name": "Grafana", "category": "Observability and Analysis", "subcategory": "Observability", "crunchbase_url": GRAFANA},
        {"name": "Loki", "category": "Observability and Analysis", "subcategory": "Observability", "crunchbase_url": GRAFANA},
        {"name": "k6", "category": "App Definition and Development", "subcategory": "Continuous Integration & Delivery", "crunchbase_url": GRAFANA},
        {"name": "Grafana Labs", "category": "CNCF Members", "subcategory": "Gold", "crunchbase_url": GRAFANA},
    ],
}


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def landscape(monkeypatch):
    monkeypatch.setattr(net, "get_json", lambda url, timeout=30: LANDSCAPE)


def test_only_companies_with_their_products_as_tags():
    [grafana] = cncf.fetch_companies()  # the foundation is left out
    assert grafana.name == "Grafana Labs"
    assert grafana.website == "https://grafana.com"
    assert grafana.tags == ["cncf", "observability", "continuous-integration-delivery"]  # not "gold"
    assert (grafana.employees_min, grafana.employees_max, grafana.company_type) == (1001, 5000, "bigtech")


def test_a_company_already_here_under_another_name_is_matched_by_website(conn):
    db.add_company(conn, Company(name="Grafana", website="http://www.grafana.com/", tags=["hn-hiring"]))
    assert refresh.import_cncf(conn) == (0, 1)
    [company] = db.list_companies(conn)
    assert company.name == "Grafana"  # what you already had is never overwritten
    assert company.tags == ["hn-hiring", "cncf", "observability", "continuous-integration-delivery"]
    assert company.description == "Observability platform."


def test_importing_twice_adds_nothing_new(conn):
    assert refresh.import_cncf(conn) == (1, 0)
    assert refresh.import_cncf(conn) == (0, 1)
    assert db.count_companies(conn) == 1


def test_a_different_company_with_the_same_name_is_left_alone(conn):
    db.add_company(conn, Company(name="grafana labs", website="https://grafana-labs.example", tags=["yc-backed"]))
    assert refresh.import_cncf(conn) == (0, 0)
    [company] = db.list_companies(conn)
    assert company.tags == ["yc-backed"]
    assert company.description == ""


def test_a_namesake_without_a_website_is_the_same_company(conn):
    db.add_company(conn, Company(name="Grafana Labs", tags=["hn-hiring"]))
    assert refresh.import_cncf(conn) == (0, 1)
    [company] = db.list_companies(conn)
    assert company.website == "https://grafana.com"
