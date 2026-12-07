"""Export measured aggregates for the dashboard without raw evidence or labels."""

import argparse
import json
from pathlib import Path
from statistics import median


def read(path: Path) -> dict:
    return json.loads(path.read_text())


def compact_ai(cases: dict) -> dict:
    rows = list(cases.values())
    fields = ("schema_valid", "references", "valid_references", "numeric_claims_checked",
              "numeric_claims_grounded", "tools", "tools_succeeded")
    called = [row for row in rows if row["mode"] == "ollama"]
    return {
        **{field: sum(row[field] for row in rows) for field in fields},
        "cases": len(rows),
        "expected_abstentions": sum(row["expected"] is None for row in rows),
        "correct_abstentions": sum(row["expected"] is None and row["cause"] is None for row in rows),
        "correct_attributions": sum(row["expected"] is not None and row["cause"] == row["expected"] for row in rows),
        "unsupported_attributions": sum(row["cause"] is not None and row["cause"] != row["expected"] for row in rows),
        "median_ms": median(row["elapsed_ms"] for row in rows),
        "real_model_calls": len(called),
        "input_tokens": sum(row["usage"]["input_tokens"] or 0 for row in called if row["usage"]),
        "output_tokens": sum(row["usage"]["output_tokens"] or 0 for row in called if row["usage"]),
    }


def without_cases(groups: dict) -> dict:
    return {key: {field: value for field, value in row.items() if field != "cases"}
            for key, row in groups.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("evaluation/data"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.data
    detection = read(root / "phase6-642/detection.json")
    rca = read(root / "phase6-rca-642/results.json")
    external = read(root / "rcaeval-v2/results.json")
    retrieval = read(root / "phase6-ai-deterministic/results.json")
    ai = read(root / "phase6-ai-llama3/results.json")["investigation"]
    summary = {
        "version": "phase6-2026-12-07",
        "detection": {"version": detection["version"], "dataset": detection["dataset"],
                      "splits": detection["splits"],
                      "methods": {key: {field: value for field, value in row.items()
                                        if field not in ("alert_openings", "detection_delays_seconds")}
                                  for key, row in detection["methods"].items()}},
        "rca": {"version": rca["version"], "healthy_controls": rca["healthy_controls"],
                "all_services": without_cases(rca["all_services"]), "http_only": without_cases(rca["http_only"])},
        "external": external,
        "retrieval": {"documents": retrieval["documents"], "embedding": retrieval["embedding"],
                      "questions": len(retrieval["retrieval"]["keyword"]["cases"]),
                      "methods": without_cases(retrieval["retrieval"])},
        "investigation": {"model": ai["model"], "drafts_rejected": ai["malformed_drafts_rejected"],
                          "modes": {mode: compact_ai(ai[mode]) for mode in ("deterministic", "ollama_assisted")}},
    }
    args.output.write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
