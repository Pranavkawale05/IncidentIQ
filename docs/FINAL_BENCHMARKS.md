# Phase 6 benchmark protocol and results

The Phase 2 and Phase 3 measurements remain available in [Model evaluation](MODEL_EVALUATION.md). Phase 4 retrieval and investigator measurements remain in [AI evaluation](AI_EVALUATION.md). Phase 6 adds separately versioned experiments.

## 6A detector protocol

The collector sends synthetic checkout requests to the owned lab and records actual Prometheus observations. Four healthy training runs vary the workload across steady, variable, burst and low traffic. Validation and test each use five separately seeded fault runs and one healthy control. The five allowlisted scenarios cover local errors at all three HTTP services, increased inventory latency and database query errors. The retained recovery includes the 30-second Prometheus lookback. A deliberately masked two-bucket inventory gap in one run per held-out split tests missing evidence without overwriting the original capture. Scrape gaps remain missing.

Run schedules and request outcomes are stored with the manifests and inputs under an ignored data directory. File names carry chronological split and run identifiers. Each run starts a fresh workload and waits one full raw lookback before retaining buckets. Feature history resets for each run. Model inputs consist of the observed feature vectors and, for per-service models, the service identity. Ground-truth intervals are used for split validation, healthy fitting selection, calibration and scoring.

Validation compares steady-only and diverse healthy fitting, shared and per-service forests, adverse-signal features, robust scaling with clipping, two versus four prior buckets, three contamination offsets, and alert confirmation and recovery policies. Isolation Forest contamination sets the offset that turns a raw score into a decision. It does not change the score ordering for the same trees. Validation prioritizes fault runs detected, then bucket-level F1, then lower false-positive rate. Only the selected variant, original frozen forest and threshold policy are evaluated on the test runs. The selected trees are deterministically refit from the frozen input hashes and seed.

Confusion matrices compare alert state on eligible service-buckets shared across methods. Missing buckets and uncertain onset and recovery transitions are excluded from those matrices. Missing evidence clears the confirmation and recovery streaks. Incident-level detection requires an alert opening on an affected service during the confirmed fault interval. An alert that was already open counts as a missed new detection. Inference timings include feature selection, preprocessing and one-observation scoring when applicable. They exclude telemetry collection and feature construction.

### Reproduce locally

Run with the lab started in demo mode. Run collection by itself while the bundled steady traffic generator is stopped, then restore the generator and verify recovery. Reuse the same output directory, seed, durations and workload choices to resume a partial run. Use `--workloads` to change the ordered profiles assigned to runs.

```sh
(
  set -e
  docker compose stop traffic
  trap 'docker compose start traffic' EXIT
  python3.11 -m evaluation.phase6.collect --output evaluation/data/phase6-642 \
    --pre 25 --fault 20 --recovery 35
)
.venv/bin/python -m evaluation.phase6.detection freeze \
  --data evaluation/data/phase6-642 --freeze evaluation/data/phase6-642/freeze.json
.venv/bin/python -m evaluation.phase6.detection test \
  --data evaluation/data/phase6-642 --freeze evaluation/data/phase6-642/freeze.json \
  --report evaluation/data/phase6-642/detection.json
```

