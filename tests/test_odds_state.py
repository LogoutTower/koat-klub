"""odds_state.json must save even when an offer carries a datetime."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import odds  # noqa: E402
from pipeline.odds import _offers_from_event, _read_state, _write_state  # noqa: E402


def sample_event() -> dict:
    return {
        "home_team": "Detroit Red Wings",
        "away_team": "Washington Capitals",
        "bookmakers": [
            {
                "key": "fanduel",
                "markets": [
                    {
                        "key": "player_points",
                        "outcomes": [
                            {"name": "Over", "description": "Cole Hutson", "point": 0.5, "price": -150},
                            {"name": "Under", "description": "Cole Hutson", "point": 0.5, "price": 120},
                        ],
                    }
                ],
            }
        ],
    }


class OddsStateDatetimeTest(unittest.TestCase):
    def test_state_with_datetime_offer_saves_and_reloads_pulled(self) -> None:
        start = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
        offer = {
            "sport": "NHL",
            "stat": "points",
            "player": "Cole Hutson",
            "start": start,
            "day": date(2026, 12, 17),
        }
        state = {
            "month": "2026-12",
            "used": 6,
            "remaining": 494,
            "day": "2026-12-17",
            "slateDate": "2026-12-17",
            "pulled": True,
            "creditsToday": 6,
            "offers": [offer],
            "queried": ["pick-1"],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "odds_state.json"
            _write_state(path, state)  # must not raise
            saved = json.loads(path.read_text())
            loaded = _read_state(path)
        self.assertIs(loaded["pulled"], True)
        self.assertEqual(loaded["creditsToday"], 6)
        self.assertEqual(loaded["remaining"], 494)
        self.assertEqual(saved["offers"][0]["start"], "2026-12-18T00:00:00Z")
        self.assertEqual(saved["offers"][0]["day"], "2026-12-17")

    def test_offers_store_start_as_iso_string(self) -> None:
        start = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
        rows = _offers_from_event(sample_event(), "NHL", odds.iso_z(start))
        self.assertTrue(rows)
        self.assertEqual(rows[0]["start"], "2026-12-18T00:00:00Z")
        json.dumps(rows)  # must not raise

    def test_naive_datetime_is_treated_as_utc(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "odds_state.json"
            _write_state(path, {"pulled": True, "offers": [{"start": datetime(2026, 12, 18, 1, 30)}]})  
            self.assertEqual(json.loads(path.read_text())["offers"][0]["start"], "2026-12-18T01:30:00Z")


if __name__ == "__main__":
    unittest.main()
