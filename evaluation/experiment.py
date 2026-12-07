"""Read local experiment files, enforce split boundaries and derive causal features."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import AwareDatetime, BaseModel

from backend.app.detection import STEP_SECONDS, DetectionConfig, Features, Observation, feature_window
from backend.app.evaluation_schema import SplitStats
from backend.app.telemetry import SERVICES, Service


class Manifest(BaseModel):
    run: str
    split: str
    source: str
    step_seconds: int
    lookback_seconds: int
    start: AwareDatetime
    end: AwareDatetime
    affected_services: list[Service]
    fault_onset: tuple[AwareDatetime, AwareDatetime] | None
    fault_reset: tuple[AwareDatetime, AwareDatetime] | None
    replay_gap: tuple[AwareDatetime, AwareDatetime] | None = None

    def label(self, observation: Observation) -> bool | None:
        if self.fault_onset is None or self.fault_reset is None or observation.service not in self.affected_services:
            return False
        earliest_onset, latest_onset = self.fault_onset
        earliest_reset, latest_reset = self.fault_reset
        stamp = observation.timestamp
        if stamp < earliest_onset or stamp >= latest_reset + timedelta(seconds=self.lookback_seconds):
            return False
        if latest_onset <= stamp < earliest_reset:
            return True
        return None


@dataclass(frozen=True)
class Run:
    manifest: Manifest
    observations: list[Observation]


@dataclass(frozen=True)
class Example:
    observation: Observation
    features: Features | None
    label: bool | None


def load_runs(
    directory: Path, splits: tuple[str, ...], *, allow_healthy_controls: bool = False,
) -> dict[str, list[Run]]:
    manifests = [
        Manifest.model_validate_json(path.read_text())
        for split in splits for path in (directory / "ground_truth").glob(f"{split}-*.json")
    ]
    manifests.sort(key=lambda manifest: manifest.start)
    result: dict[str, list[Run]] = {split: [] for split in splits}
    previous = None
    order = {"train": 0, "validation": 1, "test": 2}
    for manifest in manifests:
        if (manifest.split not in result or manifest.source != "local_simulated_demo_prometheus"
                or manifest.step_seconds != STEP_SECONDS or manifest.lookback_seconds != 30
                or manifest.start > manifest.end or Path(manifest.run).name != manifest.run):
            raise ValueError("Invalid experiment provenance")
        if previous and (order[manifest.split] < order[previous.split]
                         or (manifest.start - previous.end).total_seconds() < manifest.lookback_seconds):
            raise ValueError("Runs are out of order or reuse Prometheus input windows")
        if manifest.split == "train":
            if manifest.fault_onset or manifest.fault_reset or manifest.affected_services:
                raise ValueError("Training runs must be healthy")
        elif allow_healthy_controls and not (manifest.fault_onset or manifest.fault_reset or manifest.affected_services):
            pass
        elif not (manifest.fault_onset and manifest.fault_reset and manifest.affected_services
                  and manifest.start <= manifest.fault_onset[0] <= manifest.fault_onset[1]
                  < manifest.fault_reset[0] <= manifest.fault_reset[1] < manifest.end):
            raise ValueError("Missing or invalid held-out fault timestamps")
        path = directory / "telemetry" / f"{manifest.run}.jsonl"
        rows = [Observation.model_validate(json.loads(line)) for line in path.read_text().splitlines()]
        count = int((manifest.end - manifest.start).total_seconds()) // STEP_SECONDS + 1
        keys = {(row.service, row.timestamp) for row in rows}
        if len(rows) != len(keys) or keys != {
            (service, manifest.start + timedelta(seconds=index * STEP_SECONDS))
            for index in range(count) for service in SERVICES
        }:
            raise ValueError(f"Incomplete or duplicate observations in {manifest.run}")
        if manifest.split == "train" and any(observation.error_ratio not in (None, 0) for observation in rows):
            raise ValueError("Training observations contain nonzero errors")
        result[manifest.split].append(Run(manifest, sorted(rows, key=lambda point: (point.timestamp, point.service))))
        previous = manifest
    if not all(result.values()):
        raise ValueError(f"Expected complete run manifests for {', '.join(splits)}")
    return result


def featurize(runs: list[Run], config: DetectionConfig) -> tuple[dict[str, list[Example]], SplitStats]:
    output = {}
    missing = warmup = healthy = fault = transition = observations = 0
    for run in runs:
        history: dict[Service, list[Observation]] = {service: [] for service in SERVICES}
        examples = []
        for point in run.observations:
            past = history[point.service]
            state, features = feature_window(point, past, config.history_points)
            label = run.manifest.label(point)
            examples.append(Example(point, features, label))
            past.append(point)
            del past[:-config.history_points]
            observations += 1
            if state == "insufficient_data":
                missing += 1
            elif state == "warmup":
                warmup += 1
            elif label is None:
                transition += 1
            elif label:
                fault += 1
            else:
                healthy += 1
        output[run.manifest.run] = examples
    return output, SplitStats(runs=len(runs), observations=observations, missing=missing, warmup=warmup,
                              eligible_healthy=healthy, eligible_fault=fault, excluded_transition=transition)
