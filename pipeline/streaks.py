"""Hot and cold streaks against a posted line.

A game counts only when it has real minutes. NBA appearances under 3 minutes
stay out, the same rule as the prop model. A tie with the line breaks the run.
"""

from __future__ import annotations

from pipeline.model import counting_logs
from pipeline.player_file import stat_value

MIN_STREAK = 5


def streak_for_line(logs, sport: str, stat: str, line: float, direction: str) -> dict | None:
    run = 0
    kind = None
    for game in reversed(counting_logs(logs, sport)):
        value = stat_value(game.values, stat)
        if value is None:
            continue
        if value == line:
            break
        won = value > line if direction == "OVER" else value < line
        mark = "hit" if won else "miss"
        if kind is None:
            kind = mark
        elif mark != kind:
            break
        run += 1
    if kind is None or run < MIN_STREAK:
        return None
    hot = kind == "hit"
    return {
        "count": run,
        "kind": "hot" if hot else "cold",
        "label": f"{'W' if hot else 'L'}{run}",
    }


def apply_streaks(rows: list[dict], spots: dict[tuple, object]) -> None:
    for row in rows:
        key = (row.get("sport"), row.get("slateDate"), str(row.get("playerId")))
        spot = spots.get(key)
        if spot is None or row.get("line") is None or row.get("direction") not in {"OVER", "UNDER"}:
            row.pop("streak", None)
            continue
        found = streak_for_line(spot.logs, row["sport"], row["stat"], float(row["line"]), row["direction"])
        if found:
            row["streak"] = found
        else:
            row.pop("streak", None)
