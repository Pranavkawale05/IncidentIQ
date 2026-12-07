import asyncio
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from time import time

import httpx
from fastapi import FastAPI, HTTPException, Query, Request

from backend.app.ai_api import Manager, router as ai_router
from backend.app.ai_provider import Provider
from backend.app.ai_retrieval import Knowledge
from backend.app.detection import DetectionConfig
from backend.app.detection_api import router as detection_router
from backend.app.incidents import Store
from backend.app.worker import Worker
from backend.app.rca_api import router as rca_router
from backend.app.system_api import router as system_router
from backend.app.rca_rank import RankingConfig
from backend.app.rca_worker import RCAWorker
from backend.app.request_limits import RequestBodyLimit
from backend.app.telemetry import (
    QUERIES, SERVICES, Metrics, RequestLog, Service, ServiceMetrics, TraceSummary,
    prometheus_query, read_json, samples,
)

SOURCE_ERRORS = (httpx.HTTPError, ValueError, KeyError, TypeError)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=httpx.Timeout(3, connect=1), trust_env=False) as client:
        app.state.client = client
        state = os.getenv("INCIDENTIQ_STATE_DIR")
        app.state.detection = None
        app.state.rca = None
        app.state.investigator = None
        if not state:
            yield
            return
        config = DetectionConfig.model_validate_json(os.getenv("INCIDENTIQ_DETECTION_CONFIG") or "{}")
        store = Store(Path(state) / "detection.sqlite3")
        worker = Worker(store, config, Path(os.getenv("INCIDENTIQ_ARTIFACTS", ".incidentiq/artifacts")))
        await asyncio.to_thread(worker.load_model)
        app.state.detection = worker
        rca = RCAWorker(store, RankingConfig.model_validate_json(os.getenv("INCIDENTIQ_RCA_CONFIG") or "{}"))
        app.state.rca = rca
        assets = Path(os.getenv("INCIDENTIQ_AI_ASSETS", ".incidentiq/ai"))
        knowledge = await asyncio.to_thread(
            Knowledge, Path("runbooks/catalog.json"), assets / "models", Path(state) / "knowledge",
            int(os.getenv("INCIDENTIQ_CHUNK_WORDS", "72")), int(os.getenv("INCIDENTIQ_CHUNK_OVERLAP", "12")),
        )
        investigator = Manager(rca.archive, knowledge, Provider(), assets)
        app.state.investigator = investigator
        tasks = [asyncio.create_task(worker.run(client)), asyncio.create_task(rca.run(client))]
        try:
            yield
        finally:
            await investigator.close()
            for task in tasks:
                task.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.gather(*tasks)


app = FastAPI(title="IncidentIQ", version="0.4.0", lifespan=lifespan)
app.add_middleware(RequestBodyLimit)
app.include_router(detection_router)
app.include_router(rca_router)
app.include_router(ai_router)
app.include_router(system_router)


@app.get("/health")
@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "incidentiq"}


@app.get("/api/services")
async def services(request: Request) -> dict[str, bool | None]:
    try:
        targets = await prometheus_query(request.app.state.client, "query", 'up{job="demo"}')
        return {service: scrape_state(targets, service) for service in SERVICES}
    except SOURCE_ERRORS as exc:
        raise HTTPException(503, "Prometheus unavailable") from exc


def scrape_state(targets: dict, service: Service) -> bool | None:
    row = targets.get(service)
    return None if row is None else row["value"][1] == "1"


@app.get("/api/metrics")
async def metrics(request: Request) -> Metrics:
    now = int(time()) // 5 * 5
    client = request.app.state.client
    try:
        targets, *series = await asyncio.gather(
            prometheus_query(client, "query", 'up{job="demo"}', time=now),
            *(prometheus_query(client, "query_range", expression, start=now - 120, end=now, step=5)
              for expression in QUERIES.values()),
        )
        return Metrics(
            sampled_at=datetime.fromtimestamp(now, timezone.utc),
            services=[
                ServiceMetrics(
                    service=service, scrape_up=scrape_state(targets, service),
                    **{name: samples(rows.get(service, {})) for name, rows in zip(QUERIES, series, strict=True)},
                )
                for service in SERVICES
            ],
        )
    except SOURCE_ERRORS as exc:
        raise HTTPException(503, "Prometheus telemetry unavailable") from exc


@app.get("/api/logs")
async def logs(
    request: Request, service: Service = "gateway", limit: int = Query(20, ge=1, le=50),
) -> list[RequestLog]:
    try:
        rows = await read_json(request.app.state.client, f"http://{service}:8000/internal/logs")
        return [RequestLog.model_validate(row) for row in rows[:limit]]
    except SOURCE_ERRORS as exc:
        raise HTTPException(503, "Service logs unavailable") from exc


@app.get("/api/traces")
async def traces(
    request: Request, service: Service = "gateway", limit: int = Query(5, ge=1, le=10),
) -> list[TraceSummary]:
    try:
        payload = await read_json(
            request.app.state.client, "http://jaeger:16686/api/traces",
            service=service, limit=limit, lookback="1h",
        )
        return [
            TraceSummary(
                trace_id=row["traceID"],
                started_at=datetime.fromtimestamp(
                    min(span["startTime"] for span in row["spans"]) / 1_000_000, timezone.utc,
                ),
                services=sorted({process["serviceName"] for process in row["processes"].values()}),
                span_count=len(row["spans"]),
            )
            for row in payload["data"] or [] if row["spans"]
        ]
    except SOURCE_ERRORS as exc:
        raise HTTPException(503, "Jaeger traces unavailable") from exc
