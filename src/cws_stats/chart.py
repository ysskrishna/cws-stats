"""Standalone SVG trend dashboard (no plotting dependencies)."""

from __future__ import annotations

from datetime import date as _date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from .store import glitch_flags

WIDTH = 760
PAD = 20
COL_W = 226
SPARK_W = 214
SPARK_H = 38
BLOCK_H = 118
HEADER_H = 36

_CSS = {
    "light": ".bg{fill:#fff}.fg{fill:#1f2328}.mu{fill:#656d76}.ln{stroke:#0969da;fill:none}.dot{fill:#0969da}.gl{fill:none;stroke:#cf222e}.sep{stroke:#d0d7de}.up{fill:#1a7f37}.dn{fill:#cf222e}",
    "dark": ".bg{fill:#0d1117}.fg{fill:#e6edf3}.mu{fill:#8d96a0}.ln{stroke:#58a6ff;fill:none}.dot{fill:#58a6ff}.gl{fill:none;stroke:#f85149}.sep{stroke:#30363d}.up{fill:#3fb950}.dn{fill:#f85149}",
}


def human(n: Optional[float]) -> str:
    """Compact number: 1234 -> 1.2K, 23000000 -> 23M, 3952 -> 3,952 (<10K exact)."""
    if n is None:
        return "–"
    a = abs(n)
    if a >= 1_000_000_000:
        return f"{n / 1e9:.3g}B"
    if a >= 1_000_000:
        return f"{n / 1e6:.3g}M"
    if a >= 10_000:
        return f"{n / 1e3:.3g}K"
    return f"{int(round(n)):,}"


def _f(v: str) -> Optional[float]:
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


# Which glitch flags belong on which sparkline.
_FLAGS_FOR = {
    "users": {"users_drop", "users_zero"},
    "rating": {"rating_missing"},
    "rating_count": {"rating_count_drop", "rating_count_zero"},
}


def _series(rows: Sequence[Dict[str, str]], key: str) -> List[Tuple[_date, Optional[float], bool]]:
    out = []
    for r in rows:
        try:
            d = _date.fromisoformat(r["date"])
        except ValueError:
            continue
        out.append((d, _f(r.get(key, "")), bool(set(glitch_flags(r.get("flags"))) & _FLAGS_FOR[key])))
    return out


def _delta(first: Optional[float], last: Optional[float], absolute: bool) -> Tuple[str, str]:
    if first is None or last is None:
        return "", "mu"
    diff = last - first
    if abs(diff) < 1e-9:
        return "no change", "mu"
    cls = "up" if diff > 0 else "dn"
    if absolute:
        return f"{diff:+.2f}", cls
    if first == 0:
        return f"{diff:+,.0f}", cls
    return f"{diff / first * 100:+.1f}%", cls


def _spark(series, x0: float, y0: float, w: int, h: int, min_span: float = 0.0) -> str:
    """Polyline over non-glitch points + hollow red markers on glitch points."""
    pts = [(d, v, g) for d, v, g in series if v is not None]
    if not pts:
        return f'<text class="mu" x="{x0}" y="{y0 + h / 2 + 4}" font-size="11">no data</text>'
    good = [p for p in pts if not p[2]] or pts
    lo = min(v for _, v, _ in good)
    hi = max(v for _, v, _ in good)
    d0 = min(d for d, _, _ in pts)
    d1 = max(d for d, _, _ in pts)
    span_d = max((d1 - d0).days, 1)
    pad = 4.0
    if hi - lo < min_span:  # do not blow tiny noise up to full height
        mid = (hi + lo) / 2
        lo, hi = mid - min_span / 2, mid + min_span / 2
    span_v = hi - lo

    def xy(d: _date, v: float) -> Tuple[float, float]:
        x = x0 + (w / 2 if d1 == d0 else (d - d0).days / span_d * w)
        y = y0 + h / 2 if span_v == 0 else y0 + pad + (hi - v) / span_v * (h - 2 * pad)
        return round(x, 1), round(y, 1)

    parts = []
    gp = [xy(d, v) for d, v, g in pts if not g]
    if len(gp) >= 2:
        parts.append(
            '<polyline class="ln" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" points="'
            + " ".join(f"{x},{y}" for x, y in gp)
            + '"/>'
        )
    if gp:
        x, y = gp[-1]
        parts.append(f'<circle class="dot" cx="{x}" cy="{y}" r="2.6"/>')
    for d, v, g in pts:
        if g:
            x, y = xy(d, v)
            y = min(max(y, y0 + pad), y0 + h - pad)
            parts.append(f'<circle class="gl" cx="{x}" cy="{y}" r="3.4" stroke-width="1.6"/>')
    return "".join(parts)


