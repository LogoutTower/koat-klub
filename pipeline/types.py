"""Shared records for the daily board. No network, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class LogGame:
    game_id: str
    ct_date: date
    home: bool
    opponent: str
    minutes: float
    values: dict[str, float]


@dataclass
class GameInfo:
    id: str
    sport: str
    away: str
    home: str
    away_name: str
    home_name: str
    start: datetime
    status: str  # scheduled | in_progress | final
    week: int | None = None
    week_label: str = ""
    featured: bool = False
    neutral: bool = False


@dataclass
class TeamDefense:
    abbrev: str
    name: str
    scored_per_game: float
    allowed_per_game: float
    pace: float
    games_played: float = 0.0
    rank_against: int = 0
    shots_against_per_game: float | None = None
    shots_rank: int | None = None
    shots_for_per_game: float | None = None


@dataclass
class PlayerSpot:
    sport: str
    player_id: str
    player: str
    position: str
    team: str
    team_name: str
    opponent: str
    opponent_name: str
    home: bool
    game_id: str
    start: datetime
    headshot: str | None
    logs: list[LogGame]
    history: list[LogGame] = field(default_factory=list)
    out: bool = False
    neutral: bool = False


@dataclass
class SportSlate:
    sport: str
    slate_date: date
    games: list[GameInfo] = field(default_factory=list)
    spots: list[PlayerSpot] = field(default_factory=list)
    goalies: list[PlayerSpot] = field(default_factory=list)
    defense: dict[str, TeamDefense] = field(default_factory=dict)
    league_allowed: float = 0.0
    league_pace: float = 0.0
    league_shots_against: float | None = None
    # Sum of qualifying out-teammate usage (NBA points per game, NHL points per game).
    missing_usage: dict[str, float] = field(default_factory=dict)
    out_names: dict[str, list[str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    # Logged skill players who are not on the prop board. DvP uses them.
    dvp_spots: list[PlayerSpot] = field(default_factory=list)
    # Opponent|position|stat -> yards (or counts) allowed per game, when the sample is real.
    position_allowed: dict[str, float] = field(default_factory=dict)
    league_position_allowed: dict[str, float] = field(default_factory=dict)
    week: int | None = None
    season_year: int | None = None
    week_label: str = ""


@dataclass
class Eval:
    """Counting-stat evaluation against one line."""

    mean: float
    slow: float
    line: float
    direction: str | None
    edge: float
    std: float
    prob: float
    score: int
    season_avg: float
    l5_avg: float
    l10_avg: float
    l5_hits: int
    l5_n: int
    l10_hits: int
    l10_n: int
    sample: int
    play_up_to: float
    min_edge: float
