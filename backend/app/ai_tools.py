"""Typed read-only access to one normalized incident snapshot and reviewed history."""

from datetime import datetime
from pathlib import Path
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter

from backend.app.ai_retrieval import ServiceName
from backend.app.rca_rank import Investigation

SECRET = re.compile(
    r"(?i)(?:\b(?:authorization|api[_ -]?key|token|password|secret)\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"
    r"|\b(?:bearer\s+|sk-[a-z0-9_-]{5,}|gsk_[a-z0-9_-]{5,})\S*"
    r"|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|\b\d{1,3}(?:\.\d{1,3}){3}\b"
    r"|\b[a-z][a-z0-9+.-]*://[^\s/]+:[^\s/]+@[^\s/]+)"
)


def redact(value: str, limit: int = 350) -> str:
    return SECRET.sub("[redacted]", value)[:limit]


class EvidenceQuery(BaseModel):
    incident_id: UUID
    service: ServiceName | None = None
    limit: int = Field(16, ge=1, le=30)
    model_config = {"extra": "forbid"}


class HistoryItem(BaseModel):
    id: UUID
    recovered_at: datetime
    impacted_services: list[ServiceName]
    probable_cause: ServiceName | None


ToolName = Literal["incident", "metrics", "logs", "traces", "dependencies", "rankings", "history", "runbooks"]


class ToolEvent(BaseModel):
    tool: ToolName
    status: Literal["ok", "empty", "error"]
    items: int


def reviewed_ids(path: Path) -> tuple[UUID, ...]:
    if not path.is_file():
        return ()
    ids = TypeAdapter(list[UUID]).validate_json(path.read_text())
    if len(ids) > 25 or len(ids) != len(set(ids)):
        raise ValueError("Reviewed history must contain at most 25 unique incident IDs")
    return tuple(ids)


class ReadTools:
    def __init__(self, snapshot: Investigation, history: list[HistoryItem]):
        self.snapshot = snapshot
        self.history = history

    def read(self, name: ToolName, query: EvidenceQuery) -> list:
        if query.incident_id != UUID(self.snapshot.id):
            raise PermissionError("Evidence request must match the selected incident")

        def matches(value: str) -> bool:
            return query.service is None or query.service == value

        archive = self.snapshot
        if name == "incident":
            return [item for item in archive.incidents if matches(item.service)][:query.limit]
        if name == "metrics":
            return [item for item in archive.metrics if matches(item.service)][-query.limit:]
        if name == "logs":
            return [item for item in archive.logs if matches(item.service)][:query.limit]
        if name == "traces":
            return [item for item in archive.traces if any(matches(span.database or span.service)
                                                           for span in item.spans)][:query.limit]
        if name == "dependencies":
            from backend.app.rca_graph import trace_calls

            edges = {tuple((call.source, call.target)) for trace in archive.traces for call in trace_calls(trace)[0]
                     if matches(call.source) or matches(call.target)}
            return sorted(edges)[:query.limit]
        if name == "rankings":
            if query.service is None:
                return archive.rankings[:query.limit]
            return [ranking.model_copy(update={
                "candidates": [item for item in ranking.candidates if matches(item.service)],
            }) for ranking in archive.rankings[:query.limit]]
        if name == "history":
            return [item for item in self.history if item.id != query.incident_id
                    and set(item.impacted_services).intersection(archive.impacted_services)
                    and (query.service is None or query.service in item.impacted_services)][:query.limit]
        raise PermissionError("Tool is outside the archive read allowlist")
