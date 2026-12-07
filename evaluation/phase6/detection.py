"""Freeze on independent validation runs and replay detector policies on test runs."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from backend.app.detection import DetectionConfig, Features, statistical_score
from backend.app.telemetry import Service
from backend.app.model import Forest
from evaluation.evaluate import divide
from evaluation.experiment import Example, Run, featurize, load_runs
from evaluation.train import calibrate


@dataclass(frozen=True)
class Variant:
    name: str
    per_service: bool = False
    selected_features: bool = False
    robust: bool = False
    history: int = 4
    contamination: float | None = None
    steady_only: bool = False


VARIANTS = (
    Variant("shared"),
    Variant("shared-steady-only", steady_only=True),
    Variant("per-service", per_service=True),
    Variant("no-traffic-features", selected_features=True),
    Variant("robust-clipped", robust=True),
    Variant("short-history", history=2),
    Variant("combined", per_service=True, selected_features=True, history=2, robust=True),
    Variant("contamination-01", contamination=0.01),
    Variant("contamination-05", contamination=0.05),
    Variant("contamination-10", contamination=0.10),
)


def mask(run: Run) -> Run:
    gap = run.manifest.replay_gap
    if gap is None:
        return run
    return Run(run.manifest, [
        point.model_copy(update={"requests_per_second": None, "error_ratio": None, "p95_ms": None})
        if point.service == "inventory" and gap[0] <= point.timestamp < gap[1] else point
        for point in run.observations
    ])


class Candidate:
    def __init__(self, variant: Variant, training: dict[str, list[Example]], seed: int):
        self.variant = variant
        self.columns = [1, 2, *range(7, 15)] if variant.selected_features else list(range(15))
        vectors = defaultdict(list)
        for examples in training.values():
            for row in examples:
                if row.features is not None:
                    vectors[self.key(row.observation.service)].append(row.features.vector)
        self.models = {}
        for key, rows in vectors.items():
            matrix = np.array(rows)[:, self.columns]
            scaler = RobustScaler().fit(matrix) if variant.robust else None
            if scaler is not None:
                matrix = scaler.transform(matrix).clip(-8, 8)
            estimator = IsolationForest(n_estimators=64, max_samples=min(128, len(rows)),
                                        contamination=variant.contamination or "auto",
                                        random_state=seed, n_jobs=1).fit(matrix)
            self.models[key] = (estimator, scaler)

    def key(self, service: Service) -> str:
        return service if self.variant.per_service else "shared"

    def score(self, service: Service, features: Features) -> float:
        estimator, scaler = self.models[self.key(service)]
        matrix = np.array([features.vector])[:, self.columns]
        if scaler is not None:
            matrix = scaler.transform(matrix).clip(-8, 8)
        return float(-estimator.score_samples(matrix)[0])

    def thresholds(self, validation_scores) -> dict[str, float]:
        if self.variant.contamination is not None:
            return {key: -float(model.offset_) for key, (model, _) in self.models.items()}
        samples = defaultdict(list)
        for rows in validation_scores.values():
            for row, score, _ in rows:
                if score is not None and row.label is not None:
                    samples[self.key(row.observation.service)].append((score, row.label))
        return {key: calibrate(values) for key, values in samples.items()}


def score_rows(examples, scorer):
    output = {}
    for name, rows in examples.items():
        scores = []
        for row in rows:
            started = perf_counter_ns()
            score = scorer(row.observation, row.features) if row.features is not None else None
            elapsed = (perf_counter_ns() - started) / 1e6 if score is not None else None
            scores.append((row, score, elapsed))
        output[name] = scores
    return output


def evaluate(runs, scores, key, thresholds, confirm, recovery, eligible):
    confusion = Counter(tp=0, fp=0, tn=0, fn=0)
    alerts, delays, inference, healthy_alert_runs = [], [], [], 0
    fault_runs = sum(run.manifest.fault_onset is not None for run in runs)
    for run in runs:
        manifest = run.manifest
        state = defaultdict(lambda: (False, 0, 0))
        delay = None
        healthy_alerts = 0
        for row, score, duration in scores[manifest.run]:
            point = row.observation
            service = point.service
            active, anomalous, normal = state[service]
            if score is None:
                state[service] = active, 0, 0
                continue
            inference.append(duration)
            high = score >= thresholds[key(service)]
            anomalous = anomalous + 1 if high else 0
            normal = normal + 1 if not high else 0
            if active and normal >= recovery:
                active = False
            elif not active and anomalous >= confirm:
                active = True
                in_fault = (
                    manifest.fault_onset is not None and service in manifest.affected_services
                    and manifest.fault_onset[1] <= point.timestamp < manifest.fault_reset[0]
                )
                alerts.append({"run": manifest.run, "service": service, "at": point.timestamp.isoformat(),
                               "during_fault": in_fault})
                healthy_alerts += row.label is False
                if in_fault and delay is None:
                    delay = (point.timestamp - manifest.fault_onset[1]).total_seconds()
            state[service] = active, anomalous, normal
            if row.label is not None and (service, point.timestamp) in eligible:
                confusion["tp" if active else "fn"] += row.label
                confusion["fp" if active else "tn"] += not row.label
        if delay is not None:
            delays.append(delay)
        healthy_alert_runs += manifest.fault_onset is None and healthy_alerts > 0
    tp, fp, tn, fn = (confusion[k] for k in ("tp", "fp", "tn", "fn"))
    return {
        "confusion": dict(confusion), "precision": divide(tp, tp + fp), "recall": divide(tp, tp + fn),
        "f1": divide(2 * tp, 2 * tp + fp + fn), "false_positive_rate": divide(fp, fp + tn),
        "fault_runs": fault_runs, "detected_runs": len(delays), "incident_detection_rate": divide(len(delays), fault_runs),
        "detection_delays_seconds": delays,
        "median_detection_delay_seconds": float(np.median(delays)) if delays else None,
        "healthy_control_runs_with_alerts": healthy_alert_runs,
        "inference_count": len(inference),
        "inference_p50_ms": float(np.median(inference)) if inference else None,
        "inference_p95_ms": float(np.percentile(inference, 95)) if inference else None,
        "alert_openings": alerts,
    }


def features(runs, history):
    return featurize([mask(run) for run in runs], DetectionConfig(history_points=history))


def common_eligibility(examples):
    return {(row.observation.service, row.observation.timestamp)
            for rows in examples.values() for row in rows if row.features is not None}


def digest(data, splits):
    files = sorted(path for folder in ("ground_truth", "telemetry")
                   for split in splits for path in (data / folder).glob(f"{split}-*") if path.suffix != ".tmp")
    return {str(path.relative_to(data)): sha256(path.read_bytes()).hexdigest()
            for path in [data / "protocol.json", *files]}


def load_complete_runs(data: Path, splits: tuple[str, ...]):
    protocol = json.loads((data / "protocol.json").read_text())
    if protocol["version"] != "6a-v1":
        raise ValueError("Unsupported collection protocol")
    runs = load_runs(data, splits, allow_healthy_controls=True)
    for split, items in runs.items():
        expected = {plan["run"] for plan in protocol["plans"] if plan["run"].startswith(f"{split}-")}
        observed = {run.manifest.run for run in items}
        if expected != observed or len(observed) != len(items):
            raise ValueError(f"Incomplete or unexpected {split} run IDs")
    return runs


def training_runs(data: Path, runs: list[Run], variant: Variant) -> list[Run]:
    if not variant.steady_only:
        return runs
    protocol = json.loads((data / "protocol.json").read_text())
    steady = {plan["run"] for plan in protocol["plans"] if plan.get("workload") == "steady"}
    return [run for run in runs if run.manifest.run in steady]


def freeze(data: Path, output: Path, seed: int):
    runs = load_complete_runs(data, ("train", "validation"))
    baseline, _ = features(runs["validation"], 4)
    eligible = common_eligibility(baseline)
    trials = []
    for variant in VARIANTS:
        fitting_runs = training_runs(data, runs["train"], variant)
        if not fitting_runs:
            continue
        training, stats = features(fitting_runs, variant.history)
        validation, _ = features(runs["validation"], variant.history)
        candidate = Candidate(variant, training, seed)
        scores = score_rows(validation, lambda point, vector: candidate.score(point.service, vector))
        thresholds = candidate.thresholds(scores)
        for confirm, recovery in ((1, 1), (2, 3), (3, 3), (2, 5)):
            result = evaluate(runs["validation"], scores, candidate.key, thresholds, confirm, recovery, eligible)
            trials.append({"variant": asdict(variant), "thresholds": thresholds, "confirm": confirm,
                           "recovery": recovery, "training_stats": stats.model_dump(), "metrics": result})
    selected = max(trials, key=lambda trial: (
        trial["metrics"]["detected_runs"], trial["metrics"]["f1"],
        -trial["metrics"]["false_positive_rate"],
    ))
    frozen = {"version": "6a-v1", "sklearn": sklearn_version, "seed": seed, "selected": selected,
              "development_inputs": digest(data, ("train", "validation")), "trials": trials}
    with output.open("x") as stream:
        json.dump(frozen, stream, indent=2)
    print(f"Frozen {selected['variant']['name']} ({selected['confirm']}/{selected['recovery']})", flush=True)


def test(data: Path, output: Path, freeze_path: Path, legacy: Path):
    frozen = json.loads(freeze_path.read_text())
    if frozen["sklearn"] != sklearn_version or frozen["development_inputs"] != digest(data, ("train", "validation")):
        raise ValueError("Frozen benchmark environment or development inputs changed")
    runs = load_complete_runs(data, ("train", "validation", "test"))
    selected = frozen["selected"]
    variant = Variant(**selected["variant"])
    training, _ = features(training_runs(data, runs["train"], variant), variant.history)
    candidate = Candidate(variant, training, frozen["seed"])
    baseline, _ = features(runs["test"], 4)
    eligible = common_eligibility(baseline)
    improved, _ = features(runs["test"], variant.history)
    def shared(_service: Service) -> str:
        return "shared"

    config = DetectionConfig()
    forest = Forest.load(legacy, config.history_points)
    threshold = score_rows(baseline, lambda point, vector: statistical_score(
        "threshold", point, vector, config).score)
    original = score_rows(baseline, lambda _point, vector: forest.raw_score(vector))
    methodology = [
        ("threshold", threshold, shared, {"shared": 1}, config.confirm_samples, config.recovery_samples),
        ("original_forest", original, shared, {"shared": forest.metadata.threshold}, 2, 3),
        ("selected_forest", score_rows(improved, lambda point, vector: candidate.score(point.service, vector)),
         candidate.key, selected["thresholds"],
         selected["confirm"], selected["recovery"]),
    ]
    report = {
        "version": "6a-v1", "dataset": data.name, "source": "local_simulated_demo_prometheus",
        "original_model_version": forest.metadata.version, "selected": selected,
        "freeze_sha256": sha256(freeze_path.read_bytes()).hexdigest(),
        "inputs": digest(data, ("train", "validation", "test")),
        "splits": {split: features(items, 4)[1].model_dump() for split, items in runs.items()},
        "methods": {name: evaluate(runs["test"], scores, group, limits, confirm, recovery, eligible)
                    for name, scores, group, limits, confirm, recovery in methodology},
    }
    with output.open("x") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({name: {k: v for k, v in results.items() if k != "alert_openings"}
                      for name, results in report["methods"].items()}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "test"))
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--freeze", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--legacy", type=Path, default=Path(".incidentiq/artifacts"))
    parser.add_argument("--seed", type=int, default=642)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.data, args.freeze, args.seed)
    elif args.report:
        test(args.data, args.report, args.freeze, args.legacy)
    else:
        parser.error("test requires --report")


if __name__ == "__main__":
    main()
