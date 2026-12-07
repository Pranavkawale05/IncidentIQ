"""Causal features and lightweight live statistical scores."""

from dataclasses import dataclass
from math import isfinite
from statistics import fmean, pstdev
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from backend.app.telemetry import Service

STEP_SECONDS = 5
FEATURE_VERSION = "v1"
METRICS = ("requests_per_second", "error_ratio", "p95_ms")
FEATURE_NAMES = (
    *METRICS,
    *(f"{metric}_{suffix}" for metric in METRICS for suffix in
      ("past_mean", "past_std", "delta_per_second", "past_mean_deviation")),
)
Method = Literal["threshold", "z_score", "ewma", "isolation_forest"]
METHODS: tuple[Method, ...] = ("threshold", "z_score", "ewma", "isolation_forest")
ScoreState = Literal["warmup", "insufficient_data", "model_unavailable", "normal", "anomalous"]


class DetectionConfig(BaseModel):
    history_points: int = Field(4, ge=2, le=60)
    poll_seconds: float = Field(2.0, ge=0.5, le=5)
    min_request_rate: float = Field(0.5, gt=0)
    max_error_ratio: float = Field(0.10, gt=0, le=1)
    max_p95_ms: float = Field(100, gt=0)
    z_limit: float = Field(3.0, gt=0)
    ewma_limit: float = Field(3.0, gt=0)
    ewma_alpha: float = Field(0.4, gt=0, le=1)
    request_noise_floor: float = Field(0.18, gt=0)
    error_noise_floor: float = Field(0.03, gt=0)
    latency_noise_floor: float = Field(3.0, gt=0)
    confirm_samples: int = Field(2, ge=1, le=20)
    recovery_samples: int = Field(3, ge=1, le=20)
    retention_hours: int = Field(24, ge=1, le=168)
    primary: Method = "threshold"
    model_config = {"extra": "forbid", "allow_inf_nan": False}


NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Ratio = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Observation(BaseModel):
    service: Service
    timestamp: AwareDatetime
    requests_per_second: NonNegative | None
    error_ratio: Ratio | None
    p95_ms: NonNegative | None

    @model_validator(mode="after")
    def aligned(self):
        if self.timestamp.timestamp() % STEP_SECONDS:
            raise ValueError("Observation timestamp must be on the 5-second UTC grid")
        return self

    @property
    def values(self) -> tuple[float, float, float] | None:
        rate, error, latency = self.requests_per_second, self.error_ratio, self.p95_ms
        if rate is None or error is None or latency is None:
            return None
        return rate, error, latency


class Score(BaseModel):
    method: Method
    state: ScoreState
    score: float | None = Field(None, allow_inf_nan=False)
    threshold: float | None = Field(None, allow_inf_nan=False)
    model_version: str | None = None


class ScoredObservation(BaseModel):
    evidence: Observation
    scores: list[Score]


@dataclass(frozen=True)
class Features:
    vector: tuple[float, ...]
    past: tuple[tuple[float, ...], ...]


def valid_metric(value: object, *, maximum: float = float("inf")) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) and 0 <= number <= maximum else None


def feature_window(
    current: Observation, history: list[Observation], points: int,
) -> tuple[ScoreState, Features | None]:
    if current.values is None:
        return "insufficient_data", None
    history = history[-points:]
    if len(history) < points:
        return "warmup", None
    vectors = []
    for i, previous in enumerate(history):
        lag = (points - i) * STEP_SECONDS
        if (current.timestamp - previous.timestamp).total_seconds() != lag or previous.service != current.service:
            return "warmup", None
        if previous.values is None:
            return "insufficient_data", None
        vectors.append(previous.values)
    past = tuple(zip(*vectors, strict=True))
    computed = []
    for value, series in zip(current.values, past, strict=True):
        mean = fmean(series)
        computed.extend((mean, pstdev(series), (value - series[-1]) / STEP_SECONDS, value - mean))
    return "normal", Features((*current.values, *computed), past)


def score_value(method: Method, value: float, threshold: float, version: str = FEATURE_VERSION) -> Score:
    return Score(method=method, score=value, threshold=threshold, model_version=version,
                 state="anomalous" if value >= threshold else "normal")


def statistical_score(
    method: Method, current: Observation, features: Features, config: DetectionConfig,
) -> Score:
    values = current.values
    assert values is not None
    rate, error, latency = values
    if method == "threshold":
        # Healthy zero traffic cannot be scored when its error ratio or latency is undefined.
        score = max(config.min_request_rate / max(rate, 1e-9),
                    error / config.max_error_ratio, latency / config.max_p95_ms)
        return score_value(method, score, 1)
    deviations = []
    floors = (config.request_noise_floor, config.error_noise_floor, config.latency_noise_floor)
    for i, (value, series, floor) in enumerate(zip(values, features.past, floors, strict=True)):
        if method == "ewma":
            reference = series[0]
            for previous in series[1:]:
                reference += config.ewma_alpha * (previous - reference)
        else:
            reference = fmean(series)
        delta = value - reference
        # Higher errors and latency are adverse. A traffic shift in either direction can be unusual.
        adverse = abs(delta) if i == 0 else max(0, delta)
        deviations.append(adverse / max(floor, pstdev(series)))
    return score_value(method, max(deviations), config.ewma_limit if method == "ewma" else config.z_limit)
