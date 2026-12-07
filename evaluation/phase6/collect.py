"""Collect independently seeded runs against the owned localhost Compose stack."""

import argparse
import fcntl
import json
import signal
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random
from threading import Event, Thread
from time import sleep, time
from urllib.request import Request, urlopen

from evaluation.collect import KEYS, LOOKBACK, SERVICES, STEP, epoch, snapshot, utc
from scripts.verify_phase1 import checkout_status, until

PORTS = {"gateway_error": 8010, "orders_error": 8012, "inventory_error": 8011,
         "inventory_latency": 8011, "database_query_error": 8011}
WORKLOADS = ("steady", "variable", "burst", "low")


@dataclass(frozen=True)
class Plan:
    run: str
    seed: int
    workload: str
    scenario: str = "healthy"
    mask_inventory: bool = False


def schedule(seed: int, workloads: tuple[str, ...] = WORKLOADS) -> list[Plan]:
    random = Random(seed)
    plans = [Plan(f"train-{index:02}", random.randrange(2**32), workload)
             for index, workload in enumerate(workloads, 1)]
    for split in ("validation", "test"):
        scenarios = list(PORTS)
        random.shuffle(scenarios)
        plans.extend(Plan(f"{split}-{index:02}", random.randrange(2**32),
                          workloads[(index - 1) % len(workloads)], scenario, index == 5)
                     for index, scenario in enumerate(scenarios + ["healthy"], 1))
    return plans


def control(port: int, route: str, payload: dict) -> dict:
    request = Request(f"http://127.0.0.1:{port}/lab/{route}", method="POST",
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "X-IncidentIQ-Demo": "1"})
    with urlopen(request, timeout=4) as response:
        return json.load(response)


def workload(plan: Plan, stop: Event, start: int, counts: dict) -> None:
    random = Random(plan.seed)
    while not stop.is_set():
        elapsed = max(0, time() - start)
        delay = {
            "steady": 0.45, "variable": random.uniform(0.15, 1.75),
            "burst": 0.08 if elapsed % 25 < 5 else 0.85, "low": 2.6,
        }[plan.workload]
        try:
            status = checkout_status()
        except OSError:
            status = "transport_error"
        counts[str(status)] = counts.get(str(status), 0) + 1
        stop.wait(delay)


