"""Book lines for the lists that are allowed to spend Odds API credits.

When ODDS_API_KEY is unset this module returns no offers and the board keeps
model estimates. A set key pulls from the day's pull time (see pipeline/odds_budget.py: 2:00 PM CT
on weekday evenings, 11:00 AM CT or earlier on weekends and early slates), can
top up later the same day within the daily cap, and
only for Bot's Top 10, then Koat's Top 10, then Top Alt Lines. The request is
the us region with includeLinks and includeSids. Those flags do not add a
region or a market, so they do not change the published credit cost. The
budget math lives in pipeline/odds_budget.py.
"""

from __future__ import annotations

import calendar
import json
import os
from datetime import date, datetime
from urllib.error import HTTPError

from pipeline.model import american_to_implied, counting_logs
from pipeline.odds_budget import CREDIT_FLOOR, _clock, daily_cap, pull_start_minute, select_calls
from pipeline.player_file import stat_value
from pipeline.util import CT, UTC, HttpClient, fold_name, iso_z, now_ct, parse_dt

ODDS_TTL = 20 * 3600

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
    "player_pass_yds": "pass_yds",
    "player_pass_tds": "pass_tds",
    "player_pass_completions": "completions",
    "player_rush_yds": "rush_yds",
    "player_reception_yds": "rec_yds",
    "player_receptions": "receptions",
    "player_anytime_td": "anytime_td",
}


def odds_key() -> str:
    return os.environ.get("ODDS_API_KEY", "").strip()


def book_label(key: str | None) -> str:
    if not key or key in {"model", "book"}:
        return "Model"
    return BOOKS.get(key, key)


def _team_key(sport: str, home: str, away: str) -> str:
    names = sorted((fold_name(home or ""), fold_name(away or "")))
    return f"{sport}|{names[0]}|{names[1]}"


STAT_TO_MARKET = {stat: market for market, stat in MARKET_STAT.items()}


def _already_pulled(state: dict, grouped: list[dict], events: list[dict]) -> set[tuple[str, str]]:
    """(event_id, market) pairs already requested today, so a top-up never pays twice."""
    done: set[tuple[str, str]] = {(item[0], item[1]) for item in state.get("pulledCalls") or [] if len(item) == 2}
    by_team = {_team_key(SPORT_BY_KEY.get(e["sport_key"], ""), team_key(e.get("home")), team_key(e.get("away"))): e["id"] for e in events}
    queried = set(state.get("queried") or [])
    for bucket in grouped:
        for item in bucket["markets"]:
            if any(pid in queried for pid in item["pick_ids"]):
                done.add((bucket["event_id"], item["market"]))
    for offer in state.get("offers") or []:
        event_id = by_team.get(_team_key(offer.get("sport") or "", team_key(offer.get("home")), team_key(offer.get("away"))))
        market = STAT_TO_MARKET.get(offer.get("stat") or "")
        if event_id and market:
            done.add((event_id, market))
    return done


def _earliest_today(events: list[dict], slate: date) -> int | None:
    starts = []
    for event in events:
        start = event.get("start")
        if start is None:
            continue
        local = start.astimezone(CT)
        if local.date() == slate:
            starts.append(local.hour * 60 + local.minute)
    return min(starts) if starts else None


