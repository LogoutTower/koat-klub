"""Stat tables and player logs use only recorded games."""

from __future__ import annotations

import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pipeline.nba import nba_values
from pipeline.nhl import nhl_values
from pipeline.player_file import build_player_file, stat_value
from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate, TeamDefense

CT = ZoneInfo("America/Chicago")


def game(day: int, opponent: str, values: dict, *, home: bool = True, minutes: float = 32, game_id: str | None = None) -> LogGame:
    return LogGame(
        game_id=game_id or f"{opponent}-{day}",
        ct_date=date(2026, 11, day),
        home=home,
        opponent=opponent,
        minutes=minutes,
        values=values,
    )


def spot(logs, history=None, *, position="F", player_id="1", team="BOS", opponent="WSH") -> PlayerSpot:
    return PlayerSpot(
        sport="NBA",
        player_id=player_id,
        player="Jaylen Brown" if player_id == "1" else "Goalie",
        position=position,
        team=team,
        team_name=team,
        opponent=opponent,
        opponent_name=opponent,
        home=True,
        game_id="g1",
        start=datetime(2026, 12, 16, 23, 0, tzinfo=CT),
        headshot=None,
        logs=logs,
        history=history if history is not None else list(logs),
    )


def slate_with(spots, goalies=None, sport="NBA") -> SportSlate:
    board = SportSlate(sport=sport, slate_date=date(2026, 12, 16))
    board.games.append(
        GameInfo(
            id="g1",
            sport=sport,
            away="WSH",
            home="BOS",
            away_name="Washington",
            home_name="Boston",
            start=datetime(2026, 12, 16, 23, 0, tzinfo=CT),
            status="scheduled",
        )
    )
    board.defense["BOS"] = TeamDefense("BOS", "Boston", 118, 108, 226, games_played=30, rank_against=4)
    board.defense["WSH"] = TeamDefense("WSH", "Washington", 110, 120, 230, games_played=30, rank_against=22)
    board.defense["WSH"].shots_against_per_game = 29.5
    board.defense["WSH"].shots_rank = 18
    board.defense["BOS"].shots_for_per_game = 31.2
    board.spots.extend(spots)
    board.goalies.extend(goalies or [])
    return board


