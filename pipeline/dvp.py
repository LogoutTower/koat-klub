"""Defense versus position, summed from player logs already on the slate.

A cell is one game: the stats of every logged player at that position against
the opponent, added together. Rank 1 allows the most. Fewer than five games
stays blank.
"""

from __future__ import annotations

from pipeline.model import counting_logs
from pipeline.types import SportSlate

MIN_GAMES = 5
NBA_POS = ("G", "F", "C")
NHL_POS = ("F", "D")
NFL_POS = ("QB", "RB", "WR", "TE")
NBA_STATS = ("points", "rebounds", "assists", "threes")
NHL_STATS = ("sog", "points")
NFL_STATS = {
    "QB": ("pass_yds", "pass_tds", "completions", "rush_yds"),
    "RB": ("rush_yds", "receptions", "rec_yds"),
    "WR": ("rec_yds", "receptions"),
    "TE": ("rec_yds", "receptions"),
}
LABELS = {
    "points": "Points",
    "rebounds": "Rebounds",
    "assists": "Assists",
    "threes": "3PM",
    "sog": "Shots",
    "pass_yds": "Pass Yds",
    "pass_tds": "Pass TD",
    "completions": "Comp",
    "rush_yds": "Rush Yds",
    "rec_yds": "Rec Yds",
    "receptions": "Rec",
}


def position_bucket(sport: str, position: str) -> str | None:
    text = (position or "").upper().replace(" ", "")
    if not text:
        return None
    primary = text.split("-")[0].split("/")[0]
    if sport in {"NFL", "CFB"}:
        return primary if primary in NFL_POS else None
    if sport == "NBA":
        if primary in {"G", "PG", "SG"}:
            return "G"
        if primary in {"F", "SF", "PF"}:
            return "F"
        if primary == "C":
            return "C"
        return None
    if primary in {"D", "LD", "RD"}:
        return "D"
    if primary in {"G", "GK"}:
        return None
    if primary in {"F", "C", "L", "R", "LW", "RW", "W"}:
        return "F"
    return None


def _plan(sport: str) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]]]:
    if sport == "NBA":
        return NBA_POS, {pos: NBA_STATS for pos in NBA_POS}
    if sport in {"NFL", "CFB"}:
        return NFL_POS, NFL_STATS
    return NHL_POS, {pos: NHL_STATS for pos in NHL_POS}


def build_dvp(slates: list[SportSlate]) -> dict:
    games: dict[tuple, dict] = {}
    names: dict[tuple, str] = {}
    seen: set[tuple] = set()
    for slate in slates:
        positions, stats_for = _plan(slate.sport)
        for defense in slate.defense.values():
            names[(slate.sport, defense.abbrev)] = defense.name
        for game in slate.games:
            names[(slate.sport, game.home)] = game.home_name
            names[(slate.sport, game.away)] = game.away_name
        for spot in list(slate.spots) + list(slate.goalies) + list(getattr(slate, "dvp_spots", []) or []):
            ident = (slate.sport, str(spot.player_id))
            if ident in seen:
                continue
            seen.add(ident)
            bucket = position_bucket(slate.sport, spot.position)
            if bucket not in positions:
                continue
            group_stats = stats_for.get(bucket) or ()
            for log in counting_logs(spot.logs, slate.sport):
                if not log.opponent:
                    continue
                key = (slate.sport, log.opponent, bucket, log.game_id)
                cell = games.setdefault(key, {"missing": set(), "values": {stat: 0.0 for stat in group_stats}})
                for stat in group_stats:
                    if stat not in log.values:
                        cell["missing"].add(stat)
                    elif stat not in cell["missing"]:
                        cell["values"][stat] += float(log.values[stat])
    by_team: dict[tuple, list[dict]] = {}
    for (sport, team, bucket, _game_id), cell in games.items():
        by_team.setdefault((sport, team, bucket), []).append(cell)
    sports = {}
    plans = (("NBA", *_plan("NBA")), ("NHL", *_plan("NHL")), ("NFL", *_plan("NFL")), ("CFB", *_plan("CFB")))
    for sport, positions, stats_for in plans:
        stats = tuple(dict.fromkeys(stat for group in stats_for.values() for stat in group))
        teams: dict[str, dict] = {}
        league = {pos: {} for pos in positions}
        qualifying: dict[tuple, dict] = {}
        for (row_sport, team, bucket), cells in by_team.items():
            if row_sport != sport:
                continue
            played = len(cells)
            block = {"games": played}
            row = teams.setdefault(
                team,
                {"name": names.get((sport, team), team), **{pos: {} for pos in positions}},
            )
            row[bucket] = block
            for stat in stats_for.get(bucket) or ():
                usable = [cell["values"][stat] for cell in cells if stat in cell["values"] and stat not in cell["missing"]]
                if len(usable) < MIN_GAMES:
                    block[stat] = None
                    continue
                allowed = round(sum(usable) / len(usable), 2 if sport == "NHL" and stat == "points" else 1)
                block[stat] = {"allowed": allowed, "games": len(usable), "diff": None, "rank": None, "league": None}
                qualifying.setdefault((bucket, stat), {})[team] = block[stat]
        for (bucket, stat), team_cells in qualifying.items():
            rates = [cell["allowed"] for cell in team_cells.values()]
            if len(rates) < 4:
                for cell in team_cells.values():
                    cell["allowed"] = None
                continue
            average = round(sum(rates) / len(rates), 2 if sport == "NHL" and stat == "points" else 1)
            ordered = sorted(team_cells.items(), key=lambda item: -item[1]["allowed"])
            last = None
            rank = 0
            for index, (_team, cell) in enumerate(ordered, start=1):
                if cell["allowed"] != last:
                    rank = index
                    last = cell["allowed"]
                cell["rank"] = rank
                cell["league"] = average
                cell["diff"] = round(cell["allowed"] - average, 2 if sport == "NHL" and stat == "points" else 1)
            league[bucket][stat] = average
        sports[sport] = {
            "positions": list(positions),
            "stats": list(stats),
            "statsByPosition": {pos: list(group) for pos, group in stats_for.items()},
            "league": league,
            "teams": teams,
        }
    _overlay_cfb_rates(slates, sports, names)
    softest = {}
    for slate in slates:
        rows = []
        table = sports.get(slate.sport) or {}
        for game in slate.games:
            for defense, facing in ((game.home, game.away), (game.away, game.home)):
                team = (table.get("teams") or {}).get(defense) or {}
                plan_positions, plan_stats = _plan(slate.sport)
                for pos in plan_positions:
                    block = team.get(pos) or {}
                    for stat in plan_stats.get(pos) or ():
                        cell = block.get(stat)
                        if not isinstance(cell, dict) or cell.get("rank") is None or cell.get("allowed") is None:
                            continue
                        rows.append(
                            {
                                "gameId": game.id,
                                "sport": slate.sport,
                                "team": defense,
                                "teamName": team.get("name") or names.get((slate.sport, defense), defense),
                                "facing": facing,
                                "position": pos,
                                "stat": stat,
                                "statLabel": LABELS[stat],
                                "allowed": cell["allowed"],
                                "league": cell["league"],
                                "diff": cell["diff"],
                                "rank": cell["rank"],
                                "games": cell["games"],
                            }
                        )
        best: dict[str, dict] = {}
        for row in rows:
            current = best.get(row["team"])
            if current is None or (row["diff"], -row["rank"]) > (current["diff"], -current["rank"]):
                best[row["team"]] = row
        ordered = sorted(best.values(), key=lambda row: (-float(row["diff"]), int(row["rank"])))
        day = slate.slate_date.isoformat()
        kept = [row for row in softest.get(day, []) if row.get("sport") != slate.sport]
        softest[day] = kept + ordered[:8]
    return {
        "minGames": MIN_GAMES,
        "method": (
            "Each cell adds the logged players at that position in one game against the team, "
            "then averages those games. Rank 1 allows the most. A cell stays blank under 5 games, "
            "or when fewer than 4 teams have a sample. College football uses ESPN's opponent season "
            "rate when the player-log sample is shorter than that. Receiving yards and receptions are "
            "the team receiving line, so wide receivers and tight ends share it."
        ),
        "sports": sports,
        "softest": softest,
    }


