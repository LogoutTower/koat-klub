"""Credit order: Bot's Top 10, then Koat, then Top Alt Lines."""

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from pipeline.odds import event_odds_url, group_wants, lookup_stat, stamp_rows
from pipeline.odds_budget import select_calls

CT = ZoneInfo("America/Chicago")


def event(event_id: str, markets: list[tuple[str, int, list[str]]]) -> dict:
    return {
        "event_id": event_id,
        "sport_key": "basketball_nba",
        "markets": [{"market": name, "priority": priority, "pick_ids": picks} for name, priority, picks in markets],
    }


class BudgetTests(unittest.TestCase):
    def test_pull_timing_rule(self):
        from pipeline.odds_budget import pull_start_minute
        self.assertEqual(pull_start_minute(6, 7 * 60)[0], 10 * 60)      # Sunday, 7 AM game
        self.assertEqual(pull_start_minute(6, 12 * 60)[0], 10 * 60)     # Sunday, noon kickoff
        self.assertEqual(pull_start_minute(5, 13 * 60)[0], 11 * 60)     # Saturday, 1 PM
        self.assertEqual(pull_start_minute(5, None)[0], 11 * 60)        # Saturday, unknown
        self.assertEqual(pull_start_minute(0, None)[0], 14 * 60)        # Monday evening
        self.assertEqual(pull_start_minute(3, 19 * 60)[0], 14 * 60)     # Thursday evening
        self.assertEqual(pull_start_minute(2, 12 * 60 + 30)[0], 10 * 60 + 30)  # weekday early game

    def test_daily_cap_scales_and_never_exceeds_30(self):
        from pipeline.odds_budget import daily_cap
        self.assertEqual(daily_cap(432, 20, 31), 30)
        self.assertEqual(daily_cap(500, 1, 31), 14)
        self.assertEqual(daily_cap(45, 28, 31), 1)
        self.assertEqual(daily_cap(40, 20, 31), 0)

    def test_top_up_respects_spend_already_made_today(self):
        grouped = [event("g1", [("player_points", 0, ["bot"]), ("player_rebounds", 1, ["koat"]), ("player_assists", 2, ["alt"])])]
        plan = select_calls(grouped, remaining=432, local_used=68, day=20, days_in_month=31, spent_today=15)
        self.assertEqual(plan["credits"], 3)
        plan = select_calls(grouped, remaining=432, local_used=68, day=20, days_in_month=31, spent_today=30)
        self.assertEqual(plan["queried"], ["bot"])  # cap used: only the floor can stop Bot

    def test_pacing_skips_koat_and_alt_lines_and_keeps_bot(self):
        plan = select_calls(
            [event("g1", [("player_points", 0, ["bot"]), ("player_rebounds", 1, ["koat"]), ("player_assists", 2, ["alt"])])],
            remaining=200,
            local_used=200,
            day=10,
            days_in_month=31,
            hour=15,
            already_pulled=False,
        )
        self.assertEqual(plan["credits"], 1)
        self.assertEqual(plan["queried"], ["bot"])
        self.assertIn("koat", plan["skipped_pace"])
        self.assertIn("alt", plan["skipped_pace"])

    def test_floor_is_the_only_stop_for_bot(self):
        plan = select_calls(
            [event("g1", [("player_points", 0, ["a"]), ("player_rebounds", 0, ["b"])])],
            remaining=41,
            local_used=0,
            day=31,
            days_in_month=31,
            hour=15,
            already_pulled=False,
        )
        self.assertEqual(plan["queried"], ["a"])
        self.assertEqual(plan["skipped_floor"], ["b"])
        self.assertEqual(plan["credits"], 1)

    def test_same_market_on_one_game_is_one_credit(self):
        grouped, unmatched = group_wants(
            [
                {"priority": 0, "sport_key": "basketball_nba", "home": "Boston Celtics", "away": "Miami Heat", "market": "player_points", "pick_id": "a"},
                {"priority": 0, "sport_key": "basketball_nba", "home": "Boston Celtics", "away": "Miami Heat", "market": "player_points", "pick_id": "b"},
                {"priority": 1, "sport_key": "basketball_nba", "home": "Boston Celtics", "away": "Miami Heat", "market": "player_rebounds", "pick_id": "c"},
            ],
            [{"id": "evt", "sport_key": "basketball_nba", "home": "Boston Celtics", "away": "Miami Heat"}],
        )
        self.assertEqual(unmatched, [])
        plan = select_calls(
            grouped,
            remaining=500,
            local_used=0,
            day=1,
            days_in_month=31,
            hour=15,
            already_pulled=False,
        )
        self.assertEqual(plan["credits"], 2)
        self.assertEqual(len(plan["calls"]), 1)
        self.assertEqual(plan["calls"][0]["markets"], ["player_points", "player_rebounds"])

    def test_reserve_limits_koat_not_bot(self):
        grouped = [
            event("bot-game", [("player_points", 0, ["bot"])]),
            event("koat-game", [("player_rebounds", 1, [f"k{i}"]) for i in range(8)]),
        ]
        plan = select_calls(
            grouped,
            remaining=500,
            local_used=0,
            day=1,
            days_in_month=31,
            hour=15,
            already_pulled=False,
        )
        self.assertIn("bot", plan["queried"])
        self.assertLessEqual(plan["credits"], 15)
        self.assertGreater(plan["credits"], 1)

    def test_missing_book_line_is_labeled_honestly(self):
        row = {"id": "p1", "sport": "NBA", "stat": "points", "player": "A", "teamName": "Boston Celtics", "direction": "OVER", "line": 22.5, "lineDisplay": "22.5", "oddsSource": "model", "oddsDisplay": "Est. -110"}
        stamp_rows([row], [], ["p1"], [])
        self.assertEqual(row["lineLabel"], "No book line yet")
        self.assertEqual(row["oddsDisplay"], "No book line yet")
        self.assertEqual(row["line"], 22.5)

    def test_a_posted_line_is_labeled_with_the_book(self):
        row = {"id": "p1", "sport": "NBA", "stat": "points", "statLabel": "Points", "player": "Jalen Brunson", "teamName": "New York Knicks", "direction": "OVER", "line": 22.5, "lineDisplay": "22.5", "rationale": ["Model line 22.5."]}
        offer = {
            "sport": "NBA",
            "stat": "points",
            "player": "Jalen Brunson",
            "home": "New York Knicks",
            "away": "Boston Celtics",
            "nameKey": "jalenbrunson",
            "book": "fanduel",
            "bookLabel": "FanDuel",
            "point": 24.5,
            "overPrice": -115,
            "overSid": "29165",
            "overMarketSid": "42.1",
            "overLink": "https://sportsbook.fanduel.com/addToBetslip?marketId=42.1&selectionId=29165",
        }
        stamp_rows([row], [offer], ["p1"], [])
        self.assertEqual(row["lineLabel"], "Real line · FanDuel")
        self.assertEqual(row["line"], 24.5)
        self.assertEqual(row["priceAmerican"], -115)
        self.assertEqual(row["bookQuotes"][0]["sid"], "29165")
        self.assertIn("24.5", row["rationale"][0])

    def test_anytime_goal_uses_the_goal_scorer_market(self):
        self.assertEqual(lookup_stat({"stat": "goals", "statLabel": "Anytime Goal"}), "anytime_goal")
        url = event_odds_url("icehockey_nhl", "abc", "player_goal_scorer_anytime", "secret")
        self.assertIn("regions=us", url)
        self.assertIn("includeLinks=true", url)
        self.assertIn("includeSids=true", url)
        self.assertNotIn("bookmakers=", url)

    def test_afternoon_window_is_central(self):
        moment = datetime(2026, 12, 17, 20, 0, tzinfo=ZoneInfo("UTC")).astimezone(CT)
        self.assertEqual(moment.hour, 14)


if __name__ == "__main__":
    unittest.main()
