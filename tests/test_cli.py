import contextlib
import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

import helpers
from helpers import GRAMMARLY, MISSING, UBLOCK, fixture, stats

from cws_stats import cli
from cws_stats.parser import NotFoundError, parse_item_page


def slurp(path, mode="r"):
    with open(path, mode) as fh:
        return fh.read()


def fake_fetch(table):
    def _f(ext_id, **kw):
        v = table[ext_id]
        if isinstance(v, Exception):
            raise v
        return v

    return _f


def run(argv, table, env=None):
    out, err = io.StringIO(), io.StringIO()
    env = dict(env or {})
    with mock.patch.object(cli, "fetch_stats", fake_fetch(table)), mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.csv = os.path.join(self.tmp.name, "d", "s.csv")
        self.svg = os.path.join(self.tmp.name, "d", "s.svg")
        self.base = ["run", "--csv", self.csv, "--svg", self.svg, "--delay", "0"]
        self.table = {
            UBLOCK: parse_item_page(fixture("ublock-origin-lite"), UBLOCK),
            GRAMMARLY: parse_item_page(fixture("grammarly"), GRAMMARLY),
        }

    def rows(self):
        from cws_stats.store import read_rows

        return read_rows(self.csv)

    def test_run_two_extensions_writes_csv_and_valid_svg(self):
        code, out, _ = run(self.base + [UBLOCK, GRAMMARLY, "--date", "2026-12-12"], self.table)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 2)
        ET.parse(self.svg)
        self.assertIn("uBlock Origin Lite", out)

    def test_second_run_same_day_is_a_noop(self):
        run(self.base + [UBLOCK, GRAMMARLY, "--date", "2026-12-12"], self.table)
        b1, s1 = slurp(self.csv, "rb"), slurp(self.svg, "rb")
        gh = os.path.join(self.tmp.name, "out.txt")
        code, out, _ = run(self.base + ["--ids", f"{UBLOCK},{GRAMMARLY}", "--date", "2026-12-12"], self.table, {"GITHUB_OUTPUT": gh})
        self.assertEqual(code, 0)
        self.assertEqual((b1, s1), (slurp(self.csv, "rb"), slurp(self.svg, "rb")))
        o = dict(l.split("=", 1) for l in slurp(gh).splitlines())
        self.assertEqual((o["changed"], o["rows-added"]), ("false", "0"))

    def test_github_outputs_and_annotations_on_glitch(self):
        run(self.base + [UBLOCK, "--date", "2026-12-11"], self.table)
        glitched = stats(UBLOCK, users=1000, rating=4.4, count=3952, name="uBlock Origin Lite")
        gh = os.path.join(self.tmp.name, "out.txt")
        summ = os.path.join(self.tmp.name, "sum.md")
        code, out, err = run(
            self.base + [UBLOCK, "--date", "2026-12-12"],
            {UBLOCK: glitched},
            {"GITHUB_OUTPUT": gh, "GITHUB_STEP_SUMMARY": summ, "GITHUB_ACTIONS": "true"},
        )
        self.assertEqual(code, 0)  # a glitch never crashes the run
        o = dict(l.split("=", 1) for l in slurp(gh).splitlines())
        self.assertEqual(o["changed"], "true")
        self.assertEqual(o["glitch-count"], "1")
        self.assertEqual(o["glitches"], f"{UBLOCK}:users_drop")
        self.assertEqual(o["csv-path"], self.csv)
        self.assertEqual(json.loads(o["summary"])[0]["flags"], ["users_drop"])
        self.assertIn("::warning title=cws-stats glitch::", out)
        self.assertIn("users_drop", slurp(summ))
        self.assertEqual(self.rows()[-1]["flags"], "users_drop")
        self.assertIn('class="gl"', slurp(self.svg))

    def test_fail_on_glitch_exit_code_but_rows_still_written(self):
        run(self.base + [UBLOCK, "--date", "2026-12-11"], self.table)
        code, _, _ = run(self.base + [UBLOCK, "--date", "2026-12-12", "--fail-on-glitch"], {UBLOCK: stats(UBLOCK, users=10, count=3952, name="x")})
        self.assertEqual(code, 3)
        self.assertEqual(len(self.rows()), 2)

    def test_one_failing_extension_does_not_stop_others(self):
        table = dict(self.table)
        table[MISSING] = NotFoundError("gone")
        code, out, err = run(self.base + [UBLOCK, MISSING, GRAMMARLY, "--date", "2026-12-12"], table)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 2)
        self.assertIn(MISSING, err)

    def test_unexpected_exception_is_contained(self):
        table = dict(self.table)
        table[GRAMMARLY] = RuntimeError("boom")
        code, _, err = run(self.base + [UBLOCK, GRAMMARLY, "--date", "2026-12-12"], table)
        self.assertEqual(code, 0)
        self.assertIn("unexpected RuntimeError", err)
        self.assertEqual(len(self.rows()), 1)

    def test_fail_on_error(self):
        table = {UBLOCK: NotFoundError("gone")}
        code, _, _ = run(self.base + [UBLOCK, "--fail-on-error"], table)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.csv))  # nothing recorded, nothing created

    def test_all_failed_without_flag_still_exit_zero_with_annotation(self):
        code, out, _ = run(self.base + [UBLOCK], {UBLOCK: NotFoundError("gone")}, {"GITHUB_ACTIONS": "true"})
        self.assertEqual(code, 0)
        self.assertIn("::warning title=cws-stats fetch failed::", out)

    def test_no_ids_and_bad_ids(self):
        self.assertEqual(run(self.base, self.table)[0], 2)
        self.assertEqual(run(self.base + ["not-an-id"], self.table)[0], 2)

    def test_svg_disabled(self):
        code, _, _ = run(["run", "--csv", self.csv, "--svg", "", "--delay", "0", UBLOCK], self.table)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.svg))

    def test_accepts_urls_and_dedupes(self):
        url = f"https://chromewebstore.google.com/detail/ublock-origin-lite/{UBLOCK}"
        run(self.base + [url, UBLOCK, "--date", "2026-12-12"], self.table)
        self.assertEqual(len(self.rows()), 1)

    def test_chart_subcommand(self):
        run(self.base + [UBLOCK, "--date", "2026-12-12"], self.table)
        os.unlink(self.svg)
        code, out, _ = run(["chart", "--csv", self.csv, "--svg", self.svg, "--theme", "dark"], self.table)
        self.assertEqual(code, 0)
        self.assertIn("#0d1117", slurp(self.svg))

    def test_parse_subcommand(self):
        path = os.path.join(helpers.HERE, "fixtures", "grammarly.html")
        code, out, _ = run(["parse", path, "--id", GRAMMARLY], {})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["users"], 40000000)
        code, _, err = run(["parse", os.path.join(helpers.HERE, "fixtures", "removed-empty-page.html")], {})
        self.assertEqual(code, 1)

    def test_fetch_subcommand_prints_json(self):
        code, out, _ = run(["fetch", UBLOCK, MISSING, "--delay", "0"], {UBLOCK: self.table[UBLOCK], MISSING: NotFoundError("gone")})
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["stats"][0]["users"], 23000000)
        self.assertEqual(data["errors"][0]["extension_id"], MISSING)

    def test_update_existing(self):
        run(self.base + [UBLOCK, "--date", "2026-12-12"], self.table)
        code, out, _ = run(self.base + [UBLOCK, "--date", "2026-12-12", "--update-existing"], {UBLOCK: stats(UBLOCK, users=23000001, count=3952, name="uBlock Origin Lite")})
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.rows()[0]["users"], "23000001")

    def test_bad_date_argument(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cli.main(self.base + [UBLOCK, "--date", "12/12/2026"])


if __name__ == "__main__":
    unittest.main()
