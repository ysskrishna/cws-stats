"""Fetch Chrome Web Store item pages (urllib only, polite retries)."""

from __future__ import annotations

import http.client
import socket
import time
import urllib.error
import urllib.request
from typing import Callable, Optional, Tuple

from . import __version__
from .parser import CwsError, EXT_ID_RE, ItemStats, NotFoundError, parse_item_page

BASE_URL = "https://chromewebstore.google.com/detail/{id}?hl={lang}"
USER_AGENT = (
    f"Mozilla/5.0 (compatible; cws-stats/{__version__}; "
    "+https://github.com/ysskrishna/cws-stats)"
)


class FetchError(CwsError):
    """Network / HTTP level failure after retries."""


def fetch_html(
    extension_id: str,
    lang: str = "en",
    timeout: float = 30.0,
    retries: int = 3,
    backoff: float = 2.0,
    urlopen: Optional[Callable[..., object]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Tuple[str, str]:
    """Return (html, final_url). 404 raises NotFoundError; 429/5xx/network errors are retried."""
    if not EXT_ID_RE.match(extension_id):
        raise ValueError(f"bad extension id: {extension_id!r}")
    opener = urlopen or urllib.request.urlopen
    url = BASE_URL.format(id=extension_id, lang=lang)
    last: Optional[str] = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept-Language": f"{lang},en;q=0.8"}
        )
        wait = backoff * (2**attempt)
        try:
            with opener(req, timeout=timeout) as resp:  # type: ignore[operator]
                body = resp.read().decode("utf-8", errors="replace")  # type: ignore[attr-defined]
                final = getattr(resp, "geturl", lambda: url)()
                return body, final
        except urllib.error.HTTPError as e:
            e.close()  # release the error response body before retrying
            if e.code == 404:
                raise NotFoundError(f"extension {extension_id} not found (HTTP 404)") from e
            last = f"HTTP {e.code}"
            if e.code not in (408, 425, 429, 500, 502, 503, 504):
                raise FetchError(f"{extension_id}: {last}") from e
            ra = e.headers.get("Retry-After") if e.headers else None
            if ra and ra.isdigit():
                wait = max(wait, min(int(ra), 60))
        except (
            urllib.error.URLError,
            http.client.HTTPException,  # e.g. IncompleteRead on a truncated body
            socket.timeout,
            TimeoutError,
            ConnectionError,
        ) as e:
            last = f"network error: {getattr(e, 'reason', e)}"
        if attempt < retries:
            sleep(wait)
    raise FetchError(f"{extension_id}: giving up after {retries + 1} attempts ({last})")


def fetch_stats(extension_id: str, **kwargs) -> ItemStats:
    """Fetch and parse one extension. Raises CwsError subclasses on expected failures."""
    html, final_url = fetch_html(extension_id, **kwargs)
    if "/detail/empty-title/" in final_url:
        raise NotFoundError(
            f"extension {extension_id} not found (store redirected to an empty page; "
            "it may have been removed or the id is wrong)"
        )
    return parse_item_page(html, extension_id)
