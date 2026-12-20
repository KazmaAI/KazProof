"""Schema 1 offline workspace contract."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kazproof.project import load_project

SAMPLE = (ROOT / "examples/project.toml").read_text("utf8")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.file = self.base / "project.toml"

    def load(self, text):
        self.file.write_text(text, encoding="utf8")
        return load_project(self.file)

    def test_paths_and_defaults(self):
        project = self.load(SAMPLE.split("[access]")[0].replace("approved", "السياسة"))
        self.assertEqual(project.sources[0].root, self.base / "السياسة")
        self.assertFalse(project.access.network)
        self.assertEqual(project.state, self.base / ".kazproof")
        self.assertEqual(list(self.base.iterdir()), [self.file])

    def test_invalid_policy_before_path_inspection(self):
        for old, new, field in [
            ("schema = 1", "schema = true", "schema"),
            ("schema = 1", "schema = 2", "schema"),
            ("07-02", "02-30", "as_of"),
            ('"ar"', '"EN"', "languages"),
            ("kind =", "format =", "sources[0].format"),
            ("files", "url", "kind"),
            ('id = "help"', 'id = "POLICY"', "id"),
            ("within =", "scope =", "rules[0].scope"),
            ('["policy"]', '["missing"]', "authority"),
            ('["help"]', '["policy"]', "cycle"),
            ("= true", "= 1", "require_approval"),
            ("network =", "upload =", "access.upload"),
            ("network = false", "network = 0", "network"),
            *((k + " = false", k + " = true", k)
              for k in ("network", "execute_examples", "remote_models")),
        ]:
            with self.subTest(new=new), patch.object(Path, "lstat", side_effect=AssertionError):
                with self.assertRaises(ValueError) as error:
                    self.load(SAMPLE.replace(old, new))
                self.assertIn(field, str(error.exception))

    def test_root_boundaries(self):
        for root in ("../x", "a/../b", "/tmp", "C:/x", "C:x", r"a\..\b", "//host/share",
                     "https://example.invalid", "NUL", "rendered/sub", ".kazproof", "REPORTS"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                self.load(SAMPLE.replace('"approved"', "'" + root + "'"))

    def test_link_in_parent(self):
        try:
            (self.base / "link").symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        with self.assertRaises(ValueError):
            self.load(SAMPLE.replace("approved", "link/sub"))
