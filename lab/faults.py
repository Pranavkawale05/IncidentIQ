"""Bounded, reversible faults scoped to the owned demo processes."""

from collections.abc import Callable
from math import ceil
from time import monotonic

from pydantic import BaseModel, Field
from typing import Literal


Scenario = Literal["inventory_error", "inventory_latency", "database_query_error", "orders_error", "gateway_error"]
ALLOWED = {
    "inventory": {"inventory_error", "inventory_latency", "database_query_error"},
    "orders": {"orders_error"},
    "gateway": {"gateway_error"},
}


class FaultRequest(BaseModel):
    scenario: Scenario
    duration_seconds: int = Field(strict=True, ge=1, le=120)


class FaultState:
    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._expires_at = 0.0
        self._scenario: Scenario = "inventory_error"

    def activate(self, duration_seconds: int, scenario: Scenario = "inventory_error") -> None:
        self._scenario = scenario
        self._expires_at = self._clock() + duration_seconds

    def reset(self) -> None:
        self._expires_at = 0.0

    @property
    def remaining_seconds(self) -> int:
        return max(0, ceil(self._expires_at - self._clock()))

    @property
    def active(self) -> bool:
        return self.remaining_seconds > 0


    @property
    def scenario(self) -> Scenario | None:
        return self._scenario if self.active else None
