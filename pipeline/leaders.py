"""Top 5 projected leaders for each stat already on the slate.

Ranking uses the model projection, or the touchdown probability for anytime
scores. No sportsbook request is made here.
"""

from __future__ import annotations

from pipeline.board import _as_of, _from_eval, _pack, spot_context
from pipeline.model import (
    STAT_LABELS,
    counting_logs,
    estimated_american,
    finish_eval,
    min_sample,
    poisson_at_least,
    project_mean,
    prop_stats,
    rate,
    rest_days,
    side_probability,
)
from pipeline.player_file import stat_value
from pipeline.types import Eval, LogGame, PlayerSpot, SportSlate
from pipeline.util import clamp

LEADER_ORDER = (
    ("NFL", "pass_yds", "projection"),
    ("NFL", "rush_yds", "projection"),
    ("NFL", "rec_yds", "projection"),
    ("NFL", "receptions", "projection"),
    ("NFL", "completions", "projection"),
    ("NFL", "pass_tds", "projection"),
    ("NFL", "anytime_td", "probability"),
    ("CFB", "pass_yds", "projection"),
    ("CFB", "rush_yds", "projection"),
    ("CFB", "rec_yds", "projection"),
    ("CFB", "receptions", "projection"),
    ("CFB", "completions", "projection"),
    ("CFB", "pass_tds", "projection"),
    ("CFB", "anytime_td", "probability"),
    ("NBA", "points", "projection"),
    ("NBA", "rebounds", "projection"),
    ("NBA", "assists", "projection"),
    ("NBA", "threes", "projection"),
    ("NBA", "pra", "projection"),
    ("NHL", "points", "projection"),
    ("NHL", "goals", "projection"),
    ("NHL", "assists", "projection"),
    ("NHL", "sog", "projection"),
)


def group_top(rows: list[dict], *, limit: int = 5) -> list[dict]:
    """One player per stat, highest rank value first, at most `limit` rows."""
    buckets: dict[tuple, dict] = {}
    labels: dict[tuple, str] = {}
    kinds: dict[tuple, str] = {}
    for row in rows:
        key = (row.get("sport"), row.get("stat"))
        player_id = str(row.get("playerId") or "")
        if not key[0] or not key[1] or not player_id:
            continue
        rank_value = row.get("rankValue")
        if not isinstance(rank_value, (int, float)):
            continue
        labels[key] = str(row.get("statLabel") or key[1])
        kinds[key] = str(row.get("rankBy") or "projection")
        current = buckets.setdefault(key, {}).get(player_id)
        if current is None or float(rank_value) > float(current.get("rankValue") or 0):
            buckets[key][player_id] = row
    groups = []
    order = {(sport, stat): index for index, (sport, stat, _kind) in enumerate(LEADER_ORDER)}
    for key in sorted((item for item in buckets if item in order), key=lambda item: order[item]):
        ordered = sorted(buckets[key].values(), key=lambda row: (-float(row["rankValue"]), str(row.get("player") or "")))
        published = []
        for rank, row in enumerate(ordered[:limit], start=1):
            clean = {name: value for name, value in row.items() if name not in {"rankValue", "rankBy"}}
            clean["leaderRank"] = rank
            published.append(clean)
        if not published:
            continue
        groups.append(
            {
                "sport": key[0],
                "stat": key[1],
                "statLabel": labels.get(key) or key[1],
                "rankBy": kinds.get(key) or "projection",
                "rows": published,
            }
        )
    return groups


def build_leaders(slates: list[SportSlate]) -> list[dict]:
    rows: list[dict] = []
    for slate in slates:
        for spot in slate.spots:
            if spot.out or not spot.player:
                continue
            rest = rest_days(spot.logs, _as_of(slate, spot))
            for stat in prop_stats(slate.sport, spot.position):
                row = _counting_row(slate, spot, stat, rest)
                if row:
                    rows.append(row)
            if slate.sport == "NBA":
                row = _counting_row(slate, spot, "pra", rest, logs=_pra_logs(spot.logs), history=_pra_logs(spot.history or spot.logs))
                if row:
                    rows.append(row)
            if slate.sport in {"NFL", "CFB"} and (spot.position or "").upper() in {"RB", "WR", "TE"}:
                row = _td_row(slate, spot, rest)
                if row:
                    rows.append(row)
    return group_top(rows)


