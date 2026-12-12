"""Keep action.yml, the CLI and the README in sync (no YAML dependency needed)."""
import os
import re
import unittest

import helpers

ROOT = os.path.dirname(helpers.HERE)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def section_keys(text, header):
    """Top-level keys (2-space indent) under a top-level `header:` block."""
    m = re.search(r"^" + header + r":\n((?:(?:  .*)?\n)+)", text, flags=re.M)
    assert m, header
    return re.findall(r"^  ([a-z][a-z0-9-]*):\s*$", m.group(1), flags=re.M)


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.action = read("action.yml")

    def test_every_referenced_input_exists(self):
        declared = set(section_keys(self.action, "inputs"))
        used = set(re.findall(r"inputs\.([a-z][a-z0-9-]*)", self.action))
        self.assertTrue(used)
        self.assertEqual(used - declared, set())
        self.assertEqual(declared - used, set(), "declared but unused input")

    def test_outputs_are_backed_by_the_cli(self):
        cli = read("src/cws_stats/cli.py")
        cli_keys = set(re.findall(r'^\s+"([a-z-]+)":', cli, flags=re.M))
        for name in re.findall(r"steps\.cws\.outputs\.([a-z-]+)", self.action):
            if name == "exit-code":
                continue  # written by the action's own shell
            self.assertIn(name, cli_keys, name)
        self.assertEqual(set(section_keys(self.action, "outputs")) - {"committed"}, {
            k for k in re.findall(r"steps\.cws\.outputs\.([a-z-]+)", self.action) if k != "exit-code"
        })

    def test_required_input_and_composite(self):
        self.assertIn("using: \"composite\"", self.action)
        self.assertRegex(self.action, r"extension-ids:\n(?:    .*\n)*?    required: true")

    def test_no_untrusted_input_interpolated_into_scripts(self):
        # inputs must only reach shell via env:, never inline in run: blocks
        for block in re.findall(r"run: \|\n((?:        .*\n|\n)+)", self.action):
            self.assertNotIn("inputs.", block)
            self.assertNotIn("${{", block)

    def test_readme_documents_every_input_and_output(self):
        readme = read("README.md")
        for name in set(section_keys(self.action, "inputs")) | set(section_keys(self.action, "outputs")):
            self.assertIn("`" + name + "`", readme, name)

    def test_version_consistent(self):
        init = read("src/cws_stats/__init__.py")
        py = read("pyproject.toml")
        self.assertEqual(
            re.search(r'__version__ = "([^"]+)"', init).group(1),
            re.search(r'^version = "([^"]+)"', py, flags=re.M).group(1),
        )


if __name__ == "__main__":
    unittest.main()
