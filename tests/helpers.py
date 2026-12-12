"""Shared test helpers: make `src` importable and load fixtures."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from cws_stats.parser import ItemStats  # noqa: E402

UBLOCK = "ddkjiahejlhfcafbddmgiahcphecmpfh"
GRAMMARLY = "kbfnbcaeplbcioakkpcpgfkobkghlhen"
TRANSLATE = "aapbdbdomjkkjkaonfhkkikfgjllcleb"
MISSING = "cjpalhdlnbpafiamejdnhcphjbkeiagm"


def fixture(name: str) -> str:
    with open(os.path.join(HERE, "fixtures", name + ".html"), encoding="utf-8") as fh:
        return fh.read()


def stats(ext_id=UBLOCK, users=1000, rating=4.5, count=100, name="Ext", **kw) -> ItemStats:
    return ItemStats(
        extension_id=ext_id,
        name=name,
        users=users,
        users_text=str(users) if users is not None else None,
        rating=rating,
        rating_count=count,
        version=kw.get("version", "1.0"),
        last_updated=kw.get("last_updated", "2026-12-01"),
    )
