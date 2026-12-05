"""Text travels compressed: the app's code and styles, and the library's lists (JSON).

Over the internet (Shelf at work, on the phone away from home) the app is about 970 KB and a third
of that gzipped, and a big list shrinks as much. Only what's known to be text is packed: music,
video, pictures and anything of a kind Shelf doesn't name go as they are, and so does any answer
asked for in part (a Range request: seeking in a song), so streaming and seeking never change.
"""

from __future__ import annotations

import zlib

import anyio.to_thread
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MINIMUM = 1024  # smaller answers aren't worth packing
LEVEL = 6  # nearly level 9's size for a fraction of the work
THREAD_FROM = 128 * 1024  # bigger bodies are packed away from the event loop, so nothing waits on it
_TEXTLIKE = {"application/json", "application/javascript", "application/x-javascript", "application/xml",
             "image/svg+xml"}


def compressible(content_type: str) -> bool:
    """Whether an answer of this type is text worth packing (never a stream of events)."""
    kind = content_type.partition(";")[0].strip().lower()
    if kind == "text/event-stream":
        return False
    return kind.startswith("text/") or kind in _TEXTLIKE or kind.endswith(("+json", "+xml"))


def accepts_gzip(accept_encoding: str) -> bool:
    for part in accept_encoding.split(","):
        name, _, params = part.partition(";")
        if name.strip().lower() in ("gzip", "*"):
            q = params.strip().lower()
            try:
                return not (q.startswith("q=") and float(q[2:]) == 0)
            except ValueError:
                return True
    return False


def _gzip(body: bytes) -> bytes:
    packer = zlib.compressobj(LEVEL, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return packer.compress(body) + packer.flush()


class Compress:
    """ASGI middleware: gzip for text answers to clients that take it."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] == "HEAD":
            await self.app(scope, receive, send)
            return
        asked = Headers(scope=scope)
        if "range" in asked or not accepts_gzip(asked.get("accept-encoding", "")):
            await self.app(scope, receive, send)
            return

        start: Message | None = None
        as_is = False
        packer = None

        def packed_headers(message: Message) -> MutableHeaders:
            headers = MutableHeaders(scope=message)
            headers["Content-Encoding"] = "gzip"
            vary = headers.get("vary", "")
            if "accept-encoding" not in vary.lower():
                headers["Vary"] = f"{vary}, Accept-Encoding" if vary else "Accept-Encoding"
            etag = headers.get("etag")
            if etag and not etag.startswith("W/"):
                headers["ETag"] = "W/" + etag  # the same file, packed: StaticFiles still answers 304 to it
            return headers

        async def send_packed(message: Message) -> None:
            nonlocal start, as_is, packer
            if as_is:
                await send(message)
                return
            if message["type"] == "http.response.start":
                headers = Headers(raw=message.get("headers", []))
                if (message["status"] in (204, 206, 304) or "content-encoding" in headers
                        or "content-range" in headers or not compressible(headers.get("content-type", ""))):
                    as_is = True
                    await send(message)
                else:
                    message.setdefault("headers", [])
                    start = message
                return
            if message["type"] != "http.response.body":  # anything else (a zero-copy file send): as it is
                as_is = True
                if start is not None:
                    await send(start)
                await send(message)
                return
            body = message.get("body", b"")
            more = message.get("more_body", False)
            if packer is None:
                if not more:  # the whole answer at once: the usual case
                    if len(body) < MINIMUM:
                        as_is = True
                        await send(start)
                        await send(message)
                        return
                    packed = await anyio.to_thread.run_sync(_gzip, body) if len(body) >= THREAD_FROM else _gzip(body)
                    headers = packed_headers(start)
                    headers["Content-Length"] = str(len(packed))
                    await send(start)
                    await send({"type": "http.response.body", "body": packed})
                    return
                packer = zlib.compressobj(LEVEL, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
                headers = packed_headers(start)
                del headers["Content-Length"]
                await send(start)
            # A streamed answer: each part is sent as it comes, so progress shown as it happens still is.
            out = packer.compress(body) + (packer.flush(zlib.Z_SYNC_FLUSH) if more else packer.flush())
            await send({"type": "http.response.body", "body": out, "more_body": more})

        await self.app(scope, receive, send_packed)
