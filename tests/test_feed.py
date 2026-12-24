"""Documents of another system: order, duplicates, deletions, rights and interruptions."""
from __future__ import annotations

from dataclasses import replace
from io import BytesIO
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput, UnsupportedSchema
from kazproof.project import Source
from kazproof.sources import connector
from kazproof.sources.connector import Item, Page, Request
from kazproof.sources.feed import ABSENT, Known, Reading, Stopped, compose, decide
from kazproof.sources.manifest import Entry
from kazproof.storage.feeds import Feed
from kazproof.storage.store import Store
from support.world import World

T0, T1, T2, T3 = (f"2027-03-0{n}T08:00:00Z" for n in (1, 2, 3, 4))


class SyncCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="kazproof-tests-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = self.new("state")
        self.source = self.of("help")
        self.world = World()
        self.told: list[str] = []

    def new(self, name: str) -> Store:
        store = Store.create(self.folder / name, "sample", actor="test")
        self.addCleanup(store.close)
        return store

    def of(self, *scopes: str, **more: object) -> Source:
        return Source("wiki", "feed", Path("."), "publication", scopes=scopes, **more)

    def sync(self, now: str = T1, *, full: bool = False, looks: bool = True, world=None):
        feed = Feed(self.store, "source:wiki")
        reading = Reading(self.source, "en", feed, world or self.world, self.store.blobs.put, now, looks=looks)
        for scope in self.source.scopes:
            reading.read(scope, full)
        self.told, self.counts = reading.told, reading.counts
        return compose(self.source, feed, now)

    def texts(self, manifest) -> dict[str, str]:
        return {e.path: self.store.blobs.get(e.blob).decode() for e in manifest.entries if e.blob}

    def gaps(self, manifest) -> list[tuple[str, str]]:
        return [(g.subject, g.reason) for g in manifest.gaps]


