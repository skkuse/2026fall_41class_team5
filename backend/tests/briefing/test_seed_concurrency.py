"""Issue #8: concurrent first requests on a fresh briefing DB must not fail, and the demo seed is created once."""

import sqlite3
import threading

from _isolation import _no_private_notices  # noqa: E402,F401

from app.features.briefing.repo import _SEEDED, BriefingRepository
from app.features.briefing.service import Service

ROUNDS, CLIENTS = 10, 16


def _first_requests(path) -> list[BaseException]:
    """CLIENTS threads open their own repository (own connection, like a second server) and read at once."""
    barrier = threading.Barrier(CLIENTS)
    errors: list[BaseException] = []

    def client(n: int) -> None:
        try:
            barrier.wait()
            assert Service(BriefingRepository(path)).today(f"user-{n}").briefings
        except BaseException as exc:  # noqa: BLE001 - every failure is reported by the test
            errors.append(exc)

    threads = [threading.Thread(target=client, args=(n,)) for n in range(CLIENTS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_concurrent_first_requests_on_a_fresh_db_never_fail(tmp_path):
    for round_no in range(ROUNDS):
        path = tmp_path / f"fresh-{round_no}.db"
        errors = _first_requests(path)
        assert errors == [], f"round {round_no}: {errors[:3]}"
        with sqlite3.connect(path) as conn:
            assert conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0] == len(_SEEDED)


def test_seed_is_not_repeated_when_the_db_already_has_rows(tmp_path):
    path = tmp_path / "briefing.db"
    BriefingRepository(path).insert_notice(9001, "채팅에서 고정", "요약", None, False)
    BriefingRepository(path)  # a second start must not add the demo rows on top of user rows
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0] == len(_SEEDED) + 1
