"""Per-player logs and game stat tables.

Numbers come from games already on the slate. A missing stat stays null.
PRA is points plus rebounds plus assists. It is omitted when any piece is missing.
"""

from __future__ import annotations

from datetime import date

from pipeline.model import counting_logs
from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate
from pipeline.util import CT, ordinal

NBA_CATEGORIES = (
    ("points", "Points", "points"),
    ("rebounds", "Rebounds", "rebounds"),
    ("assists", "Assists", "assists"),
    ("threes", "3PM", "threes"),
    ("pra", "PRA", "pra"),
    ("pr", "PR", "pr"),
    ("pa", "PA", "pa"),
    ("ra", "RA", "ra"),
    ("steals", "Steals", "steals_blocks"),
    ("blocks", "Blocks", "steals_blocks"),
)
NHL_CATEGORIES = (
    ("sog", "Shots on goal", "sog"),
    ("points", "Points", "points"),
    ("goals", "Goals", "goals"),
    ("assists", "Assists", "assists"),
    ("saves", "Saves", "saves"),
)
NFL_CATEGORIES = (
    ("pass_yds", "Passing Yards", "pass_yds"),
    ("pass_tds", "Passing TDs", "pass_tds"),
    ("completions", "Completions", "completions"),
    ("rush_yds", "Rushing Yards", "rush_yds"),
    ("rec_yds", "Receiving Yards", "rec_yds"),
    ("receptions", "Receptions", "receptions"),
    ("anytime_td", "Anytime TD", "anytime_td"),
)
CATEGORIES = {"NBA": NBA_CATEGORIES, "NHL": NHL_CATEGORIES, "NFL": NFL_CATEGORIES, "CFB": NFL_CATEGORIES}

SPLIT_NOTE = (
    "Home and away columns are each player's own games at that stat. "
    "Team home and away scoring splits are not in this feed."
)


COMBO_PARTS = {
    "pra": ("points", "rebounds", "assists"),
    "pr": ("points", "rebounds"),
    "pa": ("points", "assists"),
    "ra": ("rebounds", "assists"),
}


def stat_value(values: dict, stat: str) -> float | None:
    parts = COMBO_PARTS.get(stat)
    if parts:
        if any(key not in values for key in parts):
            return None
        return sum(float(values[key]) for key in parts)
    if stat in {"anytime_td", "two_td"}:
        if "td_total" in values:
            return float(values["td_total"])
        if "rush_tds" in values or "rec_tds" in values:
            return float(values.get("rush_tds") or 0) + float(values.get("rec_tds") or 0)
        return None
    if stat not in values:
        return None
    return float(values[stat])


def build_player_file(
    slate_date: date,
    slates: list[SportSlate],
    catalog: list[dict],
    previous: dict | None = None,
    failed_sports: list[str] | tuple[str, ...] = (),
) -> dict:
    lines = _index_lines(catalog)
    games: dict[str, dict] = {}
    players: dict[str, dict] = {}
    for slate in slates:
        spots = list(slate.spots) + list(slate.goalies)
        by_game: dict[str, list[PlayerSpot]] = {}
        for spot in spots:
            by_game.setdefault(spot.game_id, []).append(spot)
            record = _player_record(spot, lines, slate.slate_date)
            players[f"{spot.sport}:{spot.player_id}:{slate.slate_date.isoformat()}"] = record
            if spot.sport in {"NFL", "CFB"}:
                players[f"{spot.sport}:{spot.player_id}:{spot.start.astimezone(CT).date().isoformat()}"] = record
            if slate.slate_date == slate_date:
                players[_key(spot)] = record
        for game in slate.games:
            games[str(game.id)] = _game_block(slate, game, by_game.get(game.id, []), lines)
    payload = {"slateDate": slate_date.isoformat(), "games": games, "players": players}
    _keep_failed(payload, previous, slate_date, failed_sports)
    return payload


