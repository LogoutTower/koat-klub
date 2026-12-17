"""Which book lines are allowed to spend Odds API credits.

The free plan is 500 credits a month. A credit is one market returned in one
region. includeLinks and includeSids ride on that same request; the published
cost is markets times regions, and this pull uses the us region only.

One session per Central day, at or after 2:00 PM CT:

- Bot's Top 10 is first. The monthly pacing guard does not skip it. The hard
  floor (stop if a call would leave fewer than 40 credits) is the only stop.
- Koat's Top 10 is next, then Top Alt Lines, sharing whatever is left of a
  15-credit day and of the credits kept for later Bot lists.
- Later days keep 9 credits each for Bot's Top 10. That reserve is not spent
  on Koat or alt lines.

A 30-day month at the 15-credit cap is 450 credits, leaving 50 above the floor.
A 31-day month at that cap is 465, so the floor stops the last extra calls and
the month still ends above 40. Expected use is lower: Bot is often under 10
credits once markets are deduped per game, and the other lists only fill the
gap up to 15.
"""

from __future__ import annotations

CREDIT_FLOOR = 40
DAILY_TARGET = 15
BOT_RESERVE = 9
PACING_PER_DAY = 16
MONTHLY_GRANT = 500
PULL_HOUR = 14


def month_used(local_used: int, remaining: int | None) -> int:
    """Credits already spent. Trust the API header when the local file was lost."""
    if remaining is None:
        return max(0, int(local_used))
    from_header = max(0, MONTHLY_GRANT - int(remaining))
    return max(int(local_used), from_header)


def select_calls(
    grouped: list[dict],
    *,
    remaining: int | None,
    local_used: int,
    day: int,
    days_in_month: int,
    hour: int,
    already_pulled: bool,
) -> dict:
    """Choose event calls. `grouped` items have event_id, sport_key, markets.

    markets is a list of {market, priority, pick_ids}. priority 0 is Bot.
    """
    if already_pulled:
        return _empty("This Central day already used its one book pull. Saved lines stay up.")
    if hour < PULL_HOUR:
        return _empty("Book lines are pulled once, after 2:00 PM CT. Until then every card is Model Odds.")
    credits_left = MONTHLY_GRANT if remaining is None else int(remaining)
    used = month_used(local_used, remaining)
    future_days = max(0, days_in_month - day)
    reserve = future_days * BOT_RESERVE
    calls: list[dict] = []
    spent = 0
    skipped_floor: list[str] = []
    skipped_pace: list[str] = []
    queried: list[str] = []

    def take(event: dict, markets: list[dict]) -> None:
        nonlocal spent
        if not markets:
            return
        calls.append(
            {
                "event_id": event["event_id"],
                "sport_key": event["sport_key"],
                "markets": [item["market"] for item in markets],
                "pick_ids": [pick_id for item in markets for pick_id in item["pick_ids"]],
            }
        )
        spent += len(markets)
        queried.extend(pick_id for item in markets for pick_id in item["pick_ids"])

    for event in grouped:
        bot = [item for item in event["markets"] if item["priority"] == 0]
        if not bot:
            continue
        room = credits_left - spent - CREDIT_FLOOR
        if room <= 0:
            skipped_floor.extend(pick_id for item in bot for pick_id in item["pick_ids"])
            continue
        chosen = bot[:room]
        skipped_floor.extend(pick_id for item in bot[room:] for pick_id in item["pick_ids"])
        take(event, chosen)

    over_pace = used > day * PACING_PER_DAY
    others_cap = 0 if over_pace else max(0, DAILY_TARGET - spent)
    headroom = credits_left - spent - CREDIT_FLOOR - reserve
    others_cap = min(others_cap, max(0, headroom))
    for event in grouped:
        extra = [item for item in event["markets"] if item["priority"] > 0]
        extra.sort(key=lambda item: (item["priority"], item["market"]))
        chosen = []
        for item in extra:
            if others_cap <= 0 or credits_left - spent - len(chosen) - 1 < CREDIT_FLOOR:
                if over_pace:
                    skipped_pace.extend(item["pick_ids"])
                elif credits_left - spent - len(chosen) - 1 < CREDIT_FLOOR:
                    skipped_floor.extend(item["pick_ids"])
                else:
                    skipped_pace.extend(item["pick_ids"])
                continue
            chosen.append(item)
            others_cap -= 1
        take(event, chosen)

    calls = _merge_calls(calls)
    note = _note(spent, credits_left - spent, over_pace, bool(calls))
    return {
        "calls": calls,
        "queried": queried,
        "skipped_floor": skipped_floor,
        "skipped_pace": skipped_pace,
        "credits": spent,
        "note": note,
    }


def _merge_calls(calls: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    order: list[str] = []
    for call in calls:
        slot = merged.get(call["event_id"])
        if slot is None:
            order.append(call["event_id"])
            slot = {
                "event_id": call["event_id"],
                "sport_key": call["sport_key"],
                "markets": [],
                "pick_ids": [],
            }
            merged[call["event_id"]] = slot
        for market in call["markets"]:
            if market not in slot["markets"]:
                slot["markets"].append(market)
        for pick_id in call["pick_ids"]:
            if pick_id not in slot["pick_ids"]:
                slot["pick_ids"].append(pick_id)
    return [merged[event_id] for event_id in order]


def _empty(note: str) -> dict:
    return {"calls": [], "queried": [], "skipped_floor": [], "skipped_pace": [], "credits": 0, "note": note}


def _note(spent: int, remaining_after: int, over_pace: bool, called: bool) -> str:
    if not called:
        if over_pace:
            return "Bot's Top 10 had no book markets to request. Koat and alt lines wait because this month is ahead of the credit pace."
        return "No book markets were requested. Cards stay on Model Odds."
    pace = " Koat and alt lines were held back because this month is ahead of the credit pace." if over_pace else ""
    return (
        f"One us-region pull for the listed props, {spent} credits if every market is returned. "
        f"About {remaining_after} credits would remain. The floor is {CREDIT_FLOOR}.{pace}"
    )
