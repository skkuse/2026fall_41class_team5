"""The early-morning Today's Pick job (FR-F3-01, NFR-PER-11). Run from `backend/` with the same CP_DB and
CP_NOTICES_DB as the API (`scripts/dev.sh` beta home: CP_DB=$PWD/beta.sqlite):

    .venv/bin/python -m app.features.briefing.daily --now                 # collect, then make today's lists, once
    .venv/bin/python -m app.features.briefing.daily --now --skip-collect  # no crawl: summaries + lists
    .venv/bin/python -m app.features.briefing.daily --serve               # keep running on the `daily:` schedule

1. Collect: the crawler (`tools/crawl/run.py`) on the registry's enabled, robots-allowed notice boards, as one
   subprocess with a timeout, so a slow or blocked site never stops the next steps.
2. Summaries (only with CP_NOTICE_LLM_SUMMARY=1 and paid LLM calls allowed, DG-10/DG-4): one checked LLM card summary per new notice text
   (`llm_summary.py`); without them, or when one fails, cards keep the extract.
3. Lists: for every onboarded user who opened Today's Pick within `active_days`, rank the current notices and save
   today's list. The API shows it from `publish_at` when CP_BRIEFING_DAILY=1 (`schedule.py`).

One run at a time per database (file lock). Settings: `config/weights/curation.yaml` `daily:`.
"""

import argparse
import contextlib
import hashlib
import json
import logging
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.fakes import state as clock
from app.features.notices.repo import default_path as notices_db_path

from . import llm_summary, schedule
from .repo import BriefingRepository
from .service import Service

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[4]  # repo root: `python -m tools.crawl.run` runs from here
Runner = Callable[..., subprocess.CompletedProcess]

try:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

except ImportError:  # Windows
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True


def registry_path() -> Path:
    return ROOT / "backend" / "config" / "registry" / "sources.json"


def collect_sources() -> list[str]:
    sources = json.loads(registry_path().read_text(encoding="utf-8"))["sources"]
    return [
        s["source_id"]
        for s in sources
        if s.get("enabled") and s.get("robots_status") == "allowed" and s.get("source_type") == "notice_board"
    ]


def _crawl_report(stdout: str) -> dict[str, Any]:
    out = json.loads(stdout.strip().splitlines()[-1])
    results = out.get("results", [])
    return {
        **{key: sum(r.get(key, 0) for r in results) for key in ("inserted", "updated", "unchanged")},
        "skipped": {r["source_id"]: r["skipped"] for r in results if r.get("skipped") and "source_id" in r},
        "requests": out.get("requests", 0),
        "stopped": out.get("stopped"),
    }


