"""The default flow list, in priority order. Each flow module is imported lazily so a missing one never breaks chat."""

from __future__ import annotations

import importlib
import logging
import os

log = logging.getLogger("uvicorn.error.ask")

# (module, class) under app.features.chat.flows; order = priority when several flows claim a turn
_FLOWS = (
    ("graduation", "GraduationFlow"),
    ("review_qa", "ReviewQAFlow"),  # review questions about a named / just-shown course
    ("recent_notices", "RecentNoticesFlow"),  # "오늘 올라온 공지" (by posted date)
    ("cross_major", "CrossMajorFlow"),  # a named other department ("경영학과 수업") before the own-major planner
    ("timetable", "TimetableFlow"),
    ("today", "TodayFlow"),
    ("week", "WeekFlow"),
    ("scholarship", "ScholarshipFlow"),
    ("plaza", "PlazaFlow"),
    ("activity", "ActivityFlow"),
    ("club", "ClubFlow"),
    ("notice", "NoticeFlow"),
)


def default_flows() -> list:
    flows = []
    timetable = None
    if os.getenv("CP_ASK_TIMETABLE", "1") != "0":
        from .timetable import TimetableFlow

        timetable = TimetableFlow()  # one planner: graduation hands its course to the same conversation
    for module, cls in _FLOWS:
        if module == "timetable":
            if timetable is not None:
                flows.append(timetable)
            continue
        if module == "graduation" and timetable is None:
            continue
        try:
            factory = getattr(importlib.import_module(f"{__package__}.{module}"), cls)
            flows.append(factory(timetable) if module == "graduation" else factory())
        except (ImportError, AttributeError):
            continue  # flow not built yet
        except Exception:  # noqa: BLE001 - a broken flow must not take chat down
            log.exception("ask.flow %s failed to load", module)
    return flows
