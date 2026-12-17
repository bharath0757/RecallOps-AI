# RecallOps AI

Incident intelligence that remembers what worked, what failed, and why.

Built by **GB Solutions** for HackwithHyderabad 4.0. RecallOps supports an engineer through incident intake, evidence retrieval, investigation planning, verified feedback and persistent learning. It never executes infrastructure changes.

## Start in two minutes

Python 3.9+ (3.12 recommended) is required. Run commands from the repository root.

```sh
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# Copy .env.example to .env if you want to configure providers.
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**, then select **Load demo workspace**. The first run is empty by design. Six synthetic incidents provide a repeatable demonstration. The seed operation is idempotent and never writes to a real Hindsight bank.

### Demo versus live mode

| Configuration | Actual behavior |
| --- | --- |
| `MEMORY_PROVIDER=demo` | Local lexical retrieval over SQLite outcome records. Explicit simulator label everywhere. |
| `MEMORY_PROVIDER=hindsight` | Official Hindsight client calls Retain, Recall and Reflect against your configured bank. Errors surface; there is no silent demo fallback. |
| `LLM_PROVIDER=none` | Deterministic, explicitly labeled demonstration planner; no LLM inference. |
| `LLM_PROVIDER=ollama` | Structured JSON plans from your local Ollama model. |
| `LLM_PROVIDER=groq` | Structured JSON plans from the Groq API, using your server-side key. |

**The hackathon requires real Hindsight use. Demo mode alone does not satisfy that requirement.**

## Connect Hindsight

1. Obtain a Hindsight Cloud bank/server or run the official open-source server. See [official installation](https://hindsight.ai/oss/developer/installation) and [Python SDK](https://hindsight.ai/oss/sdks/python). Hindsight server inference has its own provider requirements, separate from RecallOps' planner.
2. Install `pip install -r requirements-hindsight.txt`.
3. Copy `.env.example` to `.env` and configure:

```dotenv
MEMORY_PROVIDER=hindsight
HINDSIGHT_URL=http://127.0.0.1:8888
HINDSIGHT_BANK=recallops-demo
HINDSIGHT_API_KEY=your-server-key-if-required
LLM_PROVIDER=ollama
LLM_URL=http://127.0.0.1:11434
LLM_MODEL=gemma4:12b
```

4. Provision a dedicated bank: `python scripts/setup_hindsight.py`. To deliberately write synthetic examples to this bank and the local app database, use `python scripts/setup_hindsight.py --import-demo`. The script exercises retention, recall and reflection and fails if no evidence returns.
5. Restart RecallOps. Use **Settings > Test memory connection** and run an investigation. Check that outcomes show `synced` in Memory Explorer.

For Groq, select `LLM_PROVIDER=groq`, set `GROQ_API_KEY` and set `LLM_MODEL` to a model available to your account that supports JSON output. No paid provider is required for the offline demo. Provider failures never masquerade as successful inference.

## Product workflow

- **Overview:** current counts, recent incidents and entry to the learning loop.
- **Incident workspace:** create incidents, inspect logs, retrieve evidence and prepare read-only investigation plans.
- **Memory explorer:** inspect engineer-reported causes, resolutions, failed attempts and sync states; search and retry sync.
- **Incident history:** persistent incidents and the latest recorded investigation/outcome. Historical investigation payloads are retained in SQLite; the UI currently shows the latest plan.
- **Learning analytics:** observed counts and mean reported resolution duration with sample size. No invented time-savings or accuracy claims.
- **Comparison lab:** same incident and planner with/without memory; evidence and timing are visible. Qualitative comparison, not a controlled model-quality benchmark.
- **Settings:** connection checks and application authentication without exposing provider secrets.

Frontend requests list the latest 200 incidents. Server pagination is available for larger datasets. Memory Explorer displays outcome records created by this app, not every memory in the remote bank. Hindsight investigation evidence can include memories written by other clients.

## Architecture

```mermaid
flowchart LR
    UI[Browser ES modules] --> API[FastAPI validation and authentication]
    API --> DB[(SQLite WAL)]
    API --> Agent[Bounded investigation planner]
    Agent --> Recall[Hindsight Recall]
    Recall --> Reflect[Hindsight Reflect]
    Reflect --> LLM[Ollama or Groq]
    Feedback[Engineer feedback] --> API
    DB --> Outbox[Pending outcome records]
    Outbox --> Retain[Hindsight Retain]
```

The frontend is dependency-free ES modules and CSS, served from the same origin as FastAPI. This replaces the originally proposed React/Vite stack, avoids a JavaScript supply chain and build step, and keeps deployment small. API, storage, memory, security and planning are separate modules. See [architecture](docs/architecture.md) for the consistency model and API map.

## Verify

```sh
pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check backend scripts
python -m ruff format --check backend scripts
node --check frontend/app.js
node --check frontend/api.js
python scripts/evaluate.py
```

Portable browser suite:

```sh
pip install playwright
python -m playwright install chromium
python scripts/browser_playwright.py
```

On Windows, `python scripts/browser_check.py` can use installed Chrome with no additional package or listening port. `CHROME_PATH` overrides its executable. It intercepts browser HTTP requests and fulfills them using the real FastAPI TestClient, including writes to a temporary SQLite database. See [verification](docs/verification.md) for the evidence and limitations of the implementation environment.

## Deploy

### Vercel interactive demo (no backend or credentials required)

Run `node scripts/build_vercel.mjs` to build the public demo into `vercel-output/`; `vercel.json` configures the static build. This mode uses a separate browser-local transport, the same UI, the synthetic dataset, deterministic investigation planning and lexical memory retrieval. It does not connect to Hindsight, use an LLM, or share data across browsers. Use fictional incidents only. Settings can reset the browser-local workspace. The actual FastAPI application and Hindsight adapter below remain unchanged and are needed for the live agent.

Verify the browser transport with `node scripts/test_browser_demo.mjs`.

### Full backend with persistent storage

Set a randomly generated `APP_API_KEY` of at least 32 characters in `.env`, then:

```sh
docker compose up --build -d
```

The container runs as an unprivileged user. Compose binds to localhost and persists SQLite in a named volume. Enter the app key in Settings. For cloud hosting, deploy the Dockerfile to a container host with a persistent `/app/data` volume, server-side secrets and an HTTPS reverse proxy. Set `APP_ENV=production`, explicit `ALLOWED_ORIGINS`, and a strong key. Use one app worker/replica because concurrency limits and SQLite are designed for one workspace process. The frontend and backend deploy together; a Vercel static-only deployment would not provide the API or memory loop.

## Scope and security

This is a complete single-workspace hackathon prototype, not a multi-tenant enterprise service. The shared app key grants access to the entire workspace. Role-based access, SSO, encrypted database storage, distributed rate limits and automatic data-retention policies are future work. Use synthetic or approved operational data. Pattern-based redaction reduces accidental leaks but cannot identify all secrets or personal information. Review input before submission.

See [security policy](SECURITY.md), [demo walkthrough](docs/demo.md), [delivery phases](docs/phases.md), and [submission requirements](docs/submission.md).
