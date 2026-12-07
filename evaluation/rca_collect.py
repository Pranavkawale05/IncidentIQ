"""Collect independent Phase 3 trials against the localhost demo.

Runtime RCA receives ordinary telemetry. Only this offline driver knows which fault it activates.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from random import Random
from time import monotonic, sleep
from urllib.request import Request, urlopen

from scripts.verify_phase1 import API, checkout_status, get, until

SCENARIOS = {
    "gateway_error": ("gateway", 8010),
    "orders_error": ("orders", 8012),
    "inventory_error": ("inventory", 8011),
    "inventory_latency": ("inventory", 8011),
    "database_query_error": ("postgres", 8011),
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def control(scenario: str, *, reset: bool = False) -> dict:
    _, port = SCENARIOS[scenario]
    route = "reset" if reset else "fault"
    payload = {} if reset else {"scenario": scenario, "duration_seconds": 50}
    request = Request(f"http://127.0.0.1:{port}/lab/{route}", method="POST",
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "X-IncidentIQ-Demo": "1"})
    with urlopen(request, timeout=4) as response:
        return json.load(response)


def ready() -> bool:
    graph = get(f"{API}/api/rca/graph")
    current = get(f"{API}/api/anomalies/current")
    healthy = not current["stale"] and len(current["services"]) == 3 and all(
        any(score["method"] == "threshold" and score["state"] == "normal" for score in row["scores"])
        and row["evidence"]["error_ratio"] == 0 for row in current["services"]
    )
    return (healthy and len([edge for edge in graph["edges"] if edge["provenance"] == "observed"]) >= 3
            and graph["source_available"] and checkout_status() == 200
            and not get(f"{API}/api/incidents?status=active")
            and not get(f"{API}/api/rca/incidents?status=active"))


def trials(seed: int) -> list[tuple[str, str]]:
    random = Random(seed)
    held_out = list(SCENARIOS)
    random.shuffle(held_out)
    return [
        ("development", "inventory_error"), ("development", "database_query_error"),
        ("validation", "orders_error"), ("validation", "inventory_latency"),
        *(("test", scenario) for scenario in held_out), ("test", "healthy"),
    ]


def collect_run(output: Path, name: str, split: str, scenario: str, seconds: int, config: dict | None) -> dict | None:
    assert until(ready, timeout=120)
    old_ids = {item["id"] for item in get(f"{API}/api/rca/incidents?limit=50")}
    started, activated, reset_at = now(), None, None
    snapshots, seen = [], set()
    if scenario != "healthy":
        assert control(scenario)["active"]
        activated = now()
    try:
        expected_status = 200 if scenario in ("healthy", "inventory_latency") else 503
        assert checkout_status() == expected_status
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            for row in get(f"{API}/api/rca/incidents?status=active&limit=12"):
                version = (row["id"], row["investigated_at"])
                if row["id"] in old_ids or version in seen:
                    continue
                details = get(f"{API}/api/rca/incidents/{row['id']}")
                if config is not None and config != details["ranking_config"]:
                    raise RuntimeError("Ranking weights changed between trial snapshots")
                config = details["ranking_config"]
                seen.add((row["id"], details["investigated_at"]))
                snapshots.append({"captured_at": now(), "investigation": details})
            sleep(2)
    finally:
        if activated:
            assert not control(scenario, reset=True)["active"]
            reset_at = now()
    assert checkout_status() == 200
    (output / "telemetry" / f"{name}.json").write_text(json.dumps(snapshots))
    (output / "ground_truth" / f"{name}.json").write_text(json.dumps({
        "run": name, "split": split, "scenario": scenario, "started_at": started,
        "activated_at": activated, "reset_at": reset_at, "ended_at": now(),
        "expected": SCENARIOS[scenario][0] if activated else None,
    }, indent=2) + "\n")
    print(f"{split} {scenario}: {len(snapshots)} snapshots", flush=True)
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default=42, type=int)
    parser.add_argument("--seconds", default=28, type=int)
    args = parser.parse_args()
    if not 18 <= args.seconds <= 40:
        parser.error("Observe for 18–40 seconds within the fault expiry")
    (args.output / "telemetry").mkdir(parents=True, exist_ok=False)
    (args.output / "ground_truth").mkdir()
    config = None
    for index, (split, scenario) in enumerate(trials(args.seed), 1):
        config = collect_run(args.output, f"{index:02}", split, scenario, args.seconds, config)
        if scenario != "healthy":
            # Cover the 30s raw lookback and 25s pre-incident evidence margin.
            sleep(55)
    if config is None:
        raise RuntimeError("No investigation data was produced")
    (args.output / "protocol.json").write_text(json.dumps({
        "seed": args.seed, "observation_seconds": args.seconds, "ranking_config": config,
        "selection": "First ranked snapshot per method containing entry service gateway",
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
