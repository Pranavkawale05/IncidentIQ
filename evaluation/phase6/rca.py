"""Replay RCA evidence ablations and score the first attribution per independent trial."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from numpy import percentile

from backend.app.rca_graph import NODES
from backend.app.rca_rank import METHODS, Investigation, Ranking, rank
from evaluation.rca_evaluate import verify_replay

ABLATIONS = ("no_local_origin", "no_timing", "no_dependencies", "no_logs", "no_traces", "no_metrics")
COMPARISONS = (*METHODS, *ABLATIONS)
HTTP_CANDIDATES = frozenset(NODES) - {"postgres"}


def replay(investigation: Investigation, mode: str) -> tuple[list[Ranking], float]:
    traces, metrics, logs = investigation.traces, investigation.metrics, investigation.logs
    config = investigation.ranking_config
    if mode == "no_local_origin":
        traces = [
            trace.model_copy(update={"spans": [span.model_copy(update={"local": False}) for span in trace.spans]})
            for trace in traces
        ]
    elif mode == "no_timing":
        config = config.model_copy(update={"timing_weight": 0})
    elif mode == "no_logs":
        logs = []
    elif mode == "no_traces":
        traces = []
    elif mode == "no_metrics":
        metrics = []
    started = perf_counter_ns()
    rankings, _ = rank(traces, metrics, investigation.incidents, logs, config,
                       dependency_evidence=mode != "no_dependencies")
    return rankings, (perf_counter_ns() - started) / 1e6


def first_ranked(snapshots, method, candidate_set):
    for captured_at, rankings in snapshots:
        ranking = next(item for item in rankings if item.method == method)
        if ranking.status == "ranked":
            candidates = [candidate.service for candidate in ranking.candidates
                          if candidate.service in candidate_set and candidate.score > 0]
            if candidates:
                return captured_at, candidates
    return None, []


def score(trials, timings, candidate_set):
    report = {}
    for method in COMPARISONS:
        cases = []
        control_attributions = 0
        for run, streams in trials:
            expected = run["expected"]
            if expected is not None and expected not in candidate_set:
                continue
            baseline = method if method in METHODS else "hybrid"
            recorded = streams["full" if method in METHODS else method]
            captured_at, candidates = first_ranked(recorded, baseline, candidate_set)
            if expected is None:
                control_attributions += bool(candidates)
                continue
            position = candidates.index(expected) + 1 if expected in candidates else None
            latency = ((captured_at - datetime.fromisoformat(run["activated_at"])).total_seconds()
                       if position == 1 else None)
            cases.append({"run": run["run"], "scenario": run["scenario"], "expected": expected,
                          "rank": position, "candidates": candidates, "correct_top1_delay_seconds": latency})
        count = len(cases)
        if count == 0:
            raise ValueError("No eligible held-out fault trials")
        top1 = sum(item["rank"] == 1 for item in cases)
        covered = sum(bool(item["candidates"]) for item in cases)
        delays = [item["correct_top1_delay_seconds"] for item in cases if item["rank"] == 1]
        times = timings["full" if method in METHODS else method]
        report[method] = {
            "faults": count, "top1": top1 / count,
            "top3": sum(item["rank"] is not None and item["rank"] <= 3 for item in cases) / count,
            "mrr": sum(1 / item["rank"] for item in cases if item["rank"]) / count,
            "coverage": covered / count, "attribution_errors": covered - top1,
            "abstention_rate": (count - covered) / count,
            "median_correct_top1_delay_seconds": median(delays) if delays else None,
            "healthy_controls_with_attribution": control_attributions,
            "pipeline_replay_p50_ms": median(times) if times else None,
            "pipeline_replay_p95_ms": float(percentile(times, 95)) if times else None,
            "cases": cases,
        }
    return report


def evaluate(directory: Path, historical: bool = False) -> dict:
    protocol = json.loads((directory / "protocol.json").read_text())
    manifests = [json.loads(path.read_text()) for path in sorted((directory / "ground_truth").glob("*.json"))]
    if historical:
        manifests = [run for run in manifests if run["split"] == "test"]
    elif protocol.get("version") != "6b-v1" or [run["run"] for run in manifests] != [
        plan["run"] for plan in protocol["plans"]
    ]:
        raise ValueError("Incomplete Phase 6 RCA experiment")
    for first, second in zip(manifests, manifests[1:]):
        if datetime.fromisoformat(second["started_at"]) <= datetime.fromisoformat(first["ended_at"]):
            raise ValueError("Overlapping RCA trials")
        if first["reset_at"] and (datetime.fromisoformat(second["started_at"]) -
                                 datetime.fromisoformat(first["reset_at"])).total_seconds() < 55:
            raise ValueError("RCA trials share an evidence lookback")
    trials = []
    timings = {mode: [] for mode in ("full", *ABLATIONS)}
    for run in manifests:
        snapshots = json.loads((directory / "telemetry" / f"{run['run']}.json").read_text())
        streams = {mode: [] for mode in timings}
        for item in sorted(snapshots, key=lambda row: row["captured_at"]):
            investigation = Investigation.model_validate(item["investigation"])
            if item["investigation"]["ranking_config"] != protocol["ranking_config"]:
                raise ValueError("Ranking configuration changed between captured snapshots")
            verify_replay(item["investigation"])
            if "gateway" not in investigation.impacted_services:
                continue
            captured_at = datetime.fromisoformat(item["captured_at"])
            for mode in timings:
                rankings, duration = replay(investigation, mode)
                timings[mode].append(duration)
                streams[mode].append((captured_at, rankings))
        trials.append((run, streams))
    return {
        "version": "6b-v1", "source": directory.name, "historical": historical,
        "healthy_controls": sum(run["expected"] is None for run in manifests),
        "snapshot_count": len(timings["full"]),
        "all_services": score(trials, timings, frozenset(NODES)),
        "http_only": score(trials, timings, HTTP_CANDIDATES),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--historical", action="store_true")
    args = parser.parse_args()
    report = evaluate(args.data, args.historical)
    with args.report.open("x") as stream:
        json.dump(report, stream, indent=2)


if __name__ == "__main__":
    main()
