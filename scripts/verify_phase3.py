"""Verify live RCA, grouping, persisted references and recovery against localhost."""

import json

from evaluation.rca_collect import control, ready
from scripts.verify_phase1 import API, FRONTEND, checkout_status, get, until


def main():
    assert until(ready, timeout=120)
    graph = get(f"{FRONTEND}/api/rca/graph")
    observed = [edge for edge in graph["edges"] if edge["provenance"] == "observed"]
    assert {tuple((edge["source"], edge["target"])) for edge in observed} >= {
        ("gateway", "orders"), ("orders", "inventory"), ("inventory", "postgres"),
    }
    database = get(f"{API}/api/rca/graph/edges/inventory/postgres")
    assert database["edge"]["trace_ids"] and database["traces"]
    print(f"Healthy checkout 200; {len(observed)} observed edges from {graph['sampled_traces']} traces.", flush=True)
    old = {item["id"] for item in get(f"{API}/api/rca/incidents?limit=50")}
    scenario = "database_query_error"

    def diagnosed():
        for row in get(f"{API}/api/rca/incidents?status=active"):
            if row["id"] not in old and set(row["impacted_services"]) == {"gateway", "orders", "inventory"}:
                inquiry = get(f"{API}/api/rca/incidents/{row['id']}")
                method = inquiry["rankings"][-1]
                if method["status"] == "ranked" and method["candidates"][0]["service"] == "postgres":
                    return inquiry
        return None

    try:
        assert control(scenario)["active"]
        assert checkout_status() == 503
        inquiry = until(diagnosed, timeout=42)
        candidate = inquiry["rankings"][-1]["candidates"][0]
        assert ["gateway", "orders", "inventory", "postgres"] in candidate["paths"]
        evidence = {item["id"]: item for item in inquiry["evidence"]}
        assert all(reference in evidence for reference in candidate["supporting"])
        assert any(evidence[reference]["kind"] == "trace" for reference in candidate["supporting"])
        assert inquiry["metrics"] and inquiry["logs"] and inquiry["traces"]
        print(json.dumps({
            "id": inquiry["id"], "candidate": candidate["service"], "score": candidate["score"],
            "path": candidate["paths"][0], "evidence": [evidence[key] for key in candidate["supporting"][:3]],
            "service_incident_ids": [item["id"] for item in inquiry["incidents"]],
        }), flush=True)
    finally:
        assert not control(scenario, reset=True)["active"]
    assert checkout_status() == 200

    def recovered():
        row = get(f"{API}/api/rca/incidents/{inquiry['id']}")
        return row if row["recovery_status"] == "recovered" else None

    archived = until(recovered, timeout=100)
    assert archived["traces"] and archived["metrics"] and archived["logs"]
    assert all(item["status"] == "recovered" for item in archived["incidents"])
    assert set(item["id"] for item in archived["incidents"]) == set(item["id"] for item in inquiry["incidents"])
    assert archived["rankings"][-1]["candidates"][0]["service"] == "postgres"
    print(f"Recovered checkout 200 and retained investigation {archived['id']}.", flush=True)


if __name__ == "__main__":
    main()
