"""M06 tests for sfi_citations.py and the G5 coverage rule (mode 14, FR-G7). Synthetic data, fake web: no network."""
import contextlib
import copy
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import sfi_citations as C  # noqa: E402
import sfi_fetch as S  # noqa: E402
import sfi_gates as G  # noqa: E402
import make_fixtures as MF  # noqa: E402

TEXT = """Flooding costs rose (Okafor, 2021; Lee, 2019) and Adeyemi et al. (2020) found the same.
See doi:10.1234/ABC.def-9. and https://doi.org/10.1234/abc.DEF-9 again.
Data: https://data.example.org/flood/table?id=3).
The Lancet paper 10.1016/S0140-6736(20)30183-5, plus http://old.example.org/page.
"""


class Find(unittest.TestCase):
    def test_kinds_and_normalisation(self):
        got = C.find(TEXT)
        dois = [k for kind, k, _ in got if kind == "DOI"]
        urls = [k for kind, k, _ in got if kind == "URL"]
        ay = [k for kind, k, _ in got if kind == "AUTHOR_YEAR"]
        # case-insensitive DOI counted once; trailing full stop dropped; balanced brackets kept
        self.assertEqual(dois, ["10.1234/abc.def-9", "10.1016/s0140-6736(20)30183-5"])
        # doi.org link is not a separate URL; trailing ")." dropped
        self.assertEqual(urls, ["https://data.example.org/flood/table?id=3", "http://old.example.org/page"])
        self.assertEqual(ay, ["Okafor 2021", "Adeyemi et al. 2020"])

    def test_line_numbers(self):
        got = {k: line for _, k, line in C.find(TEXT)}
        self.assertEqual(got["10.1016/s0140-6736(20)30183-5"], 4)
        self.assertEqual(got["Okafor 2021"], 1)

    def test_plain_years_and_numbers_are_not_citations(self):
        self.assertEqual(C.find("In 2021 we trained 40 staff (about 20%). Version 10.2 shipped."), [])


class Web:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url):
        self.calls.append(url)
        r = self.pages.get(url, (404, {}, b""))
        if isinstance(r, Exception):
            raise r
        return r


