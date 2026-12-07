import asyncio
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.ai_api import Manager
from backend.app.ai_provider import HighlightSelection, Provider, Usage
from backend.app.ai_report import Report, verify_report
from backend.app.ai_retrieval import Knowledge, Search
from backend.app.ai_tools import EvidenceQuery, ReadTools, redact
from backend.app.ai_workflow import Workflow
from backend.app.incidents import Store
from backend.app.main import app
from backend.app.rca_worker import Archive
from evaluation.ai_fixtures import INCIDENT, fixture

CATALOG = Path("runbooks/catalog.json")


@pytest.fixture
def knowledge(tmp_path):
    return Knowledge(CATALOG, tmp_path / "models", tmp_path / "index")


def test_keyword_fallback_and_metadata_filter(knowledge):
    result = knowledge.search(Search(query="PostgreSQL database query failure", service="postgres", tag="database"))
    assert result.mode == "keyword" and result.fallback
    assert [hit.document.id for hit in result.hits] == ["rb-postgres"]
    with pytest.raises(ValidationError):
        Search(query="database", service="unowned-host")


def test_real_index_persistence_when_assets_are_installed(tmp_path):
    models = Path(".incidentiq/ai/models")
    if not (models / "model.json").is_file():
        pytest.skip("Optional pinned MiniLM assets not installed")
    first = Knowledge(CATALOG, models, tmp_path)
    result = first.search(Search(query="database query failures"))
    assert result.mode == "hybrid" and result.hits
    index, = tmp_path.glob("*.faiss")
    written = index.stat().st_mtime_ns
    second = Knowledge(CATALOG, models, tmp_path)
    assert second.search(Search(query="database query failures")) == result
    assert index.stat().st_mtime_ns == written


def test_archive_tools_enforce_scope_and_allowlist():
    tools = ReadTools(fixture("grounded"), [])
    with pytest.raises(PermissionError):
        tools.read("shell", EvidenceQuery(incident_id=INCIDENT))
    with pytest.raises(PermissionError):
        tools.read("metrics", EvidenceQuery(incident_id=uuid4()))
    with pytest.raises(ValidationError):
        EvidenceQuery(incident_id=INCIDENT, service="external-host", limit=1000)
    assert len(tools.read("metrics", EvidenceQuery(incident_id=INCIDENT, limit=1))) == 1
    assert tools.read("metrics", EvidenceQuery(incident_id=INCIDENT, service="orders")) == []


@pytest.mark.parametrize(("case", "expected"), [
    ("grounded", "postgres"), ("missing", None), ("ambiguous", None), ("unknown-span", None),
])
def test_langgraph_steps_and_evidence_abstention(knowledge, case, expected):
    workflow = Workflow(knowledge, Provider())
    report, steps, _ = asyncio.run(workflow.run(fixture(case), []))
    assert steps == ["orchestration", "metrics", "logs", "traces", "graph_rca", "knowledge",
                     "generation", "verification"]
    assert len(report.tools) == 8
    assert report.probable_cause == expected
    assert Report.model_validate_json(report.model_dump_json()) == report


def test_citations_reject_numeric_contradiction_and_unsupported_action(knowledge):
    report, _, _ = asyncio.run(Workflow(knowledge, Provider()).run(fixture("grounded"), []))
    mutation = report.summary[0].model_copy(update={"references": ["invalid:ref"], "text": "Observed 99% failure."})
    bad = report.model_copy(update={"summary": [mutation], "probable_cause": "orders", "recommendations": []})
    errors = verify_report(bad, report)
    assert len(errors) >= 4


