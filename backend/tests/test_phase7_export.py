import json
from pathlib import Path

import pytest

from evaluation.phase7_export import RUNBOOKS, encode, project_detector

ROOT = Path(__file__).resolve().parents[2]


def test_public_projection_references_and_capture_boundaries():
    raw = (ROOT / "frontend/replay/public-v2.json").read_text()
    data = json.loads(raw)
    assert encode(data) == raw
    assert data["version"] == "public-replay-v2"
    assert len({s["detector"]["id"] for s in data["scenarios"]}) == 6
    assert {r["id"] for r in data["runbooks"]} == RUNBOOKS
    for scenario in data["scenarios"]:
        capture = scenario["detector"]
        assert all(capture["start"] <= p["timestamp"] <= capture["end"] for p in capture["points"])
        if scenario["id"] == "healthy":
            assert capture["fault"] is None and capture["reset"] is None
            assert scenario["archive"] is None
        else:
            assert capture["start"] < capture["fault"] < capture["reset"] < capture["end"]
        report = scenario["report"]
        if report:
            assert report["source"] == scenario["archive"]["id"] != capture["id"]
            assert report["timestamp"] < scenario["archive"]["timestamp"]
            assert {ref for f in report["facts"] for ref in f["references"]} == {
                e["alias"] for e in report["evidence"]
            }


@pytest.mark.parametrize("value", ["http://localhost", "0123456789abcdef", "/Users/example/private", float("nan")])
def test_public_encoding_rejects_unsafe_values(value):
    with pytest.raises(ValueError):
        encode({"value": value})


def test_detector_preserves_missingness_and_rejects_duplicate_observations(tmp_path):
    (tmp_path / "ground_truth").mkdir()
    (tmp_path / "telemetry").mkdir()
    start = "2026-12-07T00:00:00+00:00"
    end = "2026-12-07T00:00:05+00:00"
    (tmp_path / "ground_truth/test-06.json").write_text(json.dumps({
        "scenario": "healthy", "run": "test-06", "split": "test", "start": start,
        "end": end, "fault_onset": None, "fault_reset": None, "workload": "variable", "replay_gap": None,
    }))
    sample = json.dumps({"service": "gateway", "timestamp": start,
                         "requests_per_second": 0, "p95_ms": None, "error_ratio": None})
    file = tmp_path / "telemetry/test-06.jsonl"
    file.write_text(sample)
    assert project_detector(tmp_path, "test-06", "healthy")["points"][0]["p95_ms"] is None
    file.write_text(f"{sample}\n{sample}")
    with pytest.raises(ValueError, match="duplicate"):
        project_detector(tmp_path, "test-06", "healthy")
