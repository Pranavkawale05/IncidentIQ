"""Deterministic root-cause ranking from observed, time-bounded evidence."""

from collections import defaultdict
from datetime import datetime
from typing import Literal

import networkx as nx
from pydantic import BaseModel, Field

from backend.app.incidents import Incident
from backend.app.rca_graph import NODES, Trace, observed_graph, trace_calls, trace_paths
from backend.app.telemetry import RequestLog

Method = Literal["error_rate", "anomaly_score", "graph", "hybrid"]
METHODS: tuple[Method, ...] = ("error_rate", "anomaly_score", "graph", "hybrid")


class RankingConfig(BaseModel):
    slow_ms: float = Field(100, gt=0)
    group_seconds: int = Field(30, ge=5, le=60)
    local_weight: float = Field(5, ge=0)
    exclusive_latency_weight: float = Field(4, ge=0)
    severity_weight: float = Field(1, ge=0)
    timing_weight: float = Field(.5, ge=0)
    propagation_weight: float = Field(1, ge=0)
    healthy_dependency_weight: float = Field(.5, ge=0)
    downstream_penalty: float = Field(2, ge=0)
    min_margin: float = Field(.75, gt=0)
    model_config = {"allow_inf_nan": False, "extra": "forbid"}


class Evidence(BaseModel):
    id: str
    kind: Literal["trace", "log", "metric", "incident"]
    service: str
    timestamp: datetime
    description: str
    trace_id: str | None = None
    span_id: str | None = None


class MetricEvidence(BaseModel):
    id: str
    service: str
    timestamp: datetime
    error_ratio: float | None
    p95_ms: float | None
    score: float | None
    anomalous: bool
    requests_per_second: float | None


class Candidate(BaseModel):
    service: str
    score: float
    components: dict[str, float]
    supporting: list[str]
    contradictory: list[str]
    upstream: list[str]
    paths: list[list[str]]
    quality: Literal["strong", "limited"]


class Ranking(BaseModel):
    method: Method
    candidates: list[Candidate]
    status: Literal["ranked", "insufficient_evidence"]


class Investigation(BaseModel):
    id: str
    investigated_at: datetime
    created_at: datetime
    status: Literal["ranked", "insufficient_evidence"]
    recovery_status: Literal["active", "recovered"]
    recovered_at: datetime | None = None
    incidents: list[Incident]
    impacted_services: list[str]
    rankings: list[Ranking]
    evidence: list[Evidence]
    metrics: list[MetricEvidence]
    logs: list[RequestLog]
    traces: list[Trace]
    ranking_config: RankingConfig
    source_gaps: list[str]