def collect(runner: Runner = subprocess.run) -> dict[str, Any]:
    """Step 1. Never raises: a failure is reported in `error` and the lists are still made from stored notices."""
    cfg = schedule.settings()
    ids = collect_sources()
    report: dict[str, Any] = {"sources": len(ids), "inserted": 0, "updated": 0, "requests": 0, "error": None}
    if not ids:
        return report
    cmd = [sys.executable, "-m", "tools.crawl.run", *(arg for sid in ids for arg in ("--source-id", sid))]
    db = notices_db_path().resolve()  # the crawler runs from the repo root; the API reads this file from backend/
    cmd += ["--limit", str(cfg["crawl_limit"]), "--budget", str(cfg["crawl_budget"]), "--db", str(db)]
    timeout = cfg["crawl_timeout_s"]
    try:
        done = runner(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {**report, "error": f"timeout after {timeout}s"}
    except OSError as exc:
        return {**report, "error": f"crawler not started: {exc}"}
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()[-1:] or [""]
        return {**report, "error": f"crawler exit {done.returncode}: {tail[0][:200]}"}
    try:
        return {**report, **_crawl_report(done.stdout or "")}
    except (ValueError, IndexError, KeyError, TypeError, AttributeError):
        return {**report, "error": "unreadable crawler output"}


def make_lists(service: Service) -> dict[str, int]:
    """Step 3. One user's failure never stops the others."""
    since = clock.today() - timedelta(days=schedule.settings()["active_days"])
    made = failed = 0
    for user_id in service.repo.active_users(since):
        try:
            if not service.repo.onboarding_done(user_id):
                continue
            service.make_list(user_id)
        except Exception:  # isolate users: one bad profile or a busy database never stops the others
            log.exception("daily list not made for one user")
            failed += 1
        else:
            made += 1
    return {"users": made, "failed": failed}


def summarize(service: Service) -> dict[str, Any]:
    """Step 2 (DG-4 opt-in): one LLM card summary per new notice text. Never raises; cards keep the extract."""
    client = llm_summary.default_client()
    if client is None:
        if not llm_summary.enabled():
            return {"skipped": "LLM summaries are off (CP_NOTICE_LLM_SUMMARY, DG-10)"}
        if llm_summary._p1_client() is None:
            return {"skipped": "P1 OpenAI client not connected (app.agent.core.openai_client)"}
        return {"skipped": "paid LLM calls are off (CP_ALLOW_PAID_LLM + OPENAI_API_KEY, DG-4)"}
    try:
        return llm_summary.summarize_new(service.repo, client, llm_summary.model_name())
    except Exception as exc:  # a broken store or config must not stop the lists
        log.exception("LLM summaries stopped")
        return {"error": type(exc).__name__}


@contextlib.contextmanager
def run_lock(db_path: Path) -> Iterator[bool]:
    """Yields whether this process holds the job lock for `db_path` (lock file in the temp dir, released on exit)."""
    digest = hashlib.sha256(str(Path(db_path).resolve()).encode()).hexdigest()[:16]
    lock_path = Path(tempfile.gettempdir()) / f"campus-pilot-briefing-daily-{digest}.lock"
    with open(lock_path, "a+b") as handle:
        yield _try_lock(handle.fileno())


def run_once(*, skip_collect: bool = False, lists: bool = True, runner: Runner = subprocess.run) -> dict[str, Any]:
    service = Service(BriefingRepository())
    with run_lock(service.repo.path) as held:
        if not held:
            return {"skipped": "another daily run is in progress"}
        report: dict[str, Any] = {"date": clock.today().isoformat()}
        report["collect"] = None if skip_collect else collect(runner)
        report["summaries"] = summarize(service)
        if lists:
            report.update(make_lists(service))
        return report


def serve(
    now: Callable[[], datetime] = lambda: datetime.now(clock.KST),
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    cfg = schedule.settings()
    while True:
        slot, lists = schedule.next_slot(now(), run_at=cfg["run_at"], every_hours=cfg["collect_every_hours"])
        log.info("next daily run %s (lists: %s)", slot.isoformat(timespec="minutes"), lists)
        while (left := (slot - now()).total_seconds()) > 0:
            sleep(min(left, 60.0))  # short naps survive laptop sleep and clock changes
        try:
            report = run_once(lists=lists)
        except Exception:  # keep the schedule: tomorrow's run must still happen
            log.exception("daily run failed")
            continue
        print(json.dumps(report, ensure_ascii=False), flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.features.briefing.daily", description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--now", action="store_true", help="run once and exit")
    mode.add_argument("--serve", action="store_true", help="run on the daily schedule until stopped")
    parser.add_argument("--skip-collect", action="store_true", help="with --now: use stored notices (no crawl)")
    args = parser.parse_args(argv)
    if args.serve and args.skip_collect:
        parser.error("--skip-collect works only with --now (--serve always collects)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not schedule.enabled():
        log.warning("CP_BRIEFING_DAILY is not 1: the API ranks live and will not show these lists")
    if args.serve:
        serve()
        return 0
    report = run_once(skip_collect=args.skip_collect)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if "skipped" in report else 0


if __name__ == "__main__":
    raise SystemExit(main())
