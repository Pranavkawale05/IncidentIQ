"""Project verified Phase 6 artifacts into the static public dashboard schema."""

import argparse
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

from backend.app.ai_provider import Provider
from backend.app.ai_retrieval import Knowledge
from backend.app.ai_workflow import Workflow
from backend.app.detection import Observation
from backend.app.rca_graph import trace_calls
from backend.app.rca_rank import Investigation

SCENARIOS = (
    "inventory_latency", "database_query_error", "inventory_error",
    "orders_error", "gateway_error", "healthy",
)
RCA_RUNS = ("09", "10", "07", "08", "11", "12")
SERVICES = {"gateway", "orders", "inventory", "postgres"}
EDGES = {("gateway", "orders"), ("orders", "inventory"), ("inventory", "postgres")}
RUNBOOKS = {
    "rb-http-5xx", "rb-gateway", "rb-dependency", "rb-inventory", "rb-postgres",
    "rb-latency", "rb-tracing", "rb-prometheus", "rb-telemetry", "rb-recovery",
}
METRICS = ("requests_per_second", "error_ratio", "p95_ms")
UNSAFE = re.compile(
    r'https?://|(?:localhost|127\.0\.0\.1)|/(?:Users|home|api|var)/|'
    r'\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-|'
    r'(?i:bearer\s|api[_-]?key\s*[:=]|password\s*[:=])'
)


def load(path: Path):
    return json.loads(path.read_text())


def choice(value, allowed):
    if value not in allowed:
        raise ValueError("Unsupported public export value")
    return value


def stamp(value) -> str:
    timestamp = datetime.fromisoformat(str(value))
    if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
        raise ValueError("Expected a UTC timestamp")
    return timestamp.isoformat()


def project_detector(path: Path, run: str, scenario: str) -> dict:
    manifest = load(path / "ground_truth" / f"{run}.json")
    if manifest["scenario"] != scenario or manifest["run"] != run or manifest["split"] != "test":
        raise ValueError("Detector manifest does not match expected capture")
    start, end = map(stamp, (manifest["start"], manifest["end"]))
    fault = stamp(manifest["fault_onset"][1]) if manifest["fault_onset"] else None
    reset = stamp(manifest["fault_reset"][1]) if manifest["fault_reset"] else None
    if fault is None and reset is None:
        if scenario != "healthy" or start >= end:
            raise ValueError("Invalid control timeline")
    elif scenario == "healthy" or not (fault and reset and start < fault < reset < end):
        raise ValueError("Invalid recorded stage boundaries")
    points = []
    seen = set()
    for line in (path / "telemetry" / f"{run}.jsonl").read_text().splitlines():
        row = Observation.model_validate_json(line)
        timestamp = stamp(row.timestamp)
        key = (timestamp, row.service)
        if key in seen or not start <= timestamp <= end:
            raise ValueError("Invalid detector sample time or duplicate")
        seen.add(key)
        values = [getattr(row, name) for name in METRICS]
        if any(x is not None and not 0 <= x < float("inf") for x in values):
            raise ValueError("Invalid detector measurement")
        if row.error_ratio is not None and row.error_ratio > 1:
            raise ValueError("Invalid HTTP error ratio")
        points.append({"service": choice(row.service, SERVICES - {"postgres"}),
                       "timestamp": timestamp, **dict(zip(METRICS, values))})
    if not points:
        raise ValueError("Empty detector capture")
    gap = list(map(stamp, manifest["replay_gap"])) if manifest["replay_gap"] else None
    if gap and not start <= gap[0] <= gap[1] <= end:
        raise ValueError("Invalid evaluation mask")
    return {
        "id": run, "workload": choice(manifest["workload"], {"steady", "variable", "burst", "low"}),
        "start": start, "fault": fault, "reset": reset, "end": end, "evaluationGap": gap,
        "points": sorted(points, key=lambda point: (point["timestamp"], point["service"])),
    }


def project_archive(run: str, captured_at, archive: Investigation) -> dict:
    calls = [call for trace in archive.traces
             for call in trace_calls(trace, archive.ranking_config.slow_ms)[0]]
    for call in calls:
        choice((call.source, call.target), EDGES)
    edges = [{
        "source": source, "target": target,
        "calls": sum((c.source, c.target) == (source, target) for c in calls),
        "propagatedErrors": sum((c.source, c.target) == (source, target) and c.propagated_error for c in calls),
        "slowChains": sum((c.source, c.target) == (source, target) and c.slow_chain for c in calls),
    } for source, target in sorted({(c.source, c.target) for c in calls})]
    rankings = next(r for r in archive.rankings if r.method == "hybrid")
    return {
        "id": f"rca-{run}", "timestamp": stamp(captured_at), "status": rankings.status,
        "traces": len(archive.traces), "edges": edges, "candidates": [
            {"service": choice(c.service, SERVICES), "score": c.score, "quality": c.quality,
             "paths": [[choice(s, SERVICES) for s in path] for path in c.paths]}
            for c in rankings.candidates
        ],
        "incidents": [
            {"id": f"INC-{run}-{i:02}", "service": choice(row.service, SERVICES),
             "severity": row.severity, "score": row.score, "detected": stamp(row.detected_at),
             "status": row.status, "recovered": stamp(row.recovered_at) if row.recovered_at else None}
            for i, row in enumerate(archive.incidents, 1)
        ],
        "scores": [{"service": choice(m.service, SERVICES), "timestamp": stamp(m.timestamp),
                    "score": m.score, "anomalous": m.anomalous} for m in archive.metrics],
    }


