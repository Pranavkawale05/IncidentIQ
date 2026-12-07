"""Browser-facing lab metadata is read-only and omits the injected scenario."""

from fastapi.testclient import TestClient

from lab.service import create_app


def test_lab_status_reveals_no_scenario_or_fault_controls():
    with TestClient(create_app("inventory", demo_mode=True)) as client:
        assert client.get("/internal/demo-status").json() == {
            "demo_enabled": True, "active": False, "remaining_seconds": 0,
        }
        headers = {"X-IncidentIQ-Demo": "1"}
        payload = {"scenario": "inventory_error", "duration_seconds": 20}
        assert client.post("/lab/fault", json=payload, headers={**headers, "Origin": "http://127.0.0.1:5173"}).status_code == 403
        assert client.post("/lab/fault", json=payload, headers=headers).status_code == 200
        status = client.get("/internal/demo-status").json()
        assert status["active"] and 0 < status["remaining_seconds"] <= 20
        assert set(status) == {"demo_enabled", "active", "remaining_seconds"}
        assert client.post("/lab/reset", headers=headers).status_code == 200


def test_demo_disabled_by_default():
    with TestClient(create_app("gateway")) as client:
        assert client.get("/internal/demo-status").json() == {
            "demo_enabled": False, "active": False, "remaining_seconds": 0,
        }
        assert client.post("/lab/fault", json={"scenario": "gateway_error", "duration_seconds": 20}).status_code == 404
