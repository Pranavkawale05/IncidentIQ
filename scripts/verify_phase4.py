"""Verify a genuine localhost incident, report execution, archive, versions and recovery."""

import argparse
import json
from urllib.request import Request, urlopen

from evaluation.rca_collect import control, ready
from scripts.verify_phase1 import API, FRONTEND, checkout_status, get, until


def post(url: str, body: dict) -> dict:
    request = Request(url, data=json.dumps(body).encode(), method="POST",
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def complete(key: str) -> dict:
    def load():
        run = get(f"{API}/api/ai/reports/{key}")
        if run["state"] == "failed":
            raise RuntimeError(run["error"])
        return run if run["state"] == "completed" else None

    return until(load, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-mode", default="deterministic", choices=["deterministic", "ollama", "groq"])
    args = parser.parse_args()
    assert until(ready, timeout=120)
    assert get(f"{FRONTEND}/api/ai/provider")["mode"] == args.expect_mode
    old = {row["id"] for row in get(f"{API}/api/rca/incidents?limit=50")}
    scenario = "database_query_error"

    def diagnosed():
        for row in get(f"{API}/api/rca/incidents?status=active"):
            if row["id"] not in old and row["leading_candidate"] == "postgres":
                return row
        return None

    try:
        assert control(scenario)["active"]
        assert checkout_status() == 503
        incident = until(diagnosed, timeout=38)
        endpoint = f"{API}/api/ai/incidents/{incident['id']}/reports"
        queued = post(endpoint, {})
        assert post(endpoint, {})["id"] == queued["id"]
        run = complete(queued["id"])
        report = run["report"]
        assert run["steps"] == ["orchestration", "metrics", "logs", "traces", "graph_rca",
                                "knowledge", "generation", "verification"]
        assert report["probable_cause"] == "postgres" and report["execution_mode"] == args.expect_mode
        assert ["gateway", "orders", "inventory", "postgres"] in report["propagation"]
        assert "rb-postgres" in {hit["document"]["id"] for hit in report["retrieval"]["hits"]}
        citations = get(f"{API}/api/ai/reports/{run['id']}/citations")
        references = {item["id"] for item in citations}
        assert report["propagation_evidence"]
        assert all(ref in references for key in ("summary", "propagation_evidence")
                   for fact in report[key] for ref in fact["references"])
        assert all(item["disposition"] == "manual_review" for item in report["recommendations"])
        print(json.dumps({
            "incident_id": incident["id"], "run_id": run["id"], "elapsed_ms": run["elapsed_ms"],
            "execution_mode": report["execution_mode"], "retrieval_mode": report["retrieval"]["mode"],
            "cause": report["probable_cause"], "summary": report["summary"], "steps": run["steps"],
            "runbooks": [item["document_id"] for item in report["recommendations"]],
            "history": [item["id"] for item in report["history"]],
        }), flush=True)
    finally:
        assert not control(scenario, reset=True)["active"]
    assert checkout_status() == 200

    def recovered():
        row = get(f"{API}/api/rca/incidents/{incident['id']}")
        return row if row["recovery_status"] == "recovered" else None

    assert until(recovered, timeout=100)
    next_run = complete(post(endpoint, {"regenerate": True})["id"])
    history = get(f"{API}/api/ai/reports?incident_id={incident['id']}")
    assert [item["version"] for item in history][:2] == [2, 1]
    assert get(f"{API}/api/ai/reports/{run['id']}") == run
    assert next_run["report"]["probable_cause"] == "postgres"
    assert any("recovered at" in fact["text"] for fact in next_run["report"]["timeline"])
    print(f"Recovered checkout 200. Archive retained original report and version {next_run['version']}.", flush=True)


if __name__ == "__main__":
    main()