async def project_report(archive: Investigation, root: Path) -> dict:
    provider = Provider()
    provider.mode = "deterministic"
    # Same BM25-only inputs as the original public export.
    knowledge = Knowledge(root / "runbooks/catalog.json", root / ".incidentiq/no-models",
                          root / ".incidentiq/no-index")
    report, steps, _ = await Workflow(knowledge, provider).run(archive, [])
    facts = [fact for fact in report.facts
             if fact.id == "probable-cause" or fact.id.startswith(("observed-5xx:", "observed-p95:"))]
    published = load(root / "frontend/replay/recorded.json")["report"]
    if ([f.text for f in facts] != published["facts"] or report.probable_cause != published["cause"]
            or report.execution_mode != published["mode"] or len(report.citations) != published["citation_count"]
            or len(steps) != published["workflow_steps"] or len(archive.traces) != published["trace_count"]):
        raise ValueError("Deterministic replay differs from the verified published excerpt")
    catalog = {c.id: c for c in report.citations}
    aliases = {key: f"E-{i:02}" for i, key in enumerate(
        dict.fromkeys(key for fact in facts for key in fact.references), 1)}
    metrics = {m.id: m for m in archive.metrics}
    evidence = []
    for key, alias in aliases.items():
        citation = catalog[key]
        item = {"alias": alias, "kind": citation.kind}
        if key in metrics:
            metric = metrics[key]
            item.update(service=choice(metric.service, SERVICES), timestamp=stamp(metric.timestamp),
                        errorRatio=metric.error_ratio, p95=metric.p95_ms)
        elif citation.kind == "trace":
            span = next(span for trace in archive.traces if trace.id == citation.trace_id
                        for span in trace.spans if span.id == citation.span_id)
            item.update(service=choice(span.database or span.service, SERVICES),
                        timestamp=stamp(span.started_at), duration=span.duration_ms,
                        error=span.error, localOrigin=span.local)
        evidence.append(item)
    return {
        "source": "rca-07", "timestamp": stamp(archive.investigated_at), "mode": report.execution_mode,
        "cause": report.probable_cause, "quality": report.evidence_quality, "steps": steps,
        "tools": [{"tool": tool.tool, "status": tool.status, "items": tool.items} for tool in report.tools],
        "citationCount": len(report.citations),
        "traceCount": len(archive.traces), "facts": [
            {"text": fact.text, "references": [aliases[key] for key in fact.references]} for fact in facts
        ],
        "evidence": evidence, "retrievalMode": report.retrieval.mode,
        "recommendations": [{"runbook": choice(r.document_id, RUNBOOKS), "action": r.action,
                             "recovery": r.recovery_check} for r in report.recommendations],
    }


async def export(data: Path, root: Path) -> dict:
    scenarios = []
    for i, (scenario, rca_run) in enumerate(zip(SCENARIOS, RCA_RUNS), 1):
        detector = project_detector(data / "phase6-642", f"test-{i:02}", scenario)
        rca = data / "phase6-rca-642"
        manifest = load(rca / "ground_truth" / f"{rca_run}.json")
        if manifest["scenario"] != scenario:
            raise ValueError("RCA scenario mismatch")
        rows = load(rca / "telemetry" / f"{rca_run}.json")
        archive = (project_archive(rca_run, rows[-1]["captured_at"],
                                   Investigation.model_validate(rows[-1]["investigation"])) if rows else None)
        report = None
        if scenario == "inventory_error":
            first = next(row for row in rows if row["investigation"]["status"] == "ranked")
            report = await project_report(Investigation.model_validate(first["investigation"]), root)
        scenarios.append({"id": scenario, "detector": detector, "archive": archive, "report": report,
                          "rcaControl": f"rca-{rca_run}" if not rows else None})
    catalog = load(root / "runbooks/catalog.json")
    runbooks = [{key: entry[key] for key in ("id", "title", "services", "tags", "body", "action", "recovery")}
                for entry in catalog if entry["id"] in RUNBOOKS]
    if {entry["id"] for entry in runbooks} != RUNBOOKS or len(runbooks) != len(RUNBOOKS):
        raise ValueError("Reviewed runbook catalog is incomplete or contains duplicate entries")
    for entry in runbooks:
        for service in entry["services"]:
            choice(service, SERVICES)
    result = {"version": "public-replay-v2", "benchmark": "phase6-2026-12-07",
              "scenarios": scenarios, "runbooks": runbooks}
    encode(result)
    return result


def public_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from public_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from public_strings(item)


def encode(result: dict) -> str:
    encoded = json.dumps(result, allow_nan=False, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if any(UNSAFE.search(value) for value in public_strings(result)):
        raise ValueError("Unsafe text in public projection")
    return encoded + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("evaluation/data"))
    parser.add_argument("--output", type=Path, default=Path("frontend/replay/public-v2.json"))
    args = parser.parse_args()
    args.output.write_text(encode(asyncio.run(export(args.data, Path.cwd()))))


if __name__ == "__main__":
    main()
