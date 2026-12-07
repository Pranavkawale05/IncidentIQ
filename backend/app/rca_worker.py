"""Poll local Jaeger and logs, correlate real incidents, and archive their evidence."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import networkx as nx

from backend.app.incidents import Incident, Store
from backend.app.rca_graph import (
    Trace, abnormal_nodes, graph_summary, normalize_trace, observed_graph, trace_calls,
)
from backend.app.rca_rank import Investigation, MetricEvidence, RankingConfig, rank
from backend.app.telemetry import SERVICES, RequestLog, read_json

log = logging.getLogger(__name__)


def group_incidents(
    incidents: list[Incident], traces: list[Trace], config: RankingConfig,
) -> list[list[Incident]]:
    connected = nx.Graph()
    connected.add_nodes_from(item.id for item in incidents)
    for trace in traces:
        calls, _ = trace_calls(trace, config.slow_ms)
        abnormal = observed_graph([call for call in calls if call.propagated_error or call.slow_chain])
        joined = [
            item for item in incidents
            if abs((trace.started_at - item.evidence.timestamp).total_seconds()) <= config.group_seconds
            and item.service in abnormal_nodes(trace, config.slow_ms)
        ]
        for i, first in enumerate(joined):
            for second in joined[i + 1:]:
                if (first.service != second.service
                        and abs((first.detected_at - second.detected_at).total_seconds()) <= config.group_seconds
                        and (nx.has_path(abnormal, first.service, second.service)
                             or nx.has_path(abnormal, second.service, first.service))):
                    connected.add_edge(first.id, second.id)
    by_id = {item.id: item for item in incidents}
    return [sorted((by_id[key] for key in group), key=lambda item: item.detected_at)
            for group in nx.connected_components(connected)]


class Archive:
    def __init__(self, store: Store):
        self.store = store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS investigations (
                    id TEXT PRIMARY KEY,
                    recovery_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS investigation_aliases (
                    id TEXT PRIMARY KEY, investigation_id TEXT NOT NULL
                );
            """)

    def list_records(self, status: str | None, limit: int) -> list[Investigation]:
        query = "SELECT data FROM investigations"
        args = (limit,)
        if status:
            query += " WHERE recovery_status = ?"
            args = (status, limit)
        with self.store.connect() as db:
            return [Investigation.model_validate_json(row[0])
                    for row in db.execute(query + " ORDER BY created_at DESC LIMIT ?", args)]

    def get(self, key: str) -> Investigation | None:
        with self.store.connect() as db:
            row = db.execute("SELECT data FROM investigations WHERE id = ?", (key,)).fetchone()
            if row is None:
                row = db.execute("""
                    SELECT data FROM investigation_aliases a JOIN investigations i ON a.investigation_id = i.id
                    WHERE a.id = ?
                """, (key,)).fetchone()
            return Investigation.model_validate_json(row[0]) if row else None

    def save(self, investigation: Investigation, superseded: list[str]) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR REPLACE INTO investigations VALUES (?, ?, ?, ?)", (
                investigation.id, investigation.recovery_status, investigation.created_at.isoformat(),
                investigation.model_dump_json(),
            ))
            for old in superseded:
                db.execute("UPDATE investigation_aliases SET investigation_id = ? WHERE investigation_id = ?",
                           (investigation.id, old))
                db.execute("INSERT OR REPLACE INTO investigation_aliases VALUES (?, ?)", (old, investigation.id))
                db.execute("DELETE FROM investigations WHERE id = ?", (old,))
            db.execute("""
                DELETE FROM investigations WHERE recovery_status = 'recovered' AND id NOT IN (
                    SELECT id FROM investigations WHERE recovery_status = 'recovered' ORDER BY created_at DESC LIMIT 100
                )
            """)
            db.execute("DELETE FROM investigation_aliases WHERE investigation_id NOT IN (SELECT id FROM investigations)")


