"""League injuries and headlines from ESPN's public site API. No key.

A failed fetch keeps the last good sport block. Nothing here is written
when the feed did not send it, and article bodies are not stored.
"""

from __future__ import annotations

import re
from datetime import datetime

from pipeline.types import SportSlate
from pipeline.util import fold_name, format_ct, format_ct_stamp, iso_z, parse_dt

NEWS_URL = "https://site.api.espn.com/apis/site/v2/sports/{path}/news?limit=12"
INJURY_URL = "https://site.api.espn.com/apis/site/v2/sports/{path}/injuries"
PATHS = {"NBA": "basketball/nba", "NHL": "hockey/nhl", "NFL": "football/nfl", "CFB": "football/college-football"}
STATUSES = {
    "out": "Out",
    "doubtful": "Doubtful",
    "questionable": "Questionable",
    "day-to-day": "Day-to-day",
    "day to day": "Day-to-day",
    "injured reserve": "IR",
    "ir": "IR",
}
HEADLINE_CAP = 12
BLURB_CAP = 180


def build_news(client, slates: list[SportSlate], previous: dict | None, moment: datetime, failed_sports) -> dict:
    teams = _team_index(slates)
    sports = {}
    failed = set(failed_sports)
    for sport in ("NBA", "NHL", "NFL", "CFB"):
        prior = ((previous or {}).get("sports") or {}).get(sport)
        if sport in failed:
            sports[sport] = keep_sport(prior, "The slate fetch failed, so this report was left as last published.")
            continue
        try:
            path = PATHS[sport]
            injuries = client.get_json(INJURY_URL.format(path=path), ttl=600)
            headlines = client.get_json(NEWS_URL.format(path=path), ttl=600)
            sports[sport] = sport_block(sport, injuries, headlines, teams.get(sport, {}), moment)
        except Exception:
            sports[sport] = keep_sport(prior, "This feed did not respond.")
    return {
        "updatedAt": iso_z(moment),
        "updatedAtCt": format_ct_stamp(moment),
        "source": "ESPN public injury and news feeds",
        "sports": sports,
    }


def sport_block(sport: str, injuries_payload: dict, news_payload: dict, teams: dict[str, tuple[str, str]], moment: datetime) -> dict:
    return {
        "ok": True,
        "stale": False,
        "updatedAt": iso_z(moment),
        "updatedAtCt": format_ct_stamp(moment),
        "note": None,
        "injuries": parse_injuries(sport, injuries_payload, teams),
        "headlines": parse_headlines(news_payload),
    }


def keep_sport(previous: dict | None, reason: str) -> dict:
    """Return the last good block, or an empty one. Never fill in a headline."""
    if not previous or (not previous.get("injuries") and not previous.get("headlines")):
        return {
            "ok": False,
            "stale": False,
            "updatedAt": None,
            "updatedAtCt": None,
            "note": f"{reason} No earlier report is saved.",
            "injuries": [],
            "headlines": [],
        }
    when = previous.get("updatedAtCt") or "an earlier run"
    kept = {
        "ok": False,
        "stale": True,
        "updatedAt": previous.get("updatedAt"),
        "updatedAtCt": previous.get("updatedAtCt"),
        "note": f"{reason} Showing the last update from {when}.",
        "injuries": list(previous.get("injuries") or []),
        "headlines": list(previous.get("headlines") or []),
    }
    return kept


def parse_injuries(sport: str, payload: dict, teams: dict[str, tuple[str, str]]) -> list[dict]:
    rows = []
    seen = set()
    for block in payload.get("injuries") or []:
        label = block.get("displayName") or ""
        abbrev, team_name = _team(label, teams)
        for item in block.get("injuries") or []:
            athlete = item.get("athlete") or {}
            name = athlete.get("displayName") or ""
            if not name:
                continue
            status = _status(item.get("status"))
            if not status:
                continue
            key = (abbrev or label, fold_name(name), status)
            if key in seen:
                continue
            seen.add(key)
            updated = item.get("date") or None
            rows.append(
                {
                    "id": _injury_id(sport, abbrev or fold_name(label), name),
                    "team": abbrev,
                    "teamName": team_name or label,
                    "player": name,
                    "status": status,
                    "injury": _injury_label(item.get("details") or {}),
                    "updated": updated,
                    "updatedCt": _stamp(updated),
                }
            )
    rows.sort(key=lambda row: (row["teamName"], row["player"]))
    return rows


