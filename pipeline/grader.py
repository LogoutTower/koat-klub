"""Grade logged picks from real final box scores. Never invents a result."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from pipeline.model import is_double_double, profit_units
from pipeline.util import HttpClient, iso_z, made_of, num, parse_minutes

NBA_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={ymd}"
NBA_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={game_id}"
NHL_SCHEDULE = "https://api-web.nhle.com/v1/schedule/{day}"
NHL_BOX = "https://api-web.nhle.com/v1/gamecenter/{game_id}/boxscore"
NFL_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={ymd}"
NFL_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={game_id}"
CFB_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={ymd}&limit=200"
CFB_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/summary?event={game_id}"


def parse_nba_box(summary: dict) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for team in (summary.get("boxscore") or {}).get("players") or []:
        for group in team.get("statistics") or []:
            names = group.get("names") or []
            for athlete in group.get("athletes") or []:
                person = athlete.get("athlete") or {}
                player_id = str(person.get("id") or "")
                if not player_id:
                    continue
                if athlete.get("didNotPlay"):
                    found[player_id] = {"dnp": True, "values": {}}
                    continue
                cells = dict(zip(names, athlete.get("stats") or []))
                minutes = parse_minutes(cells.get("MIN"))
                if minutes <= 0:
                    found[player_id] = {"dnp": True, "values": {}}
                    continue
                values = {
                    "points": num(cells.get("PTS")),
                    "rebounds": num(cells.get("REB")),
                    "assists": num(cells.get("AST")),
                    "threes": made_of(cells.get("3PT")),
                }
                values["double_double"] = 1.0 if is_double_double(values) else 0.0
                found[player_id] = {"dnp": False, "values": values}
    return found


def parse_nhl_box(box: dict) -> dict[str, dict]:
    found: dict[str, dict] = {}
    sides = (box.get("playerByGameStats") or {})
    for side in ("awayTeam", "homeTeam"):
        block = sides.get(side) or {}
        for group in ("forwards", "defense", "goalies"):
            for player in block.get(group) or []:
                player_id = str(player.get("playerId") or "")
                if not player_id:
                    continue
                minutes = parse_minutes(player.get("toi"))
                if group != "goalies" and minutes <= 0:
                    found[player_id] = {"dnp": True, "values": {}}
                    continue
                values = {
                    "goals": float(player.get("goals") or 0),
                    "assists": float(player.get("assists") or 0),
                    "points": float(player.get("points") or 0),
                    "sog": float(player.get("sog") or 0),
                }
                found[player_id] = {"dnp": False, "values": values, "name": (player.get("name") or {}).get("default")}
    return found


def parse_nfl_box(summary: dict) -> dict[str, dict]:
    """Map an ESPN football box onto the prop stats. A missing player is left out."""
    found: dict[str, dict] = {}
    for team in (summary.get("boxscore") or {}).get("players") or []:
        for group in team.get("statistics") or []:
            labels = [str(label) for label in (group.get("labels") or [])]
            kind = str(group.get("name") or group.get("text") or "").lower()
            for athlete in group.get("athletes") or []:
                person = athlete.get("athlete") or {}
                player_id = str(person.get("id") or "")
                if not player_id:
                    continue
                if athlete.get("didNotPlay"):
                    found.setdefault(player_id, {"dnp": True, "values": {}})
                    continue
                cells = dict(zip(labels, athlete.get("stats") or []))
                slot = found.setdefault(player_id, {"dnp": False, "values": {}})
                slot["dnp"] = False
                values = slot["values"]
                if kind == "passing":
                    split = str(cells.get("C/ATT") or "")
                    if "/" in split:
                        made, attempts = split.split("/", 1)
                        values["completions"] = num(made)
                        values["pass_att"] = num(attempts)
                    values["pass_yds"] = num(cells.get("YDS"))
                    values["pass_tds"] = num(cells.get("TD"))
                elif kind == "rushing":
                    values["rush_att"] = num(cells.get("CAR"))
                    values["rush_yds"] = num(cells.get("YDS"))
                    values["rush_tds"] = num(cells.get("TD"))
                elif kind == "receiving":
                    values["receptions"] = num(cells.get("REC"))
                    values["rec_yds"] = num(cells.get("YDS"))
                    values["rec_tds"] = num(cells.get("TD"))
                    values["targets"] = num(cells.get("TGTS"))
                if "rush_tds" in values or "rec_tds" in values:
                    values["td_total"] = float(values.get("rush_tds") or 0) + float(values.get("rec_tds") or 0)
    return found


def _cfb_game_states(client: HttpClient, day: date) -> dict[str, str]:
    payload = client.get_json(CFB_SCOREBOARD.format(ymd=day.strftime("%Y%m%d")), ttl=300)
    return _football_states(payload)


def _nfl_game_states(client: HttpClient, day: date) -> dict[str, str]:
    payload = client.get_json(NFL_SCOREBOARD.format(ymd=day.strftime("%Y%m%d")), ttl=300)
    return _football_states(payload)


def _football_states(payload: dict) -> dict[str, str]:
    states: dict[str, str] = {}
    for event in payload.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        state = ((comp.get("status") or {}).get("type") or {}).get("state")
        states[str(event.get("id"))] = {"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled")
    return states


def _nba_game_states(client: HttpClient, day: date) -> dict[str, str]:
    payload = client.get_json(NBA_SCOREBOARD.format(ymd=day.strftime("%Y%m%d")), ttl=300)
    states: dict[str, str] = {}
    for event in payload.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        state = ((comp.get("status") or {}).get("type") or {}).get("state")
        states[str(event.get("id"))] = {"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled")
    return states


def _nhl_game_states(client: HttpClient, day: date) -> dict[str, str]:
    payload = client.get_json(NHL_SCHEDULE.format(day=day.isoformat()), ttl=300)
    states: dict[str, str] = {}
    for week in payload.get("gameWeek") or []:
        if week.get("date") != day.isoformat():
            continue
        for game in week.get("games") or []:
            game_state = game.get("gameState")
            if game_state in {"OFF", "FINAL"}:
                status = "final"
            elif game_state in {"LIVE", "CRIT"}:
                status = "in_progress"
            else:
                status = "scheduled"
            states[str(game.get("id"))] = status
    return states


def grade_picks(client: HttpClient, picks: list[dict], *, now: datetime) -> list[str]:
    """Update PENDING picks in place when the game is final. Returns notes."""
    notes: list[str] = []
    pending = [pick for pick in picks if pick.get("status") == "PENDING"]
    if not pending:
        return notes
    dates = sorted({pick["slateDate"] for pick in pending})
    nba_state: dict[str, str] = {}
    nhl_state: dict[str, str] = {}
    nfl_state: dict[str, str] = {}
    cfb_state: dict[str, str] = {}
    for day_text in dates:
        day = date.fromisoformat(day_text)
        try:
            nba_state.update(_nba_game_states(client, day))
        except Exception as error:  # noqa: BLE001 — keep the other sport alive
            notes.append(f"NBA scoreboard for {day_text} failed: {error}")
        try:
            nhl_state.update(_nhl_game_states(client, day))
        except Exception as error:  # noqa: BLE001
            notes.append(f"NHL schedule for {day_text} failed: {error}")
        if any(pick.get("sport") == "NFL" and pick.get("slateDate") == day_text for pick in pending):
            try:
                nfl_state.update(_nfl_game_states(client, day))
            except Exception as error:  # noqa: BLE001
                notes.append(f"NFL scoreboard for {day_text} failed: {error}")
        if any(pick.get("sport") == "CFB" and pick.get("slateDate") == day_text for pick in pending):
            try:
                cfb_state.update(_cfb_game_states(client, day))
            except Exception as error:  # noqa: BLE001
                notes.append(f"CFB scoreboard for {day_text} failed: {error}")

    nba_box: dict[str, dict[str, dict]] = {}
    nhl_box: dict[str, dict[str, dict]] = {}
    nfl_box: dict[str, dict[str, dict]] = {}
    cfb_box: dict[str, dict[str, dict]] = {}
    for pick in pending:
        game_id = str(pick["gameId"])
        if pick["sport"] == "NBA" and nba_state.get(game_id) == "final" and game_id not in nba_box:
            try:
                summary = client.get_json(NBA_SUMMARY.format(game_id=game_id), ttl=300)
                nba_box[game_id] = parse_nba_box(summary)
            except Exception as error:  # noqa: BLE001
                notes.append(f"NBA box score {game_id} failed: {error}")
                nba_box[game_id] = {}
        if pick["sport"] == "NHL" and nhl_state.get(game_id) == "final" and game_id not in nhl_box:
            try:
                box = client.get_json(NHL_BOX.format(game_id=game_id), ttl=300)
                nhl_box[game_id] = parse_nhl_box(box)
            except Exception as error:  # noqa: BLE001
                notes.append(f"NHL box score {game_id} failed: {error}")
                nhl_box[game_id] = {}
        if pick["sport"] == "NFL" and nfl_state.get(game_id) == "final" and game_id not in nfl_box:
            try:
                summary = client.get_json(NFL_SUMMARY.format(game_id=game_id), ttl=300)
                nfl_box[game_id] = parse_nfl_box(summary)
            except Exception as error:  # noqa: BLE001
                notes.append(f"NFL box score {game_id} failed: {error}")
                nfl_box[game_id] = {}
        if pick["sport"] == "CFB" and cfb_state.get(game_id) == "final" and game_id not in cfb_box:
            try:
                summary = client.get_json(CFB_SUMMARY.format(game_id=game_id), ttl=300)
                cfb_box[game_id] = parse_nfl_box(summary)
            except Exception as error:  # noqa: BLE001
                notes.append(f"CFB box score {game_id} failed: {error}")
                cfb_box[game_id] = {}

    graded_at = iso_z(now)
    states = {"NBA": nba_state, "NHL": nhl_state, "NFL": nfl_state, "CFB": cfb_state}
    boxes = {"NBA": nba_box, "NHL": nhl_box, "NFL": nfl_box, "CFB": cfb_box}
    for pick in pending:
        game_id = str(pick["gameId"])
        state = states.get(pick["sport"], {}).get(game_id)
        if state != "final":
            continue
        box = boxes.get(pick["sport"], {}).get(game_id)
        if box is None:
            continue
        _settle(pick, box.get(str(pick["playerId"])), graded_at)
    return notes


def _actual_value(pick: dict, values: dict) -> float | None:
    stat = pick.get("stat")
    if stat == "pra":
        if any(key not in values for key in ("points", "rebounds", "assists")):
            return None
        return float(values["points"]) + float(values["rebounds"]) + float(values["assists"])
    if stat == "pr":
        if any(key not in values for key in ("points", "rebounds")):
            return None
        return float(values["points"]) + float(values["rebounds"])
    if stat == "pa":
        if any(key not in values for key in ("points", "assists")):
            return None
        return float(values["points"]) + float(values["assists"])
    if stat == "ra":
        if any(key not in values for key in ("rebounds", "assists")):
            return None
        return float(values["rebounds"]) + float(values["assists"])
    if stat in {"anytime_td", "two_td"}:
        if "td_total" not in values:
            return None
        return float(values["td_total"])
    return float(values.get(stat, 0.0))


def _roi_price(pick: dict) -> int | None:
    if pick.get("oddsSource") in {"fanduel", "book"} and pick.get("priceAmerican") is not None:
        return int(pick["priceAmerican"])
    if pick.get("roiBasis") == "assumed-minus-110":
        return -110
    if pick.get("roiBasis") == "model-price" and pick.get("priceAmerican") is not None:
        return int(pick["priceAmerican"])
    return None


def _settle(pick: dict, player: dict | None, graded_at: str) -> None:
    pick["gradedAt"] = graded_at
    if player is None or player.get("dnp"):
        pick["status"] = "VOID"
        pick["actual"] = None
        pick["profit"] = 0.0
        pick["roiIncluded"] = False
        pick["note"] = "Did not play." if player else "Player was not in the final box score."
        return
    actual = _actual_value(pick, player.get("values") or {})
    if actual is None:
        pick["gradedAt"] = None
        pick["note"] = "Box score did not include every part of this stat."
        return
    line = float(pick["line"])
    if actual == line:
        status = "PUSH"
    elif pick["direction"] == "OVER":
        status = "WIN" if actual > line else "LOSS"
    else:
        status = "WIN" if actual < line else "LOSS"
    pick["status"] = status
    pick["actual"] = actual
    pick["note"] = None
    price = _roi_price(pick)
    if price == -110 and pick.get("roiBasis") == "assumed-minus-110":
        pick["assumedPrice"] = -110
    if price is None or status in {"PUSH", "VOID"}:
        pick["profit"] = 0.0 if status in {"PUSH", "VOID"} else None
        pick["roiIncluded"] = False
        return
    pick["profit"] = round(profit_units(status, float(pick["units"]), int(price)), 4)
    pick["roiIncluded"] = status in {"WIN", "LOSS"}


def bucket(picks: list[dict]) -> dict:
    wins = sum(1 for pick in picks if pick.get("status") == "WIN")
    losses = sum(1 for pick in picks if pick.get("status") == "LOSS")
    pushes = sum(1 for pick in picks if pick.get("status") == "PUSH")
    voids = sum(1 for pick in picks if pick.get("status") == "VOID")
    pending = sum(1 for pick in picks if pick.get("status") == "PENDING")
    decided = wins + losses
    settled = [pick for pick in picks if pick.get("roiIncluded") and pick.get("status") in {"WIN", "LOSS"}]
    risked = sum(float(pick["units"]) for pick in settled)
    profit = sum(float(pick["profit"]) for pick in settled if pick.get("profit") is not None)
    return {
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "voids": voids,
        "pending": pending,
        "hitRate": round(wins / decided, 4) if decided else None,
        "unitsRisked": round(risked, 4),
        "unitsProfit": round(profit, 4) if settled else None,
        "roi": round(profit / risked, 4) if risked else None,
    }


def grade_koat_file(client: HttpClient, path: Path, *, now: datetime) -> dict:
    """Grade Koat's published snapshots. Does not write the file back."""
    payload: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text())
            if isinstance(loaded, dict):
                payload = loaded
        except json.JSONDecodeError:
            payload = {}
    rows: list[dict] = []
    for item in payload.get("picks") or []:
        snap = item.get("pick") if isinstance(item, dict) else None
        if not isinstance(snap, dict) or not snap.get("gameId") or not snap.get("playerId"):
            continue
        row = dict(snap)
        row["status"] = "PENDING"
        row["actual"] = None
        row["profit"] = None
        row["gradedAt"] = None
        row["roiIncluded"] = False
        row["note"] = item.get("note") or None
        row["koatRank"] = item.get("rank")
        rows.append(row)
    notes = grade_picks(client, rows, now=now) if rows else []
    return {"record": bucket(rows), "picks": rows, "notes": notes}