def fetch_targeted_odds(client: HttpClient, slate: date, wants: list[dict], state_path, *, now: datetime | None = None) -> dict:
    """Pull book lines for the wanted props once the day's pull time arrives, then top up later the same day."""
    moment = now or now_ct()
    state = _read_state(state_path)
    _roll_state(state, moment)
    if not odds_key():
        return _result([], [], "No odds key. Cards use Model Odds.", False, state)
    saved_offers = list(state.get("offers") or [])
    saved_queried = list(state.get("queried") or [])
    pulled_today = bool(state.get("pulled")) and state.get("slateDate") == slate.isoformat() and state.get("day") == moment.date().isoformat()

    def saved(note: str) -> dict:
        print(f"odds: {note}")
        return _result(saved_offers, saved_queried, note, bool(saved_offers), state)

    key = odds_key()
    events, errors = _list_events(client, key, slate, wants)
    grouped, unmatched = group_wants(wants, events, moment)
    days = calendar.monthrange(moment.year, moment.month)[1]
    remaining = state.get("remaining")
    cap = daily_cap(remaining, moment.day, days)
    spent_today = int(state.get("creditsToday") or 0) if pulled_today or state.get("day") == moment.date().isoformat() else 0

    earliest = _earliest_today(events, slate)
    start_minute, why = pull_start_minute(slate.weekday(), earliest)
    now_minute = moment.hour * 60 + moment.minute
    first = "unknown" if earliest is None else _clock(earliest)
    print(
        f"odds timing: slate {slate.isoformat()} ({slate.strftime('%A')}), earliest game today {first} CT, "
        f"rule: {why}; now {moment.strftime('%-I:%M %p')} CT; daily cap {cap}, spent today {spent_today}, "
        f"remaining {remaining}, floor {CREDIT_FLOOR}"
    )
    if now_minute < start_minute:
        return saved(
            f"Book lines are pulled from {_clock(start_minute)} CT today ({why.split(',')[0]}). "
            + ("Saved lines stay up." if saved_offers else "Until then every card is Model Odds.")
        )

    # Only games that have not started are worth credits.
    starts = {event["id"]: event.get("start") for event in events}
    live = [bucket for bucket in grouped if starts.get(bucket["event_id"]) is None or starts[bucket["event_id"]] > moment]
    done = _already_pulled(state, grouped, events) if pulled_today else set()
    far = moment.timestamp() + 36 * 3600
    def soon(bucket):
        start = starts.get(bucket["event_id"])
        return 0 if start is None or start.timestamp() <= far else 1
    live.sort(key=soon)  # today's and tomorrow's games before later NFL/CFB games
    fresh = []
    for bucket in live:
        markets = [item for item in bucket["markets"] if (bucket["event_id"], item["market"]) not in done]
        if markets:
            fresh.append({**bucket, "markets": markets})

    if pulled_today and spent_today >= cap and not any(m["priority"] == 0 for b in fresh for m in b["markets"]):
        return saved(f"Using today's saved book lines. Today's {cap}-credit budget is used ({spent_today} spent).")
    if not fresh:
        if pulled_today:
            return saved("Using today's saved book lines. Every upcoming game with a listed prop was already checked today.")
        return saved("No upcoming games with listed props to check right now.")

    plan = select_calls(
        fresh,
        remaining=remaining,
        local_used=int(state.get("used") or 0),
        day=moment.day,
        days_in_month=days,
        spent_today=spent_today,
        cap=cap,
    )
    kind = "top-up" if pulled_today else "pull"
    print(f"odds {kind}: {len(plan['calls'])} event calls planned, {plan['credits']} credits planned")
    if not plan["calls"]:
        if pulled_today:
            return saved("Using today's saved book lines. " + plan["note"])
        return saved(plan["note"])

    offers: list[dict] = list(saved_offers) if pulled_today else []
    queried = list(saved_queried) if pulled_today else []
    for pick_id in plan["queried"]:
        if pick_id not in queried:
            queried.append(pick_id)
    pulled_calls = [list(item) for item in done]
    spent = 0
    networked = False
    for call in plan["calls"]:
        markets = ",".join(call["markets"])
        try:
            detail, meta = _event_odds(client, call["sport_key"], call["event_id"], markets, key, True)
        except Exception as error:  # noqa: BLE001
            errors.append(_public_error(error))
            continue
        networked = True
        for market in call["markets"]:
            if [call["event_id"], market] not in pulled_calls:
                pulled_calls.append([call["event_id"], market])
        cost = meta.get("cost")
        if not isinstance(cost, int) or cost <= 0:
            cost = len(call["markets"])
        if meta.get("cached"):
            cost = 0
        spent += cost
        if meta.get("remaining") is not None:
            remaining = meta["remaining"]
        elif remaining is not None:
            remaining = max(0, int(remaining) - cost)
        sport = SPORT_BY_KEY.get(call["sport_key"], "NHL")
        if isinstance(detail, dict):
            try:
                start = parse_dt(detail.get("commence_time") or "")
            except ValueError:
                start = moment
            offers.extend(_offers_from_event(detail, sport, iso_z(start)))
        if remaining is not None and remaining < CREDIT_FLOOR:
            errors.append("Stopped the odds pull so at least 40 credits stay on the free plan.")
            break
    if networked:
        offers = _dedupe_offers(offers)
        state["pulled"] = True
        state["slateDate"] = slate.isoformat()
        state["creditsToday"] = spent_today + spent
        state["used"] = int(state.get("used") or 0) + spent
        state["remaining"] = remaining if remaining is not None else state.get("remaining")
        state["offers"] = offers
        state["queried"] = queried
        state["pulledCalls"] = pulled_calls
        state["dailyCap"] = cap
        state["pullTimeCt"] = _clock(start_minute)
        state["note"] = (
            f"{kind.capitalize()} today used {spent} credits ({state['creditsToday']} today, daily cap {cap}). "
            f"{remaining} credits remain. The floor is {CREDIT_FLOOR}."
        )
        _write_state(state_path, state)
        print(f"odds {kind}: spent {spent}, today {state['creditsToday']}, remaining {remaining}, offers {len(offers)}")
    elif not errors:
        state["note"] = plan["note"]
    note = state.get("note") or plan["note"]
    if unmatched:
        errors.append(f"{len(unmatched)} props had no matching event on the slate.")
        print("odds unmatched upcoming props: " + ", ".join(unmatched), flush=True)
    return _result(offers if networked else (saved_offers or offers), queried, note, bool(offers or saved_offers), state, errors)


