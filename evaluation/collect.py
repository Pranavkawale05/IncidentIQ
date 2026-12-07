"""Collect observed telemetry from the running IncidentIQ demo and label runs separately."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from random import Random
from time import sleep, time

from scripts.verify_phase1 import API, checkout_status, control, get, until

SERVICES = ("gateway", "orders", "inventory")
KEYS = ("requests_per_second", "error_ratio", "p95_ms")
STEP = 5
LOOKBACK = 30


def utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def epoch(value: str) -> int:
    return int(datetime.fromisoformat(value).timestamp())


def snapshot() -> tuple[int, dict]:
    payload = get(f"{API}/api/metrics")
    if (payload["source"], payload["step_seconds"], payload["window_seconds"]) != ("prometheus", STEP, LOOKBACK):
        raise ValueError("Unexpected source or window configuration")
    return epoch(payload["sampled_at"]), {row["service"]: row for row in payload["services"]}


def write_run(output: Path, name: str, split: str, seed: int, healthy: int, fault: int, recovery: int) -> None:
    begin = (int(time()) // STEP + 1) * STEP
    seen = begin - STEP
    start = end = None
    nominal_onset = begin + healthy
    deadline = nominal_onset + fault + recovery
    print(f"{name}: starts {utc(begin)}", flush=True)
    with (output / "telemetry" / f"{name}.jsonl").open("x") as stream:
        try:
            while time() <= deadline + STEP + 2:
                if fault and start is None and time() >= nominal_onset:
                    before = time()
                    assert control("fault", {"scenario": "inventory_error", "duration_seconds": fault + 15})["active"]
                    start = [before, time()]
                    assert checkout_status() == 503
                if start and end is None and time() >= start[1] + fault:
                    before = time()
                    assert control("reset", {}) == {"active": False}
                    end = [before, time()]
                    assert checkout_status() == 200
                try:
                    tick, rows = snapshot()
                except OSError:
                    sleep(1)
                    continue
                while seen < min(tick, deadline):
                    seen += STEP
                    for service in SERVICES:
                        row = rows.get(service, {})
                        # Only the current snapshot carries an aligned scrape status.
                        valid = seen == tick and row.get("scrape_up") is True
                        values = {
                            key: next((point["value"] for point in row.get(key, [])
                                       if epoch(point["timestamp"]) == seen), None) if valid else None
                            for key in KEYS
                        }
                        stream.write(json.dumps({"timestamp": utc(seen), "service": service, **values}) + "\n")
                    stream.flush()
                if seen >= deadline and (not fault or end):
                    break
                sleep(0.7)
        finally:
            if start and end is None:
                control("reset", {})
    if seen < deadline or (fault and (not start or not end)):
        raise RuntimeError(f"Incomplete collection for {name}")
    manifest = {
        "run": name, "split": split, "seed": seed, "source": "local_simulated_demo_prometheus",
        "step_seconds": STEP, "lookback_seconds": LOOKBACK, "start": utc(begin), "end": utc(seen),
        "scenario": "inventory_error" if fault else "healthy",
        "affected_services": list(SERVICES) if fault else [],
        "fault_onset": [utc(point) for point in start] if start else None,
        "fault_reset": [utc(point) for point in end] if end else None,
    }
    (output / "ground_truth" / f"{name}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{name}: completed through {utc(seen)}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--train-seconds", type=int, default=160)
    parser.add_argument("--validation-runs", type=int, default=2)
    parser.add_argument("--test-runs", type=int, default=3)
    args = parser.parse_args()
    if args.train_seconds < 100 or args.train_seconds % STEP or min(args.validation_runs, args.test_runs) < 1:
        parser.error("Use at least 100 training seconds on the 5s grid and at least one run per held-out split")
    until(lambda: checkout_status() == 200 and all(
        row["scrape_up"] and row["error_ratio"] and row["error_ratio"][-1]["value"] == 0
        for row in snapshot()[1].values()
    ))
    (args.output / "telemetry").mkdir(parents=True, exist_ok=False)
    (args.output / "ground_truth").mkdir()
    random = Random(args.seed)
    write_run(args.output, "train-01", "train", args.seed, args.train_seconds, 0, 0)
    # Purge the raw 30s Prometheus input window at the first split boundary.
    sleep(LOOKBACK)
    for split, count in (("validation", args.validation_runs), ("test", args.test_runs)):
        for index in range(1, count + 1):
            # The 55s recovery covers raw history plus 20s of feature history.
            # An additional 30s split/run gap ensures no raw samples are reused.
            write_run(args.output, f"{split}-{index:02d}", split, args.seed, 30, random.choice((25, 30, 35)), 55)
            if split != "test" or index != count:
                sleep(LOOKBACK)


if __name__ == "__main__":
    main()
