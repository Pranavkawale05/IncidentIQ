# IncidentIQ operating modes

## Local live lab

Run the complete stack on Docker Desktop with Compose v2. Published ports bind to the host loopback. The backend reads actual Prometheus, Jaeger and lab logs. PostgreSQL, Prometheus and SQLite use Docker named volumes. The lab runs without a hosted model or API key.

```sh
docker compose config --quiet
DEMO_MODE=true docker compose up --build -d
docker compose ps
```

Open the dashboard at `http://127.0.0.1:5173`. Use terminal commands from [the demo guide](DEMO_GUIDE.md) to activate and reset allowlisted faults. Start without `DEMO_MODE=true` for live monitoring with fault routes disabled. The optional MiniLM model is downloaded into the local ignored artifact directory using the pinned and checksum-verified [RAG procedure](RAG_PIPELINE.md). Local inference is optional and uses the configuration in [the investigator guide](AGENTIC_AI.md). Keep Docker Compose on the owned host.

## Public portfolio replay

The existing [public demonstration](https://pranavkawale05.github.io/IncidentIQ/) serves the historical single-page replay. The locally implemented Phase 7 dashboard adds nine read-only pages, six original detector recordings, independent RCA evidence, a deterministic investigation excerpt and a guided recruiter experience.

```sh
npm --prefix frontend ci
npm --prefix frontend run build:replay
npm --prefix frontend run preview:replay
```

Open `http://127.0.0.1:4173/IncidentIQ/#/`. The root path also works. The checked-in export is sufficient for preview. See the [data provenance and export commands](PHASE7_DATA_PROVENANCE.md) to reproduce the projection with the ignored source captures.

## GitHub Pages

The existing Pages workflow builds `frontend/dist-replay` and uploads that directory on a push to `master` or an authorized workflow dispatch. CI and Pages use Ubuntu 24.04. The relative asset base and hash routes preserve the existing project URL and allow direct links to public pages. Review the security and browser results before authorizing any push to master, which triggers publication automatically.

[Public architecture](PHASE7_PUBLIC_ARCHITECTURE.md) · [Security verification](PHASE7_SECURITY_VERIFICATION.md) · [Final verification](PHASE7_FINAL_VERIFICATION.md)