def _dedupe_offers(offers: list[dict]) -> list[dict]:
    seen = set()
    rows = []
    for offer in offers:
        key = (offer.get("sport"), offer.get("book"), offer.get("home"), offer.get("away"), offer.get("nameKey"), offer.get("stat"), offer.get("point"))
        if key in seen:
            continue
        seen.add(key)
        rows.append(offer)
    return rows


def _event_odds(client: HttpClient, sport_key: str, event_id: str, markets: str, key: str, allow_network: bool):
    full = event_odds_url(sport_key, event_id, markets, key)
    try:
        return _get(client, full, allow_network)
    except HTTPError as error:
        if error.code not in {400, 401, 403, 422}:
            raise
        fallback = event_odds_url(sport_key, event_id, markets, key, bookmakers=list(FREE_BOOKS))
        return _get(client, fallback, allow_network)


def event_odds_url(sport_key: str, event_id: str, markets: str, key: str, bookmakers: list[str] | None = None) -> str:
    """us is one region. Links and sids are flags on this request, not extra markets."""
    scope = f"bookmakers={','.join(bookmakers)}" if bookmakers else "regions=us"
    return (
        f"{ODDS_HOST}/{sport_key}/events/{event_id}/odds"
        f"?apiKey={key}&{scope}&markets={markets}&oddsFormat=american&dateFormat=iso"
        f"&includeLinks=true&includeSids=true"
    )


def _get(client: HttpClient, url: str, allow_network: bool):
    if not allow_network:
        cached = client.peek(url, ODDS_TTL)
        if cached is None:
            raise RuntimeError("odds refresh already used today's two live pulls")
        return cached, {"cached": True, "remaining": None, "cost": 0}
    return client.get_observed(url, ttl=ODDS_TTL)


def _public_error(error: Exception) -> str:
    text = str(error)
    if "apiKey=" in text:
        text = text.split("apiKey=", 1)[0] + "apiKey=redacted"
    return text[:180]


