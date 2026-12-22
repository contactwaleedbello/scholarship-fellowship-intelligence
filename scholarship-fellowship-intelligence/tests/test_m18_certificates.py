"""CC-247: the Mac certificate fallback and the plain-English network error. No network used. Synthetic data only."""
import os
import ssl
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sfi_fetch as F  # noqa: E402


class FakeCtx:
    def __init__(self, count):
        self.count, self.loaded = count, []

    def cert_store_stats(self):
        return {"x509_ca": self.count}

    def load_verify_locations(self, path):
        self.loaded.append(path)


class Fallback(unittest.TestCase):
    def setUp(self):
        fd, self.ca = tempfile.mkstemp(suffix=".pem")
        os.close(fd)
        self.addCleanup(os.unlink, self.ca)
        for v in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
            p = mock.patch.dict(os.environ)
            p.start()
            self.addCleanup(p.stop)
            os.environ.pop(v, None)

    def run_ctx(self, platform, count, env=None):
        ctx = FakeCtx(count)
        if env:
            os.environ["SSL_CERT_FILE"] = env
        with mock.patch.object(F.ssl, "create_default_context", return_value=ctx), \
                mock.patch.object(F.sys, "platform", platform), mock.patch.object(F, "MAC_CA_FILE", self.ca):
            F._context()
        return ctx.loaded

    def test_mac_with_no_certificates_uses_the_mac_list(self):
        self.assertEqual(self.run_ctx("darwin", 0), [self.ca])

    def test_mac_that_already_has_certificates_is_left_alone(self):
        self.assertEqual(self.run_ctx("darwin", 140), [])

    def test_other_systems_are_left_alone(self):
        self.assertEqual(self.run_ctx("linux", 0), [])
        self.assertEqual(self.run_ctx("win32", 0), [])

    def test_an_explicit_certificate_file_wins(self):
        self.assertEqual(self.run_ctx("darwin", 0, env=self.ca), [self.ca])  # loaded once, from the variable

    def test_missing_mac_file_does_nothing(self):
        ctx = FakeCtx(0)
        with mock.patch.object(F.ssl, "create_default_context", return_value=ctx), \
                mock.patch.object(F.sys, "platform", "darwin"), mock.patch.object(F, "MAC_CA_FILE", self.ca + ".none"):
            F._context()
        self.assertEqual(ctx.loaded, [])

    def test_real_context_still_verifies(self):
        ctx = F._context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)


class PlainError(unittest.TestCase):
    def test_certificate_failure_names_the_cause_and_the_fix(self):
        exc = urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"))
        msg = F.why(exc)
        self.assertIn("CERTIFICATE_VERIFY_FAILED", msg)
        self.assertIn("Install Certificates.command", msg)
        self.assertIn("SSL_CERT_FILE", msg)

    def test_other_errors_give_the_reason_without_the_hint(self):
        msg = F.why(urllib.error.URLError(ConnectionRefusedError("refused")))
        self.assertIn("refused", msg)
        self.assertNotIn("Install Certificates", msg)
        self.assertEqual(F.why(TimeoutError("timed out")), "TimeoutError: timed out")


if __name__ == "__main__":
    unittest.main()