def summarize_receipts(picks: list[dict]) -> dict:
    return {
        "record": bucket(picks),
        "bySport": {
            "NBA": bucket([pick for pick in picks if pick.get("sport") == "NBA"]),
            "NHL": bucket([pick for pick in picks if pick.get("sport") == "NHL"]),
            "NFL": bucket([pick for pick in picks if pick.get("sport") == "NFL"]),
            "CFB": bucket([pick for pick in picks if pick.get("sport") == "CFB"]),
        },
        "byTier": {
            "main": bucket([pick for pick in picks if pick.get("tier") == "main"]),
            "longshot": bucket([pick for pick in picks if pick.get("tier") == "longshot"]),
        },
    }


def parser_check(client: HttpClient, slate: date) -> dict:
    """Read one completed box score so the grader's parser is proven on live data.

    The sample stat is a parser check, not a tracked bet.
    """
    report: dict = {
        "label": "Live box-score parser check on a completed game. Not a betting result.",
        "nba": None,
        "nhl": None,
    }
    for offset in (1, 2, 3):
        day = slate.fromordinal(slate.toordinal() - offset)
        try:
            states = _nba_game_states(client, day)
        except Exception:
            continue
        finals = [game_id for game_id, status in states.items() if status == "final"]
        if not finals:
            continue
        summary = client.get_json(NBA_SUMMARY.format(game_id=finals[0]), ttl=600)
        parsed = parse_nba_box(summary)
        played = [row for row in parsed.values() if not row.get("dnp")]
        sample = None
        for player_id, row in parsed.items():
            if row.get("dnp"):
                continue
            sample = {
                "playerId": player_id,
                "points": row["values"].get("points"),
                "rebounds": row["values"].get("rebounds"),
                "assists": row["values"].get("assists"),
            }
            break
        header = summary.get("header") or {}
        competitors = ((header.get("competitions") or [{}])[0]).get("competitors") or []
        names = []
        for comp in competitors:
            team = comp.get("team") or {}
            names.append(team.get("abbreviation") or team.get("shortDisplayName"))
        report["nba"] = {
            "date": day.isoformat(),
            "gameId": finals[0],
            "matchup": " vs ".join(n for n in names if n) or finals[0],
            "playersParsed": len(played),
            "sample": sample,
        }
        break
    for offset in (1, 2, 3):
        day = slate.fromordinal(slate.toordinal() - offset)
        try:
            payload = client.get_json(NHL_SCHEDULE.format(day=day.isoformat()), ttl=600)
        except Exception:
            continue
        game_id = None
        label = None
        for week in payload.get("gameWeek") or []:
            if week.get("date") != day.isoformat():
                continue
            for game in week.get("games") or []:
                if game.get("gameState") in {"OFF", "FINAL"}:
                    game_id = str(game.get("id"))
                    away = (game.get("awayTeam") or {}).get("abbrev")
                    home = (game.get("homeTeam") or {}).get("abbrev")
                    label = f"{away} @ {home}"
                    break
        if not game_id:
            continue
        box = client.get_json(NHL_BOX.format(game_id=game_id), ttl=600)
        parsed = parse_nhl_box(box)
        played = [row for row in parsed.values() if not row.get("dnp")]
        sample = None
        for player_id, row in parsed.items():
            if row.get("dnp"):
                continue
            sample = {
                "playerId": player_id,
                "name": row.get("name"),
                "goals": row["values"].get("goals"),
                "points": row["values"].get("points"),
                "sog": row["values"].get("sog"),
            }
            break
        report["nhl"] = {
            "date": day.isoformat(),
            "gameId": game_id,
            "matchup": label,
            "playersParsed": len(played),
            "sample": sample,
        }
        break
    return report
