# Check one release on all its surfaces

[هذا الدليل بالعربية](RELEASE.ar.md)

A release is more than its code. There are promises, help pages, translations, the edition for the version before, and the pages that readers open. The same number stands on many of them, and not every place that says something else is wrong. This guide changes one product and shows who has to act on what.

The example has a product with two plans and three languages. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one. What each change should lead to was written down by hand before the first run, for every place, in `tests/fixtures/one-release-scenarios.toml`.

```sh
cp -r examples/one-release sample
cd sample
```

| Folder | What it is |
| --- | --- |
| `product`, `product-1` | The settings of version 2 and of version 1 |
| `policy` | What the company has promised: 30 days for the Regulated plan |
| `guide`, `guide-1` | The help for version 2 in English, Arabic and French, and the old help for version 1 |
| `site` | The published help |

`claims.toml` lists the sentences about the retention time, where each of them stands and what decides it.

## 1. Before the change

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
```

Everything holds that KazProof can compare. It knows no French words, only the figures, code and links of these pages, so it asks a person. Without this answer the release would stay incomplete.

```console
$ kazproof review list project.toml
0 statements waiting for a person, 2 pages not compared completely

Not compared completely. Use kazproof review decide
  occ:2d2f2049bf78980265bafc25  guide/fr/delete.md says the same in French as guide/en/delete.md
    guide/en/delete.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared.
  occ:96c89f28872a0776d7c0c08d  guide/fr/keep.md says the same in French as guide/en/keep.md
    guide/en/keep.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared.
```

```console
$ kazproof review decide project.toml occ:2d2f2049bf78980265bafc25 --verdict supported --reason "Read both pages" --actor sam
supported  translation  occ:2d2f2049bf78980265bafc25@1

$ kazproof review decide project.toml occ:96c89f28872a0776d7c0c08d --verdict supported --reason "Read both pages" --actor sam
supported  translation  occ:96c89f28872a0776d7c0c08d@1

$ kazproof audit project.toml --no-snapshot
Evaluated at 2027-07-02T00:00:00Z
supported                        20
pages shown as written           6
translations as the original     4
open findings                    0
not linked                       0
statements waiting for a person  0
```

## 2. The product changes

Somebody shortens the retention time for all plans.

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
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  product  2 values modified

Direct effects: 13 of 19 rechecked answers
now wrong  Medium  for product  Les données de la formule Réglementée sont conservées pendant 30 jours.
    guide/fr/keep.md:5  fr
    site/fr/keep/index.html:12  fr
  behavior: supported → contradicted. regulated-days: stated 30 days, observed 14 days.
  because of product/plans.json
now wrong  Medium  for docs  Les données sont conservées pendant 30 jours.
    guide/fr/keep.md:3  fr
    site/fr/keep/index.html:11  fr
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml
now wrong  Medium  for docs  Records are kept for 30 days.
    guide/en/keep.md:3  en
    site/en/keep/index.html:11  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml
now wrong  Medium  for product  Records on the Regulated plan are kept for 30 days.
    guide/en/keep.md:5  en
    policy/support.md:3  en
    site/en/keep/index.html:12  en
  behavior: supported → contradicted. regulated-days: stated 30 days, observed 14 days.
  because of product/plans.json
now wrong  Medium  for product  تُحفظ السجلات في الخطة المنظَّمة لمدة 30 يومًا.
    guide/ar/keep.md:5  ar
    site/ar/keep/index.html:12  ar
  behavior: supported → contradicted. regulated-days: stated 30 days, observed 14 days.
  because of product/plans.json
now wrong  Medium  for docs  تُحفظ السجلات لمدة 30 يومًا.
    guide/ar/keep.md:3  ar
    site/ar/keep/index.html:11  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml

Related: 2 statements in 2 groups, not rechecked
  1  the same text of “Records are kept for 30 days.”
  1  the same subject retention.days
Standing: 13 contradicted, 7 supported, 6 pages shown as written, 4 translations as the original, 0 statements waiting for a person, 13 open findings (docs 6, product 7)
```

Two different things happened. Nobody has promised the default, so the six places that name it are outdated and belong to `docs`. The time for the Regulated plan is promised. The guide repeats that promise and is right. The product breaks it, so these places and the policy itself belong to `product`. The help for version 1 is not in the list, because version 1 has not changed.