class OrderTests(SyncCase):
    def test_changes_after_a_full_list(self):
        for n in range(7):
            self.world.put(f"d{n}", f"Text {n}")
        first = self.sync()
        self.assertEqual((self.texts(first), first.gaps, len(self.world.asked)), (self.world.visible("help"), (), 3))
        self.world.put("d1", "New text")
        self.world.delete("d2")
        self.world.put("d3", path="moved.md")
        self.world.asked.clear()
        second = self.sync(T2)
        self.assertEqual((self.texts(second), second.gaps), (self.world.visible("help"), ()))
        self.assertEqual([x.ask for x in self.world.asked], ["changes"])
        self.assertNotIn("d2.md", self.texts(second))
        self.assertEqual(self.sync(T3).encode(), second.encode())  # Nothing happened, so it is the same capture.

    def test_repeated_and_delayed_changes(self):
        self.world.put("a", "One")
        self.sync()
        known = Known(4, 10, "present", None, "a.md")
        present = lambda version, **more: Item("a", version, path="a.md", **more)  # noqa: E731
        for item, position, expected in ((present(4), 10, "duplicate"), (present(3), 12, "delayed"), (present(3), 9, "delayed"), (present(5), 11, "changed"), (present(4), 9, "delayed"),
                                         (Item("a", 4, "deleted"), 9, "delayed"), (Item("a", 4, "deleted"), 10, "deleted"), (Item("a", 3, "hidden"), 11, "hidden"), (present(5), 9, "conflict")):
            with self.subTest(item=item, position=position):
                self.assertEqual(decide(known, item, position, None)[0], expected)
        for state in ("deleted", "hidden"):
            gone = Known(4, 10, state, None, "a.md")
            for version, position, expected in ((4, 10, "delayed"), (3, 9, "delayed"), (9, 10, "delayed"), (4, 11, "back"), (1, 11, "back")):
                with self.subTest(state=state, version=version, position=position):
                    self.assertEqual(decide(gone, present(version), position, None)[0], expected)

    def test_two_contents_for_one_version(self):
        self.world.put("a", "One")
        self.sync()
        self.world.documents["a"] = replace(self.world.documents["a"], text="Other")
        self.world.log.append((2, "a", self.world.documents["a"]))
        self.world.position = 2
        found = self.sync(T2)
        self.assertEqual((self.texts(found), self.gaps(found)), ({}, [("a.md", "unavailable")]))
        self.world.put("a", "Third")
        self.assertEqual(self.texts(self.sync(T3)), {"a.md": "Third"})

    def test_single_news_in_an_unusual_order(self):
        shown, item = Known(2, 10, path="a.md"), Item("a", 2, path="a.md")
        self.assertEqual(decide(shown, Item("a", 2, "hidden"), 8, None), ("delayed", shown))  # It could be read again since.
        gone = replace(shown, state="deleted", position=5)
        self.assertEqual(decide(gone, item, 8, None, floor=20), ("delayed", gone))  # Everything until 20 is known, so it was deleted once more.
        self.assertEqual(decide(gone, item, 21, None, floor=20)[0], "back")
        unclear = replace(shown, state="conflict")
        self.assertEqual(decide(unclear, item, 11, None)[1].state, "present")  # What the system says later counts.
        self.assertEqual(decide(unclear, item, 10, None)[1].state, "conflict")

    def test_large_documents_are_not_kept(self):
        self.source = self.of("help", max_file_bytes=20)
        self.world.put("a", "Short")
        self.world.put("b", "This text has more than twenty bytes")
        entries = {e.path: e for e in self.sync().entries}
        self.assertEqual((entries["b.md"].status, entries["b.md"].blob, entries["a.md"].status), ("too_large", None, "captured"))

    def test_two_documents_with_one_path(self):
        self.world.put("a", "One", path="x.md")
        self.world.put("b", "Two", path="x.md")
        found = self.sync()
        self.assertEqual((self.texts(found), found.gaps[0].detail), ({}, "2 documents have this path"))
        self.world.put("b", path="y.md")
        self.assertEqual(self.texts(self.sync(T2)), {"x.md": "One", "y.md": "Two"})

    def test_paths_that_are_swapped(self):
        self.world.put("a", "One")
        self.world.put("b", "Two")
        self.sync()
        self.world.put("a", path="b.md")
        self.world.put("b", path="a.md")
        found = self.sync(T2)
        self.assertEqual((self.texts(found), found.gaps), ({"a.md": "Two", "b.md": "One"}, ()))

    def test_a_document_in_two_scopes(self):
        self.source = self.of("help", "policies")
        self.world.put("a", "One", scopes=("help",))
        self.sync()
        self.world.put("a", scopes=("policies",))  # `help` says that it is gone, `policies` that it is there.
        self.assertEqual(self.texts(self.sync(T2)), {"a.md": "One"})
        self.world.delete("a")
        found = self.sync(T3)
        self.assertEqual((self.texts(found), found.gaps), ({}, ()))


