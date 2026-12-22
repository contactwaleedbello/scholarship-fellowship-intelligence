"""CC-246: behaviour that must not depend on the Python version (3.9 to 3.13). Synthetic data only."""
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sfi_validate as V  # noqa: E402
import sfi_dates as D  # noqa: E402


class SameOnEveryVersion(unittest.TestCase):
    def test_timestamp_fraction_digits(self):
        for ok in ("2026-12-22T10:00:00Z", "2026-12-22T10:00:00.5Z", "2026-12-22T10:00:00.12Z",
                   "2026-12-22T10:00:00.1234Z", "2026-12-22T10:00:00.123456789+01:00", "2026-12-22T10:00+00:00"):
            self.assertTrue(V._valid_datetime(ok), ok)
        for bad in ("2026-12-22T10:00:00", "2026-12-22T25:00:00Z", "2026-13-22T10:00:00Z", "2026-12-22T10:00:00.Z",
                    "20261222T100000Z", "2026-12-22T10:00:00 Z"):
            self.assertFalse(V._valid_datetime(bad), bad)

    def test_dates_accept_one_form_only(self):
        self.assertEqual(str(D._date("2026-12-22", "d")), "2026-12-22")
        for bad in ("20261222", "2026-W52-1", "2026-1-5", "2026-02-30", "2026-12-22 ", "\uff12\uff10\uff12\uff16-12-22"):
            with self.assertRaises(ValueError):
                D._date(bad, "d")

    def test_python_is_new_enough_for_the_documented_minimum(self):
        self.assertGreaterEqual(sys.version_info[:2], (3, 9))


if __name__ == "__main__":
    unittest.main()
