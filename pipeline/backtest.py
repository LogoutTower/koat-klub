"""Walk-forward check on prior games for today's players.

Opponent and injury adjustments are turned off so each replay uses only the
games already played. This is a model check, not the live receipt record.
"""

from __future__ import annotations

from pipeline.model import SpotContext, finish_eval, passes_main_gates, profit_units, prop_stats
from pipeline.types import PlayerSpot

COUNTING = {
    "NBA": ("points", "rebounds", "assists", "threes"),
    "NHL": ("points", "goals", "assists", "sog"),
}


def walk_forward(spots: list[PlayerSpot]) -> dict:
    rows: list[dict] = []
    for spot in spots:
        for stat in prop_stats(spot.sport, spot.position) if spot.sport == "NFL" else COUNTING.get(spot.sport, ()):
            logs = spot.logs
            for index in range(10, len(logs)):
                history = logs[:index]
                game = logs[index]
                rest = (game.ct_date - history[-1].ct_date).days - 1
                ctx = SpotContext(
                    sport=spot.sport,
                    home=game.home,
                    rest_days=rest,
                    opp_factor=1.0,
                    injury_factor=1.0,
                )
                evaluation = finish_eval(history, stat, spot.sport, ctx)
                if evaluation is None or not passes_main_gates(evaluation, spot.sport, stat):
                    continue
                actual = game.values.get(stat, 0.0)
                if actual == evaluation.line:
                    status = "PUSH"
                elif evaluation.direction == "OVER":
                    status = "WIN" if actual > evaluation.line else "LOSS"
                else:
                    status = "WIN" if actual < evaluation.line else "LOSS"
                rows.append(
                    {
                        "sport": spot.sport,
                        "stat": stat,
                        "status": status,
                        "profit": profit_units(status, 1.0, -110),
                    }
                )
    return _summarize(rows)


def _summarize(rows: list[dict]) -> dict:
    def pack(subset: list[dict]) -> dict:
        wins = sum(1 for row in subset if row["status"] == "WIN")
        losses = sum(1 for row in subset if row["status"] == "LOSS")
        pushes = sum(1 for row in subset if row["status"] == "PUSH")
        decided = wins + losses
        settled = [row for row in subset if row["status"] in {"WIN", "LOSS"}]
        risked = float(len(settled))
        profit = sum(row["profit"] for row in settled)
        return {
            "bets": len(subset),
            "wins": wins,
            "losses": losses,
            "pushes": pushes,
            "hitRate": round(wins / decided, 4) if decided else None,
            "unitsProfit": round(profit, 4) if settled else None,
            "roi": round(profit / risked, 4) if risked else None,
        }

    by_stat: dict[str, dict] = {}
    for row in rows:
        key = f"{row['sport']}:{row['stat']}"
        by_stat.setdefault(key, []).append(row)
    return {
        "label": "Walk-forward model check",
        "disclaimer": (
            "Replayed this season's prior games for players on today's slate, "
            "using only games already played. Opponent defense and teammate injuries "
            "are not applied. Flat 1 unit at -110 is a hypothetical price, not money "
            "that was bet. This is not the live receipt record."
        ),
        "overall": pack(rows),
        "bySport": {
            "NBA": pack([row for row in rows if row["sport"] == "NBA"]),
            "NHL": pack([row for row in rows if row["sport"] == "NHL"]),
            "NFL": pack([row for row in rows if row["sport"] == "NFL"]),
        },
        "byStat": {key: pack(subset) for key, subset in sorted(by_stat.items())},
    }