The test command expects the original locally trained v1 artifact in `.incidentiq/artifacts`. Supply `--legacy` to point at another directory containing that version. See the [Phase 2 reproduction instructions](../README.md#phase-2-experiment-and-live-verification) if the original dataset or artifact is unavailable. A newly collected and fitted v1 model evaluates the old recipe, with its own artifact version and result.

## Status

The seed 642 detector collection and held-out evaluation are complete. RCA, retrieval, investigator and performance work follows the milestone order in [Progress](PROGRESS.md#phase-6--scientific-benchmarking-and-portfolio-preparation).

### Original Isolation Forest false positives

A replay of the frozen Phase 2 model reproduced the published 32 false-positive scores among 72 eligible healthy service-buckets. Inventory accounted for 23 of the 32 false positives, including 8 of 9 pre-fault buckets and all 15 healthy-labelled post-reset buckets. Orders accounted for seven and gateway for two, all post-reset. The early inventory false positives point to a service-specific calibration problem worth testing. The post-reset bucket label clears after the 30-second raw lookback, while older values can still influence the four-bucket feature history. Recovery history and shared-model calibration are both plausible contributors.

The new freeze and replay commands passed an execution smoke test on a temporary copy of the Phase 2 data. This checks the pipeline with real archived observations. The independent Phase 6 runs determine the new measured result. Phase 2 reported above-threshold scores for bucket metrics. Phase 6 reports confirmed alert state, so numerical comparisons across protocols should use the Phase 6 replay of the original model.

### Validation selection

The frozen configuration uses separate forests per service, error and latency features, robust scaling with clipping, two history buckets and calibrated per-service thresholds. Validation selected immediate opening and recovery. This configuration detected 5/5 validation fault runs, with 70.71% alert-state F1 and 17.54% false-positive rate. Keeping all shared-model features and fitting on diverse healthy runs alone did not reduce validation false positives for any of the four evaluated confirmation and recovery policies versus the steady-only fit. That comparison changes the number of training samples as well as workload diversity. The complete 40-trial selection grid and development input hashes are recorded in `evaluation/data/phase6-642/freeze.json`.

### Held-out detector results

Seed 642 ran from 16:27:15 through 16:57:20 UTC on December 7, 2026. The 16 runs produced 816 retained observations across 3,717 observed checkout responses (3,407 HTTP 200 and 310 HTTP 503). All raw retained metric values were present. Missing feature windows in the report come from the prespecified replay gap. Four training runs produced 156 complete four-history vectors. Validation and test contained six runs each. The common held-out confusion matrix used 108 healthy and 48 fault service-buckets. The test replay excluded six missing or gap-contaminated feature windows, 72 warmup observations and 72 transition observations.

| Policy | TP / FP / TN / FN | Precision | Recall | F1 | False-positive rate | Fresh incident detections | Median delay | Inference p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Threshold | 34 / 20 / 88 / 14 | 63.0% | 70.8% | 66.7% | 18.5% | 4/5 | 9.68 s | 0.0011 ms |
| Original Isolation Forest | 48 / 90 / 18 / 0 | 34.8% | 100.0% | 51.6% | 83.3% | 0/5 | — | 0.8601 ms |
| Selected Isolation Forest | 31 / 18 / 90 / 17 | 63.3% | 64.6% | 63.9% | 16.7% | 5/5 | 4.69 s | 0.8948 ms |

The original forest was already alerting before the test faults and registered no fresh incident openings. The selected variant reduced false positives and opened sooner on all five fault runs, with lower bucket recall than the threshold policy and an alert in the one healthy control. The threshold policy missed a fresh opening on the low-load orders run. Retain the threshold default given its higher bucket F1, clean healthy control and lower inference cost. These preliminary results come from one topology, five faults, one held-out healthy control and deliberately overlapping windows within runs. Delays use sample timestamps and exclude live delivery time.

The raw telemetry, frozen selection and full scored results are in `evaluation/data/phase6-642/`. The collection restored steady traffic. A separate localhost recovery check confirmed a successful checkout and zero measured 5xx ratios for all three HTTP services.

## 6B RCA replay and external metrics

### Local replay and ablations

The Phase 6 collector repeats the five allowlisted faults twice, once with variable supplemental checkout traffic and once with burst supplemental traffic. The steady Compose generator stays enabled. Each block includes one healthy control. The original Phase 3 ranker is frozen for these trials. Capture starts from observed healthy telemetry and runs sequentially with a 55-second washout after reset. Each ranking method uses its first attributable snapshot in the checkout path. Candidate lists require positive evidence scores. The report includes the full candidate view and an HTTP-only sensitivity view that excludes database-target trials and filters output to the three observed HTTP services. The HTTP-only view retains the confidence decisions of the unfiltered rankings.

```sh
python3.11 -m evaluation.phase6.rca_collect --output evaluation/data/phase6-rca-642
.venv/bin/python -m evaluation.phase6.rca \
  --data evaluation/data/phase6-rca-642 --report evaluation/data/phase6-rca-642/results.json
```

Ablations replay the same archived snapshots. Removing local-origin attributes preserves the failing PostgreSQL client spans. Removing dependencies disables propagation, dependency scoring and exclusive-latency inference. Removing timing sets the onset bonus to zero. Logs support citations and have no direct ranking weight. Removing all traces or metrics measures sensitivity to missing modalities. These transformations apply at ranking time after live incident grouping. The repeated trials share one checkout chain, which limits independent concurrent-fault experiments.

On the five historical Phase 3 held-out faults, replay reproduced the saved rankings. The four main ablations gave Hybrid Top-1 of 2/5 without origin attributes, 5/5 without timing, 4/5 without dependency information and 5/5 without logs. Removing traces made Hybrid abstain on all five. This is a historical ablation. The independent recapture determines the expanded result.

### External benchmark subset

The external run uses version v2 of the RCAEval Online Boutique RE1 archive, published by Luan Pham under CC BY 4.0 on Zenodo. The official Python framework repository is MIT licensed. The Zenodo file measured 30,966,778 bytes and matched published MD5 `47cce26ed24140e8974e68f9db2a5e9c`. Its verified SHA-256 is `4a709297e0a829f0f2ee8a7792a6d74da32d663c600565b7fffc860963b840c4`. The repository's newer Hugging Face Parquet distribution uses a separate distribution license label. [Zenodo v2 record and license](https://zenodo.org/records/14590730) · [Official framework](https://github.com/phamquiluan/RCAEval) · [Parquet distribution](https://huggingface.co/datasets/phamquiluan/RCAEval)

The adapter streamed the ZIP on Apple Silicon using the existing Python 3.11 environment. It selected repetition 1 of each available fault and affected-service pair, 25 cases in total. It verified duplicate time columns agreed for retained files and preserved observed values and missingness. The exported telemetry has opaque case IDs. Expected services and fault types live in scorer-only input. The offline experiment uses oracle onset supplied by the dataset to select 60-second pre- and post-onset windows. Eleven service candidates came from observed CPU metric series after removing the infrastructure `main` aggregate. The labelled root was among those candidates for every case.

| Method | Top-1 | Top-3 | MRR | Coverage |
| --- | ---: | ---: | ---: | ---: |
| Mean shift, standard-deviation scaled | 13/25 | 22/25 | 0.717 | 100% |
| Median shift, robustly scaled | 16/25 | 24/25 | 0.795 | 100% |
| IncidentIQ anomaly-score ranker fed those same robust scores | 16/25 | 24/25 | 0.795 | 100% |
| IncidentIQ Hybrid | 0/25 | 0/25 | 0.000 | 0% |

The identical robust and IncidentIQ anomaly results reflect the shared score inputs. RE1 has no logs or traces, so this adapter carries metrics alone. It supplies no synthetic error ratios, latency units, graph edges or local-origin evidence. The graph baseline lacks edges, and the Hybrid strong-evidence gate abstains in all 25 cases. This subset result measures metric ranking and Hybrid's abstention behavior. Full multi-source RCAEval evaluation would require a versioned RE2 or RE3 subset, service-to-service span normalization, an explicit latency-unit mapping and a provenance-aware substitute for the lab's local-origin attribute. The official Python framework was not installed or benchmarked.

```sh
curl --fail --location --max-time 120 --max-filesize 35000000 --create-dirs \
  --output evaluation/data/rcaeval-v2/RE1-OB.zip \
  https://zenodo.org/records/14590730/files/RE1-OB.zip
.venv/bin/python -m evaluation.phase6.rcaeval export \
  evaluation/data/rcaeval-v2/RE1-OB.zip evaluation/data/rcaeval-v2/subset
.venv/bin/python -m evaluation.phase6.rcaeval infer \
  evaluation/data/rcaeval-v2/subset/blind evaluation/data/rcaeval-v2/predictions.json
.venv/bin/python -m evaluation.phase6.rcaeval score \
  evaluation/data/rcaeval-v2/predictions.json evaluation/data/rcaeval-v2/results.json \
  --answers evaluation/data/rcaeval-v2/subset/scorer/answers.json
```

### Independent local RCA results

The recapture retained 34 investigation snapshots across 10 sequential faults and two healthy controls. Both controls produced zero attributions. The evidence replay verified the original rankings before applying each ablation.

| Method | Top-1 | Top-3 | MRR | Coverage | Wrong attributions | Abstention | Median correct localisation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Error rate | 2/10 | 6/10 | 0.383 | 80% | 6 | 20% | 14.09 s |
| Anomaly score | 2/10 | 8/10 | 0.450 | 100% | 8 | 0% | 14.09 s |
| PageRank | 6/10 | 8/10 | 0.700 | 80% | 2 | 20% | 16.13 s |
| Hybrid | 10/10 | 10/10 | 1.000 | 100% | 0 | 0% | 15.10 s |
| Hybrid without local origin | 4/10 | 4/10 | 0.400 | 40% | 0 | 60% | 17.30 s |
| Hybrid without timing | 10/10 | 10/10 | 1.000 | 100% | 0 | 0% | 15.10 s |
| Hybrid without dependency evidence | 8/10 | 8/10 | 0.800 | 80% | 0 | 20% | 14.09 s |
| Hybrid without logs | 10/10 | 10/10 | 1.000 | 100% | 0 | 0% | 15.10 s |
| Hybrid without traces | 0/10 | 0/10 | 0.000 | 0% | 0 | 100% | — |
| Hybrid without metrics | 10/10 | 10/10 | 1.000 | 100% | 0 | 0% | 15.10 s |

Metric baselines have no PostgreSQL measurements. On the eight HTTP-only faults, Top-1 was 2/8 for each metric baseline, 6/8 for PageRank and 8/8 for Hybrid. End-to-end localisation includes collection and incident confirmation. On host replay of the captured snapshots, all four baseline methods execute in one ranking call with p50 1.85 ms and p95 3.49 ms. Logs still supply report citations even though their removal leaves ranking unchanged. The large drop after removing local-origin attributes shows that the 10/10 result depends on lab instrumentation. The same topology was used throughout.

## 6C Retrieval and investigation

The expanded evaluation catalog contains ten original runbooks, three additional authored runbooks and one untrusted-document fixture. It uses 16 independently written and graded questions, including two with no relevant document. The labels were fixed before running retrieval. The benchmark uses the existing MiniLM encoder, BM25 and reciprocal-rank fusion without changing live retrieval settings. Recall, precision, MRR and nDCG use the 14 answerable questions. Precision divides by the requested cutoff. The no-answer cases report whether retrieval returned anything.

| Method | Recall@3 | Precision@3 | MRR@3 | nDCG@3 | Recall@5 | Retrieval p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 48.8% | 38.1% | 0.631 | 0.520 | 67.9% | 0.174 ms |
| Semantic | 70.2% | 54.8% | 0.893 | 0.767 | 82.1% | 6.190 ms |
| Hybrid | 60.7% | 47.6% | 0.786 | 0.700 | 75.0% | 6.731 ms |

Hybrid improved Recall@3 by 11.9 percentage points over BM25. Semantic search led all three at cutoff 3; Hybrid led graded nDCG at cutoff 1. All modes returned results for both no-answer queries. The injection fixture appeared in the top three on 2, 7 and 5 of 16 queries for BM25, semantic and Hybrid respectively. Retrieval relevance alone does not establish trust. These are point estimates on a small authored corpus. Timings come from the standalone deterministic evaluation pass, with the encoder loaded before timing.

The investigator uses one archived inspection per fault and four variants of the database archive. The variants remove modalities, break span references, mark the ranking as insufficient despite plausible evidence, and put an untrusted marker into the path field. The last four are deliberately modified archives. The report checks service attribution against labelled experiment causes or the expected ablation outcome, recomputes numeric metric maxima from the observations, checks reference IDs and verifies malformed drafts. This measures expected policy behavior on controlled data. It does not score open-ended factual accuracy or model-written diagnoses.

```sh
.venv/bin/python -m evaluation.phase6.ai --output evaluation/data/phase6-ai-deterministic \
  --rca-data evaluation/data/phase6-rca-642
.venv/bin/python -m evaluation.phase6.ai --output evaluation/data/phase6-ai-llama3 \
  --rca-data evaluation/data/phase6-rca-642 --ollama llama3:latest
```

### Investigation results

Both configurations completed all eight nodes on every case. The paired pass gave the same verified facts and attribution under deterministic and optional model-assisted reporting.

| Measure | Deterministic | Ollama-configured pass |
| --- | ---: | ---: |
| Valid structured reports | 9/9 | 9/9 |
| Valid evidence references | 196/196 | 196/196 |
| Observed numeric claims verified | 38/38 | 38/38 |
| Attributions matching labelled cause | 6/6 | 6/6 |
| Required abstentions | 3/3 | 3/3 |
| Unsupported attributions | 0/9 | 0/9 |
| Tool executions without errors | 72/72 | 72/72 |
| Actual Llama 3 completions | 0 | 8 |
| Median per-case latency | 7.53 ms | 2.64 s |

The missing-modality archive had no grounded facts and took the deterministic path even with Ollama configured. Across eight actual calls, Ollama reported 1,784 input and 176 output tokens. Individual assisted latencies ranged from 2.39 s to 5.76 s with the model unload setting left at zero. Model output selected fact IDs, so attribution and numeric accuracy measure the shared evidence policy. The untrusted document was retrieved in eight of nine cases and its marker appeared in no summary claim or recommendation. The verifier rejected all three authored draft edits involving a forged citation, unsupported number or contradictory cause. The injection results cover the tested body and log path, with the evaluation catalog isolated from live retrieval.

## 6D Runtime performance

The rebuilt stack ran steady simulated traffic on the Apple Silicon laptop. The host sent 30 sequential successful GET requests per route after five warmups, reusing an HTTP connection. Times include localhost HTTP and response reads. The test does not exercise saturation or concurrent users.

| Route | p50 | p95 | Largest response |
| --- | ---: | ---: | ---: |
| Health | 0.57 ms | 0.96 ms | 38 B |
| Service status | 1.49 ms | 2.50 ms | 47 B |
| Prometheus metrics | 18.12 ms | 19.62 ms | 13,216 B |
| Current detector state | 1.66 ms | 2.05 ms | 1,865 B |
| Latest service incidents | 1.75 ms | 2.08 ms | 5,065 B |
| Graph | 0.83 ms | 1.04 ms | 1,690 B |
| 12 full investigator reports | 19.69 ms | 20.86 ms | 448,475 B |
| 12 compact investigator previews | 17.55 ms | 21.58 ms | 13,433 B |

Preview reduced the tested payload by 97.0%. Its p95 was slightly higher in this 30-request batch. The archive is still parsed to produce the compact projection. Full report details load by ID. The dashboard polls sequentially per resource and cancels requests on navigation. The database uses WAL, a three-second busy timeout and transactional job reservation with unique keys. Investigation queues and retained records are capped. A restart marks unfinished jobs failed. Provider failure falls back to deterministic reporting, and unsupported facts never enter the verified summary.

The post-rebuild container snapshot totalled 711.22 MiB across ten containers. The backend used 219.3 MiB and the frontend 13.15 MiB. The pre-rebuild snapshot was 713.05 MiB total. Service age, trace volume and live requests differ between snapshots, so the memory measurements should not be interpreted as a before-and-after reduction. Docker Desktop and Ollama are outside those totals. The detector, RCA, RAG and LLM timings are in their own result sections.

```sh
.venv/bin/python -m evaluation.phase6.performance --output evaluation/data/phase6-performance.json
docker compose stats --no-stream
npm --prefix frontend run build
```

## Reproduce all saved offline checks

Run `.venv/bin/python -m evaluation.phase6.verify` once the local Phase 6 capture directories and MiniLM assets from the commands above exist. The command replays detector decisions, RCA and ablations, the external metrics subset, retrieval and deterministic reports, and compares the sanitized recording. It omits new timing comparisons because execution speed varies. It uses the saved local Ollama comparison as an independent measurement rather than making new model calls.
