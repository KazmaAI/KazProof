# Bring an old audit to an approved release

[هذا الدليل بالعربية](BACKLOG.ar.md)

An audit from last winter left a list of findings. Some were corrected since, some were copied to other pages, and one asks for a proof that nobody has. This guide takes such a list to the point where nothing of it is open, where somebody answers for the result, and where it can be taken back.

Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one. [Correct what was found](REMEDIATION.md) explains each step in general. [The window](WINDOW.md#projects) can import an old audit too, with a preview first.

```sh
cp -r examples/backlog sample
cd sample
```

| Folder | What it is |
| --- | --- |
| `audit` | The old audit: six statements and six findings, in the [format for archives](FORMATS.md#audit-archive-schema-1) |
| `product` | The settings of the product as it is today |
| `guide` | The help in English and Arabic |
| `site` | The published help, made from the guide by `build.py` |

## 1. Read the old audit

```console
$ kazproof init project.toml
Created workspace for export-help. No source was read. Continue with kazproof snapshot.

$ kazproof import project.toml audit
Imported winter-audit.
claims     6
findings   6
withdrawn  0
documents  4
groups     0
winter  full  6 claims, 6 findings, 0 withdrawn
No source was read yet, so nobody can tell whether the sentences of this audit stand in your documents. Read them first with kazproof snapshot
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.

$ kazproof snapshot project.toml
product  changed  1 file  complete  content:232814d174efdb0c
guide  changed  4 files  complete  content:6ddcb450b2151076
site  changed  4 files  complete  content:228f6a2b6cbb4adf

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     5
insufficient                     1
said by the earlier audit only   6
pages shown as written           4
translations as the original     2
open findings                    6  (docs 6)
not linked                       0
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

This archive says itself which sources of the project it means. Most audits do not, so look first with `--dry-run`. It writes nothing, and it counts how many of the old sentences and of the places of evidence are found:

```console
$ kazproof import project.toml audit --dry-run --map documents=site
Dry run. Nothing was written.
This audit was imported before with other sources. 6 statements would lie in the chosen ones now, and what was decided here stays.
claims     6
findings   6
withdrawn  0
documents  4
groups     0
winter  full  6 claims, 6 findings, 0 withdrawn
Of 6 old sentences, the words of 0 are in the chosen sources
  6 are on pages that the chosen source does not have
Of 2 places of evidence, 2 are there
Warning: most of the old sentences were not found. The chosen source does not have these pages, so it is probably another one
These sources fit better, 6 sentences and 2 places of evidence are found with them:
  --map documents=guide --map product=product
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.
```

If most sentences are not found, that is a warning. If other sources fit clearly better, the command names them. `--map documents=guide` takes one source for all documents. An audit of a whole product often names its paths from the top, such as `Help/en/start.md` and `Website/index.html`, and there each folder is a source of its own. Then the beginning of a path gets the source: `--map Help/=guide --map Website/=site`. In the source the path goes on without this beginning. If the pages lie deeper there, name that folder as well, such as `--map Help/=guide/v2/`. The longest beginning counts, for documents and for evidence. A beginning that no path has is refused.

Did you import with the wrong sources? Import the same audit again with the right ones. The statements move there, and what was decided here stays.

An imported verdict is what somebody said in January. KazProof keeps it, but it does not count as verified. That is why the check counts it apart.

Which of the old sentences are still there? This list has the numbers of the old audit. It compares only words, and it says so. Once the [AI judge](JUDGE.md) or a person has answered, it also tells whether the sentence of today is wrong. `--answer wrong` lists only those.

```console
$ kazproof review earlier project.toml --text F-1
1 finding of an earlier audit
  the sentence still stands there  1
What the AI judge or a person says:
  nobody has judged the sentence of today  1

F-1  High  open  Its sentence still stands there
  How long export files are kept
  guide/en/export.md:3  Export files are kept for 30 days.
  finding:68b83de14b11cf3365d6b88c

What became of a sentence compares only words. A sentence that is not there any more can be corrected, moved or only put in another way
```

Was a sentence corrected before you imported the audit? Then no capture of KazProof shows the mistake. Confirm the cause and use `fix applied` as below. KazProof records the most similar sentence of today, somebody compares it with the evidence, and somebody who did not record it verifies it.

If a page has other words now, the list shows the most similar sentence of today. `--became changed` lists only those, and `--became gone` what stood on pages that are not there any more. Every other list and every report tells an old sentence in the same way: never as the text of today, if the page does not have it.

The findings already form groups, because the old audit named the same line of the product and the same correction for four of them.

```console
$ kazproof group list project.toml
6 open findings. 0 in 0 causes, 6 in 3 proposals

Proposed. Use kazproof group confirm
cause:818793e87c089de7a943c49b  proposal  High  docs  4 findings in 4 places
  How long export files are kept
  The product deletes them after 14 days.
  Fix: Say 14 days.
    guide/en/export.md:3
    guide/en/questions.md:3
    guide/ar/export.md:3
    guide/ar/questions.md:3
cause:a486f7e679afe0a39d93366c  proposal  Medium  docs  1 finding in 1 place
  Size of an export
  The product stops after 400 rows.
  Fix: Say 400 rows, or raise the limit.
    guide/en/export.md:5
cause:57e49641d9a452c4273b42eb  proposal  Low  docs  1 finding in 1 place
  Speed of an export
  Nobody has measured it.
  Fix: Measure it, or remove the promise.
    guide/en/export.md:7
```

## 2. Agree on causes and name the evidence

The old audit named only lines, and no rule can compare a line with a sentence. One link gives all statements of a cause a value that a rule can check from now on. What each sentence states is read from its page.

```console
$ kazproof group confirm project.toml cause:818793e87c089de7a943c49b cause:a486f7e679afe0a39d93366c cause:57e49641d9a452c4273b42eb --reason "Each has one reason" --actor kim
cause:818793e87c089de7a943c49b  4 findings for docs  How long export files are kept
cause:a486f7e679afe0a39d93366c  1 finding for docs  Size of an export
cause:57e49641d9a452c4273b42eb  1 finding for docs  Speed of an export

$ kazproof review link project.toml cause:818793e87c089de7a943c49b --source product --path settings.toml --key export.days --reason "This setting deletes the files" --actor kim
linked  Export files are kept for 30 days.
linked  Export files are kept for 30 days.
linked  تُحفظ ملفات التصدير لمدة 30 يومًا.
linked  تُحفظ ملفات التصدير لمدة 30 يومًا.
  behavior: product/settings.toml:2 export.days
The next audit or watch decides with it.

$ kazproof review link project.toml cause:a486f7e679afe0a39d93366c --source product --path settings.toml --key export.rows --limit maximum --reason "The product stops there" --actor kim
linked  An export has at most 500 rows.
  behavior: product/settings.toml:3 export.rows, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     4
insufficient                     1
supported                        1
said by the earlier audit only   1
pages shown as written           4
translations as the original     2
open findings                    6  (docs 6, 1 to verify)
not linked                       0
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

The name `rows` does not say that it is the most an export can have, so the link says it. The product was changed since the old audit and allows 500 rows now. That statement is right today, and its finding waits for somebody who confirms this.

## 3. Correct all places of the first cause

```console
$ kazproof fix propose project.toml cause:818793e87c089de7a943c49b --actor lee --output ../patches
fix:c2c851e69a4eca9aa4d74c65  proposed  by lee  for cause:818793e87c089de7a943c49b
  How long export files are kept
  Say 14 days.

4 places: 4 right with the patch
  guide/ar/export.md:3  right with the patch
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/ar/questions.md:3  right with the patch
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/en/export.md:3  right with the patch
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.
  guide/en/questions.md:3  right with the patch
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.

4 pages would wait for the site to be published again

Patches: guide for 4 files. No source was changed
Wrote guide.patch to patches. Apply a patch in the folder of its source, for example with git apply

$ kazproof fix approve project.toml cause:818793e87c089de7a943c49b --reason "Agrees with the product" --actor kim
fix:c2c851e69a4eca9aa4d74c65 is approved. Agrees with the product
```

Now somebody changes the pages. KazProof never does.

```diff
--- guide/en/export.md
-Export files are kept for 30 days.
+Export files are kept for 14 days.
--- guide/en/questions.md
-Export files are kept for 30 days.
+Export files are kept for 14 days.
--- guide/ar/export.md
-تُحفظ ملفات التصدير لمدة 30 يومًا.
+تُحفظ ملفات التصدير لمدة 14 يومًا.
--- guide/ar/questions.md
-تُحفظ ملفات التصدير لمدة 30 يومًا.
+تُحفظ ملفات التصدير لمدة 14 يومًا.
```

```console
$ kazproof fix applied project.toml cause:818793e87c089de7a943c49b --actor lee
fix:c2c851e69a4eca9aa4d74c65  applied  by lee, approved by kim
  How long export files are kept
8 places
  site/ar/export/index.html  still has the former state
    The passage “تُحفظ ملفات التصدير لمدة 14 يومًا.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/ar/questions/index.html  still has the former state
    The passage “تُحفظ ملفات التصدير لمدة 14 يومًا.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/en/export/index.html  still has the former state
    The passage “Export files are kept for 14 days.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/en/questions/index.html  still has the former state
    The passage “Export files are kept for 14 days.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
4 findings about pages that have to follow now belong to the cause
Record it again with kazproof fix applied when the other places have followed
```

The old audit never looked at the site. Its pages follow the guide, so they belong to the cause as soon as they show the former words.

```console
$ python build.py

$ kazproof fix applied project.toml cause:818793e87c089de7a943c49b --actor lee
fix:c2c851e69a4eca9aa4d74c65  awaiting_verification  by lee, approved by kim
  How long export files are kept
8 places
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
  site/ar/export/index.html  is right now
  site/ar/questions/index.html  is right now
  site/en/export/index.html  is right now
  site/en/questions/index.html  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:818793e87c089de7a943c49b --actor lee --reason "I read all pages"
kazproof: lee wrote a part of this correction, somebody else has to verify it

$ kazproof fix verify project.toml cause:818793e87c089de7a943c49b --actor ann --reason "I read all pages"
fix:c2c851e69a4eca9aa4d74c65  verified
  How long export files are kept
8 places
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
  site/ar/export/index.html  is right now
  site/ar/questions/index.html  is right now
  site/en/export/index.html  is right now
  site/en/questions/index.html  is right now
8 findings closed. The check finds the mistake in the former state of every place, and in none now
```

Whoever wrote the correction cannot close it. For somebody else the same rule judges the pages of today and those of last time, and all places are closed together.

## 4. Settle the other two

The limit was corrected in the product. Nobody can prove how fast an export is, so the sentence goes.

```diff
--- guide/en/export.md
-
-Most exports are ready within a minute.
--- guide/ar/export.md
-
-تكون معظم ملفات التصدير جاهزة خلال دقيقة.
```

```console
$ python build.py

$ kazproof fix applied project.toml cause:a486f7e679afe0a39d93366c --actor sam
fix:b48938c8a490b5a6755df12c  awaiting_verification  by sam
  Size of an export
1 place
  guide/en/export.md:5  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:a486f7e679afe0a39d93366c --actor ann --reason "The product allows 500 rows since spring"
fix:b48938c8a490b5a6755df12c  verified
  Size of an export
1 place
  guide/en/export.md:5  is right now
1 finding closed. The mistake in the former state was found by an earlier audit at 1 place. No rule could repeat that

$ kazproof fix applied project.toml cause:57e49641d9a452c4273b42eb --actor lee
fix:f351a859e280ff0503d941c7  awaiting_verification  by lee
  Speed of an export
1 place
  guide/en/export.md:7  no longer says it
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:57e49641d9a452c4273b42eb --actor ann --reason "No page promises it any more"
fix:f351a859e280ff0503d941c7  verified
  Speed of an export
1 place
  guide/en/export.md:7  no longer says it
1 finding closed. The mistake in the former state was found by an earlier audit at 1 place. No rule could repeat that
```

## 5. Read what the old audit did not

Closed findings do not make a clean release. The old audit had six statements, and nobody knows what else the pages say.

```console
$ kazproof extract project.toml --source guide
4 pages read
guide  6 statements: 6 to check
Since the last reading: 1 new, 5 recorded by hand

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        5
pages shown as written           4
translations as the original     2
open findings                    0
not linked                       1
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof statements project.toml --path ar/export.md
2 statements

guide/ar/export.md
  3  checkable  تُحفظ ملفات التصدير لمدة 14 يومًا.
      claim:0eac512fad8d13ad90690226  1 piece of evidence
  5  checkable  يحتوي التصدير على 500 صف كحد أقصى.
      claim:5a942f9aa2518dc36b8f8a78  no evidence
```

The Arabic page states the limit too, and the old audit had missed it.

```console
$ kazproof review link project.toml claim:5a942f9aa2518dc36b8f8a78 --source product --path settings.toml --key export.rows --limit maximum --reason "The same limit" --actor kim
linked  يحتوي التصدير على 500 صف كحد أقصى.
  behavior: product/settings.toml:3 export.rows, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        6
pages shown as written           4
translations as the original     2
open findings                    0
not linked                       0
statements waiting for a person  0
```

## 6. Approve it

```console
$ kazproof baseline freeze project.toml --actor finn
Froze baseline:5a1f386ccfcd045bea6e1dca
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      21
cause        3
claim        17
coverage     4
decision     19
evidence     10
finding      10
occurrence   13
packet       1
receipt      6
remediation  3
selector     10
snapshot     7
source       3
Nothing prevents a clean label.

$ kazproof baseline promote project.toml --approver lee
kazproof: lee worked on fix:c2c851e69a4eca9aa4d74c65, another person has to approve

$ kazproof baseline promote project.toml --approver rita --reason "The findings of the winter are settled"
baseline:91c07d35be2246f8a03d61b2  clean, current, approved by rita on 2027-07-01

$ kazproof report project.toml --baseline approved
State of 2027-07-02T00:00:00Z, kept by baseline:91c07d35be2246f8a03d61b2
outstanding findings  0
affected places       0
open questions        0
```

## 7. Something changes, and an approval is taken back

```diff
--- product/settings.toml
-rows = 500
+rows = 300
```

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     2
supported                        4
pages shown as written           4
translations as the original     2
open findings                    2  (docs 2)
not linked                       0
statements waiting for a person  0

$ kazproof group list project.toml
2 open findings. 1 in 1 cause, 1 in 1 proposal

Causes
cause:a486f7e679afe0a39d93366c  confirmed  Medium  docs  1 finding in 1 place
  Size of an export
  product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
  Fix: State 300 rows in every place, or show why the statement is right.
    guide/en/export.md:5

Proposed. Use kazproof group confirm
cause:646211338bb2093b52bd0b2b  proposal  Medium  docs  1 finding in 1 place
  يحتوي التصدير على 500 صف كحد أقصى.
  product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
  Fix: State 300 rows in every place, or show why the statement is right.
  The same as in cause:a486f7e679afe0a39d93366c. Use kazproof group join
    guide/ar/export.md:5
```

The cause from the winter is back, with the words of today. Its correction is open again, and what was verified before stays on record.

What does that mean for the next release? This compares today with the state that Rita approved. A project can [set limits](CHECKS.md#8-limits-that-stop-a-change) for what may be new.

```console
$ kazproof baseline compare project.toml
Compared the last evaluation with baseline:91c07d35be2246f8a03d61b2 (clean, current, approved by rita on 2027-07-01)

New problems: 2
  Medium  for docs  Size of an export
      guide/en/export.md:5  en
    product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows. The earlier audit said: The product stops after 400 rows.
  Medium  for docs  يحتوي التصدير على 500 صف كحد أقصى.
      guide/ar/export.md:5  ar
    product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
No longer outstanding: 0
Outstanding in both: 0
```

```console
$ kazproof baseline freeze project.toml --actor finn
Froze baseline:d84b20f6715a9cce3f0e7a18
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      21
cause        3
claim        17
coverage     4
decision     19
evidence     10
finding      11
occurrence   13
packet       1
receipt      6
remediation  3
selector     10
snapshot     8
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita
Not promoted. A clean label needs all of this resolved:
  2 findings that are not closed
  2 statements that are contradicted or in conflict

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2027-08-01T00:00:00Z --reason "The guide follows next week"
baseline:2e6f9b1047cd83a5f1b2906c  provisional, current, approved by rita on 2027-07-01, until 2027-08-01T00:00:00Z
  open: 2 findings that are not closed
  open: 2 statements that are contradicted or in conflict
```

Somebody finds that this was too generous.

```console
$ kazproof baseline rollback project.toml --reason "Readers would count on 500 rows" --actor olga
Took back baseline:2e6f9b1047cd83a5f1b2906c, provisional, approved by rita on 2027-07-01
Now counts baseline:91c07d35be2246f8a03d61b2  clean, current, approved by rita on 2027-07-01

$ kazproof baseline list project.toml
2027-07-01T09:00:00Z  audit       baseline:5a1f386ccfcd045bea6e1dca  0 open  0 unknown
2027-07-01T09:00:00Z  clean       baseline:91c07d35be2246f8a03d61b2  0 open  0 unknown
  clean, current, approved by rita on 2027-07-01
2027-07-01T09:00:00Z  audit       baseline:d84b20f6715a9cce3f0e7a18  2 open  0 unknown
2027-07-01T09:00:00Z  provisional baseline:2e6f9b1047cd83a5f1b2906c  2 open  0 unknown
  provisional, revoked, approved by rita on 2027-07-01, until 2027-08-01T00:00:00Z, taken back by olga on 2027-07-01: Readers would count on 500 rows

$ kazproof baseline verify project.toml approved
baseline:91c07d35be2246f8a03d61b2  clean  verified
clean, current, approved by rita on 2027-07-01
members              127
modified             0
decided differently  0

$ kazproof report project.toml --compared-with approved
State of 2027-07-02T00:00:00Z
outstanding findings  2  (docs 2)
affected places       2
open questions        0
since 2027-07-01      new 1, reopened 1

$ kazproof fix show project.toml cause:818793e87c089de7a943c49b
fix:c2c851e69a4eca9aa4d74c65  verified  by lee, approved by kim  for cause:818793e87c089de7a943c49b
  How long export files are kept
  Say 14 days.
  I read all pages. 8 places are right now.

4 places: 4 changed
  guide/ar/export.md:3  changed
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/ar/questions.md:3  changed
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/en/export.md:3  changed
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.
  guide/en/questions.md:3  changed
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.

2027-07-01T09:00:00Z  proposed by lee
2027-07-01T09:00:00Z  approved by kim  Agrees with the product
2027-07-01T09:00:00Z  applied by lee  4 places are right now. 4 places still have the former state.
2027-07-01T09:00:00Z  awaiting_verification by lee  8 places are right now.
2027-07-01T09:00:00Z  verified by ann  I read all pages. 8 places are right now.
```

The first approval counts again. No finding, decision or correction was lost with the second one, and both states can still be verified.
