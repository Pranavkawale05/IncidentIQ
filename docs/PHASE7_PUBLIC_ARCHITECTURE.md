# Phase 7 public architecture

The public preview has its own React entry at `frontend/replay/index.html` and builds to `frontend/dist-replay`. Vite inlines the compact public projection and the Phase 6 scorecard into its import graph. The checkout topology and evaluation renderer are loaded on demand. Relative assets and hash routes work under `/IncidentIQ/`. The preview accepts that prefix so local and CI browser tests exercise the same URL structure.

| Route | Data and interaction |
| --- | --- |
| Overview | Capture selector, telemetry, stage timeline, ranked cause, verified investigation excerpt and scoped benchmark summary |
| Monitoring | Service, metric and stage filters, keyboard chart inspection, evaluation mask and separate RCA scores |
| Service Topology | React Flow nodes and edges, pan, zoom, fit, evidence counts and an equivalent selection menu |
| Incidents | Search, service and lifecycle filters, detection-time ordering and archived incident details |
| AI Investigator | Actual eight-node workflow, deterministic excerpt, evidence inspector, recorded reads and runbook links |
| Fault Laboratory | Six scenario selections with original-time scrubbing, replay speed, play, pause and reset |
| ML Evaluation | Dataset splits, detector confusion matrices, RCA and ablations, external subset, retrieval, investigator and runtime measurements |
| Knowledge Base | Local reviewed text search, service scope filtering, runbook details and Hybrid RAG architecture |
| Settings | Build provenance, stack, checked-in architecture and local/public operating boundaries |

The shell owns scenario selection and an optional seven-stop recruiter tour. In-page controls hold transient React state. The live entry point and its API hooks continue to own live behavior. Both apps use the shared chart, formatting helpers, reusable UI primitives and baseline styles. Public page components have no API clients.

The historical checkout path is an architectural reference. Only linked calls found in the separately identified RCA archive count as observed dependencies. Trace sample counts apply to the saved archive window. They are independent of the detector timeline.

[Data provenance](PHASE7_DATA_PROVENANCE.md) · [Security verification](PHASE7_SECURITY_VERIFICATION.md)