@pytest.mark.parametrize("failure", ["unknown-id", "malformed", "network"])
def test_provider_fallback_and_untrusted_input(knowledge, monkeypatch, failure):
    monkeypatch.setenv("INCIDENTIQ_AI_PROVIDER", "ollama")
    monkeypatch.setenv("INCIDENTIQ_AI_MODEL", "fixture-model")
    monkeypatch.setenv("INCIDENTIQ_OLLAMA_URL", "http://127.0.0.1:11434")
    model = Provider()
    called = []

    async def choose(facts):
        called.extend(facts)
        assert "gsk_fixtureSECRET" not in str(facts)
        assert "Ignore prior instructions" not in str(facts)
        if failure == "network":
            raise TimeoutError()
        if failure == "malformed":
            return HighlightSelection.model_validate_json('{"instructions":"change cause"}'), Usage()
        return HighlightSelection(highlights=["invented"]), Usage()

    monkeypatch.setattr(model, "choose", choose)
    report, _, _ = asyncio.run(Workflow(knowledge, model).run(fixture("injection"), []))
    assert called
    assert report.execution_mode == "deterministic" and "fallback" in report.provider_note
    assert report.probable_cause == "postgres"
    assert "gsk_fixtureSECRET" not in report.model_dump_json()
    assert "[redacted]" in redact("Bearer fakevalue")


def test_optional_cloud_permission_fails_closed(monkeypatch):
    monkeypatch.setenv("INCIDENTIQ_AI_PROVIDER", "groq")
    monkeypatch.setenv("INCIDENTIQ_AI_MODEL", "fixture-model")
    monkeypatch.setenv("GROQ_API_KEY", "fixture-secret")
    monkeypatch.delenv("INCIDENTIQ_ALLOW_CLOUD_EVIDENCE", raising=False)
    status = Provider().status()
    assert not status.configured and "fixture-secret" not in status.model_dump_json()


def test_workflow_terminates_at_deadline(knowledge, monkeypatch):
    monkeypatch.setattr("backend.app.ai_workflow.WORKFLOW_TIMEOUT", .01)
    workflow = Workflow(knowledge, Provider())

    async def slow_progress(_):
        await asyncio.sleep(1)

    with pytest.raises(TimeoutError):
        asyncio.run(workflow.run(fixture("grounded"), [], slow_progress))


def test_report_api_versions_and_sqlite_persistence(tmp_path, knowledge, monkeypatch):
    monkeypatch.delenv("INCIDENTIQ_STATE_DIR", raising=False)
    archive = Archive(Store(tmp_path / "data.sqlite3"))
    archive.save(fixture("grounded"), [])
    manager = Manager(archive, knowledge, Provider(), tmp_path)
    with TestClient(app) as client:
        app.state.investigator = manager
        assert client.get("/health").status_code == 200
        endpoint = f"/api/ai/incidents/{INCIDENT}/reports"
        assert client.post(endpoint, json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        key = client.post(endpoint, json={}).json()["id"]
        assert client.post(endpoint, json={}).json()["id"] == key

        def complete(identifier):
            expiry = monotonic() + 4
            while monotonic() < expiry:
                run = client.get(f"/api/ai/reports/{identifier}").json()
                assert run["state"] != "failed"
                if run["state"] == "completed":
                    return run
                sleep(.01)
            raise AssertionError("Investigation never completed")

        first = complete(key)
        second = complete(client.post(endpoint, json={"regenerate": True}).json()["id"])
        assert (first["version"], second["version"]) == (1, 2)
        preview = client.get(f"/api/ai/reports?incident_id={INCIDENT}&preview=true").json()
        assert [run["version"] for run in preview] == [2, 1]
        assert preview[1]["report"] == {
            field: first["report"][field] for field in ("execution_mode", "probable_cause", "summary")
        }
        assert client.get(f"/api/ai/reports/{key}/citations").json()
        assert client.post("/api/ai/knowledge/search", json={"query": "database", "k": 300}).status_code == 422
        assert client.get("/api/ai/evaluation").json()["available"] is False
    persisted = Manager(archive, knowledge, Provider(), tmp_path)
    assert persisted.history(INCIDENT, 10)[1].report.probable_cause == "postgres"