def _offers_from_event(event: dict, sport: str, start: datetime | str) -> list[dict]:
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
                slot["eventSid"] = _text_id(book.get("sid"))
                slot["eventLink"] = book.get("link")
                link = outcome.get("link")
                sid = _text_id(outcome.get("sid"))
                market_sid = _text_id(market.get("sid"))
                if side == "over":
                    slot["overPrice"] = int(price)
                    slot["point"] = point
                    slot["overLink"] = link
                    slot["overSid"] = sid
                    slot["overMarketSid"] = market_sid
                elif side == "under":
                    slot["underPrice"] = int(price)
                    slot["point"] = point
                    slot["underLink"] = link
                    slot["underSid"] = sid
                    slot["underMarketSid"] = market_sid
                elif side in {"yes", "over"} or stat in {"anytime_goal", "anytime_td"}:
                    slot["yesPrice"] = int(price)
                    slot["yesLink"] = link
                    slot["yesSid"] = sid
                    slot["yesMarketSid"] = market_sid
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
    if offer.get("stat") in {"anytime_goal", "anytime_td", "double_double"} and offer.get("yesPrice") is not None:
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
        link, sid, market_sid = _side_ids(offer, direction)
        rows.append(
            {
                "book": book,
                "label": offer.get("bookLabel") or book_label(book),
                "line": point,
                "lineDisplay": f"{float(point):.1f}" if isinstance(point, (int, float)) else None,
                "price": int(price),
                "link": link,
                "sid": sid,
                "marketSid": market_sid,
                "eventSid": offer.get("eventSid"),
                "eventLink": offer.get("eventLink"),
            }
        )
    rows.sort(key=lambda row: (row["line"] is None, row["line"] or 0, row["label"]))
    return rows


STAT_MARKET = {stat: market for market, stat in MARKET_STAT.items()}
SPORT_KEY = {
    "NBA": "basketball_nba",
    "NHL": "icehockey_nhl",
    "NFL": "americanfootball_nfl",
    "CFB": "americanfootball_ncaaf",
}
SPORT_BY_KEY = {value: key for key, value in SPORT_KEY.items()}


def lookup_stat(pick: dict) -> str:
    label = str(pick.get("statLabel") or "").lower()
    if pick.get("stat") == "goals" and "anytime" in label:
        return "anytime_goal"
    if pick.get("stat") == "anytime_td" or (pick.get("stat") == "td_total" and "anytime" in label):
        return "anytime_td"
    return str(pick.get("stat") or "")


def on_listed_slate(pick: dict, slate_date: str) -> bool:
    """Football props stay on the weekly board, so a later game can still match a listed pick."""
    text = pick.get("slateDate")
    if text == slate_date:
        return True
    sport = pick.get("sport")
    if sport not in {"NFL", "CFB"} or not text:
        return False
    try:
        gap = abs((date.fromisoformat(str(text)) - date.fromisoformat(slate_date)).days)
    except ValueError:
        return False
    return gap <= (7 if sport == "CFB" else 6)


def event_sports(wants: list[dict]) -> list[tuple[str, str]]:
    """NBA and NHL event lists stay. A football key is listed only when a wanted pick is that sport."""
    rows = [("basketball_nba", "NBA"), ("icehockey_nhl", "NHL")]
    if any(want.get("sport") == "NFL" for want in wants):
        rows.append(("americanfootball_nfl", "NFL"))
    if any(want.get("sport") == "CFB" for want in wants):
        rows.append(("americanfootball_ncaaf", "CFB"))
    return rows