def _keep_failed(payload: dict, previous: dict | None, slate_date: date, failed_sports) -> None:
    if not previous or previous.get("slateDate") != slate_date.isoformat():
        return
    failed = set(failed_sports)
    if not failed:
        return
    for key, row in (previous.get("players") or {}).items():
        if row.get("sport") in failed:
            payload["players"][key] = row
    for game_id, block in (previous.get("games") or {}).items():
        if block.get("sport") in failed:
            payload["games"][game_id] = block


def _index_lines(catalog: list[dict]) -> dict[tuple, dict]:
    best: dict[tuple, dict] = {}
    for row in catalog:
        stat = row.get("stat")
        if stat not in {item[0] for items in CATEGORIES.values() for item in items}:
            continue
        if not isinstance(row.get("line"), (int, float)):
            continue
        if row.get("direction") not in {"OVER", "UNDER"}:
            continue
        key = (row.get("sport"), str(row.get("playerId")), row.get("slateDate"), stat)
        current = best.get(key)
        if current is None or _prefer_line(row, current):
            best[key] = row
        loose = (row.get("sport"), str(row.get("playerId")), "", stat)
        current = best.get(loose)
        if current is None or _prefer_line(row, current):
            best[loose] = row
    return best


def _prefer_line(row: dict, current: dict) -> bool:
    if bool(row.get("onBoard")) != bool(current.get("onBoard")):
        return bool(row.get("onBoard"))
    if (row.get("tier") == "main") != (current.get("tier") == "main"):
        return row.get("tier") == "main"
    return float(row.get("edgeScore") or 0) > float(current.get("edgeScore") or 0)


def _key(spot: PlayerSpot) -> str:
    return f"{spot.sport}:{spot.player_id}"


def _played(spot: PlayerSpot) -> tuple[list[LogGame], list[LogGame]]:
    logs = counting_logs(spot.logs, spot.sport)
    history = counting_logs(spot.history or spot.logs, spot.sport)
    target = (spot.opponent or "").upper()
    h2h = [game for game in history if (game.opponent or "").upper() == target]
    return logs, h2h


def _player_record(spot: PlayerSpot, lines: dict[tuple, dict], slate_date: date) -> dict:
    logs, h2h = _played(spot)
    current_ids = {game.game_id for game in logs}
    summary = {}
    line_map = {}
    directions = {}
    for stat, _label, _group in _categories(spot):
        posted = lines.get((spot.sport, str(spot.player_id), slate_date.isoformat(), stat)) or lines.get((spot.sport, str(spot.player_id), "", stat))
        line = float(posted["line"]) if posted else None
        direction = posted["direction"] if posted else None
        if line is not None and direction:
            line_map[stat] = line
            directions[stat] = direction
        summary[stat] = _summary(logs, h2h, stat, line, direction)
    return {
        "sport": spot.sport,
        "slateDate": slate_date.isoformat(),
        "playerId": spot.player_id,
        "player": spot.player,
        "position": spot.position,
        "team": spot.team,
        "opponent": spot.opponent,
        "gameId": spot.game_id,
        "headshot": spot.headshot,
        "minutes": _minutes(logs),
        "lines": line_map,
        "directions": directions,
        "summary": summary,
        "recent": [_game_row(game, prior=False) for game in logs[-10:]],
        "h2h": [_game_row(game, prior=game.game_id not in current_ids) for game in h2h],
        "samples": {
            stat: [round(value, 2) for value in _recorded(logs, stat)]
            for stat, _label, _group in _categories(spot)
        },
        "h2hSamples": {
            stat: [round(value, 2) for value in _recorded(h2h, stat)]
            for stat, _label, _group in _categories(spot)
        },
    }


def _categories(spot: PlayerSpot) -> tuple:
    rows = CATEGORIES[spot.sport]
    if spot.sport not in {"NFL", "CFB"}:
        return rows
    pos = (spot.position or "").upper()
    if pos == "QB":
        keep = {"pass_yds", "pass_tds", "completions", "rush_yds"}
    elif pos == "RB":
        keep = {"rush_yds", "receptions", "rec_yds", "anytime_td"}
    elif pos in {"WR", "TE"}:
        keep = {"rec_yds", "receptions", "anytime_td"}
    else:
        keep = set()
    return tuple(row for row in rows if row[0] in keep)