class PartialTests(SyncCase):
    def test_an_interrupted_list_goes_on(self):
        for n in range(9):
            self.world.put(f"d{n}", f"Text {n}")
        self.world.trouble = [None, Stopped("limit")]
        found = self.sync()
        self.assertEqual((len(found.entries), self.gaps(found)), (3, [("*", "incomplete_sync")]))
        self.world.asked.clear()
        found = self.sync(T2)
        self.assertEqual((self.texts(found), found.gaps, len(self.world.asked)), (self.world.visible("help"), (), 3))  # Two pages, and what changed since the list began.

    def test_absence_in_a_part_deletes_nothing(self):
        for n in range(9):
            self.world.put(f"d{n}", f"Text {n}")
        before = self.sync()
        self.world.trouble = [None, None, Stopped("limit")]
        found = self.sync(T2, full=True)
        self.assertEqual([e.path for e in found.entries], [e.path for e in before.entries])
        self.assertEqual(self.gaps(found), [("help", "incomplete_sync")])

    def test_documents_that_move_while_they_are_listed(self):
        """A list that counts places leaves out documents when others move. Nobody would notice a new one, so the list is read again."""
        self.world.stable = False
        for n in range(9):
            self.world.put(f"d{n}", f"Text {n}")
        self.sync()
        steps = iter([lambda: self.world.put("d8", path="a-first.md"), lambda: self.world.delete("d0")])
        self.world.between = lambda: next(steps, lambda: None)()
        self.world.asked.clear()
        found = self.sync(T2, full=True)
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))
        self.assertIn("a-first.md", self.texts(found))
        self.assertEqual([x.ids for x in self.world.asked if x.ask == "content"], [("d5", "d8"), ("d0",)])  # One moved to the front, and the end of another page moved with it.
        self.assertEqual([x.ask for x in self.world.asked].count("full"), 6)
        self.world.between = lambda: self.world.put("d1", path=f"d1-{self.world.position}.md")
        found = self.sync(T3, full=True)
        self.assertEqual((sorted(self.texts(found)), self.gaps(found)), (sorted(self.texts(found)), [("help", "incomplete_sync")]))
        self.assertEqual(len(found.entries), 8)

    def test_a_list_that_goes_on_after_the_last_document(self):
        for n in range(9):
            self.world.put(f"d{n}", f"Text {n}")
        steps = iter([lambda: self.world.put("d0", path="a-first.md"), lambda: self.world.delete("d1"), lambda: self.world.put("d00", "New")])
        self.world.between = lambda: next(steps, lambda: None)()
        found = self.sync()
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))
        self.assertEqual([x.ask for x in self.world.asked], ["full"] * 3 + ["changes"])

    def test_a_list_that_is_older_than_what_is_known(self):
        self.world.put("a", "One")
        self.sync()
        lagging, self.world.log, before = World(), list(self.world.log), self.world.position
        lagging.documents, lagging.position = dict(self.world.documents), before
        self.world.put("b", "Two")
        self.assertEqual(sorted(self.texts(self.sync(T2))), ["a.md", "b.md"])
        self.assertEqual(sorted(self.texts(self.sync(T3, full=True, looks=False, world=lagging))), ["a.md", "b.md"])

    def test_an_expired_cursor(self):
        for n in range(4):
            self.world.put(f"d{n}", f"Text {n}")
        self.sync()
        self.world.delete("d0")
        self.world.oldest = self.world.position
        self.world.trouble = [None, Stopped("limit")]
        found = self.sync(T2)
        self.assertIn("d0.md", self.texts(found))  # Nobody has said yet that it is gone.
        found = self.sync(T3)
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))

    def test_a_system_without_changes(self):
        self.world.changes = False
        for n in range(5):
            self.world.put(f"d{n}", f"Text {n}")
        self.assertEqual(self.sync().gaps, ())
        self.world.delete("d1")
        found = self.sync(T2)
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))
        self.world.between = lambda: self.world.put(f"d{self.world.position}", "New", path="a.md") if len(self.world.asked) % 2 else None
        self.world.asked.clear()
        found = self.sync(T3)  # New documents come before the page that was already read, and nothing tells that.
        self.assertEqual((self.gaps(found)[-1], found.gaps[-1].detail), (("help", "incomplete_sync"), "changes are missing, because the system changed while it was listed, so documents can be missing in the list. The next capture goes on"))
        self.assertEqual(len(self.world.asked), 4)

    def test_waiting(self):
        self.world.put("a", "One")
        self.world.trouble = [Stopped("busy", T2)]
        self.assertEqual(self.gaps(self.sync(T1)), [("*", "incomplete_sync")])
        self.world.asked.clear()
        self.assertEqual((self.gaps(self.sync(T1)), self.world.asked), ([("*", "incomplete_sync")], []))
        self.assertEqual(self.texts(self.sync(T2)), {"a.md": "One"})

    def test_answers_that_do_not_fit(self):
        self.world.put("a", "One")
        for page in (Page("other", "full", None, 1), Page("help", "full", "x", 1), Page("help", "changes", None, 1, resume="c1"), Page("help", "full", None, error="failed", detail="secret")):
            with self.subTest(page=page):
                found = self.sync(world=lambda request, page=page: page)
                self.assertEqual(self.gaps(found), [("*", "incomplete_sync")])
                self.assertEqual(len(self.told), 1)
                self.assertNotIn("secret", found.encode().decode())
        circle = lambda request: Page("help", "full", request.cursor, 1, next="b" if request.cursor == "a" else "a")  # noqa: E731
        self.assertEqual((self.gaps(self.sync(world=circle)), self.told), ([("*", "incomplete_sync")], ["the pages of help go round in a circle"]))

    def test_content_that_comes_later(self):
        self.world.full_content = False
        for n in range(4):
            self.world.put(f"d{n}", f"Text {n}")
        self.world.trouble = [None, Stopped("limit")]
        found = self.sync()
        self.assertEqual({(e.path, e.status) for e in found.entries}, {(f"d{n}.md", "unavailable") for n in range(3)})
        found = self.sync(T2)
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))
        self.world.asked.clear()
        self.sync(T3, full=True)
        self.assertEqual([x.ask for x in self.world.asked], ["full", "full"])  # What did not change is not asked for again.


