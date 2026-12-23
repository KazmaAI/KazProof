# Write a report

`audit` and `watch` decide what is right. `report` shows it to somebody else: what is wrong and where, what nobody knows, and what happened since an earlier state. It reads the workspace and changes nothing in it.

The example is the release from [One release on all its surfaces](RELEASE.md). The output below is the real one, `tests/test_walkthrough.py` runs it.

```sh
cp -r examples/one-release sample
cd sample
```

## 1. A state worth a report

```console
$ kazproof init project.toml
Created workspace for one-release. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  2 files  complete  content:ed2575dfe2e92517
product-1  changed  2 files  complete  content:429512ddbb7ce980
policy  changed  1 files  complete  content:366957fd84939463
guide  changed  9 files  complete  content:cf8323032a9efd2a
guide-1  changed  1 files  complete  content:fe0e995ad5da31ba
site  changed  7 files  complete  content:b4a37b95ad1ddcaf

$ kazproof claims project.toml claims.toml
8 claims, 14 occurrences, 5 selectors, 45 revisions written

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                             20
pages shown as written                6
translations not compared completely  2
translations as the original          2
open findings                         0
not linked                            0
waiting for a person                  0
Incomplete. Use kazproof explain with a claim, or --json for every gap.

$ kazproof baseline freeze project.toml --reason "Before the change"
Froze baseline:5a1f386ccfcd045bea6e1dca
label       audit
manifest    e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding     28
claim       18
decision    30
evidence    15
occurrence  24
selector    15
snapshot    6
source      6
2 reasons prevent a clean label. Run kazproof baseline verify to see them.
```

Then the product keeps records for 14 days, on every plan.

```diff
--- product/settings.toml
-days = 30
+days = 14
```

```diff
--- product/plans.json
-    {"id": "regulated", "retention_days": 30}
+    {"id": "regulated", "retention_days": 14}
```

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                          13
supported                             7
pages shown as written                6
translations not compared completely  2
translations as the original          2
open findings                         13  (docs 6, product 7)
not linked                            0
waiting for a person                  0
Incomplete. Use kazproof explain with a claim, or --json for every gap.
```

## 2. Read the summary

```console
$ kazproof report project.toml
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.
```

Without a format or folder nothing is written. The state is compared with the newest baseline. `--compared-with` names another one, or `none`.

A report shows an evaluation, so there has to be one that still holds. If sources were captured or statements recorded since then, the command says so and stops.

## 3. Files for people

```console
$ kazproof report project.toml --format html --format markdown --in en --in ar
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.

Wrote 8 files to reports
  brief.ar.html
  brief.ar.md
  brief.en.html
  brief.en.md
  report.ar.html
  report.ar.md
  report.en.html
  report.en.md
```

Each language has two files that belong together.

| File | Content |
| --- | --- |
| `brief.en.html` | One screen or one printed page: is the audit complete, how many findings has each side and how severe are they, what is most urgent, what changed, what nobody knows, which sources were read in which revision |
| `report.en.html` | All findings with the exact passages, what was found instead, the lines on both sides, the evidence, other answers about the same place, and what closes them. Then open questions, changes, every statement by answer, all evidence, sources and limits |

Every number in both files is a link to the rows that it counts. Copies of one mistake share one explanation if the same side has to act and the same evidence decides.

- **Languages.** `--in` chooses the language of the report, `en` or `ar`, and can be repeated. Quotations keep their own language and direction, commands and paths always run from left to right. Explanations are written by the rules in English. An Arabic report shows them as quotations, everything else is Arabic.
- **HTML** is one file without scripts. It loads nothing, so it can be read offline and sent as it is. The filters need no script either, only a browser that knows `:has()` (Chrome 105, Safari 15.4, Firefox 121). An older one shows everything. There are styles for paper, dark screens and phones.
- **Markdown** uses tables and named anchors, as GitHub and GitLab show them. Text from sources is escaped, so it creates no link, mention or heading.

`--language` is something else: it narrows the report to statements that are written in one language.

## 4. Files for other programs

```console
$ kazproof report project.toml --format json --format jsonl --format csv
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.

Wrote 7 files to reports
  findings.csv
  open.csv
  report.json
  report.jsonl
  sources.csv
  statements.csv
  totals.csv
```

| File | Use |
| --- | --- |
| `report.json` | The complete report. Everything else is made from the same rows |
| `report.jsonl` | The same rows, one per line. The last line tells how many there are |
| `findings.csv` | One line for each place of each finding |
| `statements.csv` | Every statement and every compared page with its answers |
| `open.csv` | What nobody knows yet |
| `sources.csv`, `totals.csv` | What was read, and all numbers |
| `manifest.json` | What the files show, with a digest of each. It is written last |

The folder is the `reports` folder of the project or the one named with `--output`, which writes HTML if no format is named. It cannot overlap with a source or with the state. A repeated report replaces its own files. A file that somebody edited or added is never replaced or removed. The same state always gives the same bytes, also from a [restored copy](FORMATS.md#workspace-state-format-6) of the workspace.

[Reports](FORMATS.md#reports) describes every field.

## 5. A part of it

```console
$ kazproof report project.toml --owner docs --language ar
State of 2027-07-02T00:00:00Z
outstanding findings  2  (docs 2)
affected places       2
open questions        0
since 2027-07-01      new 2
left out              11 findings, 16 places, 20 answers, 2 open
The audit is incomplete.
```

`--owner`, `--severity`, `--status` and `--since` narrow the findings. `--source`, `--language` and `--question` narrow the whole report, and a finding then keeps only the places that are left. A narrowed report always tells how much it leaves out.

## 6. An earlier state

`--baseline ID` shows the state that a baseline keeps, with the evidence of that time, whatever changed afterwards. `kazproof baseline list` prints the IDs.
