"""Isolation Forest scoring and a version-checked local artifact format."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from joblib import dump, load
from pydantic import BaseModel, Field
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import IsolationForest

from backend.app.detection import FEATURE_NAMES, FEATURE_VERSION, STEP_SECONDS, Features, Score, score_value


class ModelMetadata(BaseModel):
    method: Literal["isolation_forest"] = "isolation_forest"
    version: str
    feature_version: str = FEATURE_VERSION
    feature_names: tuple[str, ...] = FEATURE_NAMES
    sklearn_version: str
    trained_at: datetime
    train_start: datetime
    train_end: datetime
    validation_start: datetime
    validation_end: datetime
    train_samples: int
    calibration_samples: int
    step_seconds: int = STEP_SECONDS
    history_points: int
    seed: int
    n_estimators: int
    max_samples: int
    threshold: float = Field(allow_inf_nan=False)


class Forest:
    def __init__(self, estimator: IsolationForest, metadata: ModelMetadata):
        self.estimator = estimator
        self.metadata = metadata

    def raw_score(self, features: Features) -> float:
        # sklearn assigns smaller scores to outliers. All IncidentIQ scores increase with anomaly.
        return float(-self.estimator.score_samples([features.vector])[0])

    def score(self, features: Features) -> Score:
        return score_value("isolation_forest", self.raw_score(features), self.metadata.threshold, self.metadata.version)

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        # Publish metadata last. The immutable versioned artifact is already complete when readers see it.
        artifact = directory / f"{self.metadata.version}.joblib"
        staging = artifact.with_suffix(".tmp")
        dump(self.estimator, staging, compress=3)
        staging.replace(artifact)
        metadata = directory / "model.json"
        pending = metadata.with_suffix(".tmp")
        pending.write_text(self.metadata.model_dump_json(indent=2) + "\n")
        pending.replace(metadata)

    @classmethod
    def load(cls, directory: Path, history_points: int) -> "Forest":
        metadata = ModelMetadata.model_validate_json((directory / "model.json").read_text())
        if (metadata.feature_version, metadata.feature_names, metadata.step_seconds,
                metadata.history_points, metadata.sklearn_version) != (
                    FEATURE_VERSION, FEATURE_NAMES, STEP_SECONDS, history_points, sklearn_version):
            raise ValueError("Isolation Forest artifact is incompatible with the running feature configuration")
        if not metadata.version.isascii() or not metadata.version.replace("-", "").isalnum():
            raise ValueError("Invalid model version")
        # The directory is an operator-provided, read-only mount of locally built artifacts.
        estimator = load(directory / f"{metadata.version}.joblib")
        if not isinstance(estimator, IsolationForest) or estimator.n_features_in_ != len(FEATURE_NAMES):
            raise ValueError("Invalid Isolation Forest artifact")
        return cls(estimator, metadata)
