# Correct what was found

`kazproof audit` says what is wrong and `kazproof group` says what belongs together. This page is about the correction. KazProof writes proposals and patches, and it never changes a source.

## From a cause to a correction

| Step | Command | What it does |
| --- | --- | --- |
| 1 | `kazproof group confirm` | Somebody agrees that the findings have [one cause](AUDIT.md#causes) |
| 2 | `kazproof fix propose` | Writes the new words for every place and tries them on a copy of the state |
| 3 | `kazproof fix approve` | Somebody else agrees with the words |
| 4 | Your editor, `git apply` or your content system | A person changes the sources |

`kazproof fix show` shows a proposal with its history at any time, `fix reject` gives it up, and `fix list` also names the causes that nobody works on.

## What a proposal says about each place

| Answer | Meaning |
| --- | --- |
| right with the patch | The rules wrote new words, and with them the evidence agrees |
| write it | A person has to write the words, and the reason is given |
| publish the page again | The page is written correctly, readers still see the former version |
| change the product | The page repeats a valid promise, so the page must not change |
| decide what the policy says | Two valid policies disagree |
| read it again after the change | The new words are there, and no rule can tell whether they are right |
| still wrong with the patch | A patch of a person does not correct the place |

The rules write a new sentence only if it states one number in digits and the evidence states another one. The words around it follow the number, in English and Arabic: `1 day` and `30 days`, `7 أيام` and `30 يوما`. In Arabic, one and two change the sentence itself, so a person writes them. Versions, several numbers, hidden text, a sentence without a number and every other case are for a person. A guess would look like a correction.

A copy, a translation and a published page of the same mistake are places of the same proposal. A sentence that was right before is not touched.

## Try it before anybody uses it

The proposal is applied to a copy of the state, and the sources are evaluated there again. This shows which places would be right, and what the correction would make wrong elsewhere, such as another page that repeats the old value. If it leads to a new problem, `fix propose` exits with 1. Nothing of the trial stays.

`--patch SOURCE=FILE` takes a patch that you wrote, for example for a whole paragraph. It is tried in the same way. `--dry-run` shows a proposal without recording it, and `--output FOLDER` writes one patch for each source. A patch only fits the captured files. If one of them changed since, `fix approve` refuses, and the correction has to be proposed again.

If you keep your own [list of claims](FORMATS.md#hand-written-claims), it has to follow the pages. `--claims FILE` writes a patch for it too.

Whoever writes a correction cannot approve it. An approval does not say that anything is right now. The findings stay open until the changed sources were verified.

## Findings of an earlier audit

An imported finding goes on with what people decide here. If somebody looks at the statement again and finds it wrong, that decision replaces the verdict of the archive, and the finding stays the same one. If the page was reworded since, the verdict of the archive no longer applies to it, because nobody has compared the new words.

## Tables that write themselves

A table of options that a person copies from the code is wrong after the next change. A generated table names its source, and KazProof compares it on every run. Describe it in the project file:

```toml
[[references]]
id = "export-options"
source = "product"
command = "records export"

[[references]]
id = "limits"
source = "product"
path = "config/limits.toml"
key = "limits"
```

Write two lines where the table belongs, in a Markdown or HTML page:

```markdown
<!-- kazproof:reference export-options -->
<!-- kazproof:end export-options -->
```

`kazproof reference CONFIG` compares all tables with the last capture of the product. It writes a patch for those that are missing or outdated and exits with 1 until every table is current.

| State | Meaning |
| --- | --- |
| `current` | The page shows what the product says |
| `outdated` | The product changed. The patch has the new table |
| `empty` | Nobody has filled the place yet. The patch has the table |
| `edited` | Somebody changed the table by hand. It is left alone unless you use `--edited` |
| `unavailable` | The source does not show all of it for certain. No table is written, and the reason is given |
| `unknown`, `broken` | The project file has no such reference, or a marker has no partner |

- **Only what is certain.** If one default is only known when the program runs, or two programs have the same name, there is no table at all. A table with a gap would look complete.
- **Its origin stays with it.** The first marker names the source, the file and a check value of the content, and `--json` adds the revision and the digest of every file behind it. The same revision gives the same bytes.
- **Names that are not for readers are left out**: hidden options, rows with `hidden = true` or similar, and everything under `[[internal]]`. The command lists them with the reason. Everything else that the table shows becomes public with the page, so choose the file and its key with care.
- **The words follow the page.** English and Arabic are built in, `words` adds others. Descriptions of options are in the language of the product, so a page in another language goes without that column.
- **A formatter may align the columns.** This does not count as a change by hand.
- **A correction leaves a generated table to its generator.** If `fix propose` finds a mistake inside of one, it names the command `reference` instead of writing a number that the next run would replace.

The audit reads a generated table like every other text. It does not trust it because KazProof wrote it.