class PromiseTests(SyncCase):
    """A list of two pages that leaves out the document b, which was there before."""

    def listed(self, first: dict[str, object], last: dict[str, object], positions: tuple[int, int] = (10, 10)) -> str:
        store, asked = self.new(f"state-{len(list(self.folder.iterdir()))}"), []
        self.store = store
        a, b = (Item(x, 1, path=f"{x}.md", text=x) for x in "ab")
        self.sync(world=lambda q: Page(q.scope, q.ask, q.cursor, 1, (a, b), resume="r1"), looks=False)

        def ask(q: Request) -> Page:
            asked.append(q.ask)
            if q.ask == "changes":
                return Page(q.scope, q.ask, q.cursor, positions[1], resume="r3")
            return Page(q.scope, q.ask, q.cursor, positions[1], (), resume="r2", **last) if q.cursor else Page(q.scope, q.ask, q.cursor, positions[0], (a,), next="n", **first)
        self.manifest = self.sync(T2, full=True, world=ask, looks=False)
        self.asked = asked
        return next(known.state for _, ident, known in Feed(store, "source:wiki").rows() if ident == "b")

    def test_every_page_has_to_promise_that_hidden_documents_are_named(self):
        yes, no = {"names_hidden": True}, {}
        self.assertEqual([self.listed(*x) for x in ((yes, yes), (yes, no), (no, yes), (no, no))], ["deleted", "hidden", "hidden", "hidden"])

    def test_a_list_that_moved_proves_no_deletion(self):
        whole = {"names_hidden": True, "stable": True}
        self.assertEqual(self.listed(whole, whole, (10, 12)), "hidden")
        self.assertIn("changes", self.asked)

    def test_every_page_has_to_promise_that_the_list_is_stable(self):
        yes, no = {"stable": True}, {}
        found = []
        for first, last in ((yes, yes), (yes, no), (no, yes)):
            self.listed(first, last, (10, 12))
            found.append("the system changed while it was listed" in str(self.manifest.gaps))
            self.assertEqual(self.told, [])  # A second list may have the same cursors as the first one.
        self.assertEqual(found, [False, True, True])

    def test_a_page_that_is_older_than_the_one_before_it(self):
        self.listed({}, {}, (10, 9))
        self.assertIn(("help", "incomplete_sync"), self.gaps(self.manifest))
        self.assertEqual(self.told, ["a page of help is older than the one before it"])


