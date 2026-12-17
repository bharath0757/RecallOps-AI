# Security policy

Report security defects privately through the repository owner's GitHub profile. Do not post operational logs or credentials in public issues.

Production requires Postgres, Hindsight, Groq, a strong administrator key and exact browser origins. Optional distinct judge key is scoped to the demo database and memory bank, with no reset. Use HTTPS. Restrict provider credentials to the server environment. Use the demo bank for synthetic content only.

Controls: strict bounded validation, transactional optimistic locking, parameterized SQL, bounded ASGI request size, per-instance rate and concurrency limits, constant-time key comparison, response security headers, escaped UI, content-free request IDs/logs, and advisory-only model output. No infrastructure commands or tools are exposed. Redaction is best effort, not comprehensive PII removal. Never treat untrusted incident text as instructions.

Vercel proxy trust requires explicit TRUST_PROXY=true. Rate limits and sync mutexes apply per instance; enforce edge limits, schedule outbox retries, use backups, and reset only the idle demo workspace. This is a shared-key prototype; individual identities, distributed abuse prevention and organization-level controls are roadmap items. CI includes pip-audit and Gitleaks; see actual workflow runs for results.
