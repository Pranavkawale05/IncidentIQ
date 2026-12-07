from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.app.detection import Observation
from backend.app.incidents import Incident, Store
from backend.app.rca_graph import Span, Trace, graph_summary, normalize_trace, trace_calls
from backend.app.rca_rank import RankingConfig, rank
from backend.app.rca_worker import RCAWorker, group_incidents
from lab.service import create_app

TICK = int(datetime.now(timezone.utc).timestamp()) // 5 * 5
NOW = datetime.fromtimestamp(TICK, timezone.utc)
CONFIG = RankingConfig()


def span(identifier, service, parent=None, kind="server", duration=10, error=False, local=False, database=None):
    return Span(id=identifier, service=service, parent=parent, kind=kind, started_at=NOW,
                duration_ms=duration, error=error, local=local, database=database)


def incident(service):
    return Incident(
        id=service, service=service, detected_at=NOW,
        evidence=Observation(service=service, timestamp=NOW, requests_per_second=2, error_ratio=.25, p95_ms=12),
        score=2.5, model="threshold", model_version="v1", severity="medium", status="active",
    )


def cascade():
    return Trace(id="db", spans=[
        span("g", "gateway", error=True), span("gc", "gateway", "g", "client", error=True),
        span("o", "orders", "gc", error=True), span("oc", "orders", "o", "client", error=True),
        span("i", "inventory", "oc", error=True),
        span("db", "inventory", "i", "client", error=True, database="postgres"),
    ])


def test_direction_and_database_provenance():
    graph = graph_summary([cascade()], NOW, True)
    assert graph.incomplete_traces == 0
    assert graph.node_kinds == {"gateway": "service", "orders": "service", "inventory": "service", "postgres": "database"}
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        ("gateway", "orders"), ("orders", "inventory"), ("inventory", "postgres")}
    assert all(edge.provenance == "observed" and edge.requests == 1 and edge.errors == 1
               and edge.propagated_errors == 1 and edge.trace_ids == ["db"] for edge in graph.edges)


def test_incomplete_trace_takes_no_topology_shortcut():
    trace = Trace(id="partial", spans=[span("g", "gateway", "missing", duration=400),
                                       span("i", "inventory", "unseen")])
    graph = graph_summary([trace], NOW, False)
    assert graph.incomplete_traces == 1
    assert all(edge.provenance == "configured" and edge.requests is None for edge in graph.edges)
    ranking, _ = rank([trace], [], [incident("gateway")], [], CONFIG)
    assert ranking[-1].status == "insufficient_evidence"


def test_cycles_do_not_turn_paths_into_infinite_walks():
    trace = Trace(id="cycle", spans=[span("g", "gateway", error=True), span("o", "orders", "g", error=True),
                                     span("g2", "gateway", "o", error=True, local=True)])
    assert graph_summary([trace], NOW, True).cycles
    method = rank([trace], [], [incident("gateway"), incident("orders")], [], CONFIG)[0][-1]
    assert method.candidates[0].service == "gateway"
    assert all(len(path) == len(set(path)) for path in method.candidates[0].paths)


def test_hybrid_links_postgres_cause_and_upstream_impact():
    members = [incident(name) for name in ("gateway", "orders", "inventory")]
    rankings, evidence = rank([cascade()], [], members, [], CONFIG)
    hybrid = rankings[-1]
    assert hybrid.status == "ranked"
    top = hybrid.candidates[0]
    assert top.service == "postgres"
    assert top.paths[0] == ["gateway", "orders", "inventory", "postgres"]
    assert set(top.upstream) == {"gateway", "orders", "inventory"}
    assert set(top.supporting).issubset({item.id for item in evidence})
    assert any(item.kind == "trace" and item.service == "postgres" for item in evidence)
    assert next(item for item in hybrid.candidates if item.service == "inventory").contradictory


def test_slow_inventory_local_time_beats_upstream_inclusive_latency():
    trace = Trace(id="slow", spans=[
        span("g", "gateway", duration=390), span("gc", "gateway", "g", "client", duration=385),
        span("o", "orders", "gc", duration=382), span("oc", "orders", "o", "client", duration=380),
        span("i", "inventory", "oc", duration=375),
        span("db", "inventory", "i", "client", database="postgres", duration=6),
    ])
    hybrid = rank([trace], [], [incident("gateway"), incident("inventory")], [], CONFIG)[0][-1]
    assert hybrid.status == "ranked"
    assert hybrid.candidates[0].service == "inventory"
    assert hybrid.candidates[0].components["exclusive_latency"] == CONFIG.exclusive_latency_weight


