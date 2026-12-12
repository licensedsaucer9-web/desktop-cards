"""The one HTTP GET both providers use: gzip, conditional requests, and the headers worth keeping.

MET asks clients to identify themselves, to honour `Expires` and `Last-Modified`, and not to fetch
again before the response says it is stale. This module therefore returns the headers instead of
throwing them away, and turns a `304 Not Modified` into `NotModified` so the caller can keep the
reading it already has. A failed request carries its status and `Retry-After` out as `Failed`, which
is what the cache needs to back off for the right length of time. Standard library only.
"""

from __future__ import annotations

import gzip
import http.client
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

TIMEOUT = 20.0


class NotModified(Exception):
    """The server confirmed our cached copy is still current (HTTP 304)."""

    def __init__(self, meta: dict[str, Any]):
        super().__init__("not modified")
        self.meta = meta


class Failed(Exception):
    """A request that produced no body, with the status and Retry-After when the server sent them."""

    def __init__(self, message: str, status: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def _seconds(value: Any) -> int | None:
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _retry_after(value: Any) -> int | None:
    """Retry-After as seconds from now; the header may hold a number or an HTTP date."""
    seconds = _seconds(value)
    if seconds is not None or not value:
        return seconds
    try:
        when = parsedate_to_datetime(str(value))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0, round((when - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def meta_from(headers: Any) -> dict[str, Any]:
    """`expires` (epoch seconds), `last_modified` and `retry_after`, as far as the server sent them."""
    expires = None
    raw = headers.get("Expires") if headers else None
    if raw:
        try:
            expires = parsedate_to_datetime(raw).timestamp()
        except (TypeError, ValueError, OverflowError):
            expires = None
    return {
        "expires": expires,
        "last_modified": (headers.get("Last-Modified") if headers else None),
        "retry_after": _retry_after(headers.get("Retry-After")) if headers else None,
    }


def get(
    url: str,
    headers: dict[str, str],
    timeout: float = TIMEOUT,
    conditional: dict[str, Any] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """(body, meta) for a GET. Raises NotModified, Failed, or the usual urllib errors."""
    request_headers = {"Accept-Encoding": "gzip", **headers}
    last_modified = (conditional or {}).get("last_modified")
    if last_modified:
        request_headers["If-Modified-Since"] = str(last_modified)
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            if (response.headers.get("Content-Encoding") or "").lower() == "gzip":
                body = gzip.decompress(body)
            return body, meta_from(response.headers)
    except urllib.error.HTTPError as exc:
        meta = meta_from(exc.headers)
        if exc.code == 304:
            raise NotModified(meta) from exc
        raise Failed(f"HTTP {exc.code} {exc.reason}", exc.code, meta["retry_after"]) from exc
    except (EOFError, zlib.error, gzip.BadGzipFile, http.client.HTTPException) as exc:
        # A cut-off or mangled body is a failed request like any other, and must back off like one.
        raise Failed(f"broken response: {str(exc) or exc.__class__.__name__}") from exc
