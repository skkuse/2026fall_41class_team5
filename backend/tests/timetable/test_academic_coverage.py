"""Synthetic coverage guard for recommendation ranking across academic profiles."""

from dataclasses import replace

from app.features.timetable.models import Course
from app.features.timetable.ranking import rank_courses

PROFILES = {
    "humanities": ("HUM", ("humanities",)),
    "business": ("BUS", ("business",)),
    "natural_science": ("NAT", ("natural_science",)),
    "engineering": ("ENG", ("engineering",)),
}


def _courses() -> list[Course]:
    rows = []
    for i, (prefix, topic) in enumerate(
        (("HUM", "humanities"), ("BUS", "business"), ("NAT", "natural_science"), ("ENG", "engineering"))
    ):
        rows.append(
            Course(
                f"{prefix}-1",
                f"{prefix}1001",
                f"{topic} core",
                3,
                "전공일반",
                (("MON", i + 1, i + 1),),
                (topic,),
                (),
                "01",
                None,
                None,
                None,
                "home",
                20,
            )
        )
    rows.extend(
        [
            Course(
                "GE-1",
                "GED1001",
                "general elective",
                3,
                "교양",
                (("FRI", 1, 1),),
                ("business",),
                (),
                "01",
                None,
                None,
                None,
                "ge",
                8,
            ),
            Course(
                "DM-1",
                "DM1001",
                "double major bridge",
                3,
                "전공일반",
                (("FRI", 2, 2),),
                ("engineering",),
                (),
                "01",
                None,
                None,
                None,
                "home",
                20,
            ),
        ]
    )
    return rows


def test_all_academic_profiles_have_a_deterministic_home_recommendation():
    courses = _courses()
    for _, (prefix, interests) in PROFILES.items():
        scoped = [replace(c, tier="home" if c.code.startswith(prefix) else c.tier) for c in courses]
        first = rank_courses(scoped, interests)
        second = rank_courses(list(reversed(scoped)), interests)
        assert first == second
        expected = {f"{prefix}1001"}
        if prefix == "ENG":
            expected.add("DM1001")
        assert first[0].code in expected


def test_double_major_keeps_both_departments_in_the_candidate_set():
    double_major = [c for c in _courses() if c.code.startswith(("NAT", "ENG"))]
    ranked = rank_courses(double_major, ("natural_science", "engineering"))
    assert {c.code for c in ranked} == {"NAT1001", "ENG1001"}
    assert {c.topics[0] for c in ranked} == {"natural_science", "engineering"}
