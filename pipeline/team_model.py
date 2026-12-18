"""Team moneyline, spread, total, and the NHL puck line.

Expected points (or goals) are the average of a team's own scoring and what
the opponent allows. When both teams have a pace figure, that average is
scaled by their pace versus the league. A fixed home margin is then added.
A back-to-back trims the tired team's score only when rest is known.

These are model estimates with about 4.5% vig. They are not a sportsbook line.
If scoring is missing, the game publishes no price.
"""

from __future__ import annotations

from pipeline.model import book_half, estimated_american, norm_cdf
from pipeline.types import GameInfo, SportSlate, TeamDefense

NBA_HOME_BUMP = 1.5
NHL_HOME_BUMP = 0.15
NFL_HOME_BUMP = 2.0
NBA_MARGIN_SD = 12.0
NBA_TOTAL_SD = 15.0
NHL_MARGIN_SD = 1.8
NHL_TOTAL_SD = 1.7
NFL_MARGIN_SD = 13.0
NFL_TOTAL_SD = 10.5

METHOD = (
    "Each team's score is the average of its own points (or goals) per game and what the opponent allows. "
    "Pace scales that number when both teams have one. "
    "Home teams get a fixed margin of 3.0 NBA points or 0.30 NHL goals. "
    "NFL home teams get 2.0 points, and the NFL margin and total use a points scale. "
    "A back-to-back trims the tired team when rest is known. "
    "Prices are the model's win chance after about 4.5% vig."
)


def team_rest(slate: SportSlate, abbrev: str) -> int | None:
    dates = [spot.logs[-1].ct_date for spot in slate.spots if spot.team == abbrev and spot.logs]
    if not dates:
        return None
    return (slate.slate_date - max(dates)).days - 1


def project_game(slate: SportSlate, game: GameInfo) -> dict:
    home = slate.defense.get(game.home)
    away = slate.defense.get(game.away)
    return project_match(
        sport=slate.sport,
        home=home,
        away=away,
        home_abbrev=game.home,
        away_abbrev=game.away,
        home_name=game.home_name,
        away_name=game.away_name,
        home_rest=team_rest(slate, game.home),
        away_rest=team_rest(slate, game.away),
        league_pace=slate.league_pace,
        neutral=bool(getattr(game, "neutral", False)),
    )


def project_match(
    *,
    sport: str,
    home: TeamDefense | None,
    away: TeamDefense | None,
    home_abbrev: str,
    away_abbrev: str,
    home_name: str,
    away_name: str,
    home_rest: int | None,
    away_rest: int | None,
    league_pace: float,
    neutral: bool = False,
) -> dict:
    notes: list[str] = []
    missing = [
        name
        for name, row in ((home_name or home_abbrev, home), (away_name or away_abbrev, away))
        if row is None or row.scored_per_game <= 0 or row.allowed_per_game <= 0
    ]
    base = {
        "available": False,
        "method": METHOD,
        "notes": notes,
        "markets": [],
        "home": {"abbrev": home_abbrev, "name": home_name, "projected": None, "restDays": home_rest},
        "away": {"abbrev": away_abbrev, "name": away_name, "projected": None, "restDays": away_rest},
    }
    if missing:
        base["note"] = f"{_join(missing)} scoring is missing, so there is no moneyline, spread, or total."
        base["notes"] = [base["note"]]
        return base
    assert home is not None and away is not None
    pace_note = ""
    pace = 1.0
    if league_pace > 0 and home.pace > 0 and away.pace > 0:
        pace = ((home.pace + away.pace) / 2.0) / league_pace
    else:
        pace_note = "Pace was missing, so the score was not scaled for pace."
        notes.append(pace_note)
    home_score = ((home.scored_per_game + away.allowed_per_game) / 2.0) * pace
    away_score = ((away.scored_per_game + home.allowed_per_game) / 2.0) * pace
    home_score *= _rest_factor(sport, home_rest, home_abbrev, notes)
    away_score *= _rest_factor(sport, away_rest, away_abbrev, notes)
    if sport in {"NFL", "CFB"}:
        bump, margin_sd, total_sd, unit = NFL_HOME_BUMP, NFL_MARGIN_SD, NFL_TOTAL_SD, "points"
        if neutral:
            bump = 0.0
            notes.append("Neutral site, so neither side gets a home bump.")
    elif sport == "NBA":
        bump, margin_sd, total_sd, unit = NBA_HOME_BUMP, NBA_MARGIN_SD, NBA_TOTAL_SD, "points"
    else:
        bump, margin_sd, total_sd, unit = NHL_HOME_BUMP, NHL_MARGIN_SD, NHL_TOTAL_SD, "goals"
    home_score += bump
    away_score -= bump
    if away_score < 0.2:
        away_score = 0.2
    margin = home_score - away_score
    total = home_score + away_score
    markets = _moneyline(home_abbrev, away_abbrev, margin, margin_sd)
    markets.extend(_spread(home_abbrev, away_abbrev, margin, margin_sd, unit))
    markets.extend(_total(total, total_sd, unit))
    if sport == "NHL":
        markets.extend(_puckline(home_abbrev, away_abbrev, margin, margin_sd))
    note = f"Projected {home_abbrev} {home_score:.1f}, {away_abbrev} {away_score:.1f} ({unit})."
    if pace_note:
        note = f"{note} {pace_note}"
    return {
        "available": True,
        "method": METHOD,
        "note": note,
        "notes": notes,
        "margin": round(margin, 2),
        "total": round(total, 2),
        "markets": markets,
        "home": {"abbrev": home_abbrev, "name": home_name, "projected": round(home_score, 2), "restDays": home_rest},
        "away": {"abbrev": away_abbrev, "name": away_name, "projected": round(away_score, 2), "restDays": away_rest},
    }


