"""NFL week from ESPN's public scoreboard, standings, injuries, and game logs.

A counted game has a pass attempt, rush, target, or reception. A zero line is
left out. Projections use those games. Nothing here is filled in when the feed
omits it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate, TeamDefense
from pipeline.util import CT, HttpClient, fold_name, merge_logs, num, parse_dt

SCOREBOARD_DAY = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={ymd}"
SCOREBOARD_WEEK = (
    "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?week={week}&seasontype={seasontype}&year={year}"
)
STANDINGS = "https://site.api.espn.com/apis/v2/sports/football/nfl/standings"
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries"
ROSTER = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team_id}/roster"
GAMELOG = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{player_id}/gamelog?season={season}"
HEADSHOT = "https://a.espncdn.com/i/headshots/nfl/players/full/{player_id}.png"

SKILL = {"QB", "RB", "WR", "TE"}
MIN_LOGS = 6
STAT_MAP = {
    "passingYards": "pass_yds",
    "passingTouchdowns": "pass_tds",
    "completions": "completions",
    "passingAttempts": "pass_att",
    "rushingYards": "rush_yds",
    "rushingTouchdowns": "rush_tds",
    "rushingAttempts": "rush_att",
    "receivingYards": "rec_yds",
    "receptions": "receptions",
    "receivingTargets": "targets",
    "receivingTouchdowns": "rec_tds",
}
TOUCH_KEYS = ("pass_att", "rush_att", "targets", "receptions", "pass_yds", "rush_yds", "rec_yds", "pass_tds", "rush_tds", "rec_tds")


def fetch_nfl(client: HttpClient, slate: date) -> SportSlate:
    board = SportSlate(sport="NFL", slate_date=slate)
    try:
        week, year, season_type = _resolve_week(client, slate)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NFL scoreboard failed: {error}")
        return board
    if not week or not year:
        board.warnings.append(f"No NFL week covered {slate.isoformat()}.")
        return board
    board.week = week
    board.season_year = year
    try:
        payload = client.get_json(
            SCOREBOARD_WEEK.format(week=week, seasontype=season_type, year=year),
            ttl=600,
        )
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NFL week scoreboard failed: {error}")
        return board
    board.week_label = str((payload.get("week") or {}).get("text") or f"Week {week}")
    teams: dict[str, dict] = {}
    for event in payload.get("events") or []:
        game = _game_from_event(event, teams, week, board.week_label, slate)
        if game:
            board.games.append(game)
    board.games.sort(key=lambda game: game.start)
    if not board.games:
        board.warnings.append(f"No NFL games in {board.week_label}.")
        return board
    print(f"[nfl] {board.week_label} · {len(board.games)} games", flush=True)
    try:
        id_to_abbrev = _load_defense(client, board)
    except Exception as error:  # noqa: BLE001
        id_to_abbrev = {}
        board.warnings.append(f"NFL standings failed: {error}")
    for abbrev, info in teams.items():
        if info.get("id"):
            id_to_abbrev[str(info["id"])] = abbrev
    try:
        outs = _load_injuries(client, id_to_abbrev)
    except Exception as error:  # noqa: BLE001
        outs = {}
        board.warnings.append(f"NFL injuries failed: {error}")
    playing = {game.home for game in board.games} | {game.away for game in board.games}
    athletes = _roster_players(client, teams, id_to_abbrev, playing)
    print(f"[nfl] fetching {len(athletes)} game logs", flush=True)
    logs_by_id = _fetch_logs(client, [row["id"] for row in athletes], year)
    _place_players(board, athletes, logs_by_id, outs, year, client)
    _attach_position_defense(board)
    print(f"[nfl] {len(board.spots)} skill players on the week", flush=True)
    return board


def _resolve_week(client: HttpClient, slate: date) -> tuple[int | None, int | None, int]:
    for delta in (0, -1, 1, -2, 2, -3, 3, -4, 4):
        day = slate + timedelta(days=delta)
        payload = client.get_json(SCOREBOARD_DAY.format(ymd=day.strftime("%Y%m%d")), ttl=600)
        week = (payload.get("week") or {}).get("number")
        events = payload.get("events") or []
        season = ((payload.get("leagues") or [{}])[0].get("season") or {})
        year = season.get("year")
        raw_type = season.get("type") or {}
        if isinstance(raw_type, dict):
            season_type = raw_type.get("type") or raw_type.get("id") or 2
        else:
            season_type = raw_type or 2
        if week and events and year:
            return int(week), int(year), int(season_type)
    return None, None, 2


def _game_from_event(event: dict, teams: dict[str, dict], week: int, label: str, slate: date) -> GameInfo | None:
    comp = (event.get("competitions") or [{}])[0]
    competitors = comp.get("competitors") or []
    home = next((row for row in competitors if row.get("homeAway") == "home"), None)
    away = next((row for row in competitors if row.get("homeAway") == "away"), None)
    if not home or not away:
        return None
    home_team = home.get("team") or {}
    away_team = away.get("team") or {}
    home_abbrev = home_team.get("abbreviation") or ""
    away_abbrev = away_team.get("abbreviation") or ""
    if not home_abbrev or not away_abbrev:
        return None
    teams[home_abbrev] = {"id": str(home_team.get("id") or ""), "name": home_team.get("displayName") or home_abbrev}
    teams[away_abbrev] = {"id": str(away_team.get("id") or ""), "name": away_team.get("displayName") or away_abbrev}
    state = ((comp.get("status") or {}).get("type") or {}).get("state")
    start = parse_dt(comp.get("date") or event.get("date") or "")
    return GameInfo(
        id=str(event.get("id") or ""),
        sport="NFL",
        away=away_abbrev,
        home=home_abbrev,
        away_name=away_team.get("displayName") or away_abbrev,
        home_name=home_team.get("displayName") or home_abbrev,
        start=start,
        status={"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled"),
        week=week,
        week_label=label,
        featured=start.astimezone(CT).date() == slate,
    )


def _load_defense(client: HttpClient, board: SportSlate) -> dict[str, str]:
    payload = client.get_json(STANDINGS, ttl=3600)
    entries: list[dict] = []
    _walk_entries(payload, entries)
    id_to_abbrev: dict[str, str] = {}
    rows: list[TeamDefense] = []
    for entry in entries:
        team = entry.get("team") or {}
        abbrev = team.get("abbreviation") or ""
        if not abbrev:
            continue
        stats = {item.get("name") or item.get("abbreviation"): item for item in entry.get("stats") or []}
        wins = _stat_num(stats.get("wins"))
        losses = _stat_num(stats.get("losses"))
        ties = _stat_num(stats.get("ties"))
        games = wins + losses + ties
        points_for = _stat_num(stats.get("pointsFor"))
        points_against = _stat_num(stats.get("pointsAgainst"))
        if games <= 0 or points_for <= 0 or points_against <= 0:
            continue
        scored = points_for / games
        allowed = points_against / games
        rows.append(
            TeamDefense(
                abbrev=abbrev,
                name=team.get("displayName") or abbrev,
                scored_per_game=scored,
                allowed_per_game=allowed,
                pace=scored + allowed,
                games_played=games,
            )
        )
        if team.get("id"):
            id_to_abbrev[str(team["id"])] = abbrev
    if not rows:
        return id_to_abbrev
    board.league_allowed = sum(row.allowed_per_game for row in rows) / len(rows)
    board.league_pace = sum(row.pace for row in rows) / len(rows)
    ordered = sorted(rows, key=lambda row: row.allowed_per_game)
    for rank, row in enumerate(ordered, start=1):
        row.rank_against = rank
        board.defense[row.abbrev] = row
    return id_to_abbrev


def _walk_entries(node, found: list[dict]) -> None:
    if isinstance(node, dict):
        found.extend(((node.get("standings") or {}).get("entries") or []))
        for child in node.get("children") or []:
            _walk_entries(child, found)
    elif isinstance(node, list):
        for child in node:
            _walk_entries(child, found)


def _stat_num(item: dict | None) -> float:
    if not item:
        return 0.0
    if isinstance(item.get("value"), (int, float)):
        return float(item["value"])
    return num(item.get("displayValue"))


def _load_injuries(client: HttpClient, id_to_abbrev: dict[str, str]) -> dict[str, dict[str, str]]:
    payload = client.get_json(INJURIES, ttl=600)
    outs: dict[str, dict[str, str]] = {}
    for block in payload.get("injuries") or []:
        abbrev = id_to_abbrev.get(str(block.get("id") or ""))
        if not abbrev:
            continue
        for item in block.get("injuries") or []:
            status = str(item.get("status") or "").lower()
            if not status.startswith("out"):
                continue
            athlete = item.get("athlete") or {}
            name = athlete.get("displayName") or ""
            player_id = str(athlete.get("id") or "")
            if name:
                outs.setdefault(abbrev, {})[player_id or fold_name(name)] = name
    return outs


def _roster_players(client: HttpClient, teams: dict[str, dict], id_to_abbrev: dict[str, str], playing: set[str]) -> list[dict]:
    by_id = {team_id: abbrev for team_id, abbrev in id_to_abbrev.items()}
    for abbrev, info in teams.items():
        if info.get("id"):
            by_id[str(info["id"])] = abbrev
    names = {abbrev: (teams.get(abbrev) or {}).get("name") or abbrev for abbrev in set(by_id.values())}
    athletes: list[dict] = []

    def one(team_id: str) -> list[dict]:
        abbrev = by_id.get(team_id) or ""
        payload = client.get_json(ROSTER.format(team_id=team_id), ttl=3600)
        rows = []
        for group in payload.get("athletes") or []:
            if str(group.get("position") or "").lower() != "offense":
                continue
            for item in group.get("items") or []:
                person, pos = _person(item)
                player_id = str(person.get("id") or "")
                name = person.get("displayName") or ""
                if not player_id or not name or pos not in SKILL:
                    continue
                rows.append(
                    {
                        "id": player_id,
                        "name": name,
                        "position": pos,
                        "team": abbrev,
                        "team_name": names.get(abbrev) or abbrev,
                        "playing": abbrev in playing,
                        "headshot": HEADSHOT.format(player_id=player_id),
                    }
                )
        return rows

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, team_id) for team_id in by_id]
        for future in as_completed(futures):
            try:
                athletes.extend(future.result())
            except Exception:
                continue
    unique = []
    seen: set[str] = set()
    for athlete in athletes:
        if athlete["id"] in seen:
            continue
        seen.add(athlete["id"])
        unique.append(athlete)
    return unique


def _person(item: dict) -> tuple[dict, str]:
    person = item.get("athlete") or item
    raw = item.get("position") or person.get("position") or {}
    if isinstance(raw, dict):
        pos = str(raw.get("abbreviation") or "").upper()
    else:
        pos = str(raw or "").upper()
    return person, pos


def _fetch_logs(client: HttpClient, player_ids: list[str], season: int) -> dict[str, dict | Exception]:
    found: dict[str, dict | Exception] = {}

    def one(player_id: str):
        return player_id, client.get_json(GAMELOG.format(player_id=player_id, season=season), ttl=3600)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, player_id) for player_id in player_ids]
        for future in as_completed(futures):
            try:
                player_id, payload = future.result()
            except Exception as error:  # noqa: BLE001
                continue
            found[player_id] = payload
    return found


def _place_players(board: SportSlate, athletes: list[dict], logs_by_id: dict, outs: dict, season: int, client: HttpClient) -> None:
    games_by_team: dict[str, GameInfo] = {}
    for game in board.games:
        games_by_team[game.home] = game
        games_by_team[game.away] = game
    qualified: list[tuple[dict, list[LogGame]]] = []
    for athlete in athletes:
        payload = logs_by_id.get(athlete["id"])
        if not isinstance(payload, dict):
            continue
        game = games_by_team.get(athlete["team"])
        before = game.start.astimezone(CT).date() if game else board.slate_date
        current = parse_nfl_logs(payload, before)
        out_names = outs.get(athlete["team"], {})
        out = athlete["id"] in out_names or fold_name(athlete["name"]) in {fold_name(name) for name in out_names.values()}
        if out:
            board.out_names.setdefault(athlete["team"], [])
            if athlete["name"] not in board.out_names[athlete["team"]]:
                board.out_names[athlete["team"]].append(athlete["name"])
            if current:
                usage = _usage(athlete["position"], current)
                if usage >= 40:
                    board.missing_usage[athlete["team"]] = board.missing_usage.get(athlete["team"], 0.0) + usage
            continue
        spot_logs = current
        if not athlete["playing"] or not game:
            if spot_logs:
                board.dvp_spots.append(_spot(athlete, game, spot_logs, []))
            continue
        if not _qualifies(athlete["position"], spot_logs):
            if spot_logs:
                board.dvp_spots.append(_spot(athlete, game, spot_logs, []))
            continue
        qualified.append((athlete, spot_logs))
    prior_ids = [athlete["id"] for athlete, _logs in qualified]
    prior_payloads = _fetch_logs(client, prior_ids, season - 1) if prior_ids else {}
    for athlete, current in qualified:
        game = games_by_team[athlete["team"]]
        before = game.start.astimezone(CT).date()
        prior_payload = prior_payloads.get(athlete["id"])
        prior = parse_nfl_logs(prior_payload, before) if isinstance(prior_payload, dict) else []
        opponent, opponent_name, home = _opponent(game, athlete["team"])
        board.spots.append(
            PlayerSpot(
                sport="NFL",
                player_id=athlete["id"],
                player=athlete["name"],
                position=athlete["position"],
                team=athlete["team"],
                team_name=athlete["team_name"],
                opponent=opponent,
                opponent_name=opponent_name,
                home=home,
                game_id=game.id,
                start=game.start,
                headshot=athlete["headshot"],
                logs=current,
                history=merge_logs(current, prior),
            )
        )


def _spot(athlete: dict, game: GameInfo | None, logs: list[LogGame], history: list[LogGame]) -> PlayerSpot:
    if game and athlete["team"] in {game.home, game.away}:
        opponent, opponent_name, home = _opponent(game, athlete["team"])
        start = game.start
        game_id = game.id
    else:
        opponent, opponent_name, home = "", "", False
        start = datetime.combine(logs[-1].ct_date, datetime.min.time(), CT)
        game_id = ""
    return PlayerSpot(
        sport="NFL",
        player_id=athlete["id"],
        player=athlete["name"],
        position=athlete["position"],
        team=athlete["team"],
        team_name=athlete["team_name"],
        opponent=opponent,
        opponent_name=opponent_name,
        home=home,
        game_id=game_id,
        start=start,
        headshot=athlete["headshot"],
        logs=logs,
        history=history,
    )


def _opponent(game: GameInfo, team: str) -> tuple[str, str, bool]:
    if team == game.home:
        return game.away, game.away_name, True
    return game.home, game.home_name, False


def _usage(position: str, logs: list[LogGame]) -> float:
    if position == "QB":
        return sum(game.values.get("pass_yds", 0.0) for game in logs) / len(logs)
    return sum(game.values.get("rush_yds", 0.0) + game.values.get("rec_yds", 0.0) for game in logs) / len(logs)


def _qualifies(position: str, logs: list[LogGame]) -> bool:
    if len(logs) < MIN_LOGS:
        return False
    def avg(stat: str) -> float:
        return sum(game.values.get(stat, 0.0) for game in logs) / len(logs)
    if position == "QB":
        return avg("pass_yds") >= 140
    if position == "RB":
        return avg("rush_yds") >= 18 or avg("rec_yds") >= 15 or avg("receptions") >= 2.5
    if position in {"WR", "TE"}:
        return avg("rec_yds") >= 18 or avg("receptions") >= 2.5
    return False


def parse_nfl_logs(payload: dict, before: date, *, include_postseason: bool = False) -> list[LogGame]:
    """Counted games before `before`. A zero snap line is dropped.

    Regular season is the sample. Postseason games are included only when the
    caller asks, and only if they were already played.
    """
    if not isinstance(payload, dict):
        return []
    events = payload.get("events") or {}
    top_names = payload.get("names") or []
    by_id: dict[str, LogGame] = {}
    for season in payload.get("seasonTypes") or []:
        label = str(season.get("displayName") or "")
        if not _keep_season(label, include_postseason):
            continue
        for category in season.get("categories") or []:
            names = category.get("names") or top_names
            for event in category.get("events") or []:
                event_id = str(event.get("eventId") or "")
                info = events.get(event_id) or {}
                values = map_stat_row(names, event.get("stats") or [])
                if not played_snap(values):
                    continue
                try:
                    when = parse_dt(info.get("gameDate") or "")
                except (TypeError, ValueError):
                    continue
                ct_day = when.astimezone(CT).date()
                if ct_day >= before:
                    continue
                opponent = ((info.get("opponent") or {}).get("abbreviation")) or ""
                home = str(info.get("atVs") or "").lower() in {"vs", "vs."}
                current = by_id.get(event_id)
                if current:
                    current.values.update(values)
                    if "rush_tds" in current.values or "rec_tds" in current.values:
                        current.values["td_total"] = current.values.get("rush_tds", 0.0) + current.values.get("rec_tds", 0.0)
                    continue
                by_id[event_id] = LogGame(
                    game_id=event_id,
                    ct_date=ct_day,
                    home=home,
                    opponent=opponent,
                    minutes=1.0,
                    values=values,
                )
    return sorted(by_id.values(), key=lambda game: (game.ct_date, game.game_id))


def _keep_season(label: str, include_postseason: bool) -> bool:
    text = label.lower()
    if "preseason" in text or "pre-season" in text:
        return False
    if "regular" in text:
        return True
    if not include_postseason:
        return False
    return any(word in text for word in ("post", "bowl", "playoff", "cfp"))


def map_stat_row(names: list, cells: list) -> dict[str, float]:
    values: dict[str, float] = {}
    for name, cell in zip(names, cells):
        key = STAT_MAP.get(str(name))
        if not key:
            continue
        values[key] = num(cell)
    if "rush_tds" in values or "rec_tds" in values:
        values["td_total"] = values.get("rush_tds", 0.0) + values.get("rec_tds", 0.0)
    return values


def played_snap(values: dict[str, float]) -> bool:
    return any(float(values.get(key) or 0) > 0 for key in TOUCH_KEYS)


def _attach_position_defense(board: SportSlate) -> None:
    """Position yards allowed, only when at least five games and four teams exist."""
    cells: dict[tuple, float] = {}
    for spot in list(board.spots) + list(board.dvp_spots):
        pos = (spot.position or "").upper()
        if pos not in SKILL:
            continue
        for log in spot.logs:
            if not log.opponent:
                continue
            for stat, value in log.values.items():
                if stat not in {"pass_yds", "pass_tds", "completions", "rush_yds", "rec_yds", "receptions", "td_total"}:
                    continue
                key = (log.opponent, pos, stat, log.game_id)
                cells[key] = cells.get(key, 0.0) + float(value)
    grouped: dict[tuple, list[float]] = {}
    for (opponent, pos, stat, _game_id), total in cells.items():
        grouped.setdefault((opponent, pos, stat), []).append(total)
    league: dict[tuple, list[float]] = {}
    for (opponent, pos, stat), totals in grouped.items():
        if len(totals) < 5:
            continue
        average = sum(totals) / len(totals)
        board.position_allowed[f"{opponent}|{pos}|{stat}"] = average
        league.setdefault((pos, stat), []).append(average)
    for (pos, stat), averages in league.items():
        if len(averages) < 4:
            continue
        board.league_position_allowed[f"{pos}|{stat}"] = sum(averages) / len(averages)
