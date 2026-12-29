"""Opens a page with Scrapling and collects the screenshot or PDF, article, metadata and selectors."""

import asyncio
import fnmatch
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import msgspec
from markdownify import markdownify
from patchright.async_api import Error as BrowserError
from patchright.async_api import Page, Route
from scrapling.engines.constants import DEFAULT_ARGS, STEALTH_ARGS
from scrapling.fetchers import StealthyFetcher
from scrapling.parser import Selector

from guard import resolve_public

logger = logging.getLogger("scrapling-api")

VENDOR = Path(__file__).parent / "vendor"
READABILITY_JS = (VENDOR / "readability.js").read_text()
METADATA_JS = (VENDOR / "metadata.js").read_text()
ARTICLE_JS = f"() => {{ {READABILITY_JS}\nreturn new Readability(document.cloneNode(true)).parse(); }}"
PAGE_METADATA_JS = f"() => {{ {METADATA_JS}\nreturn globalThis.getPageMetadata(document, String(location)); }}"

# Address of the page rendered from the html option, never requested over the network
HTML_URL = "http://html.invalid/"
MAX_HEIGHT = 10240
# Scrapling replaces the list of disabled features of the browser driver, which turns on the HTTPS-only
# mode of Chromium and http pages do not open. The last flag wins and Scrapling does not keep the order
# of extra_flags, so all flags are set here.
HTTPS_ONLY_FEATURES = "HttpsUpgrades,HttpsFirstBalancedMode,HttpsFirstBalancedModeAutoEnable"
BROWSER_ARGS = [
    f"{arg},{HTTPS_ONLY_FEATURES}" if arg.startswith("--disable-features=") else arg
    for arg in (*DEFAULT_ARGS, *STEALTH_ARGS)
] + ["--webrtc-ip-handling-policy=disable_non_proxied_udp", "--force-webrtc-ip-handling-policy"]
CONSENT_BUTTON = re.compile(r"^\s*(accept|allow|agree to)( all)?( cookies)?\s*$|^\s*i agree\s*$", re.IGNORECASE)


class BadRequest(Exception):
    pass


class CaptureRequest(msgspec.Struct, rename="camel", omit_defaults=True):
    url: str | None = None
    html: str | None = None
    pdf: bool = False
    parse: bool = True
    width: int = 1440
    height: int = 1024
    max_height: int = -1
    page_wait: int = 3000
    scroll: bool = True
    device: str | None = None
    agent: str | None = None
    adblock: bool = True
    block: list[str] = []
    click: str | None = None
    click_and_wait_for_navigation: str | None = None
    click_and_wait_for_request: str | None = None
    click_in_frame: str | None = None
    proxy: str | None = None
    solve_cloudflare: bool = False
    selectors: dict[str, str] = {}
    domain_options: dict[str, dict[str, Any]] = {}


@dataclass
class Capture:
    url: str
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    title: str | None = None
    browser: str | None = None
    article: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    data: dict[str, list[str]] = field(default_factory=dict)
    file: bytes | None = None
    error: str | None = None


def describe_bot_check(headers: dict[str, str]) -> str | None:
    """Names the bot protection which refused the page, None when the site itself answered."""
    if headers.get("cf-mitigated") == "challenge":
        return "Blocked by a Cloudflare check, try solveCloudflare or a residential proxy"
    if headers.get("server", "").lower() == "datadome":
        return "Blocked by DataDome bot protection, try a residential proxy"
    return None


def apply_domain_options(request: CaptureRequest) -> CaptureRequest:
    """Merges options of the matching domains, the most specific domain wins."""
    host = urlsplit(request.url or "").hostname or ""
    matching = [d for d in request.domain_options if host == d or host.endswith(f".{d}")]
    options = msgspec.to_builtins(request)
    options.pop("domainOptions", None)
    for domain in sorted(matching, key=len):
        overrides = request.domain_options[domain]
        options.update({k: v for k, v in overrides.items() if k not in ("url", "html", "domainOptions")})
    return msgspec.convert(options, CaptureRequest)


