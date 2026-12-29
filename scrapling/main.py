"""HTTP API for Scrapling, every capture needs the API token."""

import asyncio
import hmac
import logging
import os
import re
import secrets
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

BASE = Path(__file__).parent
# Same folder as in setup.sh, must be set before the browser library is imported
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(BASE / "browsers"))

import msgspec  # noqa: E402
from patchright.async_api import async_playwright  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, JSONResponse, Response  # noqa: E402
from starlette.routing import Route  # noqa: E402

from capture import BadRequest, Capture, CaptureRequest, apply_domain_options, capture  # noqa: E402
from guard import GuardProxy  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("scrapling-api")
# Scrapling has its own log handler, do not print its messages twice
logging.getLogger("scrapling").propagate = False

API_TOKEN = os.environ.get("API_TOKEN", "")
APP_URL = os.environ.get("APP_URL", "").rstrip("/")
PROXY_URL = os.environ.get("PROXY_URL", "")
FILES_DIR = Path(os.environ.get("FILES_DIR") or BASE / "files")
FILES_TTL_SECONDS = float(os.environ.get("FILES_TTL_HOURS") or 24) * 3600
MAX_CONCURRENCY = int(os.environ.get("MAX_CONCURRENCY") or 2)
REQUEST_TIMEOUT = float(os.environ.get("REQUEST_TIMEOUT") or 120)
MAX_BODY_BYTES = 10 * 1024 * 1024
UI_FILES = {"app.js", "style.css", "events.json"}
UI_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}
FILE_NAME = re.compile(r"^[A-Za-z0-9_-]{32}\.(png|pdf)$")


@asynccontextmanager
async def lifespan(app: Starlette):
    if len(API_TOKEN) < 16:
        raise RuntimeError("API_TOKEN must be set, 16 characters or more")
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    # The home folder is read-only under systemd, Chromium does not start without a writable one
    home = tempfile.TemporaryDirectory(prefix="scrapling-")
    os.environ.update(HOME=home.name, XDG_CONFIG_HOME=f"{home.name}/config", XDG_CACHE_HOME=f"{home.name}/cache")
    async with async_playwright() as playwright:
        app.state.devices = dict(playwright.devices)
        # Fail the deploy, not the first request, when the browser cannot start
        await (await playwright.chromium.launch(channel="chromium")).close()
    app.state.guard = GuardProxy()
    await app.state.guard.start()
    app.state.slots = asyncio.Semaphore(MAX_CONCURRENCY)
    delete_expired_files()
    yield
    await app.state.guard.stop()
    home.cleanup()


def is_authorized(request: Request) -> bool:
    scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
    token = request.headers.get("x-auth-token") or (bearer.strip() if scheme.lower() == "bearer" else "")
    return hmac.compare_digest(token.encode(), API_TOKEN.encode())


def is_expired(path: Path) -> bool:
    return time.time() - path.stat().st_mtime > FILES_TTL_SECONDS


def delete_expired_files() -> None:
    for path in FILES_DIR.iterdir():
        if FILE_NAME.match(path.name) and is_expired(path):
            path.unlink(missing_ok=True)


def save_file(content: bytes, extension: str) -> str:
    delete_expired_files()
    name = f"{secrets.token_urlsafe(24)}.{extension}"
    (FILES_DIR / name).write_bytes(content)
    return f"{APP_URL}/files/{name}"


def error(message: str, status_code: int) -> JSONResponse:
    return JSONResponse({"message": message, "statusCode": status_code}, status_code)


async def read_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise BadRequest(f"Request is larger than {MAX_BODY_BYTES} bytes")
    return bytes(body)


async def handle(request: Request, with_file: bool) -> Response:
    if not is_authorized(request):
        return error("Unauthorized", 401)
    try:
        options = apply_domain_options(msgspec.json.decode(await read_body(request), type=CaptureRequest))
        async with asyncio.timeout(REQUEST_TIMEOUT), request.app.state.slots:
            state = request.app.state
            result = await capture(options, state.guard.url, PROXY_URL, state.devices, with_file)
    except (BadRequest, msgspec.DecodeError, msgspec.ValidationError, ValueError) as e:
        return error(str(e), 400)
    except TimeoutError:
        return error(f"No result in {REQUEST_TIMEOUT:g} seconds", 504)
    except Exception as e:
        logger.exception("Capture failed")
        return error(f"Capture failed: {e}", 500)
    return JSONResponse(to_payload(options, result, with_file))


def to_payload(options: CaptureRequest, result: Capture, with_file: bool) -> dict[str, Any]:
    # The proxy address can have a password
    echo = {k: v for k, v in msgspec.to_builtins(options).items() if k not in ("html", "proxy", "selectors")}
    status_code = result.status or 200
    payload: dict[str, Any] = {**echo, "url": result.url, "statusCode": status_code}
    if result.error or status_code > 399:
        return {**payload, "message": result.error or f"Invalid status code {status_code}"}

    payload["message"] = "Page scraped"
    if with_file and result.file:
        payload["message"] = "PDF created" if options.pdf else "Screenshot taken"
        payload["screenshotUrl"] = save_file(result.file, "pdf" if options.pdf else "png")
    extra = {
        "title": result.title,
        "browser": result.browser,
        "article": result.article,
        "metadata": result.metadata,
        "data": result.data if options.selectors else None,
    }
    return payload | {k: v for k, v in extra.items() if v is not None}


async def screenshot(request: Request) -> Response:
    return await handle(request, with_file=True)


async def scrape(request: Request) -> Response:
    return await handle(request, with_file=False)


async def get_file(request: Request) -> Response:
    name = request.path_params["name"]
    path = FILES_DIR / name
    if not FILE_NAME.match(name) or not path.is_file() or is_expired(path):
        return error("Not found", 404)
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"})


async def index(request: Request) -> Response:
    # Browsers get the form, API clients the description
    if "text/html" in request.headers.get("accept", ""):
        return FileResponse(BASE / "ui" / "index.html", headers={**UI_HEADERS, "Vary": "Accept"})
    return JSONResponse(
        {
            "name": "Scrapling API",
            "endpoints": ["POST /screenshot", "POST /scrape"],
            "auth": "X-Auth-Token: <API_TOKEN>",
            "docs": "https://github.com/dollardeploy/templates/tree/main/scrapling",
        },
        headers={"Vary": "Accept"},
    )


async def ui_file(request: Request) -> Response:
    name = request.path_params["name"]
    if name == "logo.png":
        return FileResponse(BASE / name, headers=UI_HEADERS)
    if name not in UI_FILES:
        return error("Not found", 404)
    return FileResponse(BASE / "ui" / name, headers=UI_HEADERS)


async def health(_: Request) -> Response:
    return JSONResponse({"status": "ok"})


app = Starlette(
    routes=[
        Route("/", index),
        Route("/ui/{name}", ui_file),
        Route("/health", health),
        Route("/screenshot", screenshot, methods=["POST"]),
        Route("/scrape", scrape, methods=["POST"]),
        Route("/files/{name}", get_file),
    ],
    lifespan=lifespan,
)
