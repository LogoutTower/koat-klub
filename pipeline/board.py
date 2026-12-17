"""Turn a fetched slate into ranked, explainable picks."""

from __future__ import annotations

from collections import Counter

from pipeline.model import (
    NBA_STATS,
    NHL_STATS,
    STAT_LABELS,
    SpotContext,
    counting_logs,
    double_double_probability,
    finish_eval,
    estimated_american,
    h2h_summary,
    implied_to_american,
    injury_factor,
    longshot_score,
    market_relevant,
    opp_factor,
    passes_main_gates,
    poisson_at_least,
    price_is_playable,
    prob_at_least,
    project_mean,
    rate,
    rest_days,
)
from pipeline.odds import best_number, best_price, book_label, book_rows, book_side_price, implied_edge, related_offers
from pipeline.team_model import project_game
from pipeline.types import Eval, PlayerSpot, SportSlate
from pipeline.util import clamp, fold_name, format_ct, iso_z, ordinal

LIMITS = {
    "NBA": {"main": 12, "longshot": 8, "main_stat": 5, "long_stat": 4, "main_game": 4, "long_game": 3},
    "NHL": {"main": 10, "longshot": 6, "main_stat": 4, "long_stat": 3, "main_game": 4, "long_game": 2},
}


def build_picks(slate: SportSlate, offers: list[dict] | None = None) -> list[dict]:
    offers = offers or []
    mains: list[dict] = []
    longshots: list[dict] = []
    for spot in slate.spots:
        if spot.out or not spot.player:
            continue
        rest = rest_days(spot.logs, slate.slate_date)
        for stat in NBA_STATS if slate.sport == "NBA" else NHL_STATS:
            ctx = _context(slate, spot, stat, rest)
            evaluation = finish_eval(spot.logs, stat, slate.sport, ctx)
            if evaluation is None:
                continue
            line_source, price, book, quotes, evaluation = _adopt_line(
                slate, spot, stat, ctx, evaluation, offers
            )
            if not passes_main_gates(evaluation, slate.sport, stat):
                continue
            pick = _from_eval(
                slate, spot, stat, STAT_LABELS[stat], "main", "mean", evaluation, rest, line_source, price, book, quotes
            )
            mains.append(pick)
        if slate.sport == "NBA":
            double_double = _double_double(slate, spot, rest, offers)
            if double_double and double_double["tier"] == "main":
                mains.append(double_double)
            elif double_double:
                longshots.append(double_double)
        if slate.sport == "NHL":
            anytime = _anytime_goal(slate, spot, rest, offers)
            two_points = _two_points(slate, spot, rest, offers)
            if anytime:
                longshots.append(anytime)
            if two_points:
                longshots.append(two_points)
    limits = LIMITS[slate.sport]
    # A near-certain double-double is a main play. Keep at most two so they
    # don't crowd the counting-stat board.
    dd_mains = sorted((pick for pick in mains if pick["stat"] == "double_double"), key=lambda pick: pick["edgeScore"], reverse=True)
    kept_dd = {pick["id"] for pick in dd_mains[:2]}
    mains = [pick for pick in mains if pick["stat"] != "double_double" or pick["id"] in kept_dd]
    print(f"[{slate.sport.lower()}] qualified main {len(mains)}, longshot {len(longshots)}", flush=True)
    chosen_mains = _select(
        mains,
        limit=limits["main"],
        per_player=2,
        per_game=limits["main_game"],
        per_stat=limits["main_stat"],
        per_direction=max(4, limits["main"] // 2 + 1),
        reserve_stat="points" if slate.sport == "NBA" else None,
        reserve_n=3 if slate.sport == "NBA" else 0,
    )
    main_blocks = {
        (pick["playerId"], "goals")
        for pick in chosen_mains
        if pick["stat"] == "goals" and pick["direction"] == "OVER" and pick["line"] <= 0.5
    }
    point_blocks = {
        pick["playerId"]
        for pick in chosen_mains
        if pick["stat"] == "points" and pick["direction"] == "OVER" and pick["line"] >= 1.5
    }
    filtered_long = []
    for pick in longshots:
        if pick["stat"] == "goals" and pick["playerId"] in {player for player, _stat in main_blocks}:
            continue
        if pick["statLabel"] == "2+ Points" and pick["playerId"] in point_blocks:
            continue
        filtered_long.append(pick)
    chosen_long = _select(
        filtered_long,
        limit=limits["longshot"],
        per_player=1,
        per_game=limits["long_game"],
        per_stat=limits["long_stat"],
    )
    return chosen_mains + chosen_long


def build_catalog(slate: SportSlate, offers: list[dict] | None = None) -> list[dict]:
    """Every prop with a real side, including reads that missed the main board."""
    offers = offers or []
    rows: list[dict] = []
    for spot in slate.spots:
        if spot.out or not spot.player:
            continue
        rest = rest_days(spot.logs, slate.slate_date)
        for stat in NBA_STATS if slate.sport == "NBA" else NHL_STATS:
            ctx = _context(slate, spot, stat, rest)
            evaluation = finish_eval(spot.logs, stat, slate.sport, ctx)
            if evaluation is None or evaluation.direction is None:
                continue
            if not market_relevant(evaluation, slate.sport, stat):
                continue
            line_source, price, book, quotes, evaluation = _adopt_line(
                slate, spot, stat, ctx, evaluation, offers
            )
            if evaluation.direction is None:
                continue
            tier = "main" if passes_main_gates(evaluation, slate.sport, stat) else "read"
            rows.append(
                _from_eval(
                    slate, spot, stat, STAT_LABELS[stat], tier, "mean", evaluation, rest, line_source, price, book, quotes
                )
            )
        if slate.sport == "NBA":
            double_double = _double_double(slate, spot, rest, offers)
            if double_double:
                rows.append(double_double)
        if slate.sport == "NHL":
            anytime = _anytime_goal(slate, spot, rest, offers)
            two_points = _two_points(slate, spot, rest, offers)
            if anytime:
                rows.append(anytime)
            if two_points:
                rows.append(two_points)
    rows.sort(key=lambda pick: (pick.get("edgeScore") or 0, pick.get("prob") or 0), reverse=True)
    return [{key: value for key, value in pick.items() if not str(key).startswith("_")} for pick in rows]


def _adopt_line(slate, spot, stat, ctx, evaluation: Eval, offers: list[dict]):
    """Use the best close book line when it still clears the gates. Otherwise keep the model line."""
    line_source = "model"
    price = None
    book = None
    quotes: list[dict] = []
    if not offers or evaluation.direction is None:
        return line_source, price, book, quotes, evaluation
    related = related_offers(
        offers, sport=slate.sport, stat=stat, player=spot.player, team_name=spot.team_name
    )
    quotes = book_rows(related, evaluation.direction)
    close = [
        offer
        for offer in related
        if offer.get("point") is not None and _line_is_close(slate.sport, stat, float(offer["point"]), evaluation)
    ]
    chosen = best_number(close, evaluation.direction)
    if chosen is None or chosen.get("point") is None:
        return line_source, price, book, quotes, evaluation
    refreshed = finish_eval(spot.logs, stat, slate.sport, ctx, line=float(chosen["point"]))
    if refreshed is None or refreshed.direction is None:
        return line_source, price, book, quotes, evaluation
    past = (
        refreshed.direction == "OVER" and refreshed.line > refreshed.play_up_to + 1e-9
    ) or (
        refreshed.direction == "UNDER" and refreshed.line < refreshed.play_up_to - 1e-9
    )
    if past or not market_relevant(refreshed, slate.sport, stat):
        return line_source, price, book, quotes, evaluation
    if passes_main_gates(evaluation, slate.sport, stat) and not passes_main_gates(refreshed, slate.sport, stat):
        return line_source, price, book, quotes, evaluation
    return (
        chosen.get("book") or "book",
        book_side_price(chosen, refreshed.direction),
        chosen.get("book"),
        book_rows(related, refreshed.direction),
        refreshed,
    )


def spot_context(slate: SportSlate, spot: PlayerSpot, stat: str, rest: int | None) -> SpotContext:
    return _context(slate, spot, stat, rest)


def _context(slate: SportSlate, spot: PlayerSpot, stat: str, rest: int | None) -> SpotContext:
    defense = slate.defense.get(spot.opponent)
    if defense is None:
        factor = 1.0
    else:
        factor = opp_factor(
            slate.sport,
            stat,
            defense.allowed_per_game,
            slate.league_allowed,
            defense.pace,
            slate.league_pace,
            defense.shots_against_per_game,
            slate.league_shots_against,
        )
    missing = _missing_for(slate, spot)
    return SpotContext(
        sport=slate.sport,
        home=spot.home,
        rest_days=rest,
        opp_factor=factor,
        injury_factor=injury_factor(slate.sport, stat, missing),
        opponent=spot.opponent,
        h2h_logs=spot.history or spot.logs,
    )


def _missing_for(slate: SportSlate, spot: PlayerSpot) -> float:
    names = [name for name in slate.out_names.get(spot.team, []) if fold_name(name) != fold_name(spot.player)]
    if not names:
        return 0.0
    # missing_usage is already the qualifying total. If the player themself is not out, use it.
    return float(slate.missing_usage.get(spot.team) or 0.0)


def _line_is_close(sport: str, stat: str, point: float, evaluation: Eval) -> bool:
    tolerances = {
        ("NBA", "points"): 14.0,
        ("NBA", "rebounds"): 6.0,
        ("NBA", "assists"): 6.0,
        ("NBA", "threes"): 3.5,
        ("NHL", "points"): 1.5,
        ("NHL", "goals"): 1.0,
        ("NHL", "assists"): 1.25,
        ("NHL", "sog"): 2.5,
    }
    tolerance = tolerances.get((sport, stat), 8.0)
    return min(abs(point - evaluation.mean), abs(point - evaluation.line)) <= tolerance


def _from_eval(
    slate: SportSlate,
    spot: PlayerSpot,
    stat: str,
    label: str,
    tier: str,
    kind: str,
    evaluation: Eval,
    rest: int | None,
    line_source: str = "model",
    price: int | None = None,
    book: str | None = None,
    book_quotes: list | None = None,
) -> dict:
    direction = evaluation.direction or "OVER"
    line = evaluation.line
    mean = evaluation.mean
    display_proj = _fmt_mean(slate.sport, stat, mean)
    return _pack(
        slate,
        spot,
        stat=stat,
        label=label,
        tier=tier,
        kind=kind,
        direction=direction,
        projection=mean,
        projection_display=display_proj,
        line=line,
        line_display=f"{line:.1f}",
        line_source=line_source,
        play_display=_fmt_mean(slate.sport, stat, evaluation.play_up_to) if kind == "mean" else "",
        play_kind="line",
        price=price,
        prob=evaluation.prob,
        score=evaluation.score,
        season=evaluation.season_avg,
        l5_avg=evaluation.l5_avg,
        l10_avg=evaluation.l10_avg,
        l5_hits=evaluation.l5_hits,
        l5_n=evaluation.l5_n,
        l10_hits=evaluation.l10_hits,
        l10_n=evaluation.l10_n,
        sample=evaluation.sample,
        rest=rest,
        mean=mean,
        std=evaluation.std,
        min_edge=evaluation.min_edge,
        book=book,
        book_quotes=book_quotes,
    )


def _pack(
    slate,
    spot,
    *,
    stat,
    label,
    tier,
    kind,
    direction,
    projection,
    projection_display,
    line,
    line_display,
    line_source,
    play_display,
    play_kind,
    price,
    prob,
    score,
    season,
    l5_avg,
    l10_avg,
    l5_hits,
    l5_n,
    l10_hits,
    l10_n,
    sample,
    rest,
    mean,
    std,
    min_edge,
    book,
    rationale=None,
    book_quotes=None,
) -> dict:
    outs = [name for name in slate.out_names.get(spot.team, []) if fold_name(name) != fold_name(spot.player)]
    tags = ["Home" if spot.home else "Away"]
    if rest is not None and rest <= 0:
        tags.append("B2B")
    elif rest is not None and rest >= 2:
        tags.append(f"{rest} days rest")
    if outs:
        tags.append(f"{len(outs)} out")
    source_word = "model" if line_source == "model" else book_label(line_source)
    if rationale is None:
        if kind == "mean":
            verb = "Cleared" if direction == "OVER" else "Stayed under"
            rationale = [
                (
                    f"Projects {_fmt_mean(slate.sport, stat, mean)} {label.lower()} against a "
                    f"{line:.1f} {source_word} line "
                    f"(L5 {_fmt_mean(slate.sport, stat, l5_avg)}, "
                    f"L10 {_fmt_mean(slate.sport, stat, l10_avg)}, "
                    f"season {_fmt_mean(slate.sport, stat, season)})."
                ),
                (
                    f"{verb} {line:.1f} in {l5_hits}/{l5_n} and {l10_hits}/{l10_n}, "
                    f"{_context_clause(slate, spot, stat, rest, outs)}."
                ),
            ]
        else:
            rationale = ["", ""]
    pick_id = f"{slate.slate_date.isoformat()}|{slate.sport}|{spot.player_id}|{stat}|{direction}|{line:.1f}|{tier}"
    return {
        "id": pick_id,
        "sport": slate.sport,
        "slateDate": slate.slate_date.isoformat(),
        "playerId": str(spot.player_id),
        "player": spot.player,
        "position": spot.position,
        "team": spot.team,
        "teamName": spot.team_name,
        "opponent": spot.opponent,
        "opponentName": spot.opponent_name,
        "matchup": f"{spot.team} vs {spot.opponent}" if spot.home else f"{spot.team} @ {spot.opponent}",
        "home": spot.home,
        "gameId": str(spot.game_id),
        "startTimeUtc": iso_z(spot.start),
        "startTimeCt": format_ct(spot.start),
        "stat": stat,
        "statLabel": label,
        "direction": direction,
        "tier": tier,
        "projectionKind": kind,
        "projection": round(float(projection), 4),
        "projectionDisplay": projection_display,
        "line": round(float(line), 2),
        "lineDisplay": line_display,
        "lineSource": line_source,
        "playUpToDisplay": play_display,
        "playUpToKind": play_kind,
        **_quote(price, prob, book),
        "book": book if price is not None else None,
        "bookLabel": book_label(book) if book and price is not None else None,
        "bookQuotes": book_quotes or [],
        "prob": round(clamp(float(prob), 0.01, 0.99), 4),
        "std": round(float(std), 4) if isinstance(std, (int, float)) else None,
        "edgeScore": int(score),
        "l5": f"{l5_hits}/{l5_n}",
        "l10": f"{l10_hits}/{l10_n}",
        "l5Hits": l5_hits,
        "l5Games": l5_n,
        "l10Hits": l10_hits,
        "l10Games": l10_n,
        "seasonAvg": round(float(season), 3),
        "l5Avg": round(float(l5_avg), 3),
        "l10Avg": round(float(l10_avg), 3),
        **_h2h_fields(spot, stat, float(line), direction, kind),
        "sampleGames": sample,
        "rationale": rationale,
        "tags": tags,
        "headshot": spot.headshot,
        "units": 1.0 if tier == "main" else 0.5,
        "roiBasis": "book-price" if price is not None else ("assumed-minus-110" if tier == "main" and kind == "mean" else "hit-rate-only"),
        "_mean": round(float(mean), 4),
        "_minEdge": min_edge,
        "_rest": rest,
    }


def _h2h_fields(spot: PlayerSpot, stat: str, line: float, direction: str, kind: str) -> dict:
    info = h2h_summary(spot.history or spot.logs, stat, spot.opponent, line, direction, sport=spot.sport)
    games = info["h2hGames"]
    display = None
    if games:
        display = f"H2H {info['h2hHits']}/{games} vs {spot.opponent}"
        average = info["h2hAvg"]
        if kind == "mean" and average is not None:
            places = 2 if spot.sport == "NHL" and stat in {"points", "goals", "assists"} else 1
            display = f"{display} · {average:.{places}f} avg"
    return {**info, "h2hDisplay": display}


def _bot_key(pick: dict) -> tuple:
    l10_n = pick.get("l10Games") or 0
    l5_n = pick.get("l5Games") or 0
    l10 = (pick.get("l10Hits") or 0) / l10_n if l10_n else 0.0
    l5 = (pick.get("l5Hits") or 0) / l5_n if l5_n else 0.0
    score = 0.45 * float(pick.get("edgeScore") or 0) + 35.0 * float(pick.get("prob") or 0) + 12.0 * l10 + 8.0 * l5
    return (score, float(pick.get("prob") or 0), float(pick.get("edgeScore") or 0))


def annotate_bot_top10(picks: list[dict], spots: list[PlayerSpot]) -> None:
    """Rank the day's board across both sports. Koat's list is not an input."""
    by_player = {str(spot.player_id): spot for spot in spots}
    for pick in picks:
        pick.pop("botRank", None)
        pick.pop("whyTop5", None)
    ranked = sorted(picks, key=_bot_key, reverse=True)[:10]
    for rank, pick in enumerate(ranked, start=1):
        pick["botRank"] = rank
        if rank <= 5:
            pick["whyTop5"] = _why_top5(pick, by_player.get(str(pick.get("playerId"))))


def _why_top5(pick: dict, spot: PlayerSpot | None) -> list[str]:
    label = str(pick.get("statLabel") or "").lower()
    direction = str(pick.get("direction") or "").lower()
    chance = f"{float(pick.get('prob') or 0):.0%} model win chance, edge {pick.get('edgeScore')}"
    if pick.get("projectionKind") == "probability":
        lead = (
            f"Projected {pick.get('projectionDisplay')} chance of {label} versus the "
            f"{pick.get('lineDisplay')} line ({direction}, {chance})."
        )
    else:
        lead = (
            f"Projected {pick.get('projectionDisplay')} {label} versus a "
            f"{pick.get('lineDisplay')} line ({direction}, {chance})."
        )
    bullets = [lead]
    form = (
        f"L5 {_avg_text(pick, 'l5Avg')} and L10 {_avg_text(pick, 'l10Avg')} next to a "
        f"{_avg_text(pick, 'seasonAvg')} season average"
    )
    played = counting_logs(spot.logs, spot.sport) if spot and spot.logs else []
    if played:
        recent = played[-5:]
        recent_minutes = sum(game.minutes for game in recent) / len(recent)
        season_minutes = sum(game.minutes for game in played) / len(played)
        unit = "TOI" if pick.get("sport") == "NHL" else "Minutes"
        form += f". {unit} {recent_minutes:.0f} over the last 5 vs {season_minutes:.0f} on the season"
    bullets.append(form + ".")
    games = int(pick.get("h2hGames") or 0)
    if games > 0 and pick.get("projectionKind") != "probability":
        average = pick.get("h2hAvg")
        avg_bit = ""
        if isinstance(average, (int, float)):
            places = 2 if pick.get("sport") == "NHL" and pick.get("stat") in {"points", "goals", "assists"} else 1
            avg_bit = f", {average:.{places}f} average"
        bullets.append(
            f"H2H {pick.get('h2hHits')}/{games} vs {pick.get('h2hOpponent')}{avg_bit} at the posted line."
        )
    elif games > 0:
        bullets.append(
            f"H2H {pick.get('h2hHits')}/{games} vs {pick.get('h2hOpponent')} cleared the posted line."
        )
    context = (pick.get("rationale") or ["", ""])[1]
    if isinstance(context, str) and context.strip():
        bullets.append(context if context.endswith(".") else f"{context}.")
    return bullets[:4]


def _avg_text(pick: dict, key: str) -> str:
    value = pick.get(key)
    if not isinstance(value, (int, float)):
        return str(value)
    if pick.get("sport") == "NHL" and pick.get("stat") in {"points", "goals", "assists"}:
        return f"{value:.2f}"
    if pick.get("projectionKind") == "probability":
        return f"{value:.2f}"
    return f"{value:.1f}"


def _quote(price: int | None, prob: float, book: str | None = None) -> dict:
    if price is not None:
        number = int(price)
        return {
            "priceAmerican": number,
            "oddsSource": "book",
            "oddsDisplay": f"{number:+d}",
            "lineLabel": f"Real line · {book_label(book)}",
        }
    number = estimated_american(prob)
    return {"priceAmerican": number, "oddsSource": "model", "oddsDisplay": f"Est. {number:+d}", "lineLabel": "Model Odds"}


def _context_clause(slate: SportSlate, spot: PlayerSpot, stat: str, rest: int | None, outs: list[str]) -> str:
    defense = slate.defense.get(spot.opponent)
    place = "home vs" if spot.home else "away at"
    clause = f"{place} {spot.opponent}"
    if defense and slate.league_allowed:
        if slate.sport == "NHL" and stat == "sog" and defense.shots_against_per_game and slate.league_shots_against:
            allowed = defense.shots_against_per_game
            league = slate.league_shots_against
            rank = defense.shots_rank or 0
            noun = "shots against"
        else:
            allowed = defense.allowed_per_game
            league = slate.league_allowed
            rank = defense.rank_against
            noun = "points allowed" if slate.sport == "NBA" else "goals against"
        field = len(slate.defense) or (30 if slate.sport == "NBA" else 32)
        rank_bit = f"{ordinal(rank)} of {field} in fewest {noun}, " if rank else ""
        clause = f"{place} {spot.opponent} ({rank_bit}{allowed:.1f} vs {league:.1f} league)"
    extras = []
    if rest is not None and rest <= 0:
        extras.append("on a back-to-back")
    elif rest is not None and rest >= 2:
        extras.append(f"with {rest} days of rest")
    if outs:
        shown = ", ".join(outs[:2])
        if len(outs) > 2:
            shown += f" and {len(outs) - 2} more"
        extras.append(f"with {shown} out")
    if extras:
        clause = f"{clause}, {', '.join(extras)}"
    return clause


def _fmt_mean(sport: str, stat: str, value: float) -> str:
    if sport == "NHL" and stat in {"points", "goals", "assists"}:
        return f"{value:.2f}"
    return f"{value:.1f}"


def _window(logs, predicate):
    hits, total = 0, len(logs)
    for game in logs:
        if predicate(game):
            hits += 1
    return hits, total


def _double_double(slate, spot, rest, offers) -> dict | None:
    logs = counting_logs(spot.logs, slate.sport)
    if len(logs) < 10:
        return None
    ctx = _context(slate, spot, "points", rest)
    points = project_mean(logs, "points", ctx)
    rebounds = project_mean(logs, "rebounds", _context(slate, spot, "rebounds", rest))
    assists = project_mean(logs, "assists", _context(slate, spot, "assists", rest))
    from pipeline.model import _stdev

    def floor_std(stat: str) -> float:
        values = [game.values.get(stat, 0.0) for game in logs[-10:]]
        return max(1.5 if stat != "points" else 4.0, _stdev(values))

    independent = double_double_probability(
        prob_at_least(points, floor_std("points"), 10),
        prob_at_least(rebounds, floor_std("rebounds"), 10),
        prob_at_least(assists, floor_std("assists"), 10),
    )
    def is_dd(game):
        return game.values.get("double_double", 0) >= 1

    empirical = rate(logs, is_dd)
    probability = clamp(0.60 * empirical + 0.40 * independent, 0.0, 0.99)
    l5_hits, l5_n = _window(logs[-5:], is_dd)
    l10_hits, l10_n = _window(logs[-10:], is_dd)
    if probability < 0.30:
        return None
    if l10_n and (l10_hits / l10_n) < 0.40:
        return None
    if l5_n >= 4 and l5_hits == 0:
        return None
    play = implied_to_american(probability - 0.06)
    price = None
    line_source = "model"
    book = None
    related = related_offers(offers or [], sport="NBA", stat="double_double", player=spot.player, team_name=spot.team_name)
    quotes = book_rows(related, "OVER")
    chosen = best_price(related, "OVER")
    if chosen is not None:
        book_price = book_side_price(chosen, "OVER")
        if book_price is not None and implied_edge(probability, book_price) and price_is_playable(book_price, play):
            price = book_price
            line_source = chosen.get("book") or "book"
            book = chosen.get("book")
    outs = [name for name in slate.out_names.get(spot.team, []) if fold_name(name) != fold_name(spot.player)]
    rationale = [
        (
            f"Projects a {probability:.0%} chance of a double-double "
            f"(L5 {l5_hits}/{l5_n}, L10 {l10_hits}/{l10_n}, season {empirical:.0%})."
        ),
        f"Playable up to {play:+d} before the edge is gone, {_context_clause(slate, spot, 'points', rest, outs)}.",
    ]
    tier = "main" if probability >= 0.62 else "longshot"
    return _pack(
        slate,
        spot,
        stat="double_double",
        label="Double-Double",
        tier=tier,
        kind="probability",
        direction="OVER",
        projection=probability,
        projection_display=f"{probability:.0%}",
        line=0.5,
        line_display="Yes",
        line_source=line_source,
        play_display=f"{play:+d}",
        play_kind="odds",
        price=price,
        prob=probability,
        score=longshot_score(probability, l10_hits, l10_n),
        season=empirical,
        l5_avg=(l5_hits / l5_n) if l5_n else 0,
        l10_avg=(l10_hits / l10_n) if l10_n else 0,
        l5_hits=l5_hits,
        l5_n=l5_n,
        l10_hits=l10_hits,
        l10_n=l10_n,
        sample=len(logs),
        rest=rest,
        mean=probability,
        std=None,
        min_edge=0.06,
        book=book,
        rationale=rationale,
        book_quotes=quotes,
    )


def _counting_longshot(slate, spot, rest, *, stat, label, line, threshold, low, high, offers, market_stat, point):
    logs = counting_logs(spot.logs, slate.sport)
    if len(logs) < 10:
        return None
    ctx = _context(slate, spot, stat, rest)
    mean = project_mean(logs, stat, ctx)
    model_p = poisson_at_least(threshold, mean)
    empirical = rate(logs, lambda game: game.values.get(stat, 0.0) >= threshold)
    probability = clamp(0.5 * model_p + 0.5 * empirical, 0.0, 0.99)
    l5_hits, l5_n = _window(logs[-5:], lambda game: game.values.get(stat, 0.0) >= threshold)
    l10_hits, l10_n = _window(logs[-10:], lambda game: game.values.get(stat, 0.0) >= threshold)
    if not (low <= probability <= high):
        return None
    if l10_n and (l10_hits / l10_n) < 0.30:
        return None
    if l5_n >= 4 and l5_hits == 0:
        return None
    play = implied_to_american(max(0.05, probability - 0.06))
    price = None
    line_source = "model"
    book = None
    related = related_offers(offers or [], sport="NHL", stat=market_stat, player=spot.player, team_name=spot.team_name)
    related = [
        offer
        for offer in related
        if offer.get("point") is None or abs(float(offer["point"]) - point) <= 0.01
    ]
    quotes = book_rows(related, "OVER")
    chosen = best_price(related, "OVER")
    if chosen is not None:
        book_price = book_side_price(chosen, "OVER")
        if book_price is not None and implied_edge(probability, book_price) and price_is_playable(book_price, play):
            price = book_price
            line_source = chosen.get("book") or "book"
            book = chosen.get("book")
    outs = [name for name in slate.out_names.get(spot.team, []) if fold_name(name) != fold_name(spot.player)]
    detail = "to score" if stat == "goals" else "of 2 or more points"
    expected = f"{mean:.2f} expected {stat}"
    rationale = [
        (
            f"Projects a {probability:.0%} chance {detail} "
            f"({expected}; L5 {l5_hits}/{l5_n}, L10 {l10_hits}/{l10_n})."
        ),
        f"Playable up to {play:+d} before the edge is gone, {_context_clause(slate, spot, stat, rest, outs)}.",
    ]
    return _pack(
        slate,
        spot,
        stat=stat,
        label=label,
        tier="longshot",
        kind="probability",
        direction="OVER",
        projection=probability,
        projection_display=f"{probability:.0%}",
        line=line,
        line_display="1+" if stat == "goals" else "1.5",
        line_source=line_source,
        play_display=f"{play:+d}",
        play_kind="odds",
        price=price,
        prob=probability,
        score=longshot_score(probability, l10_hits, l10_n),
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
        min_edge=0.06,
        book=book,
        rationale=rationale,
        book_quotes=quotes,
    )


def _anytime_goal(slate, spot, rest, offers):
    return _counting_longshot(
        slate,
        spot,
        rest,
        stat="goals",
        label="Anytime Goal",
        line=0.5,
        threshold=1,
        low=0.24,
        high=0.62,
        offers=offers,
        market_stat="anytime_goal",
        point=0.5,
    )


def _two_points(slate, spot, rest, offers):
    return _counting_longshot(
        slate,
        spot,
        rest,
        stat="points",
        label="2+ Points",
        line=1.5,
        threshold=2,
        low=0.20,
        high=0.55,
        offers=offers,
        market_stat="points",
        point=1.5,
    )


def _select(
    picks: list[dict],
    *,
    limit: int,
    per_player: int,
    per_game: int,
    per_stat: int,
    per_direction: int | None = None,
    reserve_stat: str | None = None,
    reserve_n: int = 0,
) -> list[dict]:
    ordered = sorted(picks, key=lambda pick: (pick["edgeScore"], pick["prob"]), reverse=True)
    chosen: list[dict] = []
    players: Counter = Counter()
    games: Counter = Counter()
    stats: Counter = Counter()
    directions: Counter = Counter()
    deferred: list[dict] = []

    def take(pick: dict, *, ignore_direction: bool = False, ignore_stat: bool = False) -> bool:
        if len(chosen) >= limit:
            return False
        if players[pick["playerId"]] >= per_player or games[pick["gameId"]] >= per_game:
            return False
        if not ignore_stat and stats[pick["stat"]] >= per_stat:
            return False
        if not ignore_direction and per_direction is not None and directions[pick["direction"]] >= per_direction:
            return False
        chosen.append(pick)
        players[pick["playerId"]] += 1
        games[pick["gameId"]] += 1
        stats[pick["stat"]] += 1
        directions[pick["direction"]] += 1
        return True

    if reserve_stat and reserve_n:
        for pick in ordered:
            if stats[reserve_stat] >= reserve_n:
                break
            if pick["stat"] == reserve_stat:
                take(pick)
    for pick in ordered:
        if len(chosen) >= limit:
            break
        if any(existing["id"] == pick["id"] for existing in chosen):
            continue
        if not take(pick):
            deferred.append(pick)
    for pick in deferred:
        if len(chosen) >= limit:
            break
        if any(existing["id"] == pick["id"] for existing in chosen):
            continue
        take(pick, ignore_direction=True, ignore_stat=True)
    return [{key: value for key, value in pick.items() if not key.startswith("_")} for pick in chosen]


def public_game(game, markets: dict | None = None) -> dict:
    row = {
        "id": str(game.id),
        "sport": game.sport,
        "away": game.away,
        "home": game.home,
        "awayName": game.away_name,
        "homeName": game.home_name,
        "label": f"{game.away} @ {game.home}",
        "startTimeUtc": iso_z(game.start),
        "startTimeCt": format_ct(game.start),
        "status": game.status,
    }
    if markets is not None:
        row["teamMarkets"] = markets
    return row
