import asyncio
import os
from contextlib import asynccontextmanager
from typing import Literal

import httpx
import psycopg
from fastapi import FastAPI, HTTPException, Request
from opentelemetry.trace import SpanKind, get_current_span

from lab.faults import ALLOWED, FaultRequest, FaultState
from lab.telemetry import TIMEOUT, instrument, traced_get, tracer_provider

Role = Literal["gateway", "orders", "inventory"]
REQUEST_PATHS = {"gateway": "/checkout", "orders": "/orders", "inventory": "/stock"}


def create_app(role: Role, demo_mode: bool = False) -> FastAPI:
    provider = tracer_provider(role)
    tracer = provider.get_tracer(__name__)
    fault = FaultState()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
                app.state.client = client
                yield
        finally:
            provider.shutdown()

    app = FastAPI(title=f"IncidentIQ demo {role}", lifespan=lifespan)
    instrument(app, role, provider, REQUEST_PATHS[role])

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": role}

    @app.get("/internal/demo-status")
    async def demo_status() -> dict[str, int | bool]:
        remaining = fault.remaining_seconds if demo_mode else 0
        return {"demo_enabled": demo_mode, "active": remaining > 0, "remaining_seconds": remaining}

    if role == "inventory":
        @app.get("/stock")
        async def stock() -> dict[str, int | str]:
            scenario = fault.scenario
            if scenario == "inventory_error":
                get_current_span().set_attribute("incidentiq.failure.scope", "local")
                raise HTTPException(503, "Inventory unavailable")
            if scenario == "inventory_latency":
                await asyncio.sleep(0.35)
            try:
                with tracer.start_as_current_span("SELECT demo_inventory", kind=SpanKind.CLIENT) as span:
                    span.set_attribute("db.system.name", "postgresql")
                    span.set_attribute("server.address", os.environ["PGHOST"])
                    connection = await psycopg.AsyncConnection.connect(
                        host=os.environ["PGHOST"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], connect_timeout=2,
                        options="-c statement_timeout=1000",
                    )
                    async with connection:
                        if scenario == "database_query_error":
                            # PostgreSQL executes a read-only expression and returns its ordinary SQL error.
                            await connection.execute("SELECT 1 / %s", (0,))
                        cursor = await connection.execute(
                            "SELECT quantity FROM demo_inventory WHERE sku = %s", ("demo-widget",)
                        )
                        row = await cursor.fetchone()
            except psycopg.Error as exc:
                get_current_span().set_attribute("incidentiq.failure.scope", "dependency")
                raise HTTPException(503, "Inventory storage unavailable") from exc
            if row is None:
                raise HTTPException(404, "Demo SKU missing")
            return {"sku": "demo-widget", "quantity": row[0]}

    else:
        downstream = "orders" if role == "gateway" else "inventory"

        @app.get(REQUEST_PATHS[role])
        async def fetch_downstream(request: Request) -> dict[str, int | str]:
            if fault.scenario == f"{role}_error":
                get_current_span().set_attribute("incidentiq.failure.scope", "local")
                raise HTTPException(503, f"{role.capitalize()} unavailable")
            try:
                response = await traced_get(request.app.state.client, tracer, downstream, REQUEST_PATHS[downstream])
                response.raise_for_status()
            except httpx.HTTPError as exc:
                get_current_span().set_attribute("incidentiq.failure.scope", "dependency")
                raise HTTPException(503, f"{downstream.capitalize()} unavailable") from exc
            return {"sku": response.json()["sku"], "quantity": response.json()["quantity"]}

    if demo_mode:
        def require_local_control(request: Request) -> None:
            if request.headers.get("origin") or request.headers.get("x-incidentiq-demo") != "1":
                raise HTTPException(403, "Use the local lab CLI control header")

        @app.post("/lab/fault")
        async def activate(payload: FaultRequest, request: Request) -> dict[str, int | bool]:
            require_local_control(request)
            if payload.scenario not in ALLOWED[role]:
                raise HTTPException(422, "Scenario does not belong to this demo service")
            fault.activate(payload.duration_seconds, payload.scenario)
            return {"active": fault.active, "remaining_seconds": fault.remaining_seconds}

        @app.post("/lab/reset")
        async def reset(request: Request) -> dict[str, bool]:
            require_local_control(request)
            fault.reset()
            return {"active": fault.active}

    return app


def from_environment() -> FastAPI:
    role = os.environ["LAB_ROLE"]
    if role not in ("gateway", "orders", "inventory"):
        raise ValueError("Unknown LAB_ROLE")
    return create_app(role, demo_mode=os.getenv("DEMO_MODE") == "true")
