"""SQLite persistence for aligned scores and the per-service incident lifecycle."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel

from backend.app.detection import (
    STEP_SECONDS, DetectionConfig, Method, Observation, ScoredObservation, ScoreState,
)
from backend.app.telemetry import SERVICES, Service


class Incident(BaseModel):
    id: str
    service: Service
    detected_at: datetime
    score: float
    evidence: Observation
    model: Method
    model_version: str | None
    severity: Literal["medium", "high"]
    status: Literal["active", "recovered"]
    recovered_at: datetime | None = None


def confirmed_tail(
    points: list[tuple[int, ScoreState]], required: int, state: ScoreState,
) -> bool:
    if len(points) < required:
        return False
    tail = points[-required:]
    end = tail[-1][0]
    return all(
        status == state and timestamp == end - (required - i - 1) * STEP_SECONDS
        for i, (timestamp, status) in enumerate(tail)
    )


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS observations (
                    service TEXT NOT NULL,
                    tick INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (service, tick)
                );
                CREATE INDEX IF NOT EXISTS observation_ticks ON observations(tick);
                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    service TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    recovered_at TEXT,
                    payload TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_per_service
                    ON incidents(service) WHERE status = 'active';
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def recent(db: sqlite3.Connection, service: Service, limit: int, before: int | None = None) -> list[ScoredObservation]:
        sql = "SELECT payload FROM observations WHERE service = ?"
        params = (service, limit)
        if before is not None:
            sql += " AND tick < ?"
            params = (service, before, limit)
        return [
            ScoredObservation.model_validate_json(row[0])
            for row in reversed(db.execute(sql + " ORDER BY tick DESC LIMIT ?", params).fetchall())
        ]

    def history(self, service: Service, limit: int, before: int | None = None) -> list[ScoredObservation]:
        with self.connect() as db:
            return self.recent(db, service, limit, before)

    def latest(self) -> list[ScoredObservation]:
        with self.connect() as db:
            db.execute("BEGIN")
            return [point for service in SERVICES for point in self.recent(db, service, 1)]

    def list_incidents(self, status: str | None, limit: int) -> list[Incident]:
        sql = "SELECT payload FROM incidents"
        params = (limit,)
        if status:
            sql += " WHERE status = ?"
            params = (status, limit)
        with self.connect() as db:
            return [
                Incident.model_validate_json(row[0])
                for row in db.execute(sql + " ORDER BY detected_at DESC, id DESC LIMIT ?", params)
            ]

    def incident(self, identifier: str) -> Incident | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM incidents WHERE id = ?", (identifier,)).fetchone()
            return Incident.model_validate_json(row[0]) if row else None

    def record(self, observations: list[ScoredObservation], config: DetectionConfig) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in observations:
                evidence = item.evidence
                tick = int(evidence.timestamp.timestamp())
                result = db.execute(
                    "INSERT OR IGNORE INTO observations VALUES (?, ?, ?)",
                    (evidence.service, tick, item.model_dump_json()),
                )
                if result.rowcount:
                    self.update_incident(db, item, config)
            cutoff = int(datetime.now(timezone.utc).timestamp()) - config.retention_hours * 3600
            db.execute("DELETE FROM observations WHERE tick < ?", (cutoff,))
            db.execute("DELETE FROM incidents WHERE recovered_at < ?",
                       (datetime.fromtimestamp(cutoff, timezone.utc).isoformat(),))

    def update_incident(self, db: sqlite3.Connection, item: ScoredObservation, config: DetectionConfig) -> None:
        service = item.evidence.service
        row = db.execute(
            "SELECT payload FROM incidents WHERE service = ? AND status = 'active'", (service,),
        ).fetchone()
        required = config.recovery_samples if row else config.confirm_samples
        desired = "normal" if row else "anomalous"
        model_score = next(score for score in item.scores if score.method == config.primary)
        tick = int(item.evidence.timestamp.timestamp())
        if model_score.state != desired:
            return
        points = []
        for record in self.recent(db, service, required, before=tick + 1):
            score = next(score for score in record.scores if score.method == config.primary)
            state = score.state if score.model_version == model_score.model_version else "model_unavailable"
            points.append((int(record.evidence.timestamp.timestamp()), state))
        if not confirmed_tail(points, required, desired):
            return
        now = datetime.now(timezone.utc)
        if row:
            incident = Incident.model_validate_json(row[0])
            incident.status = "recovered"
            incident.recovered_at = now
            db.execute("UPDATE incidents SET status = ?, recovered_at = ?, payload = ? WHERE id = ?",
                       (incident.status, now.isoformat(), incident.model_dump_json(), incident.id))
            return
        assert model_score.score is not None and item.evidence.values is not None
        _, errors, latency = item.evidence.values
        incident = Incident(
            id=str(uuid4()), service=service, detected_at=now, score=model_score.score,
            evidence=item.evidence, model=config.primary, model_version=model_score.model_version,
            severity="high" if errors >= 0.5 or latency >= 500 else "medium", status="active",
        )
        db.execute("INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?)",
                   (incident.id, service, incident.status, now.isoformat(), None, incident.model_dump_json()))
