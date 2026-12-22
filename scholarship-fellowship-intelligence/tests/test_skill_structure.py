"""Structure checks for the skill package (NFR-1, platform limits in M02/02).
Run from the skill folder:  python3 -I -m unittest discover -s tests -v
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md must start with a frontmatter block"
    out = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip()
    return out


class SkillStructure(unittest.TestCase):
    def setUp(self):
        self.skill = read("SKILL.md")
        self.fm = frontmatter(self.skill)

    def test_under_500_lines(self):
        self.assertLess(len(self.skill.splitlines()), 500)

    def test_frontmatter_fields(self):
        self.assertEqual(set(self.fm), {"name", "description"})
        self.assertRegex(self.fm["name"], r"^[a-z0-9-]{1,64}$")
        self.assertEqual(self.fm["name"], os.path.basename(ROOT))

    def test_description_fits_listing_cap_and_has_no_angle_brackets(self):
        d = self.fm["description"]
        self.assertLessEqual(len(d), 1024)  # under both the 1,024 spec cap and the 1,536 listing cap
        self.assertNotRegex(d, r"[<>]")
        self.assertIn("Not for UK Global Talent visa", d)
        self.assertIn("not a probability of acceptance", d)

    def test_no_platform_specific_features(self):
        # M02/02: synced and MCP-served skills may not run these.
        for rel in self.all_markdown():
            text = read(rel)
            self.assertNotRegex(text, r"(?m)^\s*!`", rel)       # ! command lines
            self.assertNotRegex(text, r"(?<![\w.])@[\w./-]+\.md", rel)  # @ file references
            self.assertNotIn("${CLAUDE", text, rel)
            self.assertNotRegex(text, r"(?m)^context:\s*fork", rel)

    def all_markdown(self):
        out = ["SKILL.md"]
        for n in sorted(os.listdir(os.path.join(ROOT, "references"))):
            out.append(os.path.join("references", n))
        return out

    def test_every_referenced_path_exists_and_is_one_level_deep(self):
        refs = set(re.findall(r"`((?:references|scripts|schemas|templates)/[^`\s]*)`", self.skill))
        self.assertTrue(refs)
        for r in refs:
            path = r.split(" ")[0].rstrip("/")
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)), r)
            if path.startswith("references/"):
                self.assertEqual(path.count("/"), 1, r)

    def test_every_reference_file_is_linked_from_skill(self):
        for n in os.listdir(os.path.join(ROOT, "references")):
            self.assertIn(f"references/{n}", self.skill, n)

    def test_reference_links_inside_references_exist(self):
        for rel in self.all_markdown():
            for r in re.findall(r"`((?:references|scripts|schemas|templates)/[\w./-]+)`", read(rel)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, r)), f"{rel}: {r}")
            for r in re.findall(r"`((?:rules|pack|review|error)-[\w-]+\.md)`", read(rel)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, "references", r)), f"{rel}: {r}")

    def test_long_files_have_contents(self):
        for rel in self.all_markdown()[1:]:
            text = read(rel)
            if len(text.splitlines()) > 100:
                self.assertIn("## Contents", text, rel)

    def test_every_contents_entry_has_its_heading(self):  # ADV-M06-07
        for rel in self.all_markdown()[1:]:
            text = read(rel)
            m = re.search(r"(?ms)^## Contents\n(.*?)(?=^## |\Z)", text)  # EV8-08: also when it is the last section
            if not m:
                continue
            for num, title in re.findall(r"(?m)^(\d+[a-z]?)\. (.+)$", m.group(1)):
                heading = re.compile(r"(?m)^## " + re.escape(f"{num}. {title.strip()}") + r"(?: \(.*\))?$")
                self.assertTrue(heading.search(text), f"{rel}: no heading for contents entry {num}. {title}")

    def test_mode_table_has_18_modes(self):
        rows = re.findall(r"(?m)^\| (\d{1,2}) \| ", self.skill)
        self.assertEqual([int(r) for r in rows], list(range(1, 19)))

    def test_built_modes_name_a_pack_that_exists(self):
        # M04: a mode marked Built must point at a file; a mode without one must say Not built yet.
        for num, pack, status in re.findall(r"(?m)^\| (\d{1,2}) \| [^|]+\| ([^|]+)\| [^|]+\| ([^|]+)\|$", self.skill):
            with self.subTest(mode=num):
                path = re.search(r"`([^`]+)`", pack)
                if status.strip().startswith(("Built", "Partial")):
                    self.assertTrue(path or "This file" in pack, f"mode {num} is {status.strip()} but names no file")
                else:
                    self.assertEqual(status.strip(), "Not built yet")
        for num in ("8", "9", "15"):
            self.assertRegex(self.skill, rf"(?m)^\| {num} \| [^\n]*pack-c[58]-[^\n]*\| Built")

    def test_scripts_named_in_skill_exist_and_have_help(self):
        names = set(re.findall(r"scripts/([\w]+\.py)", self.skill))
        self.assertGreaterEqual(len(names), 5, "SKILL.md names too few scripts; this test would check nothing (EV8-08)")
        for s in names:
            text = read(os.path.join("scripts", s))
            self.assertTrue(text.startswith("#!/usr/bin/env python3\n\"\"\""), s)

    def test_no_programme_facts_hard_coded(self):
        # NFR-6: no deadlines or amounts in the skill text. Dates in examples must be synthetic.
        for rel in self.all_markdown():
            text = read(rel)
            self.assertNotRegex(text, r"(?i)(£|\$|€)\s?\d", rel)
            for y in re.findall(r"\b(20\d\d)-\d\d-\d\d\b", text):
                self.assertIn(y, ("2025", "2027"), rel)  # only the synthetic examples


class TestFilesRunWhole(unittest.TestCase):  # M08-2: a test file run on its own must run every test in it
    def test_main_block_is_the_last_statement_of_each_test_file(self):
        import ast
        d = os.path.join(ROOT, "tests")
        for name in sorted(os.listdir(d)):
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            with open(os.path.join(d, name), encoding="utf-8") as f:
                body = ast.parse(f.read()).body
            mains = [i for i, n in enumerate(body) if isinstance(n, ast.If) and "__main__" in ast.dump(n.test)]
            self.assertTrue(mains, f"{name} has no __main__ block, so a run of the file runs no tests")
            self.assertEqual(mains, [len(body) - 1], f"{name}: code after the __main__ block never runs on its own")


if __name__ == "__main__":
    unittest.main()
