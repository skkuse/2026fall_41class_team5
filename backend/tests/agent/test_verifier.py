from app.agent.core.verifier import SourceText, Verifier, extract_facts, normalize_date


def sources():
    return [SourceText(1, "장학금 신청은 3월 4일까지이며 100,000원을 제출하세요. 문의 02-760-1234.", True)]


def test_normalizes_korean_slash_and_dot_dates():
    assert normalize_date("3월 4일") == normalize_date("03/04") == normalize_date("3.4.")


def test_extracts_dates_times_amounts_numbers_contact_facts():
    facts = extract_facts("3월 4일 09:30에 100,000원, 12학점을 내고 02-760-1234로 연락하세요.")
    assert {"date", "time", "amount", "number_unit", "phone"} <= {f.kind for f in facts}


def test_accepts_cited_sentence_when_facts_are_in_source():
    result = Verifier(sources()).verify([{"text": "신청은 3월 4일까지예요 [1].", "citations": [1]}])
    assert result.ok


def test_rejects_fact_sentence_without_citation():
    result = Verifier(sources()).verify([{"text": "신청은 3월 4일까지예요.", "citations": []}])
    assert not result.ok
    assert "citation" in result.errors[0].code


def test_rejects_fact_not_present_in_cited_source():
    result = Verifier(sources()).verify([{"text": "신청은 5월 9일까지예요 [1].", "citations": [1]}])
    assert not result.ok


def test_rejects_unread_cited_source():
    result = Verifier([SourceText(1, "신청은 3월 4일까지예요.", False)]).verify(
        [{"text": "신청은 3월 4일까지예요 [1].", "citations": [1]}]
    )
    assert not result.ok


def test_renumbers_citations_by_first_use():
    result = Verifier([SourceText(7, "A 내용."), SourceText(9, "B 내용.")]).verify(
        [{"text": "B 내용 [9].", "citations": [9]}, {"text": "A 내용 [7].", "citations": [7]}]
    )
    assert result.ok
    assert result.lines[0].text.endswith("[1].")
    assert result.lines[1].text.endswith("[2].")


def test_accepts_non_fact_sentence_without_citation():
    assert Verifier(sources()).verify([{"text": "안내해 드릴게요.", "citations": []}]).ok


def test_detects_email_and_amount_facts():
    kinds = {f.kind for f in extract_facts("문의 a@skku.edu, 납부 20만원")}
    assert {"email", "amount"} <= kinds


def test_rejects_unknown_citation_number():
    result = Verifier(sources()).verify([{"text": "안내 [2].", "citations": [2]}])
    assert not result.ok