def _summary(logs: list[LogGame], h2h: list[LogGame], stat: str, line: float | None, direction: str | None) -> dict:
    last5 = logs[-5:]
    last10 = logs[-10:]
    l5_hits, l5_n = _hits(last5, stat, line, direction)
    l10_hits, l10_n = _hits(last10, stat, line, direction)
    h2h_hits, h2h_n = _hits(h2h, stat, line, direction)
    return {
        "season": _avg(_recorded(logs, stat)),
        "l5": _avg(_recorded(last5, stat)),
        "l5Hits": l5_hits,
        "l5N": l5_n,
        "l10": _avg(_recorded(last10, stat)),
        "l10Hits": l10_hits,
        "l10N": l10_n,
        "h2h": _avg(_recorded(h2h, stat)),
        "h2hHits": h2h_hits,
        "h2hN": h2h_n,
    }


def _recorded(logs: list[LogGame], stat: str) -> list[float]:
    found = []
    for game in logs:
        value = stat_value(game.values, stat)
        if value is not None:
            found.append(value)
    return found


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _hits(logs: list[LogGame], stat: str, line: float | None, direction: str | None) -> tuple[int | None, int | None]:
    values = _recorded(logs, stat)
    if not values:
        return None, None
    if line is None or direction not in {"OVER", "UNDER"}:
        return None, len(values)
    hits = 0
    for value in values:
        won = value > line if direction == "OVER" else value < line
        if won:
            hits += 1
    return hits, len(values)


def _minutes(logs: list[LogGame]) -> float | None:
    if not logs:
        return None
    return round(sum(game.minutes for game in logs) / len(logs), 1)


def _game_row(game: LogGame, prior: bool) -> dict:
    values = {}
    for key, value in game.values.items():
        if key == "double_double":
            continue
        values[key] = round(float(value), 2)
    return {
        "date": game.ct_date.isoformat(),
        "opponent": game.opponent,
        "home": bool(game.home),
        "minutes": round(game.minutes, 1),
        "prior": prior,
        "values": values,
    }


def _game_block(slate: SportSlate, game: GameInfo, spots: list[PlayerSpot], lines: dict) -> dict:
    pace = []
    for abbrev in (game.away, game.home):
        defense = slate.defense.get(abbrev)
        pace.append({"team": abbrev, "value": round(defense.pace, 1) if defense and defense.pace > 0 else None})
    if slate.sport == "NHL":
        pace_note = "Pace is goals scored plus goals allowed per game."
    elif slate.sport in {"NFL", "CFB"}:
        pace_note = "Pace is points scored plus points allowed per game."
    else:
        pace_note = "Pace is points scored plus points allowed per game."
    categories = [
        _category(slate, game, stat, label, group, spots, lines)
        for stat, label, group in CATEGORIES[slate.sport]
    ]
    if slate.sport in {"NFL", "CFB"}:
        categories = [row for row in categories if row.get("players")]
    return {
        "sport": slate.sport,
        "pace": pace,
        "paceNote": pace_note,
        "splitNote": SPLIT_NOTE,
        "categories": categories,
    }


