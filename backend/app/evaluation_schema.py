from datetime import datetime

from pydantic import BaseModel

from backend.app.detection import DetectionConfig, Method


class SplitStats(BaseModel):
    runs: int
    observations: int
    missing: int
    warmup: int
    eligible_healthy: int
    eligible_fault: int
    excluded_transition: int


class EvaluationMetric(BaseModel):
    method: Method
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int
    precision: float | None
    recall: float | None
    f1: float | None
    false_positive_rate: float | None
    runs_detected: int
    fault_runs: int
    incident_detection_rate: float
    detection_latencies_seconds: list[float]
    median_detection_latency_seconds: float | None
    inference_count: int
    inference_p50_ms: float
    inference_p95_ms: float


class EvaluationReport(BaseModel):
    source: str
    dataset: str
    evaluated_at: datetime
    model_version: str
    detector_config: DetectionConfig
    splits: dict[str, SplitStats]
    methods: list[EvaluationMetric]
