"""Choose the slate date the board should show.

The board moves to the next day once every game on the current slate is final.
At 3:00 AM CT it is on the calendar date even when a status is still open.
A missing scoreboard does not count as final.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from pipeline.util import HttpClient

ROLL_HOUR = 3
NBA_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={ymd}"
NHL_SCHEDULE = "https://api-web.nhle.com/v1/schedule/{day}"


def decide_slate(now: datetime, statuses: list[str] | None, *, checked: date) -> dict:
    """`statuses` belong to `checked`. None means the check failed."""
    calendar = now.date()
    base = calendar if now.hour >= ROLL_HOUR else calendar - timedelta(days=1)
    if checked != base:
        raise ValueError("Status check was for a different date than the slate being decided.")
    if statuses is not None and all(status == "final" for status in statuses):
        nxt = base + timedelta(days=1)
        if statuses:
            reason = f"Every game on {base.isoformat()} is final, so the board rolled to {nxt.isoformat()}."
        else:
            reason = f"No games on {base.isoformat()}, so the board is on {nxt.isoformat()}."
        return {"date": nxt, "rolled": True, "from": base.isoformat(), "reason": reason}
    if statuses is None and now.hour < ROLL_HOUR:
        return {
            "date": base,
            "rolled": False,
            "from": base.isoformat(),
            "reason": "Before 3:00 AM CT the previous slate stays up when its results could not be checked.",
        }
    if statuses is None:
        return {
            "date": base,
            "rolled": False,
            "from": base.isoformat(),
            "reason": "Game status could not be checked, so the board stays on this slate.",
        }
    if now.hour >= ROLL_HOUR and base == calendar:
        return {
            "date": base,
            "rolled": False,
            "from": base.isoformat(),
            "reason": "It is 3:00 AM CT or later and a game on this slate is not final.",
        }
    return {
        "date": base,
        "rolled": False,
        "from": base.isoformat(),
        "reason": "A game on this slate is not final yet, so the board stays here until 3:00 AM CT.",
    }


def fetch_statuses(client: HttpClient, day: date) -> list[str] | None:
    """Both feeds have to answer. A failed feed is not treated as a finished slate."""
    try:
        nba = client.get_json(NBA_SCOREBOARD.format(ymd=day.strftime("%Y%m%d")), ttl=300)
        nhl = client.get_json(NHL_SCHEDULE.format(day=day.isoformat()), ttl=300)
    except Exception:
        return None
    try:
        return _nba_statuses(nba) + _nhl_statuses(nhl, day)
    except (TypeError, KeyError, ValueError):
        return None


def _nba_statuses(payload: dict) -> list[str]:
    statuses = []
    for event in payload.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        state = ((comp.get("status") or {}).get("type") or {}).get("state")
        statuses.append({"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "scheduled"))
    return statuses


def _nhl_statuses(payload: dict, day: date) -> list[str]:
    statuses = []
    for week in payload.get("gameWeek") or []:
        if week.get("date") != day.isoformat():
            continue
        for game in week.get("games") or []:
            state = game.get("gameState")
            if state in {"OFF", "FINAL"}:
                statuses.append("final")
            elif state in {"LIVE", "CRIT"}:
                statuses.append("in_progress")
            elif state in {"FUT", "PRE"}:
                statuses.append("scheduled")
    return statuses
