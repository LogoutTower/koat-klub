"""Player storylines from logs, ESPN season and career totals, and the news file.

A number is included only when the feed or the game log actually has it.
Ambiguous birthdays are skipped. A total that is already past every listed
threshold, or too far for one night, is skipped.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

from pipeline.model import counting_logs
from pipeline.player_file import stat_value
from pipeline.types import SportSlate
from pipeline.util import HttpClient, fold_name, ordinal

SEASON_MARKS = (10, 25, 50, 100)
CAREER_MARKS = (100, 250, 500, 1000, 5000, 10000, 20000)
NFL_SEASON = {
    "pass_yds": (1000, 2000, 3000, 4000, 5000),
    "rush_yds": (250, 500, 1000, 1500, 2000),
    "rec_yds": (250, 500, 1000, 1500, 2000),
    "pass_tds": (10, 15, 20, 25, 30, 40),
    "receptions": (25, 50, 75, 100),
    "completions": (100, 200, 300, 400),
    "td_total": (5, 10, 15, 20),
}
NFL_CAREER = {
    "pass_yds": (10000, 20000, 30000, 40000, 50000, 60000, 70000, 80000),
    "rush_yds": (1000, 5000, 10000, 15000, 20000),
    "rec_yds": (1000, 5000, 10000, 15000, 20000),
    "pass_tds": (50, 100, 200, 300, 400),
    "receptions": (100, 250, 500, 1000, 1500),
    "completions": (1000, 2000, 3000, 5000),
    "td_total": (25, 50, 100, 150),
}
REACH = 1.5
NBA_STATS = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{player_id}/stats"
NBA_BIO = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{player_id}"
NFL_STATS = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{player_id}/stats"
NFL_BIO = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{player_id}"
NFL_STAT_FIELDS = {
    "pass_yds": ("passing", "passingYards"),
    "pass_tds": ("passing", "passingTouchdowns"),
    "completions": ("passing", "completions"),
    "rush_yds": ("rushing", "rushingYards"),
    "rec_yds": ("receiving", "receivingYards"),
    "receptions": ("receiving", "receptions"),
}

TOTAL_NAMES = {
    "points": "points",
    "rebounds": "totalRebounds",
    "assists": "assists",
    "threes": "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
    "blocks": "blocks",
    "steals": "steals",
}
STAT_LABELS = {
    "points": "points",
    "rebounds": "rebounds",
    "assists": "assists",
    "threes": "threes",
    "blocks": "blocks",
    "steals": "steals",
    "double_double": "double-doubles",
    "goals": "goals",
    "sog": "shots",
    "pass_yds": "passing yards",
    "pass_tds": "passing touchdowns",
    "completions": "completions",
    "rush_yds": "rushing yards",
    "rec_yds": "receiving yards",
    "receptions": "receptions",
    "td_total": "touchdowns",
}


def nba_season_year(day: date) -> int:
    return day.year + 1 if day.month >= 8 else day.year


def parse_dob(text: str) -> tuple[int, int, int] | None:
    parts = [part for part in str(text or "").strip().split("/") if part]
    if len(parts) != 3:
        return None
    try:
        first, second, year = (int(part) for part in parts)
    except ValueError:
        return None
    if first > 12 and 1 <= second <= 12:
        day, month = first, second
    elif second > 12 and 1 <= first <= 12:
        month, day = first, second
    else:
        return None
    if not (1 <= month <= 12 and 1 <= day <= 31 and 1900 <= year <= 2100):
        return None
    return year, month, day


def _made(value: str) -> int | None:
    text = str(value).strip()
    if not text or text in {"--", "—"}:
        return None
    head = text.split("-", 1)[0].replace(",", "")
    try:
        number = float(head)
    except ValueError:
        return None
    if number < 0 or number != int(number):
        return None
    return int(number)


def _category(payload: dict, name: str) -> dict | None:
    for category in payload.get("categories") or []:
        if category.get("name") == name:
            return category
    return None


def parse_espn_totals(payload: dict, season_year: int) -> dict:
    """Career and matching-season counting totals. Missing pieces stay absent."""
    found: dict[str, dict] = {}
    totals = _category(payload, "totals")
    averages = _category(payload, "averages")
    misc = _category(payload, "miscellaneous")
    if totals:
        names = totals.get("names") or []
        career = totals.get("totals") or []
        for stat, key in TOTAL_NAMES.items():
            if key not in names or names.index(key) >= len(career):
                continue
            number = _made(career[names.index(key)])
            if number is not None:
                found.setdefault("career", {})[stat] = number
        for row in totals.get("statistics") or []:
            year = ((row.get("season") or {}).get("year"))
            if year != season_year:
                continue
            stats = row.get("stats") or []
            for stat, key in TOTAL_NAMES.items():
                if key not in names or names.index(key) >= len(stats):
                    continue
                number = _made(stats[names.index(key)])
                if number is not None:
                    found.setdefault("season", {})[stat] = number
    if averages:
        names = averages.get("names") or []
        if "gamesPlayed" in names:
            index = names.index("gamesPlayed")
            for row in averages.get("statistics") or []:
                year = ((row.get("season") or {}).get("year"))
                stats = row.get("stats") or []
                if year == season_year and index < len(stats):
                    games = _made(stats[index])
                    if games:
                        found["games"] = games
    if misc:
        names = misc.get("names") or []
        if "doubleDouble" in names:
            index = names.index("doubleDouble")
            career = misc.get("totals") or []
            if index < len(career):
                number = _made(career[index])
                if number is not None:
                    found.setdefault("career", {})["double_double"] = number
            for row in misc.get("statistics") or []:
                year = ((row.get("season") or {}).get("year"))
                stats = row.get("stats") or []
                if year == season_year and index < len(stats):
                    number = _made(stats[index])
                    if number is not None:
                        found.setdefault("season", {})["double_double"] = number
    return found


def within_reach(have: int, average: float | None, marks: tuple[int, ...]) -> dict | None:
    if average is None or average <= 0:
        return None
    target = next((mark for mark in marks if mark > have), None)
    if target is None:
        return None
    need = target - have
    if need <= 0 or need > REACH * average:
        return None
    return {"have": have, "need": need, "target": target, "average": round(average, 2)}


def log_total(logs, sport: str, stat: str) -> tuple[int, float] | None:
    values = []
    for game in counting_logs(logs, sport):
        value = stat_value(game.values, stat)
        if value is None:
            continue
        values.append(value)
    if not values:
        return None
    return int(round(sum(values))), sum(values) / len(values)


def counting_streak(logs, sport: str, stat: str, minimum: float) -> int:
    run = 0
    for game in reversed(counting_logs(logs, sport)):
        value = stat_value(game.values, stat)
        if value is None:
            continue
        if value >= minimum:
            run += 1
        else:
            break
    return run


def _item(spot, kind: str, stat: str, reached: dict, source: str, extra: str = "") -> dict:
    label = STAT_LABELS.get(stat, stat)
    scope = "career" if kind == "career" else "season"
    text = (
        f"{spot.player} has {reached['have']:,} {scope} {label} and averages {reached['average']} per game. "
        f"Needs {reached['need']} more for {reached['target']:,}. "
        f"That is inside {REACH:g}× the average ({round(REACH * reached['average'], 2)})."
    )
    if extra:
        text = f"{text} {extra}"
    return {
        "id": f"story-{spot.sport.lower()}-{spot.player_id}-{kind}-{stat}-{reached['target']}",
        "kind": kind,
        "sport": spot.sport,
        "slateDate": None,
        "playerId": str(spot.player_id),
        "player": spot.player,
        "team": spot.team,
        "opponent": spot.opponent,
        "gameId": str(spot.game_id),
        "stat": stat,
        "statLabel": label,
        "have": reached["have"],
        "need": reached["need"],
        "target": reached["target"],
        "average": reached["average"],
        "source": source,
        "text": text,
    }


def storylines_for_spot(spot, slate_date: date, totals: dict | None, bio: dict | None, headlines: list[dict], injuries: list[dict]) -> list[dict]:
    items = []
    totals = totals or {}
    season_avg = {}
    games = totals.get("games")
    for stat, have in (totals.get("season") or {}).items():
        if not games:
            continue
        average = have / games
        season_avg[stat] = average
        reached = within_reach(int(have), average, _marks(spot.sport, stat, season=True))
        if reached:
            row = _item(spot, "season", stat, reached, "ESPN season totals")
            row["slateDate"] = slate_date.isoformat()
            items.append(row)
    for stat, have in (totals.get("career") or {}).items():
        average = season_avg.get(stat)
        if average is None:
            logged = log_total(spot.logs, spot.sport, stat)
            average = logged[1] if logged else None
        reached = within_reach(int(have), average, _marks(spot.sport, stat, season=False))
        if reached:
            source = "ESPN season rows summed" if spot.sport == "NFL" else "ESPN career totals"
            row = _item(spot, "career", stat, reached, source)
            row["slateDate"] = slate_date.isoformat()
            items.append(row)
    if not totals.get("season"):
        fallback = ("points", "rebounds", "assists", "threes", "goals", "sog")
        if spot.sport in {"NFL", "CFB"}:
            fallback = ("pass_yds", "rush_yds", "rec_yds", "pass_tds", "receptions", "completions", "td_total")
        for stat in fallback:
            logged = log_total(spot.logs, spot.sport, stat)
            if not logged:
                continue
            reached = within_reach(logged[0], logged[1], _marks(spot.sport, stat, season=True))
            if reached:
                row = _item(spot, "season", stat, reached, "player game log")
                row["slateDate"] = slate_date.isoformat()
                items.append(row)
    dob = parse_dob((bio or {}).get("displayDOB") or "")
    if dob and (dob[1], dob[2]) == (slate_date.month, slate_date.day):
        age = slate_date.year - dob[0]
        items.append(
            {
                "id": f"story-{spot.sport.lower()}-{spot.player_id}-birthday",
                "kind": "birthday",
                "sport": spot.sport,
                "slateDate": slate_date.isoformat(),
                "playerId": str(spot.player_id),
                "player": spot.player,
                "team": spot.team,
                "opponent": spot.opponent,
                "gameId": str(spot.game_id),
                "source": "ESPN bio",
                "text": f"{spot.player} turns {age} on {slate_date.isoformat()} (ESPN birth date {dob[0]}-{dob[1]:02d}-{dob[2]:02d}).",
                "have": age,
                "need": 0,
                "target": age,
            }
        )
    experience = str((bio or {}).get("displayExperience") or "")
    season_games = totals.get("games")
    if season_games and ("1st" in experience.lower() or "rookie" in experience.lower()):
        items.append(
            {
                "id": f"story-{spot.sport.lower()}-{spot.player_id}-debut",
                "kind": "debut",
                "sport": spot.sport,
                "slateDate": slate_date.isoformat(),
                "playerId": str(spot.player_id),
                "player": spot.player,
                "team": spot.team,
                "opponent": spot.opponent,
                "gameId": str(spot.game_id),
                "source": "ESPN bio",
                "text": f"{spot.player} is in a first season. ESPN lists {season_games} games played.",
                "have": season_games,
                "need": 0,
                "target": season_games,
            }
        )
    folded = fold_name(spot.player)
    for headline in headlines:
        blob = fold_name(f"{headline.get('headline') or ''} {headline.get('blurb') or ''}")
        if folded not in blob:
            continue
        words = f"{headline.get('headline') or ''} {headline.get('blurb') or ''}".lower()
        if not any(word in words for word in ("return", "returns", "returning", "activated")):
            continue
        items.append(
            {
                "id": f"story-{spot.sport.lower()}-{spot.player_id}-return",
                "kind": "return",
                "sport": spot.sport,
                "slateDate": slate_date.isoformat(),
                "playerId": str(spot.player_id),
                "player": spot.player,
                "team": spot.team,
                "opponent": spot.opponent,
                "gameId": str(spot.game_id),
                "url": headline.get("url"),
                "source": headline.get("source") or "ESPN",
                "text": f"{headline.get('source') or 'ESPN'} headline: {headline.get('headline')}",
            }
        )
        break
    streaks = [("threes", 1, "a three"), ("points", 10, "10 points"), ("goals", 1, "a goal")]
    if getattr(spot, "sport", "") in {"NFL", "CFB"}:
        streaks = [("pass_yds", 250, "250 passing yards"), ("rush_yds", 80, "80 rushing yards"), ("rec_yds", 80, "80 receiving yards"), ("receptions", 6, "6 receptions")]
    for stat, minimum, noun in streaks:
        run = counting_streak(spot.logs, spot.sport, stat, minimum)
        if run not in {4, 9}:
            continue
        logged = log_total(spot.logs, spot.sport, stat)
        if not logged or logged[1] * REACH < minimum:
            continue
        target = run + 1
        items.append(
            {
                "id": f"story-{spot.sport.lower()}-{spot.player_id}-streak-{stat}-{target}",
                "kind": "streak",
                "sport": spot.sport,
                "slateDate": slate_date.isoformat(),
                "playerId": str(spot.player_id),
                "player": spot.player,
                "team": spot.team,
                "opponent": spot.opponent,
                "gameId": str(spot.game_id),
                "stat": stat,
                "source": "player game log",
                "have": run,
                "need": 1,
                "target": target,
                "average": round(logged[1], 2) if logged else None,
                "text": (
                    f"{spot.player} has {noun} in {run} straight counted games and averages "
                    f"{round(logged[1], 2) if logged else '—'} per game. One more makes it {target}."
                ),
            }
        )
    for row in items:
        row["slateDate"] = slate_date.isoformat()
    return items


def build_storylines(client: HttpClient, slates: list[SportSlate], news: dict) -> dict:
    items = []
    for slate in slates:
        sport_news = ((news.get("sports") or {}).get(slate.sport) or {})
        headlines = sport_news.get("headlines") or []
        injuries = sport_news.get("injuries") or []
        bios = _bios(client, slate) if slate.sport == "NBA" else _nfl_bios(client, slate) if slate.sport == "NFL" else {}
        for spot in slate.spots:
            if spot.out:
                continue
            bio = bios.get(str(spot.player_id))
            items.extend(
                storylines_for_spot(
                    spot,
                    slate.slate_date,
                    (bio or {}).get("totals"),
                    (bio or {}).get("athlete"),
                    headlines,
                    injuries,
                )
            )
    items.sort(key=lambda row: (row.get("slateDate") or "", row.get("sport") or "", row.get("kind") or "", row.get("player") or ""))
    return {
        "method": (
            "Season marks are 10, 25, 50, and 100. Career marks are 100, 250, 500, 1,000, 5,000, 10,000, and 20,000. "
            "NFL uses round yard and score marks from the ESPN season row, and a career total only as the sum of the season rows ESPN listed. "
            "A mark is listed only when the gap is at most 1.5 times the per-game average from the same source. "
            "Birthdays use an unambiguous ESPN date. Injury notes come from the saved news file."
        ),
        "items": items,
    }


def _marks(sport: str, stat: str, *, season: bool) -> tuple[int, ...]:
    if sport in {"NFL", "CFB"}:
        table = NFL_SEASON if season else NFL_CAREER
        return tuple(table.get(stat) or ())
    return SEASON_MARKS if season else CAREER_MARKS


def nfl_season_year(day: date) -> int:
    return day.year if day.month >= 3 else day.year - 1


def parse_nfl_totals(payload: dict, season_year: int) -> dict:
    """Season row for that year, and a career sum of the season rows ESPN listed."""
    found: dict[str, dict] = {}
    categories = {str(row.get("name")): row for row in payload.get("categories") or []}
    games = None
    for stat, (category_name, field) in NFL_STAT_FIELDS.items():
        category = categories.get(category_name) or {}
        names = category.get("names") or []
        if field not in names:
            continue
        index = names.index(field)
        game_index = names.index("gamesPlayed") if "gamesPlayed" in names else None
        season_values = []
        for row in category.get("statistics") or []:
            stats = row.get("stats") or []
            if index >= len(stats):
                continue
            number = _made(stats[index])
            if number is None:
                continue
            year = ((row.get("season") or {}).get("year"))
            season_values.append(number)
            if year == season_year:
                found.setdefault("season", {})[stat] = number
                if game_index is not None and game_index < len(stats):
                    played = _made(stats[game_index])
                    if played:
                        games = played
        if season_values:
            found.setdefault("career", {})[stat] = sum(season_values)
    if games:
        found["games"] = games
    return found


def _nfl_bios(client: HttpClient, slate: SportSlate) -> dict[str, dict]:
    season_year = getattr(slate, "season_year", None) or nfl_season_year(slate.slate_date)
    found = {}

    def one(player_id: str) -> tuple[str, dict]:
        bio = {}
        totals = {}
        try:
            athlete = client.get_json(NFL_BIO.format(player_id=player_id), ttl=86400)
            bio = athlete.get("athlete") or {}
        except Exception:
            bio = {}
        try:
            stats = client.get_json(NFL_STATS.format(player_id=player_id), ttl=3600)
            totals = parse_nfl_totals(stats, int(season_year))
        except Exception:
            totals = {}
        return player_id, {"athlete": bio, "totals": totals}

    ids = [str(spot.player_id) for spot in slate.spots if not spot.out]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, player_id) for player_id in ids]
        for future in as_completed(futures):
            try:
                player_id, payload = future.result()
            except Exception:
                continue
            found[player_id] = payload
    return found


def _bios(client: HttpClient, slate: SportSlate) -> dict[str, dict]:
    season_year = nba_season_year(slate.slate_date)
    found = {}

    def one(player_id: str) -> tuple[str, dict]:
        bio = {}
        totals = {}
        try:
            athlete = client.get_json(NBA_BIO.format(player_id=player_id), ttl=86400)
            bio = athlete.get("athlete") or {}
        except Exception:
            bio = {}
        try:
            stats = client.get_json(NBA_STATS.format(player_id=player_id), ttl=3600)
            totals = parse_espn_totals(stats, season_year)
        except Exception:
            totals = {}
        return player_id, {"athlete": bio, "totals": totals}

    ids = [str(spot.player_id) for spot in slate.spots if not spot.out]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, player_id) for player_id in ids]
        for future in as_completed(futures):
            try:
                player_id, payload = future.result()
            except Exception:
                continue
            found[player_id] = payload
    return found