def collect(output: Path, plan: Plan, pre: int, fault: int, recovery: int) -> None:
    port = PORTS.get(plan.scenario)
    # Start this workload one full upstream lookback before retaining its first bucket.
    start = (int(time()) // STEP + 1) * STEP + LOOKBACK
    onset = start + pre
    end = onset + fault + recovery
    stop = Event()
    counts: dict[str, int] = {}
    worker = Thread(target=workload, args=(plan, stop, start, counts))
    rows = []
    activated = reset = None
    seen = start - STEP
    print(f"{plan.run} {plan.workload} {plan.scenario} starts {utc(start)}", flush=True)
    worker.start()
    try:
        while seen < end and time() < end + 12:
            now = time()
            if port and activated is None and now >= onset:
                if not control(port, "fault", {"scenario": plan.scenario, "duration_seconds": fault + 12})["active"]:
                    raise RuntimeError("Fault control did not acknowledge activation")
                activated = (now, time())
            if port and activated and reset is None and now >= onset + fault:
                if control(port, "reset", {})["active"]:
                    raise RuntimeError("Fault control did not acknowledge reset")
                reset = (now, time())
            try:
                tick, streams = snapshot()
            except OSError:
                sleep(0.5)
                continue
            while seen < min(tick, end):
                seen += STEP
                for service in SERVICES:
                    stream = streams.get(service, {})
                    valid = seen == tick and stream.get("scrape_up") is True
                    values = {key: next((point["value"] for point in stream.get(key, [])
                                         if epoch(point["timestamp"]) == seen), None)
                              if valid else None for key in KEYS}
                    rows.append({"timestamp": utc(seen), "service": service, **values})
            sleep(0.5)
    finally:
        stop.set()
        try:
            if port and reset is None:
                control(port, "reset", {})
        finally:
            worker.join()
    if seen != end or (port and (activated is None or reset is None)):
        raise RuntimeError(f"Incomplete collection for {plan.run}")
    if port and plan.scenario != "inventory_latency" and not counts.get("503"):
        raise RuntimeError(f"No failed checkouts observed for {plan.run}")
    until(lambda: checkout_status() == 200)
    split = plan.run.split("-")[0]
    affected = {"gateway_error": ["gateway"], "orders_error": ["gateway", "orders"]}
    manifest = {
        **asdict(plan), "split": split, "start": utc(start), "end": utc(end),
        "source": "local_simulated_demo_prometheus", "feature_version": "v1",
        "step_seconds": STEP, "lookback_seconds": LOOKBACK,
        "request_outcomes": counts,
        "affected_services": affected.get(plan.scenario, list(SERVICES)) if port else [],
        "fault_onset": [utc(t) for t in activated] if activated else None,
        "fault_reset": [utc(t) for t in reset] if reset else None,
        "replay_gap": [utc(onset + 5), utc(onset + 15)] if plan.mask_inventory else None,
    }
    telemetry = output / "telemetry" / f"{plan.run}.jsonl"
    telemetry.with_suffix(".tmp").write_text("".join(json.dumps(row) + "\n" for row in rows))
    telemetry.with_suffix(".tmp").replace(telemetry)
    label = output / "ground_truth" / f"{plan.run}.json"
    label.with_suffix(".tmp").write_text(json.dumps(manifest, indent=2) + "\n")
    label.with_suffix(".tmp").replace(label)
    print(f"{plan.run} complete with {len(rows)} observations and {counts}", flush=True)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=642)
    parser.add_argument("--workloads", nargs="+", choices=WORKLOADS, default=WORKLOADS,
                        help="Ordered workload profiles for training and cyclic held-out assignment")
    parser.add_argument("--pre", type=int, default=30)
    parser.add_argument("--fault", type=int, default=25)
    parser.add_argument("--recovery", type=int, default=45)
    args = parser.parse_args()
    durations = (args.pre, args.fault, args.recovery)
    if any(value % STEP for value in durations) or not (
        25 <= args.pre <= 90 and 20 <= args.fault <= 90 and 35 <= args.recovery <= 90
    ):
        parser.error("Use durations on the five-second grid within 25–90, 20–90 and 35–90 seconds")
    if len(args.workloads) != len(set(args.workloads)):
        parser.error("Choose each workload profile at most once")
    plans = schedule(args.seed, tuple(args.workloads))
    protocol = {"version": "6a-v1", "durations": durations, "plans": [asdict(plan) for plan in plans]}
    serialized = json.dumps(protocol, indent=2) + "\n"
    args.output.mkdir(parents=True, exist_ok=True)
    lock_path = Path(".incidentiq/phase6.lock")
    lock_path.parent.mkdir(exist_ok=True)
    signal.signal(signal.SIGTERM, interrupted)
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        protocol_path = args.output / "protocol.json"
        if protocol_path.exists() and protocol_path.read_text() != serialized:
            raise ValueError("Resume requires exactly the original protocol")
        for name in ("ground_truth", "telemetry"):
            (args.output / name).mkdir(exist_ok=True)
        protocol_path.write_text(serialized)
        until(lambda: checkout_status() == 200)
        try:
            for plan in plans:
                if (args.output / "ground_truth" / f"{plan.run}.json").exists():
                    continue
                collect(args.output, plan, args.pre, args.fault, args.recovery)
        finally:
            until(lambda: checkout_status() == 200)
            # With Compose traffic paused, zero requests can leave rates undefined.
            # The caller restores the traffic service and then verifies rolling recovery.


if __name__ == "__main__":
    main()
