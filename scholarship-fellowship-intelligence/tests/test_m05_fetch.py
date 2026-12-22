"""M05 tests for sfi_fetch.py. No network: a fake opener stands in for the web."""
import contextlib
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_fetch as S  # noqa: E402

PAGE = b"<html><body><h1>Synthetic Fellowship 2027</h1><p>" + b"Deadline 1 March 2027. " * 50 + b"</p></body></html>"


class Web:
    """A fake web: url -> (status, headers, body) or an exception. Records every request."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url):
        self.calls.append(url)
        r = self.pages.get(url, (404, {}, b""))
        if isinstance(r, Exception):
            raise r
        return r


def html(body=PAGE):
    return (200, {"content-type": "text/html; charset=utf-8"}, body)


ROBOTS_OK = (200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /private/\n")


class Clock:
    def __init__(self):
        self.t, self.slept = 1_000_000.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class FetchBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = tempfile.mkdtemp()  # the per-user state file, kept apart from --out
        self.clock = Clock()

    def go(self, url, web, gap=10.0):
        return S.fetch(url, self.tmp, gap, opener=web, sleep=self.clock.sleep, now=self.clock.now,
                       state_path=os.path.join(self.state, "state.json"))

    def stop(self, url, web):
        with self.assertRaises(S.Stop) as cm:
            self.go(url, web)
        return cm.exception



class Fetch(FetchBase):
    def test_saves_page_and_receipt(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/call": html()})
        rec = self.go("https://a.org/call", web)
        self.assertEqual(rec["status"], 200)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, rec["saved_as"])))
        with open(os.path.join(self.tmp, rec["saved_as"]), "rb") as f:
            self.assertEqual(f.read(), PAGE)
        self.assertIn("sfi_page.py", rec["next_step"])
        self.assertEqual(web.calls, ["https://a.org/robots.txt", "https://a.org/call"])

    def test_http_and_credentials_refused(self):
        self.assertEqual(self.stop("http://a.org/call", Web({})).status, "BAD_URL")
        self.assertEqual(self.stop("https://u:" + "p" + "@a.org/call", Web({})).status, "BAD_URL")

    def test_robots_disallow_is_obeyed(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/private/x": html()})
        s = self.stop("https://a.org/private/x", web)
        self.assertEqual((s.status, s.code), ("ROBOTS_DISALLOWED", 3))
        self.assertNotIn("https://a.org/private/x", web.calls)

    def test_robots_unreadable_fails_closed(self):
        for r in (OSError("down"), (503, {}, b"")):
            web = Web({"https://a.org/robots.txt": r, "https://a.org/call": html()})
            s = self.stop("https://a.org/call", web)
            self.assertEqual(s.status, "ROBOTS_UNREADABLE")
            self.assertNotIn("https://a.org/call", web.calls)

    def test_robots_404_allows_and_403_forbids(self):
        web = Web({"https://a.org/robots.txt": (404, {}, b""), "https://a.org/call": html()})
        self.assertEqual(self.go("https://a.org/call", web)["status"], 200)
        web = Web({"https://b.org/robots.txt": (403, {}, b""), "https://b.org/call": html()})
        self.assertEqual(self.stop("https://b.org/call", web).status, "ROBOTS_DISALLOWED")

    def test_rate_limit_waits_between_requests_to_one_host(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/one": html(), "https://a.org/two": html()})
        self.go("https://a.org/one", web)
        self.go("https://a.org/two", web)
        # robots, /one, then robots and /two: each waits 10 s; robots requests count (ADV-M05-06d)
        self.assertEqual(self.clock.slept, [10.0, 10.0, 10.0])

    def test_crawl_delay_longer_than_minimum_is_used(self):
        robots = (200, {}, b"User-agent: *\nCrawl-delay: 30\n")
        web = Web({"https://a.org/robots.txt": robots, "https://a.org/one": html(), "https://a.org/two": html()})
        self.go("https://a.org/one", web)
        self.go("https://a.org/two", web)
        self.assertAlmostEqual(self.clock.slept[0], 30.0)

    def test_blocks_are_not_retried(self):
        for status, name in ((401, "BLOCKED"), (403, "BLOCKED"), (429, "RATE_LIMITED"), (500, "SITE_ERROR"), (404, "NOT_FOUND"), (410, "NOT_FOUND"), (400, "SITE_ERROR")):
            web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/call": (status, {"retry-after": "60"}, b"")})
            s = self.stop("https://a.org/call", web)
            self.assertEqual((s.status, s.code), (name, 4))
            self.assertEqual(web.calls.count("https://a.org/call"), 1)

    def test_captcha_and_login_pages_stop(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/call": html(b"<html><body>Please complete the CAPTCHA to continue</body></html>")})
        self.assertEqual(self.stop("https://a.org/call", web).status, "BOT_CHECK")
        web = Web({"https://b.org/robots.txt": ROBOTS_OK,
                   "https://b.org/call": html(b"<form><input type='password' name='pw'></form>")})
        self.assertEqual(self.stop("https://b.org/call", web).status, "LOGIN_WALL")

    def test_long_page_with_header_login_box_is_saved(self):
        body = b"<html><form><input type=password></form><p>" + b"word " * 2000 + b"</p></html>"
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/call": html(body)})
        self.assertEqual(self.go("https://a.org/call", web)["status"], 200)

    def test_redirect_to_new_host_checks_its_robots(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/old": (301, {"location": "https://b.org/private/new"}, b""),
                   "https://b.org/robots.txt": ROBOTS_OK, "https://b.org/private/new": html()})
        self.assertEqual(self.stop("https://a.org/old", web).status, "ROBOTS_DISALLOWED")
        self.assertIn("https://b.org/robots.txt", web.calls)

    def test_redirect_to_http_refused(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/old": (302, {"location": "http://a.org/new"}, b"")})
        s = self.stop("https://a.org/old", web)
        self.assertEqual((s.status, s.code), ("INSECURE_REDIRECT", 4))  # M05 live run: a site stop, not bad input
        self.assertNotIn("http://a.org/new", web.calls)

    def test_redirect_loop_stops(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/x": (302, {"location": "/x"}, b"")})
        self.assertEqual(self.stop("https://a.org/x", web).status, "TOO_MANY_REDIRECTS")

    def test_oversize_body_not_saved(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/big": html(b"x" * (S.MAX_BYTES + 1))})
        self.assertEqual(self.stop("https://a.org/big", web).status, "TOO_LARGE")
        self.assertEqual([f for f in os.listdir(self.tmp) if not f.startswith(".")], [])

    def test_user_agent_has_no_personal_details(self):
        self.assertNotRegex(S.USER_AGENT, r"@|\bhttps?://")

    def test_cli_refuses_the_skill_folder(self):
        skill = os.path.join(HERE, "..")
        with contextlib.redirect_stderr(io.StringIO()):
            with mock.patch.object(S, "real_open", Web({})):  # never the real network, even if a check breaks
                self.assertEqual(S.main(["https://a.org/x", "--out", os.path.join(skill, "tmp-pages")]), 2)
        self.assertFalse(os.path.exists(os.path.join(skill, "tmp-pages")))

    def test_cli_rejects_a_tiny_interval(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with mock.patch.object(S, "real_open", Web({})):
                for bad in ("0.1", "1", "9.9", "nan", "inf", "-5", "301"):  # ADV-M05-03
                    self.assertEqual(S.main(["https://a.org/x", "--out", self.tmp, "--min-interval", bad]), 2, bad)



ROB = "https://a.org/robots.txt"


def robots(text):
    return (200, {"content-type": "text/plain"}, text if isinstance(text, bytes) else text.encode())


class AdversarialM05(FetchBase):
    """ADV-M05-01 to -13: one test or more per finding."""

    def verdict(self, rtxt, path):
        web = Web({ROB: robots(rtxt), "https://a.org" + path: html()})
        try:
            self.go("https://a.org" + path, web)
            return "SAVED"
        except S.Stop as s:
            return s.status

    def test_01_longest_rule_and_wildcards(self):
        self.assertEqual(self.verdict("User-agent: *\nAllow: /\nDisallow: /private/\n", "/private/x"), "ROBOTS_DISALLOWED")
        self.assertEqual(self.verdict("User-agent: *\nDisallow: /private/\nAllow: /private/open\n", "/private/open"), "SAVED")
        self.assertEqual(self.verdict("User-agent: *\nDisallow: /*.pdf$\n", "/guide.pdf"), "ROBOTS_DISALLOWED")
        self.assertEqual(self.verdict("User-agent: *\nDisallow: /*.pdf$\n", "/guide.pdf.html"), "SAVED")
        self.assertEqual(self.verdict("User-agent: *\nDisallow: /*?session=\n", "/call?session=1"), "ROBOTS_DISALLOWED")
        self.assertEqual(self.verdict("User-agent: *\nAllow: /a\nDisallow: /a\n", "/a"), "SAVED")  # tie: allow

    def test_01_own_group_wins_over_star(self):
        txt = "User-agent: *\nDisallow: /\n\nUser-agent: SFI-research\nAllow: /\n"
        self.assertEqual(self.verdict(txt, "/call"), "SAVED")
        txt = "User-agent: *\nAllow: /\n\nUser-agent: sfi-research\nDisallow: /\n"
        self.assertEqual(self.verdict(txt, "/call"), "ROBOTS_DISALLOWED")

    def test_04_bom_is_ignored(self):
        self.assertEqual(self.verdict(b"\xef\xbb\xbfUser-agent: *\nDisallow: /\n", "/call"), "ROBOTS_DISALLOWED")

    def test_05_robots_429_is_a_stop(self):
        web = Web({ROB: (429, {"retry-after": "3600"}, b""), "https://a.org/call": html()})
        s = self.stop("https://a.org/call", web)
        self.assertEqual((s.status, s.code), ("RATE_LIMITED", 4))
        self.assertNotIn("https://a.org/call", web.calls)

    def test_06_state_is_per_user_not_per_folder(self):
        web = Web({ROB: ROBOTS_OK, "https://a.org/one": html(), "https://a.org/two": html()})
        self.go("https://a.org/one", web)
        self.tmp = tempfile.mkdtemp()  # a new --out folder
        self.go("https://a.org/two", web)
        self.assertEqual(self.clock.slept, [10.0, 10.0, 10.0])

    def test_06_host_forms_share_one_key(self):
        k = lambda u: S.host_key(S._https(u))  # noqa: E731
        self.assertEqual(k("https://A.org./x"), k("https://a.org/y"))
        self.assertEqual(k("https://b\u00fccher.de/"), k("https://xn--bcher-kva.de/"))
        self.assertNotEqual(k("https://a.org:8443/"), k("https://a.org/"))

    def test_07_decimal_crawl_delay_and_request_rate(self):
        for txt, want in (("Crawl-delay: 30.5", 30.5), ("Request-rate: 1/60", 60.0), ("Request-rate: 1/2m", 120.0)):
            self.clock = Clock()
            self.state = tempfile.mkdtemp()
            web = Web({ROB: robots("User-agent: *\n" + txt + "\n"), "https://a.org/one": html()})
            self.go("https://a.org/one", web)
            self.assertEqual(self.clock.slept, [want], txt)

    def test_08_challenge_and_login_variants_stop(self):
        big = b"<html><head><title>Just a moment...</title><script>" + b"x" * 70000 + \
            b"</script></head><body>Checking your browser</body></html>"
        cases = [((200, {"content-type": "text/html"}, big), "BOT_CHECK"),
                 ((200, {}, b"<html><body>Please complete the CAPTCHA</body></html>"), "BOT_CHECK"),
                 (html(b"<form><input type = 'password'></form>"), "LOGIN_WALL"),
                 ((200, {"content-type": "text/html"}, "<form><input type='password'></form>".encode("utf-16")), "LOGIN_WALL")]
        for resp, want in cases:
            web = Web({ROB: ROBOTS_OK, "https://a.org/call": resp})
            self.assertEqual(self.stop("https://a.org/call", web).status, want)

    def test_09_protocol_errors_are_exit_5(self):
        import http.client
        for err in (http.client.HTTPException("got more than 100 headers"), http.client.IncompleteRead(b"x")):
            web = Web({ROB: ROBOTS_OK, "https://a.org/call": err})
            s = self.stop("https://a.org/call", web)
            self.assertEqual((s.status, s.code), ("NETWORK_ERROR", 5))

    def test_09_state_file_not_an_object(self):
        with open(os.path.join(self.state, "state.json"), "w") as f:
            f.write("[1, 2]")
        web = Web({ROB: ROBOTS_OK, "https://a.org/call": html()})
        self.assertEqual(self.go("https://a.org/call", web)["status"], 200)

    def test_10_robots_from_the_same_port(self):
        web = Web({"https://a.org:8443/robots.txt": robots("User-agent: *\nDisallow: /\n"),
                   "https://a.org:8443/call": html()})
        self.assertEqual(self.stop("https://a.org:8443/call", web).status, "ROBOTS_DISALLOWED")
        self.assertNotIn("https://a.org/robots.txt", web.calls)

    def test_11_robots_redirect_followed_and_long_delay_stops(self):
        web = Web({ROB: (301, {"location": "https://www.a.org/robots.txt"}, b""),
                   "https://www.a.org/robots.txt": robots("User-agent: *\nDisallow: /private/\n"),
                   "https://a.org/call": html()})
        self.assertEqual(self.go("https://a.org/call", web)["status"], 200)
        web = Web({ROB: (301, {"location": "http://a.org/robots.txt"}, b""), "https://a.org/call": html()})
        self.assertEqual(self.stop("https://a.org/call", web).status, "ROBOTS_UNREADABLE")
        web = Web({ROB: robots("User-agent: *\nCrawl-delay: 86400\n"), "https://a.org/call": html()})
        s = self.stop("https://a.org/call", web)
        self.assertEqual((s.status, s.code), ("CRAWL_DELAY_TOO_LONG", 4))
        self.assertNotIn("https://a.org/call", web.calls)

    def test_12_recaptcha_script_on_a_real_page_is_saved(self):
        body = b"<html><head><script src='https://www.google.com/recaptcha/api.js'></script></head><body>" + \
            b"<h1>Fellowship</h1><p>Deadline 1 March.</p><form>contact</form></body></html>"
        web = Web({ROB: ROBOTS_OK, "https://a.org/call": html(body)})
        self.assertEqual(self.go("https://a.org/call", web)["status"], 200)

    def test_13_library_refuses_skill_folder(self):
        web = Web({ROB: ROBOTS_OK, "https://a.org/call": html()})
        out = os.path.join(HERE, "..", "pages-from-lib")
        with self.assertRaises(S.Stop) as cm:
            S.fetch("https://a.org/call", out, opener=web, sleep=self.clock.sleep, now=self.clock.now,
                    state_path=os.path.join(self.state, "s.json"))
        self.assertEqual(cm.exception.status, "BAD_OUT")
        self.assertFalse(os.path.exists(out))
        self.assertEqual(web.calls, [])

    def test_03_library_gap_limits(self):
        for bad in (0, -1, float("nan"), float("inf"), 1, 301):
            with self.assertRaises(S.Stop):
                self.go("https://a.org/call", Web({}), gap=bad)


if __name__ == "__main__":
    unittest.main()
