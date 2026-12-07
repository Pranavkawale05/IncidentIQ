"""A single reversible fault scoped to the inventory demo process."""

from collections.abc import Callable
from math import ceil
from time import monotonic

from pydantic import BaseModel, Field
from typing import Literal


class FaultRequest(BaseModel):
    scenario: Literal["inventory_error"]
    duration_seconds: int = Field(strict=True, ge=1, le=120)


class FaultState:
    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._expires_at = 0.0

    def activate(self, duration_seconds: int) -> None:
        self._expires_at = self._clock() + duration_seconds

    def reset(self) -> None:
        self._expires_at = 0.0

    @property
    def remaining_seconds(self) -> int:
        return max(0, ceil(self._expires_at - self._clock()))

    @property
    def active(self) -> bool:
        return self.remaining_seconds > 0