class RCAWorker:
    def __init__(self, store: Store, config: RankingConfig):
        self.store = store
        self.archive = Archive(store)
        self.config = config
        self.traces: dict[str, Trace] = {}
        self.available = False
        self.graph = graph_summary([], datetime.now(timezone.utc), False)

    async def collect_traces(self, client: httpx.AsyncClient, now: datetime) -> None:
        results = await asyncio.gather(*(
            read_json(client, "http://jaeger:16686/api/traces", service=service, limit=48,
                      start=int((now - timedelta(seconds=75)).timestamp() * 1_000_000),
                      end=int(now.timestamp() * 1_000_000))
            for service in SERVICES
        ), return_exceptions=True)
        self.available = all(isinstance(result, dict) and "data" in result for result in results)
        for result in results:
            if not isinstance(result, dict):
                continue
            for row in (result.get("data") or [])[:48]:
                if isinstance(row, dict) and isinstance(row.get("spans"), list):
                    trace = normalize_trace(row)
                    if trace:
                        previous = self.traces.get(trace.id)
                        if not previous or len(trace.spans) >= len(previous.spans):
                            self.traces[trace.id] = trace
        cutoff = now - timedelta(seconds=75)
        self.traces = {trace.id: trace for trace in
                       sorted(self.traces.values(), key=lambda trace: trace.started_at, reverse=True)[:240]
                       if cutoff <= trace.started_at <= now}
        self.graph = graph_summary(list(self.traces.values()), now, self.available)

    async def collect_logs(self, client: httpx.AsyncClient) -> tuple[list[RequestLog], bool]:
        results = await asyncio.gather(*(
            read_json(client, f"http://{service}:8000/internal/logs") for service in SERVICES
        ), return_exceptions=True)
        logs, complete = [], True
        for rows in results:
            if not isinstance(rows, list):
                complete = False
                continue
            for row in rows[:50]:
                try:
                    logs.append(RequestLog.model_validate(row))
                except ValueError:
                    complete = False
        return logs, complete

    def collect_metrics(self, members: list[Incident], start: datetime, end: datetime) -> list[MetricEvidence]:
        scored = []
        for service in SERVICES:
            for row in self.store.history(service, 25, before=int(end.timestamp()) + 1):
                point = row.evidence
                if point.timestamp < start:
                    continue
                model = next((item.model for item in members if item.service == service), "threshold")
                score = next((item for item in row.scores if item.method == model), None)
                scored.append(MetricEvidence(
                    id=f"metric:{service}:{int(point.timestamp.timestamp())}", service=service,
                    timestamp=point.timestamp, error_ratio=point.error_ratio, p95_ms=point.p95_ms,
                    requests_per_second=point.requests_per_second, score=score.score if score else None,
                    anomalous=bool(score and score.state == "anomalous"),
                ))
        return scored

    def reconcile(self, incidents: list[Incident], logs: list[RequestLog], logs_available: bool) -> None:
        now = datetime.now(timezone.utc)
        recent = [item for item in incidents if item.status == "active"
                  or (item.recovered_at and now - item.recovered_at < timedelta(seconds=35))]
        prior = self.archive.list_records("active", 100)
        if not recent and not prior:
            return
        if any(item.status == "recovered" for item in recent):
            archived_ids = {item.id for previous in self.archive.list_records("recovered", 100)
                            for item in previous.incidents}
            recent = [item for item in recent if item.id not in archived_ids]
        members_by_id = {item.id: item for item in incidents}
        joined = nx.Graph()
        joined.add_nodes_from(item.id for item in recent)
        for previous in prior:
            ids = [item.id for item in previous.incidents]
            joined.add_nodes_from(ids)
            joined.add_edges_from(zip(ids, ids[1:]))
            for item in previous.incidents:
                members_by_id.setdefault(item.id, item)
        traces = list(self.traces.values())
        for group in group_incidents(list(members_by_id[key] for key in joined), traces, self.config):
            ids = [item.id for item in group]
            joined.add_edges_from(zip(ids, ids[1:]))
        for ids in nx.connected_components(joined):
            members = sorted((members_by_id[key] for key in ids), key=lambda item: item.detected_at)
            existing = sorted((record for record in prior if ids.intersection(item.id for item in record.incidents)),
                              key=lambda record: record.created_at)
            active = any(item.status == "active" for item in members)
            starts = min(item.evidence.timestamp for item in members)
            start = starts - timedelta(seconds=25)
            end = starts + timedelta(seconds=20)
            if not active and len(existing) == 1 and ids == {item.id for item in existing[0].incidents}:
                # Preserve the captured diagnosis as the rolling window clears.
                update = existing[0].model_copy(update={
                    "incidents": members, "recovery_status": "recovered",
                    "recovered_at": max(item.recovered_at for item in members if item.recovered_at),
                })
            else:
                earlier = [trace for record in existing for trace in record.traces]
                relevant = {trace.id: trace for trace in (*earlier, *traces)
                            if start <= trace.started_at <= end
                            and abnormal_nodes(trace, self.config.slow_ms).intersection(item.service for item in members)}
                picked = sorted(relevant.values(), key=lambda trace: (abs((trace.started_at - starts).total_seconds()),
                                                                      trace.id))[:18]
                seen_ids = {trace.id for trace in picked}
                recent_logs = {entry.span_id: entry for entry in
                               [*(entry for record in existing for entry in record.logs), *logs]
                               if entry.trace_id in seen_ids and (entry.level == "ERROR"
                                                                 or entry.duration_ms >= self.config.slow_ms)}
                picked_logs = sorted(recent_logs.values(), key=lambda entry: entry.timestamp, reverse=True)[:24]
                metrics = self.collect_metrics(members, start, end)
                rankings, evidence = rank(picked, metrics, members, picked_logs, self.config)
                update = Investigation(
                    id=existing[0].id if existing else str(uuid4()),
                    created_at=existing[0].created_at if existing else now, investigated_at=now,
                    status=rankings[-1].status, recovery_status="active" if active else "recovered",
                    recovered_at=None if active else max(item.recovered_at for item in members if item.recovered_at),
                    incidents=members, impacted_services=sorted({item.service for item in members}),
                    rankings=rankings, evidence=evidence, metrics=metrics, logs=picked_logs, traces=picked,
                    ranking_config=self.config, source_gaps=[
                        source for source, available in (("jaeger", self.available), ("logs", logs_available),
                                                         ("metrics", bool(metrics))) if not available],
                )
            self.archive.save(update, [item.id for item in existing[1:]])

    async def run(self, client: httpx.AsyncClient) -> None:
        while True:
            try:
                await self.collect_traces(client, datetime.now(timezone.utc))
                incidents = await asyncio.to_thread(self.store.list_incidents, None, 100)
                if incidents:
                    recent = any(item.status == "active" or (item.recovered_at and
                                 datetime.now(timezone.utc) - item.recovered_at < timedelta(seconds=35))
                                 for item in incidents)
                    logs, available = await self.collect_logs(client) if recent else ([], False)
                    await asyncio.to_thread(self.reconcile, incidents, logs, available)
            except Exception:
                log.exception("RCA worker collection failed")
            await asyncio.sleep(4)
