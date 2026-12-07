"""Fit on healthy windows and calibrate the alert threshold on validation runs."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from math import nextafter
from pathlib import Path

from sklearn import __version__ as sklearn_version
from sklearn.ensemble import IsolationForest

from backend.app.detection import DetectionConfig
from backend.app.model import Forest, ModelMetadata
from evaluation.experiment import featurize, load_runs


def calibrate(labeled_scores: list[tuple[float, bool]]) -> float:
    if {label for _, label in labeled_scores} != {True, False}:
        raise ValueError("Calibration requires both healthy and fault windows")
    candidates = {score for score, _ in labeled_scores}
    candidates.add(nextafter(max(candidates), float("inf")))

    def objective(threshold: float) -> tuple[float, int, float]:
        tp = sum(label and score >= threshold for score, label in labeled_scores)
        fp = sum(not label and score >= threshold for score, label in labeled_scores)
        fn = sum(label and score < threshold for score, label in labeled_scores)
        f1 = (2 * tp) / (2 * tp + fp + fn)
        return f1, -fp, threshold

    return max(candidates, key=objective)


def train(data: Path, artifacts: Path, config: DetectionConfig, seed: int, n_estimators: int, max_samples: int) -> Forest:
    runs = load_runs(data, ("train", "validation"))
    training, training_stats = featurize(runs["train"], config)
    validation, validation_stats = featurize(runs["validation"], config)
    vectors = [row.features.vector for run in training.values() for row in run if row.features]
    if len(vectors) < 30 or min(validation_stats.eligible_fault, validation_stats.eligible_healthy) < 5:
        raise ValueError("Need at least 30 healthy training vectors and five examples of each validation class")
    actual_max_samples = min(max_samples, len(vectors))
    estimator = IsolationForest(n_estimators=n_estimators, max_samples=actual_max_samples, random_state=seed, n_jobs=1)
    estimator.fit(vectors)
    calibration = [
        (row.features.vector, row.label) for run in validation.values() for row in run
        if row.features is not None and row.label is not None
    ]
    threshold = calibrate([
        (float(-score), label)
        for score, (_, label) in zip(estimator.score_samples([vector for vector, _ in calibration]), calibration, strict=True)
    ])
    signature = sha256(repr((vectors, calibration, seed, n_estimators, actual_max_samples, threshold,
                            sklearn_version, config.history_points)).encode()).hexdigest()[:16]
    model = Forest(estimator, ModelMetadata(
        version=f"iforest-v1-{signature}", sklearn_version=sklearn_version, trained_at=datetime.now(timezone.utc),
        train_start=runs["train"][0].manifest.start, train_end=runs["train"][-1].manifest.end,
        validation_start=runs["validation"][0].manifest.start, validation_end=runs["validation"][-1].manifest.end,
        train_samples=len(vectors), calibration_samples=len(calibration), history_points=config.history_points,
        seed=seed, n_estimators=n_estimators, max_samples=actual_max_samples, threshold=threshold,
    ))
    model.save(artifacts)
    print(training_stats.model_dump_json())
    print(validation_stats.model_dump_json())
    print(model.metadata.model_dump_json())
    return model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, default=Path(".incidentiq/artifacts"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trees", type=int, default=64)
    parser.add_argument("--max-samples", type=int, default=128)
    parser.add_argument("--history-points", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.trees <= 256 or not 2 <= args.max_samples <= 4096 or not 0 <= args.seed < 2**32:
        parser.error("Supported limits: 1–256 trees, 2–4096 samples per tree, 32-bit unsigned seed")
    train(args.data, args.artifacts, DetectionConfig(history_points=args.history_points), args.seed, args.trees, args.max_samples)


if __name__ == "__main__":
    main()
