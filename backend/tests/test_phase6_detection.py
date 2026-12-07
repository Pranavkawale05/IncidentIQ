from datetime import datetime, timedelta, timezone

from backend.app.detection import Observation
from evaluation.experiment import Example, Manifest, Run
from evaluation.phase6.collect import PORTS, schedule
from evaluation.phase6.detection import evaluate, mask


def test_phase6_splits_hold_out_complete_independent_schedules():
    plans = schedule(642)
    assert plans == schedule(642)
    assert len({plan.seed for plan in plans}) == len(plans)
    assert {plan.workload for plan in plans[:4]} == {"steady", "variable", "burst", "low"}
    assert all(plan.scenario == "healthy" for plan in plans[:4])
    for split in ("validation", "test"):
        selected = [plan for plan in plans if plan.run.startswith(split)]
        assert {plan.scenario for plan in selected} == {*PORTS, "healthy"}
        assert sum(plan.mask_inventory for plan in selected) == 1


def test_missing_telemetry_breaks_confirmation_without_overwriting_capture():
    start = datetime(2026, 12, 7, tzinfo=timezone.utc)
    ticks = [start + timedelta(seconds=5 * index) for index in range(6)]
    points = [
        Observation(service="inventory", timestamp=stamp, requests_per_second=1, error_ratio=1, p95_ms=100)
        for stamp in ticks
    ]
    manifest = Manifest(
        run="test-01", split="test", source="local_simulated_demo_prometheus", start=start, end=ticks[-1],
        step_seconds=5, lookback_seconds=30, affected_services=["inventory"],
        fault_onset=(ticks[0], ticks[0]), fault_reset=(ticks[4], ticks[5]),
        replay_gap=(ticks[1], ticks[2]),
    )
    observed = Run(manifest, points)
    replay = mask(observed)
    assert replay.observations[1].values is None
    assert observed.observations[1].values == (1, 1, 100)
    scores = {
        manifest.run: [
            (Example(point, None, manifest.label(point)), 1.0, 0.1)
            if point.values is not None else (Example(point, None, manifest.label(point)), None, None)
            for point in replay.observations
        ],
    }
    eligible = {(point.service, point.timestamp) for point in points}
    result = evaluate([replay], scores, lambda row: "shared", {"shared": 1}, 2, 3, eligible)
    assert result["detection_delays_seconds"] == [15]
    assert result["confusion"] == {"tp": 1, "tn": 0, "fp": 0, "fn": 2}
