# Phase 7 security verification

The build packages one HTML document and local CSS and JavaScript. It embeds the reviewed public projection and an existing aggregate scorecard. There is no application API adapter in the replay entry graph. The chart and UI imports of live API types are erased at build time. The client exposes no report creation, fault activation, telemetry ingestion, infrastructure modification or runbook execution control.

| Boundary | Evidence |
| --- | --- |
| Connections | The enforced HTML CSP uses `default-src 'none'` and `connect-src 'none'`. Script and stylesheet elements are restricted to the same origin. It also disables form submissions and base URL overrides. |
| Presentation | Dynamic chart dimensions and React Flow transforms require inline style attributes. The existing inline allowance remains and the added `style-src-elem 'self'` limits stylesheet elements. |
| Runtime requests | Chrome verifies same-origin, read-only HTML and packaged asset requests across the replay suite, including the nested GitHub Pages path at three widths. It observes uncaught exceptions, browser console errors, failed requests and WebSockets. The favicon is bundled in the HTML. |
| Export | The exporter projects explicit fields, checks allowed service and runbook IDs, rejects unsafe text and non-finite data, and aliases report references. Source captures and the live archive stay ignored. |
| Compiled assets | Reviewed the generated files for runtime URLs, provider endpoints, private paths, trace and span IDs, credentials, service worker behavior, raw datasets and model artifacts. The Router library includes a generic localhost URL-construction fallback. The evaluation text describes localhost benchmarking. Neither creates a runtime connection. |
| Dependencies | `npm --prefix frontend audit --json` reported zero known vulnerabilities. `pip_audit --local` in the patched Phase 6 environment reported no known vulnerabilities. |
| Workflows | CI and GitHub Pages still target Ubuntu 24.04. CI already runs `npm run test:replay`. The deployment artifact remains `frontend/dist-replay`. |

The existing public HTML was fetched during verification and still points to the historical replay assets. Phase 7 was built and tested locally. GitHub Pages cannot enforce response headers from a repo-provided header configuration, so this replay enforces the supported directives in its HTML. Explicit source and documentation links leave the static dashboard only when activated.

[Data projection](PHASE7_DATA_PROVENANCE.md) · [Verification report](PHASE7_FINAL_VERIFICATION.md)
