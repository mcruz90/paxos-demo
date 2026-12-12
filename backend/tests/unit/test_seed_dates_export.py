"""seed_dates.json must equal the effective AnchorSeed.determination_date values.

The frontend parity test (src/data/scenarios_parity.test.ts) reads this JSON
instead of parsing seeds.py. Python builds SEEDS here, so defaults, keyword
unpacking and any other Python construct are resolved by Python itself.
"""

from __future__ import annotations

import json
from pathlib import Path

from golden_set.seeds import SEEDS

SEED_DATES_PATH = Path(__file__).resolve().parents[2] / "golden_set" / "seed_dates.json"


def test_seed_dates_json_matches_seeds() -> None:
    exported = json.loads(SEED_DATES_PATH.read_text(encoding="utf-8"))
    expected = {anchor_id: seed.determination_date for anchor_id, seed in SEEDS.items()}
    assert exported == {"determination_date": expected}