def render_svg(
    rows: Sequence[Dict[str, str]],
    days: int = 90,
    theme: str = "auto",
    title: Optional[str] = None,
    extension_ids: Optional[Sequence[str]] = None,
) -> str:
    """Render all extensions found in rows (or only extension_ids) as one SVG."""
    by_ext: Dict[str, List[Dict[str, str]]] = {}
    for r in rows:
        by_ext.setdefault(r["extension_id"], []).append(r)
    ids = [i for i in (extension_ids or sorted(by_ext)) if i in by_ext]
    blocks = []
    for ext_id in ids:
        rs = sorted(by_ext[ext_id], key=lambda r: r["date"])
        try:
            last_d = _date.fromisoformat(rs[-1]["date"])
            cutoff = (last_d - timedelta(days=max(days, 1) - 1)).isoformat()
            rs = [r for r in rs if r["date"] >= cutoff]
        except ValueError:
            pass
        blocks.append((ext_id, rs))

    height = HEADER_H + max(len(blocks), 1) * BLOCK_H + PAD
    head = escape(title or "Chrome Web Store stats")
    if theme == "auto":
        css = _CSS["light"] + "@media (prefers-color-scheme: dark){" + _CSS["dark"] + "}"
    else:
        css = _CSS["dark" if theme == "dark" else "light"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
        f'role="img" aria-label="{head}" font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif">',
        f"<title>{head}</title>",
        f"<style>{css}</style>",
        f'<rect class="bg" width="{WIDTH}" height="{height}" rx="8"/>',
        f'<text class="fg" x="{PAD}" y="{PAD + 10}" font-size="15" font-weight="600">{head}</text>',
    ]
    if not blocks:
        out.append(f'<text class="mu" x="{PAD}" y="{HEADER_H + 40}" font-size="13">No data yet.</text>')
    for i, (ext_id, rs) in enumerate(blocks):
        top = HEADER_H + i * BLOCK_H
        if i:
            out.append(f'<line class="sep" x1="{PAD}" x2="{WIDTH - PAD}" y1="{top - 6}" y2="{top - 6}"/>')
        last = rs[-1]
        name = escape((last.get("name") or ext_id)[:60])
        asof = escape(last["date"])
        n_glitch = sum(1 for r in rs if glitch_flags(r.get("flags")))
        sub = f"{asof} · {len(rs)} day{'s' if len(rs) != 1 else ''}" + (f" · {n_glitch} glitch{'es' if n_glitch != 1 else ''} flagged" if n_glitch else "")
        out.append(f'<text class="fg" x="{PAD}" y="{top + 12}" font-size="13" font-weight="600">{name}</text>')
        out.append(f'<text class="mu" x="{PAD}" y="{top + 27}" font-size="11">{escape(sub)}</text>')
        for c, (label, key, absolute) in enumerate(
            (("Users", "users", False), ("Rating", "rating", True), ("Ratings", "rating_count", False))
        ):
            x = PAD + c * COL_W
            s = _series(rs, key)
            clean = [v for _, v, g in s if v is not None and not g]
            cur = clean[-1] if clean else None
            first = clean[0] if clean else None
            value = f"{cur:.2f}" if (key == "rating" and cur is not None) else human(cur)
            dtxt, dcls = _delta(first, cur, absolute)
            out.append(f'<text class="mu" x="{x}" y="{top + 46}" font-size="10" letter-spacing=".5">{label.upper()}</text>')
            out.append(f'<text class="fg" x="{x}" y="{top + 66}" font-size="20" font-weight="600">{value}</text>')
            if dtxt:
                out.append(f'<text class="{dcls}" x="{x + SPARK_W}" y="{top + 66}" font-size="11" text-anchor="end">{escape(dtxt)}</text>')
            out.append(_spark(s, x, top + 72, SPARK_W, SPARK_H, 0.5 if key == "rating" else 0.0))
    out.append("</svg>")
    return "\n".join(out) + "\n"