def collect_wants(picks: list[dict], koat_file: dict | None, ladders: list[dict], slate_date: str, games: list[dict] | None = None) -> list[dict]:
    """Bot's Top 10, then today's Koat list, then today's Top Alt Lines."""
    ranked: list[tuple[int, dict]] = []
    for pick in picks:
        if pick.get("botRank") and on_listed_slate(pick, slate_date):
            ranked.append((0, pick))
    koat_date = (koat_file or {}).get("date")
    if koat_date in {None, slate_date}:
        for entry in (koat_file or {}).get("picks") or []:
            pick = entry.get("pick") if isinstance(entry, dict) else None
            if isinstance(pick, dict):
                ranked.append((1, pick))
    for row in ladders:
        if row.get("topRank") and on_listed_slate(row, slate_date):
            ranked.append((2, row))
    wants = []
    seen: set[tuple] = set()
    games_by_id = {str(game.get("id")): game for game in games or []}
    for priority, pick in ranked:
        market = STAT_MARKET.get(lookup_stat(pick))
        pick_id = pick.get("id")
        if not market or not pick_id or (priority, pick_id) in seen:
            continue
        seen.add((priority, pick_id))
        home, away = _matchup_names(pick)
        if not home or not away:
            continue
        game = games_by_id.get(str(pick.get("gameId") or ""), {})
        wants.append(
            {
                "start": pick.get("startTimeUtc") or game.get("startTimeUtc"),
                "status": game.get("status"),
                "priority": priority,
                "sport": pick.get("sport"),
                "sport_key": SPORT_KEY.get(pick.get("sport") or "", ""),
                "home": home,
                "away": away,
                "market": market,
                "pick_id": pick_id,
            }
        )
    return wants


TEAM_ALIASES = {
    # ESPN short names -> the names The Odds API uses.
    "laclippers": "losangelesclippers",
    "appstatemountaineers": "appalachianstatemountaineers",
    "utahhockeyclub": "utahmammoth",
    "samhoustonbearkats": "samhoustonstatebearkats",
    "ulmonroewarhawks": "louisianamonroewarhawks",
    "connecticuthuskies": "uconnhuskies",
}


def team_key(name: str | None) -> str:
    """Fold a team name and map known ESPN/Odds API naming differences to one key."""
    key = fold_name(name or "")
    return TEAM_ALIASES.get(key, key)


def _want_start(want: dict):
    value = want.get("start")
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return parse_dt(str(value))
    except ValueError:
        return None


def _pick_event(want: dict, candidates: list[dict]) -> dict | None:
    """Pick the event for a want. With several meetings of the same teams, use the one nearest the pick's start."""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    start = _want_start(want)
    dated = [event for event in candidates if event.get("start") is not None]
    if start is None or not dated:
        return candidates[0]
    best = min(dated, key=lambda event: abs((event["start"] - start).total_seconds()))
    if abs((best["start"] - start).total_seconds()) > 36 * 3600:
        return None
    return best


def group_wants(wants: list[dict], events: list[dict], now: datetime | None = None) -> tuple[list[dict], list[str]]:
    """Match wants to Odds API events by sport and both teams (alias-aware, date-aware).

    unmatched lists only props whose game has not started. A started or finished
    game drops out of the free events list, so it is not a matching failure.
    """
    index: dict[tuple, list[dict]] = {}
    for event in events:
        if not event.get("id"):
            continue
        key = (event.get("sport_key"), tuple(sorted((team_key(event.get("home")), team_key(event.get("away"))))))
        index.setdefault(key, []).append(event)
    grouped: dict[str, dict] = {}
    unmatched: list[str] = []
    for want in wants:
        names = tuple(sorted((team_key(want.get("home")), team_key(want.get("away")))))
        event = _pick_event(want, index.get((want.get("sport_key"), names), []))
        if not event:
            start = _want_start(want)
            started = want.get("status") in {"in_progress", "final"} or (now is not None and start is not None and start <= now)
            if not started:
                unmatched.append(want["pick_id"])
            continue
        bucket = grouped.setdefault(
            event["id"],
            {"event_id": event["id"], "sport_key": event["sport_key"], "markets": {}},
        )
        slot = bucket["markets"].setdefault(
            want["market"],
            {"market": want["market"], "priority": want["priority"], "pick_ids": []},
        )
        slot["priority"] = min(slot["priority"], want["priority"])
        if want["pick_id"] not in slot["pick_ids"]:
            slot["pick_ids"].append(want["pick_id"])
    rows = []
    for bucket in grouped.values():
        rows.append({**bucket, "markets": list(bucket["markets"].values())})
    rows.sort(key=lambda item: min(market["priority"] for market in item["markets"]))
    return rows, unmatched


