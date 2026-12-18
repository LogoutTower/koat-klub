"""NFL logs, props, grading, leaders, and the shared odds cap."""

import unittest
from datetime import date
from zoneinfo import ZoneInfo

from pipeline.board import annotate_bot_top10
from pipeline.grader import _settle, parse_nfl_box
from pipeline.leaders import group_top
from pipeline.model import SpotContext, finish_eval, min_sample, prop_stats
from pipeline.nfl import map_stat_row, parse_nfl_logs, played_snap
from pipeline.odds import collect_wants, event_sports, lookup_stat
from pipeline.odds_budget import select_calls
from pipeline.team_model import project_match
from pipeline.types import LogGame, TeamDefense

CT = ZoneInfo("America/Chicago")


def _log(day: int, values: dict, minutes: float = 1.0) -> LogGame:
    return LogGame(f"g{day}", date(2026, 9, day), True, "KC", minutes, values)


class NflPipelineTests(unittest.TestCase):
    def test_zero_snap_games_are_left_out(self):
        names = ["completions", "passingAttempts", "passingYards", "passingTouchdowns", "rushingAttempts", "rushingYards"]
        self.assertFalse(played_snap(map_stat_row(names, ["0", "0", "0", "0", "0", "0"])))
        self.assertTrue(played_snap(map_stat_row(names, ["17", "27", "209", "1", "3", "12"])))
        payload = {
            "names": names,
            "events": {
                "1": {"gameDate": "2026-09-10T00:20:00Z", "atVs": "vs", "opponent": {"abbreviation": "KC"}},
                "2": {"gameDate": "2026-09-17T00:20:00Z", "atVs": "@", "opponent": {"abbreviation": "DEN"}},
            },
            "seasonTypes": [
                {
                    "displayName": "2026 Regular Season",
                    "categories": [
                        {
                            "events": [
                                {"eventId": "1", "stats": ["0", "0", "0", "0", "0", "0"]},
                                {"eventId": "2", "stats": ["18", "26", "272", "3", "5", "29"]},
                            ]
                        }
                    ],
                }
            ],
        }
        logs = parse_nfl_logs(payload, date(2026, 12, 17))
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].values["pass_yds"], 272)
        self.assertEqual(logs[0].values["completions"], 18)
        self.assertEqual(logs[0].opponent, "DEN")
        self.assertFalse(logs[0].home)
        self.assertEqual(logs[0].minutes, 1.0)

    def test_position_props(self):
        self.assertEqual(prop_stats("NFL", "QB"), ("pass_yds", "pass_tds", "completions", "rush_yds"))
        self.assertEqual(prop_stats("NFL", "RB"), ("rush_yds", "receptions", "rec_yds"))
        self.assertEqual(prop_stats("NFL", "WR"), ("rec_yds", "receptions"))
        self.assertEqual(prop_stats("NFL", "TE"), prop_stats("NFL", "WR"))
        self.assertEqual(prop_stats("NFL", "LB"), ())
        self.assertEqual(min_sample("NFL"), 6)
        self.assertEqual(min_sample("NBA"), 8)

    def test_passing_yards_projection_uses_counted_games(self):
        logs = [_log(day, {"pass_yds": 250 + day, "pass_att": 30}) for day in range(1, 7)]
        self.assertIsNone(finish_eval(logs[:5], "pass_yds", "NFL", SpotContext("NFL", True, 6, 1, 1, "KC", logs)))
        evaluation = finish_eval(logs, "pass_yds", "NFL", SpotContext("NFL", True, 6, 1, 1, "KC", logs))
        self.assertIsNotNone(evaluation)
        assert evaluation is not None
        self.assertGreater(evaluation.mean, 200)
        self.assertGreater(evaluation.line, 200)

    def test_team_total_uses_points(self):
        home = TeamDefense("LAC", "Chargers", 24, 20, 44, 14)
        away = TeamDefense("SF", "49ers", 22, 18, 40, 14)
        priced = project_match(
            sport="NFL",
            home=home,
            away=away,
            home_abbrev="LAC",
            away_abbrev="SF",
            home_name="Chargers",
            away_name="49ers",
            home_rest=6,
            away_rest=6,
            league_pace=42,
        )
        self.assertTrue(priced["available"])
        units = {market["unit"] for market in priced["markets"] if market.get("unit")}
        self.assertIn("points", units)
        self.assertNotIn("goals", units)
        self.assertGreater(priced["total"], 30)

    def test_box_score_grades_a_real_line(self):
        summary = {
            "boxscore": {
                "players": [
                    {
                        "statistics": [
                            {
                                "name": "passing",
                                "labels": ["C/ATT", "YDS", "AVG", "TD", "INT"],
                                "athletes": [{"athlete": {"id": "4038941"}, "stats": ["18/26", "272", "10.5", "3", "1"]}],
                            },
                            {
                                "name": "rushing",
                                "labels": ["CAR", "YDS", "AVG", "TD", "LONG"],
                                "athletes": [{"athlete": {"id": "4038941"}, "stats": ["9", "57", "6.3", "1", "20"]}],
                            },
                            {
                                "name": "receiving",
                                "labels": ["REC", "YDS", "AVG", "TD", "LONG", "TGTS"],
                                "athletes": [{"athlete": {"id": "1"}, "stats": ["5", "136", "27.2", "1", "70", "8"]}],
                            },
                        ]
                    }
                ]
            }
        }
        box = parse_nfl_box(summary)
        self.assertEqual(box["4038941"]["values"]["pass_yds"], 272)
        self.assertEqual(box["4038941"]["values"]["completions"], 18)
        self.assertEqual(box["4038941"]["values"]["td_total"], 1)
        self.assertEqual(box["1"]["values"]["rec_yds"], 136)
        pick = {
            "stat": "pass_yds",
            "direction": "OVER",
            "line": 249.5,
            "units": 1,
            "oddsSource": "model",
            "priceAmerican": -110,
            "roiBasis": "model-price",
        }
        _settle(pick, box["4038941"], "2026-12-18T05:00:00Z")
        self.assertEqual(pick["status"], "WIN")
        self.assertEqual(pick["actual"], 272)
        td = {
            "stat": "anytime_td",
            "direction": "OVER",
            "line": 0.5,
            "units": 0.5,
            "oddsSource": "model",
            "priceAmerican": 120,
            "roiBasis": "model-price",
        }
        _settle(td, box["1"], "2026-12-18T05:00:00Z")
        self.assertEqual(td["status"], "WIN")
        self.assertEqual(td["actual"], 1)


