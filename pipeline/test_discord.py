"""Discord webhook posts: formatting, limits, dedup, and no secret leakage."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.discord_poster import (
    DESC_LIMIT,
    EMBED_LIMIT,
    FIELD_VALUE,
    book_text,
    bot_top10_message,
    embed_chars,
    koat_hash,
    post_due,
    scrub,
    webhook_for,
)
from pipeline.odds import SPORT_BY_KEY
from pipeline.util import CT

WEBHOOK = "https://discord.com/api/webhooks/123/secret-token"
OVERRIDE = "https://discord.com/api/webhooks/456/bot-channel"


def pick(**extra) -> dict:
    row = {
        "botRank": 1,
        "player": "Cole Hutson",
        "team": "WSH",
        "opponent": "DET",
        "matchup": "WSH vs DET",
        "sport": "NHL",
        "statLabel": "Points",
        "direction": "OVER",
        "lineDisplay": "0.5",
        "prob": 0.87,
        "l5": "5/5",
        "l10": "10/10",
        "oddsSource": "model",
        "lineLabel": "Model Odds",
        "bookLabel": None,
        "whyTop5": ["Projected 1.56 points versus a 0.5 line."],
        "slateDate": "2026-12-17",
        "status": "PENDING",
    }
    row.update(extra)
    return row


def board_with(*rows) -> dict:
    return {"meta": {"slateDate": "2026-12-17"}, "picks": list(rows)}


class DiscordFormatTests(unittest.TestCase):
    def test_book_names_come_from_the_row_and_model_lines_stay_model(self):
        self.assertEqual(book_text(pick(oddsSource="book", bookLabel="FanDuel", lineLabel="Real line · FanDuel")), "FanDuel")
        self.assertEqual(book_text(pick(oddsSource="book", bookLabel=None, lineLabel="Real line · DraftKings")), "DraftKings")
        self.assertEqual(book_text(pick()), "Model Odds")
        self.assertEqual(book_text(pick(lineLabel="No book line yet")), "No book line yet")
        self.assertNotIn("FanDuel", book_text(pick()))

    def test_long_fields_stay_inside_discord_limits(self):
        huge = "Projected edge. " * 400
        payload = bot_top10_message(board_with(pick(whyTop5=[huge], player="A" * 300)), model_only=True)
        self.assertIsNotNone(payload)
        for embed in payload["embeds"]:
            self.assertLessEqual(len(embed["title"]), 256)
            self.assertLessEqual(len(embed["description"]), DESC_LIMIT)
            self.assertLessEqual(len(embed["fields"]), 25)
            self.assertLessEqual(embed_chars(embed), EMBED_LIMIT)
            for field in embed["fields"]:
                self.assertLessEqual(len(field["name"]), 256)
                self.assertLessEqual(len(field["value"]), FIELD_VALUE)
        self.assertEqual(payload["username"], "Koat Klub Bot")
        self.assertTrue(payload["avatar_url"].endswith("/koat-klub-logo.png"))
        self.assertIn("Model Odds", payload["embeds"][0]["description"])

    def test_nfl_offers_keep_the_nfl_label(self):
        self.assertEqual(SPORT_BY_KEY["americanfootball_nfl"], "NFL")
        self.assertEqual(SPORT_BY_KEY["americanfootball_ncaaf"], "CFB")

    def test_the_daily_post_counts_cfb_picks(self):
        payload = bot_top10_message(board_with(pick(sport="CFB", player="Quarterback", botRank=1)), model_only=True)
        self.assertIn("CFB 1", payload["embeds"][0]["description"])
        self.assertIn("Quarterback", payload["embeds"][0]["fields"][0]["name"])

    def test_channel_override_falls_back_to_the_single_webhook(self):
        env = {"DISCORD_WEBHOOK_URL": WEBHOOK, "DISCORD_WEBHOOK_BOT_TOP10": OVERRIDE}
        self.assertEqual(webhook_for("bot_top10", env), OVERRIDE)
        self.assertEqual(webhook_for("koat_top10", env), WEBHOOK)
        self.assertEqual(webhook_for("receipts", env), WEBHOOK)
        self.assertEqual(webhook_for("receipts", {}), "")

    def test_empty_koat_list_has_no_hash(self):
        self.assertIsNone(koat_hash({"picks": []}))
        self.assertIsNone(koat_hash(None))
        self.assertIsNotNone(koat_hash({"picks": [{"rank": 1, "pick": pick()}]}))


class DiscordDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        data = self.root / "public" / "data"
        data.mkdir(parents=True)
        rows = [pick(botRank=rank, player=f"Player {rank}", sport=["NBA", "NHL", "NFL"][rank % 3]) for rank in range(1, 11)]
        (data / "picks.json").write_text(json.dumps(board_with(*rows)))
        (data / "odds_state.json").write_text(json.dumps({"pulled": False, "day": "2026-12-17"}))
        (data / "koat_picks.json").write_text(json.dumps({"date": None, "picks": []}))
        graded = pick(status="WIN", botRank=1, slateDate="2026-12-16")
        lost = pick(status="LOSS", botRank=None, slateDate="2026-12-16", player="Other")
        (data / "receipts.json").write_text(
            json.dumps(
                {
                    "record": {"wins": 1, "losses": 1, "pushes": 0, "roi": 0.1},
                    "picks": [graded, lost],
                    "altLinePicks": [pick(status="WIN", slateDate="2026-12-16", player="Alt")],
                    "koatPicks": [],
                }
            )
        )
        self.sent: list[tuple[str, dict]] = []

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, url: str, payload: dict) -> None:
        self.sent.append((url, payload))

    def test_before_four_and_without_a_pull_posts_nothing(self):
        (self.root / "public" / "data" / "receipts.json").write_text(json.dumps({"picks": [], "altLinePicks": [], "koatPicks": []}))
        now = datetime(2026, 12, 17, 15, 59, tzinfo=CT)
        with redirect_stdout(io.StringIO()):
            posted = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, send=self.send)
        self.assertEqual(posted, [])
        self.assertEqual(self.sent, [])

    def test_four_pm_posts_model_odds_once_and_a_second_hour_does_not(self):
        now = datetime(2026, 12, 17, 16, 0, tzinfo=CT)
        env = {"DISCORD_WEBHOOK_URL": WEBHOOK}
        with redirect_stdout(io.StringIO()) as first:
            posted = post_due(self.root, env=env, now=now, send=self.send)
        self.assertEqual([job["kind"] for job in posted], ["bot_top10", "receipts"])
        self.assertEqual(self.sent[0][0], WEBHOOK)
        self.assertIn("Model Odds", json.dumps(self.sent[0][1]))
        self.assertNotIn(WEBHOOK, first.getvalue())
        state = json.loads((self.root / "public" / "data" / "discord_state.json").read_text())
        self.assertEqual(state["bot_top10"]["slateDate"], "2026-12-17")
        self.assertEqual(state["receipts"]["dates"], ["2026-12-16"])
        self.assertNotIn("webhook", json.dumps(state))
        self.sent.clear()
        with redirect_stdout(io.StringIO()):
            again = post_due(self.root, env=env, now=now.replace(hour=17), send=self.send)
        self.assertEqual(again, [])
        self.assertEqual(self.sent, [])

    def test_a_pulled_slate_posts_before_four(self):
        odds = self.root / "public" / "data" / "odds_state.json"
        odds.write_text(json.dumps({"pulled": True, "slateDate": "2026-12-17"}))
        now = datetime(2026, 12, 17, 14, 5, tzinfo=CT)
        with redirect_stdout(io.StringIO()):
            posted = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, send=self.send)
        self.assertIn("bot_top10", [job["kind"] for job in posted])
        self.assertNotIn("Book lines were not pulled", json.dumps(self.sent[0][1]))

    def test_pulled_lines_are_not_called_model_only(self):
        data = self.root / "public" / "data"
        (data / "odds_state.json").write_text(json.dumps({"pulled": True, "slateDate": "2026-12-17"}))
        rows = json.loads((data / "picks.json").read_text())
        rows["picks"][0]["oddsSource"] = "book"
        rows["picks"][0]["bookLabel"] = "BetMGM"
        rows["picks"][0]["lineLabel"] = "Real line · BetMGM"
        (data / "picks.json").write_text(json.dumps(rows))
        (data / "receipts.json").write_text(json.dumps({"record": {}, "picks": [], "altLinePicks": [], "koatPicks": []}))
        now = datetime(2026, 12, 17, 14, 5, tzinfo=CT)
        with redirect_stdout(io.StringIO()):
            post_due(self.root, env={"DISCORD_WEBHOOK_BOT_TOP10": OVERRIDE}, now=now, send=self.send)
        self.assertEqual(self.sent[0][0], OVERRIDE)
        body = json.dumps(self.sent[0][1])
        self.assertIn("BetMGM", body)
        self.assertNotIn("Book lines were not pulled", body)

    def test_koat_posts_when_the_hash_changes_and_skips_an_empty_file(self):
        now = datetime(2026, 12, 17, 12, 0, tzinfo=CT)
        data = self.root / "public" / "data"
        (data / "receipts.json").write_text(json.dumps({"record": {}, "picks": [], "altLinePicks": [], "koatPicks": []}))
        with redirect_stdout(io.StringIO()):
            empty = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, force={"koat_top10"}, send=self.send)
        self.assertEqual(empty, [])
        koat = {"date": "2026-12-17", "picks": [{"rank": 1, "note": "Home", "pick": pick(botRank=None)}]}
        (data / "koat_picks.json").write_text(json.dumps(koat))
        with redirect_stdout(io.StringIO()):
            posted = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, send=self.send)
        self.assertEqual([job["kind"] for job in posted], ["koat_top10"])
        self.sent.clear()
        with redirect_stdout(io.StringIO()):
            again = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, send=self.send)
        self.assertEqual(again, [])

    def test_dry_run_prints_json_and_does_not_send_or_save_state(self):
        now = datetime(2026, 12, 17, 16, 0, tzinfo=CT)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            posted = post_due(self.root, env={}, now=now, dry_run=True, force={"bot_top10", "receipts"}, send=self.send)
        text = buffer.getvalue()
        self.assertEqual(self.sent, [])
        self.assertFalse((self.root / "public" / "data" / "discord_state.json").exists())
        self.assertIn("bot_top10", text)
        self.assertIn("receipts", text)
        self.assertNotIn(WEBHOOK, text)
        self.assertGreaterEqual(len(posted), 2)
        for job in posted:
            for embed in job["payload"]["embeds"]:
                self.assertLessEqual(embed_chars(embed), EMBED_LIMIT)

    def test_a_missing_webhook_skips_without_raising(self):
        now = datetime(2026, 12, 17, 16, 0, tzinfo=CT)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            posted = post_due(self.root, env={}, now=now, send=self.send)
        self.assertEqual(posted, [])
        self.assertIn("no webhook configured", buffer.getvalue())
        self.assertEqual(self.sent, [])

    def test_a_send_error_does_not_leak_the_webhook_or_mark_the_day_posted(self):
        now = datetime(2026, 12, 17, 16, 0, tzinfo=CT)

        def explode(url: str, payload: dict) -> None:
            raise RuntimeError(f"failed calling {url} apiKey=super-secret")

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            posted = post_due(self.root, env={"DISCORD_WEBHOOK_URL": WEBHOOK}, now=now, force={"bot_top10"}, send=explode)
        text = buffer.getvalue()
        self.assertEqual(posted, [])
        self.assertNotIn(WEBHOOK, text)
        self.assertNotIn("super-secret", text)
        self.assertIn("[webhook]", text)
        self.assertIn("REDACTED", scrub("apiKey=super-secret"))
        self.assertFalse((self.root / "public" / "data" / "discord_state.json").exists())


if __name__ == "__main__":
    unittest.main()
