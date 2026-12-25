# How a verdict is reached

[هذا الدليل بالعربية](AUDIT.ar.md)

This page describes the implemented behavior of `kazproof audit` and `kazproof explain`. File formats are in [FORMATS](FORMATS.md).

## The steps

1. Capture every configured source, unless `--no-snapshot` is given. A [published site](LIVE.md) or [another system](CONNECTORS.md) is only read with `--permissions`. If a source is not read, its last capture counts with all of its gaps.
2. Find each recorded statement again. The pages of a source are read for new statements once `kazproof extract`, `compare` or `inventory` has read it for the first time. Until then only statements that you named count, and a source without any is told as never read. A report and `kazproof status` do not call the audit complete as long as there are such documents that no person reviewed either. An audit without a single statement is incomplete, exit code 3. A statement that moved keeps its identity. One that appears several times or nowhere stays unresolved.
3. Resolve each evidence selector to one exact place. Missing, ambiguous and unreadable places are results, not errors.
4. Answer each question about each occurrence separately: `behavior`, `obligation`, `publication`, `measurement` or `translation`.
5. Write new decision revisions only when something they depend on changed. Open a finding for a contradiction or conflict.

## Which evidence counts

Evidence must pass every test below. `explain` lists what was set aside and why.

| Test | Rule |
| --- | --- |
| Authority | A rule for this question, topic and target source names the authorities. Without a rule, a source answers the question named by its `role` |
| Approval | A draft never decides. A rule with `require_approval` accepts only sources marked `approved` |
| Time | The evidence is effective at the evaluation time. The start is included, the end is not |
| Scope | The evidence covers the plan, version, region and other dimensions of the statement. A dimension that only one side names is unknown |
| Rank | If one accepted source governs another under the rules, only the governing one counts |

A governing statement that a person linked with `review accept` counts like any other evidence. Its scope is that of the statement, its page and its source, and a later edition ends it. The rules compare values, denials, conditions, exceptions and strength. If nothing differs but the wording, the pair stays supported only as long as the person's confirmation covers both texts.

`within` in a rule matches the subject of a claim, a parent of it such as `retention` for `retention.days`, one of its `context` entries, or everything with `all`.

## Verdicts

| Verdict | Meaning |
| --- | --- |
| `supported` | All accepted evidence was found and agrees |
| `contradicted` | Accepted evidence states something else |
| `conflict` | Equal authorities disagree. The project has to decide |
| `partial` | The value holds, but a condition or exception was not tested. The parts are listed |
| `insufficient` | Nothing applicable, or a place, unit, range or notation that leaves doubt |
| `no_claim` | Only from the AI judge: nothing in the sentence can be right or wrong |

A missing place never becomes a contradiction. If the words of a statement name another amount than the `value` that a list gives for it, the evidence decides nothing, because it would be compared with a value that no reader sees. Prose that does not mention a value is `insufficient`. Amounts in two currencies are different, and a month cannot be compared with 30 days.

An imported verdict is carried with the basis `imported`. A statement without a checkable value needs a reviewer. When the evidence behind either changes, the decision is marked stale and a review packet is written. The old verdict is not replaced by a guess. An earlier decision never returns on its own, also not if the change is undone.

### Who has the last word

These verdicts come from rules. If [the judge](JUDGE.md) is on, they are proposals, and every output calls them "found by rules, not judged yet" until an AI agent or a person has looked. The verdict of the judge then replaces that of the rule, with the basis `judged`, and an answer of a person replaces both. If the statement, its evidence or the proof changes, the verdict of the judge waits for the judge again. It returns by itself only if everything that it rests on is as it was, for example after the judge was switched off and on. The exit codes do not depend on who judged.

If the judge says that a finding of a rule was no mistake, and nothing changed since, the finding is `withdrawn`. If somebody corrected something, it becomes `awaiting_verification` as always, because only a person can confirm a correction.

