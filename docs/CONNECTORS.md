# Check documents that lie in another system

[هذا الدليل بالعربية](CONNECTORS.ar.md)

A help center, a wiki or a drive does not lie in a folder. Its pages change at any time, move, get other rights and disappear, and nobody tells the checker. A source of the kind `feed` gets such documents through a **connector**: a small program of yours that hands them over page by page. This page shows one, how to try it, and what happens when a document changes or may no longer be read.

KazProof brings no connector for a real product and contacts none. You decide which program runs and what it may read. The example is an invented wiki in a file. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

```sh
cp -r examples/connected sample
cd sample
```

The folder `wiki` plays the other system. Move it away, for example to `/home/kim/wiki`. A connector runs with your rights, so it must not lie in a project that others can change.

## 1. Name the source

```toml
[[sources]]
id = "wiki"
kind = "feed"
scopes = ["help"]
role = "publication"
```

A **scope** is a part of the other system that is read as a whole, such as a space, a folder or a category. What it is called is a matter between you and the connector.

```console
$ kazproof init project.toml
Created workspace for connected-help. No source was read. Continue with kazproof snapshot.
```

A project file can name a source, and it can never start a program. That needs a permission file outside of the project.

## 2. Allow the connector and try it

```toml
# ../allowed.toml
schema = 1
project = "connected-help"

[[connection]]
name = "wiki-reader"
source = "wiki"
scopes = ["help"]
until = "2027-12-31"
command = ["/usr/bin/python3", "/home/kim/wiki/connector.py", "/home/kim/wiki/pages.json"]
```

Try every new connector before you trust it. The check asks what a capture would ask as well, and it stores nothing.

```console
$ kazproof connector check project.toml wiki --permissions ../allowed.toml
help
  ok          the list of all documents ends, and every page answers its request
  ok          lists and single documents tell what is true now, and not when something changed last
  ok          no page holds more documents than were asked for
  ok          the position of lists and single documents never falls, and neither does the one of changes on their way to the last page
  ok          one version of a document always has the same content
  ok          every path belongs to one document
  ok          a second list with smaller pages names the same documents
  ok          single documents can be asked for, and their content is the same as in the list
  ok          a document that does not exist is left out, or called deleted or hidden
  ok          the changes since the list end, and asking again gives the same ones
  ok          a cursor that is not known is called expired
No rule was broken, 10 requests. Nothing was recorded.
```

A rule that failed gives exit code 1. Do not use such a connector: it can miss a change, call a document deleted that still exists, or never end.

## 3. Get the documents

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
wiki  changed  3 files  complete  content:9ed87684b6be9c58
product  changed  1 file  complete  content:aa2d6aca8ff88465

$ kazproof claims project.toml claims.toml
2 claims, 2 occurrences, 2 selectors, 8 revisions written

