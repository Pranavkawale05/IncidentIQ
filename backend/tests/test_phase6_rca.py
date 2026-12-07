import json
from io import BytesIO

import pytest

from evaluation.phase6.rcaeval import evaluate, infer, parse_metrics


class MetricArchive:
    def open(self, _member):
        return BytesIO(b"time,service_cpu,time\n99,1,98\n")


def test_external_adapter_rejects_conflicting_time_columns():
    with pytest.raises(ValueError, match="Conflicting duplicate timestamps"):
        parse_metrics(MetricArchive(), "data.csv", 100)


def test_metrics_only_hybrid_abstains_and_scorer_counts_it():
    telemetry = {
        "candidates": ["first", "second"],
        "series": {
            "first_cpu": [[offset, float(offset >= 0)] for offset in range(-10, 10)],
            "second_cpu": [[offset, 0.25] for offset in range(-10, 10)],
        },
    }
    predicted = infer(json.loads(json.dumps(telemetry)))
    assert predicted["predictions"]["incidentiq_anomaly"] == ["first"]
    assert predicted["predictions"]["incidentiq_hybrid"] == []
    result = evaluate({"opaque": {"service": "first"}}, {"opaque": predicted})
    assert result["methods"]["incidentiq_anomaly"]["top1"] == 1
    assert result["methods"]["incidentiq_hybrid"]["abstention_rate"] == 1
