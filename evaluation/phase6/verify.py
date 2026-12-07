"""Reproduce Phase 6 scores and public exports from the captured local artifacts."""

import argparse
import asyncio
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.phase6 import detection, rca, rcaeval
from evaluation.phase6.ai import investigation, retrieval
from evaluation.phase6.export_replay import export
from backend.app.ai_retrieval import Knowledge

RUNTIME_TIMING_KEYS = {
    "inference_p50_ms", "inference_p95_ms", "pipeline_replay_p50_ms", "pipeline_replay_p95_ms",
    "p50_ms", "p95_ms", "elapsed_ms", "latency_ms",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def without_runtime_timings(value):
    if isinstance(value, list):
        return [without_runtime_timings(entry) for entry in value]
    if isinstance(value, dict):
        return {key: without_runtime_timings(entry)
                for key, entry in value.items() if key not in RUNTIME_TIMING_KEYS}
    return value


def check(name: str, actual, expected) -> None:
    if without_runtime_timings(actual) != without_runtime_timings(expected):
        raise ValueError(f"{name} replay differs from the recorded result")
    print(f"{name} replay passed", flush=True)


async def verify(data: Path, legacy: Path) -> None:
    artifacts = data / "phase6-642"
    rca_data = data / "phase6-rca-642"
    external = data / "rcaeval-v2"
    ai = data / "phase6-ai-deterministic"
    cache = Path(".incidentiq")
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as scratch:
        staging = Path(scratch)
        output = staging / "detector.json"
        with redirect_stdout(io.StringIO()):
            detection.test(artifacts, output, artifacts / "freeze.json", legacy)
        check("Detector", load(output), load(artifacts / "detection.json"))
        check("RCA and ablations", rca.evaluate(rca_data), load(rca_data / "results.json"))
        predictions = {path.stem: rcaeval.infer(load(path))
                       for path in (external / "subset/blind").glob("*.json")}
        score = rcaeval.evaluate(load(external / "subset/scorer/answers.json"), predictions)
        check("External metrics", score, load(external / "results.json"))
        knowledge = Knowledge(ai / "rag-catalog.json", cache / "ai/models", staging / "index")
        reference = load(ai / "results.json")
        check("Retrieval", retrieval(knowledge), reference["retrieval"])
        check("Deterministic investigation", await investigation(knowledge, rca_data, None), reference["investigation"])
        check("Static recording", await export(data), load(Path("frontend/replay/recorded.json")))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("evaluation/data"))
    parser.add_argument("--legacy", type=Path, default=Path(".incidentiq/artifacts"))
    args = parser.parse_args()
    asyncio.run(verify(args.data, args.legacy))


if __name__ == "__main__":
    main()