def _category(slate, game, stat: str, label: str, group: str, spots: list[PlayerSpot], lines: dict) -> dict:
    rows = []
    for spot in spots:
        goalie = spot.sport == "NHL" and spot.position == "G"
        if stat == "saves" and not goalie:
            continue
        if stat != "saves" and goalie:
            continue
        posted = lines.get((spot.sport, str(spot.player_id), slate.slate_date.isoformat(), stat)) or lines.get((spot.sport, str(spot.player_id), "", stat))
        line = float(posted["line"]) if posted else None
        direction = posted["direction"] if posted else None
        logs, h2h = _played(spot)
        summary = _summary(logs, h2h, stat, line, direction)
        if summary["season"] is None and summary["l5"] is None and summary["l10"] is None:
            continue
        home_logs = [item for item in logs if item.home]
        away_logs = [item for item in logs if not item.home]
        home_values = _recorded(home_logs, stat)
        away_values = _recorded(away_logs, stat)
        rows.append(
            {
                "playerId": spot.player_id,
                "player": spot.player,
                "team": spot.team,
                "position": spot.position,
                "minutes": _minutes(logs),
                "season": summary["season"],
                "l5": summary["l5"],
                "l10": summary["l10"],
                "l10Hits": summary["l10Hits"],
                "l10N": summary["l10N"],
                "line": line,
                "direction": direction,
                "home": _avg(home_values),
                "homeN": len(home_values) or None,
                "away": _avg(away_values),
                "awayN": len(away_values) or None,
            }
        )
    order = {game.away: 0, game.home: 1}
    rows.sort(key=lambda row: (order.get(row["team"], 2), -(row["season"] if row["season"] is not None else -1)))
    return {
        "id": stat,
        "label": label,
        "group": group,
        "context": _allowed_context(slate, game, stat),
        "players": rows,
    }


def _allowed_context(slate: SportSlate, game: GameInfo, stat: str) -> dict:
    sides = []
    missing = _missing_note(slate.sport, stat)
    for team, opponent in ((game.away, game.home), (game.home, game.away)):
        defense = slate.defense.get(opponent)
        entry = {"team": team, "opponent": opponent, "value": None, "rank": None, "of": None, "label": None}
        if defense and stat == "points" and slate.sport == "NBA" and defense.allowed_per_game > 0:
            entry.update(
                value=round(defense.allowed_per_game, 1),
                rank=defense.rank_against or None,
                of=_count(slate, "points"),
                label="points allowed",
            )
        elif defense and stat == "goals" and slate.sport == "NHL" and defense.allowed_per_game > 0:
            entry.update(
                value=round(defense.allowed_per_game, 2),
                rank=defense.rank_against or None,
                of=_count(slate, "points"),
                label="goals allowed",
            )
        elif defense and stat == "sog" and defense.shots_against_per_game:
            entry.update(
                value=round(defense.shots_against_per_game, 1),
                rank=defense.shots_rank,
                of=_count(slate, "shots"),
                label="shots allowed",
            )
        elif defense and stat == "saves" and defense.shots_for_per_game:
            entry.update(
                value=round(defense.shots_for_per_game, 1),
                label="shots per game",
            )
        sides.append(entry)
    note = None
    if missing and all(side["value"] is None for side in sides):
        note = missing
    elif any(side["rank"] for side in sides):
        note = "Defensive rank 1 allows the fewest."
    return {"sides": sides, "note": note}


def _missing_note(sport: str, stat: str) -> str | None:
    if sport == "NBA" and stat == "points":
        return None
    if sport == "NHL" and stat in {"goals", "sog", "saves"}:
        return None
    labels = {
        "rebounds": "Opponent rebounds allowed are not in this feed.",
        "assists": "Opponent assists allowed are not in this feed.",
        "threes": "Opponent threes allowed are not in this feed.",
        "pra": "Opponent PRA allowed is not in this feed.",
        "pr": "Opponent points-plus-rebounds allowed are not in this feed.",
        "pa": "Opponent points-plus-assists allowed are not in this feed.",
        "ra": "Opponent rebounds-plus-assists allowed are not in this feed.",
        "steals": "Opponent steals allowed are not in this feed.",
        "blocks": "Opponent blocks allowed are not in this feed.",
        "points": "Opponent player-points allowed are not in this feed.",
        "assists": "Opponent assists allowed are not in this feed.",
    }
    return labels.get(stat, "Opponent totals for this stat are not in this feed.")


def _count(slate: SportSlate, kind: str) -> int | None:
    if kind == "shots":
        total = sum(1 for row in slate.defense.values() if row.shots_rank)
    else:
        total = sum(1 for row in slate.defense.values() if row.rank_against)
    return total or None


def rank_label(rank: int | None, total: int | None) -> str | None:
    if not rank:
        return None
    if total:
        return f"{ordinal(rank)} of {total}"
    return ordinal(rank)
