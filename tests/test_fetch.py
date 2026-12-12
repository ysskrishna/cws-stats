import http.client
import io
import urllib.error
import unittest

import helpers
from helpers import UBLOCK, fixture

from cws_stats.fetch import FetchError, fetch_html, fetch_stats
from cws_stats.parser import NotFoundError


class FakeResp:
    def __init__(self, body: str, url: str = "https://x/"):
        self._b, self._u = body.encode("utf-8"), url

    def read(self):
        return self._b

    def geturl(self):
        return self._u

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, headers=None):
    import email.message

    m = email.message.Message()
    for k, v in (headers or {}).items():
        m[k] = v
    return urllib.error.HTTPError("https://x/", code, "err", m, io.BytesIO(b""))


class Script:
    def __init__(self, *steps):
        self.steps, self.calls, self.sleeps = list(steps), 0, []

    def __call__(self, req, timeout=None):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def sleep(self, s):
        self.sleeps.append(s)


class FetchTests(unittest.TestCase):
    def test_success_sends_ua_and_hl(self):
        seen = {}

        def opener(req, timeout=None):
            seen["url"], seen["ua"] = req.full_url, req.get_header("User-agent")
            return FakeResp("ok", req.full_url)

        body, final = fetch_html(UBLOCK, lang="en", urlopen=opener)
        self.assertEqual(body, "ok")
        self.assertIn(UBLOCK, seen["url"])
        self.assertIn("hl=en", seen["url"])
        self.assertIn("cws-stats", seen["ua"])

    def test_retries_429_then_succeeds_with_backoff(self):
        s = Script(http_error(429, {"Retry-After": "7"}), http_error(503), FakeResp("fine"))
        body, _ = fetch_html(UBLOCK, urlopen=s, sleep=s.sleep, backoff=1.0)
        self.assertEqual(body, "fine")
        self.assertEqual(s.calls, 3)
        self.assertEqual(s.sleeps, [7, 2.0])

    def test_404_is_not_found_without_retry(self):
        s = Script(http_error(404))
        with self.assertRaises(NotFoundError):
            fetch_html(UBLOCK, urlopen=s, sleep=s.sleep)
        self.assertEqual(s.calls, 1)

    def test_403_fails_fast(self):
        s = Script(http_error(403))
        with self.assertRaises(FetchError):
            fetch_html(UBLOCK, urlopen=s, sleep=s.sleep)
        self.assertEqual(s.calls, 1)

    def test_network_errors_exhaust_retries(self):
        s = Script(*[urllib.error.URLError("dns")] * 3)
        with self.assertRaises(FetchError) as cm:
            fetch_html(UBLOCK, urlopen=s, sleep=s.sleep, retries=2)
        self.assertIn("3 attempts", str(cm.exception))
        self.assertEqual(s.calls, 3)

    def test_timeout_and_truncated_body_are_retried(self):
        s = Script(TimeoutError("slow"), http.client.IncompleteRead(b"<html"), FakeResp("ok"))
        self.assertEqual(fetch_html(UBLOCK, urlopen=s, sleep=s.sleep)[0], "ok")
        self.assertEqual(s.calls, 3)

    def test_bad_id(self):
        with self.assertRaises(ValueError):
            fetch_html("nope")

    def test_fetch_stats_parses_fixture(self):
        s = Script(FakeResp(fixture("ublock-origin-lite"), "https://chromewebstore.google.com/detail/ublock-origin-lite/" + UBLOCK))
        st = fetch_stats(UBLOCK, urlopen=s, sleep=s.sleep)
        self.assertEqual((st.users, st.rating_count), (23000000, 3952))

    def test_fetch_stats_detects_empty_title_redirect(self):
        s = Script(FakeResp(fixture("ublock-origin-lite"), "https://chromewebstore.google.com/detail/empty-title/" + UBLOCK))
        with self.assertRaises(NotFoundError):
            fetch_stats(UBLOCK, urlopen=s, sleep=s.sleep)


if __name__ == "__main__":
    unittest.main()