class LeaderTests(unittest.TestCase):
    def test_top_five_keeps_the_highest_projection_per_player(self):
        rows = []
        for index, yards in enumerate((310, 280, 260, 250, 240, 120), start=1):
            rows.append(
                {
                    "sport": "NFL",
                    "stat": "pass_yds",
                    "statLabel": "Passing Yards",
                    "playerId": str(index),
                    "player": f"QB {index}",
                    "rankValue": yards,
                    "rankBy": "projection",
                    "projection": yards,
                }
            )
        rows.append(
            {
                "sport": "NFL",
                "stat": "pass_yds",
                "statLabel": "Passing Yards",
                "playerId": "1",
                "player": "QB 1",
                "rankValue": 200,
                "rankBy": "projection",
                "projection": 200,
            }
        )
        rows.append(
            {
                "sport": "NFL",
                "stat": "anytime_td",
                "statLabel": "Anytime TD",
                "playerId": "9",
                "player": "WR 9",
                "rankValue": 0.41,
                "rankBy": "probability",
                "projection": 0.41,
            }
        )
        groups = group_top(rows)
        passing = next(group for group in groups if group["stat"] == "pass_yds")
        self.assertEqual([row["playerId"] for row in passing["rows"]], ["1", "2", "3", "4", "5"])
        self.assertEqual(passing["rows"][0]["leaderRank"], 1)
        self.assertEqual(passing["rows"][0]["projection"], 310)
        self.assertEqual(passing["rankBy"], "projection")
        scoring = next(group for group in groups if group["stat"] == "anytime_td")
        self.assertEqual(scoring["rankBy"], "probability")
        self.assertEqual(len(scoring["rows"]), 1)
        rows.append(
            {
                "sport": "NFL",
                "stat": "pass_tds",
                "statLabel": "Passing TDs",
                "playerId": "3",
                "player": "QB 3",
                "rankValue": 2.4,
                "rankBy": "projection",
                "projection": 2.4,
            }
        )
        rows.append(
            {
                "sport": "NFL",
                "stat": "two_td",
                "statLabel": "2+ TDs",
                "playerId": "9",
                "player": "WR 9",
                "rankValue": 0.22,
                "rankBy": "probability",
                "projection": 0.22,
            }
        )
        ordered = group_top(rows)
        self.assertEqual([group["stat"] for group in ordered], ["pass_yds", "pass_tds", "anytime_td"])


