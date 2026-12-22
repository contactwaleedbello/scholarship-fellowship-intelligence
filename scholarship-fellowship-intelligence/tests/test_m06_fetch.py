"""M06 tests: fetcher fixes from the re-review of M05 (RR6-05 to RR6-14, RR6-23). Fake web: no network."""
import gzip
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)
import sfi_fetch as S  # noqa: E402
from test_m05_fetch import FetchBase, Web, html, ROBOTS_OK  # noqa: E402

FOOTER = "<footer><p>" + " ".join(f"Footer link {i} about privacy and cookies." for i in range(80)) + "</p></footer>"


def robots(text):
    return (200, {"content-type": "text/plain"}, text.encode("utf-8"))


class RobotsRR6(FetchBase):
    def test_dot_segments_and_double_slashes_refused(self):  # RR6-05
        web = Web({"https://a.org/robots.txt": robots("User-agent: *\nDisallow: /private/\n")})
        for u in ("https://a.org/public/../private/x", "https://a.org/./private/x", "https://a.org//private/x",
                  "https://a.org/public/%2e%2e/private/x"):
            s = self.stop(u, web)
            self.assertEqual((s.status, s.code), ("BAD_URL", 2), u)
        self.assertEqual(web.calls, [])

    def test_matcher_normalises_too(self):
        rp = S.parse_robots("User-agent: *\nDisallow: /private/\n")
        self.assertFalse(rp.allowed("https://a.org/public/../private/x"))
        self.assertFalse(rp.allowed("https://a.org//private/x"))
        self.assertTrue(rp.allowed("https://a.org/public/x"))

    def test_redirect_to_dot_segments_is_a_site_stop(self):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/go": (302, {"location": "https://a.org//private/x"}, b"")})
        s = self.stop("https://a.org/go", web)
        self.assertEqual((s.status, s.code), ("INSECURE_REDIRECT", 4))

    def test_versioned_user_agent_group_applies(self):  # RR6-06
        for line in ("SFI-research/0.5", "sfi-research/0.6 (x)", "SFI-research"):
            rp = S.parse_robots(f"User-agent: *\nAllow: /\n\nUser-agent: {line}\nDisallow: /\n")
            self.assertFalse(rp.allowed("https://a.org/call"), line)
        rp = S.parse_robots("User-agent: SFI-researcher\nDisallow: /\n")
        self.assertTrue(rp.allowed("https://a.org/call"), "another product token is not ours")

    def test_only_cr_and_lf_end_lines(self):  # RR6-07
        for sep in (" ", "\u0085", " ", "\x0b", "\x0c"):
            rp = S.parse_robots(f"User-agent: *\nDisallow: / # note{sep}Allow: /\n")
            self.assertFalse(rp.allowed("https://a.org/x"), repr(sep))
        rp = S.parse_robots("User-agent: *\r\nDisallow: /a\rAllow: /a/b\n")
        self.assertTrue(rp.allowed("https://a.org/a/b"))
        self.assertFalse(rp.allowed("https://a.org/a/c"))

    def test_wildcards_are_linear_and_correct(self):  # RR6-14
        pat = "/" + "*a" * 30 + "$"
        t = time.time()
        self.assertFalse(S._rule_matches(pat, "/" + "a" * 20 + "b"))
        self.assertLess(time.time() - t, 0.5)
        cases = [("/*.pdf$", "/x/y.pdf", True), ("/*.pdf$", "/x/y.pdf?z", False), ("/a*b*c", "/aXbYcZ", True),
                 ("/a*b*c", "/aXcYb", False), ("/a$", "/a", True), ("/a$", "/ab", False), ("/*", "/", True),
                 ("/a*", "/a", True), ("/*x$", "/x", True), ("/ab*b$", "/ab", False)]
        for pat, path, want in cases:
            self.assertEqual(S._rule_matches(pat, path), want, (pat, path))


