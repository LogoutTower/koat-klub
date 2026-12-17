"""HTTP, time, and parsing helpers. Standard library only."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

USER_AGENT = "KoatKlub/1.0"


def merge_logs(current: list, prior: list) -> list:
    """Current-season games win when an id appears in both feeds."""
    by_id = {game.game_id: game for game in prior}
    for game in current:
        by_id[game.game_id] = game
    return sorted(by_id.values(), key=lambda game: (game.ct_date, game.game_id))


def now_ct() -> datetime:
    return datetime.now(CT)


def parse_dt(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def format_ct(moment: datetime) -> str:
    local = moment.astimezone(CT)
    hour = str(int(local.strftime("%I")))
    return f"{local.strftime('%a')} {hour}:{local.strftime('%M')} {local.strftime('%p')} CT"


def format_ct_stamp(moment: datetime) -> str:
    local = moment.astimezone(CT)
    hour = str(int(local.strftime("%I")))
    return f"{local.strftime('%b')} {local.day}, {hour}:{local.strftime('%M')} {local.strftime('%p')} CT"


def iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def fold_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("'", "").replace(".", "")
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    return re.sub(r"[^a-z0-9]+", "", text)


def parse_minutes(value: object) -> float:
    if value is None:
        return 0.0
    text = str(value).strip()
    if text in {"", "--", "—", "DNP", "NA"}:
        return 0.0
    if ":" in text:
        minutes, seconds = text.split(":", 1)
        try:
            return float(minutes) + float(seconds) / 60.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def minutes_count(minutes: float | None, sport: str) -> bool:
    """True when a game belongs in averages, hit rates, and the model.

    Missing minutes and 0:00 never count, including an NHL line with 0:00
    time on ice. An NBA check-in under 3 minutes is not a sample either:
    a 2:00 line with a zero box was being read as a head-to-head game.
    """
    if minutes is None or minutes <= 0:
        return False
    if sport == "NBA" and minutes < 3:
        return False
    return True


def num(value: object) -> float:
    if value is None:
        return 0.0
    text = str(value).strip().replace("%", "")
    if text in {"", "--", "—", "DNP", "NA"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def made_of(value: object) -> float:
    """Parse a made-attempted cell such as '2-6' into makes."""
    if value is None:
        return 0.0
    text = str(value).strip()
    if "-" in text:
        made, _attempted = text.split("-", 1)
        return num(made)
    return num(text)


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class HttpClient:
    """Small cached GET client with retries. Cache files stay local."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def peek(self, url: str, ttl: int) -> dict | list | None:
        return self._read(url, ttl)

    def get_json(self, url: str, *, ttl: int = 3600) -> dict | list:
        payload, _meta = self.get_observed(url, ttl=ttl)
        return payload

    def get_observed(self, url: str, *, ttl: int = 3600) -> tuple[dict | list, dict]:
        cached = self._read(url, ttl)
        if cached is not None:
            return cached, {"cached": True, "remaining": None, "cost": 0}
        payload, headers = self._fetch(url)
        self._write(url, payload)
        return payload, {
            "cached": False,
            "remaining": _header_int(headers, "x-requests-remaining"),
            "cost": _header_int(headers, "x-requests-last") or 0,
        }

    def _path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read(self, url: str, ttl: int) -> dict | list | None:
        path = self._path(url)
        stamp = path.with_suffix(".stamp")
        if not path.exists() or not stamp.exists():
            return None
        try:
            age = time.time() - float(stamp.read_text().strip())
            if age > ttl:
                return None
            return json.loads(path.read_text())
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def _write(self, url: str, payload: dict | list) -> None:
        path = self._path(url)
        text = json.dumps(payload)
        with self._lock:
            path.write_text(text)
            path.with_suffix(".stamp").write_text(str(time.time()))

    def _fetch(self, url: str) -> tuple[dict | list, dict]:
        last_error: Exception | None = None
        for attempt in range(3):
            request = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    raw = response.read()
                    headers = {key.lower(): value for key, value in response.headers.items()}
                return json.loads(raw.decode("utf-8")), headers
            except urllib.error.HTTPError as error:
                last_error = error
                if error.code in {429, 500, 502, 503, 504}:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
                last_error = error
                time.sleep(0.4 * (2**attempt))
        raise RuntimeError(f"GET failed for {url}: {last_error}")


def _header_int(headers: dict, name: str) -> int | None:
    raw = headers.get(name)
    if raw is None:
        return None
    try:
        return int(str(raw).split(",")[0].strip())
    except ValueError:
        return None
