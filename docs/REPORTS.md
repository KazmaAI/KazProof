# Write a report

[هذا الدليل بالعربية](REPORTS.ar.md)

`audit` and `watch` decide what is right. `report` shows it to somebody else: what is wrong and where, what nobody knows, and what happened since an earlier state. It reads the workspace and changes nothing in it. In [the window](WINDOW.md#reports), the page **Reports** makes the same files.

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
policy  changed  1 file  complete  content:366957fd84939463
guide  changed  9 files  complete  content:cf8323032a9efd2a
guide-1  changed  1 file  complete  content:fe0e995ad5da31ba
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
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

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
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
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

Without a format or folder nothing is written. The state is compared with the newest baseline. `--compared-with` names another one, `approved` for the [approval that counts now](REMEDIATION.md#approve-the-result), or `none`. Approving an older state does not change what a report is compared with.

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
| `brief.en.html` | One screen or one printed page: is the audit complete, how many findings has each side and how severe are they, what is most urgent, what changed, what nobody knows, which sources were read in which revision, and how many decisions wait for a person |
| `report.en.html` | The decisions that wait for a person, with the command for each of them and the page of the window that does the same, and the causes that findings share, with their corrections. All findings with the exact passages, what was found instead, the old and the new words of a correction, the lines on both sides, the evidence, other answers about the same place, and what closes them. Then open questions, changes, every statement by answer, all evidence, sources and limits |

Every number in both files is a link to the rows that it counts. Copies of one mistake share one explanation if the same side has to act and the same evidence decides.

- **Next decisions** are the steps that only a person can take: who is responsible for a disputed cause, whether proposed words are right, whether a correction can be closed, and what a new finding means. A place that somebody still has to change is work and no decision, so a correction only asks for its verification once no place is left. Findings that are read together count as one decision.
- **Common causes** show who wrote a [correction](REMEDIATION.md), who approved and who verified it, and how many places are left. The old and the new words stand with the finding, also after the correction was verified. A cause that was split, merged or given up is not listed, its history stays in the workspace.
- **The title** names the project. An ID only holds Latin letters and digits. So a project that got its ID from a folder with other letters shows the name of the folder instead.
- **Places** in files without lines are named in words, such as “slide 2, paragraph 1” or “page 3”. The lists of open questions, statements and evidence add the exact place as KazProof stored it, for example the box on a page. The files for other programs and the sheets of a workbook hold only the exact one.
- **Languages.** `--in` chooses the language of the report, `en` or `ar`, and can be repeated. Quotations keep their own language and direction, commands and paths always run from left to right. Explanations are written by the rules in English. An Arabic report shows them as quotations, everything else is Arabic.
- **HTML** is one file without scripts. It loads nothing, so it can be read offline and sent as it is. The filters need no script either, only a browser that knows `:has()` (Chrome 105, Safari 15.4, Firefox 121). An older one shows everything. There are styles for paper, dark screens and phones.
- **Markdown** uses tables and named anchors, as GitHub and GitLab show them. Text from sources is escaped, so it creates no link, mention or heading.
- **PDF** is made with `--format pdf`. The brief report is one page, and its numbers are links into `report.en.pdf` if both files lie in the same folder. The files carry the fonts that they use. KazProof brings none along and takes DejaVu, Noto Sans, Segoe UI, Arial or Liberation from this computer. `--font FILE` names another TrueType font, and can be repeated for bold, code or another script. A sign that no font has is shown as a code such as `[U+65E5]`, and the first page says so. If the letters of the report itself are missing, nothing is written.

`--language` is something else: it narrows the report to statements that are written in one language.

## 4. Files for other programs

```console
$ kazproof report project.toml --format json --format jsonl --format csv --format xlsx --format sarif
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.

Wrote 11 files to reports
  causes.csv
  evidence.csv
  findings.csv
  open.csv
  report.en.xlsx
  report.json
  report.jsonl
  report.sarif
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
| `causes.csv` | Causes that findings share, with their corrections |
| `evidence.csv` | Every piece of evidence with its place, value and limits |
| `sources.csv`, `totals.csv` | What was read, and all numbers |
| `report.en.xlsx` | The same tables as sheets of one workbook, with a summary, filters and translated heads. It contains no formula and no link. `--in ar` writes `report.ar.xlsx`, from right to left |
| `report.sarif` | Findings for editors and code hosts, in SARIF 2.1.0 |
| `manifest.json` | What the files show, with a digest of each. It is written last |

SARIF has room for findings only. `properties` of the run counts what is not in the file: open questions, closed and withdrawn findings, and whatever a selection left out. An incomplete audit is a warning in it.

The folder is the `reports` folder of the project or the one named with `--output`, which writes HTML if no format is named. It cannot overlap with a source or with the state. A repeated report replaces its own files. A file that somebody edited or added is never replaced or removed. The same state always gives the same bytes, also from a [restored copy](FORMATS.md#workspace-state-format-7) of the workspace. For PDF and XLSX this holds on one computer, because fonts and the compression library differ between computers. `view` in `manifest.json` is the digest of the content and is the same everywhere.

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

`--baseline ID` shows the state that a baseline keeps, with the evidence of that time, whatever changed afterwards. `kazproof baseline list` prints the IDs, and `approved` stands for the approval that counts now. The report of an approved state also tells its label, who approved it, when the approval ends, and whether it was taken back or another one came later.

## 7. A report for others

A complete report quotes everything: settings of the product, reasons of colleagues, names, revisions. `--for` prepares it for an audience, and a permission file decides what that audience may see. Save it outside of the project folder and its Git repository, like the one for [published sites](LIVE.md#2-allow-it).

```toml
# ../sharing.toml
schema = 1
project = "one-release"

[[sharing]]
audience = "customers"
title = "Help of the record service"
sources = ["guide", "site"]
until = "2027-12-31"
show = ["conclusions", "owners"]
```

```console
$ kazproof report project.toml --for customers --permissions ../sharing.toml --format markdown --format csv --output ../shared
Prepared for customers, without explanations, evidence, remarks, people, scopes, revisions, ids, open, settled
State of 2027-07-02T00:00:00Z
outstanding findings  12  (docs 6, product 6)
affected places       12
since 2027-07-01      new 12
The audit is incomplete.

Wrote 9 files to shared
  brief.en.md
  causes.csv
  evidence.csv
  findings.csv
  open.csv
  report.en.md
  sources.csv
  statements.csv
  totals.csv
```

- **Nothing is shown that is not named.** Only statements in the listed sources appear. The other sources are not mentioned, neither by name nor as a number of rows that are missing.
- **The report says what kind of thing it leaves out**, for example explanations or evidence, so nobody takes it for the whole audit.
- **Totals are counted again** from the rows that are left, and `title` stands in place of the name of the project.
- **The words of a text count, not only its place.** An explanation is shown if everything that it can quote is listed. If it repeats what a person wrote, it also needs `remarks`.

| `show` | Allows |
| --- | --- |
| `conclusions` | Answers that rest on a source that is not listed. Readers then learn that a statement is wrong, and nothing about the reason |
| `explanations`, `evidence` | Reasons that rules wrote, how an answer was found and what closes a finding. Passages with values. Both only from the listed sources |
| `remarks`, `people` | What persons wrote, and who decided what and when. The words of a correction need `remarks` and `open` |
| `owners`, `scopes`, `revisions` | Who has to act, for which edition, plan or time a statement holds, and which revision was read when |
| `ids` | The IDs of the records. Otherwise they are numbered, because an ID can contain a name |
| `open`, `settled` | Open questions, and findings that are closed, withdrawn or accepted |

For people of your own team who may not read every source, use [`--as`](TEAM.md) instead. A source with `readers` in the project file stays closed for everybody else, whatever the permission says. The permission ends at `until`. A selection such as `--severity` can narrow the report further, and then counts only rows that the audience may see.

**Read the files before you hand them over.** The statements themselves are always quoted, with their path and line. If a page contains a secret, so does its report.