class PlayerFileTest(unittest.TestCase):
    def test_box_cells_keep_missing_steals_and_blocks_blank(self):
        full = nba_values({"PTS": "20", "REB": "5", "AST": "4", "3PT": "2-6", "STL": "1", "BLK": "0"})
        self.assertEqual(full["steals"], 1)
        self.assertEqual(full["blocks"], 0)
        self.assertEqual(full["threes"], 2)
        partial = nba_values({"PTS": "20", "REB": "5", "AST": "4", "3PT": "1-3"})
        self.assertNotIn("steals", partial)
        self.assertNotIn("blocks", partial)

    def test_goalie_saves_are_shots_minus_goals_and_a_bad_row_is_dropped(self):
        saved = nhl_values({"goals": 0, "assists": 0, "shotsAgainst": 30, "goalsAgainst": 3})
        self.assertEqual(saved["saves"], 27)
        self.assertEqual(saved["points"], 0)
        self.assertNotIn("sog", saved)
        broken = nhl_values({"shotsAgainst": 2, "goalsAgainst": 4, "shots": 1})
        self.assertNotIn("saves", broken)
        self.assertEqual(broken["sog"], 1)

    def test_pra_is_the_sum_and_is_blank_when_a_piece_is_missing(self):
        self.assertEqual(stat_value({"points": 10, "rebounds": 5, "assists": 4}, "pra"), 19)
        self.assertIsNone(stat_value({"points": 10, "assists": 4}, "pra"))
        self.assertIsNone(stat_value({"points": 10}, "steals"))

    def test_table_uses_the_posted_line_and_leaves_unknown_defense_blank(self):
        logs = []
        for day, points in enumerate([10, 20, 30, 18, 22, 28, 16, 24, 19, 21, 26, 15], start=1):
            logs.append(game(day, "NYK" if day % 2 else "WSH", {"points": points, "rebounds": 5, "assists": 4}, home=day % 2 == 0))
        prior = game(1, "WSH", {"points": 40, "rebounds": 5, "assists": 4}, game_id="prior-wsh")
        prior.ct_date = date(2025, 12, 1)
        player = spot(logs, history=[prior, *logs])
        catalog = [
            {"sport": "NBA", "playerId": "1", "slateDate": "2026-12-16", "stat": "points", "line": 19.5, "direction": "OVER", "tier": "read", "edgeScore": 10, "onBoard": False},
            {"sport": "NBA", "playerId": "1", "slateDate": "2026-12-16", "stat": "points", "line": 22.5, "direction": "OVER", "tier": "main", "edgeScore": 40, "onBoard": True},
        ]
        payload = build_player_file(date(2026, 12, 16), [slate_with([player])], catalog)
        record = payload["players"]["NBA:1"]
        self.assertEqual(record["lines"]["points"], 22.5)
        self.assertEqual(len(record["recent"]), 10)
        self.assertTrue(any(row["prior"] and row["opponent"] == "WSH" for row in record["h2h"]))
        self.assertNotIn("prior-wsh", {row["date"] for row in record["recent"]})
        summary = record["summary"]["points"]
        self.assertEqual(summary["l10N"], 10)
        self.assertEqual(summary["l10Hits"], sum(1 for item in logs[-10:] if item.values["points"] > 22.5))
        self.assertEqual(summary["h2hN"], 7)
        self.assertTrue(any(row["values"]["points"] == 40 and row["prior"] for row in record["h2h"]))
        self.assertFalse(any(row["prior"] for row in record["recent"]))
        points = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "points")
        self.assertEqual(points["players"][0]["l10Hits"], summary["l10Hits"])
        guard = spot(logs, position="G", player_id="4")
        guard.player = "Andrew Nembhard"
        guarded = build_player_file(date(2026, 12, 16), [slate_with([guard])], [])
        guard_points = next(cat for cat in guarded["games"]["g1"]["categories"] if cat["id"] == "points")
        self.assertEqual([row["player"] for row in guard_points["players"]], ["Andrew Nembhard"])
        self.assertEqual(points["context"]["sides"][0]["opponent"], "BOS")
        self.assertEqual(points["context"]["sides"][0]["value"], 108.0)
        self.assertEqual(points["context"]["sides"][0]["rank"], 4)
        self.assertEqual(points["context"]["sides"][1]["value"], 120.0)
        rebounds = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "rebounds")
        self.assertIsNone(rebounds["context"]["sides"][0]["value"])
        self.assertIn("not in this feed", rebounds["context"]["note"])
        steals = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "steals")
        self.assertEqual(steals["players"], [])
        pra = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "pra")
        self.assertEqual(pra["players"][0]["season"], round(sum(item.values["points"] + 9 for item in logs) / len(logs), 2))
        self.assertIsNone(pra["players"][0]["line"])
        self.assertIsNone(pra["players"][0]["l10Hits"])

    def test_zero_and_token_minutes_stay_out_of_the_chart_and_splits(self):
        played = [
            game(day, "NYK", {"points": 10, "rebounds": 6, "assists": 2}, minutes=20, game_id=f"nyk-{day}")
            for day in range(1, 11)
        ]
        dnp = game(20, "DET", {"points": 0, "rebounds": 0, "assists": 0}, minutes=0, game_id="dnp")
        cameo = game(21, "DET", {"points": 0, "rebounds": 0, "assists": 0, "threes": 0, "steals": 0, "blocks": 0}, minutes=2, game_id="cameo")
        player = spot(played + [dnp, cameo], history=played + [dnp, cameo], opponent="DET")
        payload = build_player_file(date(2026, 12, 16), [slate_with([player])], [])
        record = payload["players"]["NBA:1"]
        self.assertTrue(all(row["minutes"] >= 3 for row in record["recent"]))
        self.assertFalse(any(row["minutes"] < 3 for row in record["recent"]))
        self.assertEqual(record["h2h"], [])
        self.assertIsNone(record["summary"]["rebounds"]["h2h"])
        self.assertIsNone(record["summary"]["rebounds"]["h2hN"])
        self.assertEqual(record["summary"]["rebounds"]["l5"], 6)
        self.assertEqual(record["summary"]["rebounds"]["season"], 6)
        table = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "rebounds")
        self.assertEqual(table["players"][0]["l5"], 6)
        self.assertEqual(table["players"][0]["minutes"], 20)
        nhl_logs = [game(day, "VGK", {"goals": 0, "assists": 0, "points": 0, "sog": 2}, minutes=12, game_id=f"nhl-{day}") for day in range(1, 6)]
        scratch = game(8, "VGK", {"goals": 0, "assists": 0, "points": 0, "sog": 0}, minutes=0, game_id="scratch")
        skater = spot(nhl_logs + [scratch], history=nhl_logs + [scratch], position="C", player_id="8", opponent="VGK")
        skater.sport = "NHL"
        skater.player = "Skater"
        nhl = build_player_file(date(2026, 12, 16), [slate_with([skater], sport="NHL")], [])
        row = nhl["players"]["NHL:8"]
        self.assertEqual(len(row["recent"]), 5)
        self.assertEqual(row["h2h"] and len(row["h2h"]), 5)
        self.assertTrue(all(item["minutes"] > 0 for item in row["h2h"]))

    def test_a_failed_sport_keeps_the_previous_player_file(self):
        previous = {
            "slateDate": "2026-12-16",
            "games": {"old": {"sport": "NHL", "categories": []}},
            "players": {"NHL:9": {"sport": "NHL", "player": "Kept"}},
        }
        payload = build_player_file(date(2026, 12, 16), [], [], previous, failed_sports=["NHL"])
        self.assertEqual(payload["players"]["NHL:9"]["player"], "Kept")
        self.assertIn("old", payload["games"])

    def test_goalies_stay_on_saves_and_off_the_skater_table(self):
        skater_logs = [game(day, "WSH", {"points": 1, "goals": 1, "assists": 0, "sog": 3}) for day in range(1, 9)]
        goalie_logs = [
            LogGame(f"g{day}", date(2026, 11, day), True, "WSH", 60, {"saves": 25 + day, "goals": 0, "assists": 0, "points": 0})
            for day in range(1, 6)
        ]
        skater = spot(skater_logs, position="C", player_id="2")
        skater.sport = "NHL"
        goalie = spot(goalie_logs, position="G", player_id="3")
        goalie.sport = "NHL"
        goalie.player = "Spencer Knight"
        board = slate_with([skater], [goalie], sport="NHL")
        payload = build_player_file(date(2026, 12, 16), [board], [])
        saves = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "saves")
        self.assertEqual([row["player"] for row in saves["players"]], ["Spencer Knight"])
        self.assertEqual(saves["players"][0]["season"], 28.0)
        self.assertEqual(saves["context"]["sides"][0]["label"], "shots per game")
        self.assertEqual(saves["context"]["sides"][0]["value"], 31.2)
        points = next(cat for cat in payload["games"]["g1"]["categories"] if cat["id"] == "points")
        self.assertEqual([row["playerId"] for row in points["players"]], ["2"])
        self.assertIsNone(points["context"]["sides"][0]["value"])


if __name__ == "__main__":
    unittest.main()
