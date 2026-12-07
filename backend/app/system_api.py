"""Read-only environment and capability metadata for the local dashboard."""

import asyncio

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.app.telemetry import SERVICES, Service, read_json

router = APIRouter(prefix="/api", tags=["system"])


class DemoStatus(BaseModel):
    demo_enabled: bool
    active: bool
    remaining_seconds: int = Field(ge=0, le=120)


class KnowledgeStatus(BaseModel):
    ready: bool
    embedding: str | None
    version: str
    fallback: str | None
    topics: list[str]
    documents: int


class Retention(BaseModel):
    observations_hours: int | None
    archive_limit: int = 100
    reports_limit: int = 98


class SystemStatus(BaseModel):
    environment: str = "local"
    demo_enabled: bool | None
    knowledge: KnowledgeStatus | None
    retention: Retention
    lab: dict[Service, DemoStatus | None]


@router.get("/system")
async def system(request: Request) -> SystemStatus:
    async def status(service: Service) -> DemoStatus | None:
        try:
            response = await asyncio.wait_for(
                read_json(request.app.state.client, f"http://{service}:8000/internal/demo-status"), timeout=1.5)
            return DemoStatus.model_validate(response)
        except (httpx.HTTPError, ValueError, TimeoutError):
            return None

    lab = dict(zip(SERVICES, await asyncio.gather(*(status(service) for service in SERVICES)), strict=True))
    enabled = [item.demo_enabled for item in lab.values() if item is not None]
    worker = getattr(request.app.state, "detection", None)
    manager = getattr(request.app.state, "investigator", None)
    knowledge = manager.knowledge if manager else None
    return SystemStatus(
        demo_enabled=True if any(enabled) else False if len(enabled) == len(SERVICES) else None,
        lab=lab,
        retention=Retention(observations_hours=worker.config.retention_hours if worker else None),
        knowledge=KnowledgeStatus(
            ready=knowledge.encoder is not None, embedding=knowledge.encoder.identity if knowledge.encoder else None,
            version=knowledge.version, fallback=knowledge.fallback,
            topics=sorted({tag for doc, _, _ in knowledge.entries for tag in doc.tags}),
            documents=len({doc.id for doc, _, _ in knowledge.entries}),
        ) if knowledge else None,
    )
