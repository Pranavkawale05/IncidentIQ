import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from lab.faults import FaultState
from lab.service import create_app

CONTROL = {"X-IncidentIQ-Demo": "1"}
FAULT = {"scenario": "inventory_error", "duration_seconds": 15}


def test_fault_expiry_and_reset():
    now = 100.0
    state = FaultState(lambda: now)
    state.activate(10)
    now += 9.5
    assert state.remaining_seconds == 1
    now += 0.5
    assert not state.active
    state.activate(10)
    state.reset()
    assert not state.active


def test_fault_controls_disabled_by_default():
    with TestClient(create_app("inventory")) as client:
        assert client.post("/lab/fault", headers=CONTROL, json=FAULT).status_code == 404
        assert client.post("/lab/reset", headers=CONTROL).status_code == 404


@pytest.mark.parametrize("payload", [
    {**FAULT, "scenario": "unknown"},
    {**FAULT, "duration_seconds": 0},
    {**FAULT, "duration_seconds": 121},
    {**FAULT, "duration_seconds": "15"},
])
def test_fault_input_allowlist_and_duration(payload):
    with TestClient(create_app("inventory", demo_mode=True)) as client:
        assert client.post("/lab/fault", headers=CONTROL, json=payload).status_code == 422


def test_fault_changes_real_observations_and_correlates_with_incoming_trace(capsys):
    with TestClient(create_app("inventory", demo_mode=True)) as client:
        assert client.post("/lab/fault", json=FAULT).status_code == 403
        assert client.post("/lab/fault", headers={**CONTROL, "Origin": "http://example.test"},
                           json=FAULT).status_code == 403
        assert client.post("/lab/fault", headers=CONTROL, json=FAULT).json()["active"]
        trace_id = "0123456789abcdef0123456789abcdef"
        response = client.get("/stock", headers={"traceparent": f"00-{trace_id}-1234567890abcdef-01"})
        assert response.status_code == 503
        assert 'lab_http_requests_total{status="5xx"} 1.0' in client.get("/metrics").text
        entry, = client.get("/internal/logs").json()
        assert entry["status_code"] == 503
        assert entry["trace_id"] == trace_id
        assert re.fullmatch("[0-9a-f]{16}", entry["span_id"])
        assert json.loads(capsys.readouterr().out) == entry
        assert client.post("/lab/reset").status_code == 403
        assert client.post("/lab/reset", headers=CONTROL).json() == {"active": False}


@pytest.fixture
def api():
    with TestClient(app) as client:
        yield client


def mock_source(handler):
    app.state.client._transport = httpx.MockTransport(handler)


def test_health_and_input_validation(api):
    assert api.get("/health").json() == {"status": "ok", "service": "incidentiq"}
    assert api.get("/api/logs?service=postgres").status_code == 422
    assert api.get("/api/traces?limit=11").status_code == 422


def test_metrics_keep_missing_samples_distinct_from_measured_zero(api):
    def handler(request):
        assert request.url.host == "prometheus"
        if request.url.path.endswith("query_range"):
            assert request.url.params["step"] == "5"
            row = {"values": [[100, "0"], [105, "NaN"]]}
        else:
            row = {"value": [100, "1"]}
        return httpx.Response(200, json={
            "status": "success", "data": {"result": [{"metric": {"service": "gateway"}, **row}]},
        })

    mock_source(handler)
    result = api.get("/api/metrics")
    assert result.status_code == 200
    gateway, orders, _ = result.json()["services"]
    assert gateway["scrape_up"] is True
    assert [sample["value"] for sample in gateway["error_ratio"]] == [0, None]
    assert orders["scrape_up"] is None
    assert orders["error_ratio"] == []


@pytest.mark.parametrize("path", ["/api/services", "/api/metrics", "/api/logs", "/api/traces"])
def test_telemetry_source_error_is_explicit(api, path):
    mock_source(lambda request: httpx.Response(500))
    assert api.get(path).status_code == 503
