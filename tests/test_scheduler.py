import argparse
import signal
import threading
from contextlib import closing
from datetime import timedelta

import pytest

from magstrel import cli, daemon, db, refresh, scheduler


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGSTREL_DB", str(tmp_path / "test.db"))
    with closing(db.connect()) as conn:
        db.migrate(conn)
        db.set_state(conn, last_run_finished_at=refresh.now_iso())  # not due: only triggers run

    calls: list[bool] = []
    started = threading.Event()
    release = threading.Event()
    done = threading.Semaphore(0)

    def fake_refresh_all(conn, step, force=False):
        calls.append(force)
        started.set()
        release.wait(timeout=5)
        done.release()

    monkeypatch.setattr(scheduler, "refresh_all", fake_refresh_all)
    refresher = scheduler.Refresher(timedelta(days=1))
    refresher.start()
    yield refresher, calls, started, release, done
    release.set()
    refresher.stop()


def test_force_trigger_runs_with_force(runs):
    refresher, calls, _, release, done = runs
    release.set()
    refresher.trigger(force=True)
    assert done.acquire(timeout=5)
    assert calls == [True]


def test_force_during_a_normal_run_starts_another_run(runs):
    refresher, calls, started, release, done = runs
    refresher.trigger()
    assert started.wait(timeout=5)
    refresher.trigger(force=True)  # arrives mid-run: must not be swallowed
    release.set()
    assert done.acquire(timeout=5)
    assert done.acquire(timeout=5)
    assert calls == [False, True]


def test_normal_trigger_during_a_run_is_covered_by_it(runs):
    refresher, calls, started, release, done = runs
    refresher.trigger()
    assert started.wait(timeout=5)
    refresher.trigger()
    release.set()
    assert done.acquire(timeout=5)
    assert not done.acquire(timeout=0.5)
    assert calls == [False]


def test_refresh_all_force_reimports_companies(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    db.set_state(conn, companies_imported_at=refresh.now_iso())  # imported moments ago
    steps: list[str] = []
    for name in ("import_yc", "import_cncf", "discover_boards", "scrape_jobs",
                 "scrape_hn", "scrape_himalayas", "scrape_careers", "enrich_jobs"):
        monkeypatch.setattr(refresh, name, lambda *a, _name=name, **k: steps.append(_name))

    refresh.refresh_all(conn, step=lambda text: None)
    assert "import_yc" not in steps

    steps.clear()
    refresh.refresh_all(conn, step=lambda text: None, force=True)
    assert steps[:3] == ["import_yc", "import_cncf", "discover_boards"]
    conn.close()


@pytest.fixture
def cli_conn(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    db.set_state(conn, refresh_every="24h")
    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(daemon, "running_pid", lambda: 4242)
    monkeypatch.setattr(daemon.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    yield conn, sent
    conn.close()


def test_refresh_never_signals_a_server_without_the_handshake(cli_conn):
    conn, sent = cli_conn
    with pytest.raises(SystemExit, match="too old"):
        cli.cmd_refresh(conn, argparse.Namespace())
    db.set_state(conn, refresh_signal_pid="1111")  # written by an earlier server, not this one
    with pytest.raises(SystemExit, match="too old"):
        cli.cmd_refresh(conn, argparse.Namespace())
    assert sent == []


def test_refresh_signals_a_server_that_did_the_handshake(cli_conn):
    conn, sent = cli_conn
    db.set_state(conn, refresh_signal_pid="4242")
    cli.cmd_refresh(conn, argparse.Namespace())
    assert sent == [(4242, signal.SIGUSR1)]
