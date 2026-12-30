# Tokedex

Open source LLM router and token gateway: one OpenAI-compatible API for 50+ providers, with keys, budgets and spend tracking.

## What you get

The Tokedex self-host profile, adapted from the upstream [compose.self-host.yaml](https://github.com/ArtificialAnalysis/Tokedex/blob/main/compose.self-host.yaml), with the prebuilt `tokedex/gateway` image instead of a local build:

- `gateway` (API at `/v1` + dashboard), published on `127.0.0.1:${PORT}` behind the DollarDeploy proxy
- PostgreSQL (configuration, spend, audit log, traces) and Redis (provider key cooldowns, stored conversations) on the private compose network only (no host ports)

Data is persisted in Docker volumes. The key that encrypts stored provider credentials and the password pepper live on the `kek-data` and `auth-data` volumes: keep them with the database in backups.

## Configuration

| Env | Default | Description |
| --- | --- | --- |
| `TOKEDEX_IMAGE_TAG` | `0.1.8` | Gateway image tag. Change and redeploy to upgrade |
| `TOKEDEX_CATALOGUE_ACKNOWLEDGE` | unset | Approves one model catalogue upgrade that stopped for review: set it to the `sha256:...` digest from the gateway log and redeploy |
| `POSTGRES_IMAGE_TAG` | `17` | PostgreSQL image tag |
| `REDIS_IMAGE_TAG` | `7` | Redis image tag |
| `TOKEDEX_MASTER_KEY` | generated | Dashboard sign-in key. Changing it replaces the sign-in key |
| `TOKEDEX_PUBLIC_URL` | `${APP_URL}` | Public URL of the dashboard. Other hosts get a 421 page |
| `TOKEDEX_TRUSTED_PROXIES` | `172.16.0.0/12` | Docker bridge range, so sign-in rate limits see the client address from `X-Forwarded-For` |
| `TOKEDEX_POSTGRES_PASSWORD` | generated | Internal Postgres password. Do not change after first launch |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, ... | unset | Provider keys, forwarded to the gateway only when set. See `docker-compose.yml` for the full list |
| `TOKEDEX_SMTP_URL`, `TOKEDEX_SMTP_FROM`, ... | unset | SMTP server for spend alert e-mails |
| `APP_HEALTHCHECK_PATH` | `/readyz` | DollarDeploy health check path; answers `200` when Postgres and Redis respond |

## Use it

1. Sign in at the app URL with `TOKEDEX_MASTER_KEY`.
2. Add provider keys in the dashboard (or as env vars above, then redeploy).
3. Create a virtual key and use `https://<app-url>/v1` as the OpenAI-compatible base URL.

Docs: https://tokedex.artificialanalysis.ai/
