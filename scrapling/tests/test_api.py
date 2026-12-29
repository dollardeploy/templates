import http.server
import os
import tempfile
import sys
import threading
import time
from pathlib import Path

import msgspec
import pytest

TOKEN = "test-token-0123456789"
os.environ.update(API_TOKEN=TOKEN, APP_URL="http://testserver", PROXY_URL="")
sys.path.insert(0, str(Path(__file__).parent.parent))

from patchright.async_api import Error as BrowserError  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from capture import BROWSER_ARGS, CaptureRequest, apply_domain_options, describe_bot_check, validate  # noqa: E402
from guard import is_public_ip  # noqa: E402

PAGE = """<!doctype html><html lang="en"><head><title>Hello</title>
<meta property="og:description" content="About tests"></head>
<body style="margin:0"><article><h1>Hello</h1>%s</article>
<ul><li class="item">One</li><li class="item">Two</li></ul><div style="height:3000px"></div></body></html>""" % (
    "<p>" + "A long enough paragraph of the article text, with commas. " * 20 + "</p>"
)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    main.FILES_DIR = tmp_path_factory.mktemp("files")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def canary():
    """Web server on localhost which must never get a request."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"internal secret")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, hits
    server.shutdown()


def post(client, path, **options):
    return client.post(path, json=options, headers={"X-Auth-Token": TOKEN})


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Auth-Token": "wrong"},
        {"X-Auth-Token": b"\xc3\xa4"},
        {"Authorization": "Bearer wrong"},
        {"Authorization": f"Basic {TOKEN}"},
    ],
)
@pytest.mark.parametrize("path", ["/screenshot", "/scrape"])
def test_token_is_required(client, path, headers):
    response = client.post(path, json={"html": PAGE}, headers=headers)
    assert (response.status_code, response.json()["message"]) == (401, "Unauthorized")
    assert client.post(f"{path}?token={TOKEN}", json={"html": PAGE}).status_code == 401


@pytest.mark.parametrize("token", ["", "short"])
def test_does_not_start_without_token(monkeypatch, token):
    monkeypatch.setattr(main, "API_TOKEN", token)
    with pytest.raises(RuntimeError), TestClient(main.app):
        pass


def test_does_not_start_without_browser(monkeypatch, tmp_path):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    with pytest.raises(Exception, match="Executable doesn't exist"), TestClient(main.app):
        pass


def test_browser_has_a_writable_home(client):
    assert os.environ["HOME"].startswith(tempfile.gettempdir())


def test_browser_crash_is_a_server_error(client, monkeypatch):
    async def fetch(url, **options):
        raise BrowserError("BrowserType.launch_persistent_context: browser has been closed")

    monkeypatch.setattr("capture.StealthyFetcher.async_fetch", fetch)
    assert post(client, "/scrape", html=PAGE).status_code == 500


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"url": "https://example.com", "html": "x"},
        {"url": "file:///etc/passwd"},
        {"url": "javascript:alert(1)"},
        {"url": "http://"},
        {"url": "http://example.com:99999"},
        {"url": 5},
        {"html": PAGE, "width": 100000},
        {"html": PAGE, "pageWait": 600000},
        {"html": PAGE, "device": "Nokia 3310"},
        {"html": PAGE, "proxy": "default"},
        {"html": PAGE, "proxy": "http://127.0.0.1:8080"},
        {"html": PAGE, "selectors": {"bad": "li[["}},
    ],
)
def test_bad_request(client, options):
    response = post(client, "/scrape", **options)
    assert response.status_code == 400, response.text
    assert response.json()["statusCode"] == 400


def test_index_is_a_form_in_browsers(client):
    page = client.get("/", headers={"Accept": "text/html,*/*;q=0.8"})
    assert (page.status_code, page.headers["content-type"]) == (200, "text/html; charset=utf-8")
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert TOKEN not in page.text
    assert client.get("/").json()["name"] == "Scrapling API"


@pytest.mark.parametrize("name, status", [("app.js", 200), ("style.css", 200), ("logo.png", 200), ("events.json", 200), ("main.py", 404)])
def test_ui_files(client, name, status):
    assert client.get(f"/ui/{name}").status_code == status


def test_events_are_valid_requests(client):
    for event in client.get("/ui/events.json").json():
        assert event.get("mode", "screenshot") in ("screenshot", "pdf", "scrape")
        request = msgspec.convert({"url": event["url"], **event.get("options", {})}, CaptureRequest)
        validate(request, main.app.state.devices)


def test_public_health(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.1", "172.17.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1"]
    + ["::1", "::", "fe80::1", "fc00::1", "fec0::1", "ff02::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"],
)
def test_private_ip(ip):
    assert not is_public_ip(ip)


@pytest.mark.parametrize("ip", ["1.1.1.1", "93.184.216.34", "2606:4700:4700::1111", "::ffff:1.1.1.1"])
def test_public_ip(ip):
    assert is_public_ip(ip)


@pytest.mark.parametrize(
    "headers, message",
    [
        ({"server": "cloudflare", "cf-mitigated": "challenge"}, "Cloudflare"),
        ({"server": "DataDome"}, "DataDome"),
        ({"server": "cloudflare"}, None),
        ({}, None),
    ],
)
def test_bot_check_is_named(headers, message):
    result = describe_bot_check(headers)
    assert message in result if message else result is None


def test_domain_options():
    request = CaptureRequest(
        url="https://www.example.com/a",
        page_wait=1,
        domain_options={
            "www.example.com": {"pageWait": 3},
            "example.com": {"pageWait": 2, "scroll": False, "url": "http://evil.test"},
            "ample.com": {"adblock": False},
        },
    )
    merged = apply_domain_options(request)
    assert (merged.page_wait, merged.scroll, merged.adblock) == (3, False, True)
    assert merged.url == "https://www.example.com/a"


def test_screenshot(client):
    payload = post(client, "/screenshot", html=PAGE, width=800, maxHeight=2000).json()
    assert (payload["statusCode"], payload["message"], payload["title"]) == (200, "Screenshot taken", "Hello")
    assert "long enough paragraph" in payload["article"]["markdown"]
    assert payload["metadata"]["description"] == "About tests"
    image = client.get(payload["screenshotUrl"])
    assert image.headers["content-type"] == "image/png"
    size = image.content[16:24]
    assert (int.from_bytes(size[:4]), int.from_bytes(size[4:])) == (800, 2000)


def test_device(client):
    payload = post(client, "/screenshot", html=PAGE, device="iPhone 13", maxHeight=500).json()
    assert "iPhone" in payload["browser"]
    size = client.get(payload["screenshotUrl"]).content[16:24]
    assert int.from_bytes(size[:4]) == 390 * 3


def test_pdf(client):
    payload = post(client, "/screenshot", html=PAGE, pdf=True).json()
    pdf = client.get(payload["screenshotUrl"])
    assert (payload["message"], pdf.headers["content-type"]) == ("PDF created", "application/pdf")
    assert pdf.content.startswith(b"%PDF-")


def test_scrape(client):
    payload = post(client, "/scrape", html=PAGE, selectors={"items": "li.item::text", "none": ".missing"}).json()
    assert payload["data"] == {"items": ["One", "Two"], "none": []}
    assert "screenshotUrl" not in payload


def test_click(client):
    html = "<button id=b onclick=\"document.title='Clicked'\">Go</button>"
    assert post(client, "/scrape", html=html, click="#b").json()["title"] == "Clicked"
    missing = post(client, "/scrape", html=html, click="#missing", pageWait=1000).json()
    assert missing["statusCode"] == 200


def test_file_expires(client):
    url = post(client, "/screenshot", html="<p>x</p>").json()["screenshotUrl"]
    path = main.FILES_DIR / url.rsplit("/", 1)[1]
    old = time.time() - main.FILES_TTL_SECONDS - 1
    os.utime(path, (old, old))
    assert client.get(url).status_code == 404
    main.delete_expired_files()
    assert not path.exists()


def test_file_name_is_checked(client):
    assert client.get("/files/..%2Fmain.py").status_code == 404
    assert client.get("/files/main.py").status_code == 404


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::ffff:127.0.0.1]", "2130706433", "127.0.0.1.nip.io"])
def test_local_address_is_blocked(client, canary, host):
    port, hits = canary
    response = post(client, "/scrape", url=f"http://{host}:{port}/", selectors={"all": "html"}, pageWait=500)
    assert response.json()["statusCode"] >= 400, response.text
    assert "internal secret" not in response.text
    assert hits == []


def test_http_pages_are_allowed():
    disabled = [arg for arg in BROWSER_ARGS if arg.startswith("--disable-features=")]
    assert len(disabled) == 1
    assert "HttpsUpgrades" in disabled[0]
    assert "TranslateUI" in disabled[0]


def test_redirect_to_blocked_page_is_an_error(client, canary):
    port, hits = canary
    html = f"""<script>location.href = "http://127.0.0.1:{port}/"</script>"""
    payload = post(client, "/screenshot", html=html, pageWait=1000).json()
    assert payload["statusCode"] >= 400
    assert "screenshotUrl" not in payload
    assert hits == []


def test_page_cannot_reach_local_address(client, canary):
    port, hits = canary
    base = f"127.0.0.1:{port}"
    html = f"""<iframe src="http://{base}/frame"></iframe><img src="http://localhost:{port}/img">
    <iframe src="file:///etc/passwd"></iframe>
    <script>fetch("http://{base}/fetch", {{mode: "no-cors"}}).catch(() => {{}}); new WebSocket("ws://{base}/ws");
    setTimeout(() => {{ location.href = "http://{base}/redirect" }}, 300)</script>"""
    response = post(client, "/scrape", html=html, pageWait=1000, selectors={"all": "html"})
    assert "internal secret" not in response.text
    assert hits == []
