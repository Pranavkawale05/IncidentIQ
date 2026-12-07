# Phase 6 security audit

The threat boundary is an owned laptop and its loopback services. The portfolio build has a separate static entry point. Network and dependency audits used public package identifiers with approval. No lab telemetry or credentials were submitted to advisory services.

| Finding | Severity | Remediation or disposition | Residual risk |
| --- | --- | --- | --- |
| npm advisories in React Router and Vite | High for affected dependency versions | Updated React Router DOM 7.6.2 to 7.18.7 and Vite 6.4.4 to 6.4.6. The locked frontend passed type checking and build. Rechecking npm reported zero vulnerabilities. | Browser and build dependencies still need periodic audits. |
| Python advisories in seven installed packages | High for affected dependency versions | The original environment produced 30 findings, including duplicate feed records. Updated FastAPI and Starlette, LangGraph and its affected companion packages, the aligned OpenTelemetry SDK and exporter, and the affected test and build dependencies. A fresh ARM64 Python 3.11 installation passed pip check and the test suite. Its re-audit reported zero known vulnerabilities. | The original ignored virtual environment is an archival comparison environment. Base images and OS packages have a separate advisory scope. |
| Investigator POST trusted only browser fetch metadata | Medium | Added explicit Origin checks for report generation and retained the cross-site fetch guard. Browser requests on the documented loopback origins are supported. Native clients without an Origin can still generate local reports. | Local processes can exercise the endpoint. Each job is bounded and generation reserves one job per incident with at most two global in-flight jobs. |
| Large or slow API POST bodies | Medium | Backend rejects bodies over 16 KiB, including streamed bodies, and allows five seconds to receive a body. The frontend proxy also limits body size. | Lab fault inputs are schema-bounded and served separately to loopback terminal clients. The stack has no general network-facing denial-of-service guarantee. |
| Local pickle-based artifact loading | High if an untrusted artifact is installed | Artifact mounts are read-only inside the backend, filenames are constrained and metadata checks validate feature, version and runtime compatibility. The operator supplies trusted local models. The portfolio build does not load Joblib or FAISS artifacts. | Joblib can execute code while deserializing. A matching metadata file does not establish trust. Protect the host artifact directory. |
| PostgreSQL trust and demo role privileges | Medium | Database port stays unpublished on a private internal Docker network shared with inventory. Queries use bound parameters and bounded database timeouts. The demo role is restricted operationally to this lab. | The initialized demo role is privileged. A compromised container on the database network could access the demo database. |
| Untrusted logs, traces and retrieved documents | Medium | Investigation tools are typed, read-only and bounded. Reports build facts from typed evidence, validate citations and send only canonical fact text and opaque IDs to the optional provider. Eight real model runs and authored draft tests exercised the constraints. | Recommendation fields come from the trusted local catalog. The local operator must review catalog changes. The injection test covered document bodies and log paths. |
| External provider exposure | Medium if enabled | Deterministic is the default. Local Ollama requires an allowlisted host and rejects cloud-tagged models. Groq needs both explicit evidence opt-in and a local key. HTTP clients ignore ambient proxy settings. | Explicit cloud opt-in sends canonical fact text to the configured provider. Keep private investigations local. |

The Git history scan checked common private-key and credential patterns without printing values. It returned no matches. The tracked environment template uses variable names and empty credential fields. This targeted scan does not rule out every secret format. The application uses typed service selectors and UUIDs, bound SQLite and PostgreSQL parameters, fixed telemetry destinations and no user-controlled model or file path. No Docker socket is mounted. Python lab and backend services run as an unprivileged UID. The fixed demo controls reject browser Origin headers and remain unavailable unless demo mode is enabled.

## Reproduce dependency checks

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
.venv/bin/python -m pip check
.venv/bin/python -m pip install --no-cache-dir --target .incidentiq/audit-tools pip-audit==2.10.0
PYTHONPATH=.incidentiq/audit-tools .venv/bin/python -m pip_audit --local --format json \
  --output .incidentiq/python-audit.json
npm --prefix frontend ci
npm --prefix frontend audit --json
```

These registry-backed reports are time-specific. The local artifacts from December 7, 2026 are `.incidentiq/python-audit-before.json` and `.incidentiq/python-audit-after.json`. The Python scan covered installed packages and skipped zero packages on the patched environment. The audit did not include a container OS image vulnerability scan or an external penetration test.
