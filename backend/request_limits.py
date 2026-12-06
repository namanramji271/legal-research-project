"""Request body size limits (fix/security, audit S3), as pure ASGI middleware.

A request whose Content-Length is over the limit gets a 413 before its body is read. A request
without Content-Length (chunked) is counted as it streams and stopped with a 413 at the limit, so
the multipart parser never buffers more than the limit. Uploads get UPLOAD_MAX_BYTES; every other
request gets BODY_MAX_BYTES (the largest legitimate JSON body, /ask with 20 history turns, is
well under 1 MB).
"""

from __future__ import annotations

import json
import os

UPLOAD_PATHS = ("/documents/upload", "/documents/explain-image", "/mapping/check-file")
UPLOAD_MAX_BYTES = int(os.environ.get("UPLOAD_MAX_BYTES", 10 * 1024 * 1024))
BODY_MAX_BYTES = int(os.environ.get("BODY_MAX_BYTES", 1024 * 1024))


def limit_for(path: str) -> int:
    return UPLOAD_MAX_BYTES if path in UPLOAD_PATHS else BODY_MAX_BYTES


async def _send_413(send, limit: int) -> None:
    body = json.dumps({"detail": f"The request is too large. The limit is {limit // (1024 * 1024)} MB."}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class BodySizeLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = limit_for(scope["path"])
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    return await _send_413(send, limit)
            except ValueError:
                pass
        received = 0
        started = False
        rejected = False

        async def counted_receive():
            # FastAPI turns an exception raised while reading the body into a 400, so over the
            # limit this answers 413 itself and tells the app the client went away.
            nonlocal received, rejected, started
            if rejected:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    rejected = True
                    if not started:
                        started = True
                        await _send_413(send, limit)
                    return {"type": "http.disconnect"}
            return message

        async def tracked_send(message):
            nonlocal started
            if rejected:
                return  # the 413 is already sent
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, tracked_send)
        except Exception:
            if not rejected:
                raise
