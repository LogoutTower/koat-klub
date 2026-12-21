"""Same-day Top Alt Lines and Discord Receipts readiness."""

import unittest

from pipeline.discord_poster import completed_days, receipts_message
from pipeline.milestones import game_day_ct, is_same_day, rank_top


def ladder(player, sport, slate, start_utc, start_ct, prob=0.8):
    return {
        "id": f"{slate}|{sport}|{player}", "sport": sport, "slateDate": slate, "playerId": player, "player": player,
        "startTimeUtc": start_utc, "startTimeCt": start_ct, "stat": "points", "rung": 1,
        "prob": prob, "l10N": 10, "l10Hits": 9, "topRank": None,
    }


def row(day, status, start_utc=None, start_ct=None):
    out = {"slateDate": day, "status": status}
    if start_utc:
        out["startTimeUtc"] = start_utc
    if start_ct:
        out["startTimeCt"] = start_ct
    return out


class SameDayAltTests(unittest.TestCase):
    def test_rank_top_only_ranks_games_on_the_slate_date(self):
        rows = [
            ladder("nba", "NBA", "2026-12-21", "2026-12-22T03:00:00Z", "Mon 9:00 PM CT"),   # 9 PM CT Monday
            ladder("mnf", "NFL", "2026-12-21", "2026-12-22T01:15:00Z", "Mon 7:15 PM CT"),
            ladder("sun", "NFL", "2026-12-21", "2026-12-20T18:00:00Z", "Sun 12:00 PM CT"),
            ladder("bowl", "CFB", "2026-12-21", "2026-12-26T23:30:00Z", "Sat 5:30 PM CT"),
            ladder("past", "CFB", "2026-12-21", "2026-12-20T01:30:00Z", "Sat 7:30 PM CT"),
        ]
        rank_top(rows)
        ranked = {r["player"] for r in rows if r["topRank"]}
        self.assertEqual(ranked, {"nba", "mnf"})

    def test_public_rows_without_utc_use_the_weekday(self):
        self.assertEqual(game_day_ct({"slateDate": "2026-12-21", "startTimeCt": "Sat 6:30 PM CT"}), "2026-12-19")
        self.assertEqual(game_day_ct({"slateDate": "2026-12-21", "startTimeCt": "Tue 4:00 PM CT"}), "2026-12-22")
        self.assertTrue(is_same_day({"slateDate": "2026-12-21", "startTimeCt": "Mon 10:00 AM CT"}))


class ReceiptsReadinessTests(unittest.TestCase):
    def test_future_alt_lines_do_not_block_a_graded_day(self):
        receipts = {
            "picks": [row("2026-12-19", "WIN"), row("2026-12-20", "LOSS")],
            "koatPicks": [row("2026-12-19", "WIN") for _ in range(9)] + [row("2026-12-19", "LOSS")],
            "altLinePicks": [
                row("2026-12-19", "WIN", "2026-12-20T01:00:00Z"),
                row("2026-12-19", "PENDING", "2026-12-22T01:15:00Z"),   # Monday NFL logged under Dec 19
                row("2026-12-19", "PENDING", "2026-12-26T17:00:00Z"),   # bowl game
                row("2026-12-20", "LOSS", "2026-12-21T01:00:00Z"),
                row("2026-12-20", "PENDING", start_ct="Mon 10:00 AM CT"),
            ],
        }
        self.assertEqual(completed_days(receipts), ["2026-12-19", "2026-12-20"])

    def test_pending_same_day_rows_still_block(self):
        receipts = {
            "picks": [row("2026-12-20", "WIN")],
            "altLinePicks": [row("2026-12-20", "PENDING", "2026-12-21T01:00:00Z")],
            "koatPicks": [],
        }
        self.assertEqual(completed_days(receipts), [])
        receipts["altLinePicks"][0]["status"] = "WIN"
        receipts["koatPicks"] = [row("2026-12-20", "PENDING")]
        self.assertEqual(completed_days(receipts), [])

    def test_days_before_dec_19_are_not_posted(self):
        receipts = {"picks": [row("2026-12-17", "WIN"), row("2026-12-18", "LOSS"), row("2026-12-19", "WIN")]}
        self.assertEqual(completed_days(receipts), ["2026-12-19"])

    def test_receipts_embed_counts_only_same_day_alt_lines(self):
        receipts = {
            "record": {},
            "picks": [],
            "koatPicks": [],
            "altLinePicks": [
                {**row("2026-12-19", "WIN", "2026-12-20T01:00:00Z"), "units": 1},
                {**row("2026-12-19", "LOSS", "2026-12-26T17:00:00Z"), "units": 1},
            ],
        }
        fields = receipts_message(receipts, "2026-12-19")["embeds"][0]["fields"]
        alt = next(f for f in fields if f["name"] == "Top Alt Lines")
        self.assertTrue(alt["value"].startswith("1-0"), alt["value"])


if __name__ == "__main__":
    unittest.main()