class NflOddsBudgetTests(unittest.TestCase):
    def test_nfl_is_not_listed_without_an_nfl_pick(self):
        wants = collect_wants(
            [{"id": "nba", "sport": "NBA", "stat": "points", "statLabel": "Points", "botRank": 1, "slateDate": "2026-12-17", "teamName": "Celtics", "opponentName": "Heat", "home": True}],
            None,
            [],
            "2026-12-17",
        )
        self.assertEqual([row["sport_key"] for row in wants], ["basketball_nba"])
        self.assertNotIn("americanfootball_nfl", [sport for sport, _name in event_sports(wants)])

    def test_a_sunday_nfl_pick_on_the_thursday_board_is_eligible(self):
        wants = collect_wants(
            [
                {
                    "id": "nfl",
                    "sport": "NFL",
                    "stat": "pass_yds",
                    "statLabel": "Passing Yards",
                    "botRank": 1,
                    "slateDate": "2026-12-20",
                    "teamName": "Los Angeles Chargers",
                    "opponentName": "San Francisco 49ers",
                    "home": True,
                }
            ],
            None,
            [],
            "2026-12-17",
        )
        self.assertEqual(wants[0]["sport_key"], "americanfootball_nfl")
        self.assertEqual(wants[0]["market"], "player_pass_yds")
        self.assertIn(("americanfootball_nfl", "NFL"), event_sports(wants))
        self.assertEqual(lookup_stat({"stat": "anytime_td", "statLabel": "Anytime TD"}), "anytime_td")

    def test_friday_top_10_skips_a_sunday_nfl_game(self):
        def row(name, player_id, start, slate_date, score):
            return {
                "id": player_id,
                "playerId": player_id,
                "player": name,
                "sport": "NFL",
                "statLabel": "Passing Yards",
                "direction": "OVER",
                "projectionKind": "mean",
                "projectionDisplay": "250",
                "lineDisplay": "240.5",
                "startTimeUtc": start,
                "slateDate": slate_date,
                "edgeScore": score,
                "prob": 0.7,
                "l10Hits": 7,
                "l10Games": 10,
                "l5Hits": 4,
                "l5Games": 5,
                "l5Avg": 250,
                "l10Avg": 248,
                "seasonAvg": 245,
                "h2hGames": 0,
            }

        friday = row("Friday QB", "fri", "2026-12-19T01:15:00Z", "2026-12-18", 70)
        sunday = row("Cam Ward", "sun", "2026-12-20T18:00:00Z", "2026-12-20", 99)
        annotate_bot_top10([sunday, friday], [], date(2026, 12, 18))
        self.assertEqual(friday.get("botRank"), 1)
        self.assertNotIn("botRank", sunday)

    def test_nfl_shares_the_same_floor_and_daily_cap(self):
        grouped = [
            {"event_id": "nba", "sport_key": "basketball_nba", "markets": [{"market": "player_points", "priority": 0, "pick_ids": ["nba"]}]},
            {"event_id": "nfl", "sport_key": "americanfootball_nfl", "markets": [{"market": "player_pass_yds", "priority": 0, "pick_ids": ["nfl"]}]},
        ]
        allowed = select_calls(grouped, remaining=500, local_used=0, day=17, days_in_month=31, hour=15, already_pulled=False)
        self.assertEqual(allowed["credits"], 2)
        self.assertCountEqual(allowed["queried"], ["nba", "nfl"])
        blocked = select_calls(grouped, remaining=41, local_used=0, day=17, days_in_month=31, hour=15, already_pulled=False)
        self.assertEqual(blocked["credits"], 1)
        self.assertEqual(blocked["queried"], ["nba"])
        self.assertEqual(blocked["skipped_floor"], ["nfl"])
        paced = select_calls(
            [
                {"event_id": "nfl", "sport_key": "americanfootball_nfl", "markets": [
                    {"market": "player_pass_yds", "priority": 0, "pick_ids": ["bot"]},
                    {"market": "player_rush_yds", "priority": 1, "pick_ids": ["koat"]},
                ]}
            ],
            remaining=200,
            local_used=200,
            day=10,
            days_in_month=31,
            hour=15,
            already_pulled=False,
        )
        self.assertEqual(paced["queried"], ["bot"])
        self.assertIn("koat", paced["skipped_pace"])


if __name__ == "__main__":
    unittest.main()
