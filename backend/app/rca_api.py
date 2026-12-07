"""Read-only observed graph and persisted investigations."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from backend.app.rca_graph import Edge, Graph, Trace
from backend.app.rca_rank import Investigation, Ranking
from backend.app.rca_worker import RCAWorker

router = APIRouter(prefix="/api/rca", tags=["root cause analysis"])


def worker(request: Request) -> RCAWorker:
    result = getattr(request.app.state, "rca", None)
    if result is None:
        raise HTTPException(503, "Root cause analysis storage is unavailable")
    return result


@router.get("/graph")
def graph(request: Request) -> Graph:
    return worker(request).graph


@router.get("/graph/edges/{source}/{target}")
def edge(request: Request, source: str, target: str) -> dict[str, Edge | list[Trace]]:
    current = worker(request)
    for item in current.graph.edges:
        if (item.source, item.target) == (source, target):
            return {"edge": item, "traces": [current.traces[key] for key in item.trace_ids if key in current.traces]}
    raise HTTPException(404, "Dependency edge not found")

class CorrelatedIncident(BaseModel):
    id: str
    investigated_at: datetime
    status: Literal["ranked", "insufficient_evidence"]
    recovery_status: Literal["active", "recovered"]
    impacted_services: list[str]
    incident_ids: list[str]
    leading_candidate: str | None


@router.get("/incidents")
def investigations(
    request: Request, status: Literal["active", "recovered"] | None = None,
    limit: int = Query(12, ge=1, le=50),
) -> list[CorrelatedIncident]:
    return [
        CorrelatedIncident(
            id=row.id, investigated_at=row.investigated_at, status=row.status,
            recovery_status=row.recovery_status, impacted_services=row.impacted_services,
            incident_ids=[incident.id for incident in row.incidents],
            leading_candidate=row.rankings[-1].candidates[0].service if row.status == "ranked" else None,
        )
        for row in worker(request).archive.list_records(status, limit)
    ]


@router.get("/incidents/{identifier}")
def investigation(request: Request, identifier: UUID) -> Investigation:
    row = worker(request).archive.get(str(identifier))
    if row is None:
        raise HTTPException(404, "Correlated incident not found")
    return row


@router.get("/incidents/{identifier}/rankings")
def rankings(request: Request, identifier: UUID) -> list[Ranking]:
    """Each candidate includes caller-to-cause propagation paths and evidence IDs."""
    return investigation(request, identifier).rankings
