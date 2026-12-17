"""Build today's board, grade yesterday's logged picks, and write the site JSON.

Usage:
    python -m pipeline.run_daily
    python -m pipeline.run_daily --date 2026-12-16
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date, datetime
from pathlib import Path

from pipeline.backtest import walk_forward
from pipeline.board import annotate_bot_top10, build_catalog, build_picks, public_game
from pipeline.team_model import project_game
from pipeline.grader import bucket, grade_koat_file, grade_picks, parser_check, summarize_receipts
from pipeline.milestones import build_milestone_file, public_ladder
from pipeline.news import apply_injury_flags, build_news
from pipeline.nba import fetch_nba
from pipeline.nhl import fetch_nhl
from pipeline.odds import fetch_odds, odds_key
from pipeline.player_file import build_player_file
from pipeline.types import SportSlate
from pipeline.util import CT, HttpClient, format_ct_stamp, iso_z, now_ct

MODEL_VERSION = "1.0.0"
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
STAKING = (
    "Flat 1 unit on main plays and 0.5 units on longshots. "
    "Hit rate is wins divided by wins plus losses. Pushes, voids, and pending picks are not wins. "
    "ROI is profit divided by units risked on settled picks that have a price: "
    "a stored book price, or -110 on a model-line main play. "
    "That -110 is an assumption for the ledger, not a quoted line. "
    "Longshots without a book price stay in the hit rate and out of ROI. "
    "Top Milestones are a separate record. A settled rung uses its posted model price, not the board record."
)


def redact(text: str) -> str:
    return re.sub(r"apiKey=[^&\s\"']+", "apiKey=REDACTED", str(text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Update the Koat Klub board from public stats")
    parser.add_argument("--date", help="Slate date YYYY-MM-DD in US Central. Defaults to today.")
    parser.add_argument("--root", default=".", help="Repository root")
    parser.add_argument("--no-backtest", action="store_true")
    parser.add_argument("--no-verify", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    slate = date.fromisoformat(args.date) if args.date else now_ct().date()
    data_dir = root / "public" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    client = HttpClient(root / "pipeline" / ".cache")
    moment = datetime.now(CT)
    warnings: list[str] = []

    print(f"[koat] slate {slate.isoformat()} CT", flush=True)
    nba = _load_sport("NBA", lambda: fetch_nba(client, slate), warnings)
    nhl = _load_sport("NHL", lambda: fetch_nhl(client, slate), warnings)

    if _sport_failed(nba) and _sport_failed(nhl):
        print("[koat] both sports failed; leaving published JSON unchanged", file=sys.stderr)
        return 1

    offers: list[dict] = []
    odds_enabled = bool(odds_key())
    odds_errors: list[str] = []
    odds_note = "ODDS_API_KEY is not set. Lines are model benchmarks, not a sportsbook quote."
    odds_books: list[str] = []
    if odds_enabled:
        try:
            payload = fetch_odds(client, slate)
            offers = payload.get("offers") or []
            odds_errors = [redact(item) for item in payload.get("errors") or []]
            warnings.extend(odds_errors)
            odds_note = payload.get("note") or odds_note
            odds_books = payload.get("books") or []
            odds_enabled = bool(offers)
            print(f"[odds] {len(offers)} offers across {len(odds_books)} books", flush=True)
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Odds API failed, using model lines. {redact(error)}")
            odds_enabled = False
            odds_note = "Odds API failed. Lines are model benchmarks."
    else:
        warnings.append(odds_note)

    previous = _read_json(data_dir / "picks.json")
    picks: list[dict] = []
    games: list[dict] = []
    catalog: list[dict] = []
    sports_meta: dict[str, dict] = {}
    live_spots = []
    built_slates = []
    failed_sports: list[str] = []
    for sport, slate_obj in (("NBA", nba), ("NHL", nhl)):
        if _sport_failed(slate_obj):
            kept = _preserve(previous, sport, slate)
            picks.extend(kept["picks"])
            games.extend(kept["games"])
            catalog.extend(_preserve_catalog(previous, sport, slate))
            sports_meta[sport] = {
                "games": len(kept["games"]),
                "main": sum(1 for pick in kept["picks"] if pick.get("tier") == "main"),
                "longshot": sum(1 for pick in kept["picks"] if pick.get("tier") == "longshot"),
                "status": "preserved",
                "note": "Today's fetch failed. The previous board for this sport was left in place.",
            }
            failed_sports.append(sport)
            continue
        assert slate_obj is not None
        built = build_picks(slate_obj, offers)
        picks.extend(built)
        catalog.extend(build_catalog(slate_obj, offers))
        games.extend(public_game(game, project_game(slate_obj, game)) for game in slate_obj.games)
        live_spots.extend(slate_obj.spots)
        built_slates.append(slate_obj)
        warnings.extend(redact(item) for item in slate_obj.warnings if not item.startswith("__"))
        sports_meta[sport] = {
            "games": len(slate_obj.games),
            "players": len(slate_obj.spots),
            "main": sum(1 for pick in built if pick["tier"] == "main"),
            "longshot": sum(1 for pick in built if pick["tier"] == "longshot"),
            "status": "ok" if slate_obj.games else "off-day",
            "note": "" if slate_obj.games else f"No {sport} games on {slate.isoformat()}.",
        }
        print(
            f"[{sport.lower()}] {sports_meta[sport]['main']} main, {sports_meta[sport]['longshot']} longshots",
            flush=True,
        )

    annotate_bot_top10(picks, live_spots)
    chosen_ids = {pick["id"] for pick in picks}
    for row in catalog:
        row["onBoard"] = row["id"] in chosen_ids
    _validate_picks(picks)
    _validate_picks(catalog)
    player_file = build_player_file(
        slate,
        built_slates,
        catalog,
        _read_json(data_dir / "players.json"),
        failed_sports,
    )
    verification = None
    if not args.no_verify:
        try:
            verification = parser_check(client, slate)
            print(
                "[verify] NBA players",
                (verification.get("nba") or {}).get("playersParsed"),
                "NHL players",
                (verification.get("nhl") or {}).get("playersParsed"),
                flush=True,
            )
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Box score parser check failed: {redact(error)}")

    backtest = None
    if not args.no_backtest and live_spots:
        try:
            print("[backtest] walk-forward on prior games", flush=True)
            backtest = walk_forward(live_spots)
            backtest["generatedAt"] = iso_z(moment)
            overall = backtest["overall"]
            print(
                f"[backtest] {overall['wins']}-{overall['losses']} on {overall['bets']} replayed spots",
                flush=True,
            )
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Walk-forward check failed: {redact(error)}")

    board = {
        "meta": {
            "product": "Koat Klub",
            "tagline": "Daily Prop Edge",
            "modelVersion": MODEL_VERSION,
            "slateDate": slate.isoformat(),
            "updatedAt": iso_z(moment),
            "updatedAtCt": format_ct_stamp(moment),
            "timezone": "America/Chicago",
            "odds": {
                "enabled": odds_enabled,
                "attempted": bool(odds_key()),
                "book": "multi" if odds_enabled else "model",
                "books": odds_books,
                "provider": "the-odds-api",
                "offers": len(offers),
                "note": odds_note,
            },
            "sports": sports_meta,
            "warnings": [_clean_warning(item) for item in warnings if _clean_warning(item)],
            "verification": verification,
            "sources": {
                "nba": "ESPN public scoreboard, standings, injuries, rosters, and player game logs",
                "nhl": "NHL public schedule, standings, club stats, and player game logs; ESPN injury report",
                "odds": "The Odds API US books (FanDuel, DraftKings, BetMGM, Caesars, Fanatics, bet365, ESPN BET), only when ODDS_API_KEY is set. At most two live pulls per day.",
            },
            "model": {
                "summary": (
                    "Recent per-minute production (62% last 5, 38% season) times expected minutes, "
                    "then venue, opponent, rest, teammate-absence, and a head-to-head adjustment of at most 4% "
                    "when the player has faced that opponent at least twice. "
                    "The model line is the season pace with the same venue and opponent adjustments, "
                    "set at the half point above its floor (23.8 becomes 23.5). "
                    "Play up to is the last half point, or the shortest price, where that edge remains. "
                    "Hit rates count real games that would have won at the posted line. "
                    "Without a sportsbook key, or when a book has no line, the American number is an estimate: the model's win chance after about 4.5% vig. "
                    "Team moneylines, spreads, totals, and the NHL puck line use the same estimate."
                )
            },
        },
        "games": games,
        "picks": picks,
        "catalog": catalog,
    }
    milestone_file = build_milestone_file(
        built_slates,
        _read_json(data_dir / "milestones.json"),
        failed_sports,
    )
    milestone_file["updatedAt"] = iso_z(moment)
    milestone_file["updatedAtCt"] = format_ct_stamp(moment)
    news = build_news(client, built_slates, _read_json(data_dir / "news.json"), moment, failed_sports)
    out_names = {slate.sport: slate.out_names for slate in built_slates}
    fresh_rows = [row for row in picks + catalog + milestone_file["ladders"] if row.get("sport") not in failed_sports]
    apply_injury_flags(fresh_rows, news, out_names)
    top_milestones = [row for row in milestone_file["ladders"] if row.get("topRank")]
    receipts = _receipts(data_dir / "receipts.json", picks, client, moment, top_milestones)
    _write_checked(data_dir / "picks.json", board)
    _write_checked(data_dir / "players.json", player_file, compact=True)
    public_milestones = dict(milestone_file)
    public_milestones["ladders"] = [public_ladder(row) for row in milestone_file["ladders"]]
    _write_checked(data_dir / "milestones.json", public_milestones, compact=True)
    _write_checked(data_dir / "news.json", news)
    _write_checked(data_dir / "receipts.json", receipts)
    if backtest is not None:
        _write_checked(data_dir / "backtest.json", backtest)
    print(
        f"[koat] wrote {len(picks)} picks, {len(milestone_file['ladders'])} milestones, {len(top_milestones)} top milestones, and {len(player_file['players'])} player logs",
        flush=True,
    )
    return 0


def _load_sport(name: str, loader, warnings: list[str]) -> SportSlate | None:
    try:
        return loader()
    except Exception as error:  # noqa: BLE001
        warnings.append(f"{name} fetch failed: {redact(error)}")
        print(f"[{name.lower()}] failed: {error}", file=sys.stderr)
        return None


def _sport_failed(slate: SportSlate | None) -> bool:
    if slate is None:
        return True
    failed = any("failed" in warning.lower() for warning in slate.warnings)
    return failed and not slate.games


def _preserve(previous: dict | None, sport: str, slate: date) -> dict:
    if not previous:
        return {"picks": [], "games": []}
    picks = [
        pick
        for pick in previous.get("picks") or []
        if pick.get("sport") == sport and pick.get("slateDate") == slate.isoformat()
    ]
    games = [game for game in previous.get("games") or [] if game.get("sport") == sport]
    return {"picks": picks, "games": games}


def _preserve_catalog(previous: dict | None, sport: str, slate: date) -> list[dict]:
    if not previous:
        return []
    return [
        row
        for row in previous.get("catalog") or []
        if row.get("sport") == sport and row.get("slateDate") == slate.isoformat()
    ]


def _receipts(path: Path, fresh: list[dict], client: HttpClient, moment: datetime, milestones: list[dict] | None = None) -> dict:
    existing = _read_json(path) or {}
    picks = merge_picks(existing.get("picks") or [], fresh)
    notes = grade_picks(client, picks, now=moment)
    milestone_rows = merge_milestones(existing.get("milestonePicks") or [], milestones or [])
    notes.extend(grade_picks(client, milestone_rows, now=moment))
    koat = grade_koat_file(client, path.parent / "koat_picks.json", now=moment)
    notes.extend(koat["notes"])
    picks.sort(key=lambda pick: (pick.get("slateDate") or "", pick.get("startTimeUtc") or ""), reverse=True)
    milestone_rows.sort(key=lambda pick: (pick.get("slateDate") or "", pick.get("sport") or "", pick.get("topRank") or 99))
    summary = summarize_receipts(picks)
    summary["byList"] = {
        "botTop10": bucket([pick for pick in picks if isinstance(pick.get("botRank"), int)]),
        "koatTop10": koat["record"],
        "topMilestones": bucket(milestone_rows),
    }
    return {
        "updatedAt": iso_z(moment),
        "updatedAtCt": format_ct_stamp(moment),
        "timezone": "America/Chicago",
        "staking": STAKING,
        "notes": [redact(note) for note in notes],
        **summary,
        "picks": picks,
        "milestonePicks": milestone_rows,
        "koatPicks": koat["picks"],
    }


def merge_picks(existing: list[dict], fresh: list[dict]) -> list[dict]:
    """Republish today's pending board. Graded picks stay put."""
    fresh_rows = []
    for pick in fresh:
        row = dict(pick)
        row.setdefault("status", "PENDING")
        row.setdefault("actual", None)
        row.setdefault("profit", None)
        row.setdefault("gradedAt", None)
        row.setdefault("roiIncluded", False)
        row.setdefault("note", None)
        fresh_rows.append(row)
    fresh_dates = {row.get("slateDate") for row in fresh_rows}
    graded_keys = {
        _key(pick)
        for pick in existing
        if pick.get("slateDate") in fresh_dates and pick.get("status") != "PENDING"
    }
    kept = [
        dict(pick)
        for pick in existing
        if not (pick.get("status") == "PENDING" and pick.get("slateDate") in fresh_dates)
    ]
    for row in fresh_rows:
        if _key(row) in graded_keys:
            continue
        kept.append(row)
    return kept


