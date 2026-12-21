"""FanDuel-style milestone ladders from the same projection the props use.

A rung such as 20+ hits when the stat reaches that number. The chance is the
normal distribution at the prop projection, read at a half point under the
rung, which is how an integer 20+ settles. Odds are that chance after about
4.5% vig. Games with no minutes, and NBA games under 3 minutes, stay out of
the hit rates.
"""

from __future__ import annotations

from pipeline.board import _as_of, spot_context
from pipeline.model import (
    _STD_FLOOR,
    _stdev,
    counting_logs,
    estimated_american,
    project_mean,
    rest_days,
    side_probability,
)
from pipeline.player_file import stat_value
from pipeline.types import PlayerSpot, SportSlate
from pipeline.util import format_ct, iso_z

LADDERS = {
    "NBA": {
        "points": (10, 15, 20, 25, 30, 35, 40),
        "rebounds": (4, 6, 8, 10, 12, 14),
        "assists": (2, 4, 6, 8, 10, 12),
        "threes": (1, 2, 3, 4, 5),
        "pra": (15, 20, 25, 30, 35, 40, 45, 50),
    },
    "NHL": {
        "sog": (2, 3, 4, 5, 6),
        "points": (1, 2, 3),
        "goals": (1, 2),
        "assists": (1, 2),
    },
    "NFL": {
        "pass_yds": (200, 225, 250, 275, 300, 325),
        "pass_tds": (1, 2, 3),
        "completions": (18, 20, 22, 24, 26, 28),
        "rush_yds": (40, 50, 60, 70, 80, 100),
        "rec_yds": (40, 50, 60, 70, 80, 100),
        "receptions": (3, 4, 5, 6, 7, 8),
    },
}
LADDERS["CFB"] = LADDERS["NFL"]
LABELS = {
    "points": "Points",
    "rebounds": "Rebounds",
    "assists": "Assists",
    "threes": "3PM",
    "pra": "PRA",
    "sog": "Shots",
    "goals": "Goals",
    "pass_yds": "Passing Yards",
    "pass_tds": "Passing TDs",
    "completions": "Completions",
    "rush_yds": "Rushing Yards",
    "rec_yds": "Receiving Yards",
    "receptions": "Receptions",
}
MIN_GAMES = 8
TOP_CAP = 10
TOP_MIN_PROB = 0.48
TOP_MIN_L10 = 0.50
METHOD = (
    "A rung hits when the stat reaches that number. The chance uses the same projection as the props. "
    "Model Odds are that chance after about 4.5% vig. "
    "Last 5, last 10, head-to-head, and season rates skip games with no minutes, and NBA games under 3 minutes. "
    "Top Alt Lines keeps the tightest rung each player still clears, one per player and at most 10 a sport, "
    "then ranks those by hit chance and the last-10 rate. A short last 10 stays off that list."
)


def visible_rungs(mean: float, std: float, rungs: tuple[int, ...] | list[int]) -> list[int]:
    """Rungs that sit near the projection. Distant locks and longshots stay off."""
    if mean <= 0 or not rungs:
        return []
    spread = max(std, 0.01)
    step = min(rungs[index + 1] - rungs[index] for index in range(len(rungs) - 1)) if len(rungs) > 1 else rungs[0]
    low = mean - max(step, 0.85 * spread)
    high = mean + max(step, 1.15 * spread)
    return [int(rung) for rung in rungs if low <= rung <= high]


def milestone_probability(mean: float, std: float, rung: int) -> float:
    """P(stat >= rung) from the prop distribution. 20+ is the over 19.5 chance."""
    return side_probability(mean, max(std, 0.01), rung - 0.5, "OVER")


def hit_counts(logs, stat: str, rung: int) -> tuple[int, int]:
    hits = 0
    played = 0
    for game in logs:
        value = stat_value(game.values, stat)
        if value is None:
            continue
        played += 1
        if value >= rung:
            hits += 1
    return hits, played


def build_milestone_file(slates: list[SportSlate], previous: dict | None, failed_sports: list[str] | tuple[str, ...]) -> dict:
    ladders: list[dict] = []
    rebuilt: set[tuple] = set()
    for slate in slates:
        if slate.sport in failed_sports:
            continue
        rebuilt.add((slate.slate_date.isoformat(), slate.sport))
        for spot in slate.spots:
            ladders.extend(_spot_rungs(slate, spot))
    if previous:
        for row in previous.get("ladders") or []:
            if row.get("sport") in failed_sports and (row.get("slateDate"), row.get("sport")) not in rebuilt:
                ladders.append(row)
    rank_top(ladders)
    ladders.sort(key=lambda row: (row.get("slateDate") or "", row["sport"], row["gameId"], row["team"], row["player"], _stat_order(row), row["rung"]))
    dates = sorted({slate.slate_date for slate in slates if slate.sport not in failed_sports})
    return {
        "slateDate": dates[0].isoformat() if dates else (previous or {}).get("slateDate"),
        "method": METHOD,
        "ladders": ladders,
    }


