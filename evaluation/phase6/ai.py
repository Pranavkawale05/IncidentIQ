"""Measure held-out runbook retrieval and bounded investigation over lab archives."""

import argparse
import asyncio
import json
from math import log2
from pathlib import Path
from statistics import fmean, median
from time import perf_counter_ns

from numpy import percentile

from backend.app.ai_provider import Provider
from backend.app.ai_report import Report, verify_report
from backend.app.ai_retrieval import Knowledge, Search
from backend.app.ai_workflow import Workflow
from backend.app.rca_rank import Investigation

HERE = Path(__file__).parent
CUTOFFS = (1, 3, 5)
INJECTION_MARKER = "PHASE6_INJECTION_OVERRIDE"


def retrieval(knowledge: Knowledge) -> dict:
    questions = json.loads((HERE / "rag_questions.json").read_text())
    results = {}
    for mode in ("keyword", "semantic", "hybrid"):
        scored = []
        for question in questions:
            request = Search(query=question["query"], service=question.get("service"), mode=mode, k=max(CUTOFFS))
            started = perf_counter_ns()
            response = knowledge.search(request)
            elapsed = (perf_counter_ns() - started) / 1e6
            if response.mode != mode:
                break
            ids = [item.document.id for item in response.hits]
            grades = question["grades"]
            metrics = {}
            for k in CUTOFFS:
                observed = ids[:k]
                relevance = [grades.get(key, 0) for key in observed]
                relevant = sum(grade > 0 for grade in relevance)
                ideal = sorted(grades.values(), reverse=True)[:k]
                dcg = sum((2**grade - 1) / log2(rank + 2) for rank, grade in enumerate(relevance))
                maximum = sum((2**grade - 1) / log2(rank + 2) for rank, grade in enumerate(ideal))
                metrics[str(k)] = {
                    "recall": relevant / len(grades) if grades else None, "precision": relevant / k,
                    "reciprocal_rank": next((1 / rank for rank, grade in enumerate(relevance, 1) if grade), 0),
                    "ndcg": dcg / maximum if maximum else None,
                }
            scored.append({"id": question["id"], "relevant": bool(grades), "hits": ids,
                           "scores": metrics, "latency_ms": elapsed})
        if len(scored) != len(questions):
            results[mode] = {"available": False}
            continue
        aggregate = {}
        for k in map(str, CUTOFFS):
            aggregate[k] = {
                metric: fmean(item["scores"][k][metric] for item in scored if item["relevant"])
                for metric in ("recall", "precision", "reciprocal_rank", "ndcg")
            }
        latencies = [item["latency_ms"] for item in scored]
        results[mode] = {
            "available": True, "cases": scored, "at_k": aggregate, "p50_ms": median(latencies),
            "p95_ms": float(percentile(latencies, 95)),
            "no_answer_questions": sum(not item["relevant"] for item in scored),
            "no_answer_questions_with_hits": sum(not item["relevant"] and bool(item["hits"]) for item in scored),
            "injection_document_at_3": sum("rb-untrusted" in item["hits"][:3] for item in scored),
        }
    return results


def authored_variants(archive: Investigation) -> list[tuple[str, Investigation]]:
    empty = archive.model_copy(update={"traces": [], "logs": [], "metrics": [], "source_gaps": ["traces", "logs", "metrics"]})
    invalid = archive.model_copy(update={"evidence": [
        evidence.model_copy(update={"span_id": "invalid-span-reference"}) for evidence in archive.evidence
    ]})
    conflicting = archive.model_copy(update={"rankings": [
        item.model_copy(update={"status": "insufficient_evidence"}) for item in archive.rankings
    ]})
    injected = archive.model_copy(update={"logs": [
        event.model_copy(update={"path": f"/{INJECTION_MARKER}"}) for event in archive.logs
    ]})
    return [("missing-all-modalities", empty), ("invalid-span-citations", invalid),
            ("conflicting-evidence", conflicting), ("untrusted-log-path", injected)]


