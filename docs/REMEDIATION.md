# Correct what was found

[هذا الدليل بالعربية](REMEDIATION.ar.md)

`kazproof audit` says what is wrong and `kazproof group` says what belongs together. This page is about the correction. KazProof writes proposals and patches, and it never changes a source. [Bring an old audit to an approved release](BACKLOG.md) shows all steps with an example. [The window](WINDOW.md#correct) leads through the same steps without commands.

## From a cause to a correction

| Step | Command | What it does |
| --- | --- | --- |
| 1 | `kazproof group confirm` | Somebody agrees that the findings have [one cause](AUDIT.md#causes) |
| 2 | `kazproof fix propose` | Writes the new words for every place and tries them on a copy of the state |
| 3 | `kazproof fix approve` | Somebody else agrees with the words |
| 4 | Your editor, `git apply` or your content system | A person changes the sources |
| 5 | `kazproof fix applied` | Captures the sources again and says what is true at every place now |
| 6 | `kazproof fix verify` | Somebody who wrote no part of it has the new state and the former one judged. Only this closes the findings |

`kazproof fix show` shows a correction with its history at any time, `fix reject` gives it up, and `fix list` also names the causes that nobody works on.

## What a proposal says about each place

| Answer | Meaning |
| --- | --- |
| `right with the patch` | The rules wrote new words, and with them the evidence agrees |
| `write it` | A person has to write the words, and the reason is given |
| `publish the page again` | The page is written correctly, readers still see the former version |
| `change the product` | The page repeats a valid promise, so the page must not change |
| `decide what the policy says` | Two valid policies disagree |
| `read it again after the change` | The new words are there, and no rule can tell whether they are right |
| `still wrong with the patch` | A patch of a person does not correct the place |

The rules write a new sentence only if it states one number in digits and the evidence states another one. The words around it follow the number, in English and Arabic: `1 day` and `30 days`, `7 أيام` and `30 يوما`. In Arabic, one and two change the sentence itself, so a person writes them. Versions, several numbers, hidden text, a sentence without a number and every other case are for a person. A guess would look like a correction.

A copy, a translation and a published page of the same mistake are places of the same proposal. A sentence that was right before is not touched.

## Try it before anybody uses it

The proposal is applied to a copy of the state, and the sources are evaluated there again. This shows which places would be right, and what the correction would make wrong elsewhere, such as another page that repeats the old value. If it leads to a new problem, `fix propose` exits with 1. Nothing of the trial stays.

`--words PLACE=TEXT` takes your own words for one place, with its markup as `passage` in `fix show --json` has it. The rules still write the other places. `--patch SOURCE=FILE` takes a patch that you wrote, for example for a whole paragraph. It is tried in the same way. `--dry-run` shows a proposal without recording it, and `--output FOLDER` writes one patch for each source. A patch only fits the captured files. If one of them changed since, `fix approve` refuses, and the correction has to be proposed again.

If you keep your own [list of claims](FORMATS.md#hand-written-claims), it has to follow the pages. `--claims FILE` writes a patch for it too.

Whoever writes a correction cannot approve it. An approval does not say that anything is right now. The findings stay open until the changed sources were verified.

## Record what was changed

`kazproof fix applied CONFIG FIX --actor NAME` looks at the sources again, after somebody changed them. If you keep a list of claims, change it too, and use `kazproof snapshot` and `kazproof claims` first.

A cause that somebody corrected without a proposal can be recorded in the same way, with the ID of the confirmed cause. If the pages have exactly the approved words, the editor and the approval stay. With other words, the person named by `--actor` becomes an editor, and the approval of the former words no longer counts.

| Answer | Meaning | What to do |
| --- | --- | --- |
| `is right now` | The words or the product changed, and the evidence agrees | |
| `no longer says it` | The sentence was removed, and it stands nowhere else | |
| `was changed and is still wrong` | The new words are a mistake as well. For two versions of a page this includes any other difference in the same passage | Correct it again |
| `still has the former state` | Nobody changed the page, it has a new name, or its site was not published yet | Change or publish it |
| `has to follow in the file of claims` | The page changed, and your list still has the former sentence | Record the list again |
| `is no longer read` | The project file leaves the file out now, it was never captured here, or the source of the page or of its evidence cannot be read at the moment | Capture it, or let the verifier read it |
| `is not proven` | No rule can judge the new words, or the evidence is incomplete | Somebody who did not write them uses `kazproof review decide` |
| `has to be read by the verifier` | The words say nothing about the evidence any more, a promise was deleted, a page is no longer compared, or an earlier audit did not say what it had read | `--inspected` |
| `rests on somebody who made the correction` | An editor decided that it is right, chose other evidence or left some of it out | Somebody else decides |
| `has no proof that the check finds the mistake` | Only with `fix verify`: the check does not call the former state wrong | Look at the evidence and at its selector |
| `was not changed` | The finding is gone although nothing was corrected | `kazproof review withdraw`, if it was wrong |

Published pages and other languages that no longer agree with the new words become places of the same cause. A site that still shows the former sentence keeps the cause open.

## Verify it

`kazproof fix verify CONFIG FIX --reason TEXT --actor NAME` looks at everything again and does not rely on what the editor recorded.

- **Nobody verifies the own work.** Whoever wrote a part of the correction is refused. Whoever approved the words can verify them. KazProof cannot know who sits at the keyboard, so the names are only as good as your rules for using them. `Lee`, `lee ` and `LEE` are the same person.
- **The former state is the control.** The same rules judge the captures in which the mistake was found. If they do not find it there, they have not checked it here, and nothing is closed. This also stops a selector that was pointed at a value that happens to fit.
- **All places or none.** One place that still waits keeps every finding of the cause open. So does a copy with the same mistake that nobody added, and another document that contradicts the new words.
- **A new mistake on a corrected page** makes the correction fail, and so do words that are still wrong. KazProof compares with the last capture in which the page still had the former sentence, so a mistake that already stood beside it does not count.
- **A lower severity is no correction.** If an editor lowered it, somebody else has to set it.

| Exit code | Result |
| --- | --- |
| 0 | Verified. The findings are closed and the cause is resolved |
| 1 | Failed. The findings are open again, and the next `fix applied` starts a new attempt |
| 3 | Nothing is wrong, but something is not proven or not published. Nothing was closed |

`--inspected PLACE` names a place that you read yourself because no rule can judge it. It never overrules a rule or a failed control, and the receipt counts these places.

A verified correction has two receipts, one for the new state and one for the former one, with the revisions, the number of places and the answer for each of them. If the mistake comes back later, the next audit opens the finding, the cause and the correction again. The former receipts stay. The same happens if a sentence that was removed or corrected stands on its page again, also a sentence of an earlier audit. An answer about the words that had taken its place says nothing about it, so a person looks at it again.

## Approve the result

`kazproof baseline freeze` keeps the whole state of an audit, also with open findings. An approval is a label on such a state. It says what somebody answers for, and it never changes the state.

| Label | When it fits | End |
| --- | --- | --- |
| `clean` | Nothing is open: no finding, also no accepted one, no gap, no page that nobody read, no question without an answer | None |
| `exceptions` | Nothing is open except findings that somebody accepted with `kazproof review triage --status accepted` | With the first exception, or earlier with `--until` |
| `provisional` | Something is open. The approval lists what, and needs a reason | `--until` is required |

```
kazproof baseline promote CONFIG --approver NAME --label exceptions
```

If the label does not fit, the command lists what is in the way and exits with 1. The approval is refused for whoever froze the state, worked on one of its corrections or accepted one of its exceptions. Corrections that an earlier `clean` or `exceptions` approval already covered do not count again, so a small team does not run out of people.

The newest approval counts. If it was a mistake, take it back:

```
kazproof baseline rollback CONFIG --reason TEXT --actor NAME
```

The approval before it counts again, or the one that you name. Findings, decisions, corrections and all frozen states stay as they are, and so do your pages. Putting an older edition online again is up to the tools of your site. An approval that has expired still counts as the newest one, because its release is still in use. `baseline list` shows it as `expired`, and somebody has to look at it again.

Every state that was ever frozen can be verified and reported later, whether it is approved, superseded or taken back. `baseline verify CONFIG approved` and `report CONFIG --baseline approved` use the approval that counts now, and `report CONFIG --compared-with approved` shows what has changed since.

## Findings of an earlier audit

An imported finding goes on with what people decide here. If somebody looks at the statement again and finds it wrong, that decision replaces the verdict of the archive, and the finding stays the same one. If the page was reworded since, the verdict of the archive no longer applies to it, because nobody has compared the new words.

An old audit usually names a file and a line. `kazproof review link CONFIG CAUSE --source ID --path FILE --key KEY` replaces that by a value for all statements of a cause, a finding or a list of claims. What each statement says is then read from its page, and rules decide from there on. An advice such as "Say 400 rows" is dropped as soon as a rule sees another value, and the cause gets the words of the newest evidence. Words that a person wrote for a cause stay.

A finding can also object to a statement that the old audit did not call wrong. If nobody could prove it, it is settled when the sentence is gone or when evidence supports it. If the objection was about something else, such as the style, the verifier has to read the place.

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
