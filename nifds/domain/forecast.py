from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Probabilities(Strict):
    up: float
    flat: float
    down: float


class Quantiles(Strict):
    q10: float
    q50: float
    q90: float


class Prediction(Strict):
    probabilities: Probabilities
    quantiles: Quantiles
    expected_return: float
    neutral_band: float = Field(gt=0)
    calibration_version: str
    fallback_used: bool
    model_id: UUID
    snapshot_id: UUID

    @model_validator(mode="after")
    def distribution(self):
        p = self.probabilities.model_dump().values()
        q = self.quantiles
        if min(p) < 0 or max(p) > 1 or abs(sum(p) - 1) > 1e-6 or not q.q10 <= q.q50 <= q.q90:
            raise ValueError("Invalid distribution")
        return self


class Evidence(Strict):
    id: UUID
    source_id: UUID
    kind: Literal["NEWS", "MARKET", "EVENT", "FEATURE"]
    role: Literal["SUPPORT", "CONTRADICT", "CONTEXT", "LIMITATION"]
    available_at: AwareDatetime
    observation: str
    source_url: str | None


class Decision(Strict):
    id: UUID
    account_id: UUID
    decision_at: AwareDatetime
    status: Literal["READY", "BLOCKED"]
    action: Literal["WATCH", "ENTER_LONG", "HOLD", "REDUCE", "EXIT"]
    expected_net_return: float | None
    estimated_round_trip_cost: float | None = Field(ge=0)
    cost_components: dict[str, float]
    policy_version: str
    proposed_quantity: int | None
    reason_codes: list[str]

    @model_validator(mode="after")
    def costs(self):
        if (
            set(self.cost_components) != {"fees", "spread", "slippage", "impact"}
            or min(self.cost_components.values()) < 0
        ):
            raise ValueError("Four nonnegative cost components required")
        return self


class Forecast(Strict):
    id: UUID
    instrument_id: UUID
    horizon_minutes: Literal[5, 15]
    reference_kind: Literal["CANDLE_CLOSE", "QUOTE_MID"]
    reference_at: AwareDatetime
    reference_price: str = Field(pattern=r"^[0-9]+(?:\.[0-9]{1,8})?$")
    as_of: AwareDatetime
    issued_at: AwareDatetime
    target_at: AwareDatetime
    effective_remaining_seconds: int
    status: Literal["VALID", "STALE", "UNAVAILABLE", "UNSUPPORTED"]
    prediction: Prediction | None
    reason_codes: list[str]
    evidence: list[Evidence]
    delivery_checked_at: AwareDatetime
    decision: Decision | None

    @model_validator(mode="after")
    def verify(self):
        if not (
            self.reference_at <= self.as_of <= self.issued_at < self.target_at
            and self.issued_at <= self.delivery_checked_at
            and (self.target_at - self.reference_at).total_seconds() == 60 * self.horizon_minutes
            and max(0, int((self.target_at - self.delivery_checked_at).total_seconds()))
            == self.effective_remaining_seconds
            and all(e.available_at <= self.as_of for e in self.evidence)
            and Decimal(self.reference_price).is_finite()
            and Decimal(self.reference_price) > 0
            and (
                self.status != "VALID"
                or (self.issued_at - self.reference_at).total_seconds() <= 90
                and self.effective_remaining_seconds >= 60
            )
            and self.reference_at.date() == self.target_at.date()
        ):
            raise ValueError("Invalid price, evidence cutoff or timing")
        if (self.status == "VALID") != (self.prediction is not None):
            raise ValueError("Prediction does not match delivery state")
        return self

    def delivery(self, now: datetime):
        if now < self.issued_at:
            raise ValueError("Issue is not yet available")
        result = self.model_dump()
        result["delivery_checked_at"] = now
        result["effective_remaining_seconds"] = max(0, int((self.target_at - now).total_seconds()))
        # The offline data source has no continuing heartbeat after this issue.
        if now > self.issued_at and self.status == "VALID":
            reason = "TARGET_EXPIRED" if now >= self.target_at else "OFFLINE_FEED"
            result.update(status="STALE", prediction=None, decision=None, reason_codes=[reason])
        return Forecast.model_validate(result)
