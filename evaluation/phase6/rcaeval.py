"""Run a bounded metrics-only comparison on RCAEval v2 RE1-OB."""

import argparse
import json
from collections import defaultdict
from csv import reader
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from io import TextIOWrapper
from math import isfinite
from pathlib import Path, PurePosixPath
from statistics import fmean, median, pstdev
from zipfile import ZipFile

from backend.app.rca_rank import MetricEvidence, RankingConfig, rank

ARCHIVE_SHA256 = "4a709297e0a829f0f2ee8a7792a6d74da32d663c600565b7fffc860963b840c4"
WINDOW_SECONDS = 60
METHODS = ("mean_shift_z", "robust_shift", "incidentiq_anomaly", "incidentiq_hybrid")


def parse_metrics(archive: ZipFile, member: str, onset: int) -> dict:
    series = defaultdict(list)
    with archive.open(member) as raw:
        rows = reader(TextIOWrapper(raw, encoding="utf-8"))
        header = next(rows)
        times = [column for column, field in enumerate(header) if field == "time"]
        if not times:
            raise ValueError("External metric file lacks a time field")
        prior = None
        for row in rows:
            marks = {int(float(row[index])) for index in times}
            if len(marks) != 1:
                raise ValueError("Conflicting duplicate timestamps")
            stamp, = marks
            if prior is not None and stamp <= prior:
                raise ValueError("External timestamps must increase")
            prior = stamp
            if not onset - WINDOW_SECONDS <= stamp < onset + WINDOW_SECONDS:
                continue
            for field, raw_value in zip(header, row, strict=True):
                if field == "time" or not raw_value:
                    continue
                value = float(raw_value)
                if isfinite(value):
                    series[field].append([stamp - onset, value])
    candidates = sorted(field.removesuffix("_cpu") for field in series
                        if field.endswith("_cpu") and field != "main_cpu")
    return {"candidates": candidates, "series": dict(series)}


def export(archive_path: Path, output: Path) -> None:
    with archive_path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA256:
            raise ValueError("RCAEval archive checksum mismatch")
    blind = output / "blind"
    answers = output / "scorer"
    blind.mkdir(parents=True, exist_ok=False)
    answers.mkdir()
    labels = {}
    with ZipFile(archive_path) as archive:
        members = sorted(name for name in archive.namelist() if name.endswith("/1/data.csv"))
        if len(members) != 25:
            raise ValueError("Expected one repetition of each RE1-OB service/fault combination")
        for member in members:
            path = PurePosixPath(member)
            case = sha256(f"rcaeval-v2-re1ob:{path.parent}".encode()).hexdigest()[:16]
            onset = int(archive.read(str(path.with_name("inject_time.txt"))))
            payload = parse_metrics(archive, member, onset)
            (blind / f"{case}.json").write_text(json.dumps(payload, separators=(",", ":")))
            service, fault = path.parts[-3].rsplit("_", 1)
            labels[case] = {"service": service, "fault": fault}
    (answers / "answers.json").write_text(json.dumps(labels, indent=2))


def score_change(values: list[list[float]]) -> tuple[float, float] | None:
    before = [value for offset, value in values if offset < 0]
    after = [value for offset, value in values if offset >= 0]
    if min(len(before), len(after)) < 5:
        return None
    normal = fmean(before)
    robust = median(before)
    spread = median(abs(value - robust) for value in before) * 1.4826
    floor = max(abs(robust) * 1e-6, 1e-9)
    return (abs(fmean(after) - normal) / max(pstdev(before), floor),
            abs(median(after) - robust) / max(spread or pstdev(before), floor))


def infer(case: dict) -> dict:
    candidates = tuple(case["candidates"])
    changes = {service: [0.0, 0.0] for service in candidates}
    for field, values in case["series"].items():
        service, _, _metric = field.rpartition("_")
        if service not in changes:
            continue
        scores = score_change(values)
        if scores is not None:
            changes[service] = [max(a, b) for a, b in zip(changes[service], scores, strict=True)]
    metrics = [
        MetricEvidence(id=f"external:{service}", service=service,
                       timestamp=datetime.fromtimestamp(0, timezone.utc), error_ratio=None, p95_ms=None,
                       score=values[1], anomalous=values[1] >= 3, requests_per_second=None)
        for service, values in changes.items()
    ]
    rankings, _ = rank([], metrics, [], [], RankingConfig(), nodes=candidates)
    predicted = {
        name: [service for service in sorted(candidates, key=lambda node: (-changes[node][index], node))
               if changes[service][index] > 0]
        if any(values[index] >= 3 for values in changes.values()) else []
        for index, name in enumerate(METHODS[:2])
    }
    for ranking in rankings:
        name = {"anomaly_score": "incidentiq_anomaly", "hybrid": "incidentiq_hybrid"}.get(ranking.method)
        if name:
            predicted[name] = ([item.service for item in ranking.candidates if item.score > 0]
                               if ranking.status == "ranked" else [])
    return {"candidates": list(candidates), "predictions": predicted}


def evaluate(labels: dict, predictions: dict) -> dict:
    if labels.keys() != predictions.keys():
        raise ValueError("Predictions must cover exactly the exported opaque IDs")
    count = len(labels)
    report = {}
    for method in METHODS:
        ranks = []
        covered = 0
        for case, label in labels.items():
            candidates = predictions[case]["candidates"]
            ranking = predictions[case]["predictions"][method]
            if len(set(ranking)) != len(ranking) or set(ranking) - set(candidates):
                raise ValueError("Prediction violates the observed candidate set")
            covered += bool(ranking)
            service = label["service"]
            ranks.append(ranking.index(service) + 1 if service in ranking else None)
        top1 = ranks.count(1)
        report[method] = {
            "top1": top1 / count, "top3": sum(position in (1, 2, 3) for position in ranks) / count,
            "mrr": sum(1 / position for position in ranks if position is not None) / count,
            "coverage": covered / count, "attribution_errors": covered - top1,
            "abstention_rate": (count - covered) / count,
        }
    return {
        "version": "6b-external-re1ob-v1", "cases": count, "archive_sha256": ARCHIVE_SHA256,
        "candidate_counts": sorted({len(case["candidates"]) for case in predictions.values()}),
        "root_in_candidate_set": sum(label["service"] in predictions[case]["candidates"]
                                     for case, label in labels.items()),
        "methods": report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("export", "infer", "score"):
        command = commands.add_parser(action)
        command.add_argument("input", type=Path)
        command.add_argument("output", type=Path)
        if action == "score":
            command.add_argument("--answers", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "export":
        export(args.input, args.output)
        return
    if args.action == "infer":
        result = {path.stem: infer(json.loads(path.read_text())) for path in sorted(args.input.glob("*.json"))}
    else:
        result = evaluate(json.loads(args.answers.read_text()), json.loads(args.input.read_text()))
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    main()
