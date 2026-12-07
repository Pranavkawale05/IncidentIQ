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

The public entry point is a standalone static build. It displays the recorded lab mode prominently. The playback controls select actual retained observations before, during and after a simulated inventory fault. The sanitized report comes from another burst-workload trial of the same scenario and is labelled accordingly. The public files contain numeric observations, canonical report facts and aggregate benchmark summaries. No account, API, database, provider key, fault route or command channel is required.

```sh
npm --prefix frontend ci
npm --prefix frontend run build:replay
npm --prefix frontend run preview:replay
```

Open `http://127.0.0.1:4173`. The separate Vite build writes only the static site to `frontend/dist-replay`. Asset URLs are relative to support project subpaths. The page's content security policy disables network fetches and form actions. The browser test verifies that switching metrics and replay stages sends no API or external request.

To refresh recorded exports from verified local artifacts:

```sh
.venv/bin/python -m evaluation.phase6.export_replay --output frontend/replay/recorded.json
python3.11 -m evaluation.phase6.export_summary --output frontend/src/data/phase6-2026-12-07.json
```

Review both exports before sharing. Source captures, full citation IDs, raw logs, exact trace IDs, SQLite files, external dataset archives and model assets remain in local ignored directories. The replay's published report facts use a whitelist of canonical claim types.

## Hosting option

GitHub Pages can serve the static output from a public repository on GitHub Free. Its published site size limit is 1 GB and soft bandwidth limit is 100 GB per month. This build is about 226 kB before compression and needs no persistent disk, build server at request time or sleeping backend. The Pages service has platform usage terms and logs visitor IP addresses for security. The replay acquires no application visitor data. [GitHub Pages usage limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) · [GitHub Pages hosting and data collection](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

After publication is approved, configure a Pages source that serves only `frontend/dist-replay` output, then verify the recorded label, nested asset URLs and absence of API requests in the hosted page. Ordinary CI builds and tests the replay with read-only repository permissions. No deployment workflow is enabled. No hosting account or public deployment was created during this phase.
