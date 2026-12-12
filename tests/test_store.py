import os
import tempfile
import unittest

import helpers
from helpers import GRAMMARLY, UBLOCK, stats

from cws_stats import store


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def day(n: int) -> str:
    return f"2026-12-{n:02d}"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.csv = os.path.join(self.dir.name, "nested", "s.csv")

    def seed(self, ext=UBLOCK, series=(1000, 1010, 1020), **kw):
        for i, u in enumerate(series, start=1):
            store.record(self.csv, [stats(ext, users=u, **kw)], day(i))


class IdempotencyTests(Tmp):
    def test_creates_file_and_dirs_and_header(self):
        res = store.record(self.csv, [stats()], day(1))
        self.assertEqual(res[0].status, "added")
        with open(self.csv, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(lines[0], ",".join(store.FIELDS))
        self.assertEqual(len(lines), 2)

    def test_same_day_twice_does_not_duplicate_or_change_bytes(self):
        store.record(self.csv, [stats(users=1000)], day(1))
        before = read_bytes(self.csv)
        res = store.record(self.csv, [stats(users=5)], day(1))
        self.assertEqual(res[0].status, "exists")
        self.assertEqual(read_bytes(self.csv), before)
        self.assertEqual(len(store.read_rows(self.csv)), 1)

    def test_update_existing_replaces_same_date_row(self):
        store.record(self.csv, [stats(users=1000)], day(1))
        res = store.record(self.csv, [stats(users=1100)], day(1), update_existing=True)
        self.assertEqual(res[0].status, "updated")
        rows = store.read_rows(self.csv)
        self.assertEqual([r["users"] for r in rows], ["1100"])

    def test_multiple_extensions_one_row_each_per_day(self):
        store.record(self.csv, [stats(UBLOCK, name="A"), stats(GRAMMARLY, name="B")], day(1))
        store.record(self.csv, [stats(UBLOCK, name="A"), stats(GRAMMARLY, name="B")], day(2))
        store.record(self.csv, [stats(UBLOCK, name="A"), stats(GRAMMARLY, name="B")], day(2))
        rows = store.read_rows(self.csv)
        self.assertEqual(len(rows), 4)
        self.assertEqual([(r["date"], r["extension_id"]) for r in rows], sorted((r["date"], r["extension_id"]) for r in rows))

    def test_partial_day_then_complete(self):
        store.record(self.csv, [stats(UBLOCK)], day(1))
        res = store.record(self.csv, [stats(UBLOCK), stats(GRAMMARLY)], day(1))
        self.assertEqual([r.status for r in res], ["exists", "added"])
        self.assertEqual(len(store.read_rows(self.csv)), 2)

    def test_none_values_and_special_characters_round_trip(self):
        s = stats(name='He said "hi", <b>&</b>\nnew', users=None, rating=None, count=None)
        store.record(self.csv, [s], day(1))
        r = store.read_rows(self.csv)[0]
        self.assertEqual(r["name"], 'He said "hi", <b>&</b>\nnew')
        self.assertEqual((r["users"], r["rating"], r["rating_count"]), ("", "", ""))

    def test_reads_utf8_bom_and_extra_columns(self):
        os.makedirs(os.path.dirname(self.csv))
        with open(self.csv, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write("date,extension_id,name,users,extra\n2026-12-01," + UBLOCK + ",X,5,zzz\n")
        rows = store.read_rows(self.csv)
        self.assertEqual(rows[0]["users"], "5")
        store.record(self.csv, [stats(users=6)], day(2))
        self.assertEqual(len(store.read_rows(self.csv)), 2)

    def test_atomic_write_reports_change(self):
        p = os.path.join(self.dir.name, "x.txt")
        self.assertTrue(store.atomic_write(p, "a"))
        self.assertFalse(store.atomic_write(p, "a"))
        self.assertTrue(store.atomic_write(p, "b"))
        self.assertEqual([f for f in os.listdir(self.dir.name) if f.endswith(".tmp")], [])


class GlitchTests(Tmp):
    def last(self):
        return store.read_rows(self.csv)[-1]

    def test_normal_growth_and_small_drop_not_flagged(self):
        self.seed(series=(1000, 1200, 900))
        self.assertEqual(self.last()["flags"], "")

    def test_users_drop_over_threshold(self):
        self.seed(series=(1000, 1010))
        res = store.record(self.csv, [stats(users=400)], day(3))
        self.assertEqual(res[0].glitches, ["users_drop"])
        self.assertEqual(self.last()["flags"], "users_drop")
        self.assertEqual(self.last()["users"], "400")  # still recorded, just flagged

    def test_exactly_threshold_is_not_a_glitch(self):
        self.seed(series=(1000,))
        res = store.record(self.csv, [stats(users=500)], day(2))
        self.assertEqual(res[0].flags, [])

    def test_custom_threshold(self):
        self.seed(series=(1000,))
        res = store.record(self.csv, [stats(users=800)], day(2), threshold=10)
        self.assertEqual(res[0].glitches, ["users_drop"])

    def test_users_zero(self):
        self.seed(series=(1000,))
        res = store.record(self.csv, [stats(users=0)], day(2))
        self.assertEqual(res[0].glitches, ["users_zero"])

    def test_rating_count_zero_and_rating_missing(self):
        self.seed(series=(1000,), count=120)
        res = store.record(self.csv, [stats(users=1000, rating=None, count=0)], day(2))
        self.assertIn("rating_count_zero", res[0].glitches)
        # rating_missing needs a positive count to be a distinct anomaly
        res2 = store.record(self.csv, [stats(users=1000, rating=None, count=120)], day(3))
        self.assertEqual(res2[0].glitches, ["rating_missing"])

    def test_rating_count_drop_needs_enough_history(self):
        self.seed(series=(1000,), count=5)
        res = store.record(self.csv, [stats(users=1000, count=2)], day(2))
        self.assertEqual(res[0].flags, [])
        self.seed(ext=GRAMMARLY, series=(1000,), count=100)
        res = store.record(self.csv, [stats(GRAMMARLY, users=1000, count=30)], day(2))
        self.assertEqual(res[0].glitches, ["rating_count_drop"])

    def test_first_ever_row_never_flagged(self):
        res = store.record(self.csv, [stats(users=0, count=0, rating=None)], day(1))
        self.assertEqual(res[0].flags, [])

    def test_baseline_skips_glitch_rows_so_recovery_is_clean(self):
        self.seed(series=(1000, 1000))
        store.record(self.csv, [stats(users=100)], day(3))  # glitch
        res = store.record(self.csv, [stats(users=1005)], day(4))  # recovered
        self.assertEqual(res[0].flags, [])
        res = store.record(self.csv, [stats(users=100)], day(5))
        self.assertEqual(res[0].glitches, ["users_drop"])

    def test_persistent_drop_becomes_level_shift(self):
        self.seed(series=(1000, 1000))
        r3 = store.record(self.csv, [stats(users=300)], day(3))[0]
        r4 = store.record(self.csv, [stats(users=310)], day(4))[0]
        r5 = store.record(self.csv, [stats(users=305)], day(5))[0]
        self.assertEqual(r3.glitches, ["users_drop"])
        self.assertEqual(r4.glitches, ["users_drop"])
        self.assertEqual(r5.flags, [store.LEVEL_SHIFT])
        self.assertEqual(r5.glitches, [])
        r6 = store.record(self.csv, [stats(users=300)], day(6))[0]
        self.assertEqual(r6.flags, [])  # new baseline is ~305

    def test_unstable_persistent_drop_stays_glitch(self):
        self.seed(series=(1000, 1000))
        store.record(self.csv, [stats(users=300)], day(3))
        store.record(self.csv, [stats(users=100)], day(4))
        r5 = store.record(self.csv, [stats(users=450)], day(5))[0]
        self.assertEqual(r5.glitches, ["users_drop"])

    def test_confirm_days_one_disables_level_shift(self):
        self.seed(series=(1000, 1000))
        for d in (3, 4, 5, 6):
            r = store.record(self.csv, [stats(users=300)], day(d), confirm_days=1)[0]
            self.assertEqual(r.glitches, ["users_drop"])

    def test_extensions_do_not_cross_contaminate(self):
        self.seed(UBLOCK, series=(1000,))
        res = store.record(self.csv, [stats(GRAMMARLY, users=10)], day(2))
        self.assertEqual(res[0].flags, [])

    def test_backfill_uses_only_earlier_rows(self):
        self.seed(series=(1000, 1000, 1000))
        res = store.record(self.csv, [stats(users=100)], "2026-11-30")
        self.assertEqual(res[0].flags, [])  # nothing earlier than 11-30


if __name__ == "__main__":
    unittest.main()