def rank(
    traces: list[Trace], metrics: list[MetricEvidence], incidents: list[Incident],
    logs: list[RequestLog], config: RankingConfig, *, dependency_evidence: bool = True,
    nodes: tuple[str, ...] = NODES,
) -> tuple[list[Ranking], list[Evidence]]:
    refs: dict[str, Evidence] = {}
    supports = defaultdict(list)
    contradictions = defaultdict(list)
    local, exclusive, healthy = set(), set(), set()
    bad_links = set()
    health_refs = defaultdict(list)
    calls = []

    def remember(kind, service, stamp, message, *, trace_id=None, span_id=None, key=None):
        identifier = key or f"{kind}:{trace_id}:{span_id}"
        refs[identifier] = Evidence(id=identifier, kind=kind, service=service, timestamp=stamp,
                                    description=message, trace_id=trace_id, span_id=span_id)
        return identifier

    for trace in traces:
        links, incomplete = trace_calls(trace, config.slow_ms) if dependency_evidence else ([], True)
        calls.extend(links)
        children = defaultdict(list)
        for span in trace.spans:
            children[span.parent].append(span)
        for span in trace.spans:
            node = span.database or span.service
            if node not in nodes or (span.kind != "server" and not span.database):
                continue
            direct_clients = [child for child in children[span.id]
                              if child.kind == "client" and child.service == span.service]
            # The demo has sequential outbound calls; subtraction is conservative for overlap.
            exclusive_ms = span.duration_ms - sum(child.duration_ms for child in direct_clients)
            if span.error and (span.local or span.database):
                local.add(node)
                identifier = remember("trace", node, span.started_at, "Local error recorded on span",
                                      trace_id=trace.id, span_id=span.id)
                supports[node].append(identifier)
            if not incomplete and not span.error and exclusive_ms >= config.slow_ms:
                exclusive.add(node)
                identifier = remember("trace", node, span.started_at,
                                      f"{exclusive_ms:.1f} ms remained after directly measured outbound calls",
                                      trace_id=trace.id, span_id=span.id)
                supports[node].append(identifier)
        for link in links:
            if link.propagated_error or link.slow_chain:
                bad_links.add((link.source, link.target))
                identifier = remember(
                    "trace", link.target, link.timestamp,
                    f"{link.source} → {link.target} carried {'a correlated error' if link.propagated_error else 'latency'}",
                    trace_id=trace.id, span_id=link.span_id, key=f"edge:{trace.id}:{link.span_id}",
                )
                supports[link.target].append(identifier)
                contradictions[link.source].append(identifier)
            elif not link.error and link.duration_ms < config.slow_ms:
                healthy.add(link.source)
                health_refs[link.source].append(remember(
                    "trace", link.source, link.timestamp,
                    f"Observed successful dependency call to {link.target} in {link.duration_ms:.1f} ms",
                    trace_id=trace.id, span_id=link.span_id, key=f"healthy:{trace.id}:{link.span_id}",
                ))
    for node in local | exclusive:
        supports[node].extend(health_refs[node][-2:])
    max_errors, severity, onset = {}, {}, {}
    for sample in metrics:
        if sample.error_ratio is not None:
            max_errors[sample.service] = max(max_errors.get(sample.service, 0), sample.error_ratio)
        if sample.score is not None:
            severity[sample.service] = max(severity.get(sample.service, 0), sample.score)
        if sample.anomalous:
            onset.setdefault(sample.service, sample.timestamp)
            onset[sample.service] = min(onset[sample.service], sample.timestamp)
            if sample.timestamp == onset[sample.service]:
                identifier = remember("metric", sample.service, sample.timestamp,
                                      f"Observed anomaly score {sample.score}", key=sample.id)
                supports[sample.service].append(identifier)
    for incident in incidents:
        supports[incident.service].append(remember(
            "incident", incident.service, incident.detected_at, "Confirmed service incident", key=f"incident:{incident.id}",
        ))
    trace_ids = {trace.id for trace in traces}
    for entry in logs:
        if entry.trace_id in trace_ids and (entry.level == "ERROR" or entry.duration_ms >= config.slow_ms):
            supports[entry.service].append(remember(
                "log", entry.service, entry.timestamp, f"HTTP {entry.status_code}, {entry.duration_ms:.1f} ms",
                trace_id=entry.trace_id, span_id=entry.span_id,
            ))
    traced_graph = observed_graph([call for call in calls if (call.propagated_error or call.slow_chain)])
    seeds = {node: float(node in onset) for node in nodes}
    graph_scores = (nx.pagerank(traced_graph, personalization=seeds, weight=None)
                    if any(seeds.values()) and bad_links else {})
    timing_origin = min(onset.values(), default=None)
    paths_by_node = {node: trace_paths(calls, node) for node in nodes}
    details = {}
    for node in nodes:
        own_signal = node in local or node in exclusive
        offset = (onset[node] - timing_origin).total_seconds() if node in onset else None
        details[node] = {
            "local_error": config.local_weight * (node in local),
            "exclusive_latency": config.exclusive_latency_weight * (node in exclusive),
            "anomaly_severity": config.severity_weight * min(severity.get(node, 0), 5) / 5,
            "early_onset": config.timing_weight / (1 + offset / 5) if offset is not None else 0,
            "propagation": config.propagation_weight * bool(paths_by_node[node]),
            "healthy_dependency": config.healthy_dependency_weight * (own_signal and node in healthy),
            "abnormal_dependency": -config.downstream_penalty * (any(source == node for source, _ in bad_links)),
        }
    scores = {
        "error_rate": max_errors, "anomaly_score": severity, "graph": graph_scores,
        "hybrid": {node: sum(details[node].values()) for node in nodes},
    }
    def selected_support(node: str) -> list[str]:
        identifiers = list(dict.fromkeys(supports[node]))
        direct = [key for key in identifiers if refs[key].kind == "trace"
                  and (refs[key].description.startswith("Local error") or "remained after" in refs[key].description)]
        selected = direct[-3:]
        for kind, limit in (("trace", 4), ("metric", 2), ("incident", 1), ("log", 2)):
            selected.extend([key for key in identifiers if refs[key].kind == kind and key not in selected][-limit:])
        return selected

    rankings = []
    for method in METHODS:
        candidates = [
            Candidate(service=node, score=round(value, 6), components=details[node] if method == "hybrid" else {},
                      supporting=selected_support(node),
                      contradictory=list(dict.fromkeys(contradictions[node]))[-8:],
                      upstream=sorted({member for path in paths_by_node[node] for member in path[:-1]}),
                      paths=paths_by_node[node], quality="strong" if node in local or node in exclusive else "limited")
            for node, value in sorted(scores[method].items(), key=lambda item: (-item[1], item[0]))
        ]
        sufficient = bool(candidates and candidates[0].score > 0 and (incidents or any(seeds.values())))
        if method == "hybrid" and candidates:
            first = candidates[0]
            margin = first.score - (candidates[1].score if len(candidates) > 1 else 0)
            sufficient &= first.quality == "strong" and margin >= config.min_margin
        rankings.append(Ranking(method=method, candidates=candidates,
                                status="ranked" if sufficient else "insufficient_evidence"))
    used = {ref for ranking in rankings for candidate in ranking.candidates
            for ref in candidate.supporting + candidate.contradictory}
    return rankings, [refs[ref] for ref in sorted(used)]
