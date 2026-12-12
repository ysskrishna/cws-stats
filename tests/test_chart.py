import unittest
import xml.etree.ElementTree as ET

import helpers
from helpers import GRAMMARLY, UBLOCK

from cws_stats.chart import human, render_svg
from cws_stats.store import FIELDS


def row(date, ext=UBLOCK, users=1000, rating="4.5", count="100", name="Ext", flags=""):
    r = {k: "" for k in FIELDS}
    r.update(date=date, extension_id=ext, name=name, users=str(users), rating=rating, rating_count=count, flags=flags)
    return r


def parse(svg):
    return ET.fromstring(svg)  # raises if not well-formed XML


class ChartTests(unittest.TestCase):
    def test_human(self):
        self.assertEqual(human(None), "–")
        self.assertEqual(human(950), "950")
        self.assertEqual(human(3952), "3,952")
        self.assertEqual(human(23000000), "23M")
        self.assertEqual(human(43196), "43.2K")
        self.assertEqual(human(1500000), "1.5M")

    def test_empty_is_valid_svg(self):
        root = parse(render_svg([]))
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("No data yet", render_svg([]))

    def test_basic_chart_is_valid_and_has_polylines(self):
        rows = [row(f"2026-12-{d:02d}", users=1000 + d * 10) for d in range(1, 11)]
        svg = render_svg(rows)
        parse(svg)
        self.assertEqual(svg.count("<polyline"), 3)  # users, rating, count (flat series still draw a line)
        self.assertIn("Ext", svg)

    def test_varying_series_get_lines(self):
        rows = [row(f"2026-12-{d:02d}", users=1000 + d * 10, rating=str(4 + d / 20), count=str(100 + d)) for d in range(1, 8)]
        self.assertEqual(render_svg(rows).count("<polyline"), 3)

    def test_glitch_marked_and_excluded_from_line(self):
        rows = [row("2026-12-01", users=1000), row("2026-12-02", users=1100), row("2026-12-03", users=10, flags="users_drop"), row("2026-12-04", users=1200)]
        svg = render_svg(rows)
        parse(svg)
        self.assertIn('class="gl"', svg)
        self.assertIn("1 glitch flagged", svg)
        self.assertIn("1,200", svg)  # latest good value shown

    def test_single_point_and_flat_series(self):
        parse(render_svg([row("2026-12-01")]))
        parse(render_svg([row("2026-12-01"), row("2026-12-02")]))

    def test_escapes_names_and_title(self):
        svg = render_svg([row("2026-12-01", name='A <b>&"x"</b>')], title="T & <i>")
        parse(svg)
        self.assertNotIn("<b>", svg)
        self.assertIn("T &amp; &lt;i&gt;", svg)

    def test_multiple_extensions_and_filter(self):
        rows = [row("2026-12-01", UBLOCK, name="Alpha"), row("2026-12-01", GRAMMARLY, name="Beta")]
        both = render_svg(rows)
        self.assertIn("Alpha", both)
        self.assertIn("Beta", both)
        only = render_svg(rows, extension_ids=[GRAMMARLY])
        self.assertNotIn("Alpha", only)

    def test_days_window(self):
        rows = [row(f"2026-11-{d:02d}") for d in range(1, 31)] + [row(f"2026-12-{d:02d}") for d in range(1, 11)]
        self.assertIn("7 days", render_svg(rows, days=7))

    def test_themes(self):
        rows = [row("2026-12-01")]
        self.assertIn("prefers-color-scheme", render_svg(rows, theme="auto"))
        self.assertNotIn("prefers-color-scheme", render_svg(rows, theme="light"))
        self.assertIn("#0d1117", render_svg(rows, theme="dark"))

    def test_deterministic(self):
        rows = [row(f"2026-12-{d:02d}", users=1000 + d) for d in range(1, 6)]
        self.assertEqual(render_svg(rows), render_svg(list(rows)))

    def test_bad_values_do_not_crash(self):
        r = row("2026-12-01")
        r["users"] = "n/a"
        bad = row("not-a-date")
        parse(render_svg([r, bad]))


if __name__ == "__main__":
    unittest.main()
