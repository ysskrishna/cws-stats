"""Parse a Chrome Web Store item page into numbers.

Two strategies are used, in order:

1. The `AF_initDataCallback({key: 'ds:0', ...})` JSON payload embedded in the
   page. It carries the *exact* rating, rating count and the user bucket as plain
   numbers and is language independent.
2. A fallback over the rendered English HTML (`?hl=en`), which only has the
   abbreviated text the store shows ("23M users", "4K ratings", "10,000+ users").

Only the standard library is used.
"""

from __future__ import annotations

import html as _html
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

EXT_ID_RE = re.compile(r"^[a-p]{32}$")


class CwsError(Exception):
    """Base class for all expected cws-stats failures."""


class ParseError(CwsError):
    """The page was fetched but no usable stats could be extracted."""


class NotFoundError(CwsError):
    """The extension does not exist (or was removed from the store)."""


@dataclass
class ItemStats:
    extension_id: str
    name: Optional[str] = None
    users: Optional[int] = None
    users_text: Optional[str] = None
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    version: Optional[str] = None
    last_updated: Optional[str] = None  # ISO date, e.g. 2026-12-10
    source: str = "ds0"  # "ds0" (embedded JSON) or "dom" (rendered HTML)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- ids


def extract_extension_id(value: str) -> str:
    """Accept a bare 32-char id or any Chrome Web Store URL containing one."""
    value = (value or "").strip()
    if EXT_ID_RE.match(value):
        return value
    if "://" in value or value.startswith("chrome.google.com") or value.startswith("chromewebstore."):
        if "://" not in value:
            value = "https://" + value
        path = urlparse(value).path
        for seg in reversed([s for s in path.split("/") if s]):
            if EXT_ID_RE.match(seg):
                return seg
    raise ValueError(
        f"not a Chrome Web Store extension id or URL: {value!r} "
        "(expected 32 characters a-p, e.g. ddkjiahejlhfcafbddmgiahcphecmpfh)"
    )


def split_ids(values: Any) -> List[str]:
    """Split ids given as a string (commas / whitespace / newlines) or a list.

    Duplicates are removed, order is kept. Raises ValueError on a bad entry.
    """
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out: List[str] = []
    for chunk in values:
        for token in re.split(r"[,\s]+", chunk or ""):
            if not token:
                continue
            ext_id = extract_extension_id(token)
            if ext_id not in out:
                out.append(ext_id)
    return out


# ------------------------------------------------------------------------ numbers

_COUNT_RE = re.compile(
    r"^\s*(?P<lt><|≤|fewer\s+than|less\s+than)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<suffix>[KkMmBb])?\s*(?P<plus>\+)?\s*$",
    re.I,
)
_MULT = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def parse_count(text: Optional[str]) -> Optional[int]:
    """Parse the store's abbreviated counts into an int.

    >>> parse_count("10,000+")
    10000
    >>> parse_count("23M users")
    23000000
    >>> parse_count("43.2K ratings")
    43200
    >>> parse_count("<100")
    99

    A "<N" bucket (CWS shows this for brand-new items) is returned as N-1, a
    documented upper-bound approximation; "No ratings"/"No users" is 0.
    """
    if text is None:
        return None
    t = _html.unescape(str(text)).replace("\xa0", " ").strip()
    t = re.sub(r"\s*(users?|ratings?|reviews?)\s*$", "", t, flags=re.I).strip()
    if re.fullmatch(r"no|none|zero", t, flags=re.I):
        return 0
    m = _COUNT_RE.match(t)
    if not m:
        return None
    value = float(m.group("num").replace(",", ""))
    if m.group("suffix"):
        value *= _MULT[m.group("suffix").lower()]
    n = int(round(value))
    if m.group("lt"):
        n = max(n - 1, 0)
    return n


# ---------------------------------------------------------------------------- html


def _strip_noise(doc: str) -> str:
    doc = re.sub(r"<style\b[^>]*>.*?</style>", "", doc, flags=re.S | re.I)
    doc = re.sub(r"<script\b[^>]*>.*?<\/script>", "", doc, flags=re.S | re.I)
    return doc


def _text(fragment: str) -> str:
    return _html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _extract_ds0(doc: str) -> Optional[List[Any]]:
    m = re.search(r"AF_initDataCallback\(\{\s*key:\s*'ds:0'\s*,\s*hash:\s*'[^']*'\s*,\s*data:", doc)
    if not m:
        return None
    try:
        payload, _ = json.JSONDecoder().raw_decode(doc[m.end():].lstrip())
    except ValueError:
        return None
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        return None
    item = payload[0]
    if len(item) < 15 or not isinstance(item[0], str) or not EXT_ID_RE.match(item[0]):
        return None
    return item