def parse_headlines(payload: dict) -> list[dict]:
    rows = []
    for article in payload.get("articles") or []:
        headline = (article.get("headline") or "").strip()
        url = ((article.get("links") or {}).get("web") or {}).get("href") or ""
        url = _https(url)
        if not headline or not url.startswith("https://"):
            continue
        published = article.get("published") or article.get("lastModified")
        rows.append(
            {
                "id": f"headline-{article.get('id') or len(rows)}",
                "headline": headline,
                "blurb": _blurb(article.get("description"), headline),
                "source": "ESPN",
                "url": url,
                "published": published,
                "timeCt": _stamp(published),
            }
        )
        if len(rows) >= HEADLINE_CAP:
            break
    return rows


def apply_injury_flags(rows: list[dict], news: dict, out_names: dict[str, dict[str, list[str]]]) -> None:
    """Mark a row when the player is listed, or a high-usage teammate is out."""
    listed: dict[tuple[str, str, str], dict] = {}
    for sport, block in (news.get("sports") or {}).items():
        for item in block.get("injuries") or []:
            listed[(sport, item.get("team") or "", fold_name(item.get("player") or ""))] = item
    for row in rows:
        sport = row.get("sport") or ""
        team = row.get("team") or ""
        own = listed.get((sport, team, fold_name(row.get("player") or "")))
        mates = []
        mate_id = None
        for name in (out_names.get(sport) or {}).get(team) or []:
            if fold_name(name) == fold_name(row.get("player") or ""):
                continue
            mates.append(name)
            found = listed.get((sport, team, fold_name(name)))
            if found and mate_id is None:
                mate_id = found["id"]
        if not own and not mates:
            row.pop("injury", None)
            continue
        row["injury"] = {
            "status": own["status"] if own else None,
            "newsId": own["id"] if own else mate_id,
            "teammatesOut": mates[:4],
        }


def _team_index(slates: list[SportSlate]) -> dict[str, dict[str, tuple[str, str]]]:
    index: dict[str, dict[str, tuple[str, str]]] = {}
    for slate in slates:
        sport_index = index.setdefault(slate.sport, {})
        for defense in slate.defense.values():
            sport_index[fold_name(defense.name)] = (defense.abbrev, defense.name)
        for game in slate.games:
            sport_index[fold_name(game.home_name)] = (game.home, game.home_name)
            sport_index[fold_name(game.away_name)] = (game.away, game.away_name)
    return index


def _team(label: str, teams: dict[str, tuple[str, str]]) -> tuple[str, str]:
    found = teams.get(fold_name(label))
    if found:
        return found
    return "", label


def _status(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    mapped = STATUSES.get(text.lower())
    if mapped:
        return mapped
    return text


_GENERIC_DETAIL = {"not specified", "unspecified", "other", "n/a", "none", "unknown"}


def _injury_label(details: dict) -> str | None:
    kind = str(details.get("type") or "").strip()
    detail = str(details.get("detail") or "").strip()
    if detail.lower() in _GENERIC_DETAIL:
        detail = ""
    if kind and detail and detail.lower() not in kind.lower():
        label = f"{kind} {detail}"
    else:
        label = kind or detail
    return label or None


def _blurb(description: object, headline: str) -> str | None:
    if not description:
        return None
    text = re.sub(r"<[^>]+>", " ", str(description))
    text = re.sub(r"\s+", " ", text).strip().lstrip("—").strip()
    if not text or text == headline:
        return None
    if len(text) > BLURB_CAP:
        text = text[: BLURB_CAP - 1].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return text


def _https(url: str) -> str:
    text = url.strip()
    if text.startswith("http://"):
        return "https://" + text[len("http://") :]
    return text


def _stamp(value: object) -> str | None:
    if not value:
        return None
    try:
        return format_ct(parse_dt(str(value)))
    except (TypeError, ValueError):
        return None


def _injury_id(sport: str, team: str, name: str) -> str:
    slug = fold_name(name) or "player"
    club = re.sub(r"[^a-z0-9]+", "", (team or "team").lower())
    return f"injury-{sport.lower()}-{club}-{slug}"
