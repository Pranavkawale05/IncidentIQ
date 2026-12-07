import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from time import time

import httpx
from fastapi import FastAPI, HTTPException, Query, Request

from backend.app.telemetry import (
    QUERIES, SERVICES, Metrics, RequestLog, Service, ServiceMetrics, TraceSummary,
    prometheus_query, read_json, samples,
)

SOURCE_ERRORS = (httpx.HTTPError, ValueError, KeyError, TypeError)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=httpx.Timeout(3, connect=1), trust_env=False) as client:
        app.state.client = client
        yield


app = FastAPI(title="IncidentIQ", version="0.1.0", lifespan=lifespan)


@app.get("/health")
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
