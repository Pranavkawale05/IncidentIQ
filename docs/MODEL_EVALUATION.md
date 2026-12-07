# Phase 2 model evaluation

## Experiment procedure

The dataset comes from Prometheus during real traffic through the local demo. The checkout workload is synthetic and the inventory fault is controlled. Training, validation and test are separate chronological runs. The collector writes service windows to `telemetry/` and UTC fault/reset timestamp brackets to `ground_truth/`. No ground-truth files are mounted into the detection worker.

The collector waits at least 30 seconds between runs, so the next run's first raw Prometheus window cannot reuse the preceding run's raw samples. The feature window starts empty in every run. Features use only that run's current and earlier aligned observations, with no interpolation or fill. The feature vectors within one run are correlated due to overlapping windows.

The Isolation Forest uses seed 42, 64 trees by default and up to 128 healthy vectors per tree. It sees healthy training vectors only. Validation is used to select the cutoff that maximizes sample F1 on eligible healthy and fault windows, with fewer false positives as the first tiebreaker and a higher cutoff as the second. All final comparisons score the same held-out runs. Statistical thresholds are specified in code or detector configuration.

## What the metrics mean

- A **sample** is one service at one five-second timestamp. Eligible observations have complete causal features. Positive timestamps fall between successful fault activation and the start of reset for services affected by the simulated scenario. The uncertain control intervals and the 30-second post-reset raw-window washout are excluded from sample classification. Pre-fault observations and samples after the washout are negatives. Precision is the fraction of alerts that are positive. Recall is the fraction of positives alerted. F1 is their harmonic mean. False-positive rate divides false positives by all eligible negatives. An undefined ratio is shown as a dash.
- An **incident-level result** counts a fault run as detected when any affected service opens a new consecutive anomaly sequence between fault onset and 30 seconds after reset. The comparison uses the same confirmation and recovery rules as the worker. Detection latency is the first confirmed sample's timestamp minus the fault activation response timestamp. The median is over detected runs. Live wall-clock notification also includes worker polling and query latency.
- **Inference latency** times one method's scoring call for one eligible feature vector, including each method's Python result construction. It excludes feature construction, storage, HTTP and polling. The report gives p50 and p95 on the host Python process.
- The evaluation reports missing telemetry, feature warmup, eligible classes and excluded transition counts separately. The last three apply after checking observation availability in that order.

A shared model pools the three services. A single steady traffic shape and a single controlled failure scenario limit the conclusions. Separate per-service models would each have few, overlapping training windows. A model trained on healthy telemetry with zero errors can have little opportunity to learn useful tree splits on the error-rate feature. Fault observations also reflect simultaneous changes in the latency histogram. Apparent sample counts therefore overstate the number of independent observations.

## Measured results from seed 42

Collected December 7, 2026, 08:17:10–08:32:20 UTC on the Apple Silicon local lab. Artifact `iforest-v1-6d4a04f6fcb334ef` used scikit-learn 1.7.2, 64 trees, 87 training vectors per tree, and a validation-calibrated threshold of 0.4774081631970832. The seeded repeat reproduced the estimator SHA-256 `0a6c6ccd904281564c8f5ea508f74b7bfcb9d070a0b89f5d65d8ddae620ba780`. The generated JSON report is available locally at `.incidentiq/artifacts/evaluation.json` and through `GET /api/evaluations`.

| Split | Runs | Observations | Missing | Warmup | Excluded transitions | Eligible healthy | Eligible fault |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 1 | 99 | 0 | 12 | 0 | 87 | 0 |
| Validation | 2 | 144 | 0 | 24 | 36 | 48 | 36 |
| Test | 3 | 216 | 0 | 36 | 54 | 72 | 54 |

| Method | TP / FP / TN / FN | Precision | Recall | F1 | False-positive rate |
| --- | --- | ---: | ---: | ---: | ---: |
| Threshold | 52 / 0 / 72 / 2 | 100.0% | 96.3% | 98.1% | 0.0% |
| Rolling Z-score | 22 / 0 / 72 / 32 | 100.0% | 40.7% | 57.9% | 0.0% |
| EWMA | 18 / 0 / 72 / 36 | 100.0% | 33.3% | 50.0% | 0.0% |
| Isolation Forest | 51 / 32 / 40 / 3 | 61.4% | 94.4% | 74.5% | 44.4% |

| Method | Detected runs | Median detection delay | Inference p50 | Inference p95 |
| --- | ---: | ---: | ---: | ---: |
| Threshold | 3/3 | 9.64 s | 0.0010 ms | 0.0014 ms |
| Rolling Z-score | 3/3 | 9.64 s | 0.0397 ms | 0.0450 ms |
| EWMA | 3/3 | 9.64 s | 0.0400 ms | 0.0450 ms |
| Isolation Forest | 3/3 | 9.64 s | 0.8098 ms | 0.8590 ms |

Each method scored 180 complete held-out vectors for the latency measurement. This includes 54 transition vectors excluded from the confusion matrix. For each method, the three confirmed detection delays were 9.54, 9.64 and 9.83 seconds.

The fixed threshold had the highest sample F1 for this sustained HTTP 503 scenario. Z-score and EWMA confirmed the initial shifts in all three runs, while their short rolling references adapted and flagged fewer later fault samples. Isolation Forest caught 51 of 54 eligible fault samples and also marked 32 of 72 eligible healthy samples abnormal. Three fault runs and correlated windows give too little evidence for a reliable estimate on new workloads. The threshold remains the default incident policy, and the other detectors are available for live comparison.