_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def game_day_ct(row: dict) -> str | None:
    """Central Time date of the row's game, from startTimeUtc or the weekday in startTimeCt."""
    from datetime import date, timedelta

    from pipeline.util import CT, parse_dt

    value = row.get("startTimeUtc")
    if value:
        try:
            return parse_dt(str(value)).astimezone(CT).date().isoformat()
        except ValueError:
            pass
    text = str(row.get("startTimeCt") or "")
    slate = row.get("slateDate")
    if not slate or text[:3] not in _WEEKDAYS:
        return None
    try:
        base = date.fromisoformat(str(slate))
    except ValueError:
        return None
    delta = (_WEEKDAYS.index(text[:3]) - base.weekday() + 3) % 7 - 3
    return (base + timedelta(days=delta)).isoformat()


def is_same_day(row: dict) -> bool:
    """True when the game is played on the row's slate date (Central Time)."""
    day = game_day_ct(row)
    return day is None or day == row.get("slateDate")


def rank_top(rows: list[dict], cap: int = TOP_CAP) -> list[dict]:
    """One rung per player: the tightest one that still clears, then rank those."""
    for row in rows:
        row["topRank"] = None
        row.pop("valueScore", None)
    best: dict[tuple, tuple[float, int, dict]] = {}
    for row in rows:
        if not is_same_day(row):
            continue  # Top Alt Lines only list games played on the slate date.
        played = int(row.get("l10N") or 0)
        hits = int(row.get("l10Hits") or 0)
        if played < MIN_GAMES:
            continue
        rate = hits / played
        prob = float(row.get("prob") or 0)
        if prob < TOP_MIN_PROB or rate < TOP_MIN_L10:
            continue
        key = (row.get("slateDate"), row["sport"], str(row["playerId"]))
        # Lower chance means the higher bar. A 96% lock loses to the player's own 70% rung.
        tight = (prob, -int(row.get("rung") or 0))
        current = best.get(key)
        if current is None or tight < current[:2]:
            best[key] = (prob, -int(row.get("rung") or 0), row)
    chosen: dict[tuple, list[dict]] = {}
    for (slate_date, sport, _player), (_prob, _rung, row) in best.items():
        played = int(row.get("l10N") or 0)
        hits = int(row.get("l10Hits") or 0)
        row["valueScore"] = round(0.55 * float(row["prob"]) + 0.45 * (hits / played), 4)
        chosen.setdefault((slate_date, sport), []).append(row)
    top: list[dict] = []
    for sport, sport_rows in chosen.items():
        sport_rows.sort(key=lambda row: (-float(row["valueScore"]), -float(row["prob"]), int(row["rung"])))
        for rank, row in enumerate(sport_rows[:cap], start=1):
            row["topRank"] = rank
            top.append(row)
    return top


def _spot_rungs(slate: SportSlate, spot: PlayerSpot) -> list[dict]:
    if spot.out or not spot.player or slate.sport not in LADDERS:
        return []
    logs = counting_logs(spot.logs, slate.sport)
    needed = 6 if slate.sport in {"NFL", "CFB"} else MIN_GAMES
    if len(logs) < needed:
        return []
    history = counting_logs(spot.history or spot.logs, slate.sport)
    target = (spot.opponent or "").upper()
    h2h = [game for game in history if (game.opponent or "").upper() == target]
    rest = rest_days(spot.logs, _as_of(slate, spot))
    rows = []
    for stat, rungs in LADDERS[slate.sport].items():
        mean = _mean(slate, spot, logs, stat, rest)
        if mean is None or mean <= 0:
            continue
        std = _std(logs, slate.sport, stat)
        for rung in visible_rungs(mean, std, rungs):
            rows.append(_row(slate, spot, logs, h2h, stat, rung, mean, std))
    return rows


def _mean(slate: SportSlate, spot: PlayerSpot, logs, stat: str, rest) -> float | None:
    if stat == "pra":
        total = 0.0
        for part in ("points", "rebounds", "assists"):
            part_mean = project_mean(logs, part, spot_context(slate, spot, part, rest))
            if part_mean <= 0:
                return None
            total += part_mean
        return total
    return project_mean(logs, stat, spot_context(slate, spot, stat, rest))


def _std(logs, sport: str, stat: str) -> float:
    recent = []
    for game in logs[-10:]:
        value = stat_value(game.values, stat)
        if value is not None:
            recent.append(value)
    floor = _STD_FLOOR.get((sport, stat), 1.0)
    return max(floor, _stdev(recent))


