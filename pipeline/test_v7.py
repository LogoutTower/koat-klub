"""DvP, streaks, the day roll, alt-line math, and storyline thresholds."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timezone

from pipeline.dvp import build_dvp, position_bucket
from pipeline.model import estimated_american, side_probability
from pipeline.roll import decide_slate
from pipeline.storylines import parse_dob, parse_espn_totals, storylines_for_spot, within_reach
from pipeline.streaks import streak_for_line
from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate, TeamDefense
from pipeline.util import CT


def log(game_id, opponent, points, *, minutes=30, rebounds=4, assists=3, threes=1, position_team="BOS"):
    return LogGame(
        game_id=game_id,
        ct_date=date(2026, 12, 1),
        home=True,
        opponent=opponent,
        minutes=minutes,
        values={"points": points, "rebounds": rebounds, "assists": assists, "threes": threes},
    )


def spot(player_id, name, team, opponent, logs, position="G", game_id="g1"):
    start = datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)
    return PlayerSpot(
        sport="NBA",
        player_id=player_id,
        player=name,
        position=position,
        team=team,
        team_name=team,
        opponent=opponent,
        opponent_name=opponent,
        home=True,
        game_id=game_id,
        start=start,
        headshot=None,
        logs=logs,
    )


class DefenseTest(unittest.TestCase):
    def test_position_buckets_skip_unknowns(self):
        self.assertEqual(position_bucket("NBA", "PG"), "G")
        self.assertEqual(position_bucket("NBA", "SF"), "F")
        self.assertEqual(position_bucket("NBA", "C"), "C")
        self.assertIsNone(position_bucket("NBA", ""))
        self.assertEqual(position_bucket("NHL", "D"), "D")
        self.assertEqual(position_bucket("NHL", "C"), "F")
        self.assertIsNone(position_bucket("NHL", "G"))

    def test_two_guards_in_one_game_are_added_then_ranked(self):
        slate = SportSlate(sport="NBA", slate_date=date(2026, 12, 17))
        slate.games = [
            GameInfo("g", "NBA", "BOS", "MIL", "Boston", "Milwaukee", datetime(2026, 12, 17, 1, tzinfo=timezone.utc), "scheduled")
        ]
        slate.defense = {
            "MIL": TeamDefense("MIL", "Milwaukee", 110, 112, 100, 20),
            "NYK": TeamDefense("NYK", "New York", 108, 108, 98, 20),
            "MIA": TeamDefense("MIA", "Miami", 105, 104, 96, 20),
            "CHI": TeamDefense("CHI", "Chicago", 112, 118, 102, 20),
        }
        # Six games against MIL by two guards in the same game: 20+10 = 30 points allowed to guards.
        mil_games = []
        for index in range(6):
            mil_games.append(log(f"m{index}", "MIL", 20))
        other = spot("1", "A", "BOS", "MIL", mil_games, game_id="g")
        partner_logs = [log(f"m{index}", "MIL", 10) for index in range(6)]
        partner = spot("2", "B", "BOS", "MIL", partner_logs, game_id="g")
        # Three other defenses so a league exists, each with one guard and 6 games.
        extras = []
        for team, points in (("NYK", 10), ("MIA", 40), ("CHI", 50)):
            logs = [log(f"{team}{index}", team, points) for index in range(6)]
            extras.append(spot(team, team, "BOS", team, logs))
        slate.spots = [other, partner, *extras]
        table = build_dvp([slate])
        cell = table["sports"]["NBA"]["teams"]["MIL"]["G"]["points"]
        self.assertEqual(cell["allowed"], 30.0)
        self.assertEqual(cell["games"], 6)
        self.assertEqual(cell["rank"], 3)
        self.assertIsNotNone(cell["diff"])
        soft = table["softest"]["2026-12-17"]
        self.assertEqual([row["team"] for row in soft], ["MIL"])
        self.assertNotIn("CHI", {row["team"] for row in soft})


class StreakTest(unittest.TestCase):
    def test_five_straight_hits_and_a_push_breaks(self):
        logs = [log(str(index), "NYK", 22 if index < 3 else 30) for index in range(8)]
        hot = streak_for_line(logs, "NBA", "points", 24.5, "OVER")
        self.assertEqual(hot["kind"], "hot")
        self.assertGreaterEqual(hot["count"], 5)
        tied = logs + [log("tie", "NYK", 24.5)]
        self.assertIsNone(streak_for_line(tied, "NBA", "points", 24.5, "OVER"))
        cold_logs = [log(str(index), "NYK", 10) for index in range(6)]
        cold = streak_for_line(cold_logs, "NBA", "points", 18.5, "OVER")
        self.assertEqual(cold["label"], "L6")
        short = [log(str(index), "NYK", 30) for index in range(4)]
        self.assertIsNone(streak_for_line(short, "NBA", "points", 18.5, "OVER"))
        cameo = [log("dnp", "NYK", 0, minutes=2), *cold_logs]
        self.assertEqual(streak_for_line(cameo, "NBA", "points", 18.5, "OVER")["count"], 6)


class RollTest(unittest.TestCase):
    def test_final_games_roll_forward_before_3am(self):
        moment = datetime(2026, 12, 17, 0, 30, tzinfo=CT)
        choice = decide_slate(moment, ["final", "final"], checked=date(2026, 12, 16))
        self.assertEqual(choice["date"], date(2026, 12, 17))
        self.assertTrue(choice["rolled"])

    def test_a_live_game_holds_the_previous_slate(self):
        moment = datetime(2026, 12, 17, 0, 30, tzinfo=CT)
        choice = decide_slate(moment, ["final", "in_progress"], checked=date(2026, 12, 16))
        self.assertEqual(choice["date"], date(2026, 12, 16))
        self.assertFalse(choice["rolled"])

    def test_3am_stays_on_the_calendar_date_when_a_game_is_open(self):
        moment = datetime(2026, 12, 17, 3, 5, tzinfo=CT)
        choice = decide_slate(moment, ["scheduled"], checked=date(2026, 12, 17))
        self.assertEqual(choice["date"], date(2026, 12, 17))
        self.assertFalse(choice["rolled"])

    def test_a_failed_check_does_not_invent_a_final(self):
        moment = datetime(2026, 12, 17, 0, 30, tzinfo=CT)
        choice = decide_slate(moment, None, checked=date(2026, 12, 16))
        self.assertEqual(choice["date"], date(2026, 12, 16))
        self.assertIn("could not", choice["reason"])


class AltLineTest(unittest.TestCase):
    def test_a_higher_line_lowers_the_over_and_changes_the_price(self):
        low = side_probability(26, 6, 22.5, "OVER")
        posted = side_probability(26, 6, 24.5, "OVER")
        high = side_probability(26, 6, 28.5, "OVER")
        self.assertGreater(low, posted)
        self.assertGreater(posted, high)
        self.assertNotEqual(estimated_american(posted), estimated_american(high))
        self.assertGreaterEqual(estimated_american(0.5), -120)
        self.assertLessEqual(estimated_american(0.5), -100)


class StorylineTest(unittest.TestCase):
    def test_ambiguous_birthdays_are_skipped_and_a_close_total_is_kept(self):
        self.assertIsNone(parse_dob("3/4/2000"))
        self.assertEqual(parse_dob("16/1/2000"), (2000, 1, 16))
        self.assertEqual(parse_dob("12/20/1998"), (1998, 12, 20))
        self.assertIsNone(within_reach(80, 8, (10, 25, 50, 100)))
        close = within_reach(92, 10, (10, 25, 50, 100))
        self.assertEqual(close["target"], 100)
        self.assertEqual(close["need"], 8)
        payload = {
            "categories": [
                {
                    "name": "totals",
                    "names": ["points", "totalRebounds", "assists", "threePointFieldGoalsMade-threePointFieldGoalsAttempted"],
                    "totals": ["19990", "4000", "3000", "900-2400"],
                    "statistics": [
                        {"season": {"year": 2027}, "stats": ["840", "200", "180", "70-200"]},
                    ],
                },
                {
                    "name": "averages",
                    "names": ["gamesPlayed"],
                    "statistics": [{"season": {"year": 2027}, "stats": ["30"]}],
                },
                {
                    "name": "miscellaneous",
                    "names": ["doubleDouble"],
                    "totals": ["40"],
                    "statistics": [{"season": {"year": 2027}, "stats": ["9"]}],
                },
            ]
        }
        parsed = parse_espn_totals(payload, 2027)
        self.assertEqual(parsed["career"]["points"], 19990)
        self.assertEqual(parsed["season"]["threes"], 70)
        self.assertEqual(parsed["season"]["double_double"], 9)
        self.assertEqual(parsed["games"], 30)
        player = spot("9", "Jayson Tatum", "BOS", "MIL", [log(str(i), "MIL", 28, threes=3) for i in range(12)])
        player.start = datetime(2026, 12, 17, 1, tzinfo=timezone.utc)
        rows = storylines_for_spot(
            player,
            date(2026, 12, 17),
            parsed,
            {"displayDOB": "17/12/1998", "displayExperience": "8th Season"},
            [{"headline": "Jayson Tatum returns Friday", "source": "ESPN", "url": "https://www.espn.com/nba/story"}],
            [{"id": "injury-1", "player": "Jayson Tatum", "team": "BOS", "status": "Day-to-day", "injury": "Ankle"}],
        )
        kinds = {row["kind"] for row in rows}
        self.assertIn("career", kinds)
        self.assertIn("birthday", kinds)
        self.assertIn("return", kinds)
        self.assertNotIn("availability", kinds)
        career = next(row for row in rows if row["kind"] == "career" and row["stat"] == "points")
        self.assertEqual(career["need"], 10)
        self.assertIn("10 more", career["text"])
        self.assertIn("19,990", career["text"])


if __name__ == "__main__":
    unittest.main()
