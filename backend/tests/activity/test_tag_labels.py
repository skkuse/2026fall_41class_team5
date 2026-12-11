"""Every interest code in the committed activity data has a Korean label (no raw code like 'friends' in reasons)."""

import json
from pathlib import Path

import yaml

from app.features.activity.ranking import _tag_label

CONFIG = Path(__file__).resolve().parents[2] / "config" / "activities"


def test_every_used_tag_has_a_korean_label():
    seed = {t for r in yaml.safe_load((CONFIG / "seed.yaml").read_text(encoding="utf-8")) for t in r.get("tags") or []}
    clubs = json.loads((CONFIG / "skku-clubs-2026.json").read_text(encoding="utf-8"))["clubs"]
    used = seed | {t for c in clubs for t in c["interestTags"]}
    assert used and all(_tag_label(t) != t for t in used), [t for t in used if _tag_label(t) == t]
