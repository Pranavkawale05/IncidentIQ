"""Read only from the Phase 1 Compose telemetry sources."""

from datetime import datetime, timezone
from math import isfinite
from typing import Literal

import httpx
from pydantic import BaseModel

Service = Literal["gateway", "orders", "inventory"]
SERVICES: tuple[Service, ...] = ("gateway", "orders", "inventory")
REQUEST_RATE = 'sum by (service) (rate(lab_http_requests_total[30s]))'
ERROR_RATE = (
    'sum by (service) (rate(lab_http_requests_total{status="5xx"}[30s]))'
    f' / ({REQUEST_RATE} > 0)'
)
P95 = (
    'histogram_quantile(0.95, sum by (service, le) '
    '(rate(lab_http_request_duration_seconds_bucket[30s]))) * 1000'
)
QUERIES = {"requests_per_second": REQUEST_RATE, "error_ratio": ERROR_RATE, "p95_ms": P95}


class Sample(BaseModel):
    timestamp: datetime
    value: float | None


class ServiceMetrics(BaseModel):
    service: Service
    scrape_up: bool | None
    requests_per_second: list[Sample]
    error_ratio: list[Sample]
    p95_ms: list[Sample]


class Metrics(BaseModel):
    source: Literal["prometheus"] = "prometheus"
    sampled_at: datetime
    window_seconds: int = 30
    step_seconds: int = 5
    services: list[ServiceMetrics]


class RequestLog(BaseModel):
    timestamp: datetime
    level: str
    service: Service
    event: str
    path: str
    status_code: int
    duration_ms: float
    trace_id: str
    span_id: str


class TraceSummary(BaseModel):
    trace_id: str
    started_at: datetime
    services: list[str]
    span_count: int


async def read_json(client: httpx.AsyncClient, url: str, **params):
    response = await client.get(url, params=params)
    response.raise_for_status()
    return response.json()


async def prometheus_query(client: httpx.AsyncClient, endpoint: str, query: str, **parameters):
    payload = await read_json(client, f"http://prometheus:9090/api/v1/{endpoint}", query=query, **parameters)
    if payload["status"] != "success":
        raise ValueError("Prometheus query failed")
    return {row["metric"]["service"]: row for row in payload["data"]["result"]}


def samples(row: dict) -> list[Sample]:
    points = []
    for timestamp, raw_value in row.get("values", []):
        value = float(raw_value)
        points.append(Sample(
            timestamp=datetime.fromtimestamp(timestamp, timezone.utc),
            value=value if isfinite(value) else None,
        ))
    return points
