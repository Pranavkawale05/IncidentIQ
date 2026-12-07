"""Read-only Phase 2 endpoints."""

import sqlite3
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from backend.app.detection import ScoredObservation
from backend.app.evaluation_schema import EvaluationReport
from backend.app.incidents import Incident
from backend.app.telemetry import Service
from backend.app.worker import Readiness, Worker

router = APIRouter(prefix="/api", tags=["detection"])


class CurrentScores(BaseModel):
    sampled_at: datetime | None
    stale: bool
    services: list[ScoredObservation]


def detection_worker(request: Request) -> Worker:
    worker = getattr(request.app.state, "detection", None)
    if worker is None:
        raise HTTPException(503, "Detection storage is not configured")
    return worker


def read_store(method, *args):
    try:
        return method(*args)
    except sqlite3.Error as exc:
        raise HTTPException(503, "Detection storage unavailable") from exc


@router.get("/anomalies/current")
def current(request: Request) -> CurrentScores:
    """Latest observed scores and their freshness. Warmup and missing data have explicit states."""
    worker = detection_worker(request)
    points = read_store(worker.store.latest)
    stamp = max((record.evidence.timestamp for record in points), default=None)
    stale = stamp is None or (datetime.now(timezone.utc) - stamp).total_seconds() > 15
    return CurrentScores(sampled_at=stamp, stale=stale, services=points)


@router.get("/anomalies/history")
def history(request: Request, service: Service, limit: int = Query(120, ge=1, le=720)) -> list[ScoredObservation]:
    """Return a bounded chronological series for one service."""
    worker = detection_worker(request)
    return read_store(worker.store.history, service, limit)


@router.get("/incidents")
def incidents(
    request: Request, status: Literal["active", "recovered"] | None = None, limit: int = Query(100, ge=1, le=500),
) -> list[Incident]:
    """Return recent incidents, optionally filtered by lifecycle status."""
    return read_store(detection_worker(request).store.list_incidents, status, limit)


@router.get("/incidents/{identifier}")
def incident(request: Request, identifier: UUID) -> Incident:
    """Retrieve detection evidence and lifecycle times for one incident."""
    result = read_store(detection_worker(request).store.incident, str(identifier))
    if result is None:
        raise HTTPException(404, "Incident not found")
    return result


@router.get("/models")
def models(request: Request) -> Readiness:
    """Return artifact metadata, the live incident policy and collection status."""
    return detection_worker(request).readiness()


@router.get("/evaluations")
def evaluations(request: Request) -> EvaluationReport:
    """Return the last published held-out experiment for the loaded model."""
    worker = detection_worker(request)
    try:
        payload = EvaluationReport.model_validate_json((worker.artifacts / "evaluation.json").read_text())
    except FileNotFoundError as exc:
        raise HTTPException(404, "Evaluation results have not been generated") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Evaluation results unavailable") from exc
    if worker.forest is None or worker.forest.metadata.version != payload.model_version:
        raise HTTPException(409, "Evaluation results describe a different model version")
    return payload
