from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sklearn import __version__, ensemble

from backend.app.detection import (
    DetectionConfig, Observation, ScoredObservation, Score, feature_window, statistical_score,
)
from backend.app.incidents import Store
from backend.app.main import app
from backend.app.model import Forest, ModelMetadata
from backend.app.worker import Worker, observe
from evaluation.train import calibrate

NOW = datetime.fromtimestamp(int(datetime.now(timezone.utc).timestamp()) // 5 * 5, timezone.utc)
CONFIG = DetectionConfig()


def point(offset=0, rate=2.0, errors=0.0, latency=8.0):
    return Observation(
        service="inventory", timestamp=NOW + timedelta(seconds=offset),
        requests_per_second=rate, error_ratio=errors, p95_ms=latency,
    )


def past():
    return [point(offset) for offset in (-20, -15, -10, -5)]


def test_causal_feature_values_and_gap():
    state, features = feature_window(point(rate=2.5, errors=0.2, latency=18), past(), 4)
    assert state == "normal"
    assert features is not None
    assert features.vector == pytest.approx((
        2.5, 0.2, 18,
        2, 0, 0.1, 0.5,
        0, 0, 0.04, 0.2,
        8, 0, 2, 10,
    ))
    assert feature_window(point(), past()[1:], 4) == ("warmup", None)
    assert feature_window(point(), [point(-25), *past()[1:]], 4) == ("warmup", None)
    assert feature_window(point(errors=None), past(), 4) == ("insufficient_data", None)
    assert feature_window(point(), [*past()[:3], point(-5, errors=None)], 4) == ("insufficient_data", None)


def test_baselines_handle_constant_metrics_and_detect_real_changes():
    for method in ("threshold", "z_score", "ewma"):
        healthy = point()
        _, stable = feature_window(healthy, past(), 4)
        failed = point(errors=0.4, latency=190)
        _, shifted = feature_window(failed, past(), 4)
        assert stable is not None and shifted is not None
        normal = statistical_score(method, healthy, stable, CONFIG)
        alert = statistical_score(method, failed, shifted, CONFIG)
        assert normal.state == "normal"
        assert alert.state == "anomalous"
    assert calibrate([(0.2, False), (0.3, False), (0.6, True), (0.7, True)]) == 0.6
    with pytest.raises(ValueError):
        calibrate([(0.6, True)])


def test_isolation_forest_persistence_and_version_validation(tmp_path):
    vectors = [feature_window(point(rate=2 + i / 100), past(), 4)[1] for i in range(30)]
    assert all(vector is not None for vector in vectors)
    model = ensemble.IsolationForest(n_estimators=12, random_state=42)
    model.fit([vector.vector for vector in vectors])
    metadata = ModelMetadata(
        version="iforest-v1-demo-test", sklearn_version=__version__, trained_at=NOW,
        train_start=NOW, train_end=NOW, validation_start=NOW, validation_end=NOW,
        train_samples=30, calibration_samples=10, history_points=4,
        seed=42, n_estimators=12, max_samples=30, threshold=0.55,
    )
    forest = Forest(model, metadata)
    forest.save(tmp_path)
    loaded = Forest.load(tmp_path, 4)
    assert loaded.metadata == metadata
    assert loaded.score(vectors[0]) == forest.score(vectors[0])
    with pytest.raises(ValueError, match="incompatible"):
        Forest.load(tmp_path, 5)


def test_live_collection_rejects_misaligned_invalid_and_down_inputs():
    import asyncio

    async def collect():
        tick = int(NOW.timestamp())

        def mock(request):
            query = request.url.params["query"]
            assert request.url.params["time"] == str(tick)
            value = "0" if 'status="5xx"' in query else "1"
            if "histogram_quantile" in query:
                value = "NaN"
            return httpx.Response(200, json={"status": "success", "data": {"result": [
                {"metric": {"service": "inventory"}, "value": [tick, value]},
                {"metric": {"service": "orders"}, "value": [tick - 5, value]},
            ]}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            return {row.service: row for row in await observe(client, tick)}

    observations = asyncio.run(collect())
    assert observations["inventory"].error_ratio == 0
    assert observations["inventory"].p95_ms is None
    assert observations["gateway"].requests_per_second is None
    assert observations["orders"].error_ratio is None


def record(store, offset, state):
    evidence = point(offset, errors=None if state == "insufficient_data" else 0.4 if state == "anomalous" else 0)
    score = Score(method="threshold", state=state, score=None if state == "insufficient_data" else 4 if state == "anomalous" else 0,
                  threshold=1, model_version="v1")
    store.record([ScoredObservation(evidence=evidence, scores=[score])], CONFIG)


def test_incident_deduplication_persistence_and_recovery(tmp_path):
    path = tmp_path / "incidents.sqlite3"
    store = Store(path)
    record(store, -60, "anomalous")
    record(store, -60, "anomalous")
    assert store.list_incidents("active", 20) == []
    record(store, -50, "anomalous")  # Missing timestamp breaks confirmation.
    assert store.list_incidents("active", 20) == []
    record(store, -45, "anomalous")
    opened, = store.list_incidents("active", 20)
    assert opened.evidence.error_ratio == 0.4
    store = Store(path)
    record(store, -40, "anomalous")
    assert store.list_incidents("active", 20) == [opened]
    for offset, state in [(-35, "normal"), (-30, "insufficient_data"), (-25, "normal"), (-20, "normal")]:
        record(store, offset, state)
    assert store.list_incidents("active", 20) == [opened]
    record(store, -15, "normal")
    recovered, = store.list_incidents("recovered", 20)
    assert recovered.id == opened.id and recovered.recovered_at is not None
    assert store.list_incidents("active", 20) == []
    record(store, -10, "anomalous")
    record(store, -5, "anomalous")
    reopened, = store.list_incidents("active", 20)
    assert reopened.id != opened.id


def test_live_api_schema_and_readiness_without_model(tmp_path, monkeypatch):
    monkeypatch.delenv("INCIDENTIQ_STATE_DIR", raising=False)
    store = Store(tmp_path / "test.sqlite3")
    worker = Worker(store, CONFIG, tmp_path)
    worker.process([point()])
    with TestClient(app) as client:
        app.state.detection = worker
        models = client.get("/api/models")
        assert models.json()["model_status"] == "missing"
        current = client.get("/api/anomalies/current").json()
        assert current["services"][0]["scores"][0]["state"] == "warmup"
        assert client.get("/api/anomalies/history?service=external").status_code == 422
        assert client.get("/api/incidents?status=active").json() == []
        assert client.get("/api/evaluations").status_code == 404


def test_observation_validation_rejects_bad_timestamp_and_values():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="5-second UTC grid"):
        point(offset=1)
    with pytest.raises(ValidationError):
        point(errors=1.1)
    with pytest.raises(ValidationError):
        point(latency=float("inf"))


def test_retention_prunes_old_observations(tmp_path):
    store = Store(tmp_path / "retention.sqlite3")
    record(store, -90000, "normal")
    record(store, -5, "normal")
    latest, = store.history("inventory", 20)
    assert latest.evidence.timestamp == NOW - timedelta(seconds=5)


def test_experiment_label_excludes_uncertain_and_washout_windows():
    from evaluation.experiment import Manifest

    manifest = Manifest(
        run="test-fixture", split="test", source="local_simulated_demo_prometheus",
        step_seconds=5, lookback_seconds=30, start=NOW - timedelta(seconds=30),
        end=NOW + timedelta(seconds=60), affected_services=["inventory"],
        fault_onset=(NOW, NOW + timedelta(seconds=1)),
        fault_reset=(NOW + timedelta(seconds=20), NOW + timedelta(seconds=21)),
    )
    assert manifest.label(point(-5)) is False
    assert manifest.label(point()) is None
    assert manifest.label(point(5)) is True
    assert manifest.label(point(20)) is None
    assert manifest.label(point(50)) is None
    assert manifest.label(point(55)) is False
