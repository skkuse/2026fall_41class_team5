import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_registry_has_unique_cross_campus_ids_and_valid_normalized_anchors() -> None:
    registry = json.loads((ROOT / "../data/campus/registry.json").resolve().read_text())
    entries = registry["buildings"]
    assert {entry["campus_id"] for entry in entries} == {"natural", "humanities"}
    assert len({entry["building_id"] for entry in entries}) == len(entries)
    for entry in entries:
        assert isinstance(entry["official_number"], str)
        assert entry["verification_status"] in {"VERIFIED", "ESTIMATED", "UNVERIFIED"}
        for anchor_name in ("map_anchor", "plan_anchor"):
            anchor = entry[anchor_name]
            if anchor is None:  # not readable on the plan
                assert anchor_name == "plan_anchor"
                continue
            assert set(anchor) >= {"x", "y", "anchor_source", "verification_status"}
            assert 0 <= anchor["x"] <= 1
            assert 0 <= anchor["y"] <= 1


def test_registry_keeps_leading_zeros_and_matches_builder() -> None:
    registry = json.loads((ROOT / "../data/campus/registry.json").resolve().read_text())
    names = {e["building_id"]: e["official_name"] for e in registry["buildings"]}
    assert names["hssc-1"] == "600주년기념관"
    assert names["hssc-01"] == "금잔디광장"
    assert names["nsc-01"] == "킹고광장"
    assert names["nsc-02"] == "글로벌광장"
    assert {names[f"nsc-{n}"] for n in ("21", "22", "23")} == {"제1공학관"}
    assert {names[f"nsc-{n}"] for n in ("25", "26", "27")} == {"제2공학관"}
