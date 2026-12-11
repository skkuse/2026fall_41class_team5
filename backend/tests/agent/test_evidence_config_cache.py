"""NFR-PER-07: evidence.yaml is parsed once per file change, not once per term or notice."""

import os

from app.agent.core import evidence


def test_config_is_parsed_once_until_the_file_changes(tmp_path, monkeypatch):
    path = tmp_path / "evidence.yaml"
    path.write_text("generic_terms: [신청]\n", encoding="utf-8")
    monkeypatch.setattr(evidence, "_CONFIG", path)
    monkeypatch.setattr(evidence, "_CACHE", {"key": None, "value": {}})
    calls = []
    real = evidence.yaml.safe_load
    monkeypatch.setattr(evidence.yaml, "safe_load", lambda text: calls.append(1) or real(text))

    for _ in range(50):
        assert evidence._load_config()["generic_terms"] == ["신청"]
    assert len(calls) == 1

    path.write_text("generic_terms: [신청, 기간]\n", encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert evidence._load_config()["generic_terms"] == ["신청", "기간"]
    assert len(calls) == 2


def test_missing_or_broken_config_degrades_to_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "_CACHE", {"key": None, "value": {}})
    monkeypatch.setattr(evidence, "_CONFIG", tmp_path / "absent.yaml")
    assert evidence._load_config() == {}
    broken = tmp_path / "broken.yaml"
    broken.write_text("generic_terms: [\n", encoding="utf-8")
    monkeypatch.setattr(evidence, "_CONFIG", broken)
    assert evidence._load_config() == {}
