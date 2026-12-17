"""Searchable catalog covers every qualified player. The board caps stay put."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pipeline.board import LIMITS, build_catalog, build_picks
from pipeline.odds import collect_wants
from pipeline.types import LogGame, PlayerSpot, SportSlate

CT = ZoneInfo("America/Chicago")


def _logs(count: int, values: dict, *, minutes: float = 32) -> list[LogGame]:
    start = date(2026, 11, 1)
    return [
        LogGame(str(index), start + timedelta(days=index * 2), index % 2 == 0, "NYK", minutes, dict(values))
        for index in range(count)
    ]


def _spot(player_id: str, logs: list[LogGame], *, sport: str = "NBA", position: str = "G", out: bool = False) -> PlayerSpot:
    return PlayerSpot(
        sport=sport,
        player_id=player_id,
        player=f"Player {player_id}",
        position=position,
        team="BOS",
        team_name="Boston Celtics",
        opponent="NYK",
        opponent_name="New York Knicks",
        home=True,
        game_id="g1",
        start=datetime(2026, 12, 17, 19, tzinfo=CT),
        headshot=None,
        logs=logs,
        history=list(logs),
        out=out,
    )


class CatalogTests(unittest.TestCase):
    def test_catalog_keeps_flat_props_and_the_board_stays_capped(self):
        box = {"points": 18, "rebounds": 6, "assists": 4, "threes": 2, "steals": 1, "blocks": 0.4, "double_double": 0}
        stars = [
            _spot(
                str(index),
                _logs(8, {"points": 16, "rebounds": 5, "assists": 3, "threes": 1, "steals": 0.5, "blocks": 0.2, "double_double": 0})
                + _logs(4, {"points": 32, "rebounds": 10, "assists": 7, "threes": 4, "steals": 1.5, "blocks": 1, "double_double": 1}),
            )
            for index in range(15)
        ]
        # The second batch of logs restarts game ids. Give stars unique dates by rebuilding.
        for index, spot in enumerate(stars):
            spot.player_id = str(index)
            spot.player = f"Star {index}"
            spot.logs = _logs(
                12,
                {"points": 16 + index, "rebounds": 5, "assists": 3, "threes": 1, "steals": 0.8, "blocks": 0.4, "double_double": 0},
            )
            spot.logs[-4:] = [
                LogGame(game.game_id, game.ct_date, game.home, game.opponent, game.minutes, {**game.values, "points": 34, "rebounds": 11, "assists": 8, "threes": 5, "double_double": 1})
                for game in spot.logs[-4:]
            ]
            spot.history = list(spot.logs)
        flat = _spot("flat", _logs(12, box), position="F")
        short = _spot("short", _logs(5, box))
        absent = _spot("out", _logs(12, box), out=True)
        slate = SportSlate(sport="NBA", slate_date=date(2026, 12, 17), spots=stars + [flat, short, absent])
        board = build_picks(slate)
        catalog = build_catalog(slate)
        self.assertLessEqual(len(board), LIMITS["NBA"]["main"] + LIMITS["NBA"]["longshot"])
        self.assertGreater(len(catalog), len(board))
        self.assertTrue(any(row["playerId"] == "0" and row["stat"] == "points" for row in catalog))
        flat_rows = [row for row in catalog if row["playerId"] == "flat"]
        stats = {row["stat"] for row in flat_rows}
        self.assertTrue({"points", "rebounds", "assists", "threes", "pra", "pr", "pa", "ra", "steals", "blocks", "double_double"} <= stats)
        points = next(row for row in flat_rows if row["stat"] == "points")
        self.assertIn(points["direction"], {"OVER", "UNDER"})
        self.assertGreater(points["prob"], 0)
        self.assertGreater(points["std"], 0)
        self.assertEqual(points["projectionKind"], "mean")
        self.assertIn("Model Odds", points["lineLabel"])
        self.assertGreater(points["l5Hits"], 0)
        self.assertEqual(points["l5Games"], 5)
        self.assertIn("/", points["l10"])
        self.assertIn("h2hGames", points)
        self.assertTrue(all(row["playerId"] != "short" for row in catalog))
        self.assertTrue(all(row["playerId"] != "out" for row in catalog))
        pra = next(row for row in flat_rows if row["stat"] == "pra")
        self.assertGreater(pra["projection"], points["projection"])

    def test_goalie_saves_and_low_td_rates_stay_searchable(self):
        saves = {"saves": 27, "goals": 0, "assists": 0, "points": 0, "sog": 0}
        goalie = _spot("g1", _logs(10, saves, minutes=60), sport="NHL", position="G")
        skater_logs = _logs(10, {"points": 0.4, "goals": 0.2, "assists": 0.2, "sog": 2.4})
        skater = _spot("s1", skater_logs, sport="NHL", position="C")
        nhl = SportSlate(sport="NHL", slate_date=date(2026, 12, 17), spots=[skater], goalies=[goalie])
        nhl_rows = build_catalog(nhl)
        goalie_stats = {row["stat"] for row in nhl_rows if row["playerId"] == "g1"}
        self.assertEqual(goalie_stats, {"saves"})
        skater_stats = {row["stat"] for row in nhl_rows if row["playerId"] == "s1"}
        self.assertTrue({"points", "goals", "assists", "sog"} <= skater_stats)
        receiving = {"rec_yds": 40, "receptions": 4, "targets": 6, "td_total": 0, "rush_yds": 2, "rec_tds": 0, "rush_tds": 0}
        games = _logs(8, receiving, minutes=1)
        games[-1] = LogGame(games[-1].game_id, games[-1].ct_date, games[-1].home, games[-1].opponent, 1, {**receiving, "td_total": 1, "rec_tds": 1})
        receiver = _spot("w1", games, sport="NFL", position="WR")
        nfl = SportSlate(sport="NFL", slate_date=date(2026, 12, 17), spots=[receiver])
        catalog = build_catalog(nfl)
        board = build_picks(nfl)
        self.assertTrue(any(row["stat"] == "anytime_td" for row in catalog))
        self.assertTrue(any(row["stat"] == "two_td" for row in catalog))
        self.assertTrue(any(row["stat"] == "rec_yds" and row["std"] for row in catalog))
        self.assertFalse(any(row["stat"] == "anytime_td" for row in board))
        self.assertFalse(any(row["stat"] == "pass_yds" for row in catalog))

    def test_a_catalog_only_prop_does_not_ask_for_a_book_line(self):
        row = {
            "id": "2026-12-17|NBA|1|steals|OVER|0.5|read",
            "sport": "NBA",
            "stat": "steals",
            "player": "Player 1",
            "teamName": "Boston Celtics",
            "opponentName": "New York Knicks",
        }
        self.assertEqual(collect_wants([row], None, [], "2026-12-17"), [])


if __name__ == "__main__":
    unittest.main()
