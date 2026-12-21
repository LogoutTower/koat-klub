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
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from pipeline.backtest import walk_forward
from pipeline.board import annotate_bot_top10, build_catalog, build_picks, public_game
from pipeline.dvp import build_dvp
from pipeline.team_model import project_game
from pipeline.grader import bucket, grade_koat_file, grade_picks, parser_check, summarize_receipts
from pipeline.milestones import is_same_day, build_milestone_file, public_ladder, rank_top
from pipeline.news import apply_injury_flags, build_news
from pipeline.notes import build_notes
from pipeline.leaders import apply_posted_lines, build_leaders
from pipeline.cfb import fetch_cfb
from pipeline.nba import fetch_nba
from pipeline.nfl import fetch_nfl
from pipeline.nhl import fetch_nhl
from pipeline.odds import collect_wants, fetch_targeted_odds, odds_key, on_listed_slate, stamp_rows
from pipeline.player_file import build_player_file
from pipeline.roll import decide_slate, fetch_statuses
from pipeline.storylines import build_storylines
from pipeline.streaks import apply_streaks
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
    "Top Alt Lines are a separate record. A settled rung uses its posted model price, not the board record."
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
    data_dir = root / "public" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    client = HttpClient(root / "pipeline" / ".cache")
    moment = datetime.now(CT)
    warnings: list[str] = []

    previous = _read_json(data_dir / "picks.json")
    if args.date:
        slate = date.fromisoformat(args.date)
        decision = {"date": slate, "rolled": False, "reason": "This run used the date that was passed in."}
    else:
        moment_ct = now_ct()
        base = moment_ct.date() if moment_ct.hour >= 3 else moment_ct.date() - timedelta(days=1)
        decision = decide_slate(moment_ct, fetch_statuses(client, base), checked=base)
        slate = decision["date"]
    tomorrow_date = slate + timedelta(days=1)
    print(f"[koat] slate {slate.isoformat()} CT · {decision['reason']}", flush=True)
    nba = _load_sport("NBA", lambda: fetch_nba(client, slate), warnings)
    nhl = _load_sport("NHL", lambda: fetch_nhl(client, slate), warnings)
    nfl = _load_sport("NFL", lambda: fetch_nfl(client, slate), warnings)
    cfb = _load_sport("CFB", lambda: fetch_cfb(client, slate), warnings)

    if _sport_failed(nba) and _sport_failed(nhl) and _sport_failed(nfl) and _sport_failed(cfb):
        print("[koat] NBA, NHL, NFL, and CFB failed; leaving published JSON unchanged", file=sys.stderr)
        return 1

    offers: list[dict] = []
    odds_enabled = False
    odds_note = "ODDS_API_KEY is not set. Lines are Model Odds, not a sportsbook quote."
    odds_books: list[str] = []
    book_lines: dict = {}
    if not odds_key():
        warnings.append(odds_note)

    picks: list[dict] = []
    games: list[dict] = []
    catalog: list[dict] = []
    sports_meta: dict[str, dict] = {}
    live_spots = []
    built_slates = []
    failed_sports: list[str] = []
    for sport, slate_obj in (("NBA", nba), ("NHL", nhl), ("NFL", nfl), ("CFB", cfb)):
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

    today_slates = list(built_slates)
    print(f"[koat] early slate {tomorrow_date.isoformat()}", flush=True)
    early = _build_slate_day(client, tomorrow_date, [], warnings, (previous or {}).get("tomorrow"))
    for row in picks + catalog:
        row["freshness"] = "today"
    for row in early["picks"] + early["catalog"]:
        row["freshness"] = "early"
    today_spots = list(live_spots)
    _add_same_day_football(early, (nfl, cfb), tomorrow_date)
    built_slates.extend(early["slates"])
    live_spots.extend(early["spots"])

    annotate_bot_top10(picks, today_spots, slate)
    if early["picks"]:
        annotate_bot_top10(early["picks"], early["spots"], tomorrow_date)
    chosen_ids = {pick["id"] for pick in picks}
    for row in catalog:
        row["onBoard"] = row["id"] in chosen_ids
    _validate_picks(picks)
    _validate_picks(catalog)
    player_file = build_player_file(
        slate,
        built_slates,
        catalog + early["catalog"],
        _read_json(data_dir / "players.json"),
        failed_sports,
    )
    for sport in early["failed"]:
        if sport in failed_sports:
            continue
        prior_players = (_read_json(data_dir / "players.json") or {}).get("players") or {}
        for key, record in prior_players.items():
            if record.get("sport") == sport and record.get("slateDate") == tomorrow_date.isoformat():
                player_file["players"][key] = record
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

    leaders = build_leaders(today_slates)
    nfl_slate = next((item for item in today_slates if item.sport == "NFL"), None)
    cfb_slate = next((item for item in today_slates if item.sport == "CFB"), None)
    board = {
        "meta": {
            "product": "Koat Klub",
            "tagline": "Daily Prop Edge",
            "modelVersion": MODEL_VERSION,
            "slateDate": slate.isoformat(),
            "tomorrowDate": tomorrow_date.isoformat(),
            "rolled": decision["rolled"],
            "rollReason": decision["reason"],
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
            "nfl": {
                "week": getattr(nfl_slate, "week", None),
                "seasonYear": getattr(nfl_slate, "season_year", None),
                "label": getattr(nfl_slate, "week_label", "") if nfl_slate else "",
                "games": len(nfl_slate.games) if nfl_slate else 0,
            },
            "cfb": {
                "seasonYear": getattr(cfb_slate, "season_year", None),
                "label": getattr(cfb_slate, "week_label", "") if cfb_slate else "",
                "games": len(cfb_slate.games) if cfb_slate else 0,
            },
            "sports": sports_meta,
            "warnings": [_clean_warning(item) for item in warnings if _clean_warning(item)],
            "verification": verification,
            "sources": {
                "nba": "ESPN public scoreboard, standings, injuries, rosters, and player game logs",
                "nhl": "NHL public schedule, standings, club stats, and player game logs; ESPN injury report",
                "nfl": "ESPN public NFL scoreboard, standings, injuries, rosters, and player game logs",
                "cfb": "ESPN public college football scoreboard, team statistics, injuries, rosters, and player game logs",
                "odds": "The Odds API us region, one afternoon pull per Central day, only for Bot's Top 10, then Koat's Top 10, then Top Alt Lines. includeLinks and includeSids ride on that request. americanfootball_nfl is requested only when an NFL pick is in one of those lists. americanfootball_ncaaf is requested only when a CFB pick is in one of those lists.",
            },
            "model": {
                "summary": (
                    "Recent per-minute production (62% last 5, 38% season) times expected minutes, "
                    "then venue, opponent, rest, teammate-absence, and a head-to-head adjustment of at most 4% "
                    "when the player has faced that opponent at least twice. "
                    "NFL and college football use the same blend on counted games. A game with no pass attempt, rush, target, or reception is left out, and each counted game is one appearance. A neutral-site bowl does not get a home bump. "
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
        "leaders": leaders,
        "tomorrow": {
            "slateDate": tomorrow_date.isoformat(),
            "label": "early",
            "note": "Early read. Lines and rates refresh every hour. These picks are not graded until this date is the board.",
            "games": early["games"],
            "picks": early["picks"],
            "catalog": early["catalog"],
            "sports": early["sports"],
        },
    }
    prior_milestones = _read_json(data_dir / "milestones.json") or {}
    milestone_file = build_milestone_file(
        built_slates,
        prior_milestones,
        failed_sports,
    )
    for sport in early["failed"]:
        if sport in failed_sports:
            continue
        milestone_file["ladders"].extend(
            row
            for row in prior_milestones.get("ladders") or []
            if row.get("sport") == sport and row.get("slateDate") == tomorrow_date.isoformat()
        )
    if early["failed"]:
        rank_top(milestone_file["ladders"])
    milestone_file["updatedAt"] = iso_z(moment)
    milestone_file["updatedAtCt"] = format_ct_stamp(moment)
    if odds_key():
        try:
            wants = collect_wants(
                picks,
                _read_json(data_dir / "koat_picks.json"),
                milestone_file["ladders"],
                slate.isoformat(),
                games,
            )
            payload = fetch_targeted_odds(client, slate, wants, data_dir / "odds_state.json", now=moment)
            offers = payload.get("offers") or []
            odds_note = payload.get("note") or odds_note
            odds_books = payload.get("books") or []
            stamped = picks + catalog + milestone_file["ladders"]
            book_lines = stamp_rows(
                stamped,
                offers,
                payload.get("queried") or [],
                live_spots,
            )
            odds_enabled = bool(offers)
            warnings.extend(redact(item) for item in payload.get("errors") or [])
            print(
                f"[odds] {len(payload.get('queried') or [])} props queried, {len(offers)} offers",
                flush=True,
            )
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Odds API failed, using Model Odds. {redact(error)}")
            odds_note = "Odds API failed. Lines are Model Odds."
    else:
        idle = data_dir / "odds_state.json"
        if not idle.exists():
            idle.write_text(json.dumps({"month": moment.strftime("%Y-%m"), "used": 0, "remaining": None, "day": moment.date().isoformat(), "pulled": False, "creditsToday": 0, "offers": [], "queried": [], "note": odds_note}, indent=2) + "\n")
    board["meta"]["odds"] = {
        "enabled": odds_enabled,
        "attempted": bool(odds_key()),
        "book": "multi" if odds_enabled else "model",
        "books": odds_books,
        "provider": "the-odds-api",
        "offers": len(offers),
        "note": odds_note,
    }
    apply_posted_lines(leaders, picks + catalog, today_spots)
    board["leaders"] = leaders
    board["meta"]["bookLines"] = book_lines
    board["meta"]["warnings"] = [_clean_warning(item) for item in warnings if _clean_warning(item)]
    news = build_news(client, built_slates, _read_json(data_dir / "news.json"), moment, failed_sports)
    out_names = {sport_slate.sport: sport_slate.out_names for sport_slate in built_slates}
    spot_index = {(sport_slate.sport, sport_slate.slate_date.isoformat(), str(spot.player_id)): spot for sport_slate in built_slates for spot in sport_slate.spots}
    fresh_rows = [
        row
        for row in picks + catalog + early["picks"] + early["catalog"] + milestone_file["ladders"]
        if row.get("sport") not in failed_sports or row.get("freshness") == "early"
    ]
    apply_injury_flags(fresh_rows, news, out_names)
    apply_streaks(fresh_rows, spot_index)
    dvp = build_dvp(built_slates)
    dvp["updatedAt"] = iso_z(moment)
    dvp["updatedAtCt"] = format_ct_stamp(moment)
    storylines = build_storylines(client, built_slates, news)
    storylines["updatedAt"] = iso_z(moment)
    storylines["updatedAtCt"] = format_ct_stamp(moment)
    notes = {
        "updatedAt": iso_z(moment),
        "updatedAtCt": format_ct_stamp(moment),
        "method": "Each note is a rule over the published numbers. A section stays empty when nothing clears it.",
        "days": [
            build_notes(sport_slate, picks if sport_slate.slate_date == slate else early["picks"], dvp, storylines["items"])
            for sport_slate in built_slates
        ],
    }
    active_alt = [
        row
        for row in milestone_file["ladders"]
        if row.get("topRank") and row.get("slateDate") == slate.isoformat() and is_same_day(row)
    ]
    receipts = _receipts(data_dir / "receipts.json", picks, client, moment, active_alt)
    _write_checked(data_dir / "picks.json", board, compact=True)
    _write_checked(data_dir / "players.json", player_file, compact=True)
    public_milestones = dict(milestone_file)
    public_milestones["ladders"] = [public_ladder(row) for row in milestone_file["ladders"]]
    _write_checked(data_dir / "milestones.json", public_milestones, compact=True)
    _write_checked(data_dir / "news.json", news)
    _write_checked(data_dir / "receipts.json", receipts)
    _write_checked(data_dir / "dvp.json", dvp, compact=True)
    _write_checked(data_dir / "storylines.json", storylines)
    _write_checked(data_dir / "notes.json", notes)
    if backtest is not None:
        _write_checked(data_dir / "backtest.json", backtest)
    print(
        f"[koat] wrote {len(picks)} picks, {len(early['picks'])} early, "
        f"catalog {_catalog_counts(catalog)} / early {_catalog_counts(early['catalog'])}, "
        f"{len(milestone_file['ladders'])} alt lines, {len(active_alt)} top alt lines, {len(storylines['items'])} storylines",
        flush=True,
    )
    return 0


def _build_slate_day(client, day: date, offers: dict, warnings: list[str], previous: dict | None) -> dict:
    """Tomorrow's board. Books are not pulled a second time, so these lines stay model."""
    day_failed: set[str] = set()
    slates = []
    games = []
    picks = []
    catalog = []
    spots = []
    sports = {}
    for sport, loader in (
        ("NBA", lambda: fetch_nba(client, day)),
        ("NHL", lambda: fetch_nhl(client, day)),
    ):
        slate_obj = _load_sport(sport, loader, warnings)
        if slate_obj is None:
            day_failed.add(sport)
            kept = _preserve(previous, sport, day) if previous else []
            picks.extend(kept)
            catalog.extend(_preserve_catalog(previous, sport, day) if previous else [])
            games.extend(game for game in (previous or {}).get("games", []) if game.get("sport") == sport and game.get("slateDate") == day.isoformat())
            sports[sport] = {"games": 0, "players": 0, "main": 0, "longshot": 0, "status": "stale", "note": f"{sport} early fetch failed. Last file kept."}
            continue
        slates.append(slate_obj)
        spots.extend(slate_obj.spots)
        games.extend(public_game(game, project_game(slate_obj, game)) for game in slate_obj.games)
        built = build_picks(slate_obj, {})
        picks.extend(built)
        catalog.extend(build_catalog(slate_obj, {}))
        sports[sport] = {
            "games": len(slate_obj.games),
            "players": len(slate_obj.spots),
            "main": sum(1 for pick in built if pick["tier"] == "main"),
            "longshot": sum(1 for pick in built if pick["tier"] == "longshot"),
            "status": "early" if slate_obj.games else "off-day",
            "note": "Early read from the public logs. Refreshed hourly." if slate_obj.games else f"No {sport} games on {day.isoformat()}.",
        }
        print(f"[early {sport.lower()}] {sports[sport]['main']} main", flush=True)
    if picks:
        annotate_bot_top10(picks, spots, day)
    chosen = {pick["id"] for pick in picks}
    for row in catalog:
        row["onBoard"] = row["id"] in chosen
    if picks:
        _validate_picks(picks)
    if catalog:
        _validate_picks(catalog)
    return {"slates": slates, "games": games, "picks": picks, "catalog": catalog, "spots": spots, "sports": sports, "failed": day_failed}


def _add_same_day_football(early: dict, slates: tuple, day: date) -> None:
    """Tomorrow's Top 10 can include football that starts that day. Later games stay on the sport tab."""
    for source in slates:
        sliced = _on_day(source, day)
        if sliced is None:
            continue
        built = build_picks(sliced, [])
        for row in built:
            row["freshness"] = "early"
            row["onBoard"] = True
        _validate_picks(built)
        early["picks"].extend(built)
        early["spots"].extend(sliced.spots)
        early["games"].extend(public_game(game, project_game(sliced, game)) for game in sliced.games)
        early["sports"][sliced.sport] = {
            "games": len(sliced.games),
            "players": len(sliced.spots),
            "main": sum(1 for pick in built if pick["tier"] == "main"),
            "longshot": sum(1 for pick in built if pick["tier"] == "longshot"),
            "status": "early",
            "note": "Games that start on this Central Time date. The full week stays on the sport tab.",
        }


def _on_day(slate: SportSlate | None, day: date) -> SportSlate | None:
    if slate is None or _sport_failed(slate):
        return None
    games = [game for game in slate.games if game.start.astimezone(CT).date() == day]
    if not games:
        return None
    ids = {game.id for game in games}
    spots = [spot for spot in slate.spots if spot.game_id in ids]
    return replace(slate, slate_date=day, games=games, spots=spots)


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
        if pick.get("sport") == sport and (sport in {"NFL", "CFB"} or pick.get("slateDate") == slate.isoformat())
    ]
    games = [game for game in previous.get("games") or [] if game.get("sport") == sport]
    return {"picks": picks, "games": games}


def _preserve_catalog(previous: dict | None, sport: str, slate: date) -> list[dict]:
    if not previous:
        return []
    return [
        row
        for row in previous.get("catalog") or []
        if row.get("sport") == sport and (sport in {"NFL", "CFB"} or row.get("slateDate") == slate.isoformat())
    ]


def _receipts(path: Path, fresh: list[dict], client: HttpClient, moment: datetime, milestones: list[dict] | None = None) -> dict:
    existing = _read_json(path) or {}
    picks = merge_picks(existing.get("picks") or [], fresh)
    notes = grade_picks(client, picks, now=moment)
    prior_alt = existing.get("altLinePicks") or existing.get("milestonePicks") or []
    milestone_rows = merge_milestones(prior_alt, milestones or [])
    notes.extend(grade_picks(client, milestone_rows, now=moment))
    koat = grade_koat_file(client, path.parent / "koat_picks.json", now=moment)
    notes.extend(koat["notes"])
    picks.sort(key=lambda pick: (pick.get("slateDate") or "", pick.get("startTimeUtc") or ""), reverse=True)
    milestone_rows.sort(key=lambda pick: (pick.get("slateDate") or "", pick.get("sport") or "", pick.get("topRank") or 99))
    summary = summarize_receipts(picks)
    alt_record = bucket(milestone_rows)
    by_date = {}
    dates = sorted({row.get("slateDate") for row in picks + milestone_rows if row.get("slateDate")}, reverse=True)
    for day in dates:
        by_date[day] = {
            "props": bucket([row for row in picks if row.get("slateDate") == day]),
            "topAltLines": bucket([row for row in milestone_rows if row.get("slateDate") == day]),
        }
    summary["byList"] = {
        "botTop10": bucket([pick for pick in picks if isinstance(pick.get("botRank"), int)]),
        "koatTop10": koat["record"],
        "topAltLines": alt_record,
        "topMilestones": alt_record,
    }
    summary["byDate"] = by_date
    return {
        "updatedAt": iso_z(moment),
        "updatedAtCt": format_ct_stamp(moment),
        "timezone": "America/Chicago",
        "staking": STAKING,
        "notes": [redact(note) for note in notes],
        **summary,
        "picks": picks,
        "altLinePicks": milestone_rows,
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


def _catalog_counts(rows: list[dict]) -> str:
    counts = Counter(row.get("sport") for row in rows)
    return " ".join(f"{sport} {counts[sport]}" for sport in ("NBA", "NHL", "NFL", "CFB") if counts.get(sport)) or "0"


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
