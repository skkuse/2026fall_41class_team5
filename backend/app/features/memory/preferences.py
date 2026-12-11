"""Preference memory (CON-005: rules in code). Per-user weights over `division:<x>` and `tag:<x>` keys.

record_event is idempotent per (user, activity, type). Weights live in [-1, 1] and decay x0.95 per day,
applied lazily from the stored day.
"""

from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from . import db

_CFG = Path(__file__).resolve().parents[3] / "config" / "weights" / "preference.yaml"


@lru_cache(maxsize=1)
def config() -> dict:
    return yaml.safe_load(_CFG.read_text(encoding="utf-8"))


def _clamp(v: float) -> float:
    lo, hi = config()["range"]
    return max(lo, min(hi, v))


def _decayed(weight: float, stored_day: str, today: date) -> float:
    days = max(0, (today - date.fromisoformat(stored_day)).days)
    return weight * config()["daily_decay"] ** days


def weights(user_id: str, today: date | None = None) -> dict[str, float]:
    today = today or date.today()
    with db.LOCK:
        rows = db.conn().execute("SELECT key, weight, day FROM pref_weights WHERE user_id=?", (user_id,)).fetchall()
    return {r["key"]: _decayed(r["weight"], r["day"], today) for r in rows}


def _bump(user_id: str, key: str, delta: float, today: date) -> None:
    c = db.conn()
    row = c.execute("SELECT weight, day FROM pref_weights WHERE user_id=? AND key=?", (user_id, key)).fetchone()
    base = _decayed(row["weight"], row["day"], today) if row else 0.0
    c.execute(
        "INSERT INTO pref_weights(user_id,key,weight,day) VALUES(?,?,?,?) "
        "ON CONFLICT(user_id,key) DO UPDATE SET weight=excluded.weight, day=excluded.day",
        (user_id, key, _clamp(base + delta), today.isoformat()),
    )


def record_event(
    user_id: str,
    activity_id: int,
    event: str,
    division: str | None,
    tags: list[str],
    today: date | None = None,
    *,
    commit: bool = True,
) -> bool:
    """Apply an event once per (user, activity, event). With commit=False the caller owns the transaction."""
    spec = config()["events"].get(event)
    if spec is None:
        raise ValueError(f"unknown preference event: {event}")
    today = today or date.today()
    with db.LOCK:
        c = db.conn()
        try:
            cur = c.execute(
                "INSERT OR IGNORE INTO pref_events(user_id,activity_id,type) VALUES(?,?,?)",
                (user_id, activity_id, event),
            )
            if cur.rowcount == 0:
                if commit:
                    c.commit()
                return False
            if division:
                _bump(user_id, f"division:{division}", spec["division"], today)
            for tag in tags:
                _bump(user_id, f"tag:{tag}", spec["tag"], today)
            if commit:
                c.commit()
        except Exception:
            if commit:
                c.rollback()
            raise
    return True


def _sync_seeds(user_id: str, prefix: str, targets: dict[str, float], remove: bool, today: date) -> None:
    """Make the profile-seeded part of `prefix:*` weights match `targets` (key -> start weight).

    Raising: a key below its target is lifted to it and the lift is recorded in `pref_seed`.
    Lowering (remove=True): a seeded key no longer in `targets` loses exactly the seeded amount (decayed like the
    weight itself), so what feedback taught the system stays. Never lowers an existing weight otherwise.
    Caller holds db.LOCK and commits.
    """
    c = db.conn()
    have = weights(user_id, today)
    seeds = {r["key"]: r for r in c.execute("SELECT key, amount, day FROM pref_seed WHERE user_id=?", (user_id,))}
    for key, target in targets.items():
        gap = target - have.get(key, 0.0)
        if gap > 0:
            _bump(user_id, key, gap, today)
            old = _decayed(seeds[key]["amount"], seeds[key]["day"], today) if key in seeds else 0.0
            c.execute(
                "INSERT INTO pref_seed(user_id,key,amount,day) VALUES(?,?,?,?) "
                "ON CONFLICT(user_id,key) DO UPDATE SET amount=excluded.amount, day=excluded.day",
                (user_id, key, old + gap, today.isoformat()),
            )
    if remove:
        for key, row in seeds.items():
            if key.startswith(prefix) and key not in targets:
                _bump(user_id, key, -_decayed(row["amount"], row["day"], today), today)
                c.execute("DELETE FROM pref_seed WHERE user_id=? AND key=?", (user_id, key))


def sync_divisions(user_id: str, divisions: list[str], today: date | None = None, *, commit: bool = True) -> None:
    """Division picker: chosen divisions start at `initial_division`; un-chosen ones lose their seeded start weight."""
    today = today or date.today()
    start = config()["initial_division"]
    with db.LOCK:
        _sync_seeds(user_id, "division:", {f"division:{d}": start for d in divisions}, True, today)
        if commit:
            db.conn().commit()


def init_divisions(user_id: str, divisions: list[str], today: date | None = None) -> None:
    """First-run division picker seeds a positive weight (never lowers an existing one)."""
    today = today or date.today()
    start = config()["initial_division"]
    with db.LOCK:
        _sync_seeds(user_id, "division:", {f"division:{d}": start for d in divisions}, False, today)
        db.conn().commit()


def _onboarding_targets(interests: list[str], hobbies: list[str], goals: list[str]) -> dict[str, float]:
    cfg = config()["onboarding"]
    out: dict[str, float] = {}
    for group, ids in (("interests", interests), ("hobbies", hobbies), ("goals", goals)):
        for tag in ids:
            out[f"tag:{tag}"] = max(out.get(f"tag:{tag}", 0.0), cfg[group])
    return out


def sync_onboarding(
    user_id: str,
    interests: list[str],
    hobbies: list[str],
    goals: list[str],
    today: date | None = None,
    *,
    commit: bool = True,
) -> None:
    """Profile edit: seed `tag:<id>` for the current answers and undo the seed of answers that were dropped."""
    today = today or date.today()
    with db.LOCK:
        _sync_seeds(user_id, "tag:", _onboarding_targets(interests, hobbies, goals), True, today)
        if commit:
            db.conn().commit()


def init_onboarding(
    user_id: str,
    interests: list[str],
    hobbies: list[str],
    goals: list[str],
    today: date | None = None,
    *,
    commit: bool = True,
) -> None:
    """Seed `tag:<id>` weights from onboarding answers (topic codes shared with activities/notices).
    Raises a weight up to the configured start value; never lowers an existing one.
    With commit=False the caller holds db.LOCK and owns the transaction."""
    today = today or date.today()
    with db.LOCK:
        _sync_seeds(user_id, "tag:", _onboarding_targets(interests, hobbies, goals), False, today)
        if commit:
            db.conn().commit()


def reset(user_id: str) -> None:
    """Forget everything learned for one user: weights, the idempotency ledger and the seed ledger.
    The caller re-seeds from the profile (see ActivityService.reset_preferences)."""
    with db.LOCK:
        c = db.conn()
        for table in ("pref_weights", "pref_events", "pref_seed"):
            c.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))  # noqa: S608 (constant table names)
        c.commit()
