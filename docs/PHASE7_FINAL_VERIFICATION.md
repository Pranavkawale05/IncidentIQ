# Phase 7 final verification

## Milestones

| Milestone | Deliverable |
| --- | --- |
| 7A | Reproducible sanitized projection with six telemetry recordings, five RCA snapshots, one RCA control and one verified investigation excerpt. |
| 7B | Independent responsive dark shell with keyboard-accessible navigation and an always-present recorded label. |
| 7C | Nine functional workspaces with real or explicitly labelled architectural evidence. |
| 7D | Optional seven-step tour with history-independent next, previous, exit and restart controls. |
| 7E | Static build isolation, restrictive CSP, lazy topology and evaluation, and dependency and bundle review. |
| 7F | Backend, frontend, replay, owned live lab and dependency validation. |
| 7G | Public architecture, provenance, security and portfolio documentation plus eleven Chrome captures. |

## Verification commands

Run from the repository root unless indicated.

```sh
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend run build:replay
npm --prefix frontend run preview:replay
```

Open `http://127.0.0.1:4173/IncidentIQ/#/`. In a separate terminal, run `npm --prefix frontend run test:replay` with a Playwright Chromium installation or set `PHASE5_CHROME` to an installed Chrome binary. Set `PHASE7_SCREENSHOTS=1` to refresh the checked-in images with the suite.

```sh
.incidentiq/phase6-venv/bin/python -m pytest -q
.incidentiq/phase6-venv/bin/python -m pip check
.incidentiq/phase6-venv/bin/python -m evaluation.phase6.verify
.incidentiq/phase6-venv/bin/python -m evaluation.phase7_export --output .incidentiq/public-v2-check.json
cmp .incidentiq/public-v2-check.json frontend/replay/public-v2.json
npm --prefix frontend audit --json
env PYTHONPATH=.incidentiq/audit-tools .incidentiq/phase6-venv/bin/python -m pip_audit --local
docker compose config --quiet
git diff --check
```

| Verification | Local result |
| --- | --- |
| Python regression | 61 tests passed, including the 55 Phase 6 baseline tests. Four FAISS-related deprecation warnings. Pip check passed. |
| Dependency installation and build | Clean lockfile install passed with `npm --prefix frontend ci --cache .npm-cache`. TypeScript and both builds passed. Vite reported non-blocking dependency module-directive warnings. |
| Phase 6 capture replay | Detector, RCA and ablations, external metrics, retrieval, deterministic investigation and original static recording all reproduced. |
| Export | Regenerated Phase 7 projection matched the checked-in file byte-for-byte. |
| Public Chrome | 8 passed in 12.7 seconds. The suite covers all nine nested routes at 1440, 1024 and 390 px, direct links, refresh, history, keyboard/mobile navigation, playback, graph and evidence selection, benchmark values, runbook search and guided tour. |
| Live Chrome | 12 passed with `PHASE5_LIVE=1 npm test` from `frontend` against the owned Compose stack, including 10 fixture tests and both live deployment checks. The 10 fixture tests also passed against the final frontend source on temporary port 5174 after the shared single-sample chart correction. |
| Sequential live smoke | `python3.11 scripts/verify_phase1.py`, `python3.11 scripts/verify_phase2.py`, `python3.11 -m scripts.verify_phase3`, and `python3.11 -m scripts.verify_phase4` passed after the browser suite. Final checkout succeeded and gateway, orders and inventory error ratios were all 0.0. |
| Security | npm and pip audits found zero known vulnerabilities. Compose config validated. See the dedicated verification notes. |
| Hosted verification | Existing public HTML confirmed historical assets. A hosted CI run and deployment of Phase 7 are pending owner approval and publication. |

## Build and assets

Measured the built files with Python gzip at its default compression level. Values are bytes and reflect the files shipped by the static build.

| Asset | Raw | Gzip |
| --- | ---: | ---: |
| Entry JavaScript | 358,500 | 101,707 |
| Entry CSS | 25,031 | 6,453 |
| Topology JavaScript | 187,241 | 61,050 |
| Topology CSS | 15,657 | 2,612 |
| Evaluation JavaScript | 8,242 | 3,180 |
| HTML with bundled favicon | 1,182 | 634 |
| Total packaged | 595,853 | 175,636 |

Initial JavaScript is 99.3 KiB gzip, under the 250 KiB target. The 73,218-byte source projection compresses to 10,810 bytes on its own and is already included in the entry chunk. Compared with the roughly 226 kB raw Phase 6 build, the increase includes six recordings, routed interaction and the lazy React Flow workspace. Gzip sizes are local estimates of transfer size. No new performance or model accuracy benchmark was run.

## Visual review and evidence

Chrome screenshots are stored under [Phase 7 screenshots](screenshots/phase7/). The nine desktop captures are `overview.jpg`, `monitoring.jpg`, `topology.jpg`, `incidents.jpg`, `investigator.jpg`, `lab.jpg`, `evaluation.jpg`, `knowledge.jpg`, and `settings.jpg`. The mobile captures are `overview-mobile.jpg` and `investigator-mobile.jpg`.

## Git change scope

- Public application and CSS `frontend/src/replay.tsx`, `frontend/src/replay.css`, and `frontend/src/replay/`.
- Shared presentation `frontend/src/charts.tsx` and `frontend/src/ui.tsx`.
- Static build and tests `frontend/replay/index.html`, `frontend/replay/public-v2.json`, `frontend/vite.replay.config.ts`, and `frontend/replay-tests/replay.spec.ts`.
- Export and tests `evaluation/phase7_export.py` and `backend/tests/test_phase7_export.py`.
- Documentation `README.md`, `docs/PROGRESS.md`, `docs/DEPLOYMENT.md`, `docs/PORTFOLIO.md`, `docs/UI_DESIGN.md`, and the five `docs/PHASE7_*.md` files.
- Chrome captures in `docs/screenshots/phase7/`.

The original deployment and CI workflows, lockfile, backend runtime, historical benchmark artifacts, and Phase 5 screenshots are preserved. The working tree is ready for owner review. Publication remains pending.

## Limits

The public report reproduces one earlier ranked RCA snapshot, apart from the later incident queue snapshot of the same RCA run. It omits runtime report duration and persistent report versions. The latest available RCA snapshots contain no recorded closures. The recovery telemetry is measured in detector captures. PostgreSQL has trace evidence and no independent HTTP series. The external benchmark is a 25-case metrics-only subset using known onset. No change to scientific accuracy is attributed to Phase 7.

[Public architecture and route details](PHASE7_PUBLIC_ARCHITECTURE.md) · [Data provenance](PHASE7_DATA_PROVENANCE.md) · [Security](PHASE7_SECURITY_VERIFICATION.md) · [Recruiter guide](PORTFOLIO.md)
