"""Export allowlisted numeric lab telemetry and facts for the static portfolio."""

import argparse
import asyncio
import json
from pathlib import Path

from backend.app.ai_provider import Provider
from backend.app.ai_retrieval import Knowledge
from backend.app.ai_workflow import Workflow
from backend.app.detection import Observation
from backend.app.rca_rank import Investigation

SCENARIOS = {"inventory_error": "Inventory local error"}


async def export(data: Path) -> dict:
    detection = data / "phase6-642"
    rca = data / "phase6-rca-642"
    metric_run = "test-03"
    archive_run = "07"
    ground = json.loads((detection / "ground_truth" / f"{metric_run}.json").read_text())
    archive_ground = json.loads((rca / "ground_truth" / f"{archive_run}.json").read_text())
    if ground["scenario"] != archive_ground["scenario"] or ground["scenario"] not in SCENARIOS:
        raise ValueError("Replay requires a matching allowlisted lab scenario")
    points = [Observation.model_validate_json(line).model_dump(mode="json")
              for line in (detection / "telemetry" / f"{metric_run}.jsonl").read_text().splitlines()]
    snapshots = json.loads((rca / "telemetry" / f"{archive_run}.json").read_text())
    archive = next(Investigation.model_validate(row["investigation"]) for row in snapshots
                   if row["investigation"]["status"] == "ranked")
    provider = Provider()
    provider.mode = "deterministic"
    knowledge = Knowledge(Path("runbooks/catalog.json"), Path(".incidentiq/no-models"),
                          Path(".incidentiq/no-index"))
    report, steps, _ = await Workflow(knowledge, provider).run(archive, [])
    # Only canonical fact text from numeric metrics and the validated cause are in this export.
    # Raw evidence, labels, full references, endpoint URLs and local IDs stay in the lab.
    facts = [fact.text for fact in report.facts
             if fact.id == "probable-cause" or fact.id.startswith(("observed-5xx:", "observed-p95:"))]
    return {
        "version": "portfolio-replay-v1", "scenario": SCENARIOS[ground["scenario"]],
        "capture": {"start": ground["start"], "fault": ground["fault_onset"][1],
                    "reset": ground["fault_reset"][1], "end": ground["end"]},
        "points": points, "report": {"mode": report.execution_mode, "cause": report.probable_cause,
                                    "facts": facts, "trace_count": len(archive.traces),
                                    "citation_count": len(report.citations), "workflow_steps": len(steps)},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=Path("evaluation/data"), type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(asyncio.run(export(args.data)), indent=2) + "\n")


if __name__ == "__main__":
    main()
