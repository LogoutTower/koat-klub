"""College football props, grading, leaders, neutral sites, and the odds label."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pipeline.board import build_catalog
from pipeline.grader import CFB_SCOREBOARD, _settle, grade_picks, parse_nfl_box, summarize_receipts
from pipeline.leaders import group_top
from pipeline.model import SpotContext, project_mean, prop_stats
from pipeline.nfl import parse_nfl_logs
from pipeline.odds import SPORT_BY_KEY, collect_wants, event_sports
from pipeline.team_model import project_match
from pipeline.types import LogGame, PlayerSpot, SportSlate, TeamDefense

CT = ZoneInfo("America/Chicago")


def _logs(count: int, values: dict) -> list[LogGame]:
    start = date(2026, 9, 5)
    return [
        LogGame(f"g{index}", start + timedelta(days=index * 7), index % 2 == 0, "AUB", 1.0, dict(values))
        for index in range(count)
    ]


def _spot(player_id: str, position: str, values: dict, *, neutral: bool = False) -> PlayerSpot:
    logs = _logs(8, values)
    return PlayerSpot(
        sport="CFB",
        player_id=player_id,
        player=f"Player {player_id}",
        position=position,
        team="ALA",
        team_name="Alabama Crimson Tide",
        opponent="CIN",
        opponent_name="Cincinnati Bearcats",
        home=False if neutral else True,
        neutral=neutral,
        game_id="ala",
        start=datetime(2026, 12, 18, 19, 30, tzinfo=ZoneInfo("UTC")),
        headshot=None,
        logs=logs,
        history=list(logs),
    )


class CfbPropTests(unittest.TestCase):
    def test_skill_catalog_covers_the_carried_stats(self):
        self.assertEqual(prop_stats("CFB", "QB"), ("pass_yds", "pass_tds", "completions", "rush_yds"))
        self.assertEqual(prop_stats("CFB", "RB"), ("rush_yds", "receptions", "rec_yds"))
        self.assertEqual(prop_stats("CFB", "WR"), prop_stats("CFB", "TE"))
        slate = SportSlate(
            sport="CFB",
            slate_date=date(2026, 12, 18),
            spots=[
                _spot("qb", "QB", {"pass_yds": 240, "pass_tds": 2, "completions": 20, "rush_yds": 25, "pass_att": 32}),
                _spot("rb", "RB", {"rush_yds": 80, "receptions": 3, "rec_yds": 24, "rush_tds": 1, "rec_tds": 0, "td_total": 1, "rush_att": 16}),
                _spot("wr", "WR", {"rec_yds": 70, "receptions": 5, "rec_tds": 1, "td_total": 1, "targets": 8}),
            ],
        )
        catalog = build_catalog(slate)
        by_player = {}
        for row in catalog:
            by_player.setdefault(row["playerId"], set()).add(row["stat"])
        self.assertTrue({"pass_yds", "pass_tds", "completions", "rush_yds"} <= by_player["qb"])
        self.assertTrue({"rush_yds", "receptions", "rec_yds", "anytime_td", "two_td"} <= by_player["rb"])
        self.assertTrue({"rec_yds", "receptions", "anytime_td", "two_td"} <= by_player["wr"])
        sample = next(row for row in catalog if row["playerId"] == "qb" and row["stat"] == "pass_yds")
        self.assertEqual(sample["oddsSource"], "model")
        self.assertIn("Model", sample["lineLabel"])
        self.assertTrue(sample["l5"])
        self.assertTrue(sample["l10"])
        neutral = next(row for row in build_catalog(SportSlate(sport="CFB", slate_date=date(2026, 12, 18), spots=[_spot("n", "QB", {"pass_yds": 240, "pass_tds": 2, "completions": 20, "rush_yds": 25, "pass_att": 32}, neutral=True)])) if row["stat"] == "pass_yds")
        self.assertIn("Neutral", neutral["tags"])
        self.assertIn(" vs ", neutral["matchup"])
        self.assertNotIn(" @ ", neutral["matchup"])

    def test_a_neutral_site_does_not_take_the_home_bump(self):
        logs = [LogGame(f"g{index}", date(2026, 9, 5) + timedelta(days=index * 7), True, "AUB", 1.0, {"pass_yds": 250}) for index in range(6)]
        home = project_mean(logs, "pass_yds", SpotContext("CFB", True, 7, h2h_logs=logs))
        neutral = project_mean(logs, "pass_yds", SpotContext("CFB", False, 7, h2h_logs=logs, neutral=True))
        self.assertNotEqual(round(home, 4), round(neutral, 4))
        defense = TeamDefense("ALA", "Alabama", 30, 18, 48, 12)
        opponent = TeamDefense("CIN", "Cincinnati", 28, 24, 52, 12)
        priced = project_match(
            sport="CFB",
            home=defense,
            away=opponent,
            home_abbrev="ALA",
            away_abbrev="CIN",
            home_name="Alabama",
            away_name="Cincinnati",
            home_rest=10,
            away_rest=10,
            league_pace=50,
            neutral=True,
        )
        bumped = project_match(
            sport="CFB",
            home=defense,
            away=opponent,
            home_abbrev="ALA",
            away_abbrev="CIN",
            home_name="Alabama",
            away_name="Cincinnati",
            home_rest=10,
            away_rest=10,
            league_pace=50,
            neutral=False,
        )
        self.assertLess(priced["home"]["projected"], bumped["home"]["projected"])
        self.assertTrue(any("Neutral site" in note for note in priced["notes"]))

    def test_postseason_logs_count_and_zero_snaps_do_not(self):
        payload = {
            "names": ["passingYards", "passingAttempts"],
            "events": {"9": {"gameDate": "2026-12-12T20:00:00Z", "atVs": "vs", "opponent": {"abbreviation": "OU"}}},
            "seasonTypes": [
                {"displayName": "2026 Postseason", "categories": [{"events": [{"eventId": "9", "stats": ["310", "28"]}]}]},
                {"displayName": "2026 Preseason", "categories": [{"events": [{"eventId": "8", "stats": ["400", "40"]}]}]},
            ],
        }
        kept = parse_nfl_logs(payload, date(2026, 12, 18), include_postseason=True)
        self.assertEqual([game.values["pass_yds"] for game in kept], [310])
        self.assertEqual(parse_nfl_logs(payload, date(2026, 12, 18)), [])


class CfbGradeTests(unittest.TestCase):
    def test_a_final_college_box_grades_the_prop(self):
        summary = {
            "boxscore": {
                "players": [
                    {
                        "statistics": [
                            {
                                "name": "passing",
                                "labels": ["C/ATT", "YDS", "TD"],
                                "athletes": [{"athlete": {"id": "7"}, "stats": ["22/34", "286", "3"]}],
                            }
                        ]
                    }
                ]
            }
        }
        box = parse_nfl_box(summary)
        self.assertEqual(box["7"]["values"]["pass_yds"], 286)
        pick = {
            "sport": "CFB",
            "status": "PENDING",
            "gameId": "401",
            "slateDate": "2026-12-18",
            "playerId": "7",
            "stat": "pass_yds",
            "direction": "OVER",
            "line": 249.5,
            "units": 1,
            "roiBasis": "assumed-minus-110",
            "priceAmerican": -110,
        }
        calls = []

        class Client:
            def get_json(self, url, ttl=0):
                calls.append(url)
                if "scoreboard" in url:
                    return {"events": [{"id": "401", "competitions": [{"status": {"type": {"state": "post"}}}]}]}
                return summary

        notes = grade_picks(Client(), [pick], now=datetime(2026, 12, 19, 3, tzinfo=CT))
        self.assertEqual(notes, [])
        self.assertTrue(any(url.startswith(CFB_SCOREBOARD.split("?")[0]) for url in calls))
        self.assertEqual(pick["status"], "WIN")
        self.assertEqual(pick["actual"], 286)
        summary_row = summarize_receipts([pick])
        self.assertEqual(summary_row["bySport"]["CFB"]["wins"], 1)
        voided = dict(pick, playerId="missing", status="PENDING", actual=None, profit=None)
        _settle(voided, None, "2026-12-19T03:00:00Z")
        self.assertEqual(voided["status"], "VOID")


class CfbLeaderTests(unittest.TestCase):
    def test_top_five_keeps_college_passing_yards(self):
        rows = [
            {"sport": "CFB", "stat": "pass_yds", "statLabel": "Passing Yards", "playerId": str(index), "player": f"QB {index}", "rankValue": 200 + index, "rankBy": "projection", "projection": 200 + index}
            for index in range(6)
        ]
        rows.append({"sport": "NBA", "stat": "points", "statLabel": "Points", "playerId": "n", "player": "Guard", "rankValue": 30, "rankBy": "projection", "projection": 30})
        ordered = group_top(rows)
        passing = next(group for group in ordered if group["sport"] == "CFB" and group["stat"] == "pass_yds")
        self.assertEqual(len(passing["rows"]), 5)
        self.assertEqual(passing["rows"][0]["player"], "QB 5")
        self.assertLess(ordered.index(passing), next(index for index, group in enumerate(ordered) if group["sport"] == "NBA"))


class CfbOddsTests(unittest.TestCase):
    def test_ncaaf_is_labeled_cfb_and_skipped_unless_a_priority_pick_needs_it(self):
        self.assertEqual(SPORT_BY_KEY["americanfootball_ncaaf"], "CFB")
        self.assertNotEqual(SPORT_BY_KEY.get("americanfootball_ncaaf", "NHL"), "NHL")
        self.assertNotEqual(SPORT_BY_KEY["americanfootball_ncaaf"], "NFL")
        idle = collect_wants(
            [{"id": "nba", "sport": "NBA", "stat": "points", "statLabel": "Points", "botRank": 1, "slateDate": "2026-12-18", "teamName": "Celtics", "opponentName": "Heat", "home": True}],
            None,
            [],
            "2026-12-18",
        )
        self.assertNotIn("americanfootball_ncaaf", [row["sport_key"] for row in idle])
        self.assertNotIn(("americanfootball_ncaaf", "CFB"), event_sports(idle))
        wanted = collect_wants(
            [
                {
                    "id": "cfb",
                    "sport": "CFB",
                    "stat": "pass_yds",
                    "statLabel": "Passing Yards",
                    "botRank": 1,
                    "slateDate": "2026-12-18",
                    "teamName": "Alabama Crimson Tide",
                    "opponentName": "Cincinnati Bearcats",
                    "home": True,
                }
            ],
            None,
            [],
            "2026-12-18",
        )
        self.assertEqual(wanted[0]["sport_key"], "americanfootball_ncaaf")
        self.assertEqual(wanted[0]["sport"], "CFB")
        self.assertIn(("americanfootball_ncaaf", "CFB"), event_sports(wanted))
        self.assertNotIn(("americanfootball_nfl", "NFL"), event_sports(wanted))
