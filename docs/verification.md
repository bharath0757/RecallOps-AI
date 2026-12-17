# Verification status — December 17, 2026

## Local and CI verification

- Local Windows compatibility environment (Python 3.9.1, FastAPI 0.111.0, Pydantic 2.13.4, HTTPX 0.25.0, Ruff 0.16.1): `pytest -q` passed `51 passed, 1 skipped` (the skipped test requires the pinned `hindsight-client` SDK in Python 3.12); `ruff check backend scripts api`, `ruff format --check backend scripts api`, `node --check public/assets/app.js`, `node --check public/assets/api.js`, `scripts/evaluate.py`, `scripts/evaluate_live.py --smoke`, `scripts/test_browser_demo.mjs`, and `scripts/browser_check.py` all passed.
- GitHub Actions `Verify RecallOps` runs on `main` (Python 3.12 with `hindsight-client==1.2.2`, PostgreSQL 16 service, Playwright Chromium, `pip-audit`, Gitleaks, and Docker container build/health probe) passed across all three jobs (`test`, `secrets`, `container`).

## Live production verification (`https://recallops-ai-five.vercel.app`)

- Deployment uses FastAPI on Vercel (`python3.12`), Neon PostgreSQL (`DATABASE_URL`), Hindsight (`MEMORY_PROVIDER=hindsight`), and Google Gemini (`LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, automatic fallback `gemini-3.1-flash-lite`).
- Public `/healthz` returned HTTP `200`, unauthenticated `/api/settings` returned HTTP `401`, authenticated `/api/settings` and `/api/readiness` returned HTTP `200`, and `/api/datasets/status` reported 17 Postmortems.app references synchronized to Hindsight, 1 LogHub case, and 5 offline RCAEval import-check cases.
- Live workspace (`recallops-live`): investigating `CASE-LOG-7c967000980c086ed55f` succeeded (`200`), recalling 8 evidence items (4 linked sources) and reflecting via Hindsight before generating a structured JSON plan with `gemini-3.5-flash-lite`.
- Demo workspace (`recallops-demo`): `scripts/smoke_deployed.py` passed end-to-end (incident creation, Gemini investigation, Hindsight feedback retention with `sync=synced`, and recall of the newly retained incident in a follow-up investigation). Direct verification of `INC-1F73121596CF` investigation (`200`, `gemini-3.5-flash-lite`, 8 evidence items) and `/api/compare` (`200`, baseline 0 evidence vs. enhanced 8 evidence, both `gemini-3.1-flash-lite` after 503 failover) also succeeded.

## Remaining notes

- Live `scripts/evaluate_live.py` (20-case chronological Gemini + Hindsight evaluation) and Band AI Desktop / hackathon media deliverables remain separate from deployment verification.