ROBOTS = (200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n")
HANDLE_OK = (200, {"content-type": "application/json"}, json.dumps({"responseCode": 1}).encode())
PAGE = (200, {"content-type": "text/html"}, b"<html><body><p>Table 3</p></body></html>")


class FindAdv(unittest.TestCase):
    """ADV-M06-03: www links, links with no scheme, and links broken over a line."""

    def test_scheme_less_and_wrapped(self):
        t = ("Read www.example.org/guide, example.net/report.pdf and https://example.org/long/\npath/page.\n"
             "See https://doi.org/10.1000/\nabc123. Data: https://example.org/t?id=3).\nThe end.")
        got = [(k, v) for k, v, _ in C.find(t)]
        self.assertIn(("URL", "https://www.example.org/guide"), got)
        self.assertIn(("URL", "https://example.net/report.pdf"), got)
        self.assertIn(("URL", "https://example.org/long/path/page"), got)
        self.assertIn(("DOI", "10.1000/abc123"), got)
        self.assertIn(("URL", "https://example.org/t?id=3"), got)

    def test_file_names_and_abbreviations_are_not_links(self):
        got = [v for _, v, _ in C.find("My plan.docx/ and notes.pdf/ and e.g./x here.")]
        self.assertEqual(got, [])


class Check(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        self.state = os.path.join(tempfile.mkdtemp(), "state.json")
        self.t = [1000.0]

    def fetcher(self, web):
        def f(url, out_dir, min_interval):
            return S.fetch(url, out_dir, min_interval, opener=web, sleep=lambda s: self.t.__setitem__(0, self.t[0] + s),
                           now=lambda: self.t[0], state_path=self.state)
        return f

    def test_results_split_resolved_unresolved_not_checked(self):
        web = Web({
            "https://doi.org/robots.txt": ROBOTS,
            "https://doi.org/api/handles/10.1234/abc.def-9": HANDLE_OK,
            "https://doi.org/api/handles/10.1016/s0140-6736%2820%2930183-5": (404, {}, b'{"responseCode":100}'),
            "https://data.example.org/robots.txt": ROBOTS,
            "https://data.example.org/flood/table?id=3": (403, {}, b""),
        })
        res = C.check([("p1", TEXT)], self.out, "2026-12-13", fetch=self.fetcher(web))
        by = {c["citation"]: c["resolved"] for c in res["citations"]}
        self.assertEqual(by, {"10.1234/abc.def-9": True, "10.1016/s0140-6736(20)30183-5": False})
        nc = {c["citation"]: c["status"] for c in res["not_checked"]}
        self.assertEqual(nc, {"https://data.example.org/flood/table?id=3": "BLOCKED",
                              "http://old.example.org/page": "NOT_HTTPS"})
        self.assertEqual(res["citation_scan"], {"checked_on": "2026-12-13", "by": "sfi_citations.py"})
        self.assertEqual([a["citation"] for a in res["author_year"]], ["Okafor 2021", "Adeyemi et al. 2020"])
        # one request per citation, never a retry
        self.assertEqual(web.calls.count("https://data.example.org/flood/table?id=3"), 1)

    def test_unclear_doi_answer_is_not_checked(self):
        web = Web({"https://doi.org/robots.txt": ROBOTS,
                   "https://doi.org/api/handles/10.1234/x": (200, {"content-type": "application/json"},
                                                             b'{"responseCode": 2}')})
        res = C.check([("p", "doi 10.1234/x")], self.out, "2026-12-13", fetch=self.fetcher(web))
        self.assertEqual(res["citations"], [])
        self.assertEqual(res["not_checked"][0]["status"], "UNCLEAR")

    def test_robots_refusal_is_not_checked(self):
        web = Web({"https://doi.org/robots.txt": (200, {}, b"User-agent: *\nDisallow: /api/\n")})
        res = C.check([("p", "doi 10.1234/x")], self.out, "2026-12-13", fetch=self.fetcher(web))
        self.assertEqual(res["not_checked"][0]["status"], "ROBOTS_DISALLOWED")

    def test_refuses_skill_folder_and_bad_date(self):
        skill = os.path.join(HERE, "..", "scratch-out")
        with self.assertRaises(ValueError):
            C.check([("p", "x")], skill, "2026-12-13", fetch=lambda *a, **k: None)
        with self.assertRaises(ValueError):
            C.check([("p", "x")], self.out, "13 Dec", fetch=lambda *a, **k: None)

    def test_cli_extract_and_bad_input(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "doc.txt")
            with open(p, "w") as f:
                f.write(TEXT)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(C.main(["extract", "--file", p, "--format", "json"]), 0)
            self.assertEqual(len(json.loads(out.getvalue())), 6)
            bad = os.path.join(d, "b.json")
            with open(bad, "w") as f:
                json.dump({"documents": "nope"}, f)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(C.main(["extract", "--bundle", bad]), 2)
                self.assertEqual(C.main(["check", "--bundle", bad, "--out", d, "--today", "2026-12-13",
                                         "--min-interval", "1"]), 2)


def gate5(b):
    for r in b["review_reports"]:
        r["documents_sha256"] = MF.hashes(b["documents"])
    assert G.validate_bundle(b) == [], G.validate_bundle(b)
    return next(g for g in G.run(b)["gates"] if g["gate"] == "G5")


class G5Coverage(unittest.TestCase):
    def setUp(self):
        self.b = copy.deepcopy(MF.BUNDLE_OK)
        self.b["offline"] = False
        self.b["citation_scan"] = {"checked_on": "2026-12-13", "by": "RV1"}
        self.b["citations"] = []
        self.b["documents"][0]["text"] += " See https://data.example.org/t3 and doi:10.1234/abc (Okafor, 2021)."

    def test_unchecked_link_in_document_holds(self):
        g = gate5(self.b)
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("https://data.example.org/t3", g["detail"])
        self.assertIn("10.1234/abc", g["detail"])

    def test_all_checked_passes_and_counts_author_year(self):
        self.b["citations"] = [
            {"citation": "https://data.example.org/t3", "resolved": True, "checked_on": "2026-12-13"},
            {"citation": "Okafor A (2021) Floods. doi:10.1234/ABC", "resolved": True, "checked_on": "2026-12-13"}]
        g = gate5(self.b)
        self.assertEqual(g["status"], "PASS", g["detail"])
        self.assertIn("1 author-year citation", g["detail"])

    def test_unresolved_still_fails_first(self):
        self.b["citations"] = [{"citation": "https://data.example.org/t3", "resolved": False,
                                "checked_on": "2026-12-13"}]
        self.assertEqual(gate5(self.b)["status"], "FAIL")

    def test_engine_version_accepted_for_ready(self):
        import sfi_validate as V
        self.assertIn(G.ENGINE_VERSION, V.READY_ENGINES)


if __name__ == "__main__":
    unittest.main()