def validate(request: CaptureRequest, devices: dict[str, Any]) -> None:
    if bool(request.url) == bool(request.html):
        raise BadRequest("Specify either url or html")
    if request.url:
        try:
            url = urlsplit(request.url)
            valid = url.scheme in ("http", "https") and bool(url.hostname) and url.port != 0
        except ValueError:
            valid = False
        if not valid:
            raise BadRequest("url must be a valid http or https address")
    limits = [
        ("width", request.width, 100, 3840),
        ("height", request.height, 100, 4320),
        ("pageWait", request.page_wait, 0, 30000),
    ]
    for name, value, low, high in limits:
        if not low <= value <= high:
            raise BadRequest(f"{name} must be between {low} and {high}")
    if request.device and request.device not in devices:
        raise BadRequest(f"Unknown device: {request.device}")


async def capture(
    request: CaptureRequest, guard_url: str, default_proxy: str, devices: dict[str, Any], with_file: bool
) -> Capture:
    validate(request, devices)
    device = devices.get(request.device or "", {})
    viewport = device.get("viewport") or {"width": request.width, "height": request.height}
    result = Capture(url=request.url or HTML_URL)

    async def setup(page: Page) -> None:
        await _setup_page(page, request, result)

    failures: list[Exception] = []

    async def action(page: Page) -> None:
        # Scrapling only logs errors of the page action, keep them to report
        try:
            await _run_actions(page, request, result, viewport, with_file)
        except Exception as e:
            failures.append(e)

    try:
        await StealthyFetcher.async_fetch(
            result.url,
            headless=True,
            retries=1,
            timeout=max(30000, request.page_wait * 3),
            proxy=await _proxy(request, guard_url, default_proxy),
            block_ads=request.adblock,
            solve_cloudflare=request.solve_cloudflare,
            google_search=bool(request.url),
            useragent=request.agent or device.get("user_agent"),
            page_setup=setup,
            page_action=action,
            additional_args={
                "args": BROWSER_ARGS,
                "viewport": viewport,
                "screen": viewport,
                "device_scale_factor": device.get("device_scale_factor", 1),
                "is_mobile": device.get("is_mobile", False),
                "has_touch": device.get("has_touch", False),
                "color_scheme": "light",
                "accept_downloads": False,
            },
        )
    except BrowserError as e:
        if not e.message.startswith("Page.goto"):
            raise
        logger.warning("Cannot open the page: %s", e.message.splitlines()[0])
        result.error = e.message.splitlines()[0]
        result.status = 500
    if failures:
        raise failures[0]
    return result


async def _proxy(request: CaptureRequest, guard_url: str, default_proxy: str) -> str:
    if not request.proxy:
        return guard_url
    proxy = default_proxy if request.proxy == "default" else request.proxy
    if not proxy:
        raise BadRequest("PROXY_URL is not set")
    url = urlsplit(proxy)
    if url.scheme not in ("http", "https", "socks5") or not url.hostname:
        raise BadRequest("proxy must be a http, https or socks5 address")
    # PROXY_URL is set by the owner of the server and may be a private address
    if request.proxy != "default":
        try:
            await resolve_public(url.hostname, url.port or 80)
        except Exception as e:
            raise BadRequest("proxy must be a public address") from e
    return proxy


async def _setup_page(page: Page, request: CaptureRequest, result: Capture) -> None:
    def on_response(response: Any) -> None:
        if response.request.is_navigation_request() and response.frame == page.main_frame:
            result.status = response.status
            result.headers = response.headers

    page.on("response", on_response)

    if request.block:
        pattern = re.compile("|".join(fnmatch.translate(p if "*" in p else f"*{p}*") for p in request.block))

        async def abort(route: Route) -> None:
            await route.abort()

        await page.route(pattern, abort)

    if request.html:

        async def fulfill(route: Route) -> None:
            await route.fulfill(body=request.html or "", content_type="text/html; charset=utf-8")

        await page.route(HTML_URL, fulfill)


