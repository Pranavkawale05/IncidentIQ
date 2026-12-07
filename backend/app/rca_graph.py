"""Normalize the owned lab's Jaeger spans and construct a caller-to-dependency graph."""

from collections import defaultdict
from datetime import datetime, timezone
from math import ceil, isfinite
from typing import Literal
import re

import networkx as nx
from pydantic import BaseModel

from backend.app.telemetry import SERVICES

NODES = (*SERVICES, "postgres")
FALLBACK = {("gateway", "orders"), ("orders", "inventory"), ("inventory", "postgres")}


class Span(BaseModel):
    id: str
    parent: str | None
    service: str
    kind: str
    started_at: datetime
    duration_ms: float
    error: bool
    local: bool
    database: str | None
    operation: str | None = None


class Trace(BaseModel):
    id: str
    spans: list[Span]

    @property
    def started_at(self) -> datetime:
        return min(span.started_at for span in self.spans)


class Call(BaseModel):
    trace_id: str
    span_id: str
    source: str
    target: str
    timestamp: datetime
    duration_ms: float
    error: bool
    propagated_error: bool
    slow_chain: bool


class Edge(BaseModel):
    source: str
    target: str
    provenance: Literal["observed", "configured"]
    requests: int | None = None
    errors: int | None = None
    propagated_errors: int | None = None
    p95_ms: float | None = None
    last_observed: datetime | None = None
    trace_ids: list[str] = []


class Graph(BaseModel):
    nodes: list[str]
    node_kinds: dict[str, Literal["service", "database"]]
    edges: list[Edge]
    sampled_traces: int
    incomplete_traces: int
    cycles: bool
    collected_at: datetime
    source_available: bool


def normalize_trace(row: dict) -> Trace | None:
    trace_id = row.get("traceID", "")
    if not isinstance(trace_id, str) or re.fullmatch(r"[a-f0-9]{16,32}", trace_id) is None:
        return None
    spans = {}
    for raw in row["spans"][:64]:
        try:
            service = row["processes"][raw["processID"]]["serviceName"]
            tags = {tag["key"]: tag["value"] for tag in raw["tags"]}
            if service not in (*SERVICES, "traffic"):
                continue
            duration = float(raw["duration"]) / 1000
            if not isfinite(duration) or duration < 0:
                continue
            kind = tags.get("span.kind", "")
            database = tags.get("db.system.name") == "postgresql" and kind == "client"
            parent = next((ref["spanID"] for ref in raw["references"]
                           if ref["refType"] == "CHILD_OF" and ref["traceID"] == trace_id), None)
            status = tags.get("http.response.status_code", 0)
            error = (tags.get("error") in (True, "true") or tags.get("otel.status_code") == "ERROR"
                     or int(status) >= 500)
            spans[raw["spanID"]] = Span(
                id=raw["spanID"], parent=parent, service=service, kind=kind,
                started_at=datetime.fromtimestamp(raw["startTime"] / 1_000_000, timezone.utc),
                duration_ms=duration, error=error, local=tags.get("incidentiq.failure.scope") == "local",
                database="postgres" if database else None, operation=str(raw.get("operationName", ""))[:120] or None,
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return Trace(id=trace_id, spans=list(spans.values())) if spans else None


def trace_calls(trace: Trace, slow_ms: float = 100) -> tuple[list[Call], bool]:
    spans = {span.id: span for span in trace.spans}
    calls = []
    linked_clients = set()
    incomplete = False
    for span in trace.spans:
        parent = spans.get(span.parent)
        if span.parent and parent is None:
            incomplete = True
        if span.database and parent and parent.kind == "server" and parent.service == span.service:
            source = parent
            target = span.database
        elif span.kind == "server" and parent and parent.kind == "client" and parent.service != span.service:
            if parent.service == "traffic":
                linked_clients.add(parent.id)
                continue
            source = spans.get(parent.parent)
            if not source or source.kind != "server" or source.service != parent.service:
                incomplete = True
                continue
            linked_clients.add(parent.id)
            target = span.service
        elif span.kind == "server" and parent and parent.kind == "server" and parent.service != span.service:
            source = parent
            target = span.service
        else:
            continue
        calls.append(Call(trace_id=trace.id, span_id=span.id, source=source.service, target=target,
                          timestamp=span.started_at, duration_ms=span.duration_ms, error=span.error,
                          propagated_error=span.error and source.error,
                          slow_chain=span.duration_ms >= slow_ms and source.duration_ms >= slow_ms))
    incomplete |= any(span.kind == "client" and not span.database and span.id not in linked_clients
                      for span in trace.spans)
    return calls, incomplete


def observed_graph(calls: list[Call]) -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_nodes_from(NODES)
    for call in calls:
        if not graph.has_edge(call.source, call.target):
            graph.add_edge(call.source, call.target, calls=[])
        graph[call.source][call.target]["calls"].append(call)
    return graph


def graph_summary(traces: list[Trace], now: datetime, available: bool) -> Graph:
    calls, incomplete = [], 0
    for trace in traces:
        links, partial = trace_calls(trace)
        calls.extend(links)
        incomplete += partial
    graph = observed_graph(calls)
    edges = []
    for source, target in sorted(set(graph.edges) | FALLBACK):
        if not graph.has_edge(source, target):
            edges.append(Edge(source=source, target=target, provenance="configured"))
            continue
        seen = sorted(graph[source][target]["calls"], key=lambda call: call.timestamp, reverse=True)
        durations = sorted(call.duration_ms for call in seen)
        edges.append(Edge(source=source, target=target, provenance="observed", requests=len(seen),
                          errors=sum(call.error for call in seen),
                          propagated_errors=sum(call.propagated_error for call in seen),
                          p95_ms=durations[ceil(len(seen) * .95) - 1], last_observed=seen[0].timestamp,
                          trace_ids=list(dict.fromkeys(call.trace_id for call in seen))[:8]))
    return Graph(nodes=list(graph), node_kinds={node: "database" if node == "postgres" else "service" for node in graph},
                 edges=edges, sampled_traces=len(traces), incomplete_traces=incomplete,
                 cycles=not nx.is_directed_acyclic_graph(graph), collected_at=now, source_available=available)


def abnormal_nodes(trace: Trace, slow_ms: float) -> set[str]:
    return {span.database or span.service for span in trace.spans
            if (span.service in SERVICES and (span.kind == "server" or span.database)
                and (span.error or span.duration_ms >= slow_ms))}


def trace_paths(calls: list[Call], candidate: str) -> list[list[str]]:
    """Follow failure-carrying edges together within each individual trace."""
    by_trace = defaultdict(list)
    for call in calls:
        if call.propagated_error or call.slow_chain:
            by_trace[call.trace_id].append(call)
    paths = set()
    for links in by_trace.values():
        graph = observed_graph(links)
        for upstream in nx.ancestors(graph, candidate):
            paths.update(tuple(path) for path in nx.all_simple_paths(graph, upstream, candidate, cutoff=4))
    return [list(path) for path in sorted(paths, key=lambda path: (-len(path), path))[:8]]
