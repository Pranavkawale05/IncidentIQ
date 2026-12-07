# Phase 4 investigation workflow

The dashboard starts a report for a Phase 3 correlated incident. Phase 3 remains responsible for candidate ranking. The workflow reads one frozen archive snapshot and the corresponding Phase 2 incident records. It runs for active and recovered incidents without having to query expired Jaeger traces.

```mermaid
flowchart LR
  Start --> Orchestration --> Metrics --> Logs --> Traces --> GraphRCA --> Knowledge --> Generation --> Verification --> End
```

These are nodes of a compiled LangGraph `StateGraph`. The typed state holds the frozen archive, scoped evidence views, reviewed history, retrieval hits, the canonical report, and the draft. The sequence is explicit and acyclic. The runner persists completed steps as LangGraph emits their updates. Fast runs can finish before the UI's next poll.

| Node | Read-only operation |
| --- | --- |
| Orchestration | Read member incident details for the selected correlated incident |
| Metrics | Read archived samples, including p95, 5xx ratio and Phase 2 anomaly scores |
| Logs | Read archived structured request logs |
| Traces | Read normalized archived traces and spans |
| Graph RCA | Read observed dependency edges and preserve the Phase 3 rankings |
| Knowledge | Search reviewed local history and retrieve relevant runbook chunks |
| Generation | Build the deterministic report, optionally asking one model to select a small set of existing summary fact IDs |
| Verification | Check the draft against canonical evidence and return the validated report |

Tools accept a UUID matching the selected incident, an optional allowlisted component, and a limit of 1–30. Only orchestration code can call them. The workflow caps tool calls at eight, uses a LangGraph recursion limit of 12, and gives graph execution a 45-second deadline. Retrieval and reviewed-history lookups have five-second deadlines. Remote inference uses bounded HTTP and can retry one connection failure. A provider problem returns a labelled deterministic fallback. An unexpected workflow error creates a terminal failed run with a sanitized error type. Report execution is capped at two concurrent jobs.

## Grounding and security

A PostgreSQL result requires a verified database failure span or another qualifying direct signal for the Phase 3 lead. The workflow abstains when the ranking is insufficient or its leading evidence cannot be checked against archived spans. Contradictory evidence remains visible. Propagation paths are checked against same-trace abnormal links and receive span citations. Canonical rendering derives numerical facts directly from archived metrics. The validator rejects altered facts, unknown citations, changed attribution, changed context and altered runbook actions.

An optional model receives only bounded, redacted, deterministic fact strings with short temporary IDs. It can choose their emphasis and ordering. Its schema cannot express new prose, evidence, tool calls, commands, remediation or a different cause. Qualitative claims outside these verified templates require human review. Remediation steps come from cited authored runbooks and are marked for manual review. The runtime has no tool for shell, arbitrary networking, SQL, fault control or infrastructure changes. Logs, spans and documents remain data and do not become instructions. LangSmith tracing is disabled during graph execution. Cloud access stays gated by explicit configuration.

SQLite stores a frozen input snapshot, report versions, citations, retrieved chunks, model usage metadata, workflow status and timing. Repeated requests reuse the latest version. Explicit regeneration appends a version unless a run is already in flight. A partial unique index blocks duplicate active jobs, and the archive retains up to 98 completed or failed reports plus two pending runs. A backend restart marks interrupted jobs failed. Only the investigator can write its own report records.

## Enable a model

The default `INCIDENTIQ_AI_PROVIDER=deterministic` consumes no LLM tokens.

For a local Ollama comparison, start your installed Ollama with cloud features disabled and confirm a local model is present. Ollama accepts a JSON schema in its chat endpoint and reports input and output token counts. [Ollama chat reference](https://docs.ollama.com/api/chat) · [Ollama local-only settings](https://docs.ollama.com/faq)

```sh
OLLAMA_NO_CLOUD=1 ollama serve
ollama list
.venv/bin/python -m evaluation.ai_evaluate --ollama llama3:latest
```

Use an available local model name in place of `llama3:latest`. To enable assisted reports in Compose, set `INCIDENTIQ_AI_PROVIDER=ollama` and `INCIDENTIQ_AI_MODEL=llama3:latest` in your local `.env`. Compose defaults to `http://host.docker.internal:11434` and the provider rejects arbitrary URLs and cloud-model suffixes. Recreate the backend and check `GET /api/ai/provider` for configuration. Verify actual inference from a report with `execution_mode: ollama`, the model identifier and token usage. Configuration alone does not establish availability.

```sh
docker compose up -d --no-deps backend
python3.11 -m scripts.verify_phase4 --expect-mode ollama
```

Groq uses its fixed chat endpoint. Enabling it requires `INCIDENTIQ_AI_PROVIDER=groq`, a chosen `INCIDENTIQ_AI_MODEL`, a local `GROQ_API_KEY`, and explicit `INCIDENTIQ_ALLOW_CLOUD_EVIDENCE=true`. This mode can send selected redacted evidence facts outside the machine. Enable it only with authorization and keep keys in the ignored `.env`. The configuration route exposes mode, model and whether the configuration is complete. It never returns the key.

## Phase 6 verification

The expanded archived and modified cases measured numeric grounding, citation validity, abstention, actual local Llama 3 token usage and latency. The provider remains a constrained highlight selector. The dashboard polls compact report previews and loads the full report by ID. [Paired benchmark](FINAL_BENCHMARKS.md#investigation-results) · [Audit](SECURITY_AUDIT.md)