def _num(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


_DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%Y-%m-%d")


def parse_date(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    t = _html.unescape(text).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _detail(doc: str, label: str) -> Optional[str]:
    m = re.search(
        r"<div[^>]*>\s*" + re.escape(label) + r"\s*</div>\s*<div[^>]*>\s*([^<]+?)\s*</div>",
        doc,
        flags=re.I,
    )
    return _html.unescape(m.group(1)).strip() if m else None


def _is_generic_page(doc: str) -> bool:
    """The store serves a title-less shell page for removed / unknown items."""
    m = re.search(r"<title>\s*([^<]*?)\s*</title>", doc, flags=re.I)
    title = _html.unescape(m.group(1)).strip() if m else ""
    return title in ("", "Chrome Web Store") and "<h1" not in doc.lower()


def parse_item_page(doc: str, extension_id: Optional[str] = None) -> ItemStats:
    """Parse a Chrome Web Store item page (HTML text) into ItemStats.

    Raises NotFoundError for the store's empty shell page and ParseError when
    neither strategy finds any numbers.
    """
    if extension_id is not None and not EXT_ID_RE.match(extension_id):
        raise ValueError(f"bad extension id: {extension_id!r}")
    item = _extract_ds0(doc)
    if item is not None and extension_id and item[0] != extension_id:
        item = None  # payload belongs to a different item: do not trust it
    clean = _strip_noise(doc)

    if item is None and _is_generic_page(clean):
        raise NotFoundError(
            f"extension {extension_id or '?'} not found (the store returned its empty page; "
            "it may have been removed or the id is wrong)"
        )

    stats = ItemStats(extension_id=extension_id or (item[0] if item else ""))

    # --- DOM values (also used to complete the ds0 path) -------------------------
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", clean, flags=re.S | re.I)
    dom_name = _text(h1.group(1)) if h1 else None
    if not dom_name:
        og = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', clean, flags=re.I)
        if og:
            dom_name = re.sub(r"\s*-\s*Chrome Web Store\s*$", "", _html.unescape(og.group(1))).strip() or None
    um = re.search(r">\s*([^<>]{1,24}?)\s*</span>\s*<span[^>]*>\s*users?\s*</span>", clean, flags=re.I)
    if um:
        dom_users_text = _html.unescape(um.group(1)).strip()
    else:
        um2 = re.search(r"(<\s*\d[\d,]*|\d[\d,.]*\s*[KkMm]?\+?)\s+users?\b", _text(clean))
        dom_users_text = um2.group(1).strip() if um2 else None
    rm = re.search(r"Average rating\s+([\d.]+)\s+out of 5", clean, flags=re.I)
    dom_rating = float(rm.group(1)) if rm else None
    cm = re.search(r">\s*(No|[\d.,]+\s*[KkMm]?)\s+ratings?\s*<", clean, flags=re.I)
    dom_rating_count = parse_count(cm.group(1)) if cm else None
    version = _detail(clean, "Version")
    updated = parse_date(_detail(clean, "Updated"))

    if item is not None:
        stats.source = "ds0"
        stats.name = item[2] if isinstance(item[2], str) and item[2] else dom_name
        r = _num(item[3])
        stats.rating = round(r, 4) if r is not None else dom_rating
        c = _num(item[4])
        stats.rating_count = int(c) if c is not None else dom_rating_count
        u = _num(item[14])
        stats.users = int(u) if u is not None else parse_count(dom_users_text)
        stats.users_text = dom_users_text
        if version is None and len(item) > 18 and isinstance(item[18], str):
            try:
                v = json.loads(item[18]).get("version")
                version = str(v) if v else None
            except ValueError:
                pass
    else:
        stats.source = "dom"
        stats.name = dom_name
        stats.rating = dom_rating
        stats.rating_count = dom_rating_count
        stats.users = parse_count(dom_users_text)
        stats.users_text = dom_users_text
    stats.version = version
    stats.last_updated = updated

    if stats.users is None and stats.rating is None and stats.rating_count is None:
        raise ParseError(
            "no users / rating / rating count found on the page; the Chrome Web Store "
            "layout may have changed (please open an issue with the extension id)"
        )
    if stats.users_text is None and stats.users is not None:
        stats.users_text = str(stats.users)
    return stats