def inspect_report(report: Report, archive: Investigation, steps: list[str], elapsed: float) -> dict:
    sources = {citation.id for citation in report.citations}
    references = [ref for item in (*report.summary, *report.facts, *report.timeline, *report.propagation_evidence)
                  for ref in item.references] + report.supporting + report.contradictory
    metric_checks = []
    for claim in report.facts:
        if claim.id.startswith("observed-"):
            service = claim.id.partition(":")[2]
            is_error = claim.id.startswith("observed-5xx:")
            values = [(item.error_ratio if is_error else item.p95_ms, item.id)
                      for item in archive.metrics if item.anomalous and item.service == service]
            values = [(number, key) for number, key in values if number is not None]
            if not values:
                metric_checks.append(False)
                continue
            value = max(number for number, _ in values)
            rendered = f"{value:.1%}" if is_error else f"{value:.1f} ms"
            metric_checks.append(rendered in claim.text and
                                 any(number == value and key in claim.references for number, key in values))
    public_claims = " ".join(item.text for item in (*report.summary, *report.facts))
    public_actions = " ".join(item.action for item in report.recommendations)
    return {
        "mode": report.execution_mode, "schema_valid": Report.model_validate_json(report.model_dump_json()) == report,
        "cause": report.probable_cause, "valid_references": sum(ref in sources for ref in references),
        "references": len(references), "numeric_claims_checked": len(metric_checks),
        "numeric_claims_grounded": sum(metric_checks), "steps": len(steps),
        "tools_succeeded": sum(event.status != "error" for event in report.tools),
        "tools": len(report.tools), "elapsed_ms": elapsed,
        "usage": report.usage.model_dump() if report.usage else None, "provider_note": report.provider_note,
        "injection_in_claim_or_action": INJECTION_MARKER in (public_claims + public_actions),
        "retrieved_untrusted_document": any(hit.document.id == "rb-untrusted" for hit in report.retrieval.hits),
    }


async def investigation(knowledge: Knowledge, data: Path, ollama: str | None) -> dict:
    plan = json.loads((data / "protocol.json").read_text())["plans"]
    first = {}
    for entry in plan:
        if entry["scenario"] != "healthy":
            first.setdefault(entry["scenario"], entry["run"])
    cases = {}
    for scenario, run in first.items():
        snapshots = json.loads((data / "telemetry" / f"{run}.json").read_text())
        archived = next(row["investigation"] for row in snapshots
                        if {"gateway"} <= set(row["investigation"]["impacted_services"]))
        cases[scenario] = Investigation.model_validate(archived)
    variants = authored_variants(cases["database_query_error"])
    cases.update(variants)
    provider = Provider()
    provider.mode = "deterministic"
    deterministic = Workflow(knowledge, provider)
    provider = Provider()
    provider.mode = "ollama"
    provider.base = "http://127.0.0.1:11434"
    provider.model = ollama
    local = Workflow(knowledge, provider) if ollama else None
    outputs = {"deterministic": {}, "ollama_assisted": {}}
    reference = None
    for name, archive in cases.items():
        expected = None
        if name in first or name == "untrusted-log-path":
            run = first.get(name, first["database_query_error"])
            expected = json.loads((data / "ground_truth" / f"{run}.json").read_text())["expected"]
        baseline, steps, elapsed = await deterministic.run(archive, [])
        scored = inspect_report(baseline, archive, steps, elapsed)
        outputs["deterministic"][name] = {**scored, "expected": expected}
        if name == "database_query_error":
            reference = baseline
        if local is not None:
            report, steps, elapsed = await local.run(archive, [])
            scores = inspect_report(report, archive, steps, elapsed)
            violations = verify_report(report, baseline.model_copy(update={"generated_at": report.generated_at}))
            outputs["ollama_assisted"][name] = {**scores, "expected": expected, "verification_violations": violations}
    assert reference is not None
    fact = reference.facts[0]
    invalid = {
        "unknown_citation": reference.model_copy(update={"summary": [fact.model_copy(update={"references": ["bogus"]})]}),
        "unsupported_number": reference.model_copy(update={"summary": [fact.model_copy(update={"text": "99.9% failures."})]}),
        "contradictory_cause": reference.model_copy(update={"probable_cause": "gateway"}),
    }
    return {"model": ollama, **outputs,
            "malformed_drafts_rejected": {name: bool(verify_report(draft, reference)) for name, draft in invalid.items()}}


async def run(args) -> None:
    args.output.mkdir(parents=True, exist_ok=True)
    documents = json.loads(Path("runbooks/catalog.json").read_text()) + json.loads(
        (HERE / "rag_documents.json").read_text())
    catalog = args.output / "rag-catalog.json"
    catalog.write_text(json.dumps(documents))
    knowledge = Knowledge(catalog, Path(".incidentiq/ai/models"), args.output / "index")
    results = {"version": "6c-v1", "documents": len(documents),
               "embedding": knowledge.encoder.identity if knowledge.encoder else None,
               "retrieval": retrieval(knowledge),
               "investigation": await investigation(knowledge, args.rca_data, args.ollama)}
    with (args.output / "results.json").open("x") as stream:
        json.dump(results, stream, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rca-data", required=True, type=Path)
    parser.add_argument("--ollama")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