def apply_posted_lines(groups: list[dict], stamped: list[dict], spots: list[PlayerSpot]) -> list[dict]:
    """Copy a line that was already pulled. This does not request a new market."""
    index = {}
    for row in stamped:
        label = str(row.get("lineLabel") or "")
        if not label.startswith("Real") or not isinstance(row.get("line"), (int, float)):
            continue
        index[(row.get("sport"), str(row.get("playerId")), row.get("stat"))] = row
    by_spot = {(spot.sport, str(spot.player_id)): spot for spot in spots}
    for group in groups:
        for leader in group.get("rows") or []:
            match = index.get((leader.get("sport"), str(leader.get("playerId")), leader.get("stat")))
            if not match:
                continue
            line = float(match["line"])
            leader["line"] = round(line, 2)
            leader["lineDisplay"] = f"{line:.1f}" if leader.get("projectionKind") != "probability" else leader.get("lineDisplay")
            leader["lineLabel"] = match.get("lineLabel")
            leader["book"] = match.get("book")
            leader["bookLabel"] = match.get("bookLabel")
            if leader.get("projectionKind") == "mean" and isinstance(leader.get("std"), (int, float)) and isinstance(leader.get("projection"), (int, float)):
                prob = side_probability(float(leader["projection"]), float(leader["std"]), line, "OVER")
                leader["prob"] = prob
                number = estimated_american(prob)
                leader["priceAmerican"] = number
                leader["oddsDisplay"] = f"Est. {number:+d}"
                leader["oddsSource"] = "model"
            spot = by_spot.get((leader.get("sport"), str(leader.get("playerId"))))
            if spot is None or leader.get("projectionKind") != "mean":
                continue
            logs = counting_logs(spot.logs, spot.sport)
            stat = str(leader.get("stat") or "")
            if stat == "pra":
                logs = _pra_logs(logs)
                stat = "pra"
            l5_hits, l5_n = _over(logs[-5:], stat, line)
            l10_hits, l10_n = _over(logs[-10:], stat, line)
            leader["l5"] = f"{l5_hits}/{l5_n}"
            leader["l10"] = f"{l10_hits}/{l10_n}"
            leader["l5Hits"] = l5_hits
            leader["l5Games"] = l5_n
            leader["l10Hits"] = l10_hits
            leader["l10Games"] = l10_n
    return groups


def _counting_row(slate: SportSlate, spot: PlayerSpot, stat: str, rest: int | None, logs=None, history=None) -> dict | None:
    source = counting_logs(logs if logs is not None else spot.logs, slate.sport)
    if len(source) < min_sample(slate.sport):
        return None
    ctx = spot_context(slate, spot, stat, rest)
    if history is not None:
        ctx.h2h_logs = history
    evaluation = finish_eval(source, stat, slate.sport, ctx)
    if evaluation is None or evaluation.mean <= 0:
        return None
    over_prob = side_probability(evaluation.mean, evaluation.std, evaluation.line, "OVER")
    l5_hits, l5_n = _over(source[-5:], stat, evaluation.line)
    l10_hits, l10_n = _over(source[-10:], stat, evaluation.line)
    shown = Eval(
        mean=evaluation.mean,
        slow=evaluation.slow,
        line=evaluation.line,
        direction="OVER",
        edge=evaluation.mean - evaluation.line,
        std=evaluation.std,
        prob=over_prob,
        score=evaluation.score,
        season_avg=evaluation.season_avg,
        l5_avg=evaluation.l5_avg,
        l10_avg=evaluation.l10_avg,
        l5_hits=l5_hits,
        l5_n=l5_n,
        l10_hits=l10_hits,
        l10_n=l10_n,
        sample=evaluation.sample,
        play_up_to=evaluation.play_up_to,
        min_edge=evaluation.min_edge,
    )
    row = _from_eval(slate, spot, stat, STAT_LABELS.get(stat, stat), "read", "mean", shown, rest)
    row["rankValue"] = evaluation.mean
    row["rankBy"] = "projection"
    row["lineLabel"] = "Model Odds"
    return row


def _td_row(slate: SportSlate, spot: PlayerSpot, rest: int | None) -> dict | None:
    logs = counting_logs(spot.logs, slate.sport)
    if len(logs) < min_sample(slate.sport) or not any("td_total" in game.values for game in logs):
        return None
    ctx = spot_context(slate, spot, "td_total", rest)
    mean = project_mean(logs, "td_total", ctx)
    empirical = rate(logs, lambda game: game.values.get("td_total", 0.0) >= 1)
    probability = clamp(0.5 * poisson_at_least(1, mean) + 0.5 * empirical, 0.0, 0.99)
    if probability <= 0 and empirical <= 0:
        return None
    l5_hits, l5_n = _over(logs[-5:], "td_total", 0.5)
    l10_hits, l10_n = _over(logs[-10:], "td_total", 0.5)
    row = _pack(
        slate,
        spot,
        stat="anytime_td",
        label="Anytime TD",
        tier="read",
        kind="probability",
        direction="OVER",
        projection=probability,
        projection_display=f"{probability:.0%}",
        line=0.5,
        line_display="Yes",
        line_source="model",
        play_display="",
        play_kind="odds",
        price=None,
        prob=probability,
        score=0,
        season=empirical,
        l5_avg=(l5_hits / l5_n) if l5_n else 0,
        l10_avg=(l10_hits / l10_n) if l10_n else 0,
        l5_hits=l5_hits,
        l5_n=l5_n,
        l10_hits=l10_hits,
        l10_n=l10_n,
        sample=len(logs),
        rest=rest,
        mean=mean,
        std=None,
        min_edge=0.0,
        book=None,
        rationale=["", ""],
        book_quotes=None,
    )
    row["rankValue"] = probability
    row["rankBy"] = "probability"
    row["lineLabel"] = "Model Odds"
    return row


def _pra_logs(logs: list[LogGame]) -> list[LogGame]:
    found = []
    for game in logs:
        if any(key not in game.values for key in ("points", "rebounds", "assists")):
            continue
        values = dict(game.values)
        values["pra"] = values["points"] + values["rebounds"] + values["assists"]
        found.append(LogGame(game.game_id, game.ct_date, game.home, game.opponent, game.minutes, values))
    return found


def _over(logs: list[LogGame], stat: str, line: float) -> tuple[int, int]:
    hits = 0
    for game in logs:
        value = stat_value(game.values, stat)
        if value is not None and value > line:
            hits += 1
    return hits, len(logs)