## 3. The guide is not the problem

Somebody makes the guide agree with the product.

```diff
--- guide/en/keep.md
-Records on the Regulated plan are kept for 30 days.
+Records on the Regulated plan are kept for 14 days.
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  guide  1 passage modified

Direct effects: 5 of 6 rechecked answers
now wrong  High  for publication  Readers get guide/en/keep.md as written at site/en/keep/index.html
    guide/en/keep.md  en
  publication: supported → contradicted. site/en/keep/index.html: The passage “Records on the Regulated plan are kept for 14 days.” differs: “14” became “30”. The site shows the text of revision content:cf8323032a9e.
  because of guide/en/keep.md
now wrong  High  for translation  guide/ar/keep.md says the same in Arabic as guide/en/keep.md
    guide/ar/keep.md  ar
  translation: supported → contradicted. guide/en/keep.md: The passage “Records on the Regulated plan are kept for 14 days.” says 14 days, the Arabic version says 30 days.
  because of guide/en/keep.md
now wrong  High  for translation  guide/fr/keep.md says the same in French as guide/en/keep.md
    guide/fr/keep.md  fr
  translation: supported → contradicted. guide/en/keep.md: The passage “Records on the Regulated plan are kept for 14 days.” says 14 days, the French version says 30. 1 more could not be checked.
  because of guide/en/keep.md
lost its place  Medium  Records on the Regulated plan are kept for 30 days.
    guide/en/keep.md:5  en
  behavior: was contradicted. the statement is no longer in en/keep.md
  because of guide/en/keep.md
lost its place  Medium  Records on the Regulated plan are kept for 30 days.
    guide/en/keep.md:5  en
  obligation: was supported. the statement is no longer in en/keep.md
  because of guide/en/keep.md

Not covered: 1
  guide/en/keep.md:5  text without a recorded statement  Keep records

Related: 15 statements in 2 groups, not rechecked
  2  the same text of “Records on the Regulated plan are kept for 30 days.”
  13  the same subject retention.days
Standing: 13 contradicted, 7 supported, 1 page shown differently, 5 pages shown as written, 2 translations different, 2 translations as the original, 2 statements waiting for a person, 16 open findings (docs 6, product 7, publication 1, translation 2)
```

The seven findings for the product stay open, because the promise is still broken. The sentence that is gone needs a person, and the translations no longer say what the English page says.

Put the sentence back and keep the promise instead.

```diff
--- guide/en/keep.md
-Records on the Regulated plan are kept for 14 days.
+Records on the Regulated plan are kept for 30 days.
```

```diff
--- product/plans.json
-    {"id": "regulated", "retention_days": 14}
+    {"id": "regulated", "retention_days": 30}
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  guide  1 passage modified
  product  1 value modified

Direct effects: 11 of 17 rechecked answers
not proven  High  guide/fr/keep.md says the same in French as guide/en/keep.md
    guide/fr/keep.md  fr
  translation: contradicted → insufficient. guide/en/keep.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared.
  because of guide/en/keep.md
now supported  High  Readers get guide/en/keep.md as written at site/en/keep/index.html
    guide/en/keep.md  en
  publication: contradicted → supported. site/en/keep/index.html: readers get what was written, 3 of 3 passages were compared.
  because of guide/en/keep.md
now supported  High  guide/ar/keep.md says the same in Arabic as guide/en/keep.md
    guide/ar/keep.md  ar
  translation: contradicted → supported. guide/en/keep.md: 3 of 3 passages have the same figures, denials and conditions in the Arabic version.
  because of guide/en/keep.md
now supported  Medium  Les données de la formule Réglementée sont conservées pendant 30 jours.
    guide/fr/keep.md:5  fr
    site/fr/keep/index.html:12  fr
  behavior: contradicted → supported. regulated-days: stated 30 days, observed 30 days.
  because of product/plans.json
now supported  Medium  Records on the Regulated plan are kept for 30 days.
    guide/en/keep.md:5  en
    site/en/keep/index.html:12  en
  behavior: gone → supported. regulated-days: stated 30 days, observed 30 days.
  because its place was missing before this source changed
now supported  Medium  Records on the Regulated plan are kept for 30 days.
    guide/en/keep.md:5  en
  obligation: gone → supported. regulated-duty: stated 30 days, observed 30 days.
  because its place was missing before this source changed
now supported  Medium  Records on the Regulated plan are kept for 30 days.
    policy/support.md:3  en
  behavior: contradicted → supported. regulated-days: stated 30 days, observed 30 days. regulated-days-1: stated 30 days, observed 30 days.
  because of product/plans.json
now supported  Medium  تُحفظ السجلات في الخطة المنظَّمة لمدة 30 يومًا.
    guide/ar/keep.md:5  ar
    site/ar/keep/index.html:12  ar
  behavior: contradicted → supported. regulated-days: stated 30 days, observed 30 days.
  because of product/plans.json

Related: 7 statements in 1 group, not rechecked
  7  the same subject retention.days
Standing: 6 contradicted, 14 supported, 6 pages shown as written, 1 translation not compared completely, 3 translations as the original, 0 statements waiting for a person, 16 open findings (docs 6, product 7, publication 1, translation 2, 10 to verify)
```

