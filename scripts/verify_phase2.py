"""Verify Phase 2 against the running localhost stack with a trained model and demo mode."""

import json
from time import sleep

from verify_phase1 import API, FRONTEND, SERVICES, checkout_status, control, get, until


def current_healthy() -> bool:
    payload = get(f"{API}/api/anomalies/current")
    records = payload["services"]
    return not payload["stale"] and {row["evidence"]["service"] for row in records} == SERVICES and all(
        any(score["method"] == "threshold" and score["state"] == "normal" for score in row["scores"])
        and any(score["method"] == "isolation_forest" and score["score"] is not None for score in row["scores"])
        and row["evidence"]["error_ratio"] == 0 for row in records
    )


def active() -> dict:
    return {row["service"]: row for row in get(f"{API}/api/incidents?status=active")}


def all_active() -> dict | None:
    rows = active()
    return rows if set(rows) == SERVICES else None


def main() -> None:
    assert until(lambda: get(f"{API}/health")["status"] == "ok")
    readiness = get(f"{API}/api/models")
    assert readiness["model_status"] == "ready" and readiness["primary"] == "threshold"
    version = readiness["model"]["version"]
    evaluation = get(f"{FRONTEND}/api/evaluations")
    assert evaluation["model_version"] == version
    assert len(evaluation["methods"]) == 4
    assert until(lambda: checkout_status() == 200 and current_healthy() and not active())
    print(f"Healthy checkout 200, three services scoring with {version}", flush=True)
    try:
        assert control("fault", {"scenario": "inventory_error", "duration_seconds": 75})["active"]
        assert checkout_status() == 503
        opened = until(all_active, timeout=40)
        assert opened["inventory"]["evidence"]["error_ratio"] > 0
        assert all(row["score"] >= 1 and row["model"] == "threshold" for row in opened.values())
        sleep(12)
        assert {row["id"] for row in active().values()} == {row["id"] for row in opened.values()}
        print("Checkout 503. Exactly one active incident per service:", flush=True)
        for service, row in opened.items():
            print(json.dumps({"service": service, "id": row["id"], "detected_at": row["detected_at"],
                              "score": row["score"], "error_ratio": row["evidence"]["error_ratio"]}), flush=True)
    finally:
        assert control("reset", {}) == {"active": False}
    assert checkout_status() == 200

    def resolved() -> list[dict] | None:
        rows = [get(f"{API}/api/incidents/{row['id']}") for row in opened.values()]
        if not active() and all(row["status"] == "recovered" and row["recovered_at"] for row in rows):
            return rows
        return None

    recovered = until(resolved, timeout=90)
    assert until(current_healthy)
    history = get(f"{FRONTEND}/api/anomalies/history?service=inventory&limit=24")
    assert any(any(score["method"] == "threshold" and score["state"] == "anomalous" for score in row["scores"])
               for row in history)
    print("Checkout 200. The same incident records recovered:", flush=True)
    for row in recovered:
        print(json.dumps({"service": row["service"], "id": row["id"], "recovered_at": row["recovered_at"]}), flush=True)


if __name__ == "__main__":
    main()