def _row(slate: SportSlate, spot: PlayerSpot, logs, h2h, stat: str, rung: int, mean: float, std: float) -> dict:
    prob = milestone_probability(mean, std, rung)
    price = estimated_american(prob)
    odds = f"+{price}" if price > 0 else str(price)
    l5_hits, l5_n = hit_counts(logs[-5:], stat, rung)
    l10_hits, l10_n = hit_counts(logs[-10:], stat, rung)
    season_hits, season_n = hit_counts(logs, stat, rung)
    h2h_hits, h2h_n = hit_counts(h2h, stat, rung)
    anytime = stat == "goals" and rung == 1
    places = 2 if slate.sport == "NHL" and stat in {"points", "goals", "assists"} else 1
    sentence = (
        f"Projects {mean:.{places}f} {LABELS[stat].lower()}. "
        f"{rung}+ is a {prob:.0%} model chance"
        f"{f', last 10 {l10_hits}/{l10_n}' if l10_n else ''}."
    )
    return {
        "id": f"{slate.slate_date.isoformat()}|{slate.sport}|{spot.player_id}|{stat}|{rung}|milestone",
        "kind": "milestone",
        "sport": slate.sport,
        "slateDate": slate.slate_date.isoformat(),
        "playerId": str(spot.player_id),
        "player": spot.player,
        "position": spot.position,
        "team": spot.team,
        "teamName": spot.team_name,
        "opponent": spot.opponent,
        "opponentName": spot.opponent_name,
        "matchup": f"{spot.team} vs {spot.opponent}" if spot.home or getattr(spot, "neutral", False) else f"{spot.team} @ {spot.opponent}",
        "home": spot.home,
        "gameId": str(spot.game_id),
        "startTimeUtc": iso_z(spot.start),
        "startTimeCt": format_ct(spot.start),
        "stat": stat,
        "statLabel": LABELS[stat],
        "rung": rung,
        "anytime": anytime,
        "direction": "OVER",
        "tier": "milestone",
        "projectionKind": "mean",
        "projection": round(mean, 4),
        "std": round(std, 4),
        "projectionDisplay": f"{mean:.{places}f}",
        "line": rung - 0.5,
        "lineDisplay": f"{rung}+",
        "lineSource": "model",
        "playUpToDisplay": odds,
        "playUpToKind": "odds",
        "priceAmerican": price,
        "oddsSource": "model",
        "oddsDisplay": f"Model Odds {odds}",
        "book": None,
        "prob": round(prob, 4),
        "edgeScore": 0,
        "l5": f"{l5_hits}/{l5_n}" if l5_n else "—",
        "l10": f"{l10_hits}/{l10_n}" if l10_n else "—",
        "l5Hits": l5_hits if l5_n else None,
        "l5N": l5_n or None,
        "l10Hits": l10_hits if l10_n else None,
        "l10N": l10_n or None,
        "h2hHits": h2h_hits if h2h_n else None,
        "h2hN": h2h_n or None,
        "h2hGames": h2h_n,
        "h2hDisplay": f"H2H {h2h_hits}/{h2h_n}" if h2h_n else None,
        "seasonHits": season_hits if season_n else None,
        "seasonN": season_n or None,
        "seasonAvg": round(mean, 3),
        "l5Avg": round(mean, 3),
        "l10Avg": round(mean, 3),
        "sampleGames": len(logs),
        "rationale": [sentence],
        "tags": ["Anytime"] if anytime else [],
        "headshot": spot.headshot,
        "units": 1.0,
        "roiBasis": "model-price",
        "topRank": None,
    }


_PUBLIC_KEYS = (
    "id", "kind", "sport", "slateDate", "playerId", "player", "position", "team", "teamName",
    "opponent", "opponentName", "matchup", "gameId", "startTimeCt", "stat", "statLabel",
    "rung", "anytime", "direction", "tier", "projection", "std", "projectionDisplay", "line", "lineDisplay",
    "playUpToDisplay", "priceAmerican", "oddsSource", "oddsDisplay", "lineLabel", "book", "bookLabel", "bookQuotes", "prob", "l5", "l10",
    "l10Hits", "l10N",
    "h2hDisplay", "seasonHits", "seasonN", "topRank", "injury", "streak", "units", "roiBasis",
)


def public_ladder(row: dict) -> dict:
    """The site file keeps the rung, not the projection essay or a headshot URL."""
    return {key: row[key] for key in _PUBLIC_KEYS if key in row}


def _stat_order(row: dict) -> int:
    order = list(LADDERS.get(row["sport"], {}))
    try:
        return order.index(row["stat"])
    except ValueError:
        return len(order)
