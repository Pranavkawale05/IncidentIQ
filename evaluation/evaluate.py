"""Compare frozen detectors on independent held-out local fault runs."""

import argparse
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter_ns

from numpy import percentile

from backend.app.detection import METHODS, DetectionConfig, Method, Score, statistical_score
from backend.app.evaluation_schema import EvaluationMetric, EvaluationReport
from backend.app.incidents import confirmed_tail
from backend.app.model import Forest
from evaluation.experiment import Example, Manifest, featurize, load_runs


def divide(num: int, den: int) -> float | None:
    return num / den if den else None


def onset_latency(
    manifest: Manifest, predictions: list[tuple[Example, Score]], config: DetectionConfig,
) -> float | None:
    assert manifest.fault_onset and manifest.fault_reset
    onset = manifest.fault_onset[1]
    deadline = manifest.fault_reset[1] + timedelta(seconds=manifest.lookback_seconds)
    tails = defaultdict(lambda: deque(maxlen=max(config.confirm_samples, config.recovery_samples)))
    active = set()
    for example, score in predictions:
        stamp = example.observation.timestamp
        service = example.observation.service
        tail = tails[service]
        tail.append((int(stamp.timestamp()), score.state))
        if service in active:
            if confirmed_tail(list(tail), config.recovery_samples, "normal"):
                active.remove(service)
        elif confirmed_tail(list(tail), config.confirm_samples, "anomalous"):
            if service in manifest.affected_services and onset <= stamp <= deadline:
                return (stamp - onset).total_seconds()
            active.add(service)
    return None


def evaluate_method(method: Method, test, examples, forest: Forest, config: DetectionConfig) -> EvaluationMetric:
    tp = fp = tn = fn = 0
    durations = []
    latencies = []
    for run in test:
        predictions = []
        for row in examples[run.manifest.run]:
            if row.features is None:
                predictions.append((row, Score(method=method, state="insufficient_data")))
                continue
            started = perf_counter_ns()
            score = (forest.score(row.features) if method == "isolation_forest"
                     else statistical_score(method, row.observation, row.features, config))
            durations.append((perf_counter_ns() - started) / 1_000_000)
            predictions.append((row, score))
            if row.label is None:
                continue
            anomalous = score.state == "anomalous"
            tp += row.label and anomalous
            fp += not row.label and anomalous
            tn += not row.label and not anomalous
            fn += row.label and not anomalous
        latency = onset_latency(run.manifest, predictions, config)
        if latency is not None:
            latencies.append(latency)
    return EvaluationMetric(
        method=method, true_positive=tp, false_positive=fp, true_negative=tn, false_negative=fn,
        precision=divide(tp, tp + fp), recall=divide(tp, tp + fn), f1=divide(2 * tp, 2 * tp + fp + fn),
        false_positive_rate=divide(fp, fp + tn), runs_detected=len(latencies), fault_runs=len(test),
        incident_detection_rate=len(latencies) / len(test), detection_latencies_seconds=latencies,
        median_detection_latency_seconds=float(percentile(latencies, 50)) if latencies else None,
        inference_count=len(durations), inference_p50_ms=float(percentile(durations, 50)),
        inference_p95_ms=float(percentile(durations, 95)),
    )


def run_evaluation(data: Path, artifacts: Path, config: DetectionConfig) -> EvaluationReport:
    forest = Forest.load(artifacts, config.history_points)
    runs = load_runs(data, ("train", "validation", "test"))
    metadata = forest.metadata
    if (metadata.train_start, metadata.train_end, metadata.validation_start, metadata.validation_end) != (
        runs["train"][0].manifest.start, runs["train"][-1].manifest.end,
        runs["validation"][0].manifest.start, runs["validation"][-1].manifest.end,
    ):
        raise ValueError("Model training and calibration periods do not match this experiment")
    transformed = {split: featurize(items, config) for split, items in runs.items()}
    examples, test_stats = transformed["test"]
    if min(test_stats.eligible_healthy, test_stats.eligible_fault) == 0:
        raise ValueError("Held-out scoring requires positive and negative observations")
    report = EvaluationReport(
        source="local_simulated_demo_prometheus", dataset=data.name, evaluated_at=datetime.now(timezone.utc),
        model_version=metadata.version, detector_config=config,
        splits={split: pair[1] for split, pair in transformed.items()},
        methods=[evaluate_method(method, runs["test"], examples, forest, config) for method in METHODS],
    )
    path = artifacts / "evaluation.json"
    staged = path.with_suffix(".tmp")
    staged.write_text(report.model_dump_json(indent=2) + "\n")
    staged.replace(path)
    print(report.model_dump_json(indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, default=Path(".incidentiq/artifacts"))
    parser.add_argument("--config", default="{}", help="DetectionConfig JSON overrides")
    args = parser.parse_args()
    run_evaluation(args.data, args.artifacts, DetectionConfig.model_validate_json(args.config))


if __name__ == "__main__":
    main()