def merge_milestones(existing: list[dict], fresh: list[dict]) -> list[dict]:
    """Republish today's Top Milestones. Graded rungs stay put and out of the prop record."""
    fresh_rows = []
    for pick in fresh:
        row = dict(pick)
        row.setdefault("status", "PENDING")
        row.setdefault("actual", None)
        row.setdefault("profit", None)
        row.setdefault("gradedAt", None)
        row.setdefault("roiIncluded", False)
        row.setdefault("note", None)
        fresh_rows.append(row)
    fresh_dates = {row.get("slateDate") for row in fresh_rows}
    graded_keys = {
        _milestone_key(pick)
        for pick in existing
        if pick.get("slateDate") in fresh_dates and pick.get("status") != "PENDING"
    }
    kept = [
        dict(pick)
        for pick in existing
        if not (pick.get("status") == "PENDING" and pick.get("slateDate") in fresh_dates)
    ]
    for row in fresh_rows:
        if _milestone_key(row) in graded_keys:
            continue
        kept.append(row)
    return kept


def _milestone_key(pick: dict) -> tuple:
    return (
        pick.get("slateDate"),
        pick.get("sport"),
        str(pick.get("playerId")),
        pick.get("stat"),
        pick.get("rung"),
    )


def _key(pick: dict) -> tuple:
    return (
        pick.get("slateDate"),
        pick.get("sport"),
        str(pick.get("playerId")),
        pick.get("stat"),
        pick.get("tier"),
    )


