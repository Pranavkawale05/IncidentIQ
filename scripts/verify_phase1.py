"""Verify the running demo using localhost only. Always reset the fault on exit."""

import json
from collections.abc import Callable
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "http://127.0.0.1:8000"
LAB = "http://127.0.0.1:8011"
GATEWAY = "http://127.0.0.1:8010"
PROMETHEUS = "http://127.0.0.1:9090"
JAEGER = "http://127.0.0.1:16686"
FRONTEND = "http://127.0.0.1:5173"
SERVICES = {"gateway", "orders", "inventory"}


def get(url: str) -> dict | list:
    with urlopen(url, timeout=4) as response:
        return json.load(response)


def control(route: str, payload: dict) -> dict:
    request = Request(
        f"{LAB}/lab/{route}", data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-IncidentIQ-Demo": "1"},
    )
    with urlopen(request, timeout=4) as response:
        return json.load(response)


def until(check: Callable, timeout: float = 60):
    deadline = monotonic() + timeout
    last_error = None
    while monotonic() < deadline:
        try:
            if result := check():
                return result
        except URLError as exc:
            last_error = exc
        sleep(2)
    raise RuntimeError(f"Timed out waiting for {check.__name__}. Last HTTP error: {last_error}")


def error_ratios(minimum: float, maximum: float) -> dict[str, float] | None:
    data = get(f"{API}/api/metrics")
    return ratios_from_snapshot(data, minimum, maximum)


def ratios_from_snapshot(data: dict, minimum: float, maximum: float) -> dict[str, float] | None:
    ratios = {}
    for service in data["services"]:
        estimates = service["error_ratio"]
        if not service["scrape_up"] or not estimates:
            return None
        latest = estimates[-1]
        value = latest["value"]
        if latest["timestamp"] != data["sampled_at"] or value is None or not minimum <= value <= maximum:
            return None
        ratios[service["service"]] = round(value, 3)
    return ratios if set(ratios) == SERVICES else None


def checkout_status() -> int:
    try:
        assert get(f"{GATEWAY}/checkout")["sku"] == "demo-widget"
        return 200
    except HTTPError as exc:
        return exc.code


def correlated_trace() -> tuple[str, int] | None:
    for item in get(f"{API}/api/traces?service=gateway&limit=10"):
        if not SERVICES.issubset(item["services"]):
            continue
        trace_id = item["trace_id"]
        logs = get(f"{API}/api/logs?service=inventory&limit=50")
        for entry in logs:
            if entry["trace_id"] != trace_id or entry["status_code"] != 200:
                continue
            trace, = get(f"{JAEGER}/api/traces/{trace_id}")["data"]
            by_id = {span["spanID"]: span for span in trace["spans"]}
            span = by_id[entry["span_id"]]
            chain = set()
            while span["spanID"] not in chain:
                chain.add(span["spanID"])
                parent = next((ref["spanID"] for ref in span["references"]
                               if ref["refType"] == "CHILD_OF"), None)
                if parent not in by_id:
                    break
                span = by_id[parent]
            names = {trace["processes"][by_id[key]["processID"]]["serviceName"] for key in chain}
            if SERVICES.issubset(names) and any(
                span["operationName"] == "SELECT demo_inventory" for span in by_id.values()
            ):
                return trace_id, len(by_id)
    return None


def main() -> None:
    assert until(lambda: get(f"{API}/health")["status"] == "ok")
    with urlopen(FRONTEND, timeout=4) as response:
        assert b"IncidentIQ" in response.read()
    assert get(f"{FRONTEND}/api/metrics")["source"] == "prometheus"

    healthy = until(lambda: error_ratios(0, 0))
    assert checkout_status() == 200
    targets = get(f"{PROMETHEUS}/api/v1/query?" + urlencode({"query": 'up{job="demo"}'}))
    assert {row["metric"]["service"] for row in targets["data"]["result"]
            if row["value"][1] == "1"} == SERVICES
    trace_id, spans = until(correlated_trace)
    print(f"Healthy checkout 200, Prometheus 5xx ratios {healthy}", flush=True)
    print(f"Jaeger trace {trace_id} ({spans} spans) matches an inventory log and includes PostgreSQL", flush=True)

    try:
        assert control("fault", {"scenario": "inventory_error", "duration_seconds": 60})["active"]
        assert checkout_status() == 503
        failed = until(lambda: error_ratios(0.15, 1), timeout=40)
        assert any(row["status_code"] == 503 for row in get(f"{API}/api/logs?service=inventory"))
        print(f"Injected checkout 503, Prometheus 5xx ratios {failed}", flush=True)
    finally:
        assert control("reset", {}) == {"active": False}

    assert checkout_status() == 200
    recovered = until(lambda: error_ratios(0, 0))
    print(f"Recovered checkout 200, Prometheus 5xx ratios {recovered}", flush=True)


if __name__ == "__main__":
    main()
