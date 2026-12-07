"""Bounded request telemetry shared by the three demo services."""

import json
import os
from collections import deque
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest

TIMEOUT = httpx.Timeout(2.0, connect=0.5)


def tracer_provider(service: str) -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if endpoint:
        provider.add_span_processor(BatchSpanProcessor(
            OTLPSpanExporter(endpoint=endpoint, timeout=2),
            max_queue_size=512,
        ))
    return provider


def instrument(
    app: FastAPI, service: str, provider: TracerProvider, request_path: str
) -> None:
    tracer = provider.get_tracer(__name__)
    recent: deque[dict[str, Any]] = deque(maxlen=200)
    registry = CollectorRegistry()
    requests = Counter("lab_http_requests_total", "Completed demo requests", ["status"], registry=registry)
    duration = Histogram(
        "lab_http_request_duration_seconds", "Demo request duration",
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 3),
        registry=registry,
    )
    # Initialize the status classes so healthy traffic yields a measured zero error rate.
    for status in ("2xx", "3xx", "4xx", "5xx"):
        requests.labels(status)

    @app.middleware("http")
    async def record(request: Request, call_next):
        if request.method != "GET" or request.url.path != request_path:
            return await call_next(request)
        started = perf_counter()
        status_code = 500
        parent = propagate.extract(request.headers)
        with tracer.start_as_current_span(f"GET {request_path}", context=parent, kind=SpanKind.SERVER) as span:
            try:
                response = await call_next(request)
                status_code = response.status_code
                return response
            except Exception:
                span.set_attribute("incidentiq.failure.scope", "local")
                raise
            finally:
                elapsed = perf_counter() - started
                span.set_attribute("http.request.method", "GET")
                span.set_attribute("http.route", request_path)
                span.set_attribute("http.response.status_code", status_code)
                if status_code >= 500:
                    span.set_status(StatusCode.ERROR)
                requests.labels(f"{status_code // 100}xx").inc()
                duration.observe(elapsed)
                context = span.get_span_context()
                entry = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "ERROR" if status_code >= 500 else "INFO",
                    "service": service, "event": "request_completed", "path": request_path,
                    "status_code": status_code, "duration_ms": round(elapsed * 1000, 3),
                    "trace_id": f"{context.trace_id:032x}", "span_id": f"{context.span_id:016x}",
                }
                recent.append(entry)
                print(json.dumps(entry), flush=True)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/internal/logs", include_in_schema=False)
    async def logs() -> list[dict[str, Any]]:
        return list(reversed(recent))[:50]


async def traced_get(
    client: httpx.AsyncClient, tracer: trace.Tracer, service: str, path: str
) -> httpx.Response:
    with tracer.start_as_current_span(f"GET {service}{path}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("server.address", service)
        span.set_attribute("http.request.method", "GET")
        headers: dict[str, str] = {}
        propagate.inject(headers)
        response = await client.get(f"http://{service}:8000{path}", headers=headers)
        span.set_attribute("http.response.status_code", response.status_code)
        if response.is_error:
            span.set_status(StatusCode.ERROR)
        return response
