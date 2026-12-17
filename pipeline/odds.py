"""Optional multi-book props via The Odds API.

When ODDS_API_KEY is unset this module returns no offers and the board keeps
model estimates. A set key asks for several US books in one request per game.
Live calls are capped at two refreshes per Central day, responses are reused
for 20 hours, and a low remaining-credit header stops further calls. A failed
request falls back to model lines instead of crashing the board.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from urllib.error import HTTPError

from pipeline.model import american_to_implied
from pipeline.util import CT, HttpClient, fold_name, now_ct, parse_dt

ODDS_TTL = 20 * 3600
DAILY_REFRESHES = 2
CREDIT_FLOOR = 40

# Caesars is still williamhill_us. espnbet is the former ESPN BET key.
BOOKS = {
    "fanduel": "FanDuel",
    "draftkings": "DraftKings",
    "betmgm": "BetMGM",
    "williamhill_us": "Caesars",
    "fanatics": "Fanatics",
    "bet365": "bet365",
    "espnbet": "ESPN BET",
}
FREE_BOOKS = ("fanduel", "draftkings", "betmgm", "espnbet")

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


def book_label(key: str | None) -> str:
    if not key or key in {"model", "book"}:
        return "Model"
    return BOOKS.get(key, key)


def fetch_odds(client: HttpClient, slate: date) -> dict:
    key = odds_key()
    if not key:
        return {
            "enabled": False,
            "offers": [],
            "books": [],
            "note": "No odds key. Cards use model estimates.",
        }
    offers: list[dict] = []
    errors: list[str] = []
    networked = False
    remaining: int | None = None
    allow_network = _allow_refresh(client)
    for sport_key, markets, sport in (
        ("basketball_nba", NBA_MARKETS, "NBA"),
        ("icehockey_nhl", NHL_MARKETS, "NHL"),
    ):
        events_url = f"{ODDS_HOST}/{sport_key}/events?apiKey={key}&dateFormat=iso"
        try:
            events, meta = _get(client, events_url, allow_network)
        except Exception as error:  # noqa: BLE001
            errors.append(f"{sport} events: {_public_error(error)}")
            continue
        networked = networked or not meta.get("cached")
        remaining = meta.get("remaining") if meta.get("remaining") is not None else remaining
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
            try:
                detail, meta = _event_odds(client, sport_key, event_id, markets, key, allow_network)
            except Exception as error:  # noqa: BLE001
                errors.append(f"{sport} {event_id}: {_public_error(error)}")
                continue
            networked = networked or not meta.get("cached")
            remaining = meta.get("remaining") if meta.get("remaining") is not None else remaining
            if isinstance(detail, dict):
                offers.extend(_offers_from_event(detail, sport, start))
            if remaining is not None and remaining < CREDIT_FLOOR:
                errors.append("Stopped the odds pull early so the free monthly plan is not exhausted.")
                allow_network = False
    if networked:
        _mark_refresh(client, remaining)
    note = _note(allow_network, networked, remaining, errors)
    return {
        "enabled": bool(offers),
        "offers": offers,
        "errors": errors,
        "count": len(offers),
        "books": sorted({offer.get("book") for offer in offers if offer.get("book")}),
        "note": note,
        "remaining": remaining,
    }


def _event_odds(client: HttpClient, sport_key: str, event_id: str, markets: str, key: str, allow_network: bool):
    full = _odds_url(sport_key, event_id, markets, key, list(BOOKS))
    try:
        return _get(client, full, allow_network)
    except HTTPError as error:
        if error.code not in {400, 401, 403, 422}:
            raise
        fallback = _odds_url(sport_key, event_id, markets, key, list(FREE_BOOKS))
        return _get(client, fallback, allow_network)


def _odds_url(sport_key: str, event_id: str, markets: str, key: str, books: list[str]) -> str:
    listed = ",".join(books)
    return (
        f"{ODDS_HOST}/{sport_key}/events/{event_id}/odds"
        f"?apiKey={key}&bookmakers={listed}"
        f"&markets={markets}&oddsFormat=american&dateFormat=iso"
    )


def _get(client: HttpClient, url: str, allow_network: bool):
    if not allow_network:
        cached = client.peek(url, ODDS_TTL)
        if cached is None:
            raise RuntimeError("odds refresh already used today's two live pulls")
        return cached, {"cached": True, "remaining": None, "cost": 0}
    return client.get_observed(url, ttl=ODDS_TTL)


def _budget_path(client: HttpClient):
    return client.cache_dir / "odds-budget.json"


def _allow_refresh(client: HttpClient) -> bool:
    path = _budget_path(client)
    today = now_ct().date().isoformat()
    month = today[:7]
    data = _read_budget(path)
    if data.get("haltMonth") == month:
        return False
    if data.get("day") == today and int(data.get("fetches") or 0) >= DAILY_REFRESHES:
        return False
    return True


def _mark_refresh(client: HttpClient, remaining: int | None) -> None:
    path = _budget_path(client)
    today = now_ct().date().isoformat()
    data = _read_budget(path)
    if data.get("day") != today:
        data = {"day": today, "fetches": 0}
    data["day"] = today
    data["fetches"] = int(data.get("fetches") or 0) + 1
    data["remaining"] = remaining
    if remaining is not None and remaining < CREDIT_FLOOR:
        data["haltMonth"] = today[:7]
    path.write_text(json.dumps(data))


def _read_budget(path) -> dict:
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _note(allow_network: bool, networked: bool, remaining: int | None, errors: list[str]) -> str:
    if not allow_network and not networked:
        return "Odds already refreshed twice today. Cards keep the saved book lines, or model estimates when a line was not saved."
    if remaining is not None and remaining < CREDIT_FLOOR:
        return f"Odds credits are down to {remaining}. Further live pulls are paused so the free monthly plan is not exhausted."
    if errors and not networked:
        return "Some book lines could not be read. Missing props stay on model estimates."
    return "Book lines come from one multi-book request per game, at most twice per day."


def _public_error(error: Exception) -> str:
    text = str(error)
    if "apiKey=" in text:
        text = text.split("apiKey=", 1)[0] + "apiKey=redacted"
    return text[:180]


def _offers_from_event(event: dict, sport: str, start: datetime) -> list[dict]:
    home = event.get("home_team") or ""
    away = event.get("away_team") or ""
    rows: list[dict] = []
    for book in event.get("bookmakers") or []:
        book_key = book.get("key") or ""
        if book_key not in BOOKS:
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
                        "book": book_key,
                        "bookLabel": BOOKS.get(book_key, book_key),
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


def related_offers(offers: list[dict], *, sport: str, stat: str, player: str, team_name: str) -> list[dict]:
    name_key = fold_name(player)
    team_key = fold_name(team_name)
    pool = [
        offer
        for offer in offers
        if offer.get("sport") == sport and offer.get("stat") == stat and offer.get("nameKey") == name_key
    ]
    if team_key:
        same_team = [
            offer
            for offer in pool
            if team_key in fold_name(offer.get("home") or "") or team_key in fold_name(offer.get("away") or "")
        ]
        if same_team:
            pool = same_team
    return pool


def best_number(offers: list[dict], direction: str) -> dict | None:
    """Most favorable line for this side, then the best American price.

    An over wants the lower number. An under wants the higher number.
    A higher American price is always better for the bettor.
    """
    usable = []
    for offer in offers:
        if offer.get("point") is None or book_side_price(offer, direction) is None:
            continue
        usable.append(offer)
    if not usable:
        return None

    def sort_key(offer: dict) -> tuple:
        point = float(offer["point"])
        price = book_side_price(offer, direction) or 0
        point_key = point if direction == "OVER" else -point
        return (point_key, -price)

    return min(usable, key=sort_key)


def best_price(offers: list[dict], direction: str) -> dict | None:
    usable = [(offer, book_side_price(offer, direction)) for offer in offers]
    usable = [(offer, price) for offer, price in usable if price is not None]
    if not usable:
        return None
    return max(usable, key=lambda item: item[1])[0]


def book_rows(offers: list[dict], direction: str) -> list[dict]:
    rows = []
    seen: set[tuple] = set()
    for offer in offers:
        price = book_side_price(offer, direction)
        point = offer.get("point")
        if price is None:
            continue
        book = offer.get("book") or "book"
        key = (book, point)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "book": book,
                "label": offer.get("bookLabel") or book_label(book),
                "line": point,
                "lineDisplay": f"{float(point):.1f}" if isinstance(point, (int, float)) else None,
                "price": int(price),
            }
        )
    rows.sort(key=lambda row: (row["line"] is None, row["line"] or 0, row["label"]))
    return rows