def test_grouping_requires_shared_abnormal_path_and_time():
    members = [incident(name) for name in ("gateway", "orders", "inventory")]
    assert len(group_incidents(members, [cascade()], CONFIG)) == 1
    unrelated = [
        Trace(id="g", spans=[span("g", "gateway", error=True, local=True)]),
        Trace(id="i", spans=[span("i", "inventory", error=True, local=True)]),
    ]
    assert len(group_incidents(members, unrelated, CONFIG)) == 3
    later = members[2].model_copy(update={"detected_at": NOW + timedelta(seconds=90)})
    assert len(group_incidents([*members[:2], later], [cascade()], CONFIG)) == 2


def test_ambiguous_local_errors_abstain():
    traces = [
        Trace(id="one", spans=[span("g", "gateway", error=True, local=True)]),
        Trace(id="two", spans=[span("i", "inventory", error=True, local=True)]),
    ]
    rankings, _ = rank(traces, [], [incident("gateway"), incident("inventory")], [], CONFIG)
    assert rankings[-1].status == "insufficient_evidence"


def test_recovery_preserves_bounded_evidence_after_traces_expire(tmp_path):
    store = Store(tmp_path / "rca.sqlite3")
    worker = RCAWorker(store, CONFIG)
    members = [incident(name) for name in ("gateway", "orders", "inventory")]
    worker.traces = {"db": cascade()}
    worker.reconcile(members, [], False)
    opened, = worker.archive.list_records("active", 10)
    assert opened.traces and opened.status == "ranked"
    worker = RCAWorker(Store(store.path), CONFIG)
    recovered = [item.model_copy(update={"status": "recovered", "recovered_at": NOW}) for item in members]
    worker.reconcile(recovered, [], False)
    archived = worker.archive.get(opened.id)
    assert archived.recovery_status == "recovered"
    assert archived.traces == opened.traces and archived.evidence == opened.evidence
    assert worker.archive.list_records("active", 10) == []


def test_jaeger_normalization_reads_generic_otel_fields():
    trace_id = "a" * 32
    payload = {
        "traceID": trace_id, "processes": {"p": {"serviceName": "inventory"}},
        "spans": [{"spanID": "db", "processID": "p", "startTime": TICK * 1_000_000,
                   "duration": 1800, "references": [], "tags": [
                       {"key": "span.kind", "value": "client"}, {"key": "db.system.name", "value": "postgresql"},
                       {"key": "otel.status_code", "value": "ERROR"},
                   ]}],
    }
    normalized = normalize_trace(payload)
    assert normalized.spans[0].database == "postgres"
    assert normalized.spans[0].error and normalized.spans[0].duration_ms == 1.8
    assert trace_calls(normalized)[0] == []


def test_faults_are_demo_only_and_role_allowlisted():
    headers = {"X-IncidentIQ-Demo": "1"}
    fault = {"scenario": "orders_error", "duration_seconds": 1}
    with TestClient(create_app("orders")) as client:
        assert client.post("/lab/fault", headers=headers, json=fault).status_code == 404
    with TestClient(create_app("gateway", demo_mode=True)) as client:
        assert client.post("/lab/fault", headers=headers, json=fault).status_code == 422
        assert client.post("/lab/fault", headers=headers, json={**fault, "scenario": "gateway_error"}).status_code == 200
        assert client.get("/checkout").status_code == 503
        assert client.post("/lab/reset", headers=headers).json() == {"active": False}


def test_already_archived_incident_does_not_join_a_new_group(tmp_path):
    worker = RCAWorker(Store(tmp_path / "rca.sqlite3"), CONFIG)
    old = incident("gateway")
    worker.traces = {"db": cascade()}
    worker.reconcile([old], [], False)
    first, = worker.archive.list_records("active", 10)
    recovered = old.model_copy(update={"status": "recovered", "recovered_at": NOW})
    worker.reconcile([recovered], [], False)
    worker.reconcile([recovered, incident("inventory")], [], False)
    current, = worker.archive.list_records("active", 10)
    assert current.id != first.id
    assert current.impacted_services == ["inventory"]
    assert worker.archive.get(first.id).recovery_status == "recovered"
