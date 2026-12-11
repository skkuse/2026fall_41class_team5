"""Map review pages to the course catalog through a pluggable, read-only catalog source.

Match order: lecture_id -> code+professor -> normalized name+professor. Every result records the method
and a confidence; ambiguous candidates are never auto-resolved.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .reviews_lib import norm_key

CONF = {"lecture_id": 1.0, "code+professor": 0.9, "course_code+professor": 0.8, "name+professor": 0.6}


class CatalogSource(Protocol):
    """Anything that yields subject rows with: lecture_id, code, professor, name (course_code optional)."""

    def subjects(self) -> Iterable[dict]: ...


class SubjectsCsvCatalog:
    """Reads everytime_db/subjects.csv (UTF-8 with BOM). Read-only."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def subjects(self) -> Iterable[dict]:
        with open(self.path, encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)


@dataclass
class MatchResult:
    status: str  # mapped | ambiguous | unmapped
    method: str | None = None
    confidence: float = 0.0
    lecture_id: str | None = None
    candidates: list[str] = field(default_factory=list)  # catalog lecture_ids
    note: str | None = None


def course_code_of(code: str) -> str:
    return code.split("-")[0] if code else ""


class CatalogIndex:
    def __init__(self, source: CatalogSource):
        self.by_lecture: dict[str, dict] = {}
        self.by_code_prof: dict[tuple[str, str], set[str]] = {}
        self.by_ccode_prof: dict[tuple[str, str], set[str]] = {}
        self.by_name_prof: dict[tuple[str, str], set[str]] = {}
        self.n_rows = 0
        self.no_lecture_id = 0
        for r in source.subjects():
            self.n_rows += 1
            lid = (r.get("lecture_id") or "").strip()
            if not lid:
                self.no_lecture_id += 1
                continue
            prof = norm_key(r.get("professor"))
            code = (r.get("code") or "").strip()
            ccode = (r.get("course_code") or course_code_of(code)).strip()
            self.by_lecture.setdefault(lid, r)
            self.by_code_prof.setdefault((code, prof), set()).add(lid)
            self.by_ccode_prof.setdefault((ccode, prof), set()).add(lid)
            self.by_name_prof.setdefault((norm_key(r.get("name")), prof), set()).add(lid)

    @property
    def unique_lectures(self) -> int:
        return len(self.by_lecture)

    def match(
        self, lecture_id: str | None, codes: list[str] | None, professor: str | None, name: str | None
    ) -> MatchResult:
        prof = norm_key(professor)
        if lecture_id and lecture_id in self.by_lecture:
            row = self.by_lecture[lecture_id]
            res = MatchResult("mapped", "lecture_id", CONF["lecture_id"], lecture_id, [lecture_id])
            if prof and norm_key(row.get("professor")) != prof:
                res.confidence, res.note = 0.5, "lecture_id matched but professor differs from file name"
            return res
        tiers = []
        if codes and prof:
            tiers.append(("code+professor", {x for c in codes for x in self.by_code_prof.get((c, prof), ())}))
            cc = {course_code_of(c) for c in codes}
            tiers.append(("course_code+professor", {x for c in cc for x in self.by_ccode_prof.get((c, prof), ())}))
        if name and prof:
            tiers.append(("name+professor", set(self.by_name_prof.get((norm_key(name), prof), ()))))
        for method, cands in tiers:
            if len(cands) == 1:
                (lid,) = cands
                return MatchResult("mapped", method, CONF[method], lid, [lid])
            if len(cands) > 1:
                return MatchResult("ambiguous", method, 0.0, None, sorted(cands), "multiple catalog lectures")
        why = "no professor in file name" if not prof and not lecture_id else None
        return MatchResult("unmapped", None, 0.0, None, [], why)
