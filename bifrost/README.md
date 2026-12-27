# Bifrost

Open source AI gateway: one OpenAI-compatible API for 23+ providers, with failover, load balancing, virtual keys, budgets and an MCP gateway.

## What you get

- `bifrost` (API at `/v1` + dashboard), the prebuilt [maximhq/bifrost](https://github.com/maximhq/bifrost) image, published on `127.0.0.1:${PORT}` behind the DollarDeploy proxy
- PostgreSQL (configuration, virtual keys, request logs) on the private compose network only (no host ports)

The dashboard is password protected and inference requires a virtual key from the first launch. Stored provider keys are encrypted with `BIFROST_ENCRYPTION_KEY`: keep it with the database backups.

## Configuration

| Env | Default | Description |
| --- | --- | --- |
| `BIFROST_IMAGE_TAG` | `v2.9.2` | Gateway image tag. Change and redeploy to upgrade |
| `POSTGRES_IMAGE_TAG` | `17` | PostgreSQL image tag, 16 or later |
| `BIFROST_URL` | `${APP_URL}` | Public URL of the gateway |
| `BIFROST_ADMIN_USERNAME` | `admin` | Dashboard user |
| `BIFROST_ADMIN_PASSWORD` | generated | Dashboard password. At least 12 characters with upper and lower case letters, a number and a special character. Change it here and redeploy: a password changed in the dashboard is reset to this value on restart |
| `BIFROST_ENCRYPTION_KEY` | generated | Encrypts stored credentials. Do not change after first launch |
| `BIFROST_SETUP_TOKEN` | generated | Needed only to turn dashboard authentication back on after disabling it |
| `BIFROST_POSTGRES_PASSWORD` | generated | Internal Postgres password. Do not change after first launch |
| `LANGFUSE_OTEL_URL` | unset | Langfuse trace endpoint, see below |
| `LANGFUSE_AUTH` | unset | Langfuse `Authorization` header, see below |
| `APP_HEALTHCHECK_PATH` | `/health` | DollarDeploy health check path |

The app environment is passed to the gateway, so a provider key can be stored as an app variable (for example `OPENAI_API_KEY`) and referenced in the dashboard as `env.OPENAI_API_KEY`.

## Use it

1. Sign in at the app URL with `BIFROST_ADMIN_USERNAME` and `BIFROST_ADMIN_PASSWORD`.
2. Add a provider and its API key.
3. Create a virtual key and allow it to use the provider.
4. Send a request:

```bash
curl https://<app-url>/v1/chat/completions \
  -H "Authorization: Bearer <virtual key>" \
  -H "Content-Type: application/json" \
  -d '{"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": "Hello"}]}'
```

## Send traces to Langfuse

Works with Langfuse Cloud or the [langfuse](../langfuse) template. Create API keys in the Langfuse project settings, set these variables on the Bifrost app and redeploy:

```bash
LANGFUSE_OTEL_URL=https://<langfuse-url>/api/public/otel/v1/traces
LANGFUSE_AUTH="Basic $(printf '%s' '<public-key>:<secret-key>' | base64 | tr -d '\n')"
```

Prompts and responses are included in the traces. Until both variables are set, Bifrost logs one `failed to initialize otel plugin` error on start and runs without tracing.

Request logs, including prompts and responses, are kept for 90 days. Change the retention in the dashboard settings.

Docs: https://docs.getbifrost.ai/
