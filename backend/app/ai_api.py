"""Versioned report jobs stored in the existing SQLite database."""

import asyncio
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.app.ai_provider import Provider, ProviderStatus
from backend.app.ai_report import Citation, Fact, Report
from backend.app.ai_retrieval import Knowledge, Search, SearchResult
from backend.app.ai_tools import HistoryItem, reviewed_ids
from backend.app.ai_workflow import VERSION, Workflow
from backend.app.rca_rank import Investigation
from backend.app.rca_worker import Archive
from backend.app.request_limits import LOCAL_ORIGINS

router = APIRouter(prefix="/api/ai", tags=["investigator"])
log = logging.getLogger(__name__)


class GenerateRequest(BaseModel):
    regenerate: bool = False
    model_config = {"extra": "forbid"}


class RunInfo(BaseModel):
    id: UUID
    incident_id: UUID
    version: int
    workflow: str = VERSION
    created_at: datetime
    state: Literal["queued", "running", "completed", "failed"]
    steps: list[str] = Field(default_factory=list)
    elapsed_ms: float | None = None
    error: str | None = None


class Run(RunInfo):
    report: Report | None = None


class ReportPreview(BaseModel):
    execution_mode: str
    probable_cause: str | None
    summary: list[Fact]


class RunPreview(RunInfo):
    report: ReportPreview | None = None


PREVIEW_PAYLOAD = """
    json_set(payload, '$.report',
        CASE WHEN json_type(payload, '$.report') = 'object' THEN json_object(
            'execution_mode', json_extract(payload, '$.report.execution_mode'),
            'probable_cause', json_extract(payload, '$.report.probable_cause'),
            'summary', json_extract(payload, '$.report.summary')
        ) ELSE NULL END
    )
"""


class ResultStatus(BaseModel):
    available: bool
    results: dict | None = None


