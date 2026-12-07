# IncidentIQ — Agentic AIOps and Real-Time Root Cause Intelligence

A local AIOps lab that turns live microservice telemetry into correlated incidents, explainable root-cause rankings and evidence-backed investigation reports.

## Portfolio description

IncidentIQ follows synthetic checkout traffic through gateway, orders, inventory and PostgreSQL. Prometheus records real request volume, 5xx ratios and latency from those transactions. OpenTelemetry and Jaeger capture the call chain, and structured logs supply corroborating request evidence. The detector opens and recovers service incidents in SQLite. NetworkX uses observed call relationships and failure evidence to rank causes. An eight-node LangGraph workflow gathers bounded evidence, retrieves runbooks and verifies that report claims cite the original observations. Optional local Llama 3 selects highlights from those verified facts. The React workspace presents nine live views and a separate static replay for portfolio review.

I kept the application and experiments separate. The detector model was selected on independent validation runs, then frozen for held-out scoring. RCA captures keep scenario labels outside inference. The lab and external results quantify how missing trace evidence limits attribution.

## Resume bullets

- Built a ten-service Docker Compose AIOps lab that correlates Prometheus metrics, OpenTelemetry traces and structured logs into incident timelines and a nine-view React dashboard.
- Collected 816 telemetry observations across 16 independent lab runs. Reduced Isolation Forest false-positive rate from 83.3% to 16.7% on a shared held-out protocol and retained the higher-F1 threshold policy for live alerts.
- Implemented an eight-node LangGraph investigator and measured 196/196 valid evidence references over nine paired cases, including eight real local Llama 3 completions.

## Role-specific alternatives

- **AI Engineer** — Built a bounded LangGraph investigator with MiniLM/FAISS and BM25 retrieval, deterministic citation verification and optional local Llama 3 highlight selection.
- **ML Engineer** — Reproduced Isolation Forest evaluation with independent chronological splits, service-specific feature pipelines and validation-calibrated thresholds. Scored the frozen model against a threshold policy and retained the threshold default in the live lab.
- **Data Scientist** — Evaluated four RCA methods and six evidence ablations on ten held-out lab faults. Hybrid ranked 10/10 first with full evidence and 4/10 without local-origin attributes, quantifying instrumentation dependence.

## Measured achievements

- Phase 6 detector run retained 816 observations. The live threshold achieved 66.7% alert-state F1. Selected Isolation Forest achieved 63.9% and opened alerts on 5/5 faults versus 4/5 for threshold.
- Hybrid ranked 10/10 held-out local faults first at a 15.10 s median correct localisation delay. Without traces it abstained on all ten.
- Robust metric ranking scored 16/25 Top-1 on the RCAEval RE1-OB subset with known onset. Hybrid abstained on all 25 due to missing traces.
- Hybrid retrieval improved Recall@3 from 48.8% for BM25 to 60.7% on 14 answerable questions. Semantic retrieval achieved 70.2%.
- Both investigator configurations produced nine valid reports, 196 valid references and three expected abstentions. Eight cases generated actual Llama 3 highlights.
- The public build is a read-only recorded demo prepared and locally verified. All reported accuracy figures come from local or small external benchmark cases.

## Recruiter demonstration sequence

1. Open the overview and show live telemetry from the owned checkout service.
2. Activate the terminal-only database fault and follow the 5xx, trace and log evidence.
3. Explain why the database candidate outranks upstream symptoms. Open the investigator and select a citation.
4. Reset the lab and show the recovered incident state.
5. Open ML Evaluation. Compare the detector policies, review the trace ablation and explain the subset boundary. Use the static replay when the lab cannot run.

## Technical interview questions

**Why was Isolation Forest already active on some healthy windows?** Its original shared model learned a narrow healthy workload. Inventory accounted for 23 of 32 historical false positives. Low volume and rolling recovery can also move healthy windows away from the original distribution.

**How did you prevent leakage?** Runs are divided by chronological IDs and start with a fresh raw lookback and an empty feature history. Validation alone selects the model and policy. The frozen config and development inputs have hashes. Ground truth is used by offline collection and scoring.

**How did you decide which detector drove incidents?** The candidate improved false positives and detected more fresh faults. The threshold had higher bucket F1, lower inference cost and no alert in the held-out healthy control. I retained it and documented where it missed a fresh alert under low traffic.

**What does the trace ablation tell you?** Hybrid's correct ranking in this topology depends on direct evidence. Removing origin tags dropped Top-1 from ten to four and removing traces led it to abstain. That behavior matters when transferring to another observability stack.

**What did Llama 3 actually do?** It selected IDs of already verified facts to emphasize. The workflow generated and verified the attribution, timestamps, numbers and references independently of the model.

**Why is the external result scoped?** The 25-case RE1 subset has measured service metrics and an oracle injection time. It lacks logs and traces. The robust metric baseline is comparable on those inputs, and Hybrid's abstention describes missing evidence rather than multi-source accuracy.

## 60-second introduction

IncidentIQ is a local AIOps lab that investigates the failures behind a checkout request. I built the services and captured real metrics, traces and logs from controlled workloads. The system opens incidents using a transparent detector, then ranks candidate causes from the observed dependency graph. An eight-node LangGraph workflow retrieves runbooks and writes a cited report. A local Llama 3 model can pick highlights, while the claims and attribution come from the evidence pipeline. I collected 816 observations across 16 independent runs and found that the improved forest reduced false positives substantially, while a threshold policy still led on held-out F1. Hybrid RCA ranked ten of ten local faults first with full instrumentation. Removing trace evidence made it abstain. The dashboard shows those trade-offs alongside the live evidence.

## Three-minute demo script

| Time | Screen | Narration |
| --- | --- | --- |
| 0:00–0:30 | Overview | “Each request crosses gateway, orders, inventory and PostgreSQL. Prometheus tracks the measured requests and errors, and Jaeger records the call path.” |
| 0:30–1:00 | Laboratory and terminal | “I’ll activate a bounded database-query failure. The browser observes it. The terminal controls the owned lab.” |
| 1:00–1:35 | Monitoring and topology | “The gateway and orders return errors too. The trace places the failed query at the database boundary while the upstream spans record propagation.” |
| 1:35–2:10 | Investigator | “The workflow retrieves bounded evidence and checks every report reference. I can open this citation and see the observed event that supports the claim.” |
| 2:10–2:40 | Reset and evaluation | “The reset restores successful checkouts. Here the measured forest improved on its old version, and the simple threshold still had higher held-out F1.” |
| 2:40–3:00 | RCA ablation and replay | “The graph method depends on instrumentation. Without traces it abstains. This static recorded replay exposes the demo without connecting to the lab.” |

[Benchmark protocols and results](FINAL_BENCHMARKS.md) · [Demonstration guide](DEMO_GUIDE.md)
