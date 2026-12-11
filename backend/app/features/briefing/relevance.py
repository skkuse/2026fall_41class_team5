"""Rule-based notice relevance for Today's Pick (CON-005: code, not LLM).

* Audience/scope: who a notice is for, from the source registry (config/registry/sources.json: scope, college,
  department) and from department/college names that appear in the title. School-wide notices are always eligible.
* Topics: onboarding interest ids are matched to the notice title/body with the synonym lists in
  config/topics.yaml + config/notices/interest_keywords.yaml.
Nothing is invented: a department that is not in the registry has no known college, so the match is neutral.
"""

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

_CONFIG = Path(__file__).resolve().parents[3] / "config"
_GENERIC_DEPT = re.compile(r"([가-힣·ㆍ]{2,}학과)")
_NOT_A_NAME = ("각", "전", "해당", "소속", "모든", "본", "타", "대계열", "신입", "재학")


def _registry_path() -> Path:
    return Path(os.getenv("CP_SOURCE_REGISTRY") or _CONFIG / "registry" / "sources.json")


@dataclass(frozen=True)
class Registry:
    sources: dict[str, dict]
    dept_college: dict[str, str]
    colleges: frozenset[str]
    names: tuple[tuple[str, str, str], ...]  # (text, kind "dept"|"college", canonical), longest first


def _dept_variants(name: str) -> set[str]:
    return {name, re.sub(r"\(.*?\)", "", name).strip()} - {""}


@lru_cache(maxsize=4)
def _load(path: str) -> Registry:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8")).get("sources", [])
    except (OSError, ValueError):
        raw = []
    sources, dept_college, colleges = {}, {}, set()
    for s in raw:
        sources[s["source_id"]] = s
        college = (s.get("college") or "").strip()
        if not college or college.startswith("'"):
            continue
        colleges.add(college)
        for d in s.get("department") or []:
            for variant in _dept_variants(d):
                dept_college.setdefault(variant, college)
    names = [(c, "college", c) for c in colleges] + [(d, "dept", d) for d in dept_college]
    names.sort(key=lambda n: -len(n[0]))
    return Registry(sources, dept_college, frozenset(colleges), tuple(names))


def registry(path: str | Path | None = None) -> Registry:
    return _load(str(path or _registry_path()))


@dataclass
class Audience:
    colleges: set[str] = field(default_factory=set)
    depts: set[str] = field(default_factory=set)

    def __bool__(self) -> bool:
        return bool(self.colleges or self.depts)


def _title_mentions(title: str, reg: Registry) -> Audience:
    aud, rest = Audience(), title
    for text, kind, canon in reg.names:
        if text in rest:
            (aud.colleges if kind == "college" else aud.depts).add(canon)
            rest = rest.replace(text, " ")
    for m in _GENERIC_DEPT.finditer(rest):  # a 학과 name the registry does not know: still "someone else's"
        if not m.group(1).startswith(_NOT_A_NAME):
            aud.depts.add(m.group(1))
    return aud


def audience(title: str, source_ids: list[str], reg: Registry) -> Audience:
    """Source scope wins (a department board is for that department); otherwise the names in the title."""
    aud = Audience()
    scoped = False
    for sid in source_ids:
        s = reg.sources.get(sid)
        if not s or s.get("scope") == "학교 전체":
            return _title_mentions(title, reg) if not scoped else aud  # mirrored on a school board: school-wide
        scoped = True
        if s.get("college") and not s["college"].startswith("'"):
            if s.get("scope") == "학과" and s.get("department"):
                aud.depts.update(v for d in s["department"] for v in _dept_variants(d))
            else:
                aud.colleges.add(s["college"])
    return aud if scoped else _title_mentions(title, reg)


def user_college(department: str | None, reg: Registry) -> str | None:
    return reg.dept_college.get(department or "")


def match_level(department: str | None, aud: Audience, reg: Registry) -> str:
    """school | department | college | unknown (neutral, never excluded) | other (excluded from the briefing)."""
    if not aud:
        return "school"
    if not department:
        return "unknown"
    if department in aud.depts or any(v in aud.depts for v in _dept_variants(department)):
        return "department"
    college = user_college(department, reg)
    if college is None:
        return "unknown"
    return "college" if college in aud.colleges else "other"


# ---- topics -------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def interest_keywords() -> dict[str, tuple[str, ...]]:
    topics = yaml.safe_load((_CONFIG / "topics.yaml").read_text(encoding="utf-8")) or {}
    extra = yaml.safe_load((_CONFIG / "notices" / "interest_keywords.yaml").read_text(encoding="utf-8")) or {}
    merged: dict[str, list[str]] = {"ai_data": [*topics.get("ai", []), *topics.get("data", [])]}
    merged["software"] = list(topics.get("software", []))
    for key, words in extra.items():
        merged[key] = [*merged.get(key, []), *words]
    return {k: tuple(dict.fromkeys(w.lower() for w in v)) for k, v in merged.items()}


@lru_cache(maxsize=512)
def _pattern(word: str) -> re.Pattern:
    if word.isascii():
        return re.compile(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])")
    return re.compile(re.escape(word))


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(_pattern(w).search(text) for w in words)


def topic_tags(title: str, body: str | None) -> dict[str, str]:
    """interest id -> "title" | "body" for every topic whose synonyms occur in the notice."""
    t, b = title.lower(), (body or "").lower()
    tags: dict[str, str] = {}
    for interest, words in interest_keywords().items():
        if _has(t, words):
            tags[interest] = "title"
        elif b and _has(b, words):
            tags[interest] = "body"
    return tags
