# Phase 7 implementation plan

The live Vite entry point uses API hooks and polling. The public Vite entry point builds a single read-only page to `frontend/dist-replay`. It currently bundles one detector capture and an investigation excerpt from a separate RCA trial. GitHub Pages uploads that directory and deploys on master pushes. CI uses Ubuntu 24.04 and already invokes the replay suite.

## Data and components

Publish a versioned compact JSON projection of six held-out detector recordings, matching scenario metadata, independent RCA archive snapshots, the existing verified investigation excerpt and reviewed runbooks. Export typed UTC observations, an explicit evaluation-only mask, allowlisted service names, incident lifecycle fields, ranked candidates and bounded evidence summaries with aliases. Keep capture identifiers visible. Preserve nulls and leave unsupported report fields unavailable. Use the existing aggregate Phase 6 snapshot for scientific results.

The six held-out manifests and telemetry files, twelve RCA manifests and archives, paired AI benchmark results and performance summaries are present locally. The RCA captures end with active incidents or empty controls. Recovery telemetry does not establish incident closure. Raw archive identifiers, logs, spans, command paths, fixture runbooks and model artifacts stay outside the build.

Reuse the chart, panel, formatting, table patterns and React Flow dependency. Keep live pages and their API modules outside the replay import graph. Add hash routing, responsive navigation, an optional tour and local-only playback. Keep the relative asset base and deny runtime connections in CSP.

## Milestones

- 7A. Deterministic sanitized projection and export tests.
- 7B–7D. Nine responsive pages, accessible navigation, capture-aware interactions and guided demo.
- 7E–7F. Inspect bundle and network behavior, verify nested paths, keep CI and live builds compatible, run regression and visual checks.
- 7G. Document provenance, verification, deployment and portfolio presentation. Capture actual screenshots.

Risks include misattributing separate captures, implying closure from a reset, exposing archive metadata, narrow chart and table layouts, and Docker or browser permissions during verification.
