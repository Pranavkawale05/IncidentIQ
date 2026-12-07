"""Structured reports with deterministic facts and source-aware validation."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.ai_provider import Mode, Usage
from backend.app.ai_retrieval import SearchResult, ServiceName
from backend.app.ai_tools import HistoryItem, ToolEvent, redact
from backend.app.rca_graph import trace_calls, trace_paths
from backend.app.rca_rank import Investigation, Ranking


class Fact(BaseModel):
    id: str
    text: str
    references: list[str] = Field(min_length=1)
    model_config = {"extra": "forbid"}


class Recommendation(BaseModel):
    document_id: str
    action: str
    recovery_check: str
    disposition: Literal["manual_review"] = "manual_review"


class Citation(BaseModel):
    id: str
    kind: Literal["metric", "log", "trace", "incident", "runbook", "history"]
    detail: str
    trace_id: str | None = None
    span_id: str | None = None


class Report(BaseModel):
    investigation_id: UUID
    generated_at: datetime
    execution_mode: Mode
    model: str | None = None
    usage: Usage | None = None
    provider_note: str | None = None
    summary: list[Fact]
    facts: list[Fact]
    hypotheses: list[Ranking]
    probable_cause: ServiceName | None
    evidence_quality: Literal["strong", "insufficient"]
    supporting: list[str]
    contradictory: list[str]
    affected_services: list[ServiceName]
    propagation: list[list[ServiceName]]
    propagation_evidence: list[Fact] = Field(default_factory=list)
    observed_dependencies: list[tuple[ServiceName, ServiceName]] = Field(default_factory=list)
    timeline: list[Fact]
    history: list[HistoryItem]
    retrieval: SearchResult
    recommendations: list[Recommendation]
    citations: list[Citation]
    missing: list[str]
    limitations: list[str]
    tools: list[ToolEvent]


def evidence_catalog(archive: Investigation) -> dict[str, Citation]:
    items = {}
    traces = {(trace.id, span.id): span for trace in archive.traces for span in trace.spans}
    logs = {(entry.trace_id, entry.span_id): entry for entry in archive.logs}
    for entry in archive.evidence:
        key = (entry.trace_id, entry.span_id)
        if (entry.kind == "trace" and key in traces) or (entry.kind == "log" and key in logs):
            items[entry.id] = Citation(id=entry.id, kind=entry.kind, detail=redact(entry.description),
                                       trace_id=entry.trace_id, span_id=entry.span_id)
    for metric in archive.metrics:
        items[metric.id] = Citation(id=metric.id, kind="metric",
            detail=f"{metric.service} at {metric.timestamp.isoformat()} · p95 {metric.p95_ms} ms · 5xx ratio {metric.error_ratio}")
    for incident in archive.incidents:
        key = f"incident:{incident.id}"
        items[key] = Citation(id=key, kind="incident",
                             detail=f"{incident.service} detected at {incident.detected_at.isoformat()}")
    return items


def canonical(archive: Investigation) -> tuple[list[Fact], list[Fact], str | None, list[str], list[str], list]:
    refs = evidence_catalog(archive)
    events = []
    for incident in archive.incidents:
        key = f"incident:{incident.id}"
        events.append((incident.detected_at, Fact(
            id=f"{key}:start", text=f"{incident.service} detected at {incident.detected_at.isoformat()}.",
            references=[key],
        )))
        if incident.recovered_at:
            events.append((incident.recovered_at, Fact(
                id=f"{key}:end", text=f"{incident.service} recovered at {incident.recovered_at.isoformat()}.",
                references=[key],
            )))
    facts = []
    hybrid = next((ranking for ranking in archive.rankings if ranking.method == "hybrid" and ranking.status == "ranked"), None)
    top = hybrid.candidates[0] if hybrid and hybrid.candidates else None
    supporting, contradictory, propagation, cause = [], [], [], None
    if archive.status == "ranked" and top and top.quality == "strong":
        valid_support = [ref for ref in top.supporting if ref in refs]
        trace_keys = {(refs[ref].trace_id, refs[ref].span_id) for ref in valid_support if refs[ref].kind == "trace"}
        direct = []
        paths_supported = set()
        for trace in archive.traces:
            calls, incomplete = trace_calls(trace, archive.ranking_config.slow_ms)
            paths_supported.update(tuple(path) for path in trace_paths(calls, top.service))
            for span in trace.spans:
                if (trace.id, span.id) not in trace_keys or (span.database or span.service) != top.service:
                    continue
                exclusive = span.duration_ms - sum(child.duration_ms for child in trace.spans
                                                    if child.parent == span.id and child.kind == "client"
                                                    and child.service == span.service)
                if (span.error and (span.local or span.database)) or (
                    not incomplete and not span.error and exclusive >= archive.ranking_config.slow_ms
                ):
                    direct.extend(ref for ref in valid_support if (refs[ref].trace_id, refs[ref].span_id) == (trace.id, span.id))
        if direct:
            cause = top.service
            supporting = list(dict.fromkeys([*direct, *valid_support]))[:12]
            contradictory = [ref for ref in top.contradictory if ref in refs]
            propagation = [path for path in top.paths if tuple(path) in paths_supported]
            facts.append(Fact(id="probable-cause", text=f"Phase 3 ranks {cause} first (heuristic score {top.score:g}).",
                              references=direct[:3]))
    for service in archive.impacted_services:
        metrics = [m for m in archive.metrics if m.service == service and m.anomalous]
        if metrics:
            peak = max(metrics, key=lambda m: m.error_ratio if m.error_ratio is not None else -1)
            if peak.error_ratio is not None:
                facts.append(Fact(id=f"observed-5xx:{service}",
                                  text=f"Observed {service} 5xx ratio reached {peak.error_ratio:.1%} in anomalous windows.",
                                  references=[peak.id]))
            latency = max(metrics, key=lambda m: m.p95_ms if m.p95_ms is not None else -1)
            if latency.p95_ms is not None:
                facts.append(Fact(id=f"observed-p95:{service}",
                                  text=f"Observed {service} p95 reached {latency.p95_ms:.1f} ms in anomalous windows.",
                                  references=[latency.id]))
    return facts, [fact for _, fact in sorted(events, key=lambda item: item[0])], cause, supporting, contradictory, propagation


def build_report(
    archive: Investigation, retrieval: SearchResult, history: list[HistoryItem], tools: list[ToolEvent],
) -> Report:
    facts, timeline, cause, support, contra, paths = canonical(archive)
    citations = evidence_catalog(archive)
    pathway_facts = []
    for index, path in enumerate(paths):
        for trace in archive.traces:
            calls, _ = trace_calls(trace, archive.ranking_config.slow_ms)
            if path not in trace_paths(calls, path[-1]):
                continue
            edges = {(call.source, call.target): call for call in calls if call.propagated_error or call.slow_chain}
            references = []
            for pair in zip(path, path[1:]):
                call = edges[pair]
                identifier = f"edge:{trace.id}:{call.span_id}"
                citations.setdefault(identifier, Citation(id=identifier, kind="trace", trace_id=trace.id,
                    span_id=call.span_id, detail=f"{call.source} → {call.target} in the same abnormal trace"))
                references.append(identifier)
            pathway_facts.append(Fact(id=f"path:{index}", text=" → ".join(path), references=references))
            break
    citations.update({item.document.id: Citation(id=item.document.id, kind="runbook",
                      detail=f"{item.document.title} · v{item.document.version} · {item.document.source}")
                      for item in retrieval.hits})
    citations.update({f"history:{item.id}": Citation(id=f"history:{item.id}", kind="history",
                      detail=f"Reviewed local archive recovered {item.recovered_at.isoformat()}") for item in history})
    missing = list(archive.source_gaps)
    missing.extend(name for name, items in (("metrics", archive.metrics), ("logs", archive.logs),
                                           ("traces", archive.traces)) if not items and name not in missing)
    if not cause:
        missing.append("No independently verifiable local failure evidence for the Phase 3 lead")
    return Report(
        investigation_id=archive.id, generated_at=datetime.now(timezone.utc), execution_mode="deterministic",
        summary=facts[:4], facts=facts, hypotheses=archive.rankings, probable_cause=cause,
        evidence_quality="strong" if cause else "insufficient", supporting=support, contradictory=contra,
        affected_services=archive.impacted_services, propagation=paths, propagation_evidence=pathway_facts,
        timeline=timeline, history=history,
        retrieval=retrieval, recommendations=[Recommendation(document_id=item.document.id, action=item.document.action,
                                                              recovery_check=item.document.recovery)
                                              for item in retrieval.hits[:3]],
        citations=list(citations.values()), missing=missing, tools=tools,
        limitations=["Phase 3 rankings are heuristics. Recommendations require human review before action."],
    )


def verify_report(report: Report, canonical_report: Report) -> list[str]:
    errors = []
    allowed_facts = {fact.id: fact for fact in canonical_report.facts}
    if (report.facts != canonical_report.facts or report.timeline != canonical_report.timeline
            or report.propagation_evidence != canonical_report.propagation_evidence):
        errors.append("Noncanonical material or numerical claim")
    if len({fact.id for fact in report.summary}) != len(report.summary):
        errors.append("Duplicate summary claims")
    if any(allowed_facts.get(fact.id) != fact for fact in report.summary):
        errors.append("Unsupported or contradictory summary claim")
    expected_ids = {citation.id for citation in canonical_report.citations}
    if report.citations != canonical_report.citations or any(
        not set(item.references).issubset(expected_ids) for item in (*report.summary, *report.facts, *report.timeline, *report.propagation_evidence)
    ) or not set(report.supporting + report.contradictory).issubset(expected_ids):
        errors.append("Unknown or altered source identifier")
    if (report.probable_cause, report.hypotheses, report.evidence_quality, report.propagation,
            report.affected_services, report.supporting, report.contradictory) != (
        canonical_report.probable_cause, canonical_report.hypotheses, canonical_report.evidence_quality,
        canonical_report.propagation, canonical_report.affected_services,
        canonical_report.supporting, canonical_report.contradictory
    ):
        errors.append("Unsupported root cause or evidence interpretation")
    if (report.recommendations != canonical_report.recommendations or report.retrieval != canonical_report.retrieval
            or report.history != canonical_report.history):
        errors.append("Unverified remediation or changed retrieval sources")
    if any(getattr(report, field) != getattr(canonical_report, field)
           for field in ("investigation_id", "generated_at", "missing", "limitations", "tools", "observed_dependencies")):
        errors.append("Changed investigation context")
    return errors
