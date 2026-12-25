"""A link in a project that leads to another computer is refused, and that computer is never asked."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import starting
from kazproof.domain.errors import Incomplete, InvalidInput
from kazproof.interfaces.window import server
from kazproof.sources import git, local
from support.away import Away, links
from support.project import GIT, ProjectCase, source_toml
from support.window import WindowCase

WINDOWS = os.name == "nt"


class WayTests(ProjectCase):
    def test_a_way_without_links_and_one_that_does_not_exist(self):
        self.write("a/b.txt", "x")
        for given, found in (("a/b.txt", "a/b.txt"), ("a/../a/b.txt", "a/b.txt"), ("a/none/c.txt", "a/none/c.txt"), ("", "")):
            self.assertEqual(local.settled(self.base / given), self.base / found)
        self.assertEqual((local.there(self.base / "a/b.txt"), local.there(self.base / "a"), local.there(self.base / "none")), (True, False, False))

    @unittest.skipUnless(links(), "needs the right to make links")
    def test_links_on_this_computer_are_followed(self):
        self.write("real/deep/b.txt", "x")
        os.symlink(self.base / "real", self.base / "whole", target_is_directory=True)
        os.symlink(Path("..", "real", "deep"), self.base / "real/near", target_is_directory=True)
        os.symlink("b.txt", self.base / "real/deep/c.txt")
        os.symlink("round", self.base / "round")
        for given in ("whole/deep/b.txt", "real/near/b.txt", "whole/near/c.txt", "whole/../real/deep/b.txt"):
            self.assertEqual(local.settled(self.base / given), (self.base / given).resolve(), given)
        self.assertRaises(InvalidInput, local.settled, self.base / "round/x")

    @unittest.skipUnless(WINDOWS, "only Windows has such addresses")
    def test_addresses_of_the_network(self):
        for given in ("//server/share/x", r"\\server\share\x", r"\\?\UNC\server\share\x", r"\\.\pipe\x"):
            self.assertRaises(local.Elsewhere, local.settled, Path(given))
            self.assertFalse(local.there(Path(given)))


class SettingsTests(unittest.TestCase):
    def test_the_settings_of_a_repository_are_read_as_git_reads_them(self):
        for text, found in (("[a]\nPath = x\n", [("path", "x")]), ('[a "b=]"] path = x # y', [("path", "x")]), ("[a]\npath = \\\n//x/y\nurl", [("path", "//x/y")]), ('[a]\npath = "/""/x # y" ; z\n', [("path", "//x # y")]),
                            ('[a]\npath = /"/x"\n', [("path", "//x")]), ("[a]\npath = \\\\\\\\x\\ty\n", [("path", "\\\\x\ty")]), ("\ufeff[a]\r\npath = x\r\n", [("path", "x")]), ("# path = x\n; path = y\n", []), ("[a", []), ("[a]\npath = \\", [("path", "")]), ('[a]\n"', [])):
            self.assertEqual(list(git._values(text)), found, text)


@unittest.skipUnless(WINDOWS and links(), "needs Windows and the right to make links")
class AwayTests(WindowCase):
    """Every way in which a folder that somebody sent is opened, with a link in it."""

    def setUp(self):
        super().setUp()
        self.away = Away(self)
        with self.subTest("a control: it notices who comes"):
            open(self.away.path, "rb").close()
            self.assertEqual(self.away.asked(), 1)
        self.write("help/a.md", "# A\n\nRecords are kept for 30 days.\n")
        self.configure(source_toml("help"))

    def link(self, name: str, *, folder: bool = False) -> Path:
        place = self.base / name
        place.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(self.away.path, place, target_is_directory=folder)
        self.away.asked()  # Python itself looks whether the target is a folder.
        return place

    def quiet(self, about: str) -> None:
        self.assertEqual(self.away.asked(), 0, f"{about} asked the other computer")

    def test_a_project_file_that_is_a_link(self):
        self.link("sent/project.toml")
        self.link("other", folder=True)
        self.cli("status", self.base / "sent/project.toml", code=2)
        self.assertIn("is a link to another computer, so it was not opened", self.stderr)
        self.quiet("the console")
        self.cli("status", self.base / "other/project.toml", code=2)
        self.quiet("the console, on the way")
        for name, given in (("projects.open", {"path": str(self.base / "sent/project.toml")}), ("projects.open", {"path": str(self.base / "other/project.toml")})):
            self.assertIn("link to another computer", self.ask(name, ok=False, **given)["error"])
            self.quiet(name)
        self.assertEqual(self.ask("projects.find", path=str(self.base / "sent"))["problem"], "none")
        self.quiet("the search for a project")
        self.assertEqual(self.ask("projects.find", path=str(self.base / "other"))["problem"], "network")
        self.quiet("the search for a project behind a link")

    def test_looking_into_a_folder(self):
        """Somebody only chooses a folder, and the picker looks which of the folders in it hold a project."""
        self.link("sent/project.toml")
        self.link("elsewhere", folder=True)
        found = {x["name"]: x for x in self.ask("folders.list", path=str(self.base), show="projects")["entries"]}
        self.assertEqual((found["sent"]["project"], found["elsewhere"]["link"]), (False, True))
        self.quiet("the picker")
        for name in ("archive.json", "claims.jsonl", "export.json"):  # It also looks which of them holds an earlier audit.
            self.link(f"audit/{name}")
        self.assertFalse(next(x for x in self.ask("folders.list", path=str(self.base), show="archives")["entries"] if x["name"] == "audit")["audit"])
        self.assertFalse(self.ask("folders.list", path=str(self.base / "audit"), show="archives")["audit"])
        self.quiet("the picker of an earlier audit")
        for name in ("folders.list", "folders.look"):
            self.assertEqual(self.ask(name, path=str(self.base / "elsewhere"))["problem"], "network")
            self.quiet(name)
        self.assertEqual([x["kind"] for x in self.ask("projects.plan", place=str(self.base), name="new", documents=[{"path": str(self.base / "elsewhere/docs")}])["obstacles"]], ["network"])
        self.assertEqual([x["kind"] for x in self.ask("projects.plan", place=str(self.base / "elsewhere"), name="new", documents=[{"path": str(self.base / "help")}])["obstacles"]], ["network"])
        self.assertIsInstance(starting.reached(self.base / "help"), Path)
        self.quiet("the plan of a new check")

    def test_a_known_project_that_became_a_link(self):
        ident = self.known()
        self.config.unlink()
        self.link("project.toml")
        self.assertTrue(self.ask("projects.list")["projects"][0]["problem"])
        self.assertEqual(self.ask("projects.state", project=ident)["problem"], "gone")
        self.home.clear_up()
        self.quiet("the list of projects")

    def test_links_among_the_documents(self):
        self.link("help/b.md")
        self.link("help/more", folder=True)
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        self.quiet("the check")

    def test_links_in_the_state(self):
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        state = self.base / ".kazproof"
        blob = next(p for p in (state / "blobs").rglob("*") if p.is_file())
        for name, folder in (("kazproof.sqlite3", False), ("shown-to.json", False), ("running/audit.lock", False), ("blobs", True), (f"blobs/{blob.parent.name}", True), ("views", True), ("views/0123", True)):
            with self.subTest(name):
                place, aside = state / name, self.base / name.replace("/", "-")
                there = place.exists()
                if there:
                    place.rename(aside)
                self.link(f".kazproof/{name}", folder=folder)
                for words in (("status",), ("audit",), ("workspace", "status")):
                    self.cli(*words, self.config, code=2)
                    self.assertIn("is a link", self.stderr)
                self.quiet(name)
                (place.rmdir if folder else place.unlink)()
                if there:
                    aside.rename(place)
        about = self.link(".kazproof/views/0123/shown-to.json")  # Deeper than what every command looks at.
        for words in (("access", self.config), ("access", self.config, "--clear")):
            self.cli(*words)
            self.quiet("a copy for others")
        self.assertFalse(os.path.lexists(about))
        data = blob.read_bytes()
        blob.unlink()
        self.link(blob.relative_to(self.base).as_posix())
        self.assertIn("was altered on disk", self.cli("workspace", "check", self.config, code=1))
        self.assertIn("workspace repair", self.cli("workspace", "check", self.config, code=1))
        self.quiet("one piece of content")
        blob.unlink()
        blob.write_bytes(data)
        self.cli("workspace", "check", self.config)

    def test_a_backup_and_an_earlier_audit(self):
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        self.cli("workspace", "backup", self.config, self.base.parent / f"{self.base.name}-saved")
        saved = (self.base.parent / f"{self.base.name}-saved").resolve()
        self.addCleanup(shutil.rmtree, saved, True)
        (saved / "backup.json").rename(saved / "kept")
        self.link(f"../{saved.name}/backup.json")
        self.cli("workspace", "saved", self.config, saved, code=2)
        self.quiet("a backup")
        for name in ("manifest.json", "claims.jsonl", "findings.jsonl", "coverage.csv", "ledger.json", "audit.json", "bundle.json"):
            self.link(f"old/{name}")
        self.cli("import", self.config, self.base / "old", "--dry-run", code=(2, 3))
        self.quiet("an earlier audit")
        self.cli("verify", self.base / "old", code=2)
        self.quiet("a ledger")
        self.link("moved", folder=True)
        self.cli("import", self.config, self.base / "moved", "--dry-run", code=2)
        self.quiet("an earlier audit that is a link")

    def test_places_that_a_person_names(self):
        """Such a place can have become a link since, for example a folder for backups on a shared drive. These links are made as links to files, because Windows does not ask a pipe behind the other kind whether it is a folder, and nobody would notice."""
        self.cli("init", self.config)
        ident, away = self.known(), self.link("away")
        outside = self.base.parent / f"{self.base.name}-allow"
        self.addCleanup(shutil.rmtree, outside, True)
        self.link(f"../{outside.name}/allow.toml")
        self.link(f"../{outside.name}/far")
        for permissions in (outside / "allow.toml", outside / "far/allow.toml"):
            self.cli("audit", self.config, "--permissions", permissions, code=2)
            self.assertIn("link to another computer", self.stderr)
            self.quiet("a permission file")
            self.cli("new", self.base / "fresh", "--documents", self.base / "help", "--permissions", permissions, code=2)
            self.quiet("a new permission file")
        for name, given in (("backup", {"folder": str(away), "name": "monday"}), ("backup", {"folder": str(away / "deeper"), "name": "monday"})):
            self.assertIn("link to another computer", self.job(f"care.{name}", state="failed", project=ident, **given)["error"])
            self.quiet("a folder for backups")
        self.link("saves/monday/backup.json")
        for folder in (away / "monday", self.base / "saves/monday"):
            self.home.save(ident, {"folder": str(folder), "at": "2027-01-01T00:00:00Z", "events": 1})
            self.assertFalse(self.ask("care.about", project=ident)["backup"]["there"])
        self.home.clear_up()
        self.quiet("the note of the last backup")
        for words in (("import", self.config, away, "--dry-run"), ("import", self.config, away / "old.zip", "--dry-run"), ("verify", away), ("verify", away / "old")):
            self.cli(*words, code=2)
            self.quiet(words[0])
        self.configure('\n[[sources]]\nid = "help"\nkind = "files"\nelsewhere = true\nrole = "publication"\n')
        allow = outside / "real.toml"
        allow.write_text(f'schema = 1\nproject = "sample-help"\n[[folder]]\nsource = "help"\npath = {json.dumps(str(outside / "far"))}\n', encoding="utf-8")
        self.cli("audit", self.config, "--permissions", allow, code=2)
        self.assertIn("link to another computer", self.stderr)
        self.quiet("a folder that a permission names")

    def test_the_place_for_the_results_and_the_exchange_file(self):
        """What is proposed, what a cloud service copies and where the exchange file lies is all found out without following such a link."""
        self.cli("init", self.config)
        ident, away = self.known(), self.link("away")
        given = {"folders": [str(self.base / "help"), str(away / "docs")]}
        for last in (away, away / "deeper"):
            self.home.set(results=str(last))
            self.assertNotEqual(self.ask("folders.results", **given)["place"], str(last))
            self.quiet("the folder that was used last")
        for place in (away, away / "deeper", self.base / "help"):
            self.ask("folders.results", **given, place=str(place))
            self.quiet("the question which service copies a folder")
        with self.assertRaises(AssertionError):
            self.ask("folders.pairs", documents=[{"path": str(away)}, {"path": str(self.base / "help")}], languages=["en", "ar"])
        self.quiet("the documents in two languages")
        (self.base / "out").mkdir()
        self.link("out/history.zip")
        for name, given in (("history", {"folder": str(self.base / "out")}), ("history.zip", {"folder": str(self.base / "out")}), ("history", {"folder": str(away)})):
            self.assertIn("link to another computer", self.job("care.exchange", state="failed", project=ident, name=name, **given)["error"])
            self.quiet("the exchange file")
        self.assertIn("link to another computer", self.job("care.backup", state="failed", project=ident, name="history.zip", folder=str(self.base / "out"))["error"])
        self.quiet("a backup with the name of a link")

    def test_a_source_that_is_a_link(self):
        """An export and a backup look where the sources lie, so that no copy gets among them."""
        self.cli("init", self.config)
        shutil.rmtree(self.base / "help")
        self.link("help")
        out = self.base.parent / f"{self.base.name}-out"
        self.addCleanup(shutil.rmtree, out, True)
        for words in (("export", self.config, out / "all.zip"), ("workspace", "backup", self.config, out / "saved"), ("settings", "pairs", self.config), ("audit", self.config), ("new", self.base / "other", "--documents", self.base / "help", "--dry-run")):
            self.cli(*words, code=2)
            self.quiet(words[0])

    def test_the_list_of_generated_files(self):
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        self.link(f"../{self.base.name}-out/manifest.json")
        self.addCleanup(shutil.rmtree, self.base.parent / f"{self.base.name}-out", True)
        self.cli("report", self.config, "--output", self.base.parent / f"{self.base.name}-out", "--format", "json", code=2)
        self.quiet("a report")

    @unittest.skipUnless(GIT, "needs Git")
    def test_a_repository_that_names_another_computer(self):
        """Git follows such names by itself, in its settings, in its list of further places, and in its links."""
        self.write("repo/docs/a.md", "# A\n")
        root = self.base / "repo"
        for words in (("init", "-q"), ("add", "."), ("commit", "-qm", "x")):
            self.git("repo", *words)
        own, config = root / ".git", (root / ".git/config").read_text(encoding="utf-8")
        other = self.away.path.replace("\\", "\\\\")

        def refused(about: str) -> None:
            git._SEEN.clear()
            with self.subTest(about):
                self.assertRaisesRegex(Incomplete, "names a place on another computer", git.resolve, root / "docs", "HEAD")
                self.quiet(about)
        good = git.resolve(root / "docs", "HEAD")
        with self.subTest("a control: Git itself follows it"):
            (own / "config").write_text(f"{config}[include]\n\tpath = {self.away.address}\n", encoding="utf-8")
            subprocess.run([GIT, "-C", str(root), "rev-parse", "HEAD"], capture_output=True)
            self.assertGreater(self.away.asked(), 0)
        for text in (f"[include]\n\tpath = {self.away.address}\n", f'[include] path = "{other}"\n', f"[core]\n\tattributesFile = {self.away.address}\n", "[include]\n\tpath = more\n",
                     f"[include]\n\tpath = \\\n{self.away.address}\n", f'[include]\n\tpath = "/""{self.away.address[1:]}"\n', f"[core]\n\tworktree = \\\n{self.away.address}\n"):
            (own / "config").write_text(config + text, encoding="utf-8")
            (own / "more").write_text(f"[include]\n\tpath = {self.away.address}\n", encoding="utf-8")
            refused(text)
        (own / "config").write_text(f'{config}[remote "origin"]\n\turl = //server/share/docs.git\n', encoding="utf-8")
        git._SEEN.clear()
        self.assertEqual(git.resolve(root / "docs", "HEAD"), good)  # Nothing is fetched, so this name is never asked.
        (own / "config").write_text(config, encoding="utf-8")
        for name, text in (("commondir", self.away.address), ("objects/info/alternates", self.away.address), ("objects/info/alternates", f'"\\057\\057{self.away.address[2:]}"')):
            self.write(f"repo/.git/{name}", f"{text}\n")
            refused(text)
            (own / name).unlink()
        for name in ("objects/pack/pack-1.idx", "refs/heads/other", "packed-refs"):
            self.link(f"repo/.git/{name}")
            refused(name)
            (own / name).unlink()
        own.rename(self.base / "kept")
        self.write("repo/.git", f"gitdir: {self.away.address}\n")
        refused("the file .git")
        self.write("repo/.git", f"gitdir: {self.base / 'kept'}\n")
        git._SEEN.clear()
        self.assertEqual(git.resolve(root / "docs", "HEAD"), good)


class AccountTests(WindowCase):
    """On Linux everybody can read the command line of a browser, with the address that opens the window."""
    ROWS = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"

    def table(self, *rows: tuple[int, str, int, str, int]) -> Path:
        """Each with its account, its own end and the other end. The system writes an address as a number of this processor."""
        ends = lambda at, port: f"{int.from_bytes(socket.inet_aton(at), sys.byteorder):08X}:{port:04X}"  # noqa: E731
        return self.write("tcp", self.ROWS + "".join(f"   {n}: {ends(a, b)} {ends(c, d)} 01 00000000:00000000 00:00000000 00000000  {account}        0 26761 1 0000000000000000 20 4 30 10 -1\n" for n, (account, a, b, c, d) in enumerate(rows)))

    def test_whose_connection_it_is(self):
        here = "127.0.0.1"
        table = self.table((1000, here, self.port, here, 50123), (1001, here, 50123, here, self.port), (1001, here, 50124, here, 80))
        if sys.byteorder == "little":
            self.assertIn(f"0100007F:{50123:04X} 0100007F:", table.read_text())
        self.assertEqual([server.owner((here, x), (here, self.port), table) for x in (50123, 50124, 50125)], [1001, None, None])
        self.assertIsNone(server.owner((here, 50123), (here, self.port), self.base / "none"))
        self.assertIsNone(server.owner((here, 50123), (here, self.port), self.write("tcp", self.ROWS + "  0: nonsense\n")))

    def test_the_same_number_at_another_address_of_this_computer(self):
        """Somebody else can take the port of the browser at 127.0.0.2, and would pass for its owner."""
        here = "127.0.0.1"
        table = self.table((1000, here, 50123, here, self.port), (1001, "127.0.0.2", 50123, here, self.port))
        self.assertEqual([server.owner((x, 50123), (here, self.port), table) for x in (here, "127.0.0.2")], [1000, 1001])

    def test_what_comes_from_outside_is_handed_on_by_root(self):
        """A browser of Windows reaches a KazProof in the Linux below it through a program of root, and root can read everything anyway."""
        from unittest.mock import patch
        word = self.window.address().partition("once=")[2].partition("&")[0]
        with patch.object(server, "ACCOUNT", 1000), patch.object(server, "owner", lambda caller, here: 0):
            self.assertEqual(self.send("POST", "/api/enter", json.dumps({"once": word}).encode(), X_KazProof_Key=None)[0], 200)

    def test_another_account_does_not_get_the_key(self):
        from unittest.mock import patch
        word = self.window.address().partition("once=")[2].partition("&")[0]
        ask = lambda: self.send("POST", "/api/enter", json.dumps({"once": word}).encode(), X_KazProof_Key=None)  # noqa: E731
        with patch.object(server, "ACCOUNT", 1000), patch.object(server, "owner", lambda caller, here: 1001):
            status, _, data = ask()
            self.assertEqual(status, 403)
            self.assertNotIn(self.window.key.encode(), data)
            self.assertIn(b"another account", data)
        with patch.object(server, "ACCOUNT", 1000), patch.object(server, "owner", lambda caller, here: 1000):
            self.assertEqual(json.loads(ask()[2])["key"], self.window.key)  # The word was not used up by the stranger.

    @unittest.skipUnless(server.TABLE.exists(), "only Linux tells it")
    def test_the_system_knows_whose_connection_it_is(self):
        with socket.create_connection(("127.0.0.1", self.port)) as line:
            self.assertEqual(server.owner(line.getsockname(), ("127.0.0.1", self.port)), os.getuid())


if __name__ == "__main__":
    unittest.main()
