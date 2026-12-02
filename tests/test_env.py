"""core.env: .env parsing, precedence over os.environ, and require() messages that never leak values."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.core import env

SAMPLE = """\
# a comment
PLAIN=abc123
export EXPORTED=exp-value
  SPACED  =  spaced value
DOUBLE="double quoted # not a comment"
SINGLE='single quoted'
TRAILING=value # trailing comment
QUOTED_TRAILING="q v" # "note"
EMPTY=
EQUALS=a=b=c
not a pair
1BAD=nope
"""


class EnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / ".env"
        self.path.write_text(SAMPLE, encoding="utf-8")
        names = ["PLAIN", "EXPORTED", "SPACED", "DOUBLE", "SINGLE", "TRAILING", "QUOTED_TRAILING", "EMPTY", "EQUALS",
                 "NZCIV_TEST_UNSET"]
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for n in names:
            os.environ.pop(n, None)

    def test_parse(self):
        self.assertEqual(env.load(self.path), {
            "PLAIN": "abc123",
            "EXPORTED": "exp-value",
            "SPACED": "spaced value",
            "DOUBLE": "double quoted # not a comment",
            "SINGLE": "single quoted",
            "TRAILING": "value",
            "QUOTED_TRAILING": "q v",
            "EMPTY": "",
            "EQUALS": "a=b=c",
        })

    def test_missing_file_is_empty(self):
        self.assertEqual(env.load(Path(self.tmp.name) / "nope.env"), {})
        self.assertIsNone(env.get("PLAIN", path=Path(self.tmp.name) / "nope.env"))

    def test_get_precedence_and_default(self):
        self.assertEqual(env.get("PLAIN", path=self.path), "abc123")
        os.environ["PLAIN"] = "from-environ"
        self.assertEqual(env.get("PLAIN", path=self.path), "from-environ")
        self.assertIsNone(env.get("EMPTY", path=self.path))  # empty counts as unset
        self.assertEqual(env.get("NZCIV_TEST_UNSET", "dflt", path=self.path), "dflt")
        self.assertTrue(env.has("SINGLE", path=self.path))
        self.assertFalse(env.has("NZCIV_TEST_UNSET", path=self.path))

    def test_default_file_is_repo_root(self):
        self.assertEqual(env.ENV_FILE, Path(env.__file__).resolve().parents[2] / ".env")
        with mock.patch.object(env, "ENV_FILE", self.path):
            self.assertEqual(env.get("EXPORTED"), "exp-value")

    def test_require(self):
        self.assertEqual(env.require("PLAIN", "a test", path=self.path), "abc123")
        with self.assertRaises(env.MissingKeyError) as cm:
            env.require("NZCIV_TEST_UNSET", "the LCDB download", path=self.path)
        msg = str(cm.exception)
        self.assertIn("NZCIV_TEST_UNSET", msg)
        self.assertIn("NEEDS.md", msg)
        self.assertIn("the LCDB download", msg)

    def test_nothing_is_printed(self):
        with mock.patch("builtins.print") as p:
            env.load(self.path)
            env.get("PLAIN", path=self.path)
            with self.assertRaises(env.MissingKeyError):
                env.require("NZCIV_TEST_UNSET", "x", path=self.path)
        p.assert_not_called()


if __name__ == "__main__":
    unittest.main()
