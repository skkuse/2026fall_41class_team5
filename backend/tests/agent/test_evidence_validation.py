from datetime import date

from app.agent.core.evidence import Evidence, EvidencePolicy, EvidenceValidator, normalize_query


def evidence(title="국가장학금 신청 안내", body="국가장학금 신청기간은 12월 1일부터 16일까지입니다.", **kw):
    return Evidence(
        title=title,
        body=body,
        source=kw.get("source", "notices"),
        url=kw.get("url", "https://example.test/1"),
        date=kw.get("date", "2026-11-20"),
        deadline=kw.get("deadline"),
    )


def test_normalization_handles_spacing_particles_and_configured_synonyms():
    result = normalize_query(" 국가  장학금은 ? ")
    assert "국가장학금" in result.terms
    assert result.intent == "scholarship"


def test_exact_match_is_sufficient():
    result = EvidenceValidator().validate("국가장학금 신청", [evidence()])
    assert result.sufficient and result.matches[0].kind == "exact"


def test_partial_match_is_labelled_and_not_sufficient_when_key_terms_missing():
    result = EvidenceValidator(EvidencePolicy(min_coverage=0.75)).validate(
        "국가장학금 신청", [evidence(title="외국 정부 장학금 안내", body="외국 정부 장학금 지원 안내")]
    )
    assert result.matches[0].kind == "partial"
    assert not result.sufficient


def test_unrelated_result_is_rejected():
    result = EvidenceValidator().validate(
        "국가장학금", [evidence(title="기숙사 입사 안내", body="기숙사 신청기간 안내")]
    )
    assert result.matches[0].kind == "unrelated"
    assert not result.sufficient


def test_expired_deadline_is_not_open():
    result = EvidenceValidator(today=date(2026, 12, 20)).validate("국가장학금", [evidence(deadline="2026-12-16")])
    assert result.matches[0].open is False
    assert result.matches[0].status == "expired"


def test_missing_source_metadata_is_insufficient():
    result = EvidenceValidator().validate("국가장학금", [evidence(url="", date=None)])
    assert not result.sufficient
    assert "source_metadata" in result.reasons


def test_validator_supports_other_domains():
    cases = [
        ("학사 시스템 로그인", "학사 시스템 로그인 안내"),
        ("동아리 활동", "동아리 활동 모집"),
        ("컴퓨터공학 수업", "컴퓨터공학 수업 안내"),
        ("월요일 시간표", "월요일 시간표 안내"),
    ]
    for query, title in cases:
        assert EvidenceValidator().validate(query, [evidence(title=title, body=title)]).sufficient