class PagesRR6(FetchBase):
    def go_page(self, resp):
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/x": resp})
        try:
            self.go("https://a.org/x", web)
            return "SAVED"
        except S.Stop as s:
            return s.status

    def test_captcha_pages(self):  # RR6-08
        long_captcha = ("<html><head><title>One moment</title></head><body><h1>Please complete the captcha</h1>"
                        + FOOTER + "</body></html>")
        self.assertEqual(self.go_page(html(long_captcha.encode())), "BOT_CHECK")
        hc = "<html><body><div class='h-captcha'></div>" + FOOTER + "</body></html>"
        self.assertEqual(self.go_page(html(hc.encode())), "BOT_CHECK")
        comment = "<html><body><p>Please complete the captcha.</p><!-- " + "note " * 400 + "--></body></html>"
        self.assertEqual(self.go_page(html(comment.encode())), "BOT_CHECK")
        self.assertEqual(self.go_page((200, {"content-type": "text/html"}, comment.encode("utf-16-le"))), "BOT_CHECK")
        self.assertEqual(self.go_page((200, {"content-type": "text/html"}, comment.encode("utf-16-be"))), "BOT_CHECK")

    def test_encoded_body_refused(self):  # RR6-08
        body = gzip.compress(b"<html><body>hello</body></html>")
        self.assertEqual(self.go_page((200, {"content-type": "text/html", "content-encoding": "gzip"}, body)),
                         "ENCODED_BODY")
        self.assertEqual(self.go_page((200, {"content-type": "text/html", "content-encoding": "identity"},
                                       b"<html><body>hello</body></html>")), "SAVED")

    def test_login_pages(self):  # RR6-09
        two_step = ("<html><head><title>Sign in</title></head><body><h1>Sign in</h1><form><input type=email>"
                    "<button>Next</button></form></body></html>")
        self.assertEqual(self.go_page(html(two_step.encode())), "LOGIN_WALL")
        scripted = "<html><head><title>Log in</title></head><body><div id=app></div></body></html>"
        self.assertEqual(self.go_page(html(scripted.encode())), "LOGIN_WALL")
        long_pw = ("<html><head><title>Login</title></head><body><form><input type=password></form>"
                   + FOOTER * 3 + "</body></html>")
        self.assertEqual(self.go_page(html(long_pw.encode())), "LOGIN_WALL")

    def test_ordinary_pages_still_saved(self):
        page = ("<html><head><title>Scholarship timeline</title></head><body><h1>How to apply</h1>"
                "<p>Applications open in September. Sign in to the portal when you are ready to apply.</p>"
                + FOOTER + "</body></html>")
        self.assertEqual(self.go_page(html(page.encode())), "SAVED")
        widget = ("<html><head><title>Fees and funding</title></head><body><form class=login><input type=password>"
                  "</form>" + FOOTER * 6 + "</body></html>")
        self.assertEqual(self.go_page(html(widget.encode())), "SAVED")
        recap = "<html><head><title>Contact us</title></head><body><div class=g-recaptcha></div>" + FOOTER + "</body></html>"
        self.assertEqual(self.go_page(html(recap.encode())), "SAVED")

    def test_unclosed_scripts_are_fast(self):  # RR6-14
        t = time.time()
        S._looks_blocked("<p>x</p><script>" * 20000)
        self.assertLess(time.time() - t, 1.0)

    def test_pdf_receipt_names_excerpt(self):  # RR6-23
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/t.pdf": (200, {"content-type": "application/pdf"}, b"%PDF-1.4 x")})
        self.assertIn("OPENED-EXCERPT", self.go("https://a.org/t.pdf", web)["method_hint"])