def _rest_factor(sport: str, rest: int | None, abbrev: str, notes: list[str]) -> float:
    if rest is None:
        notes.append(f"Rest was unknown for {abbrev}, so no rest adjustment was applied.")
        return 1.0
    if sport in {"NFL", "CFB"}:
        if rest <= 3:
            notes.append(f"{abbrev} is on a short week ({rest} days), so its score is trimmed.")
            return 0.985
        if rest >= 6:
            notes.append(f"{abbrev} has {rest} days of rest, so its score gets a small bump.")
            return 1.01
        return 1.0
    if rest <= 0:
        notes.append(f"{abbrev} is on a back-to-back, so its score is trimmed.")
        return 0.975 if sport == "NBA" else 0.97
    if rest >= 2:
        notes.append(f"{abbrev} has {rest} days of rest, so its score gets a small bump.")
        return 1.008 if sport == "NBA" else 1.012
    return 1.0


def _moneyline(home: str, away: str, margin: float, sd: float) -> list[dict]:
    p_home = _tail(margin, sd, 0.0)
    return [
        _price("moneyline", "Moneyline", home, "home", None, margin, p_home),
        _price("moneyline", "Moneyline", away, "away", None, -margin, 1.0 - p_home),
    ]


def _spread(home: str, away: str, margin: float, sd: float, unit: str) -> list[dict]:
    magnitude = book_half(abs(margin))
    home_line = -magnitude if margin >= 0 else magnitude
    cover = _tail(margin, sd, -home_line)
    return [
        _price("spread", "Spread", home, "home", home_line, margin, cover, unit),
        _price("spread", "Spread", away, "away", -home_line, -margin, 1.0 - cover, unit),
    ]


def _total(total: float, sd: float, unit: str) -> list[dict]:
    line = book_half(total)
    over = _tail(total, sd, line)
    return [
        _price("total", "Total", None, "over", line, total, over, unit),
        _price("total", "Total", None, "under", line, total, 1.0 - over, unit),
    ]


def _puckline(home: str, away: str, margin: float, sd: float) -> list[dict]:
    cover = _tail(margin, sd, 1.5)
    return [
        _price("puckline", "Puck line", home, "home", -1.5, margin, cover, "goals"),
        _price("puckline", "Puck line", away, "away", 1.5, -margin, 1.0 - cover, "goals"),
    ]


def _tail(mean: float, sd: float, line: float) -> float:
    if sd <= 0:
        return 0.5
    return max(0.02, min(0.98, 1.0 - norm_cdf((line - mean) / sd)))


def _price(kind: str, label: str, team: str | None, side: str, line: float | None, projection: float, prob: float, unit: str = "") -> dict:
    number = estimated_american(prob)
    text = f"{line:+.1f}" if line is not None and kind != "total" else (f"{line:.1f}" if line is not None else None)
    return {
        "kind": kind,
        "label": label,
        "team": team,
        "side": side,
        "line": line,
        "lineDisplay": text,
        "projection": round(projection, 2),
        "prob": round(prob, 4),
        "priceAmerican": number,
        "oddsDisplay": f"Est. {number:+d}",
        "oddsSource": "model",
        "unit": unit,
    }


def _join(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{names[0]} and {names[1]}"
