"""Milestone ladders use the prop distribution and skip token minutes."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone

from pipeline.grader import _settle, bucket
from pipeline.milestones import (
    TOP_CAP,
    build_milestone_file,
    hit_counts,
    milestone_probability,
    rank_top,
    visible_rungs,
)
from pipeline.model import estimated_american, side_probability
from pipeline.news import apply_injury_flags, keep_sport, parse_headlines, parse_injuries, sport_block
from pipeline.types import LogGame, PlayerSpot, SportSlate


def make_logs(values, *, minutes=32, opponent="NYK", stat="points"):
    start = date(2026, 11, 1)
    logs = []
    for index, value in enumerate(values):
        box = {"points": 18.0, "rebounds": 6.0, "assists": 4.0, "threes": 2.0}
        box[stat] = float(value)
        logs.append(
            LogGame(str(index), start + timedelta(days=index * 2), index % 2 == 0, opponent, minutes, box)
        )
    return logs


def spot(logs, history=None, *, player_id="7", player="Jaylen Brown", team="BOS", opponent="WSH") -> PlayerSpot:
    return PlayerSpot(
        sport="NBA",
        player_id=player_id,
        player=player,
        position="F",
        team=team,
        team_name=team,
        opponent=opponent,
        opponent_name=opponent,
        home=True,
        game_id="g1",
        start=datetime(2026, 12, 16, 23, 0, tzinfo=timezone.utc),
        headshot=None,
        logs=logs,
        history=history if history is not None else list(logs),
    )


def slate_with(players) -> SportSlate:
    board = SportSlate(sport="NBA", slate_date=date(2026, 12, 16))
    board.spots.extend(players)
    return board


class LadderMathTest(unittest.TestCase):
    def test_rungs_near_the_projection_stay_and_distant_ones_drop(self):
        shown = visible_rungs(24, 6, (10, 15, 20, 25, 30, 35, 40))
        self.assertIn(20, shown)
        self.assertIn(25, shown)
        self.assertNotIn(10, shown)
        self.assertNotIn(40, shown)
        self.assertEqual(visible_rungs(4, 3, (10, 15, 20, 25, 30, 35, 40)), [])
        self.assertEqual(visible_rungs(0.4, 0.5, (1, 2)), [1])

    def test_probability_matches_the_prop_distribution_and_the_vig(self):
        chance = milestone_probability(24, 6, 20)
        self.assertAlmostEqual(chance, side_probability(24, 6, 19.5, "OVER"))
        self.assertGreater(chance, 0.5)
        self.assertEqual(estimated_american(chance), estimated_american(side_probability(24, 6, 19.5, "OVER")))
        self.assertLess(estimated_american(0.5), 0)

    def test_token_minutes_stay_out_of_hit_rates_and_the_ladder(self):
        logs = make_logs([24] * 10, opponent="NYK")
        real = make_logs([30], opponent="WSH", minutes=28)[0]
        real.game_id = "real"
        cameo = make_logs([0], opponent="WSH", minutes=2)[0]
        cameo.game_id = "cameo"
        dnp = make_logs([0], opponent="WSH", minutes=0)[0]
        dnp.game_id = "dnp"
        player = spot(logs + [real, cameo, dnp], history=logs + [real, cameo, dnp], opponent="WSH")
        payload = build_milestone_file([slate_with([player])], None, [])
        points = [row for row in payload["ladders"] if row["stat"] == "points"]
        self.assertTrue(points)
        rung = next(row for row in points if row["rung"] == 25)
        self.assertEqual(rung["h2hDisplay"], "H2H 1/1")
        self.assertEqual(rung["h2hN"], 1)
        self.assertEqual(rung["seasonN"], 11)
        self.assertNotIn(10, [row["rung"] for row in points])
        self.assertNotIn(40, [row["rung"] for row in points])
        self.assertEqual(rung["oddsDisplay"], f"Model Odds {rung['playUpToDisplay']}")
        self.assertEqual(rung["line"], 24.5)
        self.assertEqual(rung["roiBasis"], "model-price")
        self.assertTrue(any(row["stat"] == "pra" for row in payload["ladders"]))
        bare = hit_counts([cameo, real], "points", 20)
        self.assertEqual(bare, (1, 2))

    def test_top_list_caps_at_ten_and_skips_a_soft_last_ten(self):
        rows = []
        for index in range(12):
            rows.append(
                {
                    "sport": "NBA",
                    "playerId": str(index),
                    "stat": "points",
                    "rung": 20,
                    "prob": 0.70,
                    "l10Hits": 8,
                    "l10N": 10,
                }
            )
        rows.append(
            {
                "sport": "NBA",
                "playerId": "soft",
                "stat": "points",
                "rung": 20,
                "prob": 0.80,
                "l10Hits": 2,
                "l10N": 10,
            }
        )
        top = rank_top(rows)
        self.assertEqual(len(top), TOP_CAP)
        self.assertNotIn("soft", {row["playerId"] for row in top})
        self.assertEqual([row["topRank"] for row in top], list(range(1, 11)))
        self.assertEqual(sum(1 for row in rows if row["topRank"]), TOP_CAP)
        lock = {"sport": "NBA", "playerId": "wells", "stat": "threes", "rung": 1, "prob": 0.96, "l10Hits": 10, "l10N": 10}
        tighter = {"sport": "NBA", "playerId": "wells", "stat": "threes", "rung": 2, "prob": 0.70, "l10Hits": 6, "l10N": 10}
        chosen = rank_top([lock, tighter])
        self.assertEqual(chosen, [tighter])
        self.assertIsNone(lock["topRank"])
        self.assertEqual(tighter["topRank"], 1)

    def test_a_milestone_grades_on_its_own_record_at_the_model_price(self):
        pick = {
            "stat": "points",
            "line": 19.5,
            "direction": "OVER",
            "units": 1,
            "oddsSource": "model",
            "roiBasis": "model-price",
            "priceAmerican": -150,
            "status": "PENDING",
        }
        _settle(pick, {"dnp": False, "values": {"points": 20}}, "t")
        self.assertEqual(pick["status"], "WIN")
        self.assertEqual(pick["profit"], 0.6667)
        _settle(pick, {"dnp": False, "values": {"points": 19}}, "t")
        self.assertEqual(pick["status"], "LOSS")
        self.assertEqual(pick["profit"], -1)
        _settle(pick, {"dnp": True, "values": {}}, "t")
        self.assertEqual(pick["status"], "VOID")
        pra = {
            "stat": "pra",
            "line": 29.5,
            "direction": "OVER",
            "units": 1,
            "oddsSource": "model",
            "roiBasis": "model-price",
            "priceAmerican": -110,
            "status": "PENDING",
        }
        _settle(pra, {"dnp": False, "values": {"points": 20, "rebounds": 8, "assists": 4}}, "t")
        self.assertEqual(pra["status"], "WIN")
        self.assertEqual(pra["actual"], 32)
        missing = {
            "stat": "pra",
            "line": 29.5,
            "direction": "OVER",
            "units": 1,
            "oddsSource": "model",
            "roiBasis": "model-price",
            "priceAmerican": -110,
            "status": "PENDING",
        }
        _settle(missing, {"dnp": False, "values": {"points": 20, "rebounds": 8}}, "t")
        self.assertEqual(missing["status"], "PENDING")
        self.assertIsNone(missing["gradedAt"])
        loss = {
            "stat": "points",
            "line": 19.5,
            "direction": "OVER",
            "units": 1,
            "oddsSource": "model",
            "roiBasis": "model-price",
            "priceAmerican": -150,
            "status": "PENDING",
        }
        _settle(loss, {"dnp": False, "values": {"points": 19}}, "t")
        props = bucket([{"status": "WIN", "roiIncluded": False, "sport": "NBA", "tier": "main"}])
        milestones = bucket([loss])
        self.assertEqual(props["wins"], 1)
        self.assertEqual(milestones["losses"], 1)
        self.assertEqual(props["losses"], 0)


class NewsFeedTest(unittest.TestCase):
    def test_headlines_keep_a_link_and_drop_the_article_body(self):
        payload = {
            "articles": [
                {
                    "id": "9",
                    "headline": "Celtics win",
                    "description": "— <b>Boston</b> closed on a run. " + ("extra " * 80),
                    "published": "2026-12-17T05:33:32Z",
                    "links": {"web": {"href": "http://www.espn.com/nba/story/_/id/9"}},
                    "body": "This full article must not be stored.",
                },
                {"id": "10", "headline": "No link", "description": "Skip me", "links": {}},
            ]
        }
        rows = parse_headlines(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "ESPN")
        self.assertTrue(rows[0]["url"].startswith("https://"))
        self.assertNotIn("body", rows[0])
        self.assertNotIn("<b>", rows[0]["blurb"])
        self.assertLessEqual(len(rows[0]["blurb"]), 180)
        self.assertNotIn("full article", rows[0]["blurb"])

    def test_injuries_map_status_and_a_failed_feed_keeps_the_last_file(self):
        payload = {
            "injuries": [
                {
                    "displayName": "Boston Celtics",
                    "injuries": [
                        {
                            "status": "Day-To-Day",
                            "date": "2026-12-16T15:46Z",
                            "athlete": {"displayName": "Jayson Tatum"},
                            "details": {"type": "Ankle", "detail": "Sprain"},
                            "longComment": "A long report that must not be copied into the file.",
                            "shortComment": "Tatum is questionable with an ankle sprain.",
                        },
                        {
                            "status": "Out",
                            "date": "2026-12-16T15:46Z",
                            "athlete": {"displayName": "Jaylen Brown"},
                            "details": {"type": "Knee"},
                        },
                        {
                            "status": "Out",
                            "date": "2026-12-16T15:46Z",
                            "athlete": {"displayName": "Payton Pritchard"},
                            "details": {"type": "Foot", "detail": "Not Specified"},
                        },
                    ],
                }
            ]
        }
        teams = {"bostonceltics": ("BOS", "Boston Celtics")}
        rows = parse_injuries("NBA", payload, teams)
        by_name = {row["player"]: row for row in rows}
        self.assertEqual(by_name["Jayson Tatum"]["status"], "Day-to-day")
        self.assertEqual(by_name["Jayson Tatum"]["injury"], "Ankle Sprain")
        self.assertNotIn("longComment", by_name["Jayson Tatum"])
        self.assertEqual(by_name["Jaylen Brown"]["status"], "Out")
        self.assertEqual(by_name["Payton Pritchard"]["injury"], "Foot")
        moment = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)
        block = sport_block("NBA", payload, {"articles": []}, teams, moment)
        self.assertTrue(block["ok"])
        self.assertIsNone(block["note"])
        kept = keep_sport(block, "This feed did not respond.")
        self.assertTrue(kept["stale"])
        self.assertEqual({row["player"] for row in kept["injuries"]}, {"Jayson Tatum", "Jaylen Brown", "Payton Pritchard"})
        self.assertIn("last update", kept["note"])
        empty = keep_sport(None, "This feed did not respond.")
        self.assertEqual(empty["headlines"], [])
        self.assertIn("No earlier report", empty["note"])
        flags = [{"sport": "NBA", "team": "BOS", "player": "Derrick White", "id": "p1"}]
        apply_injury_flags(flags, {"sports": {"NBA": {"injuries": rows}}}, {"NBA": {"BOS": ["Jaylen Brown"]}})
        self.assertEqual(flags[0]["injury"]["teammatesOut"], ["Jaylen Brown"])
        self.assertEqual(flags[0]["injury"]["newsId"], by_name["Jaylen Brown"]["id"])
        listed = [{"sport": "NBA", "team": "BOS", "player": "Jayson Tatum"}]
        apply_injury_flags(listed, {"sports": {"NBA": {"injuries": rows}}}, {"NBA": {}})
        self.assertEqual(listed[0]["injury"]["status"], "Day-to-day")


if __name__ == "__main__":
    unittest.main()