def _overlay_cfb_rates(slates: list[SportSlate], sports: dict, names: dict) -> None:
    """Fill college cells from the opponent season rate when logs do not cover five games."""
    for slate in slates:
        if slate.sport != "CFB" or not slate.position_allowed:
            continue
        positions, stats_for = _plan("CFB")
        block = sports.setdefault(
            "CFB",
            {
                "positions": list(positions),
                "stats": list(dict.fromkeys(stat for group in stats_for.values() for stat in group)),
                "statsByPosition": {pos: list(group) for pos, group in stats_for.items()},
                "league": {pos: {} for pos in positions},
                "teams": {},
            },
        )
        grouped: dict[tuple, dict] = {}
        for key, average in slate.position_allowed.items():
            parts = str(key).split("|")
            if len(parts) != 3 or not isinstance(average, (int, float)) or average <= 0:
                continue
            team, pos, stat = parts
            defense = slate.defense.get(team)
            games = int(round(defense.games_played)) if defense and defense.games_played else 0
            if games < MIN_GAMES:
                continue
            existing = ((block["teams"].get(team) or {}).get(pos) or {}).get(stat)
            if isinstance(existing, dict) and existing.get("rank") is not None:
                continue
            grouped.setdefault((pos, stat), {})[team] = (float(average), games, defense.name if defense else names.get(("CFB", team), team))
        for (pos, stat), teams in grouped.items():
            if len(teams) < 4:
                continue
            rates = [item[0] for item in teams.values()]
            league = round(sum(rates) / len(rates), 1)
            ordered = sorted(teams.items(), key=lambda item: -item[1][0])
            last = None
            rank = 0
            block["league"].setdefault(pos, {})[stat] = league
            for index, (team, (allowed, games, team_name)) in enumerate(ordered, start=1):
                if allowed != last:
                    rank = index
                    last = allowed
                row = block["teams"].setdefault(team, {"name": team_name, **{name: {} for name in positions}})
                row["name"] = team_name
                cell = {
                    "allowed": round(allowed, 1),
                    "games": games,
                    "diff": round(allowed - league, 1),
                    "rank": rank,
                    "league": league,
                }
                slot = row.setdefault(pos, {"games": games})
                slot["games"] = max(int(slot.get("games") or 0), games)
                slot[stat] = cell


def lookup_cell(dvp: dict, sport: str, team: str, position: str, stat: str) -> dict | None:
    bucket = position_bucket(sport, position)
    if not bucket:
        return None
    team_row = (((dvp.get("sports") or {}).get(sport) or {}).get("teams") or {}).get(team) or {}
    cell = (team_row.get(bucket) or {}).get(stat)
    if not isinstance(cell, dict) or cell.get("allowed") is None:
        return None
    return {"position": bucket, **cell}
