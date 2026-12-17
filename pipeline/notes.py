"""Rule-built notes. Every sentence carries the number it came from."""

from __future__ import annotations

from pipeline.dvp import lookup_cell, position_bucket


def build_notes(slate, picks: list[dict], dvp: dict, storylines: list[dict]) -> dict:
    board = [pick for pick in picks if pick.get("tier") in {"main", "longshot"} and pick.get("sport") == slate.sport]
    highlights = []
    for pick in sorted(board, key=lambda row: (row.get("edgeScore") or 0, row.get("prob") or 0), reverse=True)[:3]:
        highlights.append(_prop_note(pick, "edge"))
    for pick in board:
        streak = pick.get("streak") or {}
        if streak.get("kind") == "hot":
            highlights.append(
                {
                    "id": f"hot-{pick['id']}",
                    "text": (
                        f"{pick['player']} has cleared {pick['lineDisplay']} {pick['statLabel']} "
                        f"in {streak['count']} straight counted games ({streak['label']}). "
                        f"Bot { _pct(pick.get('prob')) } at that line."
                    ),
                    "facts": [streak["label"], f"Bot {_pct(pick.get('prob'))}"],
                    "pickId": pick["id"],
                    "playerId": pick["playerId"],
                    "gameId": pick["gameId"],
                    "sport": pick["sport"],
                    "stat": pick["stat"],
                }
            )
        if len([row for row in highlights if str(row["id"]).startswith("hot-")]) >= 3:
            break
    for story in storylines:
        if story.get("sport") != slate.sport or story.get("slateDate") != slate.slate_date.isoformat():
            continue
        if story.get("kind") not in {"career", "season", "birthday", "streak", "return"}:
            continue
        highlights.append(
            {
                "id": f"story-{story['id']}",
                "text": story["text"],
                "facts": [story.get("source") or "log"],
                "pickId": None,
                "playerId": story.get("playerId"),
                "gameId": story.get("gameId"),
                "sport": story.get("sport"),
                "stat": story.get("stat"),
                "storyId": story["id"],
            }
        )
        if len(highlights) >= 8:
            break
    attack = []
    for pick in board:
        cell = lookup_cell(dvp, pick["sport"], pick["opponent"], pick.get("position") or "", pick["stat"])
        if not cell or cell.get("rank") is None or cell["rank"] > 5:
            continue
        attack.append(
            {
                "id": f"dvp-{pick['id']}",
                "text": (
                    f"{pick['opponent']} allows {cell['allowed']} {pick['statLabel'].lower()} per game to "
                    f"{cell['position']}s, {cell['diff']:+.1f} versus the {cell['league']} league average, rank {cell['rank']} "
                    f"of the teams with {cell['games']} games. {pick['player']} is a {pick.get('position') or cell['position']}."
                ),
                "facts": [f"rank {cell['rank']}", f"{cell['allowed']} allowed", f"{cell['diff']:+} vs avg"],
                "pickId": pick["id"],
                "playerId": pick["playerId"],
                "gameId": pick["gameId"],
                "sport": pick["sport"],
                "stat": pick["stat"],
            }
        )
        if len(attack) >= 4:
            break
    for pick in board:
        mates = (pick.get("injury") or {}).get("teammatesOut") or []
        usage = float((slate.missing_usage or {}).get(pick["team"]) or 0)
        if not mates or usage <= 0:
            continue
        attack.append(
            {
                "id": f"usage-{pick['id']}",
                "text": (
                    f"{', '.join(mates[:3])} listed out for {pick['team']}. "
                    f"Their combined season rate on the absence model is {usage:.1f} points per game. "
                    f"{pick['player']} {pick['direction']} {pick['lineDisplay']} {pick['statLabel']} is on the board."
                ),
                "facts": [f"{usage:.1f} ppg out", ", ".join(mates[:3])],
                "pickId": pick["id"],
                "playerId": pick["playerId"],
                "gameId": pick["gameId"],
                "sport": pick["sport"],
                "stat": pick["stat"],
            }
        )
        if len([row for row in attack if str(row["id"]).startswith("usage-")]) >= 2:
            break
    for game in slate.games:
        home = slate.defense.get(game.home)
        away = slate.defense.get(game.away)
        if not home or not away or home.pace <= 0 or away.pace <= 0:
            continue
        gap = abs(home.pace - away.pace)
        if gap < 4:
            continue
        attack.append(
            {
                "id": f"pace-{game.id}",
                "text": (
                    f"{game.away} pace {away.pace:.1f} and {game.home} pace {home.pace:.1f} "
                    f"differ by {gap:.1f}. Pace is points scored plus points allowed per game."
                    if slate.sport == "NBA"
                    else (
                        f"{game.away} pace {away.pace:.1f} and {game.home} pace {home.pace:.1f} "
                        f"differ by {gap:.1f}. Pace is goals scored plus goals allowed per game."
                    )
                ),
                "facts": [f"{away.pace:.1f}", f"{home.pace:.1f}"],
                "pickId": None,
                "playerId": None,
                "gameId": game.id,
                "sport": slate.sport,
                "stat": None,
            }
        )
        if len([row for row in attack if str(row["id"]).startswith("pace-")]) >= 2:
            break
    caution = []
    for pick in board:
        if "B2B" in (pick.get("tags") or []):
            caution.append(
                {
                    "id": f"b2b-{pick['id']}",
                    "text": (
                        f"{pick['player']} is on a back-to-back, 0 days between games. "
                        f"The {pick['statLabel'].lower()} projection is {pick['projectionDisplay']} "
                        f"against {pick['lineDisplay']}."
                    ),
                    "facts": ["0 days rest", pick["projectionDisplay"]],
                    "pickId": pick["id"],
                    "playerId": pick["playerId"],
                    "gameId": pick["gameId"],
                    "sport": pick["sport"],
                    "stat": pick["stat"],
                }
            )
        streak = pick.get("streak") or {}
        if streak.get("kind") == "cold":
            caution.append(
                {
                    "id": f"cold-{pick['id']}",
                    "text": (
                        f"{pick['player']} has missed {pick['lineDisplay']} {pick['statLabel']} "
                        f"in {streak['count']} straight counted games ({streak['label']}). "
                        f"Bot { _pct(pick.get('prob')) }."
                    ),
                    "facts": [streak["label"], f"Bot {_pct(pick.get('prob'))}"],
                    "pickId": pick["id"],
                    "playerId": pick["playerId"],
                    "gameId": pick["gameId"],
                    "sport": pick["sport"],
                    "stat": pick["stat"],
                }
            )
        hits, played = _split(pick.get("l10"))
        if played >= 8 and hits / played < 0.4:
            caution.append(
                {
                    "id": f"l10-{pick['id']}",
                    "text": (
                        f"{pick['player']} {pick['direction']} {pick['lineDisplay']} {pick['statLabel']} "
                        f"is {hits}/{played} over the last {played} counted games."
                    ),
                    "facts": [f"L10 {hits}/{played}"],
                    "pickId": pick["id"],
                    "playerId": pick["playerId"],
                    "gameId": pick["gameId"],
                    "sport": pick["sport"],
                    "stat": pick["stat"],
                }
            )
        if len(caution) >= 6:
            break
    return {
        "slateDate": slate.slate_date.isoformat(),
        "sport": slate.sport,
        "sections": [
            {"id": "highlights", "title": "Highlights", "notes": highlights[:8]},
            {"id": "attack", "title": "Weaknesses to attack", "notes": attack[:8]},
            {"id": "caution", "title": "Caution", "notes": caution[:6]},
        ],
    }


def _prop_note(pick: dict, tag: str) -> dict:
    return {
        "id": f"{tag}-{pick['id']}",
        "text": (
            f"{pick['player']} {pick['direction']} {pick['lineDisplay']} {pick['statLabel']}. "
            f"Projection {pick['projectionDisplay']}, Bot {_pct(pick.get('prob'))}, "
            f"L10 {pick.get('l10')}, edge {pick.get('edgeScore')}."
        ),
        "facts": [f"Bot {_pct(pick.get('prob'))}", f"L10 {pick.get('l10')}", f"edge {pick.get('edgeScore')}"],
        "pickId": pick["id"],
        "playerId": pick["playerId"],
        "gameId": pick["gameId"],
        "sport": pick["sport"],
        "stat": pick["stat"],
    }


def _pct(value) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{round(float(value) * 100)}%"


def _split(text: str | None) -> tuple[int, int]:
    if not text or "/" not in text:
        return 0, 0
    hits, played = text.split("/", 1)
    try:
        return int(hits), int(played)
    except ValueError:
        return 0, 0


def position_known(position: str, sport: str) -> bool:
    return position_bucket(sport, position) is not None