class RightsTests(SyncCase):
    def test_a_document_that_may_no_longer_be_read(self):
        self.world.put("open", "Open")
        self.world.put("secret", "Salaries", path="salaries.md")
        self.sync()
        self.world.hide("secret")
        found = self.sync(T2)
        self.assertEqual((self.texts(found), self.gaps(found)), ({"open.md": "Open"}, [("wiki", "withheld")]))
        self.assertNotIn("salaries", found.encode().decode())
        self.world.show("secret")
        found = self.sync(T3)
        self.assertEqual((self.texts(found), found.gaps), (self.world.visible("help"), ()))
        self.source = self.of("help", accept_hidden=True)
        self.world.hide("secret")
        self.assertEqual(self.sync(T3).gaps, ())

    def test_a_late_page_brings_nothing_back(self):
        self.world.put("secret", "Salaries")
        self.sync()
        self.world.hide("secret")
        self.sync(T2)
        late = Page("help", "changes", "c2", 9, (Item("secret", 2, path="secret.md", text="New salaries", position=1),), resume="c9")
        found = self.sync(T3, world=lambda request: late)
        self.assertEqual(found.entries, ())
        self.assertFalse(self.store.blobs.has(__import__("hashlib").sha256(b"New salaries").hexdigest()))

    def test_absence_without_a_word_is_no_deletion(self):
        self.world.put("a", "One")
        self.world.put("b", "Two")
        self.sync(looks=False)
        self.world.hide("b")
        found = self.sync(T2, full=True, looks=False)
        self.assertEqual((self.texts(found), self.gaps(found)), ({"a.md": "One"}, [("wiki", "withheld")]))
        self.world.names_hidden = True
        self.world.show("b")
        self.sync(T2, full=True, looks=False)
        self.world.delete("b")
        found = self.sync(T3, full=True, looks=False)
        self.assertEqual((self.texts(found), found.gaps), ({"a.md": "One"}, ()))

    def test_a_scope_that_may_no_longer_be_read(self):
        self.source = self.of("help", "policies")
        self.world.put("a", "One")
        self.world.put("b", "Two", scopes=("policies",))
        self.world.put("c", "Three", scopes=("help", "policies"))
        self.sync()
        self.world.denied.add("policies")
        found = self.sync(T2)
        self.assertEqual((self.texts(found), self.gaps(found)), ({"a.md": "One", "c.md": "Three"}, [("policies", "denied"), ("wiki", "withheld")]))
        self.world.denied.clear()
        self.world.hide("b")
        self.world.trouble = [None, Stopped("limit")]  # It is only open again when it was read to its end.
        self.assertEqual(sorted(self.texts(self.sync(T3))), ["a.md", "c.md"])
        found = self.sync(T3)
        self.assertEqual((sorted(self.texts(found)), self.gaps(found)), (["a.md", "c.md"], [("wiki", "withheld")]))

    def test_a_path_that_a_hidden_document_had(self):
        self.world.put("a", "One", path="x.md")
        self.sync()
        self.world.hide("a")
        self.world.put("b", "Two", path="x.md")
        found = self.sync(T2)
        self.assertEqual((self.texts(found), found.gaps[1].detail), ({}, "another document had this path before"))

    def test_who_may_read_a_document(self):
        self.world.put("a", "One", readers=("staff",))
        self.assertEqual(self.sync().entries[0].readers, ("staff",))
        self.world.put("a", readers=("staff", "partners"))
        self.assertEqual(self.sync(T2).entries[0].readers, ("staff", "partners"))


