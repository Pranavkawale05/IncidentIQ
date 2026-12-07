"""Evaluate frozen live rankings captured from held-out localhost trials."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import median

METHODS = ("error_rate", "anomaly_score", "graph", "hybrid")


def verify_replay(snapshot: dict) -> None:
    from backend.app.rca_rank import Investigation, rank

    observed = Investigation.model_validate(snapshot)
    replayed, _ = rank(observed.traces, observed.metrics, observed.incidents, observed.logs, observed.ranking_config)

    def signature(rankings):
        return [
            (result.method, result.status, [(candidate.service, candidate.score) for candidate in result.candidates])
            for result in rankings
        ]

    if signature(replayed) != signature(observed.rankings):
        raise ValueError(f"Frozen score replay differs for {observed.id}")


def evaluate(directory: Path, replay: bool = False) -> dict:
    protocol = json.loads((directory / "protocol.json").read_text())
    runs = [json.loads(path.read_text()) for path in sorted((directory / "ground_truth").glob("*.json"))]
    order = {"development": 0, "validation": 1, "test": 2}
    if {run["split"] for run in runs} != order.keys():
        raise ValueError("Expected development, validation and test runs")
    for first, second in zip(runs, runs[1:]):
        if (order[first["split"]] > order[second["split"]] or first["ended_at"] >= second["started_at"]
                or (first["reset_at"] and (datetime.fromisoformat(second["started_at"])
                    - datetime.fromisoformat(first["reset_at"])).total_seconds() < 55)):
            raise ValueError("Trial order or washout interval invalid")
    results = {method: [] for method in METHODS}
    controls = {method: 0 for method in METHODS}
    for run in runs:
        snapshots = json.loads((directory / "telemetry" / f"{run['run']}.json").read_text())
        if any(item["investigation"]["ranking_config"] != protocol["ranking_config"] for item in snapshots):
            raise ValueError("Ranking config was not frozen across splits")
        if replay:
            for item in snapshots:
                verify_replay(item["investigation"])
        if run["split"] != "test":
            continue
        for method in METHODS:
            candidates, stamp = [], None
            for snapshot in sorted(snapshots, key=lambda item: item["captured_at"]):
                inquiry = snapshot["investigation"]
                if "gateway" not in inquiry["impacted_services"] and run["expected"]:
                    continue
                ranking = next(item for item in inquiry["rankings"] if item["method"] == method)
                if ranking["status"] == "ranked":
                    candidates = [candidate["service"] for candidate in ranking["candidates"]]
                    stamp = snapshot["captured_at"]
                    break
            if run["expected"] is None:
                controls[method] += bool(candidates)
                continue
            rank = candidates.index(run["expected"]) + 1 if run["expected"] in candidates else None
            latency = ((datetime.fromisoformat(stamp) - datetime.fromisoformat(run["activated_at"])).total_seconds()
                       if rank == 1 else None)
            results[method].append({
                "scenario": run["scenario"], "expected": run["expected"], "candidates": candidates,
                "rank": rank, "correct_top1_latency_seconds": latency,
            })
    report = {}
    for method, cases in results.items():
        if not cases:
            raise ValueError("No held-out fault trials")
        count = len(cases)
        top1 = sum(case["rank"] == 1 for case in cases)
        covered = sum(bool(case["candidates"]) for case in cases)
        latencies = [case["correct_top1_latency_seconds"] for case in cases
                     if case["correct_top1_latency_seconds"] is not None]
        report[method] = {
            "top1": top1 / count, "top3": sum(case["rank"] is not None and case["rank"] <= 3 for case in cases) / count,
            "mrr": sum(1 / case["rank"] for case in cases if case["rank"]) / count,
            "coverage": covered / count, "incorrect_attribution_rate": (covered - top1) / count,
            "insufficient_evidence_rate": (count - covered) / count,
            "median_correct_top1_latency_seconds": median(latencies) if latencies else None,
            "healthy_controls_with_attribution": controls[method], "cases": cases,
        }
    return {"split_counts": {split: sum(run["split"] == split for run in runs) for split in order},
            "healthy_controls": sum(run["expected"] is None for run in runs if run["split"] == "test"),
            "methods": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--verify-replay", action="store_true", help="Re-score saved evidence with the installed backend")
    args = parser.parse_args()
    report = evaluate(args.data, replay=args.verify_replay)
    (args.data / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
