"""FakeAdminService (DG-2 MOCK). Seeded from backend/config/admin/*.yaml, in memory, nothing is crawled or indexed."""

import re
from copy import deepcopy
from pathlib import Path

import yaml

from app.contracts import admin as M
from app.contracts.common import FieldError
from app.errors import ApiError

from . import state

CONFIG = Path(__file__).resolve().parents[2] / "config" / "admin"
COURSE_CODE = re.compile(r"^[A-Z]{3,4}\d{3,4}$")


def _seed(name: str) -> list[dict]:
    return yaml.safe_load((CONFIG / name).read_text(encoding="utf-8")) or []


def _not_found(what: str) -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what}을(를) 찾을 수 없어요.")


class FakeAdminService:
    def __init__(self) -> None:
        self._targets = {t["targetId"]: t for t in _seed("crawl_targets.yaml")}
        self._cases = {c["caseId"]: c | {"status": "pending"} for c in _seed("review_cases.yaml")}
        self._activities = {
            a["activityId"]: {"updatedAt": "2026-11-20T09:00:00+09:00"} | a for a in _seed("activities.yaml")
        }
        self._rules = {(r["department"], r["admissionYear"]): r for r in _seed("graduation_rules.yaml")}
        self._seq = {"target": 100, "run": 1200, "activity": 100, "rule": 100}

    def _next(self, kind: str) -> int:
        self._seq[kind] += 1
        return self._seq[kind]

    # --- crawl targets -------------------------------------------------
    def crawl_targets(self, admin_id):
        return M.CrawlTargetList(targets=[M.CrawlTarget.model_validate(t) for t in self._targets.values()])

    def add_crawl_target(self, admin_id, req):
        tid = self._next("target")
        self._targets[tid] = req.model_dump() | {
            "targetId": tid,
            "active": True,
            "lastRunAt": None,
            "lastStatus": None,
            "lastError": None,
        }
        return M.CrawlTargetCreated(targetId=tid)

    def delete_crawl_target(self, admin_id, target_id):
        if self._targets.pop(target_id, None) is None:
            raise _not_found("수집 대상")

    def run_crawl(self, admin_id, req):
        target = self._targets.get(req.targetId)
        if target is None:
            raise _not_found("수집 대상")
        target.update(lastRunAt=state.now_iso(), lastStatus="success", lastError=None)  # MOCK: nothing was fetched
        return M.CrawlRunResponse(runId=self._next("run"))

    # --- review cases --------------------------------------------------
    def review_cases(self, admin_id, status):
        rows = [c for c in self._cases.values() if status in (None, "", c["status"])]
        return M.ReviewCaseList(cases=[M.ReviewCase.model_validate(c) for c in rows])

    def save_review(self, admin_id, case_id, req):
        case = self._cases.get(case_id)
        if case is None:
            raise _not_found("검토 사례")
        # MOCK reachability check: no network call; http:// and *.invalid hosts count as unreachable.
        bad = [
            FieldError(field=f"addedSources.{i}", message="접근할 수 없는 주소예요.")
            for i, url in enumerate(req.addedSources)
            if not re.match(r"^https://[^/\s]+", url) or re.match(r"^https://[^/\s]*\.invalid(/|$)", url)
        ]
        if bad:
            raise ApiError(422, "SOURCE_UNREACHABLE", "추가한 URL에 접근할 수 없어요.", fields=bad)
        reviewed = state.now_iso()
        case.update(status="done", result=req.result, note=req.note)
        reindex = self._next("run") if req.result == "add_knowledge" and req.addedSources else None
        return M.ReviewResultResponse(caseId=case_id, reviewedAt=reviewed, reindexRunId=reindex)

    # --- activities ----------------------------------------------------
    def activities(self, admin_id):
        return M.AdminActivityList(activities=[M.AdminActivity.model_validate(a) for a in self._activities.values()])

    def create_activity(self, admin_id, req):
        aid = self._next("activity")
        self._activities[aid] = req.model_dump() | {"activityId": aid, "updatedAt": state.now_iso()}
        return M.AdminActivityCreated(activityId=aid)

    def update_activity(self, admin_id, activity_id, req):
        row = self._activities.get(activity_id)
        if row is None:
            raise _not_found("활동")
        merged = row | req.model_dump(exclude_unset=True)
        try:
            M.AdminActivityCreate.model_validate(
                {k: v for k, v in merged.items() if k not in ("activityId", "updatedAt")}
            )
        except ValueError as exc:
            raise ApiError(
                400,
                "VALIDATION_ERROR",
                "입력값을 확인해 주세요.",
                fields=[FieldError(field="division", message=str(exc))],
            ) from exc
        merged["updatedAt"] = state.now_iso()
        self._activities[activity_id] = merged
        return M.AdminActivityUpdated(activityId=activity_id, updatedAt=merged["updatedAt"])

    def delete_activity(self, admin_id, activity_id):
        if self._activities.pop(activity_id, None) is None:
            raise _not_found("활동")

    # --- graduation rules ----------------------------------------------
    def graduation_rule(self, admin_id, department, admission_year):
        rule = self._rules.get((department, admission_year))
        if rule is None:
            raise _not_found("졸업요건 규칙")
        return M.GraduationRule.model_validate(deepcopy(rule))

    def save_graduation_rule(self, admin_id, req):
        errors = self._rule_errors(req)
        if errors:
            raise ApiError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields=errors)
        key, now = (req.department, req.admissionYear), state.now_iso()
        existing = self._rules.get(key)
        rule_id = existing["ruleId"] if existing else self._next("rule")
        self._rules[key] = req.model_dump() | {"ruleId": rule_id, "updatedAt": now}
        return M.GraduationRuleSaved(ruleId=rule_id, updatedAt=now), existing is None

    @staticmethod
    def _rule_errors(req: M.GraduationRuleSave) -> list[FieldError]:
        errs: list[FieldError] = []
        if req.totalCredits < 0:
            errs.append(FieldError(field="totalCredits", message="학점은 0 이상의 숫자여야 해요."))
        for name, credits in req.categoryCredits.items():
            if credits < 0:
                errs.append(FieldError(field=f"categoryCredits.{name}", message="학점은 0 이상의 숫자여야 해요."))
        # MOCK: shape check only. The real course DB is not consulted.
        for i, code in enumerate(req.requiredCourses):
            if not COURSE_CODE.match(code):
                errs.append(FieldError(field=f"requiredCourses.{i}", message="과목 코드 형식이 올바르지 않아요."))
        for term, codes in req.recommendedCourses.items():
            for i, code in enumerate(codes):
                if not COURSE_CODE.match(code):
                    errs.append(
                        FieldError(field=f"recommendedCourses.{term}.{i}", message="과목 코드 형식이 올바르지 않아요.")
                    )
        if not re.match(r"^https?://\S+$", req.sourceUrl):
            errs.append(FieldError(field="sourceUrl", message="http(s) 주소여야 해요."))
        return errs
