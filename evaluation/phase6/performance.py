"""Measure warmed sequential localhost API latency with one reused HTTP session."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns

import httpx
from numpy import percentile

ENDPOINTS = (
    "/health", "/api/services", "/api/metrics", "/api/anomalies/current",
    "/api/incidents?limit=12", "/api/rca/graph", "/api/ai/reports?limit=12",
    "/api/ai/reports?limit=12&preview=true",
)


def measure(count: int) -> dict:
    result = {}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=5, trust_env=False) as client:
        for route in ENDPOINTS:
            for _ in range(5):
                client.get(route).raise_for_status()
            durations, sizes = [], []
            for _ in range(count):
                started = perf_counter_ns()
                response = client.get(route)
                durations.append((perf_counter_ns() - started) / 1e6)
                response.raise_for_status()
                sizes.append(len(response.content))
            result[route] = {"samples": count, "p50_ms": float(percentile(durations, 50)),
                             "p95_ms": float(percentile(durations, 95)), "max_ms": max(durations),
                             "response_bytes": max(sizes)}
    return {"version": "6d-api-v1", "measured_at": datetime.now(timezone.utc).isoformat(), "routes": result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, choices=range(10, 101), default=30)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = measure(args.samples)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    main()
