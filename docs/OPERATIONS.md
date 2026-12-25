# Keep an audit running

[هذا الدليل بالعربية](OPERATIONS.ar.md)

An audit that is repeated every day needs a little care: somebody starts it, keeps a copy of what it knows, notices when an exception is over, and closes a source for people who leave. This page plays one month of that. At the end it says how large a collection may be and what is not solved.

The example is the invented parcel service of [Work in a team](TEAM.md). Everything here is run by `tests/test_walkthrough.py`, with the calendar set to the days that are named, so the output below is the real one. [Install KazProof](FIRST-STEPS.md#1-install) first, so that the command `kazproof` exists. To save a project and bring it back without commands, use [the window](WINDOW.md#care-of-the-project).

```sh
cp -r examples/team sample
cd sample
```

<!-- 2027-07-01 -->

On 1 July the workspace is made and evaluated for the first time.

```console
$ kazproof init project.toml
Created workspace for sample-parcels. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
policy  changed  1 file  complete  content:0ef652df616e99d2
product  changed  1 file  complete  content:8a5019fd8d2815ab
help  changed  2 files  complete  content:c36305d56617d90b
drafts  changed  1 file  complete  content:4808a26dbf9b6986

$ kazproof claims project.toml claims.toml
1 claim, 1 occurrence, 1 selector, 4 revisions written

$ kazproof compare project.toml
terms  2 conflict
  2 statements without a governing one, 0 governing without a page

conflict  Customers can return a parcel within 30 days.  (policy/terms-2027.md:3)
  help/returns.md:3  Customers can return a parcel within 14 days.  comparison:160c9fe858198346bed14733
    value: at most 14 days, governing: at most 30 days
conflict  A lost parcel is refunded within 10 days.  (policy/terms-2027.md:5)
  drafts/terms-2028.md:3  A lost parcel is refunded within 5 days.  comparison:fc94230625ad9e543b28a44b
    value: at most 5 days, governing: at most 10 days

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                     1
open findings                    1  (docs 1)
not linked                       1
statements waiting for a person  0
points to review in documents    2  (conflict 2)
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

One page promises 90 days, and the product keeps the position of a parcel for 60. The page is rewritten in July anyway, so Rita accepts the mistake until 1 August. `next` names the cause that the command needs.

```console
$ kazproof review triage project.toml cause:6e7c2247a93a6462fe6f48ab --status accepted --until 2027-08-01T00:00:00Z --reason "The page is rewritten in July" --actor rita
accepted  Medium  docs  The position of a parcel is kept for 90 days.
```

## 1. Repeat it every day

KazProof starts nothing by itself. Let the scheduler of your system run this command, for example each morning:

```console
$ kazproof watch project.toml --as-of now
No change since the evaluation at 2027-07-01T00:00:00Z.
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 0 open findings, 2 points to review in documents
```

**`--as-of now` matters.** The time in `project.toml` is fixed, so that everybody gets the same result from the same files. Without `--as-of now` no time passes: no exception ends, and no policy takes effect.

The scheduler can act on the exit code.

| Code | What it means | What to do |
| --- | --- | --- |
| 0 | Nothing needs attention that did not before | Nothing |
| 1 | Something is wrong now, not proven any more, new, or an exception is over | Look at `kazproof inbox project.toml` |
| 2 | The command was refused, for example because a file of the project is wrong, another command is still writing, the disk is full or the state is damaged or read-only | Read the message |
| 3 | Something could not be read or is not proven. This outweighs 1 | The lines that begin with `Incomplete` name what could not be read, the first ten of them, and `--json` has all. Nothing of it is ever called right |
| 4 | A defect of KazProof | Keep the message and report it |
| 130 | The run was ended | Start it again. It goes on where it was |

If the computer stops in the middle, the next run finds the last completed step. Only one command writes at a time. A second one waits up to five seconds at each step, and it is refused when it comes to work that the first one is doing. So start one after the other. Commands that only read, such as `report` or `workspace check`, can run beside them. They see one state from beginning to end, and a command that wants to write meanwhile waits for them, five minutes at most.

`kazproof status project.toml` tells at any time where the project stands: when the last check ended, what waits for a person, what changed since the check before it, what was not read, and what to do next. With `--now` it also looks at the files as they are now and names the ones that differ. It stores nothing. If a source lies outside of the project, name the file that permits it with `--permissions`.

`kazproof documents project.toml` lists the files with what became of each. `--state refused` shows only the ones that could not be read, with the reason, and `--state open` only the ones where something waits for a person. `--find` looks for words in the path. It shows 50 files. `--limit` changes that number up to 500, and `--skip` leaves out the files before them.

In a window, a command that takes longer than ten seconds tells from time to time how long it has been working, what it stored last, and what it does now with how much of that is done. A scheduler and other programs never get these lines.

## 2. Save it, and bring it back

The folder `.kazproof` holds every captured document, every decision and the whole history. Nobody can make that again from the documents alone, because decisions of people are in it. Save it after days on which somebody decided something.

```console
$ kazproof workspace backup project.toml ../saved
Saved 12 events and 9 content files.
```

The copy is complete and checked, or it is not written at all. It needs a new folder every time. It holds everything that the state holds, so protect it in the same way. If the permission file cannot be read, the copy is written all the same, but nobody can look whether it lies among documents outside of the project. The console and the window say so, and `unlooked` in `--json` has the reason.

Now the disk fails. The example moves the state away for that.

```console
$ mv .kazproof lost

$ kazproof workspace restore project.toml ../saved
Restored and verified 12 events.

$ kazproof workspace check project.toml --saved ../saved
Problems    0
Events      12
binding     1
claim       6
comparison  2
coverage    4
decision    1
evidence    1
finding     1
occurrence  6
selector    1
snapshot    4
source      4

$ kazproof watch project.toml --as-of now
No change since the evaluation at 2027-07-01T09:00:00Z.
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 0 open findings, 2 points to review in documents
```

Nothing has to be read or decided again. The same works on another computer: copy the folder of the project and the saved folder there, and run `workspace restore`.

If only one part is damaged, `workspace check` names it, and there is often a smaller way than going back to the last copy:

| What the check says | What helps |
| --- | --- |
| `content 0d6e… was altered on disk` or `missing content 0d6e…` | `kazproof workspace repair project.toml ../saved` brings the files back from a saved copy. The name of a file is the digest of what it holds, so nothing wrong can come in that way. Decisions made since then stay |
| `the lookup index differs from history` | `kazproof workspace rebuild project.toml` |
| `claim:…@1` is damaged, an event does not match, or `the workspace database is damaged` | The history itself is damaged. `kazproof workspace restore project.toml ../saved --aside` puts the last copy in its place and keeps the damaged state beside it. The check still looks at everything that can be read, so it can name more than one place |
| With `--saved`: the copy ends later, or an event is another one | Somebody put an older state back, or wrote the history anew. The copy is the better one |

After a new version of KazProof, a command can ask for `kazproof workspace upgrade project.toml`. It keeps the old database in `.kazproof/backups`, so the older version can still be used with it.

These commands help before and after such a day:

| Command | What it tells or does |
| --- | --- |
| `kazproof workspace status project.toml` | Whether the state can be used, its format and size, the last change, and what can be removed. It answers for a damaged or older state too |
| `kazproof workspace saved project.toml ../saved` | What a saved copy holds, whether it is complete, and how much came later here |
| `kazproof workspace swap project.toml .kazproof-before-restore-1` | Puts a state back that made room for another one. The present one is kept in the same way |
| `kazproof workspace tidy project.toml NAME` | Removes what `status` names: former states, old databases from before an upgrade, copies for others, and folders that a stopped computer left half finished. Nothing else has a name there. This cannot be undone. As long as the present state is missing or damaged, former states and old databases stay |
| `kazproof init project.toml --aside` | Begins with an empty state if there is no saved copy. The damaged one is kept |
| `kazproof history project.toml` | Every stored change with its person, time and reason, the newest first. With a number it shows what one change wrote. `kazproof runs project.toml ID` does this for a run |

What a program left half finished because somebody ended it by force, KazProof removes by itself: the window at its next start, and the console as soon as it works in the same place again. It only takes files and folders with the names that it gives itself, such as `.kazproof-tmp-…`, `.kazproof-backup-…` and `kazproof-window-…`. As long as the program that made them runs, they stay. If this computer cannot tell whether it runs, for example for work of another computer on a shared drive, they stay for a day. It tells this by a small file `kazproof-alive-…` among the temporary files of your account, which names the folders where a backup or a restore is at work. The file goes with the program, or a day after a program that was ended by force.

## 3. What ends by itself

<!-- 2027-08-02 -->

A month later the page still says 90 days. The daily run says so again and ends with 1.

```console
$ kazproof watch project.toml --as-of now
Compared with the evaluation at 2027-07-01T09:00:00Z, now at 2027-08-02T09:00:00Z

Direct effects: 0 of 0 rechecked answers

Over: 1 exception or delay
  open again  Medium  for docs  The position of a parcel is kept for 90 days.
    It was accepted until 2027-08-01. The page is rewritten in July
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 1 open finding (docs 1), 2 points to review in documents

$ kazproof inbox project.toml --owner writers
2 pieces of work for writers

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME
```

| What ends | When | What happens |
| --- | --- | --- |
| An accepted or deferred finding | At `--until`, or earlier if its evidence changes | It is open again. The run tells it once |
| An approval | At its `--until`, or as soon as there is a newer one | Reports, `baseline list` and the dashboard say that it is over |
| A policy or a statement with a date | At its date | The statements that depend on it are evaluated again |
| A recorded test | After `max_age_days` of the project | It proves nothing any more, and the answers that rest on it are open |
| A permission for a site, a connector or a model | At `until` in the permission file | The command is refused, and no connection is opened |
| A copy that was made for `--as` | 30 days after its last use | It is removed with the next one that is made |

An end needs a run to be noticed. If nobody runs `watch`, nothing opens again.

## 4. When somebody may not read a source any more

Mona may read the drafts, and one of them contradicts the policy.

```console
$ kazproof inbox project.toml --as mona
Only what may be read by mona
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-07-01, 32 days  (comparison 1)
  comparison  since 2027-07-01, 32 days  comparison:fc94230625ad9e543b28a44b
    A lost parcel is refunded within 5 days.
    drafts/terms-2028.md:3
    kazproof review accept project.toml comparison:fc94230625ad9e543b28a44b --reason REASON --actor NAME
```

Mona changes to another team, so the name is taken out.

```diff
--- project.toml
-readers = ["legal", "mona"]
+readers = ["legal"]
```

```console
$ kazproof access project.toml mona
drafts   closed
help     open
policy   open
product  open
No source or document names mona as a reader, so mona sees what everybody may read
Copy for mona  made 2027-08-02T09:00:00Z

$ kazproof inbox project.toml --as mona
Only what may be read by mona
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-08-02, 0 days  (comparison 1)
  comparison  since 2027-08-02, 0 days  comparison:961eed2b459f18719c45a243
    A lost parcel is refunded within 10 days.
    policy/terms-2027.md:5
    kazproof review dismiss project.toml comparison:961eed2b459f18719c45a243 --reason REASON --actor NAME
```

The sentence about lost parcels is listed now because, for Mona, no page repeats it any more. The next result for Mona holds nothing from the drafts, also nothing that was found while they could still be read, and its numbers do not tell that something is missing. Two things are left to you:

- **Files that were handed over.** Pages and reports that were written before stay as they are. Remove them where they lie.
- **The state itself.** Whoever can open `.kazproof` or a saved copy can read everything. Close these folders with the rights of your system.

If another system says that a document may not be read any more, its [connector](CONNECTORS.md) tells KazProof, and everything that rests on the document is withheld for everybody with the next capture.

## 5. How large a collection can be

These sizes were measured, on one computer with Windows 11, 32 processors and a fast disk, while other programs ran. Documents are made up: nine of ten are internal rules, one of ten is a published help page, some of them Arabic, with six rules each. The numbers are for one command and in seconds.

| | 1,000 documents | 10,000 documents | 55,000 documents |
| --- | ---: | ---: | ---: |
| `snapshot`, the first time | 13 | 73 | 554 |
| `extract`, the first time | 12 | 178 | 1,490 |
| `compare`, the first time | 14 | 248 | 1,456 |
| `audit`, the first time | 5 | 46 | 322 |
| `watch`, nothing changed | 2 | 13 | 101 |
| `watch`, one sentence changed | 14 | 232 | 1,011 |
| `watch`, one of sixteen documents changed | 15 | 271 | 1,222 |
| `next` | 2 | 7 | 51 |
| `dashboard` | 3 | 29 | 160 |
| Most memory that a command needed, in MB | 144 | 752 | 2,987 |
| Size of `.kazproof` after the first audit, in MB | 24 | 243 | 1,329 |
| Size of `.kazproof` at the end, in MB | 51 | 509 | 2,782 |

At every size a command was also ended by force and continued. The result was the same as that of a new workspace every time.

- **Much of the space at the end is a copy** for the reader that was named with `--as`.
- **A check repeats only what something changed.** The files are read each time, because only their content tells whether they are the same. Two pages in two languages are compared again if one of them changed, a file that they lead to, their earlier words, the list of files, the words or rules of the project, or the release of KazProof. A site is compared again as a whole. Statements are compared again if one of them changed or was not found any more, a rule, a word of the project, or if a statement begins or ends between the two days. `kazproof watch project.toml --full` compares all pages and evaluates everything again, whatever is known.

- **A changed sentence repeats the whole comparison between documents.** Which sentences belong together depends on how rare their words are in the whole collection. If this takes too long, split the collection into projects whose documents have nothing to say about each other, or leave `compare` out of the daily run and do it at night.
- **Nothing is said about other sizes.** Measure your own before you promise anything: `python tools/scale.py --internal 900 --published 100 --folder ../large` in a checkout makes such a collection, runs everything on it and prints this table. The repository keeps all numbers and the method in `handoff/PERFORMANCE_REPORT.md`.

## 6. What is not solved

- **One computer, one writer.** There is no service, no queue of jobs and no lock over a network. Do not put `.kazproof` on a drive that several computers write to.
- **Nobody is told by itself.** KazProof sends no message. The exit code and the inbox are what a scheduler or a person can use.
- **A saved copy is always a whole one.** It grows with the state, and old ones are not removed for you.
- **Nothing is ever forgotten.** The history only grows. There is no command that removes old captures, and a document that has to be erased for legal reasons needs a new workspace without it.
- **The history is a chain, not a signature.** Changes and gaps are found. Somebody who can write to the state could build all of it anew. `workspace check --saved` finds that too, as long as nobody could also write to the saved copy.
