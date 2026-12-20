"""Which book lines are allowed to spend Odds API credits.

The free plan is 500 credits a month. A credit is one market returned in one
region. includeLinks and includeSids ride on that same request; the published
cost is markets times regions, and this pull uses the us region only.

Pull timing (Central Time), decided once the free events list is known:

- Weekends (Saturday/Sunday), or any weekday whose slate has a game before
  4:00 PM CT: 11:00 AM CT, or 2 hours before the earliest game of the day if
  that is earlier, but never before 10:00 AM CT.
- Regular weekday evening slates: 2:00 PM CT.

Budget for the free 500-credit month:

- Daily cap = min(30, (remaining - 40) // days left in the month, today
  included). The cap grows when credits are spare and shrinks near the end.
- Bot's Top 10 is first and always allowed, even past the daily cap. The hard
  floor (never leave fewer than 40 credits) is its only stop.
- Koat's Top 10 is next, then Top Alt Lines, sharing what is left of today's
  cap (minus credits already spent today) and of the credits kept for later
  Bot lists (9 per future day).
- Same-day top-up: later runs the same day may spend the rest of today's cap
  on upcoming games, but only on event/market pairs not already pulled today.
"""

from __future__ import annotations

CREDIT_FLOOR = 40
DAILY_MAX = 30
DAILY_TARGET = DAILY_MAX
BOT_RESERVE = 9
MONTHLY_GRANT = 500
PULL_HOUR = 14
EARLIEST_PULL_MINUTE = 10 * 60
EARLY_PULL_MINUTE = 11 * 60
WEEKDAY_PULL_MINUTE = 14 * 60
EVENING_START_MINUTE = 16 * 60


def daily_cap(remaining: int | None, day: int, days_in_month: int) -> int:
    """Today's credit cap: spare credits above the floor spread over the days left, at most 30."""
    left = MONTHLY_GRANT if remaining is None else int(remaining)
    days_left = max(1, days_in_month - day + 1)
    return max(0, min(DAILY_MAX, (left - CREDIT_FLOOR) // days_left))


def pull_start_minute(weekday: int, earliest_minute: int | None) -> tuple[int, str]:
    """Minutes after midnight CT when book lines may be pulled, and why."""
    weekend = weekday >= 5
    early = earliest_minute is not None and earliest_minute < EVENING_START_MINUTE
    if not weekend and not early:
        return WEEKDAY_PULL_MINUTE, "weekday evening slate, pull at 2:00 PM CT"
    base = EARLY_PULL_MINUTE if weekend else WEEKDAY_PULL_MINUTE
    target = base
    if earliest_minute is not None:
        target = min(base, earliest_minute - 120)
    target = max(EARLIEST_PULL_MINUTE, target)
    why = "weekend" if weekend else "weekday with an early game"
    return target, f"{why}, pull at {_clock(target)} CT (11:00 AM or 2 h before the first game, never before 10:00 AM)"


def _clock(minute: int) -> str:
    hour, mins = divmod(int(minute), 60)
    suffix = "AM" if hour < 12 else "PM"
    shown = hour if 1 <= hour <= 12 else (hour - 12 if hour > 12 else 12)
    return f"{shown}:{mins:02d} {suffix}"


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
    hour: int = 15,
    already_pulled: bool = False,
    spent_today: int = 0,
    cap: int | None = None,
) -> dict:
    """Choose event calls. `grouped` items have event_id, sport_key, markets.

    markets is a list of {market, priority, pick_ids}. priority 0 is Bot,
    1 is Koat, 2 is Top Alt Lines. `spent_today` is credits already used today.
    """
    if cap is None:
        cap = daily_cap(remaining, day, days_in_month)
    credits_left = MONTHLY_GRANT if remaining is None else int(remaining)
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

    day_left = cap - int(spent_today) - spent
    over_pace = day_left <= 0
    others_cap = max(0, day_left)
    headroom = credits_left - spent - CREDIT_FLOOR - reserve
    others_cap = min(others_cap, max(0, headroom))
    extras = sorted(
        (
            (item["priority"], event_index, m_index, item)
            for event_index, event in enumerate(grouped)
            for m_index, item in enumerate(event["markets"])
            if item["priority"] > 0
        ),
        key=lambda row: (row[0], row[1], row[2]),
    )
    chosen_by_event: dict[int, list[dict]] = {}
    taken_extra = 0
    for _prio, event_index, _m, item in extras:
        if credits_left - spent - taken_extra - 1 < CREDIT_FLOOR:
            skipped_floor.extend(item["pick_ids"])
            continue
        if others_cap <= 0:
            skipped_pace.extend(item["pick_ids"])
            continue
        chosen_by_event.setdefault(event_index, []).append(item)
        others_cap -= 1
        taken_extra += 1
    for event_index, event in enumerate(grouped):
        take(event, chosen_by_event.get(event_index, []))

    calls = _merge_calls(calls)
    note = _note(spent, credits_left - spent, over_pace and bool(skipped_pace), bool(calls), cap)
    return {
        "calls": calls,
        "queried": queried,
        "skipped_floor": skipped_floor,
        "skipped_pace": skipped_pace,
        "credits": spent,
        "cap": cap,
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


def _note(spent: int, remaining_after: int, capped: bool, called: bool, cap: int) -> str:
    if not called:
        if capped:
            return f"Bot's Top 10 had no new book markets to request. Koat and alt lines wait: today's {cap}-credit budget is used."
        return "No book markets were requested. Cards stay on Model Odds."
    pace = f" Some Koat or alt lines were held back by today's {cap}-credit budget." if capped else ""
    return (
        f"Book pull for the listed props, {spent} credits if every market is returned. "
        f"About {remaining_after} credits would remain. The floor is {CREDIT_FLOOR}.{pace}"
    )
