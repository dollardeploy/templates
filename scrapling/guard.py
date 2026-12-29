"""Local HTTP proxy which lets the browser reach public addresses only.

Pages are not trusted: a redirect, an iframe or a DNS name can point to a service
on this server (redis, postgres) or to the cloud metadata API. The proxy resolves the
name itself and connects to the address it has checked, so DNS rebinding does not help.
"""

import asyncio
import ipaddress
import logging
import socket
from contextlib import suppress
from urllib.parse import urlsplit

logger = logging.getLogger("scrapling-api")

CONNECT_TIMEOUT = 15
MAX_HEAD_BYTES = 64 * 1024
WEB_PORTS = (80, 443)
# Addresses which embed an IPv4 address: NAT64 and 6to4
TRANSLATED_NETWORKS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2002::/16"))


class BlockedAddress(Exception):
    pass


def is_public_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.is_site_local or any(ip in network for network in TRANSLATED_NETWORKS):
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


async def resolve_public(host: str, port: int) -> list[str]:
    """Resolves the host, fails if any of its addresses is not public."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not addresses or not all(is_public_ip(address) for address in addresses):
        raise BlockedAddress(f"{host} is not a public address")
    return addresses


async def connect_public(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    error: Exception | None = None
    for address in await resolve_public(host, port):
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(address, port), CONNECT_TIMEOUT)
        except (OSError, TimeoutError) as e:
            error = e
            continue
        # The server's own public address skips its firewall, leave only websites reachable
        own_address = writer.get_extra_info("sockname")[0] == writer.get_extra_info("peername")[0]
        if own_address and port not in WEB_PORTS:
            writer.close()
            raise BlockedAddress(f"{host}:{port} is this server")
        return reader, writer
    raise error or OSError(f"Cannot connect to {host}")


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with suppress(OSError):
        while data := await reader.read(64 * 1024):
            writer.write(data)
            await writer.drain()
    with suppress(OSError, RuntimeError):
        writer.write_eof()


def _origin_request(method: str, target: str, version: str, headers: list[bytes]) -> bytes:
    """Rewrites a proxy request to the one a web server expects, one request per connection."""
    url = urlsplit(target)
    path = (url.path or "/") + (f"?{url.query}" if url.query else "")
    dropped = (b"connection:", b"proxy-connection:", b"proxy-authorization:", b"keep-alive:")
    kept = [line for line in headers if line and not line.lower().startswith(dropped)]
    head = [f"{method} {path} {version}".encode("latin-1"), *kept, b"Connection: close", b"", b""]
    return b"\r\n".join(head)


class GuardProxy:
    def __init__(self) -> None:
        self._server: asyncio.Server | None = None
        # asyncio keeps weak references only, a running tunnel could be garbage collected
        self._tasks: set[asyncio.Task[None]] = set()
        self.url = ""

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0, limit=MAX_HEAD_BYTES)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"

    async def stop(self) -> None:
        if self._server:
            self._server.close()
        for task in self._tasks:
            task.cancel()

    def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(self._handle(reader, writer))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        upstream: asyncio.StreamWriter | None = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), CONNECT_TIMEOUT)
            request_line, *headers = head.split(b"\r\n")
            method, target, version = request_line.decode("latin-1").split(" ")
            tunnel = method == "CONNECT"
            url = urlsplit(f"//{target}" if tunnel else target)
            if not url.hostname or (not tunnel and url.scheme != "http"):
                raise ValueError("Unsupported proxy request")

            upstream_reader, upstream = await connect_public(url.hostname, url.port or (443 if tunnel else 80))
            if tunnel:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                upstream.write(_origin_request(method, target, version, headers))
            await asyncio.gather(_pipe(reader, upstream), _pipe(upstream_reader, writer))
        except BlockedAddress as e:
            logger.warning("Blocked: %s", e)
            await self._refuse(writer, "403 Forbidden")
        except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            await self._refuse(writer, "502 Bad Gateway")
        finally:
            for stream in (upstream, writer):
                if stream:
                    stream.close()

    @staticmethod
    async def _refuse(writer: asyncio.StreamWriter, status: str) -> None:
        with suppress(OSError):
            writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
            await writer.drain()
