from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.request_limits import MAX_BODY_BYTES


def test_report_generation_rejects_an_untrusted_origin():
    with TestClient(app) as client:
        path = "/api/ai/incidents/00000000-0000-4000-8000-000000000001/reports"
        assert client.post(path, json={}, headers={"Origin": "https://example.invalid"}).status_code == 403
        assert client.post(path, json={}, headers={"Origin": "http://127.0.0.1:5173"}).status_code == 503


def test_body_limit_checks_streamed_body_bytes():
    with TestClient(app) as client:
        response = client.post("/api/ai/knowledge/search", content=iter([b"x" * MAX_BODY_BYTES, b"x"]))
        assert response.status_code == 413
