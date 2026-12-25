# Measurements

How long KazProof needs, how much memory and space it takes, and how often its answers about large collections are right. Every number was measured. **Nothing here is a promise for other computers, other documents or other sizes.**

## How it was measured

| | |
| --- | --- |
| Computer | Windows 11, 32 logical processors, 64 GB of memory, a local disk, Python 3.15.2 |
| Tool | `tools/scale.py`. It makes a collection from a seed, knows the truth about it, runs each command as a process of its own and compares the answers with the truth |
| Time | From the start of the process to its end, so it includes the start of Python, somewhat less than a second |
| Memory | The most that the process held at one time |
| Repetition | Commands that write for the first time ran once, because there is only one first time. The others ran three or five times, and only once with 55,000 pages. The table shows the median, and the 95th percentile in brackets if it differs |

What makes the numbers less certain:

- **Other programs ran on the computer,** among them tests of this project. Single values can be too high. On an idle computer they would be lower.
- **The files were written just before,** so the system held them in memory. No run was made with empty caches, although the [quality checks](../docs/QUALITY.md) ask for cold runs as well. On a slow or remote disk the first capture will take much longer.
- **The largest collection and the earlier audit were measured with an earlier commit,** `692c6a7`. The rules for comparing sentences were corrected afterwards. The other sizes were measured again with the final rules: the times differ by a few percent, and slightly fewer pairs are wrong. The tool of the earlier runs also added about one second to every command.
- One seed for each size. Random histories with small collections are part of the tests, see the [evidence](../evidence/README.md) of S04 and later.

The collections are made up. Nine of ten documents are internal rules, one of ten is a published page, and every fifth page exists in Arabic as well. The largest is the one that the quality checks propose: 50,000 internal documents and 5,000 published pages. **They are small documents,** with six rules and about 400 letters each, and they resemble each other much more than real ones. This makes finding the right rule harder and reading easier.

## The judge in a large collection

Measured on 25 December 2026 with an invented transport company: 5,600 pages in two languages, 42 pages of rules and 40,213 places that wait for the judge. Other programs ran at the same time.

| Step | Seconds |
| --- | ---: |
| `compare`, the first time | 246 |
| `audit`, the first time and again | 70 and 22 |
| `judge next`, one page for an agent | 5 |
| `judge status` | 6 |
| Own time of `judge run` for each page, without the answer of the model | 0.23 |

200 requests to `claude-opus-5-6` took 2,088,074 tokens in and 98,097 out and answered 1,550 places. The other 38,663 were not asked. A person who wants all of them judged in a collection of this size needs many requests, and the gravest come first.

## Time

In seconds, for one command.

| | 20 pages | 1,000 | 1,000, other subjects | 10,000 | 55,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Commit | `39b8b89` | `39b8b89` | `39b8b89` | `39b8b89` | `692c6a7` |
| `snapshot`, the first time | 1.1 | 12.6 | 9.5 | 73 | 554 |
| `extract`, the first time | 1.0 | 11.6 | 11.4 | 178 | 1,490 |
| `claims`, the first time | 0.9 | 1.4 | 1.4 | 6.0 | 31 |
| `compare`, the first time | 1.2 | 14.3 | 14.8 | 248 | 1,456 |
| `audit`, the first time | 1.0 | 5.0 | 5.1 | 46 | 322 |
| `snapshot`, nothing changed | 0.8 (0.9) | 1.2 | 1.2 | 4.0 (4.1) | 23 |
| `extract`, nothing changed | 0.9 | 1.6 (1.7) | 1.6 (1.8) | 10.9 | 89 |
| `compare`, nothing changed | 1.0 | 2.8 (2.9) | 3.0 (3.1) | 22 (23) | 133 |
| `watch`, nothing changed | 0.9 (1.0) | 2.0 | 2.1 (2.3) | 13.0 (13.1) | 101 |
| `watch`, one sentence changed | 3.3 | 13.9 | 13.2 | 232 | 1,011 |
| `watch`, about one of sixteen files changed | 1.4 | 15.0 | 15.3 | 271 | 1,222 |
| `watch`, about one of eight files changed, ended by force and continued | 1.3 | 13.9 | 13.7 | 232 | 1,062 |
| `next` | 0.9 (1.0) | 1.5 | 1.5 (1.6) | 7.3 (7.5) | 51 |
| `next --as writers` | 1.0 (1.1) | 1.2 (3.5) | 1.3 (3.4) | 4.7 (30) | 87 |
| `inbox` | 0.9 | 1.1 | 1.2 | 3.5 | 17.1 |
| `report`, JSON | 1.0 | 3.4 | 3.6 (3.7) | 30 (31) | 180 |
| `report`, HTML | 1.0 (1.3) | 3.6 | 3.5 (3.6) | 32 | 176 |
| `dashboard` | 1.0 | 3.4 | 3.5 | 29 | 160 |

Where the time goes:

