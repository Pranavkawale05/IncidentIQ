"""Repeat the owned Phase 3 fault trials under seeded supplemental traffic."""

import argparse
import fcntl
import json
from datetime import datetime
from pathlib import Path
from random import Random
from threading import Event, Thread
from time import sleep, time

from evaluation.phase6.collect import Plan, workload
from evaluation.rca_collect import SCENARIOS, collect_run

WASHOUT = 55


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=642)
    parser.add_argument("--repeats", type=int, default=2, choices=range(1, 5))
    parser.add_argument("--seconds", type=int, default=28, choices=range(24, 41))
    args = parser.parse_args()
    random = Random(args.seed)
    plans = []
    for index in range(args.repeats):
        scenarios = list(SCENARIOS)
        random.shuffle(scenarios)
        profile = ("variable", "burst", "steady", "low")[index]
        plans.extend(Plan(f"{len(plans) + 1:02}", random.randrange(2**32), profile, scenario)
                     for scenario in scenarios + ["healthy"])
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    lock_path = Path(".incidentiq/phase6.lock")
    lock_path.parent.mkdir(exist_ok=True)
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        protocol_file = output / "protocol.json"
        protocol = {
            "version": "6b-v1", "seed": args.seed, "observation_seconds": args.seconds, "ranking_config": None,
            "plans": [vars(plan) for plan in plans],
        }
        if protocol_file.exists():
            previous = json.loads(protocol_file.read_text())
            protocol["ranking_config"] = previous["ranking_config"]
            if previous != protocol:
                raise ValueError("Resume requires the original protocol")
        for name in ("ground_truth", "telemetry"):
            (output / name).mkdir(exist_ok=True)
        protocol_file.write_text(json.dumps(protocol, indent=2) + "\n")
        for plan in plans:
            manifest = output / "ground_truth" / f"{plan.run}.json"
            if manifest.exists():
                reset_at = json.loads(manifest.read_text())["reset_at"]
                if reset_at is not None:
                    sleep(max(0, WASHOUT - (time() - datetime.fromisoformat(reset_at).timestamp())))
                continue
            stop = Event()
            worker = Thread(target=workload, args=(plan, stop, int(time()), {}))
            worker.start()
            try:
                config = collect_run(output, plan.run, "test", plan.scenario,
                                     args.seconds, protocol["ranking_config"])
                protocol["ranking_config"] = config
                protocol_file.write_text(json.dumps(protocol, indent=2) + "\n")
            finally:
                stop.set()
                worker.join()
            if plan.scenario != "healthy":
                sleep(WASHOUT)


if __name__ == "__main__":
    main()