A clean comparison is not a verification. The findings wait until somebody has checked the correction. The French page needs a person again as well, because an earlier answer never returns on its own.

## 4. Right in the source, wrong for readers

A new style sheet hides warnings on small screens. A translator writes that all users can delete records, and the site shows exactly that.

```diff
--- site/site.css
-.warning { border: 1px solid }
+.warning { border: 1px solid } @media (max-width: 600px) { .warning { display: none } }
```

```diff
--- guide/ar/delete.md
-يمكن للمسؤولين فقط حذف السجلات. لا يمكن التراجع عن ذلك.
+يمكن لجميع المستخدمين حذف السجلات. لا يمكن التراجع عن ذلك.
```

```diff
--- site/ar/delete/index.html
-<div class="warning"><p>يمكن للمسؤولين فقط حذف السجلات. لا يمكن التراجع عن ذلك.</p></div>
+<div class="warning"><p>يمكن لجميع المستخدمين حذف السجلات. لا يمكن التراجع عن ذلك.</p></div>
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  guide  1 passage modified
  site  2 passages modified

Direct effects: 4 of 7 rechecked answers
now wrong  High  for publication  Readers get guide/ar/delete.md as written at site/ar/delete/index.html
    guide/ar/delete.md  ar
  publication: supported → contradicted. site/ar/delete/index.html: “يمكن لجميع المستخدمين حذف السجلات. لا يمكن التراجع عن ذلك.” is not shown on screens up to 600 px, site.css:1 hides it.
  because of guide/ar/delete.md
now wrong  High  for publication  Readers get guide/en/delete.md as written at site/en/delete/index.html
    guide/en/delete.md  en
  publication: supported → contradicted. site/en/delete/index.html: “Only administrators can delete records. This cannot be undone.” is not shown on screens up to 600 px, site.css:1 hides it.
  because of site/site.css
now wrong  High  for publication  Readers get guide/fr/delete.md as written at site/fr/delete/index.html
    guide/fr/delete.md  fr
  publication: supported → contradicted. site/fr/delete/index.html: “Seuls les administrateurs peuvent supprimer des données. Cette action est définitive.” is not shown on screens up to 600 px, site.css:1 hides it.
  because of site/site.css
now wrong  High  for translation  guide/ar/delete.md says the same in Arabic as guide/en/delete.md
    guide/ar/delete.md  ar
  translation: supported → contradicted. guide/en/delete.md: The passage “Only administrators can delete records.” differs: “administrators” became “المستخدمين”, the restriction is missing.
  because of guide/ar/delete.md
Standing: 6 contradicted, 14 supported, 3 pages shown differently, 3 pages shown as written, 1 translation different, 1 translation not compared completely, 2 translations as the original, 0 statements waiting for a person, 18 open findings (docs 6, product 7, publication 2, translation 3, 10 to verify)
```

The hidden warning is one finding for three pages, with the owner `publication`. The wrong Arabic sentence belongs to `translation`. The page shows what the translator wrote, so comparing the page with its source alone would not find it. The section for the support team is missing on all three pages as well, but `project.toml` says that this is on purpose.

## What this does not decide

- The owner is where to look first. KazProof does not know whether a promise or a product should change.
- Findings with the same cause are listed next to each other, one for each sentence and place. They are not yet joined into one task.
- A release can need more than these comparisons. [Audit reference](AUDIT.md) says what each verdict covers.
