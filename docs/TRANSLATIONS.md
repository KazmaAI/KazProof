# Compare translations

[هذا الدليل بالعربية](TRANSLATIONS.ar.md)

A translation can read well and say something else. "Only administrators" becomes "all users", 30 days become 14, a denial gets lost, a warning is missing, a button has another name in the program. KazProof has to know which files are versions of each other. From then on every version is compared with its original, passage by passage. The comparison works without a network, a translation service or a model. It does not judge style.

The example is a fictional help in English, Arabic and French with the texts of its program. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

```sh
cp -r examples/translated-help sample
cd sample
```

## 1. Describe the versions

Nobody has to write the table by hand. The names of the files tell most of it, and a person says whether it is right:

- `kazproof new … --language en --language ar --dry-run` shows how many pages have one in the other language, some examples, and what is left over. `--pairs yes` takes the pairs, `--pairs no` says that there are none.
- `kazproof settings pairs CONFIG` shows the same for a project that exists. `--take` writes the pairs into the project file and keeps the version before, `--none` writes `translations = []`.
- The window asks in **New check** after the languages, and has a form in **Settings** under **Documents in two languages**.

These names are recognized, in every kind of file, also below other folders:

| Original | Version |
| --- | --- |
| `en/page.md` | `ar/page.md` |
| `page.md` | `ar/page.md` |
| `page.en.md` | `page.ar.md` |
| `page.md` | `page.ar.md`, `page_ar.md`, `page (Arabic).md` |
| `English/page.md` | `Arabic/page.md`, `عربي/page.md`, `ar-SA/page.md` |
| `page.md` in one source | `page.md` in another source whose language is Arabic |

Names are only a hint, so nothing is compared before somebody said yes. As long as nobody answered, `audit`, `status` and the page **Overview** say that the languages are not compared. Letters such as `_ar` at the end of a name count only if the other page exists, or `war_ar.md` would be an Arabic page.

If no names fit, or a program and its texts belong to it, describe them:

```toml
[[translations]]
id = "help"
source = "help"
pages = [{ from = "{lang}/{page}.md", to = "{lang}/{page}.md" }]
labels = [{ source = "app", path = "{lang}.json" }]
fallback = { fr = "en" }

[[translations]]
id = "app"
source = "app"
languages = ["ar"]
catalogs = [{ from = "{lang}.json", to = "{lang}.json" }]
```

