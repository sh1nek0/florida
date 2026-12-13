from __future__ import annotations

from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


def now() -> datetime:
    return datetime.now(timezone.utc)


def stable_id(namespace: str, key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'florida:{namespace}:{key}'))


class SourceId(StrEnum):
    MAFIAUNIVERSE = 'mafiauniverse'
    MEDIA_GAME = 'media_game'
    GO_MAFIA = 'go_mafia'
    WAKEUP_MAFIA = 'wakeup_mafia'
    POLEMICA = 'polemica'


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    source: SourceId
    external_id: str = Field(min_length=1)
    source_url: HttpUrl
    observed_at: datetime = Field(default_factory=now)

    @field_validator('observed_at')
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError('Timezone is required')
        return value.astimezone(timezone.utc)

    @property
    def key(self) -> str:
        return f'{self.source}:{self.external_id}'


class Source(BaseModel):
    id: SourceId
    name: str
    url: HttpUrl


class SourceStatistics(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    games: int | None = Field(default=None, ge=0)
    wins: int | None = Field(default=None, ge=0)
    win_rate: float | None = Field(default=None, ge=0, le=100)
    average_extra: float | None = None
    penalties_count: int | None = Field(default=None, ge=0)
    tournaments: int | None = Field(default=None, ge=0)
    rank: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def consistent(self):
        if self.games is not None and self.wins is not None and self.wins > self.games:
            raise ValueError('Wins exceed games')
        return self


class PlayerAccount(Record):
    nickname: str = Field(min_length=1)
    club: str | None = None
    location: str | None = None
    aliases: list[str] = Field(default_factory=list)
    statistics: SourceStatistics = Field(default_factory=SourceStatistics)
    visibility: Literal['public', 'authenticated'] = 'public'


class Player(BaseModel):
    id: str
    nickname: str
    accounts: list[str]
    aliases: list[str] = Field(default_factory=list)


class PlayerAlias(Record):
    account_key: str
    nickname: str


class Club(Record):
    name: str


class Tournament(Record):
    name: str
    start_date: date | None = None
    end_date: date | None = None
    club: str | None = None
    location: str | None = None
    scoring_system: str | None = None
    mode: Literal['online', 'offline', 'unknown'] = 'unknown'
    visibility: Literal['public', 'authenticated'] = 'public'


class Role(StrEnum):
    CITIZEN = 'citizen'
    SHERIFF = 'sheriff'
    MAFIA = 'mafia'
    DON = 'don'

    @property
    def team(self) -> str:
        return 'red' if self in (Role.CITIZEN, Role.SHERIFF) else 'black'


class GameParticipant(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    account_key: str
    role: Role
    extra: float | None = None
    extra_scale: float | None = Field(default=None, gt=0)
    penalty: float | None = Field(default=None, ge=0)
    mvp: bool | None = None


class Game(Record):
    tournament_name: str
    tournament_key: str
    club: str | None = None
    played_at: datetime
    number: str
    table: str
    round: str
    mode: Literal['online', 'offline', 'unknown'] = 'unknown'
    winner: Literal['red', 'black']
    participants: list[GameParticipant]

    @field_validator('played_at')
    @classmethod
    def aware_date(cls, value):
        return Record.aware(value)


class ResultParticipant(BaseModel):
    """An observed result row; a nickname alone is not an account identity."""
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    seat: int | None = Field(default=None, ge=1)
    result_rank: int | None = Field(default=None, ge=1)
    nickname: str | None = None
    external_id: str | None = None
    source_url: HttpUrl | None = None
    account_key: str | None = None
    role: Role | None = None
    role_text: str | None = None
    score: float | None = None
    extra: float | None = None
    penalty: float | None = None
    score_breakdown: str | None = None


class ResultEvidence(BaseModel):
    source_url: HttpUrl
    observed_at: datetime
    published_at_text: str | None = None

    @field_validator('observed_at')
    @classmethod
    def aware(cls, value):
        return Record.aware(value)


class SourceGameResult(BaseModel):
    """Published game results, independent of the strict FGR protocol model."""
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    source: SourceId
    external_id: str | None = None
    locator: str | None = None
    scope: str | None = None
    visibility: Literal['public', 'authenticated'] = 'public'
    source_url: HttpUrl
    observed_at: datetime = Field(default_factory=now)
    played_date: date | None = None
    played_at_text: str | None = None
    tournament_name: str | None = None
    tournament_external_id: str | None = None
    number: str | None = None
    table: str | None = None
    round: str | None = None
    judge: str | None = None
    winner: Literal['red', 'black'] | None = None
    outcome_text: str | None = None
    mode: Literal['online', 'offline', 'unknown'] = 'unknown'
    participants: list[ResultParticipant] = Field(default_factory=list)
    evidence: list[ResultEvidence] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @field_validator('observed_at')
    @classmethod
    def aware(cls, value):
        return Record.aware(value)

    @model_validator(mode='after')
    def identifiable(self):
        if not self.external_id and not self.locator:
            raise ValueError('An observed source ID or stable page locator is required')
        seats = [p.seat for p in self.participants if p.seat is not None]
        if len(seats) != len(set(seats)):
            raise ValueError('Duplicate result seats')
        return self

    @property
    def key(self):
        return f'{self.source}:{self.scope + ":" if self.scope else ""}{self.external_id or "locator:" + self.locator}'


class RatingSystem(Record):
    name: str
    version: str | None = None


class RatingSnapshot(Record):
    account_key: str
    system: str
    value: float
    pool: str | None = None


class IdentityMatch(BaseModel):
    left: str
    right: str
    reasons: list[str]
    status: Literal['pending', 'confirmed', 'rejected'] = 'pending'


class ParseRun(BaseModel):
    id: str
    source: SourceId
    started_at: datetime
    finished_at: datetime
    status: str
    kind: str
    accounts: int
    tournaments: int
    games: int
    game_results: int = 0
    limitations: list[str]


class Batch(BaseModel):
    source: SourceId
    # Set only when an adapter observed the complete current event snapshot.
    result_event_snapshot: str | None = None
    status: Literal['partial', 'ok', 'unavailable', 'policy_blocked', 'robots_blocked', 'auth_required', 'schema_changed', 'needs_review'] = 'partial'
    accounts: list[PlayerAccount] = Field(default_factory=list)
    tournaments: list[Tournament] = Field(default_factory=list)
    games: list[Game] = Field(default_factory=list)
    game_results: list[SourceGameResult] = Field(default_factory=list)
    ratings: list[RatingSnapshot] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    coverage: str = 'partial_public_snapshot'
    next_url: str | None = None
    observed_at: datetime = Field(default_factory=now)
