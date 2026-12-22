"""M08-2: faults found in the evaluation tools themselves. Synthetic data only."""
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import check_no_candidate_data as C  # noqa: E402


class SymlinkCanary(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.skill = os.path.join(self.base, "skill")
        self.outside = os.path.join(self.base, "outside")
        os.makedirs(os.path.join(self.skill, "references"))
        os.makedirs(self.outside)
        with open(os.path.join(self.outside, "p.json"), "w") as f:
            json.dump({"candidate" + "_id": "not-" + "synthetic"}, f)  # built at run time: this file must itself pass the check
        with open(os.path.join(self.skill, "references", "a.md"), "w") as f:
            f.write("plain text\n")

    def test_clean_folder_is_clean(self):
        self.assertEqual(C.scan(self.skill), [])

    def test_link_to_a_folder_is_a_finding(self):
        os.symlink(self.outside, os.path.join(self.skill, "references", "linked"))
        self.assertTrue(any("link to a folder" in r for _, r in C.scan(self.skill)))

    def test_link_to_a_file_is_a_finding(self):
        os.symlink(os.path.join(self.outside, "p.json"), os.path.join(self.skill, "references", "p.json"))
        self.assertTrue(any("a link" in r for _, r in C.scan(self.skill)))

    def test_broken_link_is_a_finding(self):
        os.symlink(os.path.join(self.base, "nowhere"), os.path.join(self.skill, "references", "gone"))
        self.assertTrue(C.scan(self.skill))


class EngineVersion(unittest.TestCase):
    """CC-175: G13 and G16 changed in M08, so the engine version moved to 1.8.0."""

    def test_engine_version_is_ready_and_current(self):
        import sfi_gates as G
        import sfi_validate as V
        self.assertIn("sfi_gates 1.8.0", V.READY_ENGINES)  # M09 moved the engine on; 1.8.0 stays a READY engine
        self.assertIn(G.ENGINE_VERSION, V.READY_ENGINES)
        self.assertIn("sfi_gates 1.7.0", V.READY_ENGINES)


if __name__ == "__main__":
    unittest.main()
