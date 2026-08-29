"""Small stdlib HTTP client.

Deliberately dependency-free so the daily job runs on a bare box with nothing
but CPython installed. Handles retries, timeouts and JSON decoding, which is
all any of the source adapters need.
"""

from __future__ import annotations

import gzip
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_UA = "product-scout/0.1 (+https://github.com/hugoneve20)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} for {url}: {body[:200]}")
        self.status = status
        self.url = url
        self.body = body


def request(
    url: str,
    *,
    method: str = "GET",
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    data: bytes | dict[str, Any] | None = None,
    timeout: float = 20.0,
    retries: int = 3,
    backoff: float = 2.0,
) -> str:
    """Perform an HTTP request, retrying transient failures with backoff."""
    if params:
        sep = "&" if urllib.parse.urlparse(url).query else "?"
        url = f"{url}{sep}{urllib.parse.urlencode(params, doseq=True)}"

    body: bytes | None = None
    hdrs = {"User-Agent": DEFAULT_UA, "Accept-Encoding": "gzip", **(headers or {})}
    if isinstance(data, dict):
        body = json.dumps(data).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(data, bytes):
        body = data

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    payload = gzip.decompress(payload)
                return payload.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            if exc.code not in RETRY_STATUS or attempt == retries:
                raise HttpError(exc.code, url, text) from exc
            last_error = exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == retries:
                raise
            last_error = exc

        delay = backoff ** attempt
        log.warning("request failed (%s), retrying in %.0fs: %s", last_error, delay, url)
        time.sleep(delay)

    raise RuntimeError("unreachable")  # pragma: no cover


def get_json(url: str, **kwargs: Any) -> Any:
    return json.loads(request(url, **kwargs))