- **One changed sentence costs almost as much as the first comparison.** Which sentences belong together depends on how rare their words are in the whole collection, so the search is repeated for all of them. With 10,000 pages this takes minutes, with 55,000 about 17 minutes. Reading and deciding follow only what changed.
- **`extract` writes much more than it keeps.** For 55,000 pages it wrote 47 GB, and the state has 1.3 GB afterwards. Each packet of statements is stored safely on its own, so an interruption loses little. On a disk that wears out or is slow this matters.
- `next --as` makes a copy for its reader once and uses it again. The first call after a change is the slow one, in brackets.
- An interrupted command goes on where it was. The rows with force show what the last start needed.

## Memory and space

The most memory of one command, in MB:

| | 20 pages | 1,000 | 1,000, other subjects | 10,000 | 55,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `snapshot`, the first time | 55 | 56 | 56 | 65 | 117 |
| `extract`, the first time | 57 | 105 | 105 | 365 | 1,008 |
| `compare`, the first time | 57 | 139 | 138 | 739 | 2,616 |
| `audit`, the first time | 56 | 92 | 92 | 325 | 888 |
| `compare`, nothing changed | 56 | 78 | 78 | 262 | 510 |
| `watch`, nothing changed | 56 | 84 | 84 | 295 | 396 |
| `watch`, one sentence changed | 57 | 140 | 139 | 750 | 2,672 |
| `watch`, about one of sixteen files changed | 57 | 144 | 144 | 752 | 2,671 |
| `watch`, about one of eight files changed, ended by force and continued | 58 | 141 | 141 | 748 | 2,653 |
| `next` | 56 | 72 | 72 | 214 | 288 |
| `report`, JSON | 56 | 109 | 110 | 609 | 2,987 |
| `dashboard` | 56 | 100 | 100 | 480 | 2,245 |

| | 20 pages | 1,000 | 1,000, other subjects | 10,000 | 55,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Documents, in MB | 0.01 | 0.4 | 0.4 | 3.9 | 21.4 |
| State after the first audit, in MB | 1 | 24 | 24 | 243 | 1,329 |
| State at the end, in MB | 1 | 51 | 51 | 509 | 2,782 |
| `extract`, the first time, MB read / written | 10 / 1 | 29 / 104 | 28 / 103 | 1,170 / 5,023 | 15,298 / 47,590 |
| `watch`, one sentence changed, MB read / written | 11 / 1 | 70 / 42 | 69 / 41 | 2,349 / 1,497 | 35,994 / 10,848 |
| `report` in JSON, MB read / written | 11 / 0 | 30 / 5 | 30 / 6 | 300 / 55 | 9,298 / 300 |

The state is about sixty times as large as these small documents, because every sentence has its places, decisions and history. Nothing is ever removed from it. It grows with each change, and once more by the copy for every reader that was named with `--as`.

## Are the answers right?

### English pages

In each published page some sentences are planted that contradict a rule, some that agree with one, and some that speak about something for which there is no rule.

| | 20 pages | 1,000 | 1,000, other subjects | 10,000 | 55,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sentences on the published pages | 12 | 600 | 600 | 6,000 | 30,000 |
| Those with a rule, paired with the right one | 10 of 10 | 579 of 579 | 579 of 579 | 5,690 of 5,698 | 28,492 of 28,494 |
| Planted contradictions that were found | none planted | 33 of 33 | 33 of 33 | 291 of 291 | 1,464 of 1,466 |
| Reported contradictions, right and wrong ones | 0 | 40 | 40 | 386 | 1,784 |
| Sentences without a rule that were held against one | 0 of 2 | 13 of 21 | 21 of 21 | 151 of 302 | 587 of 1,506 |
| Contradictions between two internal documents, found | none planted | 9 of 9 | 9 of 9 | 90 of 90 | 500 of 500 |
| Wrong recorded claims, found | 1 of 1 | 5 of 5 | 5 of 5 | 52 of 52 | 269 of 269 |
| **After the edits:** planted contradictions, found | none planted | 41 of 41 | 41 of 41 | 351 of 352 | 1,748 of 1,750 |
| Reported contradictions, right and wrong ones | 0 | 48 | 49 | 455 | 2,090 |
| Contradictions between two internal documents, found | none planted | 9 of 9 | 9 of 9 | 89 of 89 | 490 of 490 |
| Wrong recorded claims, found | 2 of 2 | 29 of 29 | 29 of 29 | 76 of 76 | 293 of 293 |

- **Planted contradictions are hardly ever missed.** The few that are missing were paired with the rule of a neighbor.
- **About every fifth reported contradiction is wrong.** Nearly all of these come from sentences without a rule. The rules of different departments sound alike, so such a sentence is often held against the most similar one, and a person has to dismiss the pair. Subjects that resemble each other less did not help: there it happened to all 21 sentences. Of the 455 contradictions reported at the end with 10,000 pages, 351 were planted, 3 were right ones on Arabic pages, 92 came from sentences without a rule, and 9 from sentences that were paired with another rule. How often it happens in real collections is not known.
- Every report of a contradiction between two internal documents and every report of a wrong recorded claim was right. Between Arabic pages without a rule, four more were reported with 10,000 pages, and these were wrong.