def _validate_picks(picks: list[dict]) -> None:
    for pick in picks:
        if not pick.get("player") or not pick.get("team") or not pick.get("opponent"):
            raise RuntimeError(f"Pick is missing a player or matchup: {pick.get('id')}")
        if pick.get("direction") not in {"OVER", "UNDER"}:
            raise RuntimeError(f"Pick has no direction: {pick.get('id')}")
        rationale = pick.get("rationale") or []
        if len(rationale) != 2 or not all(isinstance(line, str) and line.strip() for line in rationale):
            raise RuntimeError(f"Pick rationale must be two sentences: {pick.get('id')}")
        if pick.get("l5") != f"{pick.get('l5Hits')}/{pick.get('l5Games')}":
            raise RuntimeError(f"L5 label does not match the count: {pick.get('id')}")
        if pick.get("l10") != f"{pick.get('l10Hits')}/{pick.get('l10Games')}":
            raise RuntimeError(f"L10 label does not match the count: {pick.get('id')}")
        for field in ("projection", "line", "prob", "edgeScore"):
            value = pick.get(field)
            if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise RuntimeError(f"Pick {pick.get('id')} has a bad {field}")
        if any(key.startswith("_") for key in pick):
            raise RuntimeError(f"Internal field leaked into {pick.get('id')}")


def _clean_warning(text: str) -> str:
    cleaned = redact(text).strip()
    if EMAIL_RE.search(cleaned):
        return ""
    return cleaned


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text())


def _write_checked(path: Path, payload: dict, compact: bool = False) -> None:
    if compact:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if EMAIL_RE.search(text):
        raise RuntimeError(f"Refusing to write {path.name} because it contains an email address")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text)
    temporary.replace(path)


if __name__ == "__main__":
    sys.exit(main())
