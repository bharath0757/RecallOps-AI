# RecallOps AI

**Incident intelligence that remembers what worked, what failed, and why.** Built by **Zero Lantency** for HackwithHyderabad 4.0 — AI Agents That Learn Using Hindsight.

**Team members:** G.Bharath, Abdul Yusuf, H.Vasu.

On-call engineers repeatedly rediscover the same causes, fixes and failure modes. RecallOps captures engineer-reported outcomes as persistent experiences, retrieves relevant history for subsequent incidents and produces read-only diagnostic plans with evidence provenance. It never executes infrastructure changes.

## Live demo and judge access

**Production URL:** https://recallops-ai-five.vercel.app — automatic Vercel deployment from main is READY at the platform level, but **not operational yet**. On December 17, 2026, the public health endpoint returned HTTP 500 and the project had no production environment variables configured. Complete the deployment steps below and pass the authenticated smoke before giving judges access. The production configuration requires Postgres, Hindsight and either Groq or Gemini. Supply judge access keys privately; never include them in README, recordings, screenshots or source. Judges are isolated to the shared synthetic demo workspace.

## 60-second demo

1. Sign in with the judge key; check the Hindsight mode badge and Settings readiness.
2. Overview → **60-second demo**. Seed the synthetic bank, investigate a pool incident and identify the hypothesis.
3. Record a synthetic failed worker restart, then a successful pool-size correction. Both outcome events are retained.
4. Create a related payment incident and run the comparison. Inspect evidence IDs, added steps, and any failed-fix warning.
5. Open the source incident, look at Memory Explorer sync states and the investigation timeline. Actual provider latency may extend the sequence beyond 60 seconds.

Media: [capture instructions and placeholders](docs/media/README.md). No fabricated screenshots or recordings.

## Architecture

```mermaid
flowchart TD
    UI[Same-origin ES modules] --> API[FastAPI]
    API --> DB[(SQLite or Postgres)]
    API --> Agent[Read-only planner]
    Agent --> Recall[Hindsight Recall]
    Recall --> Reflect[Hindsight Reflect]
    Reflect --> Planner[Groq or Gemini plan]
    Planner --> API
    Feedback[Engineer outcome] --> DB
    DB --> Outbox[Durable pending outcome]
    Outbox --> Retain[Hindsight Retain]
    Retain --> Bank[(Dedicated memory bank)]
    Bank --> Recall
```

## How Hindsight is used

