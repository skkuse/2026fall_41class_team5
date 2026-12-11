"""Real GuideService: YAML seed cards + persisted checklist (CP_DB)."""

import pytest

from app.contracts import guide as G
from app.errors import ApiError
from app.features.guide.service import Service


@pytest.fixture
def svc(tmp_path):
    return Service(db_path=str(tmp_path / "t.db"))


def test_loads_at_least_eight_cards_with_unique_ids(svc):
    cards = svc.cards("u", None).cards
    assert len(cards) >= 8
    assert len({c.cardId for c in cards}) == len(cards)


def test_categories_and_filter(svc):
    cats = svc.categories("u").categories
    assert cats == sorted(set(cats)) and "장학" in cats
    only = svc.cards("u", "장학").cards
    assert only and all(c.category == "장학" for c in only)


def test_detail_has_sources_and_change_summary_rules(svc):
    d = svc.card("u", 1)
    assert d.sourceUrls and "[1]" in d.body
    assert d.changeSummary
    assert svc.card("u", 2).changeSummary is None


def test_unknown_card_404(svc):
    with pytest.raises(ApiError) as e:
        svc.card("u", 999)
    assert e.value.status == 404


def test_checklist_is_per_user_and_toggles(svc):
    items = svc.checklist("a").items
    assert items and not any(i.done for i in items)
    r = svc.update_item(
        "a", items[0].itemId, G.ChecklistUpdateRequest(done=True, changedAt="2026-12-02T10:00:00+09:00")
    )
    assert r.applied and r.done
    assert next(i for i in svc.checklist("a").items if i.itemId == items[0].itemId).done
    assert not any(i.done for i in svc.checklist("b").items)


def test_stale_offline_change_not_applied(svc):
    iid = svc.checklist("a").items[0].itemId
    svc.update_item("a", iid, G.ChecklistUpdateRequest(done=True, changedAt="2026-12-02T10:00:00+09:00"))
    stale = svc.update_item("a", iid, G.ChecklistUpdateRequest(done=False, changedAt="2026-12-02T09:00:00+09:00"))
    assert stale.applied is False and stale.done is True


def test_checklist_survives_restart(tmp_path):
    path = str(tmp_path / "t.db")
    first = Service(db_path=path)
    iid = first.checklist("a").items[0].itemId
    first.update_item("a", iid, G.ChecklistUpdateRequest(done=True, changedAt="2026-12-02T10:00:00+09:00"))
    assert Service(db_path=path).checklist("a").items[0].done


def test_unknown_item_404(svc):
    with pytest.raises(ApiError) as e:
        svc.update_item("a", 9999, G.ChecklistUpdateRequest(done=True, changedAt="2026-12-02T10:00:00+09:00"))
    assert e.value.status == 404


def test_real_mode_via_router(client, monkeypatch, tmp_path):
    from app import services

    monkeypatch.setenv("CP_GUIDE_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "r.db"))
    services.reset_cache()
    r = client.get("/api/v1/guide/cards")
    assert r.status_code == 200 and len(r.json()["cards"]) >= 8
