# Outline

The fastest knowledge base for growing teams. Beautiful, realtime collaborative, feature packed, and markdown compatible. 

## Links

* https://www.getoutline.com/
* https://github.com/outline/outline
* Variables https://github.com/outline/outline/blob/main/.env.sample
* Latest images: https://hub.docker.com/r/outlinewiki/outline/tags

## Versions

New launches use `IMAGE_TAG=1.14.1` and `POSTGRES_VERSION=17.12`. Apps launched earlier keep the `IMAGE_TAG` they were launched with, and Postgres stays on `latest` while `POSTGRES_VERSION` is unset.

## Upgrading an existing app

Outline 1.12.0 compacted all migrations before v1.3.0 into a baseline ([#13973](https://github.com/outline/outline/pull/13973)). A database created by a version older than v1.3.0 (for example 0.84.0 or 0.86.1) fails to migrate when it is started directly on 1.12.0 or newer.

If you bump `IMAGE_TAG` manually from a 0.x version, step through an intermediate version first:

1. Set `IMAGE_TAG=1.10.1` (any version between v1.3.0 and v1.10.1 works), redeploy and wait until Outline has started and finished its migrations.
2. Set `IMAGE_TAG=1.14.1` and redeploy again.

Back up the `database-data` volume before upgrading.

### Client IP behind a proxy

Set `PROXY_MAX_IPS_COUNT` when you upgrade to 1.14.0 or newer. It is the number of trusted proxies in front of Outline: `1` behind the DollarDeploy proxy only (the default for new launches), `2` if another proxy such as Cloudflare is in front of it. When it is unset, Outline takes the client IP from the first `X-Forwarded-For` entry, which a client can fake to get around rate limits.

### Postgres

PostgreSQL 18+ images store data under `/var/lib/postgresql/18/docker` and refuse to start with the `/var/lib/postgresql/data` mount this template uses ([docker-library/postgres#1259](https://github.com/docker-library/postgres/pull/1259)). Keep `POSTGRES_VERSION` on a 17.x tag. If your app has no `POSTGRES_VERSION` set and Postgres fails to start after a redeploy, set `POSTGRES_VERSION` to the major version your data was created with (check `PG_VERSION` in the volume) and redeploy.

Postgres 17.11 and 17.12 fix security problems, but an app launched with an older `POSTGRES_VERSION` keeps it until you change it. To update from an older 17.x:

1. Back up the `database-data` volume.
2. Set `POSTGRES_VERSION=17.12` and redeploy. No dump/restore is needed within 17.x.
3. If search misses documents or returns wrong results, run `REINDEX DATABASE outline;` in the `postgres` service (`psql -U user -d outline`). It blocks writes while it runs. See the [17.11](https://www.postgresql.org/docs/17/release-17-11.html) and [17.12](https://www.postgresql.org/docs/17/release-17-12.html) release notes for the affected index types.
4. If you use incremental backups, take a new full backup after the update.
