"""Contract requests handled by P1 (docs/worklogs/p2|p4/contract-request.md). Additive only."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contracts.briefing import BriefingCard
from app.contracts.profile import LearnedInterest, LearnedInterestList

OPENAPI = Path(__file__).resolve().parents[3] / "contracts" / "openapi.json"
BASE = {"briefingId": 1, "title": "t", "summary": "s", "reason": "r", "isPinned": False, "deadlineCertain": False}


def test_briefing_card_old_payload_still_valid_and_new_fields_default_to_null():
    card = BriefingCard(**BASE)
    assert card.source is None and card.postedAt is None
    assert card.collectedAt is None and card.updatedAt is None


def test_briefing_card_carries_source_label_and_dates():
    card = BriefingCard(
        **BASE, source="real:skku-scholarship", postedAt="2026-11-20", collectedAt="2026-12-01", updatedAt="2026-12-02"
    )
    assert card.model_dump()["source"] == "real:skku-scholarship"


@pytest.mark.parametrize("bad", ["official", "real:", "Real:x"])
def test_briefing_card_rejects_unknown_source_labels(bad):
    with pytest.raises(ValidationError):
        BriefingCard(**BASE, source=bad)


def test_learned_interest_strength_is_bounded():
    LearnedInterestList(interests=[LearnedInterest(topic="ai_data", strength=0.4, since="2026-12-01")])
    with pytest.raises(ValidationError):
        LearnedInterest(topic="ai_data", strength=1.5, since="2026-12-01")


def test_openapi_exports_the_new_briefing_fields():
    schema = json.loads(OPENAPI.read_text(encoding="utf-8"))["components"]["schemas"]["BriefingCard"]["properties"]
    assert {"source", "postedAt", "collectedAt", "updatedAt"} <= schema.keys()