## Findings

A finding opens with a contradiction or conflict. If later evidence agrees, it becomes `awaiting_verification`. Only an independent verification closes it, and until then `audit` exits with 1. A difference between two documents is no finding yet, however clear it looks. `audit` counts it as a point to review, and it is decided like everything else once somebody has [accepted the pair](FORMATS.md#comparisons-between-documents). If the evidence contradicts the statement again, it reopens.

The owner of a finding is the side that has to act first. `audit`, `watch` and `explain` name it.

A person can decide more about a finding. New evidence does not change these decisions, and none of them says that something was corrected.

| Command | Effect |
| --- | --- |
| `review triage --owner`, `--severity`, `--impact` | Replaces the proposal of the rules for this finding |
| `review triage --status deferred` | The finding stays outstanding. `--until` opens it again at a time |
| `review triage --status accepted --until` | A known exception. It ends at its time, or as soon as the evidence changes |
| `review withdraw` | The finding was wrong, not the page. One person looked at the evidence and said so with `review decide`, and another one withdraws it |

Whoever edits a correction can neither lower the severity of its findings nor accept, defer or withdraw them.

`review search` finds one piece of work among many, by its kind, state, severity, document, language or words, also after somebody answered it. `review earlier` lists what an [earlier audit](BACKLOG.md) found, by its own numbers. `review show` shows one piece with the words of both sides, the answers that are possible now, why the others are not, and its history. For a statement it names the linked evidence and what the next evaluation answers with it. It also names what you looked at. With these names after `--seen`, an answer, `review link` or `review unlink` records nothing if somebody else changed the piece in the meantime, or named evidence for one of its statements. So give all of these names, also those of the evidence (`binding:…`).

## Causes

A mistake in one place is often copied to many. `kazproof group list` proposes which findings one correction settles together. It never records anything on its own.

| Findings | One cause if |
| --- | --- |
| About statements | They rest on the same evidence, state the same value, apply to the same case, and no person suggested different corrections. The words and the language can differ |
| From an earlier audit | It named the same lines and the same correction |
| About pages of a site | The site still shows earlier texts, so it was not published again |
| About versions in other languages | The same passage of the same original changed later |

Everything else stays apart, also if the sentences are the same. A plan, a version, a condition or another product makes another case. So does a policy that asks for what the page says, because then the product has to change and not the page. Findings from pages are otherwise joined already if one label, one rule of a style sheet or one passage explains them.

| Command | Effect |
| --- | --- |
| `group show` | Shows one cause or proposal with each finding, its places and its history |
| `group confirm` | Records a proposal, or findings of your choice with `--title`, `--mechanism` and `--remedy` |
| `group join` | Adds a finding, such as a copy that was found later |
| `group merge`, `group split` | Makes new causes. The earlier ones keep their ID and their findings, and say what became of them |
| `group withdraw` | The findings have nothing in common after all. They stay open |
| `group dispute` | Records who should act instead, and why. Every position is kept |
| `group assign` | Ends the dispute. Nobody who took part can do that |

[Correct what was found](REMEDIATION.md) continues from here.

A finding belongs to one cause at most, and every outstanding finding is in one cause or in one proposal. `workspace check` verifies that causes and findings name each other.

## Duties of the product

A policy demands something and does not describe the product. Its statements are checked against the product like those of a guide, but a contradiction belongs to the owner `product`.

A policy speaks about every version of the product, unless its `scope` names some. One captured version that breaks the duty is enough for `contradicted`. If all evidence agrees but another captured version was not compared, the answer is `partial` and names that version. Give the policy or the statement a `scope` if it does not concern old versions. Other limits, such as a plan that the policy does not name, stay an open question, because another sentence can be the exception.

A guide can be right about a duty while the product is wrong. If linked evidence answers both questions, `behavior` with a contradiction and `obligation` with `supported`, the finding about the guide belongs to `product` too, and says why. It goes to `docs` as soon as a valid policy asks for something else, for example after a new edition took effect, or when a person decides that. While nobody knows what the policy asks for, because its sentence was changed or its approval was withdrawn, the finding stays with the product.

| What changes | The findings for the product |
| --- | --- |
| The guide, in any way | Stay open, also the one about the edited sentence |
| The policy asks for less, says it differently, or drops the sentence or the whole source, while the product stays the same | Stay open, with the reason that a person has to confirm that the duty was lifted |
| A person confirms that with `review decide` or `review remove` | `awaiting_verification` |
| The product meets the duty | `awaiting_verification` |

`audit` counts duties that nobody compared with the product. Many duties bind people and not software, so this count alone does not make an audit incomplete.

## Evaluation time

`as_of` in the configuration is the default. `--as-of TIME` or `--as-of now` overrides it. A statement about a closed period is judged inside that period.

## Units and names

Numbers are compared exactly. A setting without a unit takes the unit in its own name, such as `retention_hours`, or else the unit of the claim. A name such as `max_rows` or `min_length` states a bound. `At most 5000 rows` is then wrong for a maximum of 4000, and a statement about a minimum stays undecided. The value of a plain name such as `rows` may be any number, so 4000 rows are within `at most 5000`. If such a setting is a limit, say so with `review link --limit maximum` or with `limit` in a claims file. English and Arabic digits, number words, dual forms, currencies and dates are read. A date such as 01/07/2027 is ambiguous and never decides.

## Times

A text can say how often something happens (`every night`, `weekly`, `twice a day`), on which weekday or in which month, and for how long. These are compared like numbers. `Weekly` and `every 7 days` are the same, and so are `quarterly` and `every 3 months`. `Every month` and `every 30 days` are not the same, but nobody can tell whether one contradicts the other, so documents that differ in this way become a question.

A time of day is the same in both notations, so `5 pm` is `17:00`. `5:30` alone can mean the morning or the evening and never contradicts `17:30`, unless the text shows that it writes 24 hours, as `09:30` does. Zones such as UTC are not converted.

`Until 1 July` and `from 1 July` contradict each other if there is nothing more to the statement than the date. `Before 14 days` contradicts `after 14 days`. If a rule has another value before and after a date, each part is compared with what applies [at the time of the evaluation](#evaluation-time).

## Commands and options

An option with the right name proves nothing about a sentence. Each property that a sentence states is compared with the code: existence, default, condition of the default, limits, choices, unit, kind of value, requirement, order against variables and settings files, exclusion, repetition, short names, and the described effect.

| The sentence | The answer |
| --- | --- |
| States a property that the code contradicts, or an option that does not exist | `contradicted`, with the value from the code |
| States only properties that the code confirms | `supported` |
| States one of several conditional defaults as the default | `contradicted`. With its condition, only that case is compared |
| Says more than the rules compare | `insufficient`. The reason names what was confirmed and quotes the help text of the program |
| Repeats the help text in other words | `supported`. The opposite word, such as `keep` for `delete`, or a denial makes it `contradicted` |
| Names an option together with its command, such as `records export --days` | Judged as a sentence about that option |
| Shows a part of a command, such as `records export --days 7` without its file name | `insufficient`, because prose may shorten. A code sample has to be complete |
| Is a command in a code sample | `supported` if the program accepts it, `contradicted` with the reason if it refuses |

In a table, the heading of the column decides what a cell means. `required` or `none` under `Default` is no value but says that there is none, and `whole number` or `text` under `Type` is compared with what the option takes.

The help text is a statement of the program about itself. An option whose value no code uses is never supported by its help text alone.

A command is checked against names, required values, choices, number formats, limits and exclusions. That it is accepted does not say that it does what the page promises.

## Results of recorded runs

A `receipt` selector reads JUnit XML or a JSON file with `"format": "kazproof.receipts"`, `"schema": 1` and a list of `receipts`. A run supports a statement only when it passed and names its date and revision. A percentage also needs its population. A population, period or version in the sentence has to match the run, and so does the `scope` of the run. `max_age_days` under `[figures]` in the project file ends a run after that many days. A test that was only defined, skipped or stopped proves nothing. A passed run that records no value does not confirm a number in the sentence. A failed one contradicts it.

`review link --run NAME` says that a recorded test covers a statement. For a duty the run has to have tested the captured revision of the product, if its source is a `git` repository. A new revision makes the answer `insufficient` until the test runs again. A failed run of an earlier revision keeps the answer `contradicted`.

## Pages of a site

With `[[sites]]` every written page is one more statement: readers of the site get it as it was written. The question is `publication` and the owner is `publication`, whatever the page itself is about. The answer is `supported` if nothing differs, `contradicted` with every difference listed, and `insufficient` if the page, its style sheet or an expression in it could not be read. A page that was not captured never counts as missing.

Each difference opens its own finding, with a type such as `publication/value`. Differences with the same cause, for example one rule of a style sheet or one old label, share a finding that lists its pages. It moves to `awaiting_verification` when the last page has lost it. If the project no longer compares two pages that are both still there, for example after its languages were changed, nobody corrected anything: the finding becomes `uncompared`, is counted apart and opens again with the comparison. A finding that a person accepted opens again if a further page shows the difference.

What could not be read is neither right nor gone. If a page, a folder, a list, a picture or the target of a link cannot be read any more, the difference stays listed with the words `Not checked again`, the answer is `insufficient` and the finding stays open. The same holds for a page of the site that nobody wrote and for a version whose original cannot be read. As soon as the file can be read, or the link to it is gone, the difference is judged again.

`review decide` with the ID of a finding answers for its difference only, and every other difference stays open. With the ID of the decision or of the page it can accept the page as it is, until its text or the site changes. A lasting exception belongs into `[[sites.omissions]]`, where it has a reason and a limit. [Compare a site](SITES.md) lists what is compared and what cannot be seen.

An old text is only called old if a capture had it, so the history of the written source matters. Captures between two audits count too.

## Versions in other languages

With `[[translations]]` every version of a page or catalog is one more statement: it says the same as its original. The question and the owner are `translation`. The answer is `supported` if nothing differs, `contradicted` with every difference listed, and `insufficient` if a part could not be compared, for example because KazProof has no vocabulary for the language. The types of the findings start with `translation/`. The rules for shared causes, returning differences and pages that cannot be read are the same as for the pages of a site.

If an original changes, KazProof looks at the versions of that passage. A version that states the old value is wrong. A version that did not change since the original was reworded is a question for a person, also if its values still fit. `kazproof review list` names every version that no rule could compare completely, and `review decide` confirms one until either text changes. A lasting exception belongs into `[[translations.exceptions]]`.

Whether the original itself is right is another question. It is answered by the statements on that page, as for every other page.

## Public names without a statement

Every sentence of a guide can be right while a new option is missing from it. After each audit the public names of the product are compared with the statements that readers see: programs, commands, options and arguments from the code, and the entries of registries that the project file names. `kazproof inventory` lists the result.

| State | Meaning |
| --- | --- |
| `documented` | At least one current statement on a publication or translation page is about it |
| `elsewhere` | Only described for another command that shares the same declaration |
| `example` | Only used in a command of a code sample |
| `undocumented` | None of these. A list of names, a link, a usage summary, a draft and a policy do not count |
| `hidden` | The product does not show it itself, for example an option without help on purpose |
| `internal` | Left out by a rule under `[[internal]]` that gives a reason |

An undocumented name makes the audit incomplete, exit code 3, and prevents an approval as `clean`. `watch` reports each new one once. It is not a finding, because nothing that is written is wrong. A program or registry that could not be read completely is reported too, since its missing names are unknown.
