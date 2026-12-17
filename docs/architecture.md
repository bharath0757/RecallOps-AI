# Architecture and consistency

## Boundaries

`backend/app/main.py` owns HTTP behavior, authentication, request limits, response headers and bounded concurrency. `models.py` rejects unknown fields and constrains sizes/enums. `store.py` owns SQLite transactions. `memory.py` owns provider calls. `agent.py` owns planning and output validation. `security.py` redacts recognized patterns before persistence and inference. `frontend/api.js` owns same-origin HTTP and an in-memory access key; `frontend/app.js` renders escaped content and handles the user workflow.

There are no external scripts, remote fonts, shell tools or infrastructure credentials in the agent. Production responses use a same-origin Content Security Policy, frame denial, nosniff and no-store headers. All user/model text is HTML-escaped before rendering. The agent generates structured advisory output; its free-form prose remains untrusted.

## Data model

- `incidents`: validated intake, timestamp, status, monotonic version, latest analysis and feedback.
- `investigations`: every successfully committed investigation, including provider, model, evidence, reflection and runtime.
- `memories`: one current engineer-reported outcome per incident, source ID, redacted content, payload and durable sync state.

Failed attempts can keep an incident open. A verified resolution closes it. Resolved incidents cannot be reinvestigated or overwritten through the API. Investigation and feedback updates use optimistic version checks; concurrent edits return HTTP 409. Parameterized SQL prevents user text from becoming a query.

## Memory consistency

Feedback and its pending outcome record are committed in the same local transaction before the external Retain call. A failed provider call leaves a visible failed state and can be retried. Stable Hindsight document IDs (`incident-<id>`) allow replacement/retry without creating new incident identities. A content comparison prevents an older successful sync from marking newly revised feedback synchronized. One process-level sync lock prevents concurrent outbox scans; use a single worker.

Retain runs synchronously. Recall and Reflect run only when requested; there is no hidden polling or background model spend. Each investigation retrieves a bounded context, uses low-budget reflection and calls the configured planner once. Comparisons perform two planner calls plus the enhanced branch's memory work. External calls have timeouts, output validation and sanitized errors. No fallback provider silently replaces a failed live request.

Demo retrieval requires at least two overlapping nontrivial tokens. Its score is lexical overlap, never a confidence or probability. Hindsight returns its own memory IDs; remote evidence may lack a local incident link. Retained document metadata preserves app source IDs for inspection in Hindsight.

## API map

| Route | Purpose |
| --- | --- |
| `GET /healthz` | Public process health, without provider secrets |
| `GET /api/settings` | Nonsecret configuration |
| `GET /api/readiness` | Live memory-bank connectivity check |
| `GET /api/stats` | Actual workspace metrics |
| `GET /api/incidents?limit=&offset=` | Paginated incidents |
| `POST /api/incidents` | Validated, redacted intake |
| `GET /api/incidents/{id}` | Full current incident |
| `POST /api/incidents/{id}/investigate` | Recall, reflect, plan and persist |
| `POST /api/incidents/{id}/feedback` | Versioned engineer outcome and memory sync |
| `GET /api/memories?q=` | Search local app outcome records |
| `POST /api/memories/sync` | Retry unsynchronized records |
| `POST /api/compare` | Controlled input/planner comparison |
| `POST /api/demo/seed` | Idempotent synthetic demo, restricted to demo provider |

All `/api` routes require `X-API-Key` when configured. POST routes enforce origin checks for browsers and a 30-per-minute per-client write limit. A four-slot semaphore bounds expensive work. For public hosting, enforce edge request limits too. Rate limits are in process, not distributed.

## Alignment with the problem statement

One persona (on-call engineer), one workflow (incident investigation), visible persistent learning, clear before/after memory comparison, realistic synthetic data and a narrow demo story. Hindsight is the real memory provider when configured. Model parameters are never trained by this application: improvement comes from accumulating verified context.