class HiddenTests(SyncCase):
    def state(self, ident: str = "a") -> dict[str, str]:
        return {scope: known.state for scope, i, known in Feed(self.store, "source:wiki").rows() if i == ident}

    def test_leaving_an_area_is_no_news_about_who_may_read(self):
        """It was hidden in one area, and now it stands readable in another one. That the first one lost it later does not hide it again."""
        self.source = self.of("help", "policies")
        self.world.put("a", "One", scopes=("policies",))
        self.sync()
        self.world.hide("a")
        self.sync()
        self.assertEqual(self.state(), {"policies": "hidden"})
        self.world.put("a", scopes=("help",), state="present")
        self.world.put("b", "Two", scopes=("policies",))
        found = self.sync(T2, full=True)
        self.assertEqual((self.state(), self.texts(found), found.gaps), ({"help": "present", "policies": "gone"}, {"a.md": "One", "b.md": "Two"}, ()))

    def test_a_hidden_document_that_another_area_still_shows(self):
        """The other area was not asked since then, so its word is older."""
        self.source = self.of("help", "policies")
        self.world.put("a", "One", scopes=("help", "policies"))
        self.sync()
        self.world.hide("a")
        self.world.trouble = [Stopped("limit")]
        found = self.sync(T2)
        self.assertEqual((self.state(), self.texts(found)), ({"help": "present", "policies": "hidden"}, {}))
        self.world.delete("a")
        self.world.trouble = [Stopped("limit")]
        found = self.sync(T2)
        self.assertEqual((self.state(), self.texts(found)), ({"help": "present", "policies": "gone"}, {}))

    def test_news_in_the_wrong_order(self):
        entry = Entry(path="a.md", status="captured", blob="a" * 64, size=1, language="en")
        shown = Known(1, 5, entry=entry, path="a.md")
        hidden, deleted = Item("a", 1, "hidden"), Item("a", 1, "deleted")
        ends = []
        for first, second in (((hidden, 8), (deleted, 10)), ((deleted, 10), (hidden, 8))):
            known = shown
            for item, position in (first, second):
                _, known = decide(known, item, position, None)
            ends.append((known.state, known.position, known.unread, known.path))
        self.assertEqual(ends, [("gone", 10, 8, "a.md")] * 2)
        self.assertEqual(decide(replace(shown, position=9), hidden, 8, None)[1].state, "present")  # It was readable again at 9.
        self.assertEqual(decide(shown, deleted, 10, None)[1].state, "deleted")


class RandomTests(SyncCase):
    SEEDS = range(16)

    def test_any_order_of_events_ends_in_the_truth(self):
        """Changes, repeats, delays, interruptions and lists at any moment. What a capture holds was true at some time, and in the end it is the state of the system."""
        for seed in self.SEEDS:
            with self.subTest(seed=seed):
                chance = random.Random(seed)
                self.source, self.store = self.of("help", "policies"), self.new(f"state-{seed}")
                self.world = world = World(size=chance.randint(1, 4), full_content=chance.random() < 0.5, names_hidden=chance.random() < 0.5, stable=chance.random() < 0.7)
                world.noise = chance

                def happen():
                    ident = f"d{chance.randrange(8)}"
                    what = chance.randrange(7)
                    if ident not in world.documents or what < 2:
                        world.put(ident, f"Text {chance.randrange(1000)}", **({} if ident in world.documents else {"scopes": chance.choice((("help",), ("policies",), ("help", "policies")))}))
                    elif what == 2:
                        world.put(ident, scopes=chance.choice((("help",), ("policies",), ("help", "policies"))))
                    elif what == 3:
                        world.put(ident, path=f"{ident}-{chance.randrange(3)}.md")
                    elif what == 4:
                        world.hide(ident)
                    else:
                        world.delete(ident) if what == 5 else world.show(ident)
                world.between = lambda: happen() if chance.random() < 0.4 else None
                for _ in range(12):
                    for _ in range(chance.randrange(4)):
                        happen()
                    if chance.random() < 0.3:
                        world.trouble = [None] * chance.randrange(4) + [Stopped("limit")]
                    if chance.random() < 0.1:
                        world.oldest = world.position
                    before, began = dict(world.documents), world.position
                    found = self.sync(T1, full=chance.random() < 0.2)
                    texts = self.texts(found)
                    self.assertLessEqual(set(texts.items()), {(d.path, d.text) for _, _, d in world.log if d.state == "present"})
                    if not any(g.reason == "incomplete_sync" for g in found.gaps):
                        steady = [d for d in before.values() if not any(i == d.id and p > began for p, i, _ in world.log)]
                        wrong = [d.id for d in steady if (d.path in texts) != (d.state == "present")]
                        self.assertEqual(wrong, [], [x for x in world.log if x[1] in wrong] + [x for x in Feed(self.store, "source:wiki").rows() if x[1] in wrong])
                world.trouble, world.between = [], lambda: None
                found = self.sync(T2)
                self.assertEqual(self.texts(found), world.visible("help", "policies"))
                self.assertEqual({g.reason for g in found.gaps} - {"withheld"}, set())
                known = {i: d.state for i, d in world.documents.items()}
                rows = {i: k.state for _, i, k in Feed(self.store, "source:wiki").rows() if k.state not in ABSENT}
                self.assertEqual({i for i, s in rows.items() if s == "hidden"}, {i for i in rows if known[i] == "hidden"})
                self.assertEqual("withheld" in {g.reason for g in found.gaps}, "hidden" in rows.values())  # One that was never known cannot be missed.