### Arabic pages

The rules exist in English only, and every fifth page has an Arabic version. A sentence finds a rule in another language only by words that KazProof knows, and it knows few of the things in this collection, such as lanterns and breweries. A project can list its own words in `[[terms]]`. The same collections were measured again with all 120 nouns and adjectives in that list.

| On Arabic pages, after the edits | 1,000 pages | 1,000, other subjects | 10,000 | 1,000 with the words of the project | 10,000 with the words |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sentences with a rule, paired with the right one | 10 of 119 | 12 of 119 | 28 of 1,145 | 105 of 119 | 997 of 1,145 |
| Paired with another rule | 0 | 30 | 1 | 5 | 49 |
| Without a pair | 109 | 77 | 1,116 | 9 | 99 |
| Planted contradictions that were found | 1 of 8 | 1 of 8 | 3 of 71 | 8 of 8 | 64 of 71 |
| Sentences without a rule that were called a contradiction | 0 of 1 | 0 of 1 | 0 of 55 | 1 of 1 | 20 of 55 |
| Commit | `39b8b89` | `39b8b89` | `39b8b89` | `97c1c58` | `97c1c58` |

- **Without the words of the project, most Arabic sentences are not compared.** `compare` says how many. This is the number to look at first in a project with two languages.
- **With them, Arabic pages behave like English ones,** with the same kind of false alarm: a sentence without a rule is held against a neighbor. With 10,000 pages 535 contradictions were reported in both languages together, and 119 of them were wrong.
- An Arabic sentence with a rule that was paired with another one was always `unclear`, so a person is asked. None was called a contradiction or an agreement.
- The list costs time and brings work. With 1,000 pages the first `compare` took 18 seconds instead of 14, and 217 pieces of work waited instead of 164. With 10,000 pages it was 2,242 instead of 1,808. The times of that run are not comparable, because tests ran beside it.

**The same answers on both ways.** After the edits, and after commands that were ended by force, the workspace was compared with a new one that only saw the final files. There was no difference in comparisons, decisions, findings and totals at any size, and the check of the state found nothing. An earlier run with other subjects had shown two differences. The defect behind them is described in [S11](../evidence/S11.md#defects-found-on-the-way).

## How much work is left for people

| | 20 pages | 1,000 | 1,000, other subjects | 10,000 | 55,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pieces of work after the first audit | 4 | 164 | 177 | 1,808 | 9,118 |
| Of these, pairs of sentences to look at | 3 | 161 | 174 | 1,779 | 8,960 |

Each false pair costs a look, and nobody can see from outside which ones are false. With 10,000 documents this is work for days, so begin with one part of a collection.

How long a person needs for one of them was never measured.

## Taking over an earlier audit

150,000 statements from two passes over 6,000 pages, 33 MB in one archive. Measured with the commit `692c6a7`, which reads archives as the final one does.

| Command | Seconds | MB of memory |
| --- | ---: | ---: |
| `import --dry-run` | 44 | 798 |
| `import`, the first time | 296 | 1,334 |
| `import` of the same archive again | 7.9 | 351 |
| `snapshot`, the first time | 66 | 99 |
| `audit`, the first time | 716 | 574 |
| `watch`, nothing changed | 55 | 573 |
| `next` | 74 | 579 |
| `next --as visitor` | 291 (722) | 505 |
| `inbox` | 54 | 542 |
| `report`, JSON | 219 | 1,982 |
| `report`, HTML | 224 | 2,099 |
| `workspace check` | 336 | 1,290 |
| `workspace backup`, 1,469 MB | 377 | 2,048 |
| `workspace restore` | 447 | 2,720 |
| `export`, 57 MB | 36 | 1,240 |
| `import` of that export into a new workspace | 421 | 1,481 |

The state had 1,469 MB, and 3,086 MB with the copy for one reader.

- The import was ended by force twice. The third start was to be ended as well but finished before that, so its time was not recorded. After that the workspace held exactly the records of an import without interruption. The same is true for the restored backup and for the import of the exported archive: 762,904 records each, no difference.
- All 150,000 statements got the expected verdict, and all 12,500 findings the expected state.
- `next --as` was the slowest command. Its first call copies the whole state for this reader, 12 minutes here.

## What follows from this

- **Supported by measurement:** 1,000 documents at any time, 10,000 with a daily run of a few minutes, 55,000 with a nightly run and 3 GB of memory.
- **Not known:** larger collections, long documents, many large PDF files, other systems, slow disks. The largest single PDF file that was tried is described in [S11](../evidence/S11.md).
- To measure your own shape: `python -B tools/scale.py --internal 900 --published 100 --folder ../large`.
