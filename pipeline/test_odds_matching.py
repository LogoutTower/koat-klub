"""Odds API event matching: team aliases, repeat meetings, and started games."""

import unittest
from datetime import datetime, timezone

from pipeline.odds import collect_wants, group_wants, team_key


def ev(event_id, sport_key, home, away, start):
    return {"id": event_id, "sport_key": sport_key, "home": home, "away": away, "start": datetime.fromisoformat(start.replace("Z", "+00:00"))}


def want(pick_id, sport, sport_key, home, away, priority=0, start=None, status=None):
    return {"pick_id": pick_id, "sport": sport, "sport_key": sport_key, "home": home, "away": away,
            "market": "player_points", "priority": priority, "start": start, "status": status}


NOW = datetime(2026, 12, 20, 21, 30, tzinfo=timezone.utc)  # 3:30 PM CT


class MatchingTests(unittest.TestCase):
    def test_la_clippers_matches_los_angeles_clippers(self):
        events = [ev("lac", "basketball_nba", "Los Angeles Clippers", "Indiana Pacers", "2026-12-21T03:00:00Z")]
        wants = [
            want("nembhard", "NBA", "basketball_nba", "LA Clippers", "Indiana Pacers", 0, "2026-12-21T03:00:00Z", "scheduled"),
            want("lac-reb", "NBA", "basketball_nba", "LA Clippers", "Indiana Pacers", 2, "2026-12-21T03:00:00Z", "scheduled"),
        ]
        grouped, unmatched = group_wants(wants, events, NOW)
        self.assertEqual(unmatched, [])
        self.assertEqual([g["event_id"] for g in grouped], ["lac"])

    def test_app_state_matches_appalachian_state(self):
        events = [ev("app", "americanfootball_ncaaf", "Appalachian State Mountaineers", "Middle Tennessee Blue Raiders", "2026-12-21T16:00:00Z")]
        wants = [want("mtsu", "CFB", "americanfootball_ncaaf", "Middle Tennessee Blue Raiders", "App State Mountaineers", 2, "2026-12-21T16:00:00Z")]
        grouped, unmatched = group_wants(wants, events, NOW)
        self.assertEqual(unmatched, [])
        self.assertEqual(grouped[0]["event_id"], "app")

    def test_other_aliases(self):
        self.assertEqual(team_key("Utah Hockey Club"), team_key("Utah Mammoth"))
        self.assertEqual(team_key("Louisiana Ragin' Cajuns"), team_key("Louisiana Ragin Cajuns"))

    def test_late_game_crossing_utc_midnight_matches(self):
        # 9:00 PM CT Dec 20 is 03:00 UTC Dec 21.
        events = [ev("late", "basketball_nba", "LA Clippers", "Indiana Pacers", "2026-12-21T03:00:00Z")]
        wants = [want("late", "NBA", "basketball_nba", "LA Clippers", "Indiana Pacers", 0, "2026-12-21T03:00:00Z")]
        grouped, unmatched = group_wants(wants, events, NOW)
        self.assertEqual(unmatched, [])

    def test_repeat_meeting_uses_the_game_nearest_the_pick_start(self):
        events = [
            ev("thu", "americanfootball_nfl", "Kansas City Chiefs", "Denver Broncos", "2026-12-18T01:15:00Z"),
            ev("sun", "americanfootball_nfl", "Denver Broncos", "Kansas City Chiefs", "2026-12-21T01:20:00Z"),
        ]
        wants = [want("sun", "NFL", "americanfootball_nfl", "Denver Broncos", "Kansas City Chiefs", 2, "2026-12-21T01:20:00Z")]
        grouped, _ = group_wants(wants, events, NOW)
        self.assertEqual(grouped[0]["event_id"], "sun")

    def test_started_and_finished_games_are_not_counted_unmatched(self):
        wants = [
            want("final-nhl", "NHL", "icehockey_nhl", "Chicago Blackhawks", "Ottawa Senators", 2, "2026-12-20T13:00:00Z", "final"),
            want("live-nfl", "NFL", "americanfootball_nfl", "Arizona Cardinals", "New York Jets", 2, "2026-12-20T21:05:00Z", "in_progress"),
            want("past-by-time", "NBA", "basketball_nba", "Toronto Raptors", "Houston Rockets", 2, "2026-12-20T20:30:00Z"),
        ]
        grouped, unmatched = group_wants(wants, [], NOW)
        self.assertEqual(grouped, [])
        self.assertEqual(unmatched, [])

    def test_upcoming_game_with_no_event_is_still_reported(self):
        wants = [want("missing", "NBA", "basketball_nba", "Boston Celtics", "Detroit Pistons", 2, "2026-12-21T00:00:00Z", "scheduled")]
        _, unmatched = group_wants(wants, [], NOW)
        self.assertEqual(unmatched, ["missing"])

    def test_collect_wants_carries_start_and_status_from_games(self):
        ladder = {"id": "L1", "sport": "CFB", "topRank": 1, "slateDate": "2026-12-20", "stat": "receptions", "gameId": "g1",
                  "teamName": "Middle Tennessee Blue Raiders", "opponentName": "App State Mountaineers", "home": True}
        games = [{"id": "g1", "startTimeUtc": "2026-12-21T16:00:00Z", "status": "scheduled"}]
        wants = collect_wants([], None, [ladder], "2026-12-20", games)
        self.assertEqual(wants[0]["start"], "2026-12-21T16:00:00Z")
        self.assertEqual(wants[0]["status"], "scheduled")


if __name__ == "__main__":
    unittest.main()
