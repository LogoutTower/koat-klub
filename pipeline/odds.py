"""Optional FanDuel props via The Odds API.

When ODDS_API_KEY is unset this module is never called. When it is set, a
failure falls back to model benchmark lines instead of crashing the board.
"""

from __future__ import annotations

import os
from datetime import date, datetime

from pipeline.model import american_to_implied
from pipeline.util import CT, HttpClient, fold_name, parse_dt

ODDS_HOST = "https://api.the-odds-api.com/v4/sports"
NBA_MARKETS = "player_points,player_rebounds,player_assists,player_threes,player_double_double"
NHL_MARKETS = "player_points,player_goals,player_assists,player_shots_on_goal,player_goal_scorer_anytime"

MARKET_STAT = {
    "player_points": "points",
    "player_rebounds": "rebounds",
    "player_assists": "assists",
    "player_threes": "threes",
    "player_double_double": "double_double",
    "player_goals": "goals",
    "player_shots_on_goal": "sog",
    "player_goal_scorer_anytime": "anytime_goal",
}


def odds_key() -> str:
    return os.environ.get("ODDS_API_KEY", "").strip()


def fetch_odds(client: HttpClient, slate: date) -> dict:
    key = odds_key()
    if not key:
        return {"enabled": False, "offers": []}
    offers: list[dict] = []
    errors: list[str] = []
    for sport_key, markets, sport in (
        ("basketball_nba", NBA_MARKETS, "NBA"),
        ("icehockey_nhl", NHL_MARKETS, "NHL"),
    ):
        try:
            events = client.get_json(
                f"{ODDS_HOST}/{sport_key}/events?apiKey={key}&dateFormat=iso",
                ttl=600,
            )
        except Exception as error:  # noqa: BLE001
            errors.append(f"{sport} events: {error}")
            continue
        for event in events if isinstance(events, list) else []:
            try:
                start = parse_dt(event["commence_time"])
            except (KeyError, ValueError):
                continue
            if start.astimezone(CT).date() != slate:
                continue
            event_id = event.get("id")
            if not event_id:
                continue
            url = (
                f"{ODDS_HOST}/{sport_key}/events/{event_id}/odds"
                f"?apiKey={key}&regions=us&bookmakers=fanduel"
                f"&markets={markets}&oddsFormat=american&dateFormat=iso"
            )
            try:
                detail = client.get_json(url, ttl=600)
            except Exception as error:  # noqa: BLE001
                errors.append(f"{sport} {event_id}: {error}")
                continue
            offers.extend(_offers_from_event(detail, sport, start))
    return {"enabled": True, "offers": offers, "errors": errors, "count": len(offers)}


def _offers_from_event(event: dict, sport: str, start: datetime) -> list[dict]:
    home = event.get("home_team") or ""
    away = event.get("away_team") or ""
    rows: list[dict] = []
    for book in event.get("bookmakers") or []:
        if book.get("key") != "fanduel":
            continue
        for market in book.get("markets") or []:
            stat = MARKET_STAT.get(market.get("key") or "")
            if not stat:
                continue
            grouped: dict[tuple, dict] = {}
            for outcome in market.get("outcomes") or []:
                player = outcome.get("description") or ""
                if not player:
                    continue
                side = (outcome.get("name") or "").lower()
                point = outcome.get("point")
                price = outcome.get("price")
                if price is None:
                    continue
                key = (fold_name(player), point if point is not None else side)
                slot = grouped.setdefault(
                    key,
                    {
                        "sport": sport,
                        "stat": stat,
                        "player": player,
                        "nameKey": fold_name(player),
                        "point": point,
                        "overPrice": None,
                        "underPrice": None,
                        "yesPrice": None,
                        "home": home,
                        "away": away,
                        "start": start,
                    },
                )
                if side == "over":
                    slot["overPrice"] = int(price)
                    slot["point"] = point
                elif side == "under":
                    slot["underPrice"] = int(price)
                    slot["point"] = point
                elif side in {"yes", "over"} or stat == "anytime_goal":
                    slot["yesPrice"] = int(price)
            rows.extend(grouped.values())
    return rows


def match_offer(offers: list[dict], *, sport: str, stat: str, player: str, team_name: str, mean: float | None) -> dict | None:
    name_key = fold_name(player)
    team_key = fold_name(team_name)
    pool = [
        offer
        for offer in offers
        if offer["sport"] == sport and offer["stat"] == stat and offer["nameKey"] == name_key
    ]
    if team_key:
        same_team = [
            offer
            for offer in pool
            if team_key in fold_name(offer.get("home") or "") or team_key in fold_name(offer.get("away") or "")
        ]
        if same_team:
            pool = same_team
    if not pool:
        return None
    if mean is None:
        return pool[0]
    numbered = [offer for offer in pool if offer.get("point") is not None]
    if not numbered:
        return pool[0]
    return min(numbered, key=lambda offer: abs(float(offer["point"]) - mean))


def book_side_price(offer: dict, direction: str) -> int | None:
    if offer.get("stat") in {"anytime_goal", "double_double"} and offer.get("yesPrice") is not None:
        return int(offer["yesPrice"])
    if direction == "OVER":
        price = offer.get("overPrice")
    else:
        price = offer.get("underPrice")
    if price is None and offer.get("yesPrice") is not None and direction == "OVER":
        return int(offer["yesPrice"])
    return int(price) if price is not None else None


def implied_edge(probability: float, american: int, margin: float = 0.06) -> bool:
    return american_to_implied(american) <= probability - margin
