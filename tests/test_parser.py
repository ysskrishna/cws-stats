import re
import unittest

import helpers
from helpers import GRAMMARLY, TRANSLATE, UBLOCK, fixture

from cws_stats.parser import (
    NotFoundError,
    ParseError,
    extract_extension_id,
    parse_count,
    parse_date,
    parse_item_page,
    split_ids,
)


def drop_ds0(doc: str) -> str:
    return re.sub(r"<script>AF_initDataCallback.*?<\/script>", "", doc, flags=re.S)


class ParseCountTests(unittest.TestCase):
    def test_cases(self):
        cases = {
            "10,000+": 10000,
            "1,000,000+": 1000000,
            "100,000+ users": 100000,
            "<100": 99,
            "< 100": 99,
            "Fewer than 100": 99,
            "23M": 23000000,
            "23M users": 23000000,
            "40M+": 40000000,
            "1.2K": 1200,
            "43.2K ratings": 43200,
            "4K ratings": 4000,
            "55 ratings": 55,
            "1,234": 1234,
            "1 user": 1,
            "No ratings": 0,
            "0": 0,
            "\xa012,345\xa0": 12345,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_count(text), want)

    def test_garbage_and_none(self):
        for text in (None, "", "lots", "abc users", "1.2.3K"):
            with self.subTest(text=text):
                self.assertIsNone(parse_count(text))


class IdTests(unittest.TestCase):
    def test_bare_and_urls(self):
        urls = [
            UBLOCK,
            f"https://chromewebstore.google.com/detail/ublock-origin-lite/{UBLOCK}",
            f"https://chromewebstore.google.com/detail/{UBLOCK}?hl=en",
            f"https://chrome.google.com/webstore/detail/ublock/{UBLOCK}",
            f"chromewebstore.google.com/detail/x/{UBLOCK}/reviews",
        ]
        for u in urls:
            with self.subTest(u=u):
                self.assertEqual(extract_extension_id(u), UBLOCK)

    def test_invalid(self):
        for bad in ("", "abc", "x" * 32, "https://example.com/detail/foo", UBLOCK[:-1]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    extract_extension_id(bad)

    def test_split_dedupes_and_mixes_separators(self):
        got = split_ids(f"{UBLOCK}, {GRAMMARLY}\n{UBLOCK}\n\n  {TRANSLATE}")
        self.assertEqual(got, [UBLOCK, GRAMMARLY, TRANSLATE])
        self.assertEqual(split_ids([UBLOCK, f"{GRAMMARLY},{UBLOCK}"]), [UBLOCK, GRAMMARLY])
        self.assertEqual(split_ids(None), [])
        self.assertEqual(split_ids(""), [])
        with self.assertRaises(ValueError):
            split_ids("nope")


class DateTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(parse_date("December 10, 2026"), "2026-12-10")
        self.assertEqual(parse_date("Dec 3, 2026"), "2026-12-03")
        self.assertIsNone(parse_date("someday"))
        self.assertIsNone(parse_date(None))


class FixtureParseTests(unittest.TestCase):
    """Fixtures are trimmed copies of real store pages saved on 2026-12-12."""

    def test_ublock_lite(self):
        s = parse_item_page(fixture("ublock-origin-lite"), UBLOCK)
        self.assertEqual(s.name, "uBlock Origin Lite")
        self.assertEqual(s.users, 23000000)
        self.assertEqual(s.users_text, "23M")
        self.assertAlmostEqual(s.rating, 4.4924, places=4)
        self.assertEqual(s.rating_count, 3952)
        self.assertEqual(s.version, "2026.1210.1510")
        self.assertEqual(s.last_updated, "2026-12-10")
        self.assertEqual(s.source, "ds0")

    def test_grammarly_and_translate(self):
        g = parse_item_page(fixture("grammarly"), GRAMMARLY)
        self.assertEqual((g.users, g.rating_count, g.version, g.last_updated), (40000000, 43196, "14.1355.0", "2026-12-09"))
        t = parse_item_page(fixture("google-translate"), TRANSLATE)
        self.assertEqual((t.users, t.rating_count, t.version, t.last_updated), (39000000, 44882, "2.0.18", "2026-10-16"))

    def test_extension_id_inferred_when_not_given(self):
        self.assertEqual(parse_item_page(fixture("grammarly")).extension_id, GRAMMARLY)

    def test_dom_fallback_matches_ds0(self):
        for name, ext in (("ublock-origin-lite", UBLOCK), ("grammarly", GRAMMARLY), ("google-translate", TRANSLATE)):
            with self.subTest(name=name):
                full = parse_item_page(fixture(name), ext)
                dom = parse_item_page(drop_ds0(fixture(name)), ext)
                self.assertEqual(dom.source, "dom")
                self.assertEqual(dom.name, full.name)
                self.assertEqual(dom.users, full.users)
                self.assertEqual(dom.version, full.version)
                self.assertEqual(dom.last_updated, full.last_updated)
                self.assertAlmostEqual(dom.rating, round(full.rating, 1), places=1)
                # DOM only has the store's abbreviated count ("4K ratings"): within 5 %
                self.assertLess(abs(dom.rating_count - full.rating_count) / full.rating_count, 0.15)

    def test_corrupt_ds0_falls_back_to_dom(self):
        doc = fixture("ublock-origin-lite").replace("data:[[", "data:[[[[{broken", 1)
        s = parse_item_page(doc, UBLOCK)
        self.assertEqual(s.source, "dom")
        self.assertEqual(s.users, 23000000)

    def test_ds0_for_other_extension_is_ignored(self):
        s = parse_item_page(fixture("ublock-origin-lite"), GRAMMARLY)
        self.assertEqual(s.source, "dom")  # payload id mismatch -> not trusted
        self.assertEqual(s.extension_id, GRAMMARLY)

    def test_users_buckets_in_dom(self):
        base = drop_ds0(fixture("ublock-origin-lite"))
        for shown, want in (("10,000+", 10000), ("1,000,000+", 1000000), ("&lt;100", 99), ("2,345", 2345), ("1.2K", 1200)):
            with self.subTest(shown=shown):
                doc = base.replace(">23M<", f">{shown}<")
                s = parse_item_page(doc, UBLOCK)
                self.assertEqual(s.users, want)
                self.assertEqual(s.users_text, shown.replace("&lt;", "<"))

    def test_no_ratings_yet(self):
        doc = drop_ds0(fixture("ublock-origin-lite")).replace(">4K ratings<", ">No ratings<")
        self.assertEqual(parse_item_page(doc, UBLOCK).rating_count, 0)

    def test_removed_extension_page(self):
        with self.assertRaises(NotFoundError):
            parse_item_page(fixture("removed-empty-page"), "cjpalhdlnbpafiamejdnhcphjbkeiagm")

    def test_unrecognised_layout(self):
        with self.assertRaises(ParseError):
            parse_item_page("<html><title>X - Chrome Web Store</title><h1>X</h1><p>hi</p></html>", UBLOCK)

    def test_bad_id_argument(self):
        with self.assertRaises(ValueError):
            parse_item_page("<html></html>", "short")


if __name__ == "__main__":
    unittest.main()
