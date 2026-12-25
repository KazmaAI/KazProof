"""Schema 1 offline workspace contract."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kazproof.domain.errors import InvalidInput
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
            with self.subTest(new=new), patch("kazproof.project._directories", side_effect=AssertionError):
                with self.assertRaises(ValueError) as error:
                    self.load(SAMPLE.replace(old, new))
                self.assertIn(field, str(error.exception))

    def test_people_have_names_in_every_script(self):
        """An ID stays in Latin letters. The name of a person or team is no ID, and nobody can hide a sign in it."""
        project = self.load(SAMPLE.replace('role = "obligation"', 'role = "obligation"\nowner = "فريق الدعم"\nreaders = ["Müller GmbH 2", "الشؤون القانونية"]', 1))
        found = next(x for x in project.sources if x.owner)
        self.assertEqual((found.owner, found.readers), ("فريق الدعم", ("Müller GmbH 2", "الشؤون القانونية")))
        for wrong in ('owner = ""', 'owner = " a"', 'owner = "a\\nb"', 'owner = "a\u202eb"', 'owner = "a  b"', "owner = 7", "readers = []", 'readers = ["Team", "team"]', 'readers = ["a\u200bb"]'):
            with self.subTest(wrong), self.assertRaises(InvalidInput):
                self.load(SAMPLE.replace('role = "obligation"', f'role = "obligation"\n{wrong}', 1))

    def test_root_boundaries(self):
        for root in ("../x", "a/../b", "/tmp", "C:/x", "C:x", r"a\..\b", "//host/share",
                     "https://example.invalid", "NUL", "rendered/sub", ".kazproof", "REPORTS"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                self.load(SAMPLE.replace('"approved"', "'" + root + "'"))

    def test_state_override_and_output_overlap(self):
        with self.assertRaisesRegex(ValueError, "overlaps"):
            self.load('reports = ".kazproof/out"\n' + SAMPLE)
        self.load(SAMPLE)
        with tempfile.TemporaryDirectory() as outside:
            state = Path(outside).resolve() / "scratch"
            self.assertEqual(load_project(self.file, state_dir=state).state, state)
            self.assertFalse(state.exists())
        for state in (Path("relative"), self.base, self.base / "approved/cache"):
            with self.assertRaises(ValueError):
                load_project(self.file, state_dir=state)

    def test_precedence_is_scoped(self):
        reverse = SAMPLE[SAMPLE.index("[[rules]]"):SAMPLE.index("[access]")]
        reverse = reverse.replace("support-policy", "reverse").replace(
            '["policy"]', '["help"]').replace('targets = ["help"]', 'targets = ["policy"]')
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.load(SAMPLE + reverse)
        self.assertEqual(len(self.load(SAMPLE + reverse.replace("support", "other")).rules), 2)

    def test_bad_input_and_non_directory(self):
        (self.base / "approved").write_bytes(b"unread")
        with self.assertRaisesRegex(ValueError, "directory"):
            self.load(SAMPLE)
        for value in (b"\xff", b"schema =", b"#" * (256 * 1024 + 1)):
            self.file.write_bytes(value)
            with self.assertRaises(ValueError):
                load_project(self.file)

    def test_link_in_parent(self):
        try:
            (self.base / "link").symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        with self.assertRaises(ValueError):
            self.load(SAMPLE.replace("approved", "link/sub"))


if __name__ == "__main__":
    unittest.main()