async def _run_actions(
    page: Page, request: CaptureRequest, result: Capture, viewport: dict[str, int], with_file: bool
) -> None:
    await _settle(page, request.page_wait * 3)
    if page.url.startswith("chrome-error:"):
        result.status = 500
        result.error = "The page redirects to an address which cannot be opened"
        return
    result.url = page.url if request.url else ""
    if result.status is not None and result.status > 399:
        result.error = describe_bot_check(result.headers)
        return

    await _click(page, request)
    if request.url:
        await _dismiss_consent(page)

    page_height = await page.evaluate("() => document.documentElement?.scrollHeight ?? 0")
    limit = MAX_HEIGHT if request.max_height <= 0 else min(request.max_height, MAX_HEIGHT)
    height = max(1, min(page_height or viewport["height"], limit))
    if request.scroll:
        await _scroll(page, height, viewport["height"])
    await _settle(page, 3000)

    result.url = page.url if request.url else ""
    result.title = await page.title()
    result.browser = await page.evaluate("() => navigator.userAgent")
    for name, selector in request.selectors.items():
        result.data[name] = await _select(page, selector)
    if request.parse and not request.pdf:
        await _parse(page, result)
    if with_file:
        result.file = await _render(page, request, viewport["width"], height)


async def _settle(page: Page, timeout: int) -> None:
    """Waits for the network to go quiet, pages which never do are captured as they are."""
    if timeout > 0:
        try:
            await page.wait_for_load_state("networkidle", timeout=timeout)
        except BrowserError:
            logger.info("Network is still busy after %s ms", timeout)


async def _click(page: Page, request: CaptureRequest) -> None:
    """Clicks are best effort: a missing consent dialog must not fail the capture."""
    timeout = max(request.page_wait, 1000)
    steps = [
        (request.click_and_wait_for_request, [page.main_frame], True),
        (request.click, [page.main_frame], False),
        (request.click_in_frame, page.frames, True),
        (request.click_and_wait_for_navigation, [page.main_frame], True),
    ]
    for selector, frames, wait in steps:
        if not selector:
            continue
        clicked = False
        for frame in frames:
            try:
                await frame.locator(selector).first.click(timeout=timeout if len(frames) == 1 else 1000)
                clicked = True
            except BrowserError as e:
                logger.info("Cannot click %s: %s", selector, e.message.splitlines()[0])
        if clicked and wait:
            await asyncio.sleep(0.2)
            await _settle(page, timeout)


async def _dismiss_consent(page: Page) -> None:
    try:
        button = page.get_by_role("button", name=CONSENT_BUTTON).first
        if await button.is_visible():
            await button.click(timeout=1000)
    except BrowserError:
        logger.info("Consent dialog is not dismissed")


async def _scroll(page: Page, height: int, step: int) -> None:
    """Scrolls one viewport at a time so that lazy images start loading."""
    for position in range(step, height, step):
        await page.evaluate("y => window.scrollTo(0, y)", position)
        await asyncio.sleep(0.1)
    await page.evaluate("() => window.scrollTo(0, 0)")


async def _select(page: Page, selector: str) -> list[str]:
    try:
        return [str(value) for value in Selector(await page.content(), url=page.url).css(selector).getall()]
    except BrowserError:
        raise
    except Exception as e:
        raise BadRequest(f"Invalid selector {selector}: {e}") from e


async def _parse(page: Page, result: Capture) -> None:
    try:
        article = await page.evaluate(ARTICLE_JS)
        if article:
            content = article.get("content")
            result.article = {
                **{k: v for k, v in article.items() if v is not None},
                "markdown": markdownify(content, heading_style="ATX", strip=["img"]).strip() if content else "",
                "textContent": "",
            }
    except BrowserError as e:
        logger.warning("Cannot parse the article: %s", e.message.splitlines()[0])
    try:
        result.metadata = await page.evaluate(PAGE_METADATA_JS)
    except BrowserError as e:
        logger.warning("Cannot parse the metadata: %s", e.message.splitlines()[0])


async def _render(page: Page, request: CaptureRequest, width: int, height: int) -> bytes:
    if request.pdf:
        margin = {"top": "1cm", "bottom": "1cm", "left": "1cm", "right": "1cm"}
        return await page.pdf(format="A4", print_background=True, margin=margin)
    return await page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": width, "height": height})
