"""Actual LangGraph execution with fixed transitions and bounded read tools."""

import asyncio
from collections.abc import Awaitable, Callable
from time import perf_counter
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from backend.app.ai_provider import Provider
from backend.app.ai_report import Report, build_report, verify_report
from backend.app.ai_retrieval import Knowledge, Search, SearchResult
from backend.app.ai_tools import EvidenceQuery, HistoryItem, ReadTools, ToolEvent, ToolName, redact
from backend.app.rca_rank import Investigation

VERSION = "investigation-v1"
MAX_TOOLS = 8
WORKFLOW_TIMEOUT = 45


class State(TypedDict, total=False):
    archive: Investigation
    history: list[HistoryItem]
    related: list[HistoryItem]
    tools: list[ToolEvent]
    views: dict[str, list]
    retrieval: SearchResult
    baseline: Report
    draft: Report
    report: Report


def read(state: State, name: ToolName, limit: int = 30) -> tuple[list, list[ToolEvent]]:
    events = state["tools"]
    if len(events) >= MAX_TOOLS:
        raise RuntimeError("Investigation tool budget exceeded")
    query = EvidenceQuery(incident_id=UUID(state["archive"].id), limit=limit)
    items = ReadTools(state["archive"], state["history"]).read(name, query)
    return items, [*events, ToolEvent(tool=name, status="ok" if items else "empty", items=len(items))]


def reader(*names: ToolName):
    async def node(state: State) -> dict:
        events = state["tools"]
        views = dict(state["views"])
        for name in names:
            views[name], events = read({**state, "tools": events}, name)
        return {"tools": events, "views": views}
    return node


class Workflow:
    def __init__(self, knowledge: Knowledge, provider: Provider):
        self.knowledge = knowledge
        self.provider = provider
        graph = StateGraph(State)
        nodes = [
            ("orchestration", reader("incident")),
            ("metrics", reader("metrics")), ("logs", reader("logs")), ("traces", reader("traces")),
            ("graph_rca", reader("dependencies", "rankings")),
            ("knowledge", self.retrieve), ("generation", self.generate), ("verification", self.verify),
        ]
        previous = START
        for name, action in nodes:
            graph.add_node(name, action)
            graph.add_edge(previous, name)
            previous = name
        graph.add_edge(previous, END)
        self.graph = graph.compile()

    async def retrieve(self, state: State) -> dict:
        related, events = read(state, "history", limit=3)
        if len(events) >= MAX_TOOLS:
            raise RuntimeError("Investigation tool budget exceeded")
        archive = state["archive"]
        top = next((ranking.candidates[0].service for ranking in archive.rankings
                    if ranking.method == "hybrid" and ranking.status == "ranked" and ranking.candidates), None)
        symptoms = []
        if any(metric.anomalous and (metric.error_ratio or 0) >= .1 for metric in archive.metrics):
            symptoms.append("HTTP 5xx failures")
        if any(metric.anomalous and (metric.p95_ms or 0) >= 100 for metric in archive.metrics):
            symptoms.append("high latency slow p95")
        if top == "postgres":
            symptoms.append("PostgreSQL database query error")
        if not archive.traces or not archive.metrics:
            symptoms.append("telemetry unavailable evidence missing")
        if not symptoms:
            symptoms.append("dependency tracing recovery verification")
        query = Search(query=" ".join([top or "", *symptoms]).strip(), service=top, k=4)
        retrieved = await asyncio.wait_for(asyncio.to_thread(self.knowledge.search, query), timeout=5)
        events = [*events, ToolEvent(tool="runbooks", status="ok" if retrieved.hits else "empty",
                                     items=len(retrieved.hits))]
        return {"tools": events, "related": related, "retrieval": retrieved}

    async def generate(self, state: State) -> dict:
        views = state["views"]
        source = state["archive"].model_copy(update={
            "incidents": views["incident"], "metrics": views["metrics"], "logs": views["logs"],
            "traces": views["traces"], "rankings": views["rankings"],
        })
        report = build_report(source, state["retrieval"], state["related"], state["tools"])
        report.observed_dependencies = views["dependencies"]
        provider = self.provider
        if provider.mode == "deterministic":
            return {"baseline": report, "draft": report}
        status = provider.status()
        if not status.configured or not report.facts:
            return {"baseline": report, "draft": report.model_copy(update={
                "provider_note": status.reason or "No grounded facts for model selection",
            })}
        approved = {f"f{i}": fact for i, fact in enumerate(report.facts[:12], 1)}
        try:
            selection, usage = await provider.choose([{"id": key, "fact": redact(fact.text)}
                                                       for key, fact in approved.items()])
            if len(set(selection.highlights)) != len(selection.highlights):
                raise ValueError("Duplicated highlight IDs")
            summary = [approved[key] for key in selection.highlights]
        except Exception as exc:
            return {"baseline": report, "draft": report.model_copy(update={
                "provider_note": f"Deterministic fallback ({type(exc).__name__})",
            })}
        if report.probable_cause and report.facts[0] not in summary:
            summary = [report.facts[0], *summary][:4]
        draft = report.model_copy(update={"execution_mode": provider.mode, "model": status.model,
                                          "usage": usage, "summary": summary})
        return {"baseline": report, "draft": draft}

    async def verify(self, state: State) -> dict:
        baseline, draft = state["baseline"], state["draft"]
        if verify_report(draft, baseline):
            return {"report": baseline.model_copy(update={"provider_note": "Evidence verification rejected the draft"})}
        return {"report": draft}

    async def run(
        self, archive: Investigation, history: list[HistoryItem],
        progress: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[Report, list[str], float]:
        start = perf_counter()
        steps = []
        report = None
        with tracing_context(enabled=False):
            async with asyncio.timeout(WORKFLOW_TIMEOUT):
                async for update in self.graph.astream({"archive": archive, "history": history, "tools": [], "views": {}},
                                                       config={"recursion_limit": 12}, stream_mode="updates"):
                    for name, result in update.items():
                        steps.append(name)
                        if progress:
                            await progress(name)
                        if "report" in result:
                            report = result["report"]
        if report is None:
            raise RuntimeError("Workflow completed without a verified report")
        return report, steps, (perf_counter() - start) * 1000