class FormatTests(unittest.TestCase):
    def test_a_connector_in_python(self):
        world = World()
        world.put("a", "نص One")
        out = BytesIO()
        connector.serve(world, BytesIO(connector.write_request(Request("help", "full"))), out)
        page = connector.read_page(out.getvalue())
        self.assertEqual((page.items[0].content(), page.resume), ("نص One".encode(), "c1"))
        self.assertNotIn(b"null", out.getvalue())
        with self.assertRaisesRegex(InvalidInput, "answers another request"):
            connector.serve(lambda request: Page("other", "full", position=1), BytesIO(connector.write_request(Request("help", "full"))), BytesIO())

    def test_what_is_refused(self):
        head = '{"format": "kazproof.connector-page", "schema": 1, "scope": "help", "ask": "full", "position": 5'
        for text, said in (("[]", "has not the format"), ("{", "not valid JSON"), (head.replace("page\"", "request\"") + "}", "has not the format"), (head + ', "extra": 1}', "unknown field"),
                           (head + ', "items": [{"id": "a", "version": 1}]}', "needs a path"), (head + ', "items": [{"id": "a", "version": 1, "state": "hidden", "path": "a.md"}]}', "not with its path"),
                           (head + ', "items": [{"id": "a", "version": 1, "path": "../a.md"}]}', "relative path"), (head + ', "items": [{"id": "a", "version": 1, "path": "a.md", "position": 6}]}', "newer than its page"),
                           (head + ', "items": [{"id": "a", "version": 1, "path": "a.md", "text": "x", "base64": "eA=="}]}', "either text or base64"), (head + ', "next": "a", "resume": "b"}', "either next or resume"),
                           (head.replace("full", "changes") + "}", "needs resume"), (head.replace(', "position": 5', "") + "}", "needs its position"), (head + ', "error": "busy", "next": "a"}', "holds nothing else"),
                           (head + f', "next": "{"x" * 5000}"' + "}", "at most 4096"), (head + f', "items": [{{"id": "a", "version": {2 ** 63}, "path": "a.md"}}]}}', "too large")):
            with self.subTest(said), self.assertRaisesRegex(InvalidInput, said):
                connector.read_page(text.encode())
        with self.assertRaises(UnsupportedSchema):
            connector.read_page(head.replace('"schema": 1', '"schema": 2').encode() + b"}")
        with self.assertRaisesRegex(InvalidInput, "no base64"):
            Item("a", 1, path="a.md", base64="?").content()


if __name__ == "__main__":
    unittest.main()
