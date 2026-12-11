from app.features.timetable.beta import BetaTimetableService


def test_search_returns_whole_synthetic_catalog_and_truthful_fields(monkeypatch):
    monkeypatch.setenv("CP_CATALOG_DB", "/missing/catalog.db")
    service = BetaTimetableService()
    result = service.search("", 1, 20)
    assert result["source"] == "synthetic"
    assert result["total"] >= 5
    assert {"professor", "credits", "section", "times", "room", "review"} <= result["items"][0].keys()


def test_draft_rejects_conflicts_and_persists_per_user(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "beta.db"))
    service = BetaTimetableService()
    first = service.search("", 1, 1)["items"][0]
    second = next(item for item in service.search("", 1, 20)["items"] if item["id"] != first["id"])
    service.add("u1", first["id"])
    if first["times"] and second["times"]:
        second["times"] = first["times"]
        service._items = service._items | {second["id"]: second}
        assert service.add("u1", second["id"])["error"] == "TIME_CONFLICT"
    assert service.draft("u1")["items"][0]["id"] == first["id"]
    assert service.draft("u2")["items"] == []
