# Phase 4 evaluation

## Protocol

The fixed `evaluation/ai_questions.json` set labels relevant source IDs for twelve questions about the authored catalog separately from retrieval code. Recall@3 is the mean share of labelled relevant documents in the first three results. MRR@3 is the mean reciprocal rank of the first relevant result, with zero for misses. Queries and labels are kept out of the corpus. The small catalog and overlap between questions and runbook vocabulary make this a focused coverage test.

Five authored evidence fixtures test grounded attribution, missing telemetry, ambiguity, an unresolved span reference and an injection-shaped log and trace. Expected cause and numeric evidence are specified separately in the evaluator. Four altered drafts test rejection of an unsupported number, an invalid citation, a contradictory cause and an unverified remediation. The fixture telemetry is synthetic. The held-out Phase 3 archive and the real live smoke are separate. Mock-provider failure tests do not contribute any LLM evaluation metrics.

Run with the installed Python 3.11 dependencies and optional local embeddings:

```sh
.venv/bin/python -m evaluation.ai_evaluate
.venv/bin/python -m evaluation.ai_evaluate --ollama llama3:latest
```

The second command requires an already-running local Ollama instance. Results are written to ignored `.incidentiq/ai/evaluation.json` and served via `GET /api/ai/evaluation`.

## Measured retrieval

| Mode | Questions | Recall@3 | MRR@3 |
| --- | ---: | ---: | ---: |
| BM25 keyword | 12 | 1.000 | 1.000 |
| MiniLM + FAISS semantic | 12 | 1.000 | 0.903 |
| Hybrid reciprocal rank fusion | 12 | 1.000 | 1.000 |

The hybrid tied BM25 on this set. The results do not establish a retrieval improvement on a larger or more ambiguous corpus.

## Measured investigation and grounding

Deterministic execution produced five valid structured reports and matched all five expected outcomes. Nineteen of nineteen factual references resolved. It correctly abstained on all three insufficient-evidence cases and rejected all four altered drafts. All 40 bounded tool invocations completed, including nine legitimate empty reads. In the run paired with local LLM comparison, deterministic median workflow time was **6.13 ms**, with a maximum of **8.29 ms**. These times exclude incident detection and service recovery.

Two real local `llama3:latest` executions used Ollama 0.15.5 with cloud disabled. Both returned validated highlight selections. The grounded report retained PostgreSQL and the ambiguous report retained abstention. These measure constrained selection over deterministic facts.

| Case | Deterministic | Model-assisted | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: |
| Grounded | 5.90 ms | 4,998.10 ms | 148 | 19 |
| Ambiguous | 8.26 ms | 1,823.04 ms | 123 | 15 |

The model-assisted timings include local model loading and inference. Ollama reported about 4,678 MiB across its model, KV cache and compute allocations. This is a sum of reported Metal buffer sizes, rather than total process memory. The temporary Ollama server was stopped after this comparison. The default local Compose app continued to use deterministic reports.

## Limits

The labelled comparison is small and measures a constrained output format. It cannot establish general factual accuracy or prompt-injection resistance under arbitrary prompts and documents. Incomplete archive evidence may lead to abstention even if another source could localize the fault. Citations verify the implemented templates against trusted archive fields, and operational decisions still require human review. Phase 4 used local inference and authored fixtures. Phase 6 evaluates a larger paired investigation set and a separate external metrics-only RCA experiment.

## Live investigation

The final local smoke took checkout from HTTP 200 to 503 and back to 200 with the bounded PostgreSQL demo fault. All eight workflow nodes completed. The deterministic report took **29.071 ms**, ranked PostgreSQL first at heuristic score 6, and cited the failed PostgreSQL span `235dcf4546c65024` in trace `5dc2db0462b7e972a59dfec2695ec9a7`. The archived gateway metric showed a peak 5xx ratio of **32.0%** in its anomalous windows. Hybrid retrieval returned the PostgreSQL, HTTP 5xx and Prometheus runbooks for manual review. The report also linked one explicitly reviewed Phase 3 smoke incident. The API retained the first version and the regenerated recovery version. [Validated report](http://127.0.0.1:8000/api/ai/reports/a7ca21dd-2c30-4644-b0a2-e5b83daf62bd)

One Docker stats snapshot measured approximately **767 MiB** total container memory, including **278 MiB** for the backend with local embeddings. Docker Desktop overhead is excluded.

## Phase 6 paired archive evaluation

See [the expanded retrieval and investigation benchmark](FINAL_BENCHMARKS.md#6c-retrieval-and-investigation) for the nine-case workflow, eight real Llama 3 completions and scoped injection results. The earlier authored-v1 artifact stays available.