$ kazproof audit project.toml --permissions ../allowed.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        2
open findings                    0
not linked                       0
statements waiting for a person  0
```

From now on only changes are asked for. Somebody edits a page of the wiki.

```diff
--- /home/kim/wiki/pages.json
- "position": 3,
- "log": [
+ "position": 4,
+ "log": [
+  {"position": 4, "id": "page-101", "version": 2, "state": "present", "path": "keep.md", "text": "# Keep records\n\nRecords are kept for 14 days.\n"},
```

```console
$ kazproof watch project.toml --permissions ../allowed.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  wiki  1 passage modified

Direct effects: 1 of 1 rechecked answer
lost its place  Medium  Records are kept for 30 days.
    wiki/keep.md:3  en
  behavior: was supported. the statement is no longer in keep.md
  because of wiki/keep.md

Not covered: 1
  wiki/keep.md:3  text without a recorded statement  Keep records
Standing: 2 supported, 1 statement waiting for a person, 0 open findings
```

The place of the statement is found again by its words or by a claims file, as for every other source. Statements about pages that did not change keep their answers.

## 4. When a document may no longer be read

The rights of a page change in the other system, and the connector says so.

```diff
--- /home/kim/wiki/pages.json
- "position": 4,
- "log": [
+ "position": 5,
+ "log": [
+  {"position": 5, "id": "page-101", "version": 2, "state": "hidden"},
```

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
wiki  changed  2 files  partial  content:dddcfb467e65a9a3
  not inspected: wiki (withheld) some documents may not be read, and nothing that rests on them is shown
product  unchanged  1 file  complete  content:aa2d6aca8ff88465

$ kazproof statements project.toml
1 statement

wiki/share.md
  3  checkable  A list can be shared with 5 people.
      claim:sharing  1 piece of evidence

$ kazproof connector status project.toml
wiki  2 documents  some may not be read
  help  current  known until 2027-07-01T09:00:00Z  listed 2027-07-01T09:00:00Z
```

The page is not called deleted, because nobody can tell. Everything that rests on it is withheld at once: its text, the statements, answers and findings, the older captures, and also counts that would tell how much it was. The results only say that something is missing. The next `audit` evaluates what is left.

Nothing is lost. If the page may be read again, everything comes back with its history.

```diff
--- /home/kim/wiki/pages.json
- "position": 5,
- "log": [
+ "position": 6,
+ "log": [
+  {"position": 6, "id": "page-101", "version": 3, "state": "present", "path": "keep.md", "text": "# Keep records\n\nRecords are kept for 30 days.\n"},
```

```console
$ kazproof watch project.toml --permissions ../allowed.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  wiki  1 passage modified

Direct effects: 1 of 1 rechecked answer
now supported  Medium  Records are kept for 30 days.
    wiki/keep.md:3  en
  behavior: gone → supported.
  because its place was missing before this source changed
Standing: 2 supported, 0 statements waiting for a person, 0 open findings
```

Withheld records are still stored on your computer. This keeps them out of answers and reports, not away from somebody who can open the files of the workspace. Reports that you made before stay where they are. While something is withheld, a baseline cannot be approved and an export for others is refused, because nobody could check all of it.

A document can also stay readable for some people only. The connector names them in `readers`, and [results for others](TEAM.md) leave the document out for everybody else.

## Rules that every capture follows

- **An older version never replaces a newer one**, in whatever order pages arrive. A page that comes twice changes nothing.
- **A document is only deleted if the system says so.** One that is missing in a whole list is asked for by itself. If the connector has no word about it, it counts as withheld.
- **An unfinished list says nothing about what is missing in it.** What was read is kept, and the next capture goes on where this one stopped.
- **A document that moves keeps its identity.** Its ID stays the same, so a new path or another scope is no deletion.
- **Trouble is told and never hidden.** Without an answer the last documents stay, the result is incomplete, and `connector status` names the reason. A page in the folder that cannot be read is trouble too, because it can hold the news that a document was withdrawn.

## Write a connector

KazProof starts the program once for each request, in an empty folder. It writes one JSON object to its input and reads one from its output. An exit code other than 0 is a failure, and what the program writes to its error output is shown to you. It is never stored.

```json
{"format": "kazproof.connector-request", "schema": 1, "scope": "help", "ask": "full", "limit": 500}
```

| `ask` | The program answers with |
| --- | --- |
| `full` | Every document of the scope that may be read. The last page says in `resume` where the changes since the beginning of this list start |
| `changes` | What happened since `cursor`, also deletions and lost rights. The last page has a new `resume` |
| `content` | The documents with these `ids` as they are now |

```json
{"format": "kazproof.connector-page", "schema": 1, "scope": "help", "ask": "full", "position": 3, "stable": true, "resume": "since-3",
 "items": [{"id": "page-101", "version": 1, "path": "keep.md", "text": "Records are kept for 30 days.\n"}]}
```

Four things decide whether it can be trusted:

1. **`position` is a number that rises with everything that happens in the system**, such as the number of its last change or a time in milliseconds. It is the same for all scopes. Lists and single documents speak about now. Only changes name the position at which each of them happened.
2. **`version` rises with every change of a text**, and one version always has the same text.
3. **A lost cursor is `expired`.** An empty page instead would hide every change since then.
4. **Rights are part of the answer.** A page that may no longer be read is `hidden`, and a scope is `denied`. If your system cannot tell a deleted page from a hidden one, say `hidden`.

Two promises are optional, and `connector check` cannot try them. `stable` says that a list names every document that did not change while it was read. One that continues after the last ID does, one that counts places does not. `names_hidden` says that lists also name what may not be read, so that everything else was deleted.

A program that cannot tell changes leaves `resume` out. Then every capture reads the whole list. [The formats](FORMATS.md#connected-systems) describe every field, the limits of a permission, secrets for the program and folders with exported pages, which need no program at all.