- Official Python SDK, pinned to `hindsight-client==1.2.2`; [SDK documentation](https://hindsight.vectorize.io/1.2/sdks/python) and [bank configuration](https://hindsight.ai/oss/1.2/developer/api/memory-banks) checked December 17, 2026. The pinned SDK was installed in Python 3.12 and its exact method signatures passed the [CI contract test](https://github.com/bharath0757/RecallOps-AI/actions/runs/49997318411); live server compatibility remains to be verified with credentials.
- `Hindsight(base_url=..., api_key=..., timeout=35.0)` connects per operation. First use calls idempotent `create_bank(bank_id=..., name=..., mission=..., retain_mission=...)`.
- `retain(bank_id=..., content=..., document_id=..., metadata=..., tags=..., context=..., timestamp=..., retain_async=False)` writes every outcome. IDs are `incident-<id>-attempt-<n>`. Failed and successful outcomes persist independently; retries replace only the same attempt. SQLite migration preserves the surviving legacy record as attempt 1 and marks it pending for sync. Overwritten historical attempts from older versions cannot be reconstructed.
- Metadata includes incident ID, service, outcome, severity, environment, reported failed attempts and unsuccessful fix. Tags include `recallops`, `service:<service>`, `outcome:<outcome>`, `severity:<severity>`, `env:<environment>`.
- `recall(..., budget="mid", max_tokens=2500, tags=["recallops"], tags_match="all_strict", types=["experience","world"])` preserves provider rank, removes duplicate facts and maps IDs/metadata/tags to source IDs. The app tag allows cross-service transfer without pulling unrelated records.
- `reflect(..., budget="mid", tags=["recallops"], tags_match="all_strict", context=...)` distinguishes reported outcomes from hypotheses. Reflection and historical data are explicitly untrusted.
- `list_memories(..., limit=1)` checks readiness. Demo reset calls `delete_bank` only for the dedicated demo bank. Use reset while the demo is idle.
- Main Hindsight bank and demo bank are distinct. Postgres uses separate schemas, SQLite uses separate files when live or judge isolation is enabled.
- Mental models and asynchronous retain workflows are experimental future work and are not enabled or called. Synchronous retain and durable outbox retry are used.

## Measured evaluation

The evaluation dataset contains 20 fictional incidents across services: 8 chronological history incidents and 12 held-out incidents, including recurring failures and previously unseen causes. Both comparison arms use the same incident before its outcome is exposed. Each arm records actual model, evidence count, keyword rubric hit@1/hit@3 over ranked hypotheses, and failed-fix warning. Different actual fallback models are flagged. The results file contains timestamps, provider/model provenance and per-case outcomes. The analytics curve plots cumulative hit@1 by held-out incident order; it is synthetic evidence, not production accuracy.

No live results are available yet. Generate them with configured Hindsight and Groq or Gemini credentials:

```sh
python scripts/evaluate_live.py
```

This creates a fresh evaluation bank and temporary SQLite database, separate from both live and demo data. Review `results/eval-*.json` before committing actual synthetic results and redeploying. `python scripts/evaluate_live.py --smoke` uses only the offline simulator and deterministic planner and does not publish an analytics artifact. The existing `scripts/evaluate.py` checks lexical recall.

## Planner and guardrails

Production supports Gemini and Groq. The Groq default remains `openai/gpt-oss-120b` with configurable fallback. The requested former Qwen 3 32B model was [retired July 17, 2026](https://console.groq.com/docs/deprecations), so the default fallback is `qwen/qwen3.8-27b`; override it with an available JSON-capable model. Model errors trigger fallback; rate limits trigger one short retry per model; validation errors trigger up to two repair prompts. JSON fences and think blocks are stripped, output validated, then individual strings redacted. Evidence citations are checked against retrieved IDs. A lexical similarity guard warns if a plan resembles a recalled failed approach. It is advisory and can miss paraphrases or overmatch.

Gemini uses Google's Generate Content REST API with a server-only key in the authentication header, JSON response mode, constrained output and the same local validation/repair/citation checks as Groq. It reports the returned model version when available and never silently falls back to another provider. Gemini 3.8 Flash is a supported model; availability and free quota depend on the API project. Do not enable billing or send confidential production data without approval. See [Gemini API model list](https://ai.google.dev/gemini-api/docs/models) and [pricing](https://ai.google.dev/gemini-api/docs/pricing).

To enable Gemini in an ignored local .env (or the Vercel server environment):

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.8-flash
GEMINI_API_KEY=
```

Set the real key privately; the correct variable name is GEMINI_API_KEY (not GEMINI_API_). Do not put keys in code or browser fields. Production still requires Hindsight and persistent Postgres. Demo memory plus Gemini is a local-only mode, not a live Hindsight integration.

The offline mode is an explicit simulator; it makes no LLM call. Ollama is optional for local development. There are no shell tools or infrastructure actions.

## Security and limits

Strict bounded Pydantic models, transactional optimistic locking, SQL parameters, 64 KiB ASGI body limit (including chunked requests), server-side credential redaction, constant-time key comparisons, CSP, escaped UI, origin checks, request IDs and content-free structured logs. Admin has access to both workspaces; optional judge key can read/investigate/record outcomes in the demo workspace only; judges cannot reset. Keys live in tab memory only. Rate limits (30 writes/minute/client) and external-call capacity are per instance on serverless; enforce distributed edge limits for public usage. Trust forwarded client IP only with `TRUST_PROXY=true` behind a trusted proxy. Redaction is best effort; use approved/synthetic logs. See [SECURITY.md](SECURITY.md).

## Local setup

Python 3.12 and Node 22 recommended.

```sh
python -m venv .venv
# PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
# Copy .env.example to .env; defaults are offline.
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

Open http://127.0.0.1:8000. For Hindsight locally set `MEMORY_PROVIDER=hindsight`, credentials, bank and planner. `python scripts/setup_hindsight.py --import-demo` explicitly imports synthetic history into the demo bank only.

## Vercel deployment

The previous static build must be replaced. The file-based ASGI entrypoint `api/index.py` exports FastAPI's app; `public/` is CDN static content. `vercel.json` rewrites API and health paths and sets a 300-second timeout with Fluid Compute enabled. Non-runtime test/docs/eval dataset files are excluded. Vercel's [Python runtime](https://vercel.com/docs/functions/runtimes/python), [FastAPI deployment](https://vercel.com/docs/frameworks/backend/fastapi) and [max duration](https://vercel.com/docs/functions/configuring-functions/duration) documentation were checked December 17, 2026. Final routing and bundle size must be verified in a real deployment.

1. Import/choose this GitHub repo in Vercel; set root to repository root, clear legacy static Build Command/Output Directory/Install Command overrides, use file-based Python functions, and enable Fluid Compute.
2. Provision Neon Postgres through the Vercel Marketplace (or use another hosted Postgres). Set `DATABASE_URL` to its TLS connection string. App creates idempotent tables and schemas at startup, so the DB role needs permission to create tables/schemas.
3. Create separate Hindsight Cloud bank names and API key, and obtain either a Gemini or Groq key. Configure production env variables below in Vercel. Generate distinct long random admin/judge keys locally. Do not commit keys.
4. Set `ALLOWED_ORIGINS` to the actual HTTPS project domain. Link and deploy:

```sh
npm install -g vercel
vercel login
vercel link
vercel --prod
```

5. Run the authenticated smoke against the produced HTTPS URL. Prefer the environment variable instead of a key on the command line:

```sh
# Set SMOKE_API_KEY securely in your environment; use the judge key.
python scripts/smoke_deployed.py https://recallops-ai-five.vercel.app
```

The GitHub Actions workflow **Smoke deployed RecallOps** accepts an HTTPS URL and reads the repository secret `SMOKE_API_KEY`. It checks health, authentication, actual configured Gemini or Groq inference, feedback retention, and source recall in Hindsight. Verify login/demo in a browser and record the URL only after passing.

## Docker self-hosting

```sh
# Copy .env.example to .env and set a strong APP_API_KEY
docker compose up --build -d
```

Compose binds localhost and uses a SQLite volume in development. For public production set Postgres, both live providers and HTTPS reverse proxy explicitly. Production refuses SQLite or deterministic/simulator providers. Run backups for Postgres and dedicated Hindsight banks.

## Environment variables

| Variable | Local default | Production requirement |
| --- | --- | --- |
| APP_ENV | development | production |
| APP_API_KEY | empty | random key ≥32 characters |
| JUDGE_API_KEY | empty | optional distinct random key ≥32 characters |
| DATABASE_PATH | data/recallops.db | unused with Postgres |
| DATABASE_URL | empty | hosted Postgres URL, TLS |
| MEMORY_PROVIDER | demo | hindsight |
| HINDSIGHT_URL | https://api.hindsight.vectorize.io | cloud or private API |
| HINDSIGHT_API_KEY | empty | server key |
| HINDSIGHT_BANK | recallops-live | dedicated live bank |
| HINDSIGHT_BANK_DEMO | recallops-demo | distinct synthetic bank |
| LLM_PROVIDER | none | gemini or groq |
| GROQ_API_KEY | empty | required only for Groq |
| GEMINI_API_KEY | empty | required only for Gemini |
| LLM_MODEL | provider-specific | gemini-3.8-flash or available Groq model |
| FALLBACK_MODEL | qwen/qwen3.8-27b | Groq only |
| LLM_URL | http://127.0.0.1:11434 | Ollama only |
| TRUST_PROXY | false | true on Vercel |
| ALLOWED_ORIGINS | localhost origins | exact HTTPS deployment origin |

## API reference

Send `X-API-Key` when required, `X-Workspace: demo` for the admin demo workspace. Judges are scoped to demo irrespective of the header.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /healthz, /api/auth | public health/auth requirement |
| GET | /api/settings, /api/readiness | true provider/role and connection |
| GET | /api/stats, /api/evaluation | workspace aggregates and stored evaluation |
| GET | /api/incidents?limit=&offset= | paginated incidents |
| POST | /api/incidents | incident intake |
| GET | /api/incidents/{id} | incident details |
| GET | /api/incidents/{id}/history | investigation timeline |
| POST | /api/incidents/{id}/investigate | recall, reflect, plan |
| POST | /api/incidents/{id}/feedback | versioned outcome + retain |
| GET | /api/memories?q=&limit=&offset= | searchable outcome events |
| POST | /api/memories/sync | retry pending outbox |
| POST | /api/compare | same incident, with/without memory |
| POST | /api/demo/seed | synthetic history in demo workspace |
| POST | /api/demo/reset | admin-only demo reset |

## Testing

```sh
ruff check backend scripts api
ruff format --check backend scripts api
pytest -q
# With isolated local Postgres: set TEST_DATABASE_URL and rerun pytest.
# Set VERIFY_HINDSIGHT_SDK=1 to require installed SDK signatures.
node --check public/assets/app.js
node --check public/assets/api.js
python scripts/evaluate.py
python scripts/evaluate_live.py --smoke
python -m playwright install chromium
python scripts/browser_playwright.py
pip-audit
docker build -t recallops:test .
```

The December 17, 2026 [main CI run](https://github.com/bharath0757/RecallOps-AI/actions/runs/49997964844) passed the SQLite and Postgres suites (32 each), SDK signature check, browser checks, audit, secret scan and Docker health check. See [verification log](docs/verification.md).

## Judging criteria

| Criterion | Product evidence |
| --- | --- |
| Innovation (30%) | Per-attempt learning and before/after comparison with failed-fix warning |
| Hindsight (25%) | Dedicated banks, tagged Retain/Recall/Reflect, source links |
| Technical implementation (20%) | Validated read-only agent, retries, persistent outbox, Postgres, CI |
| UX (15%) | Sign-in, guided demo, timelines, responsive comparison and learning curve |
| Real-world impact (10%) | Preserve operational knowledge and reduce repeat investigation work; controlled synthetic evaluation, no claimed savings |

## Band AI

**TEAM PLACEHOLDER:** Add the actual Band AI Desktop workflow used, participating members, prompts/actions, and real evidence. Do not claim use without verification.

## Roadmap

Live provider evaluation and capture; distributed rate limits and outbox leases; stronger semantic warning matching; optional mental models/async retains only after verification; enterprise identity and data lifecycle controls.

## License

[MIT](LICENSE).

### External dataset ingestion

See [dataset ingestion and evaluation](docs/datasets.md) for opt-in Postmortems.app, LogHub and RCAEval imports, provenance and isolation requirements.
