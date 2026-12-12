"""Command line interface: `cws-stats run|fetch|chart|parse`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from . import __version__
from .chart import render_svg
from .fetch import fetch_stats
from .parser import CwsError, ItemStats, parse_item_page, split_ids
from .store import (
    DEFAULT_CONFIRM_DAYS,
    DEFAULT_THRESHOLD,
    GLITCH_FLAGS,
    atomic_write,
    read_rows,
    record,
)

DEFAULT_CSV = "cws-stats/cws-stats.csv"
DEFAULT_SVG = "cws-stats/cws-stats.svg"


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _valid_date(s: str) -> str:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid date {s!r}, expected YYYY-MM-DD")


def _gh_escape(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _write_github_output(values: Dict[str, str]) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        for k, v in values.items():
            v = str(v).replace("\r", " ").replace("\n", " ")  # single-line values only
            fh.write(f"{k}={v}\n")


def _write_step_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("ids", nargs="*", help="extension ids or Chrome Web Store URLs")
    p.add_argument("--ids", dest="ids_opt", default="", help="ids/URLs separated by commas, spaces or newlines")
    p.add_argument("--lang", default="en", help="store language for the page (default: en)")
    p.add_argument("--timeout", type=float, default=30.0, help="HTTP timeout in seconds (default: 30)")
    p.add_argument("--retries", type=int, default=3, help="retries on 429/5xx/network errors (default: 3)")
    p.add_argument("--delay", type=float, default=1.0, help="pause between extensions in seconds (default: 1)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cws-stats",
        description="Snapshot Chrome Web Store users / rating / rating count to a CSV and an SVG trend chart.",
    )
    ap.add_argument("--version", action="version", version=f"cws-stats {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="fetch, append to the CSV (idempotent per UTC date), flag glitches, redraw the SVG")
    _add_common(r)
    r.add_argument("--csv", default=DEFAULT_CSV, help=f"CSV path (default: {DEFAULT_CSV})")
    r.add_argument("--svg", default=DEFAULT_SVG, help=f"SVG path (default: {DEFAULT_SVG}); '' disables the chart")
    r.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="glitch drop threshold in percent (default: 50)")
    r.add_argument("--confirm-days", type=int, default=DEFAULT_CONFIRM_DAYS, help="days a drop must persist to be accepted as real (default: 3)")
    r.add_argument("--days", type=int, default=90, help="days shown in the chart (default: 90)")
    r.add_argument("--theme", choices=("auto", "light", "dark"), default="auto")
    r.add_argument("--title", default=None, help="chart title")
    r.add_argument("--date", type=_valid_date, default=None, help="override the UTC date (YYYY-MM-DD), mainly for testing/backfill")
    r.add_argument("--update-existing", action="store_true", help="replace today's row if it already exists")
    r.add_argument("--fail-on-error", action="store_true", help="exit 1 if any extension could not be fetched")
    r.add_argument("--fail-on-glitch", action="store_true", help="exit 3 if a glitch was flagged (rows are still written)")

    f = sub.add_parser("fetch", help="fetch and print stats as JSON; writes nothing")
    _add_common(f)

    c = sub.add_parser("chart", help="redraw the SVG from an existing CSV")
    c.add_argument("--csv", default=DEFAULT_CSV)
    c.add_argument("--svg", default=DEFAULT_SVG)
    c.add_argument("--days", type=int, default=90)
    c.add_argument("--theme", choices=("auto", "light", "dark"), default="auto")
    c.add_argument("--title", default=None)

    pa = sub.add_parser("parse", help="parse a saved item page (HTML file) and print JSON")
    pa.add_argument("file")
    pa.add_argument("--id", dest="ext_id", default=None, help="expected extension id")
    return ap


def _collect_ids(args: argparse.Namespace) -> List[str]:
    return split_ids(list(args.ids) + [args.ids_opt])


def _fetch_all(ids: Sequence[str], args: argparse.Namespace):
    ok: List[ItemStats] = []
    errors: List[Dict[str, str]] = []
    for n, ext_id in enumerate(ids):
        if n and args.delay > 0:
            time.sleep(args.delay)
        try:
            ok.append(fetch_stats(ext_id, lang=args.lang, timeout=args.timeout, retries=args.retries))
        except CwsError as e:
            errors.append({"extension_id": ext_id, "error": str(e)})
        except Exception as e:  # never crash the whole run on one bad page
            errors.append({"extension_id": ext_id, "error": f"unexpected {type(e).__name__}: {e}"})
    return ok, errors


def cmd_fetch(args: argparse.Namespace) -> int:
    ids = _collect_ids(args)
    if not ids:
        print("error: no extension ids given", file=sys.stderr)
        return 2
    ok, errors = _fetch_all(ids, args)
    print(json.dumps({"stats": [s.to_dict() for s in ok], "errors": errors}, indent=2))
    return 1 if errors and not ok else 0


def cmd_parse(args: argparse.Namespace) -> int:
    with open(args.file, encoding="utf-8", errors="replace") as fh:
        doc = fh.read()
    try:
        print(json.dumps(parse_item_page(doc, args.ext_id).to_dict(), indent=2))
    except CwsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_chart(args: argparse.Namespace) -> int:
    rows = read_rows(args.csv)
    changed = atomic_write(args.svg, render_svg(rows, args.days, args.theme, args.title))
    print(f"{'wrote' if changed else 'unchanged'} {args.svg} ({len(rows)} rows)")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    ids = _collect_ids(args)
    if not ids:
        print("error: no extension ids given (use positional ids or --ids)", file=sys.stderr)
        return 2
    date = args.date or _today()
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"

    before = None
    if os.path.exists(args.csv):
        with open(args.csv, encoding="utf-8", newline="") as fh:
            before = fh.read()

    ok, errors = _fetch_all(ids, args)
    results = record(args.csv, ok, date, args.threshold, args.update_existing, args.confirm_days) if ok else []
    with_csv = os.path.exists(args.csv)
    csv_changed = False
    if with_csv:
        with open(args.csv, encoding="utf-8", newline="") as fh:
            csv_changed = fh.read() != before
    svg_changed = False
    if args.svg and with_csv:
        svg_changed = atomic_write(args.svg, render_svg(read_rows(args.csv), args.days, args.theme, args.title))

    glitches = [f"{r.extension_id}:{f}" for r in results for f in r.glitches]
    names = {s.extension_id: (s.name or s.extension_id) for s in ok}
    print(f"cws-stats {__version__}  date={date}  csv={args.csv}")
    for r in results:
        row = r.row
        flag = f"  FLAGS={'|'.join(r.flags)}" if r.flags else ""
        print(
            f"  {r.status:<7} {names.get(r.extension_id, r.extension_id)[:40]:<40} users={row.get('users_text') or row.get('users') or '-'}"
            f" rating={row.get('rating') or '-'} ({row.get('rating_count') or '-'}){flag}"
        )
    for e in errors:
        print(f"  ERROR   {e['extension_id']}: {e['error']}", file=sys.stderr)
        if in_actions:
            print(f"::warning title=cws-stats fetch failed::{_gh_escape(e['extension_id'] + ': ' + e['error'])}")
    for g in glitches:
        ext_id, flag = g.split(":", 1)
        msg = f"{names.get(ext_id, ext_id)} ({ext_id}): {flag} - possible Chrome Web Store counter glitch, row flagged in the CSV"
        print(f"  GLITCH  {msg}", file=sys.stderr)
        if in_actions:
            print(f"::warning title=cws-stats glitch::{_gh_escape(msg)}")

    added = sum(1 for r in results if r.status in ("added", "updated"))
    _write_github_output(
        {
            "changed": "true" if (csv_changed or svg_changed) else "false",
            "rows-added": str(added),
            "glitches": ",".join(glitches),
            "glitch-count": str(len(glitches)),
            "errors": json.dumps(errors, separators=(",", ":")) if errors else "[]",
            "error-count": str(len(errors)),
            "summary": json.dumps(
                [
                    {
                        "id": r.extension_id,
                        "name": r.row.get("name", ""),
                        "status": r.status,
                        "users": r.row.get("users", ""),
                        "rating": r.row.get("rating", ""),
                        "rating_count": r.row.get("rating_count", ""),
                        "flags": r.flags,
                    }
                    for r in results
                ],
                separators=(",", ":"),
            ),
            "csv-path": args.csv,
            "svg-path": args.svg or "",
        }
    )
    lines = ["### Chrome Web Store stats", "", f"UTC date: `{date}`", "", "| Extension | Users | Rating | Ratings | Status | Flags |", "|---|---:|---:|---:|---|---|"]
    for r in results:
        row = r.row
        lines.append(
            f"| {(row.get('name') or r.extension_id).replace('|', '/')} | {row.get('users_text') or row.get('users') or '-'} | {row.get('rating') or '-'} | {row.get('rating_count') or '-'} | {r.status} | {'<br>'.join(r.flags) or '-'} |"
        )
    for e in errors:
        lines.append(f"| `{e['extension_id']}` | | | | error | {e['error'].replace('|', '/')} |")
    _write_step_summary("\n".join(lines) + "\n\n")

    if errors and args.fail_on_error:
        return 1
    if glitches and args.fail_on_glitch:
        return 3
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return {"run": cmd_run, "fetch": cmd_fetch, "chart": cmd_chart, "parse": cmd_parse}[args.cmd](args)
    except ValueError as e:  # bad ids / args
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