def stamp_rows(rows: list[dict], offers: list[dict], queried: list[str], spots: list) -> dict:
    """Put a real book line on rows we actually requested. Everyone else stays Model Odds."""
    asked = set(queried)
    spots_by = {(spot.sport, str(spot.player_id)): spot for spot in spots}
    overlay: dict[str, dict] = {}
    for row in rows:
        if row.get("id") not in asked:
            row.setdefault("lineLabel", "Model Odds")
            continue
        related = related_offers(
            offers,
            sport=row.get("sport") or "",
            stat=lookup_stat(row),
            player=row.get("player") or "",
            team_name=row.get("teamName") or row.get("team") or "",
        )
        direction = row.get("direction") or "OVER"
        chosen = best_number(related, direction) or best_price(related, direction)
        price = book_side_price(chosen, direction) if chosen else None
        if chosen is None or price is None:
            row["lineLabel"] = "No book line yet"
            row["oddsSource"] = "model"
            row["oddsDisplay"] = "No book line yet"
            row["book"] = None
            row["bookLabel"] = None
            overlay[row["id"]] = _overlay(row)
            continue
        point = chosen.get("point")
        old_display = str(row.get("lineDisplay") or "")
        if isinstance(point, (int, float)):
            row["line"] = round(float(point), 2)
            row["lineDisplay"] = f"{float(point):.1f}"
            spot = spots_by.get((row.get("sport"), str(row.get("playerId"))))
            if spot is not None and old_display != row["lineDisplay"]:
                _recount(row, spot)
        label = chosen.get("bookLabel") or book_label(chosen.get("book"))
        row["priceAmerican"] = int(price)
        row["oddsSource"] = "book"
        row["oddsDisplay"] = f"{int(price):+d}"
        row["book"] = chosen.get("book")
        row["bookLabel"] = label
        row["lineSource"] = chosen.get("book") or "book"
        row["lineLabel"] = f"Real line · {label}"
        row["bookQuotes"] = book_rows(related, direction)
        if isinstance(row.get("rationale"), list) and old_display and old_display != row.get("lineDisplay"):
            row["rationale"] = [
                text.replace(old_display, str(row["lineDisplay"])).replace("Model line", f"{label} line").replace("model line", f"{label} line")
                for text in row["rationale"]
            ]
        overlay[row["id"]] = _overlay(row)
    return overlay


def _overlay(row: dict) -> dict:
    keys = (
        "line", "lineDisplay", "priceAmerican", "oddsSource", "oddsDisplay", "book", "bookLabel",
        "lineSource", "lineLabel", "bookQuotes", "l5", "l10", "l5Hits", "l5Games", "l10Hits", "l10Games",
    )
    return {key: row.get(key) for key in keys if key in row}


def _recount(row: dict, spot) -> None:
    logs = counting_logs(spot.logs, spot.sport)
    line = float(row["line"])
    direction = row.get("direction") or "OVER"
    stat = row.get("stat") or ""

    def hits(window: list) -> tuple[int, int]:
        found = 0
        for game in window:
            value = stat_value(game.values, stat)
            if value is None:
                continue
            if direction == "OVER" and value > line:
                found += 1
            elif direction == "UNDER" and value < line:
                found += 1
        return found, len(window)

    l5_hits, l5_n = hits(logs[-5:])
    l10_hits, l10_n = hits(logs[-10:])
    row["l5"] = f"{l5_hits}/{l5_n}"
    row["l10"] = f"{l10_hits}/{l10_n}"
    row["l5Hits"] = l5_hits
    row["l5Games"] = l5_n
    row["l10Hits"] = l10_hits
    row["l10Games"] = l10_n