class Manager:
    def __init__(self, archive: Archive, knowledge: Knowledge, provider: Provider, assets: Path):
        self.archive = archive
        self.knowledge = knowledge
        self.provider = provider
        self.assets = assets
        self.workflow = Workflow(knowledge, provider)
        self.tasks: set[asyncio.Task] = set()
        with archive.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS ai_runs (
                    id TEXT PRIMARY KEY, incident TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL, snapshot TEXT NOT NULL,
                    UNIQUE(incident,version)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS ai_one_job ON ai_runs(incident)
                WHERE state IN ('queued','running');
            """)
            for (payload,) in db.execute("SELECT payload FROM ai_runs WHERE state IN ('queued','running')").fetchall():
                run = Run.model_validate_json(payload)
                run.state, run.error = "failed", "Backend restarted before completion"
                db.execute("UPDATE ai_runs SET state=?, payload=? WHERE id=?",
                           (run.state, run.model_dump_json(), str(run.id)))

    def reserve(self, incident: Investigation, regenerate: bool) -> tuple[Run, bool]:
        with self.archive.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM ai_runs WHERE incident=? ORDER BY version DESC LIMIT 1",
                             (incident.id,)).fetchone()
            previous = Run.model_validate_json(row[0]) if row else None
            if previous and (not regenerate or previous.state in ("queued", "running")):
                return previous, False
            count = db.execute("SELECT count(*) FROM ai_runs WHERE state IN ('queued','running')").fetchone()[0]
            if count >= 2:
                raise HTTPException(429, "Investigator is busy")
            run = Run(id=uuid4(), incident_id=incident.id, version=previous.version + 1 if previous else 1,
                      state="queued", created_at=datetime.now(timezone.utc))
            db.execute("INSERT INTO ai_runs VALUES (?,?,?,?,?,?,?)",
                       (str(run.id), incident.id, run.version, run.state, run.created_at.isoformat(),
                        run.model_dump_json(), incident.model_dump_json()))
            db.execute("""
                DELETE FROM ai_runs WHERE state NOT IN ('queued','running') AND id NOT IN (
                    SELECT id FROM ai_runs WHERE state NOT IN ('queued','running') ORDER BY created_at DESC LIMIT 98
                )
            """)
            return run, True

    def update(self, run: Run) -> None:
        with self.archive.store.connect() as db:
            db.execute("UPDATE ai_runs SET state=?, payload=? WHERE id=?", (run.state, run.model_dump_json(), str(run.id)))

    def get(self, key: UUID) -> Run | None:
        with self.archive.store.connect() as db:
            row = db.execute("SELECT payload FROM ai_runs WHERE id=?", (str(key),)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def history(self, key: UUID | None, limit: int, preview: bool = False) -> list[Run | RunPreview]:
        projection = PREVIEW_PAYLOAD if preview else "payload"
        schema = RunPreview if preview else Run
        with self.archive.store.connect() as db:
            if key:
                rows = db.execute(f"SELECT {projection} FROM ai_runs WHERE incident=? ORDER BY version DESC LIMIT ?",
                                  (str(key), limit)).fetchall()
            else:
                rows = db.execute(f"SELECT {projection} FROM ai_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [schema.model_validate_json(row[0]) for row in rows]

    def reviewed(self, current: Investigation) -> list[HistoryItem]:
        ids = reviewed_ids(self.assets / "history.json")
        result = []
        for key in ids:
            if str(key) == current.id:
                continue
            prior = self.archive.get(str(key))
            if not prior or not prior.recovered_at or prior.recovered_at >= current.created_at:
                continue
            hybrid = next((item for item in prior.rankings if item.method == "hybrid" and item.status == "ranked"
                           and item.candidates), None)
            result.append(HistoryItem(id=prior.id, recovered_at=prior.recovered_at,
                                      impacted_services=prior.impacted_services,
                                      probable_cause=hybrid.candidates[0].service if hybrid else None))
        return result

    async def execute(self, run: Run, snapshot: Investigation) -> None:
        async def progress(step: str) -> None:
            run.steps.append(step)
            await asyncio.to_thread(self.update, run)

        run.state = "running"
        try:
            await asyncio.to_thread(self.update, run)
            try:
                history = await asyncio.wait_for(asyncio.to_thread(self.reviewed, snapshot), timeout=5)
            except (ValueError, OSError, TimeoutError, sqlite3.Error):
                history = []
            report, _, elapsed = await self.workflow.run(snapshot, history, progress)
            run.state, run.report, run.elapsed_ms = "completed", report, round(elapsed, 3)
        except asyncio.CancelledError:
            run.state, run.error = "failed", "Backend stopped during investigation"
            raise
        except Exception as exc:
            run.state, run.error = "failed", f"Investigation stopped ({type(exc).__name__})"
            log.warning("Investigation stopped (%s)", type(exc).__name__)
        finally:
            await asyncio.to_thread(self.update, run)

    async def start(self, snapshot: Investigation, regenerate: bool) -> Run:
        run, new = await asyncio.to_thread(self.reserve, snapshot, regenerate)
        if new:
            task = asyncio.create_task(self.execute(run, snapshot))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        return run

    async def close(self) -> None:
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def manager(request: Request) -> Manager:
    instance = getattr(request.app.state, "investigator", None)
    if instance is None:
        raise HTTPException(503, "Investigator unavailable")
    return instance


@router.post("/incidents/{identifier}/reports", status_code=202)
async def generate(request: Request, identifier: UUID, body: GenerateRequest) -> Run:
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (
        origin is not None and origin not in LOCAL_ORIGINS
    ):
        raise HTTPException(403, "Cross-site report generation is disabled")
    service = manager(request)
    archive = await asyncio.to_thread(service.archive.get, str(identifier))
    if not archive:
        raise HTTPException(404, "Archived investigation not found")
    return await service.start(archive, body.regenerate)


@router.get("/reports")
def history(
    request: Request, incident_id: UUID | None = None, limit: int = Query(12, ge=1, le=25), preview: bool = False,
) -> list[Run | RunPreview]:
    return manager(request).history(incident_id, limit, preview)


@router.get("/reports/{identifier}")
def report(request: Request, identifier: UUID) -> Run:
    result = manager(request).get(identifier)
    if result is None:
        raise HTTPException(404, "Investigation report not found")
    return result


@router.post("/knowledge/search")
def search(request: Request, query: Search) -> SearchResult:
    return manager(request).knowledge.search(query)


@router.get("/provider")
def provider(request: Request) -> ProviderStatus:
    return manager(request).provider.status()


@router.get("/evaluation")
def evaluation(request: Request) -> ResultStatus:
    path = manager(request).assets / "evaluation.json"
    if not path.is_file():
        return ResultStatus(available=False)
    return ResultStatus(available=True, results=json.loads(path.read_text()))


@router.get("/reports/{identifier}/citations")
def citations(request: Request, identifier: UUID) -> list[Citation]:
    run = report(request, identifier)
    if run.report is None:
        raise HTTPException(409, "Investigation report is not complete")
    return run.report.citations
