# Scrapling API

HTTP API for [Scrapling](https://github.com/D4Vinci/Scrapling): screenshots, PDFs, articles and scraped data from a real browser. Runs natively under systemd, dependencies are managed with [uv](https://docs.astral.sh/uv/).

## Usage

Open the app in a browser to try it: capture a page as a screenshot, a PDF, or text and data, change its settings and run it again. "Import test pages" adds the pages from [`ui/events.json`](./ui/events.json), including bot detection checks. Captures are kept in the browser, the token in the browser tab only.

Every capture needs the `API_TOKEN` from the app environment, as `X-Auth-Token: <token>` or `Authorization: Bearer <token>`.

```bash
curl https://your-app.example.com/screenshot \
  -H "X-Auth-Token: $API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com"}'
```

```json
{
  "url": "https://example.com/",
  "statusCode": 200,
  "message": "Screenshot taken",
  "screenshotUrl": "https://your-app.example.com/files/4LdBbc4HXjmreKgTHtx_yRaE35LqYnWT.png",
  "title": "Example Domain",
  "article": { "title": "Example Domain", "content": "<div>...</div>", "markdown": "...", "excerpt": "..." },
  "metadata": { "title": "Example Domain", "provider": "example", "language": "en" },
  "browser": "Mozilla/5.0 ..."
}
```

Pick data with CSS selectors, `::text` and `::attr(name)` are supported:

```bash
curl https://your-app.example.com/scrape \
  -H "X-Auth-Token: $API_TOKEN" \
  -d '{"url": "https://quotes.toscrape.com", "selectors": {"quotes": ".quote .text::text", "authors": ".author::text"}}'
```

The values are returned in `data`, as a list for each selector.

| Endpoint            | Token | Result                                                                 |
| ------------------- | ----- | ---------------------------------------------------------------------- |
| `POST /screenshot`  | yes   | PNG or PDF in `screenshotUrl`, plus everything from `/scrape`          |
| `POST /scrape`      | yes   | `title`, `article`, `metadata` and `data`                              |
| `GET /files/<name>` | no    | A captured file. Names are random, files expire after `FILES_TTL_HOURS` |
| `GET /`             | no    | Start page in a browser, a short description for API clients           |
| `GET /health`       | no    | Health check                                                           |

## Options

| Option                      | Default | Description                                                             |
| --------------------------- | ------- | ----------------------------------------------------------------------- |
| `url`                       |         | Page to open. Required, unless `html` is set                            |
| `html`                      |         | HTML to render instead of a page                                        |
| `pdf`                       | `false` | Create an A4 PDF, not a PNG. `article` and `metadata` are left out      |
| `parse`                     | `true`  | Return `article` and `metadata`                                         |
| `selectors`                 |         | Name to CSS selector                                                    |
| `width`, `height`           | 1440, 1024 | Browser window size                                                  |
| `maxHeight`                 | `-1`    | Screenshot height limit, 10240 at most                                  |
| `device`                    |         | Playwright device name, e.g. `iPhone 13`. Replaces `width` and `height` |
| `agent`                     |         | User agent                                                              |
| `pageWait`                  | 3000    | Milliseconds. The page gets up to 3 times as long to finish loading     |
| `scroll`                    | `true`  | Scroll down first, so that lazy images load                             |
| `adblock`                   | `true`  | Block ads and trackers                                                  |
| `block`                     |         | List of URL patterns to block, `*` matches anything                     |
| `click`                     |         | CSS selector to click before the capture                                |
| `clickInFrame`              |         | Same, in any frame of the page                                          |
| `clickAndWaitForNavigation`, `clickAndWaitForRequest` | | Same, then wait for the page to load                |
| `proxy`                     |         | `http`, `https` or `socks5` address, or `default` to use `PROXY_URL`    |
| `solveCloudflare`           | `false` | Let Scrapling go through Cloudflare checks, slower                      |
| `domainOptions`             |         | Options by domain, e.g. `{"example.com": {"pageWait": 8000}}`           |

Unknown options are ignored.

## Errors

A page which fails to open still returns HTTP 200: check `statusCode` in the response, it has the status of the page, or 500 when there is no connection.

| HTTP status | Reason                             |
| ----------- | ---------------------------------- |
| 400         | Wrong option                       |
| 401         | Wrong or missing token             |
| 500         | Capture failed                     |
| 504         | No result within `REQUEST_TIMEOUT` |

## Bot protection

Some sites refuse the page with status 403, and `message` names the protection when it is Cloudflare or DataDome. They score the IP address, and addresses of hosting providers have a bad score, so a page can open on your computer and be blocked on the server.

- `"solveCloudflare": true` can pass Cloudflare checks. It takes up to a minute and can still fail from a server address.
- `"proxy": "default"` with `PROXY_URL` set to a residential proxy helps the most. DataDome has no solver, a proxy is the only option.

Check that the terms of the site allow scraping.

## Settings

| Variable          | Default   | Description                                            |
| ----------------- | --------- | ------------------------------------------------------ |
| `API_TOKEN`       | generated | Token, 16 characters or more. Change it and redeploy to revoke |
| `MAX_CONCURRENCY` | 2         | Browsers at the same time, other requests wait         |
| `REQUEST_TIMEOUT` | 120       | Seconds for one request, waiting included              |
| `FILES_TTL_HOURS` | 24        | How long captured files are available                  |
| `PROXY_URL`       |           | Proxy for requests with `"proxy": "default"`           |

## Security

- Pages open through a local proxy ([`guard.py`](./guard.py)) which connects to public addresses only. A page, a redirect or a DNS name cannot reach databases on the server or the cloud metadata API. With `proxy` set, your proxy decides what is reachable.
- Each request gets a new browser with an empty profile.
- Chromium runs without its own sandbox, because the systemd unit does not allow new namespaces. The unit is the boundary: no new privileges, a read-only system and a private `/tmp`.

## Development

```bash
uv sync
PLAYWRIGHT_BROWSERS_PATH="$PWD/browsers" uv run patchright install --with-deps --no-shell chromium
uv run pytest
API_TOKEN=a-local-test-token uv run uvicorn main:app --port 8000
```

To update Scrapling, change its version in `pyproject.toml` and run `uv lock`.
