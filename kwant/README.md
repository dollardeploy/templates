# kwant

[kwant](https://github.com/alexsergivan/kwant) is an open-source, self-hosted team of AI bots in one Rust binary with SQLite: spaces, handoffs, approvals and routines.

## How it works

- Runs the official `ghcr.io/alexsergivan/kwnt` image (`KWNT_VERSION`, pinned) alone, as the upstream Coolify, CasaOS and Umbrel listings do: no Laya router (kwant falls back to keyword routing) and no bots' browser
- The host port is bound to `127.0.0.1`, so kwant is only reachable through DollarDeploy's HTTPS proxy; proxied requests always need the sign-in token
- Sign-in token: `KWNT_API_TOKEN`, set to `${GENERATED_SECRET}` (64 hex characters; kwant needs 16+)
- `KWNT_ALLOWED_ORIGINS` is the app URL, so the web UI accepts requests from it
- Health check: `GET /api/health` (unauthenticated, 200)
- State (SQLite database, settings, sign-ins) lives in the `kwnt-data` volume at `/data`; kwnt runs as uid 10001, which the named volume inherits from the image

## Updating

Change `KWNT_VERSION` to a newer tag from https://github.com/alexsergivan/kwant/pkgs/container/kwnt and redeploy. Do not change `KWNT_API_TOKEN` unless you want to sign out every browser.
