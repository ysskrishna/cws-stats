"""CSV storage (one row per UTC date per extension) and glitch detection."""

from __future__ import annotations

import csv
import io
import os
import tempfile
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

from .parser import ItemStats

FIELDS = [
    "date",
    "extension_id",
    "name",
    "users",
    "users_text",
    "rating",
    "rating_count",
    "version",
    "last_updated",
    "flags",
]

# Flags that mean "this row is probably a Chrome Web Store counter glitch".
GLITCH_FLAGS = frozenset(
    {"users_drop", "users_zero", "rating_count_drop", "rating_count_zero", "rating_missing"}
)
# Informational flag: a "glitch" persisted for N days with a stable value, so it
# is accepted as the new level (a real drop, not a glitch).
LEVEL_SHIFT = "level_shift"

DEFAULT_THRESHOLD = 50.0
DEFAULT_CONFIRM_DAYS = 3
MIN_RATING_COUNT_FOR_DROP_RULE = 10


def split_flags(value: Optional[str]) -> List[str]:
    return [f for f in (value or "").split("|") if f]


def glitch_flags(value: Optional[str]) -> List[str]:
    return [f for f in split_flags(value) if f in GLITCH_FLAGS]


def is_glitch(row: Dict[str, str]) -> bool:
    return bool(glitch_flags(row.get("flags")))


def _int(row: Dict[str, str], key: str) -> Optional[int]:
    v = (row.get(key) or "").strip()
    if not v:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def _float(row: Dict[str, str], key: str) -> Optional[float]:
    v = (row.get(key) or "").strip()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def make_row(stats: ItemStats, date: str, flags: Sequence[str] = ()) -> Dict[str, str]:
    def s(v: object) -> str:
        return "" if v is None else str(v)

    return {
        "date": date,
        "extension_id": stats.extension_id,
        "name": s(stats.name),
        "users": s(stats.users),
        "users_text": s(stats.users_text),
        "rating": s(stats.rating),
        "rating_count": s(stats.rating_count),
        "version": s(stats.version),
        "last_updated": s(stats.last_updated),
        "flags": "|".join(flags),
    }


def _stable(cur: Dict[str, str], prev: Dict[str, str], tol: float = 0.10) -> bool:
    for key in ("users", "rating_count"):
        a, b = _int(cur, key), _int(prev, key)
        if a is None and b is None:
            continue
        if a is None or b is None:
            return False
        if abs(a - b) > tol * max(a, b, 1):
            return False
    return True


def detect_flags(
    cur: Dict[str, str],
    history: Sequence[Dict[str, str]],
    threshold: float = DEFAULT_THRESHOLD,
    confirm_days: int = DEFAULT_CONFIRM_DAYS,
) -> List[str]:
    """Return flags for `cur` judged against earlier rows of the same extension.

    The baseline is the most recent earlier row that is not itself a glitch, so
    one bad day never poisons the next comparison. If the "glitch" persists for
    `confirm_days` consecutive days with a stable value it is reclassified as a
    real level shift.
    """
    baseline = next((r for r in reversed(history) if not is_glitch(r)), None)
    if baseline is None:
        return []
    flags: List[str] = []

    b_users, c_users = _int(baseline, "users"), _int(cur, "users")
    if b_users and b_users > 0 and c_users is not None:
        if c_users == 0:
            flags.append("users_zero")
        elif (b_users - c_users) / b_users * 100.0 > threshold:
            flags.append("users_drop")

    b_cnt, c_cnt = _int(baseline, "rating_count"), _int(cur, "rating_count")
    if b_cnt and b_cnt > 0 and c_cnt is not None:
        if c_cnt == 0:
            flags.append("rating_count_zero")
        elif (
            b_cnt >= MIN_RATING_COUNT_FOR_DROP_RULE
            and (b_cnt - c_cnt) / b_cnt * 100.0 > threshold
        ):
            flags.append("rating_count_drop")

    b_rat, c_rat = _float(baseline, "rating"), _float(cur, "rating")
    if b_rat and b_rat > 0 and (c_rat is None or c_rat == 0) and (c_cnt or 0) > 0:
        flags.append("rating_missing")

    if flags and confirm_days > 1:
        trailing: List[Dict[str, str]] = []
        for r in reversed(history):
            if is_glitch(r):
                trailing.append(r)
            else:
                break
        if len(trailing) >= confirm_days - 1 and all(_stable(cur, r) for r in trailing[: confirm_days - 1]):
            return [LEVEL_SHIFT]
    return flags


# ------------------------------------------------------------------------ file io


def read_rows(path: str) -> List[Dict[str, str]]:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        rows = []
        for r in reader:
            if not r.get("date") or not r.get("extension_id"):
                continue
            rows.append({k: (r.get(k) or "") for k in FIELDS})
        return rows


def render_csv(rows: Iterable[Dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for r in sorted(rows, key=lambda r: (r["date"], r["extension_id"])):
        w.writerow({k: r.get(k, "") for k in FIELDS})
    return buf.getvalue()


def atomic_write(path: str, text: str) -> bool:
    """Write text to path atomically; return True if the content changed."""
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            if fh.read() == text:
                return False
    except FileNotFoundError:
        pass
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".cws-stats-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True


@dataclass
class RecordResult:
    extension_id: str
    status: str  # "added" | "updated" | "exists"
    flags: List[str] = field(default_factory=list)
    row: Dict[str, str] = field(default_factory=dict)

    @property
    def glitches(self) -> List[str]:
        return [f for f in self.flags if f in GLITCH_FLAGS]


def record(
    csv_path: str,
    stats_list: Sequence[ItemStats],
    date: str,
    threshold: float = DEFAULT_THRESHOLD,
    update_existing: bool = False,
    confirm_days: int = DEFAULT_CONFIRM_DAYS,
) -> List[RecordResult]:
    """Idempotently record one row per (date, extension).

    A second run on the same UTC date leaves the file untouched unless
    `update_existing` is set (then the row for that date is replaced).
    """
    rows = read_rows(csv_path)
    results: List[RecordResult] = []
    for stats in stats_list:
        same_ext = [r for r in rows if r["extension_id"] == stats.extension_id]
        existing = next((r for r in same_ext if r["date"] == date), None)
        if existing is not None and not update_existing:
            results.append(
                RecordResult(stats.extension_id, "exists", split_flags(existing["flags"]), existing)
            )
            continue
        history = sorted((r for r in same_ext if r["date"] < date), key=lambda r: r["date"])
        flags = detect_flags(make_row(stats, date), history, threshold, confirm_days)
        row = make_row(stats, date, flags)
        if existing is not None:
            rows.remove(existing)
        rows.append(row)
        results.append(RecordResult(stats.extension_id, "updated" if existing else "added", flags, row))
    atomic_write(csv_path, render_csv(rows))
    return results
