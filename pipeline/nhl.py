"""NHL slate from the public NHL API, plus the ESPN injury report."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

from pipeline.types import GameInfo, LogGame, PlayerSpot, SportSlate, TeamDefense
from pipeline.util import HttpClient, fold_name, merge_logs, minutes_count, parse_dt, parse_minutes

SCHEDULE = "https://api-web.nhle.com/v1/schedule/{day}"
STANDINGS = "https://api-web.nhle.com/v1/standings/now"
CLUB_STATS = "https://api-web.nhle.com/v1/club-stats/{team}/now"
GAMELOG = "https://api-web.nhle.com/v1/player/{player_id}/game-log/{season}/2"
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"


def fetch_nhl(client: HttpClient, slate: date) -> SportSlate:
    board = SportSlate(sport="NHL", slate_date=slate)
    season = _season_id(slate)
    try:
        schedule = client.get_json(SCHEDULE.format(day=slate.isoformat()), ttl=600)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NHL schedule failed: {error}")
        return board
    names: dict[str, str] = {}
    for week in schedule.get("gameWeek") or []:
        if week.get("date") != slate.isoformat():
            continue
        for game in week.get("games") or []:
            parsed = _game_from_api(game, names)
            if parsed:
                board.games.append(parsed)
    if not board.games:
        board.warnings.append(f"No NHL games on {slate.isoformat()}.")
        return board
    print(f"[nhl] {len(board.games)} games", flush=True)
    try:
        _load_defense(client, board)
    except Exception as error:  # noqa: BLE001
        board.warnings.append(f"NHL standings failed: {error}")
    try:
        injuries = _load_injuries(client, names)
    except Exception as error:  # noqa: BLE001
        injuries = {}
        board.warnings.append(f"NHL injuries failed: {error}")
    club: dict[str, dict] = {}
    teams = sorted({game.home for game in board.games} | {game.away for game in board.games})
    # League shot profile needs every club, not just tonight's.
    all_abbrevs = sorted(set(board.defense) | set(teams))
    print(f"[nhl] club stats for {len(all_abbrevs)} teams", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_club, client, abbrev): abbrev for abbrev in all_abbrevs}
        for future in as_completed(futures):
            abbrev = futures[future]
            try:
                club[abbrev] = future.result()
            except Exception as error:  # noqa: BLE001
                board.warnings.append(f"NHL club stats {abbrev} failed: {error}")
    _apply_shots(board, club)
    candidates = _candidates(board, club, names, injuries)
    print(f"[nhl] fetching {len(candidates)} game logs", flush=True)
    logs = _fetch_logs(client, candidates, season)
    prior_logs = _fetch_logs(client, candidates, _prior_season_id(season))
    print(f"[nhl] prior season {_prior_season_id(season)} logs fetched", flush=True)
    for player in candidates:
        payload = logs.get(player["id"])
        if isinstance(payload, Exception):
            board.warnings.append(f"NHL log skipped for {player['name']}: {payload}")
            continue
        current = _parse_logs(payload if isinstance(payload, dict) else {}, slate)
        prior_payload = prior_logs.get(player["id"])
        prior = _parse_logs(prior_payload, slate) if isinstance(prior_payload, dict) else []
        history = merge_logs(current, prior)
        if player["out"]:
            continue
        if len(current) < 8:
            continue
        toi = sum(game.minutes for game in current) / len(current)
        if toi < 12:
            continue
        board.spots.append(
            PlayerSpot(
                sport="NHL",
                player_id=player["id"],
                player=player["name"],
                position=player["position"],
                team=player["team"],
                team_name=player["team_name"],
                opponent=player["opponent"],
                opponent_name=player["opponent_name"],
                home=player["home"],
                game_id=player["game_id"],
                start=player["start"],
                headshot=player["headshot"],
                logs=current,
                history=history,
            )
        )
    print(f"[nhl] {len(board.spots)} skaters", flush=True)
    goalies = _goalie_candidates(board, club, names, injuries)
    print(f"[nhl] fetching {len(goalies)} goalie logs", flush=True)
    goalie_logs = _fetch_logs(client, goalies, season)
    goalie_prior = _fetch_logs(client, goalies, _prior_season_id(season))
    for player in goalies:
        payload = goalie_logs.get(player["id"])
        if isinstance(payload, Exception):
            board.warnings.append(f"NHL goalie log skipped for {player['name']}: {payload}")
            continue
        current = _parse_logs(payload if isinstance(payload, dict) else {}, slate)
        prior_payload = goalie_prior.get(player["id"])
        prior = _parse_logs(prior_payload, slate) if isinstance(prior_payload, dict) else []
        if player["out"] or not current:
            continue
        board.goalies.append(
            PlayerSpot(
                sport="NHL",
                player_id=player["id"],
                player=player["name"],
                position="G",
                team=player["team"],
                team_name=player["team_name"],
                opponent=player["opponent"],
                opponent_name=player["opponent_name"],
                home=player["home"],
                game_id=player["game_id"],
                start=player["start"],
                headshot=player["headshot"],
                logs=current,
                history=merge_logs(current, prior),
            )
        )
    print(f"[nhl] {len(board.goalies)} goalies", flush=True)
    return board


def _season_id(slate: date) -> str:
    start = slate.year if slate.month >= 9 else slate.year - 1
    return f"{start}{start + 1}"


def _prior_season_id(season: str) -> str:
    start = int(season[:4]) - 1
    return f"{start}{start + 1}"


def _full_name(team: dict) -> str:
    place = (team.get("placeName") or {}).get("default") or ""
    common = (team.get("commonName") or {}).get("default") or ""
    return f"{place} {common}".strip()


def _game_from_api(game: dict, names: dict[str, str]) -> GameInfo | None:
    schedule_state = str(game.get("gameScheduleState") or "OK").upper()
    if schedule_state not in {"OK", ""}:
        return None
    state = game.get("gameState")
    if state in {"OFF", "FINAL"}:
        status = "final"
    elif state in {"LIVE", "CRIT"}:
        status = "in_progress"
    elif state in {"FUT", "PRE"}:
        status = "scheduled"
    else:
        return None
    away = game.get("awayTeam") or {}
    home = game.get("homeTeam") or {}
    away_abbrev = away.get("abbrev")
    home_abbrev = home.get("abbrev")
    if not away_abbrev or not home_abbrev:
        return None
    names[away_abbrev] = _full_name(away)
    names[home_abbrev] = _full_name(home)
    return GameInfo(
        id=str(game.get("id")),
        sport="NHL",
        away=away_abbrev,
        home=home_abbrev,
        away_name=names[away_abbrev],
        home_name=names[home_abbrev],
        start=parse_dt(game["startTimeUTC"]),
        status=status,
    )


def _load_defense(client: HttpClient, board: SportSlate) -> None:
    payload = client.get_json(STANDINGS, ttl=3 * 3600)
    rows: list[TeamDefense] = []
    for row in payload.get("standings") or []:
        abbrev = (row.get("teamAbbrev") or {}).get("default")
        played = float(row.get("gamesPlayed") or 0)
        if not abbrev or played <= 0:
            continue
        scored = float(row.get("goalFor") or 0) / played
        allowed = float(row.get("goalAgainst") or 0) / played
        name = (row.get("teamName") or {}).get("default") or abbrev
        # Standings use placeName/commonName on some payloads and teamName on others.
        if isinstance(row.get("teamCommonName"), dict) or isinstance(row.get("placeName"), dict):
            place = (row.get("placeName") or {}).get("default") or ""
            common = (row.get("teamCommonName") or {}).get("default") or ""
            if place or common:
                name = f"{place} {common}".strip()
        rows.append(
            TeamDefense(
                abbrev=abbrev,
                name=name,
                scored_per_game=scored,
                allowed_per_game=allowed,
                pace=scored + allowed,
                games_played=played,
            )
        )
    rows.sort(key=lambda item: item.allowed_per_game)
    for rank, item in enumerate(rows, start=1):
        item.rank_against = rank
        board.defense[item.abbrev] = item
    if rows:
        board.league_allowed = sum(item.allowed_per_game for item in rows) / len(rows)
        board.league_pace = sum(item.pace for item in rows) / len(rows)


def _club(client: HttpClient, abbrev: str) -> dict:
    return client.get_json(CLUB_STATS.format(team=abbrev), ttl=6 * 3600)


def _apply_shots(board: SportSlate, club: dict[str, dict]) -> None:
    shots: list[tuple[str, float]] = []
    for abbrev, defense in board.defense.items():
        payload = club.get(abbrev) or {}
        played = float(defense.games_played or 0)
        if played <= 0:
            skaters = payload.get("skaters") or []
            if skaters:
                played = max(float(skater.get("gamesPlayed") or 0) for skater in skaters)
        against = sum(float(goalie.get("shotsAgainst") or 0) for goalie in payload.get("goalies") or [])
        if played > 0 and against > 0:
            defense.shots_against_per_game = against / played
            shots.append((abbrev, defense.shots_against_per_game))
        taken = sum(float(skater.get("shots") or 0) for skater in payload.get("skaters") or [])
        if played > 0 and taken > 0:
            defense.shots_for_per_game = taken / played
    if not shots:
        return
    board.league_shots_against = sum(value for _abbrev, value in shots) / len(shots)
    ordered = sorted(shots, key=lambda item: item[1])
    for rank, (abbrev, _value) in enumerate(ordered, start=1):
        board.defense[abbrev].shots_rank = rank


def _load_injuries(client: HttpClient, names: dict[str, str]) -> dict[str, set[str]]:
    payload = client.get_json(INJURIES, ttl=600)
    by_name = {fold_name(full): abbrev for abbrev, full in names.items()}
    # Also match the defense/club city+nickname once names exist.
    found: dict[str, set[str]] = {}
    for block in payload.get("injuries") or []:
        label = block.get("displayName") or ""
        abbrev = by_name.get(fold_name(label))
        if not abbrev:
            continue
        for item in block.get("injuries") or []:
            status = (item.get("status") or "").lower()
            if status not in {"out", "injured reserve"} and not status.startswith("out"):
                continue
            athlete = item.get("athlete") or {}
            name = athlete.get("displayName") or ""
            if name:
                found.setdefault(abbrev, set()).add(fold_name(name))
    return found


def _person(row: dict) -> str:
    first = row.get("firstName")
    last = row.get("lastName")
    if isinstance(first, dict):
        first = first.get("default") or ""
    if isinstance(last, dict):
        last = last.get("default") or ""
    return f"{first or ''} {last or ''}".strip()


def _toi_minutes(value: float) -> float:
    # The club endpoint reports average TOI in seconds (about 1000 for a regular).
    if value <= 0:
        return 0.0
    if value < 80:
        return value
    return value / 60.0


def _candidates(board: SportSlate, club: dict[str, dict], names: dict[str, str], injuries: dict[str, set[str]]) -> list[dict]:
    players: list[dict] = []
    for game in board.games:
        for abbrev, opponent, home in (
            (game.home, game.away, True),
            (game.away, game.home, False),
        ):
            payload = club.get(abbrev) or {}
            rows = []
            missing = 0.0
            missing_names: list[str] = []
            out_names = injuries.get(abbrev, set())
            for skater in payload.get("skaters") or []:
                played = float(skater.get("gamesPlayed") or 0)
                points = float(skater.get("points") or 0)
                per_game = points / played if played else 0.0
                name = _person(skater)
                if fold_name(name) in out_names and per_game >= 0.70:
                    missing += per_game
                    missing_names.append(name)
                toi = _toi_minutes(float(skater.get("avgTimeOnIcePerGame") or 0))
                if played < 10 or toi < 13:
                    continue
                if (skater.get("positionCode") or "") == "G":
                    continue
                rows.append((toi, skater, name))
            if missing_names:
                board.missing_usage[abbrev] = missing
                board.out_names[abbrev] = missing_names
            rows.sort(key=lambda item: item[0], reverse=True)
            for _toi, skater, name in rows[:12]:
                players.append(
                    {
                        "id": str(skater.get("playerId")),
                        "name": name,
                        "position": skater.get("positionCode") or "",
                        "team": abbrev,
                        "team_name": names.get(abbrev, abbrev),
                        "opponent": opponent,
                        "opponent_name": names.get(opponent, opponent),
                        "home": home,
                        "game_id": game.id,
                        "start": game.start,
                        "headshot": skater.get("headshot"),
                        "out": fold_name(name) in out_names,
                    }
                )
    return players


def _goalie_candidates(board: SportSlate, club: dict[str, dict], names: dict[str, str], injuries: dict[str, set[str]]) -> list[dict]:
    players: list[dict] = []
    for game in board.games:
        for abbrev, opponent, home in (
            (game.home, game.away, True),
            (game.away, game.home, False),
        ):
            payload = club.get(abbrev) or {}
            out_names = injuries.get(abbrev, set())
            rows = []
            for goalie in payload.get("goalies") or []:
                played = float(goalie.get("gamesPlayed") or 0)
                if played < 3:
                    continue
                rows.append((played, goalie, _person(goalie)))
            rows.sort(key=lambda item: item[0], reverse=True)
            for _played, goalie, name in rows[:3]:
                if not name:
                    continue
                players.append(
                    {
                        "id": str(goalie.get("playerId")),
                        "name": name,
                        "position": "G",
                        "team": abbrev,
                        "team_name": names.get(abbrev, abbrev),
                        "opponent": opponent,
                        "opponent_name": names.get(opponent, opponent),
                        "home": home,
                        "game_id": game.id,
                        "start": game.start,
                        "headshot": goalie.get("headshot"),
                        "out": fold_name(name) in out_names,
                    }
                )
    return players


def nhl_values(game: dict) -> dict[str, float]:
    """Only keys present on the NHL game log. Saves are shots against minus goals against."""
    values: dict[str, float] = {}
    if "goals" in game:
        values["goals"] = float(game.get("goals") or 0)
    if "assists" in game:
        values["assists"] = float(game.get("assists") or 0)
    if "points" in game:
        values["points"] = float(game.get("points") or 0)
    elif "goals" in values and "assists" in values:
        values["points"] = values["goals"] + values["assists"]
    if "shots" in game:
        values["sog"] = float(game.get("shots") or 0)
    if "shotsAgainst" in game and "goalsAgainst" in game:
        shots = float(game.get("shotsAgainst") or 0)
        allowed = float(game.get("goalsAgainst") or 0)
        if shots >= allowed:
            values["saves"] = shots - allowed
    return values


def _fetch_logs(client: HttpClient, players: list[dict], season: str) -> dict[str, dict | Exception]:
    found: dict[str, dict | Exception] = {}

    def one(player: dict) -> tuple[str, dict | Exception]:
        if player["out"]:
            return player["id"], {}
        try:
            return player["id"], client.get_json(GAMELOG.format(player_id=player["id"], season=season), ttl=6 * 3600)
        except Exception as error:  # noqa: BLE001
            return player["id"], error

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(one, player) for player in players]
        for future in as_completed(futures):
            player_id, payload = future.result()
            found[player_id] = payload
    return found


def _parse_logs(payload: dict, slate: date) -> list[LogGame]:
    logs: list[LogGame] = []
    seen: set[str] = set()
    for game in payload.get("gameLog") or []:
        game_id = str(game.get("gameId") or "")
        if not game_id or game_id in seen:
            continue
        try:
            played = date.fromisoformat(game["gameDate"])
        except (KeyError, ValueError):
            continue
        if played >= slate:
            continue
        minutes = parse_minutes(game.get("toi"))
        if not minutes_count(minutes, "NHL"):
            continue
        logs.append(
            LogGame(
                game_id=game_id,
                ct_date=played,
                home=game.get("homeRoadFlag") == "H",
                opponent=game.get("opponentAbbrev") or "",
                minutes=minutes,
                values=nhl_values(game),
            )
        )
        seen.add(game_id)
    logs.sort(key=lambda item: (item.ct_date, item.game_id))
    return logs
