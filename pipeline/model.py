"""Transparent projection math.

The live mean blends recent per-minute production with expected minutes, then
applies venue, opponent, rest, and teammate-absence adjustments. The benchmark
line is the season pace with the same venue and opponent adjustments, snapped
to a half point. Recent form, rest, and injuries are what create the edge.
No sportsbook number is invented here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pipeline.types import Eval, LogGame
from pipeline.util import clamp, minutes_count

NBA_STATS = ("points", "rebounds", "assists", "threes")
NHL_STATS = ("points", "goals", "assists", "sog")
NFL_QB = ("pass_yds", "pass_tds", "completions", "rush_yds")
NFL_RB = ("rush_yds", "receptions", "rec_yds")
NFL_REC = ("rec_yds", "receptions")

STAT_LABELS = {
    "points": "Points",
    "rebounds": "Rebounds",
    "assists": "Assists",
    "threes": "3-Pointers",
    "goals": "Goals",
    "sog": "Shots on Goal",
    "double_double": "Double-Double",
    "pra": "PRA",
    "pr": "PR",
    "pa": "PA",
    "ra": "RA",
    "steals": "Steals",
    "blocks": "Blocks",
    "saves": "Saves",
    "pass_yds": "Passing Yards",
    "pass_tds": "Passing TDs",
    "completions": "Completions",
    "rush_yds": "Rushing Yards",
    "rec_yds": "Receiving Yards",
    "receptions": "Receptions",
    "anytime_td": "Anytime TD",
    "two_td": "2+ TDs",
    "td_total": "Touchdowns",
}

MIN_EDGE = {
    ("NBA", "points"): 1.35,
    ("NBA", "rebounds"): 0.75,
    ("NBA", "assists"): 0.65,
    ("NBA", "threes"): 0.40,
    ("NHL", "points"): 0.14,
    ("NHL", "goals"): 0.08,
    ("NHL", "assists"): 0.10,
    ("NHL", "sog"): 0.45,
    ("NBA", "pra"): 2.0,
    ("NBA", "pr"): 1.6,
    ("NBA", "pa"): 1.5,
    ("NBA", "ra"): 1.0,
    ("NBA", "steals"): 0.35,
    ("NBA", "blocks"): 0.30,
    ("NHL", "saves"): 2.0,
    ("NFL", "pass_yds"): 12.0,
    ("NFL", "pass_tds"): 0.25,
    ("NFL", "completions"): 1.0,
    ("NFL", "rush_yds"): 6.0,
    ("NFL", "rec_yds"): 6.0,
    ("NFL", "receptions"): 0.6,
    ("NFL", "td_total"): 0.15,
}

_STD_FLOOR = {
    ("NBA", "points"): 4.0,
    ("NBA", "rebounds"): 1.8,
    ("NBA", "assists"): 1.4,
    ("NBA", "threes"): 0.8,
    ("NBA", "pra"): 6.0,
    ("NBA", "pr"): 5.0,
    ("NBA", "pa"): 4.5,
    ("NBA", "ra"): 2.2,
    ("NBA", "steals"): 0.6,
    ("NBA", "blocks"): 0.55,
    ("NHL", "saves"): 3.0,
    ("NHL", "points"): 0.55,
    ("NHL", "goals"): 0.32,
    ("NHL", "assists"): 0.45,
    ("NHL", "sog"): 0.90,
    ("NBA", "double_double"): 0.35,
    ("NFL", "pass_yds"): 35.0,
    ("NFL", "pass_tds"): 0.7,
    ("NFL", "completions"): 3.0,
    ("NFL", "rush_yds"): 12.0,
    ("NFL", "rec_yds"): 15.0,
    ("NFL", "receptions"): 1.2,
    ("NFL", "td_total"): 0.45,
    ("NFL", "anytime_td"): 0.35,
    ("NFL", "two_td"): 0.3,
}


def min_sample(sport: str) -> int:
    """Football weeks are shorter samples than an NBA or NHL month."""
    return 6 if _football(sport) else 8


def prop_stats(sport: str, position: str) -> tuple[str, ...]:
    if sport == "NBA":
        return NBA_STATS
    if sport == "NHL":
        return NHL_STATS
    if not _football(sport):
        return ()
    pos = (position or "").upper().split("-")[0].split("/")[0]
    if pos == "QB":
        return NFL_QB
    if pos == "RB":
        return NFL_RB
    if pos in {"WR", "TE"}:
        return NFL_REC
    return ()


@dataclass
class SpotContext:
    sport: str
    home: bool
    rest_days: int | None
    opp_factor: float = 1.0
    injury_factor: float = 1.0
    opponent: str = ""
    h2h_logs: list[LogGame] | None = None
    neutral: bool = False


def _football(sport: str) -> bool:
    return sport in {"NFL", "CFB"}


def _bound(table: dict, sport: str, stat: str) -> float:
    if (sport, stat) in table:
        return table[(sport, stat)]
    if sport == "CFB" and ("NFL", stat) in table:
        return table[("NFL", stat)]
    raise KeyError((sport, stat))


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def american_to_implied(odds: int) -> float:
    if odds < 0:
        price = abs(odds)
        return price / (price + 100.0)
    return 100.0 / (odds + 100.0)


def implied_to_american(probability: float) -> int:
    q = min(0.95, max(0.04, probability))
    if q >= 0.5:
        return int(round(-100.0 * q / (1.0 - q)))
    return int(round(100.0 * (1.0 - q) / q))


# Proportional hold near a standard -110/-110 market (about 4.5% vig).
BOOK_VIG = 0.045


def estimated_american(probability: float) -> int:
    """American price after about 4.5% vig. A coin flip lands near -110.

    This is a model estimate for display and parlays, not a sportsbook quote.
    """
    p = min(0.93, max(0.05, float(probability)))
    implied = min(0.95, p * (1.0 + BOOK_VIG))
    return implied_to_american(implied)


def price_is_playable(book_odds: int, play_up_to: int) -> bool:
    """American odds increase as the payout gets better for the bettor."""
    return book_odds >= play_up_to


def profit_units(status: str, units: float, american: int) -> float:
    if status in {"PUSH", "VOID", "PENDING"}:
        return 0.0
    if status == "LOSS":
        return -units
    if status == "WIN":
        if american < 0:
            return units * (100.0 / abs(american))
        return units * (american / 100.0)
    return 0.0


def book_half(value: float) -> float:
    """Half point at the floor of a pace number. 23.8 → 23.5, 24.0 → 24.5."""
    if value <= 0:
        return 0.5
    return math.floor(value) + 0.5


def play_up_to_line(mean: float, min_edge: float, direction: str) -> float:
    if direction == "OVER":
        raw = mean - min_edge
        snapped = math.floor(raw * 2.0) / 2.0
        if abs(snapped - round(snapped)) < 1e-9:
            snapped -= 0.5
        return snapped
    raw = mean + min_edge
    snapped = math.ceil(raw * 2.0) / 2.0
    if abs(snapped - round(snapped)) < 1e-9:
        snapped += 0.5
    return snapped


def _avg(logs: list[LogGame], stat: str) -> float:
    if not logs:
        return 0.0
    return sum(game.values.get(stat, 0.0) for game in logs) / len(logs)


def _minutes(logs: list[LogGame]) -> float:
    if not logs:
        return 0.0
    return sum(game.minutes for game in logs) / len(logs)


def _per_minute(logs: list[LogGame], stat: str) -> float:
    minutes = sum(game.minutes for game in logs)
    if minutes <= 0:
        return 0.0
    return sum(game.values.get(stat, 0.0) for game in logs) / minutes


def _stdev(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    var = sum((value - mean) ** 2 for value in values) / (n - 1)
    return math.sqrt(var)


def venue_factor(logs: list[LogGame], stat: str, home: bool, sport: str) -> float:
    home_logs = [game for game in logs if game.home]
    away_logs = [game for game in logs if not game.home]
    if len(home_logs) >= 4 and len(away_logs) >= 4:
        home_avg = _avg(home_logs, stat)
        away_avg = _avg(away_logs, stat)
        if home_avg > 0 and away_avg > 0:
            ratio = (home_avg / away_avg) if home else (away_avg / home_avg)
            ratio = clamp(ratio, 0.90, 1.10)
            return 1.0 + (ratio - 1.0) * 0.5
    if sport == "NBA":
        return 1.012 if home else 0.990
    if _football(sport):
        return 1.008 if home else 0.992
    return 1.020 if home else 0.985


def counting_logs(logs: list[LogGame], sport: str = "") -> list[LogGame]:
    """Drop games that did not really play. See minutes_count."""
    return [game for game in logs if minutes_count(game.minutes, sport)]


def project_mean(logs: list[LogGame], stat: str, ctx: SpotContext) -> float:
    logs = counting_logs(logs, ctx.sport)
    if len(logs) < 5:
        return 0.0
    recent = logs[-5:]
    rate = 0.62 * _per_minute(recent, stat) + 0.38 * _per_minute(logs, stat)
    expected_minutes = 0.65 * _minutes(recent) + 0.35 * _minutes(logs)
    if _football(ctx.sport):
        if ctx.rest_days is not None and ctx.rest_days <= 3:
            expected_minutes *= 0.985
        elif ctx.rest_days is not None and ctx.rest_days >= 6:
            expected_minutes *= 1.01
    elif ctx.rest_days is not None and ctx.rest_days <= 0:
        expected_minutes *= 0.96 if ctx.sport == "NBA" else 0.94
    elif ctx.rest_days is not None and ctx.rest_days >= 2:
        expected_minutes *= 1.012 if ctx.sport == "NBA" else 1.018
    mean = rate * expected_minutes
    if not ctx.neutral:
        mean *= venue_factor(logs, stat, ctx.home, ctx.sport)
    mean *= ctx.opp_factor
    mean *= ctx.injury_factor
    if ctx.opponent:
        h2h = counting_logs(ctx.h2h_logs if ctx.h2h_logs is not None else logs, ctx.sport)
        mean *= h2h_factor(h2h, stat, ctx.opponent)
    if ctx.sport == "NHL" and ctx.rest_days is not None and ctx.rest_days <= 0:
        mean *= 0.97
    season_avg = _avg(logs, stat)
    if season_avg > 0:
        mean = min(mean, season_avg * 2.25 + 1.0)
    return max(0.0, mean)


def h2h_games(logs: list[LogGame], opponent: str) -> list[LogGame]:
    target = opponent.upper()
    return [game for game in logs if (game.opponent or "").upper() == target]


def h2h_factor(logs: list[LogGame], stat: str, opponent: str) -> float:
    """Move the mean at most 4% when the player has faced this opponent twice."""
    meetings = h2h_games(logs, opponent)
    if len(meetings) < 2:
        return 1.0
    baseline = _avg(logs, stat)
    if baseline <= 0:
        return 1.0
    return clamp(_avg(meetings, stat) / baseline, 0.96, 1.04)


def h2h_summary(
    logs: list[LogGame],
    stat: str,
    opponent: str,
    line: float,
    direction: str,
    sport: str = "",
) -> dict:
    meetings = h2h_games(counting_logs(logs, sport), opponent)
    games = len(meetings)
    if games == 0:
        return {"h2hGames": 0, "h2hHits": 0, "h2hAvg": None, "h2hOpponent": opponent}
    hits, _total = _hits(meetings, stat, line, direction)
    return {
        "h2hGames": games,
        "h2hHits": hits,
        "h2hAvg": round(_avg(meetings, stat), 2),
        "h2hOpponent": opponent,
    }


def slow_mean(logs: list[LogGame], stat: str, ctx: SpotContext) -> float:
    """Season pace with venue and opponent only. Form, rest, and injuries stay out."""
    logs = counting_logs(logs, ctx.sport)
    if not logs:
        return 0.0
    mean = _avg(logs, stat)
    mean *= venue_factor(logs, stat, ctx.home, ctx.sport)
    mean *= ctx.opp_factor
    return max(0.0, mean)


def side_probability(mean: float, std: float, line: float, direction: str) -> float:
    if std <= 1e-6:
        over = 1.0 if mean > line else 0.0
    else:
        over = 1.0 - norm_cdf((line - mean) / std)
    over = clamp(over, 0.01, 0.99)
    return over if direction == "OVER" else 1.0 - over


def _hits(logs: list[LogGame], stat: str, line: float, direction: str) -> tuple[int, int]:
    hits = 0
    for game in logs:
        value = game.values.get(stat, 0.0)
        won = value > line if direction == "OVER" else value < line
        if won:
            hits += 1
    return hits, len(logs)


def finish_eval(
    logs: list[LogGame],
    stat: str,
    sport: str,
    ctx: SpotContext,
    *,
    line: float | None = None,
) -> Eval | None:
    logs = counting_logs(logs, sport)
    if len(logs) < min_sample(sport):
        return None
    mean = project_mean(logs, stat, ctx)
    slow = slow_mean(logs, stat, ctx)
    benchmark = book_half(slow) if line is None else line
    min_edge = _bound(MIN_EDGE, sport, stat)
    edge = mean - benchmark
    if edge >= min_edge:
        direction: str | None = "OVER"
    elif -edge >= min_edge:
        direction = "UNDER"
    else:
        direction = None
    if (
        direction == "UNDER"
        and sport == "NHL"
        and stat in {"goals", "points", "assists"}
        and benchmark <= 0.5
    ):
        direction = None
    recent_values = [game.values.get(stat, 0.0) for game in logs[-10:]]
    std = max(_bound(_STD_FLOOR, sport, stat), _stdev(recent_values))
    if direction is None:
        # Score the closer side so callers can still inspect the number.
        direction_for_prob = "OVER" if edge >= 0 else "UNDER"
        prob = side_probability(mean, std, benchmark, direction_for_prob)
        hits_l5 = (0, min(5, len(logs)))
        hits_l10 = (0, min(10, len(logs)))
        score = 0
        play = book_half(mean)
    else:
        prob = side_probability(mean, std, benchmark, direction)
        hits_l5 = _hits(logs[-5:], stat, benchmark, direction)
        hits_l10 = _hits(logs[-10:], stat, benchmark, direction)
        score = _score(logs, mean, benchmark, std, hits_l10)
        play = play_up_to_line(mean, min_edge, direction)
    return Eval(
        mean=mean,
        slow=slow,
        line=benchmark,
        direction=direction,
        edge=edge,
        std=std,
        prob=prob,
        score=score,
        season_avg=_avg(logs, stat),
        l5_avg=_avg(logs[-5:], stat),
        l10_avg=_avg(logs[-10:], stat),
        l5_hits=hits_l5[0],
        l5_n=hits_l5[1],
        l10_hits=hits_l10[0],
        l10_n=hits_l10[1],
        sample=len(logs),
        play_up_to=play,
        min_edge=min_edge,
    )


def _score(
    logs: list[LogGame],
    mean: float,
    line: float,
    std: float,
    hits_l10: tuple[int, int],
) -> int:
    edge_z = abs(mean - line) / std if std else 0.0
    hit = hits_l10[0] / hits_l10[1] if hits_l10[1] else 0.0
    minutes = [game.minutes for game in logs[-10:]]
    minute_mean = sum(minutes) / len(minutes) if minutes else 0.0
    cv = (_stdev(minutes) / minute_mean) if minute_mean else 1.0
    stability = 1.0 - clamp(cv, 0.0, 1.0)
    sample = clamp(len(logs) / 15.0, 0.0, 1.0)
    raw = (
        0.40 * clamp(edge_z / 1.15, 0.0, 1.0)
        + 0.35 * hit
        + 0.15 * stability
        + 0.10 * sample
    )
    return int(round(100 * raw))


def market_relevant(ev: Eval, sport: str, stat: str) -> bool:
    """Drop props books rarely hang and low-volume unders that are easy to clear.

    A player averaging one three does not get an "under 1.5 threes" card.
    """
    if ev.direction is None:
        return False
    if sport == "NBA":
        floors = {"points": 12.0, "rebounds": 4.5, "assists": 3.0, "threes": 1.8}
        floor = floors.get(stat, 0.0)
        if stat in floors and ev.season_avg < floor and ev.mean < floor:
            return False
        line_floor = {"points": 9.5, "rebounds": 4.5, "assists": 2.5, "threes": 1.5}
        if stat in line_floor and ev.line + 1e-9 < line_floor[stat]:
            return False
        if ev.direction == "UNDER":
            minimums = {"points": 12.5, "rebounds": 4.5, "assists": 3.5, "threes": 2.5}
            if ev.line < minimums.get(stat, 0.0):
                return False
        return True
    if _football(sport):
        floors = {
            "pass_yds": 150.0,
            "pass_tds": 0.6,
            "completions": 12.0,
            "rush_yds": 25.0,
            "rec_yds": 25.0,
            "receptions": 2.0,
        }
        floor = floors.get(stat, 0.0)
        if floor and ev.season_avg < floor and ev.mean < floor:
            return False
        if stat == "pass_tds" and ev.direction == "UNDER" and ev.line <= 0.5:
            return False
        if stat == "receptions" and ev.direction == "UNDER" and ev.line <= 1.5 and ev.season_avg < 3:
            return False
        return True
    if stat == "sog" and ev.season_avg < 1.8 and ev.mean < 2.0:
        return False
    if stat == "sog" and ev.direction == "UNDER" and ev.line <= 1.5:
        return False
    if stat in {"points", "assists", "goals"} and ev.direction == "UNDER" and ev.season_avg < 0.85 and ev.line <= 1.5:
        return False
    return True


def passes_main_gates(ev: Eval, sport: str, stat: str) -> bool:
    if ev.direction is None:
        return False
    if not market_relevant(ev, sport, stat):
        return False
    if ev.sample < min_sample(sport) or ev.l10_n < 5 or ev.l5_n < 4:
        return False
    if abs(ev.edge) + 1e-9 < _bound(MIN_EDGE, sport, stat):
        return False
    if ev.l10_n and (ev.l10_hits / ev.l10_n) < 0.50:
        return False
    if ev.prob < 0.56:
        return False
    if ev.score < 58:
        return False
    return True


def prob_at_least(mean: float, std: float, threshold: float) -> float:
    std = max(std, 0.5)
    return clamp(1.0 - norm_cdf((threshold - 0.5 - mean) / std), 0.0, 1.0)


def double_double_probability(points: float, rebounds: float, assists: float) -> float:
    """P(two of three categories reach 10), treating the three as independent."""
    pair = points * rebounds + points * assists + rebounds * assists
    triple = points * rebounds * assists
    return clamp(pair - 2.0 * triple, 0.0, 1.0)


def is_double_double(values: dict[str, float]) -> bool:
    cats = 0
    if values.get("points", 0.0) >= 10:
        cats += 1
    if values.get("rebounds", 0.0) >= 10:
        cats += 1
    if values.get("assists", 0.0) >= 10:
        cats += 1
    return cats >= 2


def poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam**k) / math.factorial(k)


def poisson_at_least(k: int, lam: float) -> float:
    if k <= 0:
        return 1.0
    prob = 0.0
    for i in range(k):
        prob += poisson_pmf(i, lam)
    return clamp(1.0 - prob, 0.0, 1.0)


def rate(logs: list[LogGame], predicate) -> float:
    if not logs:
        return 0.0
    return sum(1 for game in logs if predicate(game)) / len(logs)


def opp_factor(sport: str, stat: str, allowed: float, league_allowed: float, pace: float, league_pace: float, shots_against: float | None, league_shots: float | None) -> float:
    if league_allowed <= 0 or allowed <= 0:
        return 1.0
    defense_ratio = allowed / league_allowed
    pace_ratio = (pace / league_pace) if league_pace else 1.0
    if sport == "NBA":
        raw = defense_ratio if stat == "points" else (0.55 * defense_ratio + 0.45 * pace_ratio)
        factor = 1.0 + (raw - 1.0) * 0.70
        return clamp(factor, 0.92, 1.08)
    if _football(sport):
        raw = 0.75 * defense_ratio + 0.25 * pace_ratio
        factor = 1.0 + (raw - 1.0) * 0.65
        return clamp(factor, 0.90, 1.10)
    if stat == "sog" and shots_against and league_shots:
        raw = shots_against / league_shots
        factor = 1.0 + (raw - 1.0) * 0.75
        return clamp(factor, 0.90, 1.10)
    weight = 0.80 if stat == "goals" else 0.65
    factor = 1.0 + (defense_ratio - 1.0) * weight
    return clamp(factor, 0.90, 1.10)


def injury_factor(sport: str, stat: str, missing_usage: float) -> float:
    """missing_usage is the sum of out teammates' season scoring rates above a cutoff."""
    if missing_usage <= 0:
        return 1.0
    if _football(sport):
        return 1.0 + min(0.05, 0.0004 * missing_usage)
    if sport == "NBA":
        bump = min(0.06, 0.0022 * missing_usage)
        if stat == "rebounds":
            bump *= 0.35
        if stat in {"double_double"}:
            bump *= 0.50
        return 1.0 + bump
    bump = min(0.05, 0.04 * missing_usage)
    if stat == "sog":
        bump *= 0.40
    return 1.0 + bump


def longshot_score(probability: float, l10_hits: int, l10_n: int) -> int:
    hit = (l10_hits / l10_n) if l10_n else 0.0
    raw = 0.65 * clamp(probability / 0.42, 0.0, 1.0) + 0.35 * hit
    return int(round(100 * raw))


def rest_days(logs: list[LogGame], slate_date) -> int | None:
    if not logs:
        return None
    return (slate_date - logs[-1].ct_date).days - 1
