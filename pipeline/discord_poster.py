"""Post the board to Discord with a webhook. No bot token and no extra host.

A missing webhook is a clean skip. The hourly job keeps running.
Webhook URLs and the odds key are never printed or written to discord_state.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from pipeline.util import CT, iso_z

GOLD = 0xD4AF37
SITE = "https://logouttower.github.io/koat-klub/"
RECEIPTS_URL = "https://logouttower.github.io/koat-klub/#receipts"
LOGO = "https://logouttower.github.io/koat-klub/koat-klub-logo.png"
USERNAME = "Koat Klub Bot"
KINDS = ("bot_top10", "koat_top10", "receipts")
WEBHOOKS = {
    "bot_top10": "DISCORD_WEBHOOK_BOT_TOP10",
    "koat_top10": "DISCORD_WEBHOOK_KOAT_TOP10",
    "receipts": "DISCORD_WEBHOOK_RECEIPTS",
}
FALLBACK = "DISCORD_WEBHOOK_URL"
TITLE_LIMIT = 256
DESC_LIMIT = 4096
FIELD_NAME = 256
FIELD_VALUE = 1024
FIELD_CAP = 25
EMBED_LIMIT = 6000
SECRET_RE = re.compile(r"https://(?:discord(?:app)?\.com|discord\.gg)/\S+", re.IGNORECASE)
KEY_RE = re.compile(r"apiKey=[^&\s\"']+")
ROI_NOTE = (
    "ROI is profit divided by units risked on settled picks that have a price. "
    "A model main play uses an assumed -110, not a quoted line. "
    "Longshots without a book price stay in the hit rate and out of ROI."
)


def clip(text: object, limit: int) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    if limit <= 1:
        return value[:limit]
    return value[: limit - 1].rstrip() + "…"


def scrub(error: object) -> str:
    text = KEY_RE.sub("apiKey=REDACTED", str(error))
    text = SECRET_RE.sub("[webhook]", text)
    return text[:200]


def webhook_for(kind: str, env: dict[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    specific = str(source.get(WEBHOOKS[kind]) or "").strip()
    if specific:
        return specific
    return str(source.get(FALLBACK) or "").strip()


def any_webhook(env: dict[str, str] | None = None) -> bool:
    source = env if env is not None else os.environ
    names = [FALLBACK, *WEBHOOKS.values()]
    return any(str(source.get(name) or "").strip() for name in names)


def book_text(pick: dict) -> str:
    """Use a stored book name only when the row says the line came from a book."""
    if pick.get("oddsSource") == "book":
        label = str(pick.get("bookLabel") or "").strip()
        if label and label.lower() not in {"model", "book"}:
            return label
        line_label = str(pick.get("lineLabel") or "")
        if line_label.startswith("Real line ·"):
            name = line_label.split("·", 1)[1].strip()
            if name:
                return name
    if str(pick.get("lineLabel") or "") == "No book line yet":
        return "No book line yet"
    return "Model Odds"


def _pct(value: object) -> str:
    try:
        return f"{round(float(value) * 100)}%"
    except (TypeError, ValueError):
        return "—"


def _record(bucket: dict | None) -> str:
    row = bucket or {}
    wins = int(row.get("wins") or 0)
    losses = int(row.get("losses") or 0)
    pushes = int(row.get("pushes") or 0)
    roi = row.get("roi")
    roi_text = "—" if not isinstance(roi, (int, float)) else f"{float(roi) * 100:+.1f}%"
    push_text = f", {pushes} pushes" if pushes else ""
    return f"{wins}-{losses}{push_text} · ROI {roi_text}"


def embed_chars(embed: dict) -> int:
    footer = embed.get("footer") or {}
    total = len(embed.get("title") or "") + len(embed.get("description") or "") + len(footer.get("text") or "")
    for field in embed.get("fields") or []:
        total += len(field.get("name") or "") + len(field.get("value") or "")
    return total


def _fit(embed: dict) -> dict:
    fitted = {
        "title": clip(embed.get("title"), TITLE_LIMIT),
        "url": embed.get("url"),
        "description": clip(embed.get("description"), DESC_LIMIT),
        "color": GOLD,
        "fields": [],
        "footer": {"text": clip((embed.get("footer") or {}).get("text") or "Research only. Not a sportsbook.", 2048)},
    }
    for field in (embed.get("fields") or [])[:FIELD_CAP]:
        fitted["fields"].append(
            {
                "name": clip(field.get("name") or "Pick", FIELD_NAME) or "Pick",
                "value": clip(field.get("value") or "—", FIELD_VALUE) or "—",
            }
        )
    while fitted["fields"] and embed_chars(fitted) > EMBED_LIMIT:
        fitted["fields"].pop()
    if embed_chars(fitted) > EMBED_LIMIT:
        room = max(0, EMBED_LIMIT - (embed_chars(fitted) - len(fitted["description"])))
        fitted["description"] = clip(fitted["description"], room)
    return fitted


def message(embeds: list[dict]) -> dict:
    return {
        "username": USERNAME,
        "avatar_url": LOGO,
        "embeds": [_fit(embed) for embed in embeds[:10]],
    }


def _pick_line(pick: dict) -> str:
    prop = " ".join(
        part
        for part in (str(pick.get("statLabel") or pick.get("stat") or "Prop"), str(pick.get("direction") or ""), str(pick.get("lineDisplay") or ""))
        if part
    )
    matchup = pick.get("matchup") or f"{pick.get('team') or ''} vs {pick.get('opponent') or ''}"
    return f"{matchup} · {prop} · {book_text(pick)} · Bot {_pct(pick.get('prob'))} · L5 {pick.get('l5') or '—'} · L10 {pick.get('l10') or '—'}"


def bot_top10_message(board: dict, *, model_only: bool) -> dict | None:
    picks = [pick for pick in board.get("picks") or [] if isinstance(pick.get("botRank"), int)]
    picks.sort(key=lambda pick: int(pick["botRank"]))
    picks = picks[:10]
    if not picks:
        return None
    slate = str((board.get("meta") or {}).get("slateDate") or "")
    counts: dict[str, int] = {}
    for pick in picks:
        sport = str(pick.get("sport") or "")
        counts[sport] = counts.get(sport, 0) + 1
    breakdown = " · ".join(f"{sport} {counts[sport]}" for sport in ("NBA", "NHL", "NFL", "CFB") if counts.get(sport))
    note = "Book lines were not pulled. Every line below is Model Odds." if model_only else "A book name is shown only when that line was pulled. Every other line is Model Odds."
    fields = [
        {"name": f"{int(pick['botRank'])} · {pick.get('player') or 'Player'}", "value": _pick_line(pick)}
        for pick in picks
    ]
    why_fields = []
    for pick in picks:
        if int(pick["botRank"]) > 5:
            continue
        lines = pick.get("whyTop5") or pick.get("rationale") or []
        text = " ".join(str(line) for line in lines if str(line).strip())
        if text:
            why_fields.append({"name": f"{int(pick['botRank'])} · {pick.get('player') or 'Player'}", "value": text})
    embeds = [
        {
            "title": f"Bot's Top 10 · {slate}",
            "url": SITE,
            "description": f"Slate {slate}. {breakdown}. {note}",
            "fields": fields,
            "footer": {"text": "Research only. Not a sportsbook."},
        }
    ]
    if why_fields:
        embeds.append(
            {
                "title": "Why the top 5",
                "url": SITE,
                "description": "Short reasons from the published board.",
                "fields": why_fields,
                "footer": {"text": "Research only. Not a sportsbook."},
            }
        )
    return message(embeds)


def koat_hash(payload: dict | None) -> str | None:
    picks = (payload or {}).get("picks") or []
    if not picks:
        return None
    blob = json.dumps(picks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def koat_message(payload: dict) -> dict | None:
    picks = payload.get("picks") or []
    if not picks:
        return None
    slate = str(payload.get("date") or "")
    fields = []
    for item in picks[:10]:
        pick = item.get("pick") if isinstance(item, dict) else None
        if not isinstance(pick, dict):
            continue
        rank = item.get("rank") or len(fields) + 1
        note = str(item.get("note") or "").strip()
        value = _pick_line(pick)
        if note:
            value = f"{value} · {note}"
        fields.append({"name": f"{rank} · {pick.get('player') or 'Player'}", "value": value})
    if not fields:
        return None
    return message(
        [
            {
                "title": f"Koat's Top 10 · {slate}".strip(),
                "url": SITE,
                "description": "Koat's published list changed. Lines keep the label stored on each pick.",
                "fields": fields,
                "footer": {"text": "Research only. Not a sportsbook."},
            }
        ]
    )


def _rows_for(receipts: dict, key: str, day: str) -> list[dict]:
    return [row for row in receipts.get(key) or [] if row.get("slateDate") == day]


RECEIPTS_FROM = "2026-12-19"  # Discord Receipts start with Dec 19; older days are not posted.


def _same_day_alt(row: dict, day: str) -> bool:
    """Alt lines count for a slate only when the game is played that Central day."""
    from pipeline.milestones import game_day_ct

    game_day = game_day_ct({**row, "slateDate": row.get("slateDate") or day})
    return game_day is None or game_day == day


def _alt_rows_for(receipts: dict, day: str) -> list[dict]:
    return [row for row in _rows_for(receipts, "altLinePicks", day) if _same_day_alt(row, day)]


def completed_days(receipts: dict) -> list[str]:
    """A slate is ready once its board props, Koat's picks and same-day alt lines have left PENDING.

    Alt lines from other days (later NFL/CFB games logged under an earlier slate) never hold a day back.
    """
    days = sorted({str(row.get("slateDate")) for key in ("picks", "altLinePicks", "koatPicks") for row in receipts.get(key) or [] if row.get("slateDate")})
    ready = []
    for day in days:
        if day < RECEIPTS_FROM:
            continue
        rows = _rows_for(receipts, "picks", day) + _alt_rows_for(receipts, day) + _rows_for(receipts, "koatPicks", day)
        if not rows or any(row.get("status") in {None, "PENDING"} for row in rows):
            continue
        if any(row.get("status") in {"WIN", "LOSS", "PUSH", "VOID"} for row in rows):
            ready.append(day)
    return ready


def _bucket(rows: list[dict]) -> dict:
    from pipeline.grader import bucket

    return bucket(rows)


def receipts_message(receipts: dict, day: str) -> dict:
    board_rows = _rows_for(receipts, "picks", day)
    bot_rows = [row for row in board_rows if isinstance(row.get("botRank"), int)]
    koat_rows = _rows_for(receipts, "koatPicks", day)
    alt_rows = _alt_rows_for(receipts, day)
    fields = [
        {"name": "Overall board", "value": _record(receipts.get("record"))},
        {"name": f"Slate {day}", "value": _record(_bucket(board_rows))},
        {"name": "Bot's Top 10", "value": _record(_bucket(bot_rows))},
        {"name": "Top Alt Lines", "value": _record(_bucket(alt_rows))},
    ]
    if koat_rows:
        fields.insert(3, {"name": "Koat's Top 10", "value": _record(_bucket(koat_rows))})
    return message(
        [
            {
                "title": f"Receipts · {day}",
                "url": RECEIPTS_URL,
                "description": ROI_NOTE,
                "fields": fields,
                "footer": {"text": "Research only. Not a sportsbook."},
            }
        ]
    )


def lines_were_pulled(odds_state: dict | None, slate: str) -> bool:
    state = odds_state or {}
    if not state.get("pulled"):
        return False
    posted = str(state.get("slateDate") or "")
    if posted:
        return posted == slate
    return str(state.get("day") or "") == slate


def bot_is_due(board: dict, odds_state: dict | None, now: datetime, state: dict) -> bool:
    slate = str((board.get("meta") or {}).get("slateDate") or "")
    if not slate:
        return False
    if str((state.get("bot_top10") or {}).get("slateDate") or "") == slate:
        return False
    if not any(isinstance(pick.get("botRank"), int) for pick in board.get("picks") or []):
        return False
    moment = now.astimezone(CT)
    return lines_were_pulled(odds_state, slate) or moment.hour >= 16


def jobs_for(
    board: dict,
    odds_state: dict | None,
    koat: dict | None,
    receipts: dict | None,
    state: dict,
    now: datetime,
    force: set[str],
) -> list[dict]:
    """Normal hours post only what is due. A force set posts those kinds again."""
    wanted = set(KINDS) if not force else set(force)
    jobs = []
    slate = str((board.get("meta") or {}).get("slateDate") or "")
    if "bot_top10" in wanted and ("bot_top10" in force or bot_is_due(board, odds_state, now, state)):
        model_only = not lines_were_pulled(odds_state, slate)
        payload = bot_top10_message(board, model_only=model_only)
        if payload:
            jobs.append({"kind": "bot_top10", "payload": payload, "mark": {"slateDate": slate, "modelOnly": model_only}})
    digest = koat_hash(koat)
    posted_hash = str((state.get("koat_top10") or {}).get("hash") or "")
    if "koat_top10" in wanted and digest and ("koat_top10" in force or digest != posted_hash):
        payload = koat_message(koat or {})
        if payload:
            jobs.append({"kind": "koat_top10", "payload": payload, "mark": {"hash": digest}})
    posted_days = set((state.get("receipts") or {}).get("dates") or [])
    if "receipts" in wanted:
        for day in completed_days(receipts or {}):
            if day in posted_days and "receipts" not in force:
                continue
            jobs.append({"kind": "receipts", "payload": receipts_message(receipts or {}, day), "mark": {"date": day}})
    return jobs


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _remember(state: dict, job: dict, now: datetime) -> None:
    stamp = iso_z(now)
    if job["kind"] == "bot_top10":
        state["bot_top10"] = {**job["mark"], "postedAt": stamp}
    elif job["kind"] == "koat_top10":
        state["koat_top10"] = {**job["mark"], "postedAt": stamp}
    elif job["kind"] == "receipts":
        dates = list((state.get("receipts") or {}).get("dates") or [])
        day = job["mark"]["date"]
        if day not in dates:
            dates.append(day)
        state["receipts"] = {"dates": dates, "postedAt": stamp}


def _write_state(path: Path, state: dict) -> None:
    text = json.dumps(state, indent=2, ensure_ascii=False) + "\n"
    if SECRET_RE.search(text) or "apiKey=" in text:
        raise RuntimeError("refusing to write discord state that contains a secret")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def send_webhook(url: str, payload: dict) -> None:
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "KoatKlub/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Discord returned {error.code}") from None


def post_due(
    root: Path,
    *,
    env: dict[str, str] | None = None,
    now: datetime | None = None,
    dry_run: bool = False,
    force: set[str] | None = None,
    send=send_webhook,
) -> list[dict]:
    """Return the jobs that were printed or sent. Dry-run does not write state."""
    moment = now or datetime.now(CT)
    data = root / "public" / "data"
    board = _load(data / "picks.json")
    odds_state = _load(data / "odds_state.json")
    koat = _load(data / "koat_picks.json")
    receipts = _load(data / "receipts.json")
    state_path = data / "discord_state.json"
    state = _load(state_path)
    selected = set(force or [])
    if "all" in selected:
        selected = set(KINDS)
    jobs = jobs_for(board, odds_state, koat, receipts, state, moment, selected)
    if selected:
        jobs = [job for job in jobs if job["kind"] in selected]
    if not jobs:
        print("[discord] nothing to post", flush=True)
        return []
    if not dry_run and not any_webhook(env):
        print("[discord] no webhook configured; skipping posts", flush=True)
        return []
    sent: list[dict] = []
    for job in jobs:
        url = webhook_for(job["kind"], env)
        if dry_run:
            print(json.dumps({"kind": job["kind"], "payload": job["payload"]}, ensure_ascii=False), flush=True)
            sent.append(job)
            continue
        if not url:
            print(f"[discord] no webhook for {job['kind']}; skipping", flush=True)
            continue
        try:
            send(url, job["payload"])
        except Exception as error:  # noqa: BLE001
            print(f"[discord] {job['kind']} was not posted: {scrub(error)}", flush=True)
            continue
        _remember(state, job, moment)
        sent.append(job)
        print(f"[discord] posted {job['kind']}", flush=True)
    if sent and not dry_run:
        _write_state(state_path, state)
    return sent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Post Koat Klub updates to Discord")
    parser.add_argument("--root", default=".")
    parser.add_argument("--dry-run", action="store_true", help="Print embed JSON and do not send")
    parser.add_argument("--force-post", choices=[*KINDS, "all"], default=None)
    args = parser.parse_args(argv)
    force = set()
    if args.force_post == "all":
        force = set(KINDS)
    elif args.force_post:
        force = {args.force_post}
    try:
        post_due(Path(args.root).resolve(), dry_run=args.dry_run, force=force)
    except Exception as error:  # noqa: BLE001
        print(f"[discord] skipped after an error: {scrub(error)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
