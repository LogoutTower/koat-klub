"""NBA slate from ESPN's public scoreboard, standings, injuries, and game logs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

from pipeline.model import is_double_double
from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate, TeamDefense
from pipeline.util import CT, HttpClient, fold_name, made_of, merge_logs, minutes_count, num, parse_dt, parse_minutes

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={ymd}"
STANDINGS = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ROSTER = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team_id}/roster"
GAMELOG = (
    "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{player_id}/gamelog?season={season}"
)


def fetch_nba(client: HttpClient, slate: date) -> SportSlate:
    board = SportSlate(sport="NBA", slate_date=slate)
    try:
        scoreboard = client.get_json(SCOREBOARD.format(ymd=slate.strftime("%Y%m%d")), ttl=600)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NBA scoreboard failed: {error}")
        return board
    season = int(((scoreboard.get("leagues") or [{}])[0].get("season") or {}).get("year") or _season_year(slate))
    teams: dict[str, dict] = {}
    for event in scoreboard.get("events") or []:
        game = _game_from_event(event, teams)
        if game:
            board.games.append(game)
    if not board.games:
        board.warnings.append(f"No NBA games on {slate.isoformat()}.")
        return board
    print(f"[nba] {len(board.games)} games", flush=True)
    id_to_abbrev: dict[str, str] = {}
    try:
        id_to_abbrev = _load_defense(client, board, teams)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NBA standings failed: {error}")
    try:
        outs = _load_injuries(client, teams, id_to_abbrev)
    except Exception as error:  # noqa: BLE001
        outs = {}
        board.warnings.append(f"NBA injuries failed: {error}")
    athletes = _roster_players(client, board, teams)
    print(f"[nba] fetching {len(athletes)} game logs", flush=True)
    logs_by_id = _fetch_logs(client, athletes, season)
    prior_by_id = _fetch_logs(client, athletes, season - 1)
    print(f"[nba] prior season {season - 1} logs fetched", flush=True)
    usage: dict[tuple[str, str], float] = {}
    usage_name: dict[tuple[str, str], float] = {}
    for athlete in athletes:
        payload = logs_by_id.get(athlete["id"])
        if isinstance(payload, Exception):
            board.warnings.append(f"NBA log skipped for {athlete['name']}: {payload}")
            continue
        if not isinstance(payload, dict):
            continue
        current = _parse_logs(payload, slate)
        prior_payload = prior_by_id.get(athlete["id"])
        prior = _parse_logs(prior_payload, slate) if isinstance(prior_payload, dict) else []
        history = merge_logs(current, prior)
        if len(current) >= 5:
            ppg = sum(game.values["points"] for game in current) / len(current)
            usage[(athlete["team"], athlete["id"])] = ppg
            usage_name[(athlete["team"], fold_name(athlete["name"]))] = ppg
        out = athlete["id"] in outs.get(athlete["team"], {})
        out_name = fold_name(athlete["name"]) in {fold_name(name) for name in outs.get(athlete["team"], {}).values()}
        if out or out_name:
            continue
        if len(current) < 8:
            continue
        minutes = sum(game.minutes for game in current) / len(current)
        recent_minutes = sum(game.minutes for game in current[-5:]) / min(5, len(current))
        if minutes < 18 and recent_minutes < 20:
            continue
        board.spots.append(
            PlayerSpot(
                sport="NBA",
                player_id=athlete["id"],
                player=athlete["name"],
                position=athlete["position"],
                team=athlete["team"],
                team_name=athlete["team_name"],
                opponent=athlete["opponent"],
                opponent_name=athlete["opponent_name"],
                home=athlete["home"],
                game_id=athlete["game_id"],
                start=athlete["start"],
                headshot=f"https://a.espncdn.com/i/headshots/nba/players/full/{athlete['id']}.png",
                logs=current,
                history=history,
            )
        )
    _missing_usage(board, outs, usage, usage_name, threshold=18.0)
    print(f"[nba] {len(board.spots)} rotation players", flush=True)
    return board


def _season_year(slate: date) -> int:
    return slate.year + 1 if slate.month >= 9 else slate.year


def _game_from_event(event: dict, teams: dict[str, dict]) -> GameInfo | None:
    comp = (event.get("competitions") or [{}])[0]
    home = away = None
    for side in comp.get("competitors") or []:
        team = side.get("team") or {}
        abbrev = team.get("abbreviation")
        if not abbrev:
            continue
        info = {
            "id": str(team.get("id")),
            "name": team.get("displayName") or abbrev,
            "abbrev": abbrev,
        }
        teams[abbrev] = info
        if side.get("homeAway") == "home":
            home = info
        else:
            away = info
    if not home or not away:
        return None
    state = ((comp.get("status") or {}).get("type") or {}).get("state")
    status = {"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled")
    return GameInfo(
        id=str(event.get("id")),
        sport="NBA",
        away=away["abbrev"],
        home=home["abbrev"],
        away_name=away["name"],
        home_name=home["name"],
        start=parse_dt(event["date"]),
        status=status,
    )


def _load_defense(client: HttpClient, board: SportSlate, teams: dict[str, dict]) -> dict[str, str]:
    payload = client.get_json(STANDINGS, ttl=3 * 3600)
    rows: list[TeamDefense] = []
    id_to_abbrev = {str(info["id"]): abbrev for abbrev, info in teams.items() if info.get("id")}
    standings_by_id: dict[str, str] = {}
    for conference in payload.get("children") or []:
        entries = ((conference.get("standings") or {}).get("entries") or [])
        for entry in entries:
            team = entry.get("team") or {}
            abbrev = team.get("abbreviation")
            team_id = str(team.get("id") or "")
            if abbrev:
                standings_by_id[team_id] = abbrev
                id_to_abbrev.setdefault(team_id, abbrev)
                teams.setdefault(abbrev, {"id": team_id, "name": team.get("displayName") or abbrev, "abbrev": abbrev})
            stats = {item.get("name"): item.get("value") for item in entry.get("stats") or []}
            scored = float(stats.get("avgPointsFor") or 0)
            allowed = float(stats.get("avgPointsAgainst") or 0)
            if not abbrev or allowed <= 0:
                continue
            rows.append(
                TeamDefense(
                    abbrev=abbrev,
                    name=team.get("displayName") or abbrev,
                    scored_per_game=scored,
                    allowed_per_game=allowed,
                    pace=scored + allowed,
                )
            )
    rows.sort(key=lambda row: row.allowed_per_game)
    for rank, row in enumerate(rows, start=1):
        row.rank_against = rank
        board.defense[row.abbrev] = row
    if rows:
        board.league_allowed = sum(row.allowed_per_game for row in rows) / len(rows)
        board.league_pace = sum(row.pace for row in rows) / len(rows)
    for abbrev, info in list(teams.items()):
        info["id"] = str(info.get("id") or "")
        other = standings_by_id.get(info["id"])
        if other and other in board.defense:
            board.defense.setdefault(abbrev, board.defense[other])
        if info["id"]:
            id_to_abbrev[info["id"]] = abbrev
    return id_to_abbrev


def _load_injuries(
    client: HttpClient, teams: dict[str, dict], id_to_abbrev: dict[str, str]
) -> dict[str, dict[str, str]]:
    payload = client.get_json(INJURIES, ttl=600)
    id_to_abbrev = dict(id_to_abbrev)
    id_to_abbrev.update({str(info["id"]): abbrev for abbrev, info in teams.items() if info.get("id")})
    # Standings may have added every team into the holder map.
    outs: dict[str, dict[str, str]] = {}
    for block in payload.get("injuries") or []:
        abbrev = id_to_abbrev.get(str(block.get("id")))
        if not abbrev:
            continue
        for item in block.get("injuries") or []:
            status = (item.get("status") or "").lower()
            if not status.startswith("out"):
                continue
            athlete = item.get("athlete") or {}
            name = athlete.get("displayName") or ""
            player_id = str(athlete.get("id") or "")
            if name:
                outs.setdefault(abbrev, {})[player_id or fold_name(name)] = name
    return outs


def _roster_players(client: HttpClient, board: SportSlate, teams: dict[str, dict]) -> list[dict]:
    athletes: list[dict] = []
    seen: set[str] = set()
    for game in board.games:
        for abbrev, opponent, home in (
            (game.home, game.away, True),
            (game.away, game.home, False),
        ):
            info = teams.get(abbrev)
            if not info:
                continue
            try:
                roster = client.get_json(ROSTER.format(team_id=info["id"]), ttl=3 * 3600)
            except Exception as error:  # noqa: BLE001
                board.warnings.append(f"NBA roster {abbrev} failed: {error}")
                continue
            for athlete in roster.get("athletes") or []:
                player_id = str(athlete.get("id") or "")
                if not player_id or player_id in seen:
                    continue
                seen.add(player_id)
                status = ((athlete.get("status") or {}).get("name") or "").lower()
                if status in {"suspended"}:
                    continue
                athletes.append(
                    {
                        "id": player_id,
                        "name": athlete.get("displayName") or "",
                        "position": ((athlete.get("position") or {}).get("abbreviation") or ""),
                        "team": abbrev,
                        "team_name": info["name"],
                        "opponent": opponent,
                        "opponent_name": teams.get(opponent, {}).get("name", opponent),
                        "home": home,
                        "game_id": game.id,
                        "start": game.start,
                    }
                )
    return athletes


def _fetch_logs(client: HttpClient, athletes: list[dict], season: int) -> dict[str, dict | Exception]:
    found: dict[str, dict | Exception] = {}

    def one(athlete: dict) -> tuple[str, dict | Exception]:
        url = GAMELOG.format(player_id=athlete["id"], season=season)
        try:
            return athlete["id"], client.get_json(url, ttl=6 * 3600)
        except Exception as error:  # noqa: BLE001
            return athlete["id"], error

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, athlete) for athlete in athletes]
        for future in as_completed(futures):
            player_id, payload = future.result()
            found[player_id] = payload
    return found


def nba_values(cells: dict) -> dict[str, float]:
    """Box-score cells that were actually on the row. Missing steals or blocks stay missing."""
    values = {
        "points": num(cells.get("PTS")),
        "rebounds": num(cells.get("REB")),
        "assists": num(cells.get("AST")),
        "threes": made_of(cells.get("3PT")),
    }
    if "STL" in cells:
        values["steals"] = num(cells.get("STL"))
    if "BLK" in cells:
        values["blocks"] = num(cells.get("BLK"))
    return values


def _parse_logs(payload: dict, slate: date) -> list[LogGame]:
    labels = payload.get("labels") or []
    events = payload.get("events") or {}
    logs: list[LogGame] = []
    seen: set[str] = set()
    for season_type in payload.get("seasonTypes") or []:
        title = season_type.get("displayName") or ""
        if "Regular Season" not in title:
            continue
        for category in season_type.get("categories") or []:
            for row in category.get("events") or []:
                event_id = str(row.get("eventId") or "")
                meta = events.get(event_id)
                if not meta or event_id in seen:
                    continue
                cells = {}
                stats = row.get("stats") or []
                for index, label in enumerate(labels):
                    if index < len(stats):
                        cells[label] = stats[index]
                minutes = parse_minutes(cells.get("MIN"))
                if not minutes_count(minutes, "NBA"):
                    continue
                ct_date = parse_dt(meta["gameDate"]).astimezone(CT).date()
                if ct_date >= slate:
                    continue
                values = nba_values(cells)
                values["double_double"] = 1.0 if is_double_double(values) else 0.0
                opponent = meta.get("opponent") or {}
                logs.append(
                    LogGame(
                        game_id=event_id,
                        ct_date=ct_date,
                        home=meta.get("atVs") == "vs",
                        opponent=opponent.get("abbreviation") or "",
                        minutes=minutes,
                        values=values,
                    )
                )
                seen.add(event_id)
    logs.sort(key=lambda game: (game.ct_date, game.game_id))
    return logs


def _missing_usage(
    board: SportSlate,
    outs: dict[str, dict[str, str]],
    usage: dict[tuple[str, str], float],
    usage_name: dict[tuple[str, str], float],
    threshold: float,
) -> None:
    for team, players in outs.items():
        names: list[str] = []
        total = 0.0
        for key, name in players.items():
            ppg = usage.get((team, key))
            if ppg is None:
                ppg = usage_name.get((team, fold_name(name)))
            if ppg is None or ppg < threshold:
                continue
            total += ppg
            names.append(name)
        if names:
            board.missing_usage[team] = total
            board.out_names[team] = names