class StateRR6(FetchBase):
    def test_robots_request_waits_the_gap_in_force(self):  # RR6-11
        web = Web({"https://a.org/robots.txt": robots("User-agent: *\nCrawl-delay: 60\n"),
                   "https://a.org/one": html(), "https://a.org/two": html()})
        self.go("https://a.org/one", web)
        before = len(self.clock.slept)
        self.go("https://a.org/two", web)  # new run: robots.txt again
        self.assertEqual(self.clock.slept[before], 60.0)

    def test_state_file_never_in_skill_folder(self):  # RR6-10
        skill_state = os.path.join(S.SKILL_DIR, ".cache", "sfi", "fetch-state.json")
        with self.assertRaises(S.Stop) as cm:
            S.fetch("https://a.org/x", self.tmp, opener=Web({}), sleep=self.clock.sleep, now=self.clock.now,
                    state_path=skill_state)
        self.assertEqual(cm.exception.code, 2)
        self.assertFalse(os.path.exists(os.path.join(S.SKILL_DIR, ".cache")))

    def test_relative_xdg_ignored(self):
        old = os.environ.get("XDG_CACHE_HOME")
        try:
            os.environ["XDG_CACHE_HOME"] = "relative/cache"
            self.assertTrue(os.path.isabs(S.default_state_path()))
            self.assertNotIn("relative", S.default_state_path())
        finally:
            if old is None:
                os.environ.pop("XDG_CACHE_HOME", None)
            else:
                os.environ["XDG_CACHE_HOME"] = old

    def test_home_and_xdg_do_not_move_the_state_file(self):  # RR6-12 code fix (M07)
        before = S.default_state_path()
        old = {k: os.environ.get(k) for k in ("HOME", "XDG_CACHE_HOME")}
        try:
            os.environ["HOME"] = tempfile.mkdtemp()
            os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
            self.assertEqual(S.default_state_path(), before)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_old_state_format_and_deep_nesting_read(self):  # RR6-13
        p = os.path.join(self.state, "state.json")
        with open(p, "w") as f:
            json.dump({"a.org": self.clock.now()}, f)  # M05 format: a bare time
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/x": html()})
        self.go("https://a.org/x", web)
        self.assertEqual(self.clock.slept[0], 10.0)
        with open(p, "w") as f:
            f.write("[" * 100000 + "]" * 100000)
        self.go("https://a.org/x", Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/x": html()}))


class AdvM06(FetchBase):
    def test_compressed_robots_fails_closed(self):  # ADV-M06-04
        web = Web({"https://a.org/robots.txt": (200, {"content-type": "text/plain", "content-encoding": "gzip"},
                                                gzip.compress(b"User-agent: *\nDisallow: /\n")),
                   "https://a.org/x": html()})
        s = self.stop("https://a.org/x", web)
        self.assertEqual((s.status, s.code), ("ROBOTS_UNREADABLE", 3))
        self.assertEqual(web.calls, ["https://a.org/robots.txt"])

    def test_backslash_paths_refused(self):  # ADV-M06-08
        web = Web({"https://a.org/robots.txt": robots("User-agent: *\nDisallow: /private/\n")})
        for u in ("https://a.org/public\\..\\private/x", "https://a.org/public%5C..%5Cprivate/x",
                  "https://a.org/private%5cx"):
            s = self.stop(u, web)
            self.assertEqual((s.status, s.code), ("BAD_URL", 2), u)
        self.assertEqual(web.calls, [])

    def test_state_file_link_into_skill_folder_refused(self):  # ADV-M06-09
        link = os.path.join(self.state, "state.json")
        os.symlink(os.path.join(S.SKILL_DIR, "fetch-state.json"), link)
        with self.assertRaises(S.Stop) as cm:
            S.fetch("https://a.org/x", self.tmp, opener=Web({}), sleep=self.clock.sleep, now=self.clock.now,
                    state_path=link)
        self.assertEqual((cm.exception.status, cm.exception.code), ("BAD_STATE", 2))
        self.assertFalse(os.path.exists(os.path.join(S.SKILL_DIR, "fetch-state.json")))


class CrashesRR6(FetchBase):
    def test_malformed_urls_and_redirects(self):  # RR6-13
        self.assertEqual(self.stop("https://[::1/x", Web({})).code, 2)
        web = Web({"https://a.org/robots.txt": (301, {"location": "https://a.org:99999/robots.txt"}, b"")})
        self.assertEqual(self.stop("https://a.org/x", web).code, 3)
        web = Web({"https://a.org/robots.txt": ROBOTS_OK, "https://a.org/x": (302, {"location": "https://[bad"}, b"")})
        self.assertEqual(self.stop("https://a.org/x", web).status, "INSECURE_REDIRECT")
        web = Web({"https://a.org/robots.txt": ROBOTS_OK,
                   "https://a.org/x": (200, {"content-type": "text/html; charset=undefined"}, b"<p>hi</p>")})
        self.assertIn("saved_as", self.go("https://a.org/x", web))

    def test_main_never_exits_1(self):
        orig = S.fetch

        def boom(*a, **k):
            raise RuntimeError("unexpected")
        S.fetch = boom
        try:
            import contextlib
            import io
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(S.main(["https://a.org/x", "--out", tempfile.mkdtemp()]), 5)
        finally:
            S.fetch = orig


if __name__ == "__main__":
    unittest.main()
