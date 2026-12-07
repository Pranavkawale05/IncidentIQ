"""Collect one Prometheus observation per service and timestamp, then score it."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from time import time
from typing import Literal

import httpx
from pydantic import BaseModel

from backend.app.detection import (
    METHODS, STEP_SECONDS, DetectionConfig, Method, Observation, Score, ScoredObservation, feature_window,
    statistical_score, valid_metric,
)
from backend.app.incidents import Store
from backend.app.model import Forest, ModelMetadata
from backend.app.telemetry import QUERIES, SERVICES, prometheus_query

log = logging.getLogger(__name__)
SCRAPE_HEALTH = 'up{job="demo"} and (time() - timestamp(up{job="demo"}) <= 10)'


class Readiness(BaseModel):
    model_status: Literal["missing", "invalid", "ready"]
    model: ModelMetadata | None
    primary: Method
    history_points: int
    step_seconds: int = STEP_SECONDS
    confirm_samples: int
    recovery_samples: int
    last_sample_at: datetime | None
    last_collection_error: str | None


def instant_value(row: dict, tick: int, maximum: float = float("inf")) -> float | None:
    point = row.get("value")
    if not isinstance(point, list) or len(point) != 2 or point[0] != tick:
        return None
    return valid_metric(point[1], maximum=maximum)


async def observe(client: httpx.AsyncClient, tick: int) -> list[Observation]:
    up, *series = await asyncio.gather(
        prometheus_query(client, "query", SCRAPE_HEALTH, time=tick),
        *(prometheus_query(client, "query", expression, time=tick) for expression in QUERIES.values()),
    )
    return [
        Observation(
            service=service, timestamp=datetime.fromtimestamp(tick, timezone.utc),
            **{
                name: instant_value(rows.get(service, {}), tick, 1 if name == "error_ratio" else float("inf"))
                if instant_value(up.get(service, {}), tick) == 1 else None
                for name, rows in zip(QUERIES, series, strict=True)
            },
        )
        for service in SERVICES
    ]


class Worker:
    def __init__(self, store: Store, config: DetectionConfig, artifacts: Path):
        self.store = store
        self.config = config
        self.artifacts = artifacts
        self.forest: Forest | None = None
        self.model_status: Literal["missing", "invalid", "ready"] = "missing"
        self.last_sample_at: datetime | None = None
        self.last_collection_error: str | None = None

    def load_model(self) -> None:
        if not (self.artifacts / "model.json").is_file():
            return
        try:
            self.forest = Forest.load(self.artifacts, self.config.history_points)
        except Exception as exc:
            self.model_status = "invalid"
            log.warning(json.dumps({"event": "model_load_failed", "error_type": type(exc).__name__}))
        else:
            self.model_status = "ready"

    def readiness(self) -> Readiness:
        return Readiness(
            model_status=self.model_status, model=self.forest.metadata if self.forest else None,
            primary=self.config.primary, history_points=self.config.history_points,
            confirm_samples=self.config.confirm_samples, recovery_samples=self.config.recovery_samples,
            last_sample_at=self.last_sample_at, last_collection_error=self.last_collection_error,
        )

    def process(self, observed: list[Observation]) -> None:
        results = []
        for point in observed:
            history = self.store.history(point.service, self.config.history_points, int(point.timestamp.timestamp()))
            state, features = feature_window(point, [record.evidence for record in history], self.config.history_points)
            scores = []
            for method in METHODS:
                if features is None:
                    scores.append(Score(method=method, state=state))
                elif method != "isolation_forest":
                    scores.append(statistical_score(method, point, features, self.config))
                elif self.forest:
                    scores.append(self.forest.score(features))
                else:
                    scores.append(Score(method=method, state="model_unavailable"))
            results.append(ScoredObservation(evidence=point, scores=scores))
        self.store.record(results, self.config)

    async def run(self, client: httpx.AsyncClient) -> None:
        seen = 0
        while True:
            tick = (int(time()) - 2) // STEP_SECONDS * STEP_SECONDS
            if tick > seen:
                timestamp = datetime.fromtimestamp(tick, timezone.utc)
                try:
                    observed = await observe(client, tick)
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    self.last_collection_error = f"Prometheus collection failed ({type(exc).__name__})"
                    observed = [Observation(service=service, timestamp=timestamp, requests_per_second=None,
                                            error_ratio=None, p95_ms=None) for service in SERVICES]
                else:
                    self.last_collection_error = None
                try:
                    await asyncio.to_thread(self.process, observed)
                except Exception as exc:
                    self.last_collection_error = f"Detection processing failed ({type(exc).__name__})"
                    log.error(json.dumps({"event": "detection_processing_failed", "error_type": type(exc).__name__}))
                else:
                    self.last_sample_at = timestamp
                    seen = tick
            await asyncio.sleep(self.config.poll_seconds)
