# Phase 7 public data provenance

`frontend/replay/public-v2.json` uses schema `public-replay-v2` and benchmark snapshot `phase6-2026-12-07`. It is an allowlisted projection from prior controlled local experiments. A fresh build can use the checked-in projection without the source archives.

| Scenario | Detector trial | Workload | Independent RCA trial |
| --- | --- | --- | --- |
| Inventory latency | test-01 | steady | rca-09 |
| PostgreSQL query errors | test-02 | variable | rca-10 |
| Inventory local errors | test-03 | burst | rca-07 |
| Orders local errors | test-04 | low | rca-08 |
| Gateway local errors | test-05 | steady | rca-11 |
| Healthy workload control | test-06 | variable | rca-12, no incident snapshots |

Each held-out detector capture has 51 observations on the original UTC axis. Metric values and nulls are carried through. The Gateway recording can separately apply the prespecified evaluation-only mask to Inventory. Traffic observed after a reset is shown as the recovery stage. Rolling samples can still include earlier requests.

The RCA panels use the latest archived snapshot for each selected trial and apply the existing span-link algorithm to summarize observed calls. They export allowlisted services, candidate scores, evidence quality, recorded incident status and timestamps, threshold scores and dependency counters. The snapshots omit later recovery records. The control is an independent empty capture.

The Inventory report reproduces the first ranked snapshot of rca-07 using the existing bounded deterministic pipeline and the same BM25-only configuration as the Phase 6 replay. The exporter compares canonical facts, cause, sample count, citation count and step count to the checked-in historical excerpt before adding public evidence aliases. The report and displayed RCA details have separate snapshot times. This offline reproduction provides the step outcomes and guidance. Original report duration and persistent version history are unavailable.

The ten runbooks come from explicitly reviewed IDs in the authored production catalog. Prompt-injection fixtures and the benchmark retrieval corpus stay outside the build. The exporter selects fields by name, validates records and UTC chronology, rejects unsafe string patterns and non-finite numbers, and discards original correlation IDs, spans, raw logs and local paths. Report links map only to local public aliases. Benchmark counts come from the existing Phase 6 scorecard and documented Phase 6 operational measurements.

## Reproduce on the artifact host

```sh
.incidentiq/phase6-venv/bin/python -m evaluation.phase7_export --output .incidentiq/public-v2-check.json
cmp .incidentiq/public-v2-check.json frontend/replay/public-v2.json
.incidentiq/phase6-venv/bin/python -m pytest -q backend/tests/test_phase7_export.py
```

The export requires both ignored capture directories and reads the historical replay as an integrity check. If they are unavailable, retain the committed projection. This command does not collect telemetry or invoke an LLM.

[Phase 6 benchmark protocol](FINAL_BENCHMARKS.md) · [Phase 7 architecture](PHASE7_PUBLIC_ARCHITECTURE.md)
