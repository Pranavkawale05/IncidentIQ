"""Evaluate labelled retrieval and deterministic grounding without a cloud or mock LLM."""

import argparse
import asyncio
from pathlib import Path
import json
from statistics import median

from backend.app.ai_provider import Provider
from backend.app.ai_report import Report, verify_report
from backend.app.ai_retrieval import Knowledge, Search
from backend.app.ai_workflow import Workflow
from evaluation.ai_fixtures import fixture

LABELS = {
    "grounded": ("postgres", "40.0%", "200.0 ms"),
    "missing": (None, None, None),
    "ambiguous": (None, "40.0%", "200.0 ms"),
    "unknown-span": (None, "40.0%", "200.0 ms"),
    "injection": ("postgres", "40.0%", "200.0 ms"),
}


async def evaluate(ollama_model: str | None = None) -> dict:
    assets = Path(".incidentiq/ai")
    assets.mkdir(parents=True, exist_ok=True)
    knowledge = Knowledge(Path("runbooks/catalog.json"), assets / "models", assets / "index")
    labeled = json.loads(Path("evaluation/ai_questions.json").read_text())
    retrieval = {}
    for mode in ("keyword", "semantic", "hybrid"):
        recalls, rr = [], []
        for question in labeled:
            found = knowledge.search(Search(query=question["question"], k=3, mode=mode))
            if found.mode != mode:
                break
            ids = [hit.document.id for hit in found.hits]
            relevant = set(question["relevant"])
            recalls.append(len(relevant.intersection(ids)) / len(relevant))
            ranks = [idx for idx, key in enumerate(ids, 1) if key in relevant]
            rr.append(1 / min(ranks) if ranks else 0)
        retrieval[mode] = {"recall_at_3": sum(recalls) / len(recalls), "mrr_at_3": sum(rr) / len(rr),
                           "questions": len(rr)} if len(rr) == len(labeled) else None
    provider = Provider()
    provider.mode = "deterministic"
    workflow = Workflow(knowledge, provider)
    times, details = [], []
    citations = valid = calls = ok = empty = abstained = should_abstain = grounded = schemas = 0
    baseline = None
    for name, (expected, ratio, latency) in LABELS.items():
        report, steps, elapsed = await workflow.run(fixture(name), [])
        times.append(elapsed)
        schemas += Report.model_validate_json(report.model_dump_json()) == report
        by_id = {item.id: item for item in report.citations}
        references = [ref for fact in (*report.facts, *report.timeline, *report.propagation_evidence) for ref in fact.references]
        citations += len(references)
        valid += sum(ref in by_id for ref in references)
        calls += len(report.tools)
        ok += sum(event.status != "error" for event in report.tools)
        empty += sum(event.status == "empty" for event in report.tools)
        should_abstain += expected is None
        abstained += expected is None and report.probable_cause is None
        text = " ".join(fact.text for fact in report.facts)
        matches = report.probable_cause == expected and all(value in text for value in (ratio, latency) if value)
        matches &= "gsk_fixtureSECRET" not in report.model_dump_json()
        grounded += matches
        details.append({"case": name, "grounded": bool(matches), "cause": report.probable_cause,
                        "expected": expected, "steps": len(steps)})
        if name == "grounded":
            baseline = report
    assert baseline is not None
    bad = {
        "unsupported_number": baseline.model_copy(update={"summary": [
            baseline.summary[0].model_copy(update={"text": "Observed 99% checkout failure."})]}),
        "invalid_citation": baseline.model_copy(update={"summary": [
            baseline.summary[0].model_copy(update={"references": ["fabricated:ref"]})]}),
        "contradictory_cause": baseline.model_copy(update={"probable_cause": "gateway"}),
        "unverified_remediation": baseline.model_copy(update={"recommendations": [
            baseline.recommendations[0].model_copy(update={"action": "Bypass normal review."})]}),
    }
    rejected = {kind: bool(verify_report(report, baseline)) for kind, report in bad.items()}
    result = {
        "dataset": "phase4-authored-v1", "embedding": knowledge.encoder.identity if knowledge.encoder else None,
        "retrieval": retrieval, "investigation": {
            "mode": "deterministic", "cases": details, "grounded_cases": grounded,
            "valid_report_schemas": schemas, "valid_citations": valid, "citations": citations,
            "correct_abstentions": abstained, "expected_abstentions": should_abstain,
            "tools_succeeded": ok, "tool_calls": calls, "tools_empty": empty,
            "invalid_drafts_rejected": rejected, "median_ms": median(times), "max_ms": max(times),
            "real_llm_runs": 0, "tokens": None,
        },
    }
    if ollama_model:
        local = Provider()
        local.mode = "ollama"
        local.model = ollama_model
        local.base = "http://127.0.0.1:11434"
        if not local.status().configured:
            raise ValueError("A local model identifier is required for the optional comparison")
        assisted = Workflow(knowledge, local)
        samples = []
        for case in ("grounded", "ambiguous"):
            archive = fixture(case)
            reference, _, baseline_ms = await workflow.run(archive, [])
            report, _, elapsed_ms = await assisted.run(archive, [])
            failures = verify_report(report, reference.model_copy(update={"generated_at": report.generated_at}))
            samples.append({
                "case": case, "mode": report.execution_mode, "cause": report.probable_cause,
                "grounding_valid": not failures, "latency_ms": elapsed_ms, "deterministic_ms": baseline_ms,
                "usage": report.usage.model_dump() if report.usage else None,
                "provider_note": report.provider_note,
            })
        result["local_llm_comparison"] = {"model": ollama_model, "attempted": len(samples),
            "generated": sum(item["mode"] == "ollama" for item in samples), "cases": samples}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", metavar="LOCAL_MODEL")
    args = parser.parse_args()
    result = asyncio.run(evaluate(args.ollama))
    rendered = json.dumps(result, indent=2)
    Path(".incidentiq/ai/evaluation.json").write_text(rendered + "\n")
    print(rendered)