`pages` pairs documents and `catalogs` the texts of a program. The first line that fits decides, and nothing is guessed. The first language of the project is the original unless you name another one with `original`. `labels` says where the program keeps the names that the pages mention, `fallback` which language readers get where a version is missing on purpose. [Formats](FORMATS.md#translations) lists all options and the catalog formats.

## 2. Compare

```console
$ kazproof init project.toml
Created workspace for translated-help. No source was read. Continue with kazproof snapshot.

$ kazproof translations project.toml
1 version translated, 5 versions different, 1 version not proven
High  app/ar.json:11
    offline: the text “You cannot upload files without a connection.” differs: the denial is missing (en.json:8)
High  help/ar/members.md:3
    The passage “Only administrators can invite members.” differs: “administrators” became “المستخدمين”, the restriction is missing (en/members.md:3)
High  help/ar/members.md:10
    The passage “The files of a removed member are kept for 30 days.” says 30 days, the Arabic version says 14 days (en/members.md:10)
Medium  app/ar.json:5
    files: the Arabic text has no form for few (en.json:5)
Medium  app/ar.json:10
    deleted: the Arabic text leaves out “name” (en.json:7)
Medium  help/ar/backups.md
    The section “Fax” with 1 passage is missing in the Arabic version (en/backups.md:9)
Medium  help/ar/members.md:6
    The program calls “Invite” “دعوة”, which this passage does not name (en/members.md:6)
Low  help/fr/index.md
    There is no French version of en/index.md. Readers get it in English, as the project declares
Low  help/fr/members.md
    There is no French version of en/members.md. Readers get it in English, as the project declares
open  help/fr/backups.md
    There is no vocabulary for French, so only figures, code, links and the number of passages were compared
```

A lost denial in a text of the program, one number and one word each change what readers do. The Arabic numerals `٧ أيام` in the same page are right, and so is the reordered sentence about backups. Neither of them is reported.

A missing French page is mentioned with low severity, because the project declares what readers get instead. Without `fallback` it would be a gap with medium severity. The French page itself stays open. KazProof has a vocabulary for English and Arabic, so in every other language it compares figures, code, links, names in the program and the number of passages, and says that this proves nothing about the rest.

## 3. Allow what differs on purpose

Write down why a version differs, and it is a decision instead of a mistake. The rule covers this heading on this page and nothing else. If it covers nothing any more, you are told.

```diff
--- project.toml
-fallback = { fr = "en" }
+fallback = { fr = "en" }
+
+[[translations.exceptions]]
+id = "fax"
+reason = "The fax is only offered in Europe."
+pages = ["ar/backups.md"]
+headings = ["Fax"]
```

## 4. Keep the state

`translations` only looks. `audit` records an answer for each version and a finding for each difference. The owner of these findings is `translation`.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
translations different                4
translations not compared completely  1
translations as the original          2
open findings                         8  (translation 8)
not linked                            0
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof review list project.toml
0 statements waiting for a person, 1 page not compared completely

Not compared completely. Use kazproof review decide
  occ:a49cce4d6370a6543f766090  help/fr/backups.md says the same in French as help/en/backups.md
    help/en/backups.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared.
```

Somebody who knows French reads the page and confirms it. The answer holds until one of the two pages changes. With `review = true` this is required for every version.

```console
$ kazproof review decide project.toml occ:a49cce4d6370a6543f766090 --verdict supported --reason "Read against the English page" --actor claire
supported  translation  occ:a49cce4d6370a6543f766090@1
```

## 5. Change the original

The policy changes, and the English page with it.

```diff
--- help/en/backups.md
-Backups run every night. They are encrypted.
+Backups run every hour. They are encrypted.
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  help  1 passage modified

Direct effects: 2 of 3 rechecked answers
now wrong  High  for translation  help/ar/backups.md says the same in Arabic as help/en/backups.md
    help/ar/backups.md  ar
  translation: supported → contradicted. help/en/backups.md: The passage “Backups run every hour. They are encrypted.” says every hour, the Arabic version says every day.
  because of help/en/backups.md
not proven  Medium  help/fr/backups.md says the same in French as help/en/backups.md
    help/fr/backups.md  fr
  translation: supported → insufficient. help/en/backups.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared. The original changed from “Backups run every night. They are encrypted.” to “Backups run every hour. They are encrypted.”, the French version did not change since.
  because of help/en/backups.md

Not covered: 1
  help/en/backups.md:3  text without a recorded statement  Backups
Standing: 5 translations different, 1 translation not compared completely, 1 translation as the original, 0 statements waiting for a person, 9 open findings (translation 9)
```

The Arabic version says something else now, and the confirmation of the French one no longer counts, since it was about another text. A rewording that no rule can compare gives the same question: the original is newer than its version.

Then the Arabic version of the first page is corrected.

```diff
--- help/ar/members.md
-يمكن لجميع المستخدمين دعوة الأعضاء.
+يمكن للمسؤولين فقط دعوة الأعضاء.
```

```diff
--- help/ar/members.md
-لمدة 14 يومًا
+لمدة 30 يومًا
```

```diff
--- help/ar/members.md
-**إرسال**
+**دعوة**
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  help  3 passages modified

Direct effects: 1 of 1 rechecked answer
now supported  High  help/ar/members.md says the same in Arabic as help/en/members.md
    help/ar/members.md  ar
  translation: contradicted → supported. help/en/members.md: 6 of 6 passages have the same figures, denials and conditions in the Arabic version.
  because of help/ar/members.md
Standing: 4 translations different, 1 translation not compared completely, 2 translations as the original, 0 statements waiting for a person, 9 open findings (translation 9, 3 to verify)
```

The findings wait for a verification now. A corrected version never closes a finding by itself.

## What is compared

| In a version | Reported |
| --- | --- |
| Passages, sections, rows and columns of tables, steps, pictures | Missing, added, in another order, not translated, translated only in part |
| Numbers, units, prices, dates, versions, rates | Another value. Digits and separators may differ between languages, and so may equal amounts such as 2 weeks and 14 days |
| Times | Another rhythm, weekday, month or time of day, and `before` that became `after`. `2:30 pm`, `14:30` and `الساعة الثانية والنصف مساءً` are the same |
| Denials, duties, permissions, conditions, exceptions | Missing or added |
| Who may do something | A dropped "only", another group of people |
| Notices | Missing, or a weaker kind than in the original |
| Code, commands, links | Changed, or pointing to a page in the wrong language |
| Names in the program | Another name than the catalog has, and names that `[[terms]]` lists under `avoid` |
| Agreement in Arabic | Numerals, adjectives and verbs that do not fit the word they belong to |
| Program texts | Missing keys, placeholders and plural forms, and everything above that applies to short texts |
| History | Passages whose original was changed after they were translated |

Sections and sentences may stand in another order, and sentences may be joined or split. None of this is a difference.

A sentence is only called missing if nothing at its place can be its counterpart. If sentences are left on both sides, they are one question with both texts. In the same way `Only administrators` is a sure difference beside `all users`, but a question beside a sentence with words that KazProof does not know. Such questions are worded `may differ` or `could not be compared`, and nobody is blamed for them.

## What it cannot see

- Wrong words that no rule covers, such as a mistaken technical term. Add important terms to `[[terms]]`, and let a person confirm critical pages.
- Style, tone and grammar beyond the listed rules.
- The meaning in languages other than English and Arabic. These versions are never called correct by a rule, and a short extra sentence can go unnoticed. A [vocabulary](FORMATS.md#translations) can be registered for more languages.
- Whether two sentences say the same if hardly any of their words is in its vocabulary. It compares their numbers, denials and conditions and names these passages.
- Text in pictures. A page that is only a picture is not compared.
- Whether times in two time zones fit. They are named and never converted.
- Which side is right, as long as no document decides. A difference blames neither page. If the project has a [rule](FORMATS.md#comparisons-between-documents) and `kazproof compare` compared one of the two passages with a document that governs, `translations`, `next` and the window name the page to correct and that document. If the original is wrong, the finding belongs to `docs` and not to `translation`.
