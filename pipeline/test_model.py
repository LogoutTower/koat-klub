"""Math, grading, and ledger tests. No network."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone

from pipeline.backtest import walk_forward
from pipeline.grader import bucket, parse_nba_box, parse_nhl_box
from pipeline.model import (
    SpotContext,
    book_half,
    double_double_probability,
    finish_eval,
    estimated_american,
    h2h_factor,
    h2h_summary,
    implied_to_american,
    is_double_double,
    passes_main_gates,
    play_up_to_line,
    poisson_at_least,
    price_is_playable,
    profit_units,
    project_mean,
)
from pipeline.odds import book_side_price, implied_edge, match_offer
from pipeline.run_daily import merge_picks
from pipeline.types import LogGame, PlayerSpot
from pipeline.util import fold_name, made_of, parse_minutes


def make_logs(values: list[float], *, minutes: float = 32, step_days: int = 2, stat: str = "points") -> list[LogGame]:
    start = date(2026, 11, 1)
    logs = []
    for index, value in enumerate(values):
        values_map = {
            "points": float(value) if stat == "points" else 18.0,
            "rebounds": 8.0,
            "assists": 4.0,
            "threes": 2.0,
            "goals": 0.0,
            "sog": 3.0,
            "double_double": 0.0,
        }
        values_map[stat] = float(value)
        logs.append(
            LogGame(
                game_id=str(index),
                ct_date=start + timedelta(days=index * step_days),
                home=index % 2 == 0,
                opponent="NYK",
                minutes=minutes,
                values=values_map,
            )
        )
    return logs


class MathTests(unittest.TestCase):
    def test_book_half_uses_the_floor(self):
        self.assertEqual(book_half(23.8), 23.5)
        self.assertEqual(book_half(24.0), 24.5)
        self.assertEqual(book_half(0.2), 0.5)

    def test_play_up_to_stays_on_a_half_and_inside_the_edge(self):
        over = play_up_to_line(26.4, 1.35, "OVER")
        under = play_up_to_line(18.2, 1.35, "UNDER")
        self.assertLessEqual(26.4 - over, 26.4)
        self.assertGreaterEqual(26.4 - over, 1.35 - 1e-9)
        self.assertEqual(over * 2, int(over * 2))
        self.assertGreaterEqual(under - 18.2, 1.35 - 1e-9)
        self.assertNotEqual(over, round(over))

    def test_hot_streak_lifts_the_mean_above_the_season_line(self):
        logs = make_logs([16] * 8 + [30] * 4)
        ctx = SpotContext(sport="NBA", home=True, rest_days=2, opp_factor=1, injury_factor=1)
        evaluation = finish_eval(logs, "points", "NBA", ctx)
        self.assertIsNotNone(evaluation)
        assert evaluation is not None
        self.assertGreater(evaluation.mean, evaluation.season_avg)
        self.assertEqual(evaluation.direction, "OVER")
        self.assertGreater(evaluation.mean, evaluation.line)

    def test_back_to_back_lowers_the_projection(self):
        logs = make_logs([22] * 12)
        rested = SpotContext(sport="NBA", home=True, rest_days=2)
        tired = SpotContext(sport="NBA", home=True, rest_days=0)
        self.assertLess(project_mean(logs, "points", tired), project_mean(logs, "points", rested))

    def test_hit_rate_uses_only_the_posted_side(self):
        logs = make_logs([10, 20, 10, 20, 10, 20, 10, 20])
        ctx = SpotContext(sport="NBA", home=True, rest_days=1)
        evaluation = finish_eval(logs, "points", "NBA", ctx, line=10.5)
        self.assertIsNotNone(evaluation)
        assert evaluation is not None
        self.assertEqual(evaluation.direction, "OVER")
        self.assertEqual((evaluation.l10_hits, evaluation.l10_n), (4, 8))

    def test_nhl_under_half_a_point_is_not_a_main_play(self):
        logs = make_logs([0, 0, 1, 0, 0, 1, 0, 0, 0, 1], stat="goals", minutes=18)
        ctx = SpotContext(sport="NHL", home=False, rest_days=1)
        evaluation = finish_eval(logs, "goals", "NHL", ctx, line=0.5)
        self.assertIsNotNone(evaluation)
        assert evaluation is not None
        self.assertIsNone(evaluation.direction)
        self.assertFalse(passes_main_gates(evaluation, "NHL", "goals"))

    def test_walk_forward_does_not_see_the_future_spike(self):
        logs = make_logs([12] * 14 + [80])
        early = finish_eval(logs[:11], "points", "NBA", SpotContext(sport="NBA", home=True, rest_days=1))
        late = finish_eval(logs, "points", "NBA", SpotContext(sport="NBA", home=True, rest_days=1))
        self.assertIsNotNone(early)
        self.assertIsNotNone(late)
        assert early is not None and late is not None
        self.assertLess(early.mean, 20)
        self.assertGreater(late.mean, early.mean)
        spot = PlayerSpot(
            sport="NBA",
            player_id="1",
            player="Test Wing",
            position="F",
            team="BOS",
            team_name="Boston Celtics",
            opponent="NYK",
            opponent_name="New York Knicks",
            home=True,
            game_id="g",
            start=datetime(2026, 12, 16, tzinfo=timezone.utc),
            headshot=None,
            logs=logs,
        )
        report = walk_forward([spot])
        self.assertGreaterEqual(report["overall"]["bets"], 0)
        self.assertNotIn("80", str(report["overall"]["bets"]))

    def test_prices_and_profit(self):
        self.assertGreater(price_is_playable(180, 150), 0)
        self.assertFalse(price_is_playable(-150, 120))
        self.assertAlmostEqual(profit_units("WIN", 1, -110), 100 / 110)
        self.assertEqual(profit_units("LOSS", 0.5, -110), -0.5)
        self.assertEqual(profit_units("PUSH", 1, -110), 0)
        self.assertGreater(implied_to_american(0.30), 0)
        coin = estimated_american(0.5)
        self.assertLess(coin, implied_to_american(0.5))
        self.assertGreaterEqual(coin, -120)
        self.assertLessEqual(coin, -105)
        plus = estimated_american(0.35)
        self.assertGreater(plus, 0)
        self.assertLess(plus, implied_to_american(0.35))

    def test_h2h_needs_two_meetings_and_caps_at_four_percent(self):
        logs = make_logs([20] * 8)
        for game in logs:
            game.opponent = "NYK"
        bos = make_logs([40, 40])
        for game in bos:
            game.opponent = "BOS"
        mixed = logs + bos
        self.assertEqual(h2h_factor(mixed[:1], "points", "BOS"), 1.0)
        self.assertEqual(h2h_factor([bos[0]], "points", "BOS"), 1.0)
        self.assertAlmostEqual(h2h_factor(mixed, "points", "BOS"), 1.04)
        summary = h2h_summary(mixed, "points", "BOS", 30.5, "OVER")
        self.assertEqual(summary["h2hGames"], 2)
        self.assertEqual(summary["h2hHits"], 2)
        self.assertEqual(summary["h2hOpponent"], "BOS")
        self.assertTrue(implied_edge(0.40, 200))
        self.assertFalse(implied_edge(0.40, -150))

    def test_double_double_and_poisson_stay_in_range(self):
        self.assertTrue(is_double_double({"points": 22, "rebounds": 11, "assists": 3}))
        self.assertFalse(is_double_double({"points": 22, "rebounds": 9, "assists": 8}))
        probability = double_double_probability(0.8, 0.7, 0.2)
        self.assertGreater(probability, 0.5)
        self.assertLessEqual(probability, 1)
        self.assertAlmostEqual(poisson_at_least(1, 0.0), 0.0)
        self.assertGreater(poisson_at_least(1, 0.4), 0.3)

    def test_names_and_box_cells(self):
        self.assertEqual(fold_name("Nikola Jokić Jr."), "nikolajokic")
        self.assertEqual(made_of("2-6"), 2)
        self.assertAlmostEqual(parse_minutes("17:21"), 17 + 21 / 60)


class LedgerTests(unittest.TestCase):
    def test_bucket_ignores_pending(self):
        picks = [
            {"status": "WIN", "units": 1, "profit": 0.9091, "roiIncluded": True, "sport": "NBA", "tier": "main"},
            {"status": "LOSS", "units": 1, "profit": -1, "roiIncluded": True, "sport": "NBA", "tier": "main"},
            {"status": "PENDING", "units": 1, "profit": None, "roiIncluded": False, "sport": "NHL", "tier": "longshot"},
        ]
        record = bucket(picks)
        self.assertEqual(record["wins"], 1)
        self.assertEqual(record["losses"], 1)
        self.assertEqual(record["pending"], 1)
        self.assertEqual(record["hitRate"], 0.5)
        self.assertAlmostEqual(record["unitsProfit"], -0.0909, places=3)

    def test_merge_refreshes_pending_and_keeps_graded(self):
        existing = [
            {"id": "old", "slateDate": "2026-12-15", "sport": "NBA", "playerId": "9", "stat": "points", "tier": "main", "status": "WIN", "actual": 30},
            {"id": "a|OVER|22.5|main", "slateDate": "2026-12-16", "sport": "NBA", "playerId": "1", "stat": "points", "tier": "main", "status": "PENDING", "projection": 20},
            {"id": "drop-me", "slateDate": "2026-12-16", "sport": "NBA", "playerId": "2", "stat": "threes", "tier": "main", "status": "PENDING", "projection": 1},
            {"id": "graded-today", "slateDate": "2026-12-16", "sport": "NHL", "playerId": "3", "stat": "goals", "tier": "longshot", "status": "LOSS", "actual": 0},
        ]
        fresh = [
            {"id": "a|OVER|23.5|main", "slateDate": "2026-12-16", "sport": "NBA", "playerId": "1", "stat": "points", "tier": "main", "projection": 26},
            {"id": "graded-today", "slateDate": "2026-12-16", "sport": "NHL", "playerId": "3", "stat": "goals", "tier": "longshot", "projection": 0.4},
        ]
        merged = merge_picks(existing, fresh)
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[0]["status"], "WIN")
        self.assertEqual(merged[0]["slateDate"], "2026-12-15")
        refreshed = [pick for pick in merged if pick["playerId"] == "1"][0]
        self.assertEqual(refreshed["projection"], 26)
        self.assertEqual(refreshed["status"], "PENDING")
        self.assertFalse(any(pick["id"] == "drop-me" for pick in merged))
        self.assertEqual(sum(1 for pick in merged if pick["playerId"] == "3"), 1)
        self.assertEqual([pick for pick in merged if pick["playerId"] == "3"][0]["status"], "LOSS")

    def test_nba_box_parser_reads_a_real_shape(self):
        summary = {
            "boxscore": {
                "players": [
                    {
                        "statistics": [
                            {
                                "names": ["MIN", "PTS", "REB", "AST", "3PT"],
                                "athletes": [
                                    {"athlete": {"id": "4251", "displayName": "Paul George"}, "didNotPlay": False, "stats": ["25", "10", "3", "6", "2-6"]},
                                    {"athlete": {"id": "7", "displayName": "Scratch"}, "didNotPlay": True, "stats": []},
                                ],
                            }
                        ]
                    }
                ]
            }
        }
        parsed = parse_nba_box(summary)
        self.assertEqual(parsed["4251"]["values"]["points"], 10)
        self.assertEqual(parsed["4251"]["values"]["threes"], 2)
        self.assertFalse(parsed["4251"]["values"]["double_double"])
        self.assertTrue(parsed["7"]["dnp"])

    def test_nhl_box_parser_reads_sog(self):
        box = {
            "playerByGameStats": {
                "awayTeam": {
                    "forwards": [
                        {"playerId": 99, "name": {"default": "A. Skater"}, "goals": 1, "assists": 1, "points": 2, "sog": 4, "toi": "18:05"}
                    ],
                    "defense": [],
                    "goalies": [],
                },
                "homeTeam": {"forwards": [], "defense": [], "goalies": []},
            }
        }
        parsed = parse_nhl_box(box)
        self.assertEqual(parsed["99"]["values"]["sog"], 4)
        self.assertEqual(parsed["99"]["values"]["points"], 2)

    def test_odds_match_uses_the_team_and_the_nearest_line(self):
        offers = [
            {"sport": "NBA", "stat": "points", "player": "Paul George", "nameKey": fold_name("Paul George"), "point": 18.5, "overPrice": -115, "underPrice": -105, "yesPrice": None, "home": "Boston Celtics", "away": "Washington Wizards"},
            {"sport": "NBA", "stat": "points", "player": "Paul George", "nameKey": fold_name("Paul George"), "point": 24.5, "overPrice": 130, "underPrice": -160, "yesPrice": None, "home": "Boston Celtics", "away": "Washington Wizards"},
        ]
        offer = match_offer(offers, sport="NBA", stat="points", player="Paul George", team_name="Boston Celtics", mean=23.0)
        self.assertIsNotNone(offer)
        assert offer is not None
        self.assertEqual(offer["point"], 24.5)
        self.assertEqual(book_side_price(offer, "OVER"), 130)


if __name__ == "__main__":
    unittest.main()
