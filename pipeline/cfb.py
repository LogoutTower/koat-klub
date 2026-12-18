"""College football window from ESPN's public scoreboard, team stats, and logs.

The window is the slate date through the next seven days, so a Friday board
still lists the weekend bowls. A counted game has a pass attempt, rush, target,
or reception. Neutral-site bowls do not get a home bump. Nothing here is filled
in when the feed omits it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

from pipeline.nfl import _attach_position_defense, _qualifies, _usage, parse_nfl_logs
from pipeline.types import GameInfo, PlayerSpot, SportSlate, TeamDefense
from pipeline.util import CT, HttpClient, fold_name, merge_logs, parse_dt

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={ymd}&limit=200"
STATS = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams/{team_id}/statistics"
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/injuries"
ROSTER = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams/{team_id}/roster"
GAMELOG = "https://site.web.api.espn.com/apis/common/v3/sports/football/college-football/athletes/{player_id}/gamelog?season={season}"
HEADSHOT = "https://a.espncdn.com/i/headshots/college-football/players/full/{player_id}.png"
WINDOW_DAYS = 7
SKILL = {"QB", "RB", "WR", "TE"}


def fetch_cfb(client: HttpClient, slate: date) -> SportSlate:
    board = SportSlate(sport="CFB", slate_date=slate)
    end = slate + timedelta(days=WINDOW_DAYS)
    events: dict[str, dict] = {}
    season_year = None
    postseason = False
    for offset in range(WINDOW_DAYS + 1):
        day = slate + timedelta(days=offset)
        try:
            payload = client.get_json(SCOREBOARD.format(ymd=day.strftime("%Y%m%d")), ttl=600)
        except Exception as error:  # noqa: BLE001
            board.warnings.append(f"CFB scoreboard for {day.isoformat()} failed: {error}")
            continue
        season = ((payload.get("leagues") or [{}])[0].get("season") or {})
        if season.get("year"):
            season_year = int(season["year"])
        raw_type = season.get("type") or {}
        season_type = raw_type.get("type") if isinstance(raw_type, dict) else raw_type
        if int(season_type or 0) == 3:
            postseason = True
        for event in payload.get("events") or []:
            event_id = str(event.get("id") or "")
            if event_id:
                events[event_id] = event
    if not season_year:
        board.warnings.append(f"No college football season covered {slate.isoformat()}.")
        return board
    board.season_year = season_year
    board.week_label = "CFP / Bowls" if postseason else "College football"
    teams: dict[str, dict] = {}
    for event in events.values():
        game = _game_from_event(event, teams, slate, end, board.week_label)
        if game:
            board.games.append(game)
    board.games.sort(key=lambda game: (game.start, game.id))
    if not board.games:
        board.warnings.append(f"No college football games from {slate.isoformat()} through {end.isoformat()}.")
        return board
    print(f"[cfb] {board.week_label} · {len(board.games)} games", flush=True)
    try:
        _load_defense(client, board, teams)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"CFB team stats failed: {error}")
    try:
        outs = _load_injuries(client, {str(info.get("id") or ""): abbrev for abbrev, info in teams.items()})
    except Exception as error:  # noqa: BLE001
        outs = {}
        board.warnings.append(f"CFB injuries failed: {error}")
    athletes = _roster_players(client, teams)
    print(f"[cfb] fetching {len(athletes)} game logs", flush=True)
    logs_by_id = _fetch_logs(client, [row["id"] for row in athletes], season_year)
    _place_players(board, athletes, logs_by_id, outs, season_year, client)
    team_rates = dict(board.position_allowed)
    team_league = dict(board.league_position_allowed)
    _attach_position_defense(board)
    board.position_allowed.update(team_rates)
    board.league_position_allowed.update(team_league)
    print(f"[cfb] {len(board.spots)} skill players in the window", flush=True)
    return board


def _game_from_event(event: dict, teams: dict[str, dict], slate: date, end: date, label: str) -> GameInfo | None:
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
    try:
        start = parse_dt(comp.get("date") or event.get("date") or "")
    except (TypeError, ValueError):
        return None
    start_day = start.astimezone(CT).date()
    if start_day < slate or start_day > end:
        return None
    teams[home_abbrev] = {"id": str(home_team.get("id") or ""), "name": home_team.get("displayName") or home_abbrev}
    teams[away_abbrev] = {"id": str(away_team.get("id") or ""), "name": away_team.get("displayName") or away_abbrev}
    state = ((comp.get("status") or {}).get("type") or {}).get("state")
    return GameInfo(
        id=str(event.get("id") or ""),
        sport="CFB",
        away=away_abbrev,
        home=home_abbrev,
        away_name=away_team.get("displayName") or away_abbrev,
        home_name=home_team.get("displayName") or home_abbrev,
        start=start,
        status={"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled"),
        week_label=label,
        featured=start_day == slate,
        neutral=bool(comp.get("neutralSite")),
    )


def _load_defense(client: HttpClient, board: SportSlate, teams: dict[str, dict]) -> None:
    rows: list[tuple[TeamDefense, dict[str, float]]] = []

    def one(abbrev: str):
        info = teams[abbrev]
        team_id = info.get("id") or ""
        if not team_id:
            return abbrev, None
        payload = client.get_json(STATS.format(team_id=team_id), ttl=3600)
        return abbrev, payload

    found: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, abbrev) for abbrev in teams]
        for future in as_completed(futures):
            try:
                abbrev, payload = future.result()
            except Exception:
                continue
            if isinstance(payload, dict):
                found[abbrev] = payload
    for abbrev, payload in found.items():
        parsed = _defense_from_stats(abbrev, teams[abbrev]["name"], payload)
        if parsed:
            rows.append(parsed)
    if not rows:
        return
    defenses = [row for row, _rates in rows]
    board.league_allowed = sum(row.allowed_per_game for row in defenses) / len(defenses)
    board.league_pace = sum(row.pace for row in defenses) / len(defenses)
    for rank, row in enumerate(sorted(defenses, key=lambda item: item.allowed_per_game), start=1):
        row.rank_against = rank
        board.defense[row.abbrev] = row
    rates: dict[str, list[float]] = {}
    for _row, position_rates in rows:
        for key, value in position_rates.items():
            board.position_allowed[key] = value
            _team, pos, stat = key.split("|")
            rates.setdefault(f"{pos}|{stat}", []).append(value)
    for key, values in rates.items():
        if len(values) >= 4:
            board.league_position_allowed[key] = sum(values) / len(values)


def _defense_from_stats(abbrev: str, name: str, payload: dict) -> tuple[TeamDefense, dict[str, float]] | None:
    results = payload.get("results") or {}
    own = _categories(results.get("stats"))
    opp = _categories(results.get("opponent"))
    games = _games(opp) or _games(own)
    scored = _points(own, games)
    allowed = _points(opp, games)
    if games <= 0 or scored is None or allowed is None or scored <= 0 or allowed <= 0:
        return None
    defense = TeamDefense(
        abbrev=abbrev,
        name=name,
        scored_per_game=scored,
        allowed_per_game=allowed,
        pace=scored + allowed,
        games_played=games,
    )
    rates: dict[str, float] = {}
    passing = opp.get("passing") or {}
    rushing = opp.get("rushing") or {}
    receiving = opp.get("receiving") or {}
    _put(rates, abbrev, "QB", "pass_yds", _per(passing, "passingYards", "passingYardsPerGame", games))
    _put(rates, abbrev, "QB", "completions", _per(passing, "completions", "", games))
    _put(rates, abbrev, "QB", "pass_tds", _per(passing, "passingTouchdowns", "", games))
    _put(rates, abbrev, "RB", "rush_yds", _per(rushing, "rushingYards", "rushingYardsPerGame", games))
    rec_yds = _per(receiving, "receivingYards", "receivingYardsPerGame", games)
    recs = _per(receiving, "receptions", "", games)
    # ESPN publishes team receiving, not a WR/TE split. Both positions share that figure.
    _put(rates, abbrev, "WR", "rec_yds", rec_yds)
    _put(rates, abbrev, "TE", "rec_yds", rec_yds)
    _put(rates, abbrev, "WR", "receptions", recs)
    _put(rates, abbrev, "TE", "receptions", recs)
    return defense, rates


def _categories(node) -> dict[str, dict[str, float]]:
    if isinstance(node, dict):
        cats = node.get("categories") or []
    elif isinstance(node, list):
        cats = node
    else:
        return {}
    found: dict[str, dict[str, float]] = {}
    for cat in cats:
        name = str(cat.get("name") or "").lower()
        stats: dict[str, float] = {}
        for item in cat.get("stats") or []:
            if isinstance(item.get("value"), (int, float)):
                stats[str(item.get("name") or "")] = float(item["value"])
        if name:
            found[name] = stats
    return found


def _games(categories: dict[str, dict[str, float]]) -> float:
    for name in ("passing", "rushing", "scoring", "receiving"):
        games = (categories.get(name) or {}).get("teamGamesPlayed") or 0
        if games > 0:
            return games
    return 0.0


def _points(categories: dict[str, dict[str, float]], games: float) -> float | None:
    scoring = categories.get("scoring") or {}
    if scoring.get("totalPointsPerGame"):
        return float(scoring["totalPointsPerGame"])
    if scoring.get("totalPoints") and games > 0:
        return float(scoring["totalPoints"]) / games
    return None


def _per(stats: dict[str, float], total: str, per_game: str, games: float) -> float | None:
    if per_game and stats.get(per_game):
        return float(stats[per_game])
    if stats.get(total) and games > 0:
        return float(stats[total]) / games
    return None


def _put(rates: dict[str, float], abbrev: str, pos: str, stat: str, value: float | None) -> None:
    if value is None or value <= 0:
        return
    rates[f"{abbrev}|{pos}|{stat}"] = value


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


def _roster_players(client: HttpClient, teams: dict[str, dict]) -> list[dict]:
    athletes: list[dict] = []

    def one(abbrev: str) -> list[dict]:
        info = teams[abbrev]
        team_id = info.get("id") or ""
        if not team_id:
            return []
        payload = client.get_json(ROSTER.format(team_id=team_id), ttl=3600)
        rows = []
        for group in payload.get("athletes") or []:
            if str(group.get("position") or "").lower() != "offense":
                continue
            for item in group.get("items") or []:
                person = item.get("athlete") or item
                raw = item.get("position") or person.get("position") or {}
                pos = str(raw.get("abbreviation") or "").upper() if isinstance(raw, dict) else str(raw or "").upper()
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
                        "team_name": info.get("name") or abbrev,
                        "headshot": HEADSHOT.format(player_id=player_id),
                    }
                )
        return rows

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, abbrev) for abbrev in teams]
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


def _fetch_logs(client: HttpClient, player_ids: list[str], season: int) -> dict[str, dict]:
    found: dict[str, dict] = {}

    def one(player_id: str):
        return player_id, client.get_json(GAMELOG.format(player_id=player_id, season=season), ttl=3600)

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(one, player_id) for player_id in player_ids]
        for future in as_completed(futures):
            try:
                player_id, payload = future.result()
            except Exception:
                continue
            if isinstance(payload, dict):
                found[player_id] = payload
    return found


def _place_players(board: SportSlate, athletes: list[dict], logs_by_id: dict, outs: dict, season: int, client: HttpClient) -> None:
    games_by_team: dict[str, GameInfo] = {}
    for game in board.games:
        games_by_team[game.home] = game
        games_by_team[game.away] = game
    qualified: list[tuple[dict, list]] = []
    for athlete in athletes:
        payload = logs_by_id.get(athlete["id"])
        if not isinstance(payload, dict):
            continue
        game = games_by_team.get(athlete["team"])
        before = game.start.astimezone(CT).date() if game else board.slate_date
        current = parse_nfl_logs(payload, before, include_postseason=True)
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
        if not game or not _qualifies(athlete["position"], current):
            if current:
                board.dvp_spots.append(_spot(athlete, game, current))
            continue
        qualified.append((athlete, current))
    prior_ids = [athlete["id"] for athlete, _logs in qualified]
    prior_payloads = _fetch_logs(client, prior_ids, season - 1) if prior_ids else {}
    for athlete, current in qualified:
        game = games_by_team[athlete["team"]]
        before = game.start.astimezone(CT).date()
        prior_payload = prior_payloads.get(athlete["id"])
        prior = parse_nfl_logs(prior_payload, before, include_postseason=True) if isinstance(prior_payload, dict) else []
        opponent, opponent_name, home = _opponent(game, athlete["team"])
        board.spots.append(
            PlayerSpot(
                sport="CFB",
                player_id=athlete["id"],
                player=athlete["name"],
                position=athlete["position"],
                team=athlete["team"],
                team_name=athlete["team_name"],
                opponent=opponent,
                opponent_name=opponent_name,
                home=False if game.neutral else home,
                neutral=game.neutral,
                game_id=game.id,
                start=game.start,
                headshot=athlete["headshot"],
                logs=current,
                history=merge_logs(current, prior),
            )
        )


def _spot(athlete: dict, game: GameInfo | None, logs: list) -> PlayerSpot:
    if game and athlete["team"] in {game.home, game.away}:
        opponent, opponent_name, home = _opponent(game, athlete["team"])
        start = game.start
        game_id = game.id
        neutral = game.neutral
        home = False if neutral else home
    else:
        opponent, opponent_name, home, neutral = "", "", False, False
        start = datetime.combine(logs[-1].ct_date, datetime.min.time(), CT)
        game_id = ""
    return PlayerSpot(
        sport="CFB",
        player_id=athlete["id"],
        player=athlete["name"],
        position=athlete["position"],
        team=athlete["team"],
        team_name=athlete["team_name"],
        opponent=opponent,
        opponent_name=opponent_name,
        home=home,
        neutral=neutral,
        game_id=game_id,
        start=start,
        headshot=athlete["headshot"],
        logs=logs,
        history=[],
    )


def _opponent(game: GameInfo, team: str) -> tuple[str, str, bool]:
    if team == game.home:
        return game.away, game.away_name, True
    return game.home, game.home_name, False