def _matchup_names(pick: dict) -> tuple[str, str]:
    team = pick.get("teamName") or ""
    opponent = pick.get("opponentName") or ""
    if pick.get("home"):
        return team, opponent
    return opponent, team


def _side_ids(offer: dict, direction: str) -> tuple[str | None, str | None, str | None]:
    if offer.get("stat") in {"anytime_goal", "anytime_td", "double_double"} or offer.get("yesLink") or offer.get("yesSid"):
        if direction == "OVER" or offer.get("stat") in {"anytime_goal", "anytime_td", "double_double"}:
            return offer.get("yesLink") or offer.get("overLink"), offer.get("yesSid") or offer.get("overSid"), offer.get("yesMarketSid") or offer.get("overMarketSid")
    if direction == "OVER":
        return offer.get("overLink"), offer.get("overSid"), offer.get("overMarketSid")
    return offer.get("underLink"), offer.get("underSid"), offer.get("underMarketSid")


def _text_id(value) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def _list_events(client: HttpClient, key: str, slate: date, wants: list[dict] | None = None) -> tuple[list[dict], list[str]]:
    found = []
    errors = []
    for sport_key, sport in event_sports(wants or []):
        url = f"{ODDS_HOST}/{sport_key}/events?apiKey={key}&dateFormat=iso"
        try:
            payload, _meta = _get(client, url, True)
        except Exception as error:  # noqa: BLE001
            errors.append(f"{sport} events: {_public_error(error)}")
            continue
        for event in payload if isinstance(payload, list) else []:
            try:
                start = parse_dt(event["commence_time"])
            except (KeyError, ValueError):
                continue
            gap = abs((start.astimezone(CT).date() - slate).days)
            if sport == "NFL":
                if gap > 6:
                    continue
            elif sport == "CFB":
                if gap > 7:
                    continue
            elif start.astimezone(CT).date() != slate:
                continue
            if not event.get("id"):
                continue
            found.append(
                {
                    "id": event["id"],
                    "sport_key": sport_key,
                    "home": event.get("home_team") or "",
                    "away": event.get("away_team") or "",
                    "start": start,
                }
            )
    return found, errors


def _result(offers: list[dict], queried: list[str], note: str, enabled: bool, state: dict, errors: list[str] | None = None) -> dict:
    return {
        "enabled": enabled,
        "offers": offers,
        "queried": queried,
        "errors": errors or [],
        "count": len(offers),
        "books": sorted({offer.get("book") for offer in offers if offer.get("book")}),
        "note": note,
        "remaining": state.get("remaining"),
        "creditsToday": state.get("creditsToday") or 0,
        "used": state.get("used") or 0,
    }


def _roll_state(state: dict, moment: datetime) -> None:
    month = moment.strftime("%Y-%m")
    if state.get("month") != month:
        state["month"] = month
        state["used"] = 0
        state["remaining"] = state.get("remaining") if state.get("remaining") is not None else None
    today = moment.date().isoformat()
    if state.get("day") != today:
        state["day"] = today
        state["pulled"] = False
        state["creditsToday"] = 0
        state["offers"] = []
        state["queried"] = []
        state["pulledCalls"] = []


def _read_state(path) -> dict:
    if not path.exists():
        return {"month": "", "used": 0, "remaining": None, "day": "", "pulled": False, "offers": [], "queried": []}
    try:
        loaded = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {"month": "", "used": 0, "remaining": None, "day": "", "pulled": False, "offers": [], "queried": []}
    return loaded if isinstance(loaded, dict) else {"month": "", "used": 0, "remaining": None, "day": "", "pulled": False, "offers": [], "queried": []}


def _json_default(value):
    """Serialize dates as ISO-8601 so odds_state.json always saves."""
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _write_state(path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, default=_json_default) + "\n")
