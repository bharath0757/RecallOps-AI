# Security policy

Do not post credentials, customer logs or private incident data in public GitHub issues. Report security defects privately through the repository owner's GitHub profile before disclosure.

## Deployment requirements

- Use `APP_ENV=production` and a random `APP_API_KEY` of at least 32 characters. The server refuses production startup without it.
- Serve through HTTPS. Set exact browser origins. Keep Hindsight/model credentials exclusively in server environment variables.
- Deploy a single process with a persistent SQLite volume and restricted filesystem access. Back up the volume according to your organization's policy.
- Use a dedicated Hindsight bank per workspace; shared banks can expose unrelated historical evidence. Tenant isolation is not implemented.
- Keep debug docs private. Production disables the Swagger UI. Do not enable proxy headers unless your deployment explicitly trusts the proxy.

## Implemented controls

Validated bounded fields, capped streamed request bodies, parameterized SQL, optimistic updates, basic rate limiting, bounded external-call concurrency, external-call timeouts, sanitized provider/validation errors, same-origin browser requests, escaped rendering, restrictive CSP, no-store responses and an unprivileged container. The browser access key lives only in memory and is cleared on reload. The agent cannot run commands or deploy changes.

## Limits

This uses a shared workspace key rather than individual identities or RBAC. At-rest encryption, SSO, audit log export, automatic retention/deletion policies and distributed abuse protection are not included. Secret/PII redaction is pattern-based and incomplete. Model instructions reduce prompt-injection risk but do not make generated recommendations authoritative. Engineers must validate the evidence and operational applicability. No model output is executed automatically.

Dependency pins cover the core application; the separately installed Hindsight SDK is intentionally unpinned until tested against the operator's server version. Pin that tested SDK version in your deployment lockfile. Container builds and remote vulnerability scans must run in your deployment environment before production use.
