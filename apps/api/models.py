from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from nifds.domain.forecast import Evidence, Strict


class Health(BaseModel):
    status: Literal["OK"]
    request_id: UUID


class Instrument(BaseModel):
    id: UUID
    symbol: str
    name: str
    exchange: Literal["NSE"]
    segment: Literal["CASH"]
    currency: Literal["INR"]
    isin: str | None
    tick_size: str
    lot_size: int
    alias_valid_from: AwareDatetime
    alias_valid_to: AwareDatetime | None


class InstrumentPage(BaseModel):
    items: list[Instrument]
    next_cursor: str | None
    request_id: UUID


class WatchlistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1, strict=True)
    instrument_ids: list[UUID] = Field(max_length=20)

    @field_validator("instrument_ids")
    @classmethod
    def distinct(cls, ids):
        if len(set(ids)) != len(ids):
            raise ValueError("Remove duplicate instruments")
        return ids


class Watchlist(BaseModel):
    id: UUID
    name: Literal["default"]
    version: int
    instrument_ids: list[UUID]
    updated_at: AwareDatetime


class Bar(BaseModel):
    start: AwareDatetime
    end: AwareDatetime
    available_at: AwareDatetime
    open: str
    high: str
    low: str
    close: str
    volume: int
    revision: int
    adjustment_version: str


class BarWindow(BaseModel):
    instrument_id: UUID
    as_of: AwareDatetime
    bars: list[Bar]
    missing_starts: list[AwareDatetime]
    request_id: UUID


class NewsVersion(Strict):
    id: UUID
    revision: int
    headline: str
    source_url: str | None
    published_at: AwareDatetime | None
    received_at: AwareDatetime
    processed_at: AwareDatetime
    available_at: AwareDatetime
    availability_basis: Literal["OBSERVED", "ASSUMED_DELAY"]
    event_facts: dict
    supporting_passages: list[str]
    quality: Literal["VALID", "AMBIGUOUS", "QUARANTINED"]


class Event(Strict):
    id: UUID
    instrument_id: UUID | None
    event_type: Literal["EARNINGS", "GUIDANCE", "CONTRACT", "LEGAL", "MANAGEMENT", "MACRO", "OTHER"]
    title: str
    first_available_at: AwareDatetime
    versions: list[NewsVersion]
    contradictions: list[str]
    analogue_summary: dict | None


class Page[T](Strict):
    items: list[T]
    next_cursor: str | None
    request_id: UUID


class ContextRow(Strict):
    instrument_id: UUID
    sector: str | None
    sector_return: float | None
    relative_volume: float | None
    relative_return: float | None


class MarketContext(Strict):
    as_of: AwareDatetime
    universe: str
    observed: int
    total: int
    breadth: float | None
    regime: str
    rule_version: str
    rows: list[ContextRow]
    request_id: UUID


ModelStatus = Literal["CANDIDATE", "VALIDATED", "CHAMPION", "REJECTED", "RETIRED"]


class Model(Strict):
    id: UUID
    name: str
    deployment_scope: str
    status: ModelStatus
    version: int
    reference_kind: Literal["CANDLE_CLOSE", "QUOTE_MID"]
    horizons_minutes: list[Literal[5, 15, 30, 60]]
    manifest_sha256: str
    training_cutoff: AwareDatetime
    latest_evaluation_id: UUID | None
    gate_summary: dict


class AuditEvent(Strict):
    id: UUID
    actor_id: UUID | None
    request_id: UUID
    action: str
    entity_type: str
    entity_id: UUID | None
    occurred_at: AwareDatetime
    outcome: Literal["SUCCESS", "DENIED", "FAILED"]
    details: dict


class ComponentStatus(Strict):
    component: str
    status: Literal["HEALTHY", "DEGRADED", "UNAVAILABLE", "DISABLED"]
    last_heartbeat_at: AwareDatetime | None
    latest_available_at: AwareDatetime | None
    reason_codes: list[str]


class SystemStatus(Strict):
    checked_at: AwareDatetime
    session_state: Literal["OPEN", "CLOSED", "HALTED"]
    system_state: Literal["HEALTHY", "DEGRADED", "UNAVAILABLE", "CLOSED"]
    mode: Literal["OFFLINE", "RESEARCH", "PAPER"]
    components: list[ComponentStatus]
    paper_entry_allowed: bool
    reason_codes: list[str]
    active_model_id: UUID | None


class Export(Strict):
    resource_id: UUID
    synthetic: bool
    generated_at: AwareDatetime
    redactions: list[str]
    manifest: dict
    metrics: dict
    assumptions: list[str]
    limitations: list[str]
    evidence: list[Evidence]
    request_id: UUID
