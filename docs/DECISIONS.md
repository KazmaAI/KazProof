# Decision record

States are owner-confirmed, initial design, proposed or pending. An initial design is a reversible working choice. Document a change with decision ID, date, actor, context, outcome, affected tasks, migration and the superseded ID. Preserve old entries. Cite the actual authorization for any release decision.

## D001 · Identity and purpose · owner-confirmed

KazProof is the independent product name. Build a portable documentation verification engine for both code-backed and document-only collections, with incremental observation, bilingual support and short and detailed reports. Existing work should be reusable without forced re-audit. Applies to all stages.

## D002 · Visibility and data · initial design

Use a private repository during planning. Keep external audit archives private and out of source control. Only explicitly approved examples may later be shared. Use synthetic equivalents for all reproducible tests. No credentials, live installs, paid services or production changes are needed. Applies to S00, S02, S09 and S12.

## D003 · First implementation · initial design

Use a Python 3.11+ library with a thin CLI, SQLite, a content store and TOML configuration. Prefer standard-library primitives for the first milestone. Add optional parsers or rendering libraries through versioned interfaces with dependency review. Revisit only after measuring scale, packaging and localization. Applies to S01–S11.

## D004 · Quality and trust · initial design

Preserve immutable history, lineage and scope. Keep evidence freshness independent of verdict. Record uncertainty. Use an advisory observer while resolving findings. Require independent verification for closure and approval for promotion. Treat old conclusions as attributed evidence until confirmed. Applies to S02–S10.

## D005 · Delivery order · initial design

Prioritize a deterministic end-to-end observer on imported and hand-authored records. Follow with new extraction, richer audits, reports, remediation, assistance, integrations and large collections. This makes change detection testable before scaling semantic work. Applies to S01–S12. An early release candidate still needs the S12 controls.

## D006 · Collaboration · initial design

Version a single work order and per-task event histories inside Git. Record work commits before their receipts. Use full-history merges and review branch state on arrival. The tracker is a contributor tool and is not the product's findings database. Applies to S00 onward.

## D007 · Reuse the local audit engine · initial design

S01-01 includes the owner's requested portable extraction of existing audit code. Keep the legacy ID formula, grouping, ledger checks, line-impact analysis, page review and numeric comparisons executable on fictional inputs. Drop installation-specific paths, pins, release rules, source discovery and writes. The [preview contract](PREVIEW.md) is deliberately narrower than the planned persistent engine. Preserve compatibility tests as S01–S04 add project configuration, native identities, storage and snapshots. No changes to the original archive or its historical decisions.

## D008 · Separate engineering exits from independent acceptance · owner-directed

22 December 2026. The owner asked for one continuous implementation mission, with an independent audit by another agent afterwards, and allowed implementation and acceptance to be tracked as separate tasks. Each stage review is now two rows. The builder's engineering exit unlocks the next stage. The independent acceptance stays pending, is never recorded by the builder and is required by S12-03. The measured model pilot (S09-06) and the owner's distribution decisions (S12-04) are separate rows for the same reason. No gate was removed. Supersedes the single review row per stage. Applies to S01–S12.

## D009 · Permissions stay outside the project file · initial design

22 December 2026. `access` in a project file accepts only `false`, as before. A branch under review can edit that file, so it can never grant itself network, execution, external tools or model access. The operator grants a permission through a separate policy file named on the command line. New optional keys may be added to project schema 1 as long as no existing key changes its meaning. An older release refuses a file with keys it does not know. Applies to S02, S06, S09–S11.

## D010 · Workspace format · initial design

22 December 2026. SQLite in rollback-journal mode with full synchronization, one writer, append-only revisions and an event digest chain. Content sits beside it in files named by digest. Derived tables can always be rebuilt from history. The workspace format number and the wire schema are independent. Upgrades are explicit and save the old database first. Alternatives were a write-ahead log, which adds files that a copy can miss, and one JSON file per record, which has no transaction. Applies to S01–S11.

## D011 · Decisions, staleness and baselines · initial design

22 December 2026. There is one decision per statement place and question. It stores a key over everything it rests on: the statement, evidence content and its surroundings, rules, scope and engine version. A different key makes it stale. Statements with a checkable value are then decided again. For all others a review packet is written and the old verdict stays visible as stale. Imported verdicts are carried under their own label and never become verified by themselves. Baselines name every member by digest and are proven by deciding again. The alternative was to store a freshness flag, which can be wrong whenever a writer forgets it. Applies to S03–S08.

## D012 · Change observation · initial design

22 December 2026. `watch` compares with the last completed evaluation, never with the last snapshot, so an interrupted run hides nothing. It follows recorded references from each change to the answers that rest on it and rechecks only those. All direct effects are listed. Related statements are summarized and never presented as wrong. A full recheck gives the same answers, and any difference is reported as an engine defect. `impact` runs the same code in a transaction that is rolled back. The alternative of a separate prediction was rejected, because it could differ from what happens. Applies to S04, S08 and S10.

## D013 · Statements from pages · initial design

23 December 2026. Rules and language packs split pages into statements. They need no model, give the same result everywhere and state a reason for each disposition. A sentence they do not recognize is counted as unclassified and waits for a person. A sentence is split only where each part is clearly an assertion of its own. A claim is identified by its text, context and scope, so evidence is never reused under another heading or plan by accident. The rules miss meaning that needs world knowledge. An optional model can propose more in S09, with the same review. Applies to S05–S07.

## D014 · Comparison of documents · initial design

23 December 2026. A comparison between two texts is a proposal, because equal words do not prove an equal subject. It never opens a finding. A person confirms the subject once, and from then on the evaluation decides by rule and follows both statements. The match uses words, values, scope and time with fixed thresholds, so it is reproducible and can explain itself. Words of other languages are matched through a table in their language pack and through project terms. An unknown word lowers the score and is never guessed. An answer is bound to both texts. It is carried to the next edition only for unchanged sentences. Two alternatives were rejected: deciding from a similarity score alone, because it would open false findings, and asking again for every edition, because reviewers would confirm unchanged text without reading it. Applies to S05, S06 and S08.

## D015 · Figures and dates · initial design

23 December 2026. A figure is doubted for what it leaves out, never for its value. A page that states a share, an improvement or a speed has to say how it was measured, because nobody can check or renew it otherwise. KazProof lists what is lacking as a proposal that a person can dismiss, and opens no finding. The alternative of asking for evidence for every number was rejected, because prices, limits and duties are decided and not measured. A recorded run has to name the same population, period and version as the sentence. Equal values are not enough, because a current run could otherwise certify an old claim. A version that the run only knows as a commit does not count, unless its `scope` names the version. The strict reading costs a few extra answers of `insufficient` and never a false `supported`. No age limit is set by default, since only the owner knows how fast a figure gets old. Applies to S05, S07 and S09.

## D016 · Command lines read from code · initial design

23 December 2026. The behavior of a command line is read from the source code and never by running the program or importing its modules. The code under review is untrusted, its dependencies may be missing, and a run shows one path only. The reader follows declarations and values symbolically within a step budget. What it cannot follow is marked as open, and no answer rests on it. Alternatives were the parsed output of `--help`, which needs execution and hides defaults set behind the parser, and a declared interface file, which drifts like any document.

Links between sentences and options are made automatically, because an audit where a person links thousands of sentences would not be done. They count as evidence only for what the code states. A person can replace or refuse every link. The rules for sentences are lists of patterns in the language packs. They recognize a limited way of writing, so unknown wording stays with a person. Tests compare the reader with the parsers that the same code builds, because labels alone could share a misunderstanding with the rules. Support is limited to Python until another language is requested, the facts themselves do not depend on it. Applies to S06 and S07.

## D017 · Public names and duties · initial design

23 December 2026. A page can only be checked for what it says. What it leaves out is found from the other side, by comparing the public names of the product with the statements that readers see. A gap makes an audit incomplete and opens no finding, because no written sentence is wrong and only the owner knows whether the omission is intended. An intended one is declared with a reason in the project file, where a review sees it. The alternative of guessing from names or comments what is internal was rejected. Mere appearance of a name does not count as documentation, since usage summaries and lists of links would hide most gaps. For registries only the name can be matched, so that check is weaker and the documentation says so.

A finding about a duty rests on two sides, the policy and the product. It moves on only if the product changes or a person confirms that the duty was lifted. An edit of the policy alone keeps it open, even if both texts agree afterwards. Without this rule the easiest way to close a defect would be to rewrite the demand. Applies to S06 and S08.

## D018 · Written and published pages · initial design

23 December 2026. A page of a site is checked against the written page behind it, passage by passage, and not only by looking for known claims. A sentence that nobody recorded can disappear too. The captured pages, the style sheets and the label files are read as files. Nothing is rendered, so no browser is needed and the result is the same everywhere. The price is that text written by scripts and some selectors cannot be judged. Both are reported as open and never as correct.

The mapping between pages is declared and never guessed, since a wrong pair would produce convincing but false findings. Text that a site leaves out on purpose needs a declared omission with a reason. It covers absent and hidden text only, so it can never excuse a wrong number.

The comparison knows every earlier content of a written page and label file, not only the last ones. This is what separates an old text from an unknown one, and it makes an incremental run and a full run agree. Differences with one cause are one finding with many pages. Otherwise a single rule of a style sheet would fill the list and nobody would read the rest. Applies to S06, S07 and S08.

## D019 · Versions in other languages · initial design

23 December 2026. A version is compared with its original passage by passage, with rules and a vocabulary in the language pack. Sentences are paired by meaning, figures, code and place, and the pairs are checked for what readers act on: values, times, denials, duties, conditions, groups of people, notices, code, names in the program. A second machine translation as a yardstick was rejected, because it needs a service or a model, gives another result with each version and hides which rule spoke. The price is that a wrong word outside of the rules is not found. The guide says so, and `review = true` asks a person for every version.

The bias is towards certainty in both directions. A difference is only called certain if both texts can be read. Otherwise it is an open question. A language without a vocabulary is never called correct. Which files belong together, which language readers get instead and what differs on purpose is declared and never guessed. Each exception needs a reason and is reported once it covers nothing.

What is told about a passage must not depend on the passages around it or on the order of Python's sets. Tests put labelled sections together at random and repeat all labelled collections with other hash seeds. If a rule changes a result, its version has to be raised, because workspaces compare again only what an older version of the rules had compared. A test holds the results of the labelled collections and refuses a change without a new version. Applies to S06, S07 and S09.

## D020 · Reading published sites · initial design

23 December 2026. A source of the kind `live` is read with the standard library, one request after the other, only below its address and only with a permission file that D009 describes. The file names project, source, origin and an end, and it is refused inside of the project or its repository. The network code is one module, loaded after the permission was checked. A test holds that boundary.

Pages are not rendered. A browser as a dependency was rejected: it executes foreign code, needs a sandbox and gives another result with each version. A page without text before its scripts is a gap, and a folder that a browser wrote can be compared instead. A pool of parallel requests was rejected too, because it strains a foreign server for little gain.

Everything that could make a sample look complete is a gap: limits, refusals, redirects of an expected page, languages and queries that show something else, a change during the capture. The project says which pages it expects, so a page that nobody links to is asked for as well. Only an answer proves that a page is gone. Without a permission the last capture stands with its gaps, for `max_age_days`. The age counts from the last reading, also if nothing had changed. Applies to S06, S08, S10 and S11.

## D021 · What cannot be read · initial design

23 December 2026. A difference between pages names the files that decide it. If one of them cannot be read later, the difference stays as an open question and its finding stays as it is, until the file can be read or nothing leads to it any more. Before, the disappearance of a file looked like the disappearance of the defect: a folder without permission or a server that was down for an hour moved findings to `awaiting_verification`.

A simpler rule was tried and rejected. If every file that cannot be read keeps the findings that name it, a dead link stays a finding after the author removed the link, because a published site only knows what it was asked for. So only files count that the comparison still looked for. Applies to S06, S08, S10 and S11.

## D022 · Who has to act · initial design

23 December 2026. The owner of a finding is the side that has to act first, and not always the side on which the wrong sentence stands. If the product contradicts a guide and an approved policy asks for what the guide says, the finding belongs to the product. Before, every such finding went to the documentation, and following it would have documented a broken promise. Such a finding does not move on when only the guide or the policy is edited. The owner belongs to the finding and not to the decision, because it depends on two answers. So a new answer about the policy moves the owner and does not make a decision about the product outdated.

A policy that names no version is taken to concern every captured version of the product. For a guide the same silence stays a question, because a guide is usually written for one version. So a duty is broken by one version and only met by all of them. The alternative, to treat both alike, left broken duties undecided in every project that names its versions. The other limits of scope stay a question for both.

Reading pages and recording claims by hand can happen in any order. Both now look for a recorded statement where it stands now, with the same function. Applies to S06, S07 and S08.

## D023 · One view for every format · initial design

23 December 2026. All formats of a report are made from one versioned view, and no format reads the workspace. The view holds rows and totals. The totals are counted from the rows and counted again whenever a view is read, so a file whose numbers do not match its rows is refused. The other way, to let each format count what it shows, is how two formats begin to disagree.

- **A finding is not a place.** One finding can concern many pages. `outstanding` counts findings, `affected` counts each of their places. Both are shown, because the first is the work and the second its extent.
- **Withdrawn, accepted and closed findings stay in the view** with their status and reason. They are never counted as outstanding. A correction that nobody has verified still is.
- **Every text names the sources that it can quote** in `rests_on`, over all its revisions. A reason about a public page can quote an internal policy. An export for others needs this to decide what it may show, and it cannot be found out from the text afterwards.
- **A report needs an evaluation that still holds.** It is not brought up to date silently, because a report that changes the state cannot be repeated.
- **A selection is part of the report** and counted. A part of the findings must not look like all of them.
- **CSV cells that a spreadsheet would run** get an apostrophe in front. The JSON files keep the exact text.

Exit code 0 means that the report was written. Whether the audit is complete stands in the report. Applies to S07, S08 and S10.

## D024 · One document for every readable format · initial design

23 December 2026. What a report says to people is composed once, as a document of headings, tables and boxes without any markup. HTML, Markdown and later PDF only write it down. Two writers that each choose their content would soon tell different things.

- **Brief and detailed reports are always written together.** Each number of the brief report is a link to its rows, and a link needs a target. There is no option for one of them alone.
- **Text of the tool and text of others are different types.** A writer cannot forget to escape a quotation, because a quotation is never a plain string. Quotations carry their language, and with it their direction.
- **No scripts.** Filters are rules of the style sheet, the only style allowed by the content policy of the page is the one inside of it. A report from an audit of somebody else's pages must be safe to open.
- **Fixed texts have both languages next to each other** in one catalog. Tests run KazProof's own comparison of catalogs on it. Explanations that contain values and quotations come from the rules in English, and an Arabic report marks them as quotations instead of leaving them out. A translation of all rule messages would have to keep pace with the rules, and its errors would look like evidence.
- **Findings are explained together** if side, severity, status and deciding evidence are the same. The rows and IDs stay separate. A shared cause that a person recorded takes precedence.

Applies to S07, S11 and S12.

## D025 · Reports for others name what they show · initial design

23 December 2026. A report for an audience is made from a list of what it may show, not of what it must hide. A field that nobody thought of is then missing from the public report instead of public. The list lies in the permission file and not in the project, because everybody who proposes a change can edit the project.

- **A text belongs to every source that it can quote.** The view records them for each row, over all revisions of its evidence. Looking for secret words in the finished file would find only the words that somebody thought of. One rule remains that looks at words: explanations sometimes repeat a remark or a name, so both are searched in them.
- **Hidden rows are not counted.** The report says which kinds of details it leaves out, never how many. A number of hidden findings is information about them.
- **All formats are written from the prepared view.** No writer knows about permissions, so none can forget one.
- **PDF, XLSX and SARIF are written with the standard library.** The packages that could do it bring parsers, native code and frequent security updates for a part of the formats that a report never uses. The price is own code for fonts, line breaks, Arabic letter forms and the order of mixed text. It is compared with the ICU library, Chrome, Excel, LibreOffice and two PDF readers, and tests keep the results.
- **Fonts are neither shipped nor downloaded.** A PDF takes them from the computer or from `--font`, and names every sign that it could not show. Shipping one would add a license and several megabytes to a package that most people use without PDF.
- **The HTML report stays the accessible one.** The PDF has text that can be searched and copied, but no tags for screen readers. Adding them is possible later without a change to the document model.

Applies to S07, S10 and S11.

## D026 · Rules propose causes, people decide them · initial design

23 December 2026. A list of 300 findings that needs 12 corrections is unusable, and a list of 12 that hides three different problems is wrong. The rule therefore looks at what decides a finding: evidence, stated value, case and suggested correction. Equal words are not among them.

- **Reading never records a cause.** The ID of a proposal comes from its content. If the findings changed since somebody looked at it, confirming it is refused instead of applied to something else.
- **Merging and splitting make new causes.** The earlier ones are kept with their findings and are never edited to fit. Every ID in an old report can still be looked up, with the reason for the change.
- **A finding has one cause.** Otherwise the counts of a report would not add up, and closing one cause would close half of another. An imported audit that lists a finding twice keeps the first group, and the import says so.
- **Decisions of people are stored apart from what the rules derive.** A later evaluation applies them again. Before, a new value of the product would have reset the owner that somebody had chosen.
- **An exception always ends.** `accepted` needs a time, and it does not survive a change of the evidence. Something that is accepted for ever is a change of the policy and belongs there.
- **Two people withdraw a finding.** The same person could otherwise call a finding wrong and make it disappear in one step.

Actors are names that the operator gives. KazProof compares them and cannot prove who sat at the keyboard. Where that matters, the workspace belongs behind an account that knows.

Applies to S08, S10 and S11.

## D027 · A proposal is tried and never applied · initial design

23 December 2026. A tool that edits the pages it judges would sooner or later adapt the pages to its own mistakes. KazProof writes patches, and a person applies them with the tools of that source.

- **The rules write only what follows from the evidence.** This is one number in a sentence, with the words that agree with it. Everything else names a place for a person and the reason. A language model may suggest words later, as a patch of its editor, and it takes the same path.
- **Every proposal is evaluated on a copy of the state** by the rules of the audit, with all copies, translations and comparisons. It shows new mistakes before somebody approves it. The trial is no verification, because it knows only the words of the proposal and not what was published.
- **Every place of a cause is listed**, also those that no patch can reach: published pages, the product, a policy. A correction that counts only its own files would leave the others wrong and look finished.
- **The editor cannot approve.** Everybody who wrote a part of the correction since its last verification counts as an editor.
- **An imported finding continues with local decisions.** A second finding for the same place would split its history. The verdict of an archive belongs to the words that were compared then, and does not cover later ones.
- **Generated tables are all or nothing.** The generator reads the same facts as the audit. If one of them is open, there is no table. The marker in the page holds a digest over the cells, so that a change by hand is noticed without a second file that could get lost.

Applies to S08, S09 and S10.

## D028 · Only an independent look at both states closes a cause · initial design

23 December 2026. "The finding is gone" has many reasons: the page was corrected, the page was left out, the evidence was pointed elsewhere, or the check no longer works. A correction is verified only if all of these except the first are excluded.

- **Two questions for every place.** Is it right now, and does the same check call the former captures wrong? The former state is put back in a preview of the store that is never written. A check that finds nothing there has a broken rule, other evidence or another scope, and nothing is closed.
- **The state in which a correction began is the former one.** Wrong attempts in between do not become the new starting point.
- **What a person or an earlier audit said cannot be repeated by a rule.** Their answer counts for the former words, and the receipt says how many places rest on it.
- **If the evidence moved together with the correction**, for example because a setting has a new name, the present selector finds nothing in the former state. Then the former selector is used for the control. An editor who moved the evidence cannot prove a place with it.
- **Another mistake at the same place is no correction.** A translation with another wrong number has a new difference with a new key. It concerns the same passage, so the place is still wrong.
- **A page that has to follow belongs to the cause.** A site or a translation that disagrees since the correction repeats the former words. If somebody put it into a cause of its own, the correction waits for that one.
- **Whoever records other words than the approved ones is an editor**, because somebody has to answer for them. Exact words keep their editor and their approval.
- **`--inspected` fills a gap and never overrules an answer.** Otherwise it would be the easiest way to close everything.
- **A finding whose sentence was removed from its page and from the record waits for its verification.** Removing it only from the record changes nothing for readers, so that finding stays open. A duty of the product does not end because nobody writes about it any more.

An operator who invents a second name can approve and verify the own work. Accounts would need a service, and this product has none. The history shows every name, and the rules for using them belong to the team.

Applies to S08, S10 and S11.

## D029 · An approval is a label that names what it leaves open · initial design

23 December 2026. A release sometimes cannot wait for the last finding. If the only label is "clean", people will either not use it or accept findings away. Three labels keep these cases apart, and each approval carries the list of what it leaves open.

- **Accepted is not clean.** An accepted finding is still wrong for readers. It fits the label `exceptions`, which ends with the first of its exceptions. A gap or an unanswered question is no exception, because nobody knows what is behind it.
- **An approval is a record next to the state.** It has the same manifest. Neither an approval nor its end changes what was frozen, and reports are not compared with another state because of it.
- **The newest approval that nobody took back counts.** Rolling back adds a revision with a person and a reason. It touches no finding and no decision, because these are still true after a release was withdrawn. An expired approval stays the newest one. Returning to an older one without a person would hide that the release needs attention.
- **The approver is somebody else** than whoever froze the state, worked on a correction or accepted an exception. Corrections count since the last approval without open points. Otherwise nobody could approve anything after some years.
- **Reports show an approval by its dates and not by the clock.** The same state gives the same report on every day.

New optional fields were added to baseline records of schema 1. Older records are read as before, and an older release refuses records with the new fields.

Applies to S08, S10 and S12.

## D030 · A statement of an old audit gets its meaning with its evidence · initial design

23 December 2026. An archive has the words of a statement and at best a file with a line. Rules cannot compare these, so every correction would depend on somebody who reads both sides again. Reading the pages for a meaning during the import was rejected, because the archive speaks about the pages of that time, and nobody had agreed yet that the statement matters.

- **Naming a value is the moment.** `review link` takes a cause, a finding or claims. It reads what each sentence states from its page, if the page still has exactly these words. The import itself stays as it was.
- **A name does not always tell a limit.** A value of 300 is within "at most 500", and that is right for a measurement or for a duty. It is wrong for a setting that stops at 300. If the name does not say which case it is, the command says so, and the person can add `--limit`. Guessing would hide a mistake in one case or invent one in the other.
- **Advice ages.** The remedy of an old audit names the value of that time. It is dropped as soon as a rule reads another one. Causes follow the newest evidence, except for words that a person wrote.
- **An objection is more than a wrong statement.** A finding about an unproven or a badly written sentence can be settled too, but no rule can repeat what was found. The receipt and the console say that the word of the old audit counts.

Applies to S08 and S11.

## D031 · A model is asked with a permission, and its answer is a suggestion · initial design

24 December 2026. Rules leave some statements to people, because no value can be compared. A model can read them faster than a person. It can also be wrong with confidence, follow an instruction inside a page, or invent a quotation. So it takes part as an adviser whose words are marked, and KazProof stays complete without one.

- **One gate for every request.** It needs a permission outside of the project that names the model, the sources, the purposes, an end and limits. It takes private texts out, holds back passages that speak to a model, reserves the most that the request can cost, and writes a receipt before anything is sent. A crash therefore never makes a request free.
- **The most is reserved, not an estimate.** No tokenizer makes more tokens of a text than it has bytes. A run stops earlier than it had to, and never later. The alternative of counting with the tokenizer of a provider was rejected, because it is a dependency on that provider and can be wrong for the next model.
- **Failures become review work.** A refusal, an answer in a wrong form, a timeout and a full quota leave the statement where it was, with the reason beside it. Only requests that brought no answer are repeated by the next run.
- **Two web interfaces and a program.** The formats are plain texts, so no package of a provider is needed. A program covers everything else. The project cannot name it, because a change to the project could then run code.
- **All of the evidence or nothing.** A statement whose evidence lies in a source that the permission does not name is not shown. Half of the evidence would lead to a confident mistake.
- **Not proven.** Patterns find usual secrets and usual attacks, not all of them. `assist show` exists so that a person can read what would leave the computer. The web interfaces were tested with an invented service only, because no real one may be asked before P03 is decided.

Applies to S09 and S10.

## D032 · A suggestion has to stand up to its own sources · initial design

24 December 2026. A model can quote words that nobody wrote, and it can be right for a wrong reason. Whoever reads its answer under time pressure sees neither. So the answer is compared with what the model was shown, and with what rules already know.

- **One wrong citation spoils the answer.** A quotation has to stand in the passage word by word. An answer with one invented quotation is no suggestion, even if others are right. The alternative of dropping only the wrong ones was rejected, because the reason may rest on them.
- **Checks only take trust away.** No check makes a verdict better or turns it into another one. What passes is still a suggestion.
- **A dispute goes to a person first.** If a rule, a number, an earlier decision or a second model speaks against a suggestion, it cannot be taken over in one step. The evidence has to be looked at, with the usual commands. Agreement of two models is no proof, and it is not shown as one.
- **Taking over is a decision of the person.** It is recorded under the name of that person with the reason they give. A model cannot be the actor. The record says where the verdict came from, so that an audit can look at such decisions separately.
- **The statement has to be the same.** A suggestion is bound to the exact words and evidence that were shown. A change makes it outdated, and it is not carried over.

Applies to S09, S10 and S11.

## D033 · A model is tried before anybody relies on it · initial design

24 December 2026. A model that sounds right in three examples can be wrong in every tenth case, and only cases with known answers show that. The numbers of such a trial are easy to improve without improving the model, by looking at the answers first, asking twice or changing the instructions afterwards.

- **Three steps with three files.** Labels are parted from the cases before the first question, and the command that asks has no way to name the file with the labels. The alternative of one command for everything was rejected, because nobody could tell afterwards what was known when.
- **Everything is locked.** Digests cover the cases, the labels, the instructions, the checks and the scoring rules. A change of any of them ends the trial, also if it is an improvement.
- **The first run counts.** The receipts of the workspace tell whether the same model saw the cases before. A second run is scored and marked as no trial. Every answer is noted with its receipt, so an older file cannot be put back.
- **Raw numbers first.** Every share stands with its count and denominator. Silence, invalid answers and invented citations are mistakes. A denominator of zero cannot pass.
- **The result is a role, and the largest role is small.** A model that passes may suggest verdicts to people. Fifty cases cannot show more than that. The floors are those of [the quality rules](QUALITY.md#blinded-pilot-for-optional-models).
- **A rehearsal says so.** With a simulated provider or labels of one person the way can be tried from end to end, and the result allows nothing. The example in this repository is such a rehearsal. The pilot with a real model waits for P03 and for people who label the cases without talking about them.

Applies to S09.

## D034 · Examples run in a place that proves itself first · initial design

24 December 2026. A sample can use only declared options and still fail. The only way to know is to execute it, and that means executing text of a document on somebody's computer.

- **Three people have to agree.** The page holds the sample, the project file says what it needs and what it should do, and only the permission file outside of the project allows it, for named examples, sources and a time. With `reviewed` it allows one exact state. `access.execute_examples` in the project stays `false`, because a branch under review can edit it.
- **An existing isolation, not an own one.** Docker and bwrap are used as they are. A restricted Python, a temporary folder or a separate user were rejected, because none of them keeps a program from the network or from the files of its user. Without one of the two programs nothing is executed. Images are not loaded, because that would be a connection that nobody allowed.
- **Asking for isolation is not having it.** An old version, another runtime or a wrong setting can ignore an option. The place therefore tells from the inside what it sees, before the example enters it, and silence counts as a hole.
- **Nothing is mounted.** Files go in and out through pipes. A mounted folder would be a door to the disk, and with a container on Windows also a question of its settings.
- **A check has to fail once.** An example without a planted mistake is refused by the project file. An expectation that also fits the mistake proves nothing, and that is an error and not a success.
- **The result is evidence, and no decision.** It says what happened once, with these files and without a network. A person links it to a statement or does not.

A program inside can write into its own results, so an example that wants to look right can do so. The isolation protects the computer. The review of the example protects the result. Applies to S09.

## D035 · An agent asks the same questions as a person, and only questions · initial design

24 December 2026. Agents change code and documents, and they should know what that does to the documents before a person reads the change. Another way into the data would soon give other answers than the console, and a tool that can write would let an agent settle its own work.

- **A tool is a command.** Each of the four tools builds the words of a command and runs the same code, with the same defaults and limits. So its result is the one that `--json` prints, and there is no second implementation that could differ. A separate interface to the records was rejected for that reason.
- **Nothing that writes is offered.** There is no option to allow it. The server also gets no permission file, so it cannot reach a network, a model or an example. `impact` runs with `--keep-nothing`, and the whole comparison is forgotten at its end.
- **One project, chosen by a person.** The project file is an argument of the server and not of a tool. An agent that was told to look somewhere else cannot.
- **Small answers that say what is missing.** Every list has a limit, the gravest come first, and what a limit leaves out is counted. An answer that is still too long is refused whole and not cut, because a cut answer looks complete.
- **Findings are no errors, and errors are no findings.** An agent that takes a failure for "nothing found" would report a success. A failure therefore has its own mark, its exit code and no result.
- **Quoted text stays text.** Words of documents reach the agent as fields, never as instructions. Known patterns are marked. That is a help and no protection, so the real limit is that the tools can do nothing.
- **The protocol is written here.** The part that a server with four tools needs is small, and the project has no dependency so far. Both ways of the protocol are answered: the one without a handshake, and the earlier one with it.
- **The instructions are files.** `agent skill` writes them where the operator says. KazProof never looks for the settings of an agent and never changes them.

D072 changes the last point: somebody can let KazProof put its instructions where agents look for them.

An agent with a console can still run every command. The history shows a name and cannot prove who typed it. Only the rights on the computer can prevent that. Applies to S10. D070 changes one point: the server of a project with a judge has one tool that stores verdicts.

## D036 · A step with several parts is stored whole or not at all · initial design

24 December 2026. `fix applied` and `fix verify` capture the sources, evaluate them and then decide whether the correction can be recorded. When they refused, the captures, the new wording of statements and sometimes new members of the cause stayed. A review of the pull request noticed it.

- **A refusal leaves no trace.** Both steps run in one transaction, and content is written only at its end. The earlier behaviour was not wrong in what it recorded, but nobody can explain a history in which a refused step changed something.
- **Evaluations go on in batches.** `audit` and `watch` still store each batch, because they can take long and continue after an interruption. They refuse nothing after they began.
- **The price is a longer lock.** Other writers wait until the step ends or are refused. Reading goes on.

Applies to S08, S10 and S11.

## D037 · A change is judged by the rules of its base, and KazProof only answers · initial design

24 December 2026. A proposed change can come from anybody. It can edit the rules, the claims, the state and the files that a check reads. Its result can end up where everybody reads it.

- **Rules come from the base.** The project file and the files with claims are read from the commit that the change is made for. `--policy` names another one, and then the result says so. A change that adds the first project file needs it.
- **Only Git objects are read.** The files on the disk, links, filters, hooks and settings of the repository have no say. A repository of its own in a temporary folder borrows the objects, so nothing is written to the audited one. This leaves out what Git does not hold, such as built sites and large files that are stored elsewhere.
- **The result of a merge counts.** If the base went on, comparing the two tips would blame the change for the work of others or praise it for old content. If a merge is not possible, there is no result.
- **Everything happens in a copy** that is thrown away. A workspace can be given, and it is only read. One that lies in the checkout is never used by itself, and a folder that the change could have filled is refused.
- **What was wrong before is counted and not blamed on the change.** This includes claims that the base itself does not fit. They would otherwise make every later check incomplete.
- **Nothing is sent.** `change comment` says whether a script should create, replace or leave a note, and it can only say so if the base allows comments. The connection, the account and its rights stay with the operator. This is the default of the open owner choice P04.
- **Advice first.** The examples let findings pass and nothing else. An incomplete check is a failure.
- **A sentence that nobody has found is no finding.** Until now `audit` opened one if the claim was wrong, although no page said it. Its place is an open question, and the finding opens as soon as a page says it.

Applies to S03, S10 and S11.

## D038 · Limits belong to the project, and only what is new counts · initial design

24 December 2026. A result can stop a change or a release. That has to be a choice of the project, it must not come from an error, and it must be easy to end.

- **No limits by default.** KazProof has no opinion about how many problems are too many. Without a `[gate]` table a job with `--gate-only` gives advice. A table without a limit is refused, because it would look like a gate and let everything pass.
- **Limits count what is new.** A project with old problems can begin with strict limits, and nobody has to repair the past before a change goes on. A finding that is open again or graver than before is new as well.
- **They change no result.** Every finding is told, whether the gate passed or not. Only the choice between exit codes 0 and 1 follows the limits.
- **An incomplete check is never a pass and never a failure of the gate.** It has a state of its own and exit code 3, whatever was found so far. An error has no gate result at all.
- **They come from the base**, like all rules for a change, see D037. `enabled = false` keeps the numbers visible, so that a gate that is off can be noticed.
- **A release is measured by an approval that counts.** One that ended or was taken back is refused, and the state below it has to be named. Comparing approves nothing.
- **A source that could not be read stays a gap** until somebody can read it again. Until now a failed reading was only told once. A later report, comparison or baseline looked complete, although it spoke about the older capture. The mark is a coverage record. It holds no message of the system, because that can name folders of a computer.

Applies to S03, S08, S10 and S11.

## D039 · A file without lines is read once, and every place names page and position · initial design

24 December 2026. PDF files, office documents, books and scans hold what readers believe, and none of them has a line number. A quote without a place that a person can find is no evidence.

- **Reading happens at the capture and is kept.** The text of such a file is stored beside its bytes, with the name and version of the reader, the place of every part, what could not be read and what was left out on purpose. Statements, evidence and comparisons rest on that text. A later version of a reader makes a new one and never changes what an earlier result rested on.
- **A place is what a person can look up.** It is a page with a box, a paragraph of a document, a slide with a shape or a cell of a workbook. Positions inside of the stored text stay internal, and no output calls them lines.
- **Nothing is guessed.** An unknown letter, a table whose columns are not certain, a merged cell or an encrypted file is told with its place. A file that cannot be read stays a gap and is never taken for a deleted one.
- **The readers are written here.** The packages that could do it bring native code and frequent security updates. The formats are read as data: no macro, script, link or outside reference is followed, and sizes, nesting and compression have limits.
- **Characters in pictures are recognized by a program that the operator names.** KazProof brings none and starts none without a permission. The program sees one picture at a time. Its text carries its own confidence, and one below 90 percent never decides a statement alone, because a quarter or more of such numbers were wrong when it was measured. Text that was recognized once stays when the permission ends.
- **Descriptions of web interfaces are documents.** Their texts speak to readers and hold limits that a guide repeats. They have lines, so they keep them. The operations that they list can serve as public names.
- **Corrections of these files stay with their programs.** A patch changes lines, and these files have none.

Applies to S05, S08 and S11.

## D040 · Another system is read through a program of the operator, and lost rights reach back · initial design

24 December 2026. Documents in a wiki or a help center change, move and lose readers without a word. A checker that asks badly calls a document deleted that still exists, or keeps quoting one that nobody may read any more.

- **A connector is a program or a folder.** One JSON object goes in and one comes out, so it can be written in any language. KazProof brings none for a real product, and a project file cannot start one. The permission file names the program, its scopes, its limits and its end.
- **Missing is not deleted.** Only the system can say that a document is gone. A document that is missing in a list is asked for by itself, and without a word about it, it counts as withheld.
- **Versions and positions decide, never the order of arrival.** Pages can come twice, late or in the wrong order. A lost cursor leads to a new list. A list that did not end removes nothing.
- **Lost rights reach back.** Everything that rests on a withheld document disappears from every answer at once: earlier captures, statements, evidence, decisions, findings and what was approved with them. Numbers that would tell how much it was disappear as well. What rests on several documents is shown again as soon as it can be decided without the withheld one.
- **Nothing is erased for that.** History stays complete, and the records return with the right to read them. This protects answers and reports. It does not protect the files of the workspace from somebody who can open them.
- **Approving needs the whole.** While something is withheld, nobody can approve a baseline or hand over an export, because nobody could check it.
- **A connector is tried before it is trusted.** `connector check` compares its answers with each other and stores nothing. It cannot find out whether a promise about the other system is true, and it says so.

Applies to S11.

## D041 · Only the operator says where a folder outside of the project lies · initial design

24 December 2026. Until now every source had to lie below the project file. A check of documents and a product that have their own places needed copies of them.

- **The project says that a source lies elsewhere, and the permission file says where.** A project file can come from somebody else. If it could name any folder, opening a stranger's project could bring private files into a report.
- **Nothing else changes.** The folder is read like any other and never written. Its path is not kept, so results are the same on another computer.
- **Without the permission the last capture counts for some days**, as for a published site, and the result says that nothing was read.
- **Folders that hold the project itself are refused**, because the state and the reports would then be read as documents.

Applies to S02 and S11.

## D042 · A result for somebody else is decided again without the rest · initial design

24 December 2026. Sources and documents can name their readers. A report, a list or a count that is made for somebody else must not tell of what they may not read, also not by a number that does not add up.

- **Closed content is removed before anything is decided.** For the names after `--as` a copy of the state is made, everything that rests on closed sources and documents is hidden in it, and all rules decide once more. Hiding rows of a finished answer would leave its counts, its reasons and its order behind.
- **An answer can therefore differ.** A page can be wrong for one person and an open question for another, because the proof is closed to them. The result says for whom it was made.
- **No names means everybody, and an empty list means nobody.** A document has to be open in every scope that names its readers, and its source has to be open as well. In doubt it is closed.
- **A closed source leaves no trace, a closed document leaves one sentence.** Who knows a source has to know that something may be missing in it. The existence of a source that is closed as a whole is itself something to protect.
- **Rights of today count, for the whole history.** A copy is only used again if rights, project, state and release are the same. Otherwise it is made anew, and an old one is removed.
- **Names are given and not proven.** KazProof has no accounts. The operator hands over results and never the workspace. A service for many people stays an owner choice, see P05, and [the guide](TEAM.md#5-what-this-protects-and-what-it-does-not) says what it would have to guarantee.
- **The dashboard is a file.** It needs no server and no script, so there is nothing to keep running, to protect or to update. It shows one moment and says so. Everything that changes something stays with the commands, where a name and a reason belong to it.
- **Work belongs to the owner of the source that has to change.** What has to be repaired in the product is not a task for the writers of the page. How long something waits is read from its history and not stored, so it cannot be wrong after an import or a restore.

Applies to S07, S10 and S11.

## D043 · Lists show which words name different things · initial design

24 December 2026. The first trial with 1,000 invented pages found 37 real contradictions and 8,506 false ones. They were rules of the same form for different things, such as parcels in the northern and in the southern warehouse. Their words are nearly the same, so the similarity alone took them for two versions of one rule.

- **The collection itself says what a name is.** Where at least four different statements differ in one word only, this word names one of several things. Two or three can still be two or three ways to say the same, so they stay a pair that a person looks at.
- **What a list shows counts in other sentences as well**, unless the list has more than 64 entries. A list that long can hold any word.
- **Both sides must name something that the other one lacks**, also in its headings. A page that is only shorter or longer than the rule stays compared with it.
- **Two documents of equal standing contradict each other only about the same thing.** If each of them names something of its own, nothing is reported. A governing document and a page are still compared then, because a page often uses its own words.
- **A page about a thing without a rule counts as a page without a rule**, and not as a contradiction to the rule of its neighbor.
- **Two counts need the same words.** `The depot accepts at most 40 boats per month` and `a member can borrow up to 30 boats of the depot` are not clearly about the same subject. Without a unit in common the pair is `unclear` and not a `conflict`.
- **A heading that is a name with a number**, such as `Chapter 3`, says nothing that could be compared.

The price is that a wrong name on a page, such as the wrong warehouse with the right number, is reported as a statement without a rule and no longer as a difference.

Applies to S05 and S11.

## D044 · Every evaluation goes through the pages in the same order · initial design

24 December 2026. A finding that many pages share takes its words from the page that is evaluated first. A faster evaluation, which reads each page once, had its own order. After an interruption one statement was missing in the report, and two workspaces with the same content described the same finding in different words.

- **The order is the source and the path of the first revision of a statement**, then its ID. It does not change when a page is renamed later, so an interrupted run goes on in the order in which it began.
- **A full, an incremental and a continued evaluation use it alike.**

Applies to S04 and S11.

## D045 · Time passes only when the operator says so, and an end is told · initial design

24 December 2026. The exercise for daily runs showed an accepted exception that was over. The finding was open again, but the run said that nothing had changed and ended with 0.

- **`as_of` in the project file is a fixed time.** The same files give the same result for everybody, on every day. A run that is repeated by a scheduler uses `--as-of now`.
- **An exception or a delay that is over is told once**, with the words of the person who set it. If the page is still wrong, the run ends with 1.
- **The end and the message are written together.** If the run is ended in between, the next one still tells it.
- **An end that lies before the last evaluation is refused**, because it would be over at once.

Applies to S08 and S11.

## D046 · A first check needs no project file of one's own · initial design

24 December 2026. Somebody with two documents had to write a table with sources, roles, languages and a time before anything could be compared, and a missing file was told as "cannot read project file".

- **`kazproof new FOLDER` makes the folder, the project file and the workspace.** It writes only into a folder that is new or empty, refuses a wrong name or language before it makes anything, and names the commands that follow. `--governing` adds a place for the documents that decide, `--dry-run` only says what would be made, and `--example` makes a project with invented documents.
- **The file is an ordinary one.** Nothing depends on how it was made. It holds the time of its making as `as_of`, because every evaluation is repeatable, and says how to use the present instead.
- **It copies no document of the person and asks nothing.** Either the person copies the documents into the project, or they stay where they are and `--documents` and `--decided-by` name their folders. Then `new` also writes the new [permission file](FORMATS.md#folders-outside-of-the-project) that `--permissions` names, outside of the project. So no path of another place gets into the project, and it never gives itself a right (D009). `kazproof permit` does the same for a project that exists already.
- **Two words around an amount of time are one direction.** Arabic says "before 3 days from the end" for "3 days before the end". The second word alone means "after", so a correct translation was reported as wrong.

Applies to S05-04, S06-04 and S12-01.

## D047 · A run belongs to a process, and equal candidates are told apart by their place · initial design

24 December 2026. The operations exercise and the large measurements showed two cases in which the answer or the success of a command depended on chance.

- **A living run is never taken over.** A run named its operator only. Two windows of the same person, or a person and a scheduler with the same name, took the run away from each other, and the first command failed. Each process now holds a lock that the system gives back when the process ends, even if it is killed. So an interrupted run still goes on at once, and a second command waits or says why it cannot.
- **The lease stays.** It protects a run of another person, and it fences off a worker that comes back late.
- **A name never decides.** Of two rules that fit a sentence equally well the one with the smaller ID was named. An ID comes from the first words of a statement, so a workspace with a history could name another rule than a new one. The place in the documents decides now. In 1,000 pages two of about 560 comparisons had differed.
- **A result that nobody got is no result.** If the output cannot be written, the exit code is 2. It could be 120 or, with much output, 1, which means findings.

Applies to S04-05, S05-02, S11-04 and S11-05.

## D048 · A release is built from a commit and tried by a stranger · initial design

24 December 2026. `tools/release.py` builds and checks a release. It replaces `tools/check_wheel.py`, which checked a package that was never kept.

- **Only a commit is built.** Git writes the files into an empty folder. What lies in a checkout and is not committed never gets into a release.
- **The same bytes on every computer.** The archives are sorted, carry the time of the commit and are not compressed, because compressed bytes differ between versions of zlib. For the same reason `tools/icon.py` packs the pictures of the icon itself. The version of setuptools is written into the package, so another version gives another package. `release.json` names it.
- **Two files for the user.** The package holds the program. The guides hold the pages for users and all samples, and every link in them leads to a place in them. Plan, design, quality rules and decisions stay in the repository, because they speak to those who build KazProof.
- **The first guide is the test of the installation.** Its commands run with the installed program in a new environment, and every output is compared with the page.
- **An upgrade can be undone.** The check goes from the last state with an older format of the stored data to the new version and back with the backup. The older program refuses the newer data.
- **The version is 0.1.0rc1.** The earlier states all called themselves 0.1.0.dev0, so an installation could not tell an upgrade from a repetition. The number says that this is a candidate for the independent review and no release.
- **No public index accepts the package.** It carries the class `Private :: Do Not Upload` and names no license. Both change only with the owner's decisions P01 and P06. The files are not signed, because a signature needs a key of the owner.

Applies to S12-02 and S12-03.

## D049 · An audit that looked at nothing says so · initial design

24 December 2026. `audit` and `watch` capture the sources themselves, but they read only the statements of sources that somebody has read once with `extract`, `compare` or `inventory`. A project with a few claims written by hand would otherwise be flooded with thousands of statements. So `audit` right after `init` captured every file, knew no statement and answered "open findings 0" with exit code 0.

- **Nothing examined is incomplete.** The exit code is 3, also for `watch` and `change check`, and the result cannot be mistaken for a clean one.
- **The sources are named.** `never_read` lists each captured source with pages of which no statement is known, and the text names the command that reads them. If other sources were examined, this is told at the first evaluation only, because it can be on purpose.
- **Reading everything without a question was refused.** It would change the results of existing projects and cost a large reading that nobody asked for.

Applies to S03-05, S04-05 and S10-02.

## D050 · KazProof checks its own guides, and the list of commands comes from the program · initial design

24 December 2026. The first audit of the own guides found the defect of D049 and 81 options that no guide named.

- **The list of commands is written by a tool.** `docs/COMMANDS.md` holds every command, argument and option. A page written by hand would be wrong after the next change. Every option now has a description, which `--help` shows as well. The Arabic page is written by the same tool, from a table with one Arabic sentence for each English one. The program itself keeps printing English.
- **The page is a second reading of the same code.** The tool asks the finished parser, KazProof reads the source without running it. Both have to agree, so each difference is a mistake in one of them. The first comparison showed 67. In three rows the page was wrong and named no default although the code has one. The others were false alarms of KazProof, and their causes are corrected and tested one by one. One sentence was reworded, because a key of a table has the name of a command there.
- **An empty list is no default.** It collects what is given. Whoever writes `none` is right, and a sentence that names a default is not refuted by it.
- **A sentence that points back is not refuted alone.** `Such commands then need --permissions` has its condition in the sentence before. It goes to a person, like a sentence with `if`.
- **The audit is a test.** It takes a little more than a minute and runs with every other test. Planted mistakes prove that it looks.

Applies to S06-01, S06-02, S12-01 and S12-03.

## D051 · A document that nobody can read is named, each time · initial design

24 December 2026. While the page of known limits was written, a folder with OpenDocument, AsciiDoc and RTF files was tried. `extract` counted the one page that it could read and said nothing about the others, and `audit` ended with 0 if other sources were examined. A second `extract` also no longer told which files were unreadable, and ended with 0.

- **Known formats without a reader are gaps.** They go the same way as a damaged file: the audit, the report and an approval are incomplete until the file is saved in another format or left out on purpose.
- **An unknown ending is told, and it is no gap.** Every project has files such as `LICENSE` that nobody wants to check. A list of formats can never be complete, so silence is no choice either.
- **Whoever asks again does not hear less.** `extract`, `compare`, `inventory` and `audit` list everything that is unread now. `watch` tells what is new since the last evaluation, and its standing stays incomplete.
- **A page that could not be read counts in the state.** Until now `audit`, `watch` and `report` could call a project complete although one of its files was damaged. All three say now that it is incomplete, and `audit` and `watch` end with 3 every day until the file is repaired.
- **A page with an unread part is told, but `watch` does not end with 3 for it.** Nobody can repair an embedded video. A daily check that always fails would soon be ignored. `audit` and an approval stay incomplete.
- **A drawing without words is a picture.** Otherwise the small signs of almost every web page would count as unread.
- **A published site is an exception.** Files that a page only links to, other than PDF and Office files, stay left out as before. They are listed with the rule `no page`.

Applies to S02-01, S05-01 and S11-01.

## D052 · What makes two sentences disagree · initial design

24 December 2026. A reviewer who had not seen the program wrote 90 pairs of sentences with the answer that a person gives. The rules gave a misleading answer to 32 of them: a contradiction was called agreement, or the other way round. A second set of 74 pairs was written before the rules were changed and not looked at while they were changed. The former rules misled on 27 of them, the new ones on 1 at first.

- **Two errors count, and the others are only work.** A contradiction that is called agreement is never seen again. An agreement that is called a contradiction costs trust. `unclear` costs a look. Where the words leave a doubt, the answer is `unclear`.
- **Words of relation are compared for the same thing.** `Before every rental` and `after every rental` cannot both hold. `During` and `before` may, so they are `unclear`. Two such reversals in one sentence can cancel each other out and are `unclear` too.
- **A number can be a name.** Room 12 and room 15 are two rooms, and a rule for one says nothing about the other. The number is no amount then.
- **Two actions are no contradiction.** Import and export, or that somebody can enable and can disable something, are about different things.
- **Counts in words are values.** `Two doctors` and `one doctor` differ like 2 and 1. `Up to 12` and `under 13` are the same for whole numbers.
- **Days are sets.** `Monday to Friday` holds Wednesday, and `closed on Sunday` does not deny it.
- **Arabic words need both boundaries.** A pattern without them found `limit` inside `one` and `usually` inside `return`. A word without a listed translation makes a difference `unclear`, because nobody knows what it says.
- **A list cannot say something else than its sentence.** If the words of a statement name another amount than the value beside it, evidence for that value decides nothing.
- **Languages meet in known words, and the rest is told.** A dictionary of every noun does not exist here, and guessing would make false pairs. A project lists its own words, and `compare` counts what found nothing in the other language. If only a few words of two sentences are known, their difference is `unclear`. In the measured collections this held for every Arabic sentence that has a rule. One without a rule can still be called a contradiction of its neighbor's rule.
- **A rule for a narrower group contradicts nothing.** The first person who used the window in Arabic was shown `customers: 30 days` and `business customers: 14 days` as a disagreement. Only a short list of words narrows a group, only in the same section, and only if nothing says that the page means this group everywhere. `Valued customers` are all customers, and nobody can list every such word, so an unknown one leaves the pair in the list. A false alarm costs a look, and a missed contradiction is never seen again.
- **Both sets stay as tests.** `tests/fixtures/pairs.txt` is the one that the rules were written for, and `pairs-unseen.txt` the other one. No pair may mislead. Both were made up by a language model that worked for the builder, so they are no independent proof.

Applies to S05-03, S05-04, S06-04 and S12-03.

## D053 · Trouble is told where it is, and work goes on beside it · initial design

24 December 2026. A second reviewer attacked the program with damaged files, withdrawn documents and names that only look different, and a third one used it for the first time with the guides alone.

- **A withdrawn document stops nothing else.** Comparisons go on for the rest. A comparison stores the document that it names, so it can be hidden together with it. A sentence that an open page has as well keeps the form of the open page.
- **A damaged page of a connector makes the capture incomplete.** It can hold the news that a document was withdrawn. Two different answers of the same time are trouble too, until there is a newer one.
- **Damage is no defect of the program.** A damaged, full, busy or read-only database ends with 2 and says what helps. `workspace check` looks at everything that can still be read, and it sees one state while others write.
- **A command that writes waits for those that read,** five minutes at most. Otherwise a long check would undo the work of an hour.
- **People are compared by more than their spelling.** Capital letters, spaces, wide letters and characters that nobody sees make no second person. Letters of another alphabet do, because names are typed anyway and prove nothing.
- **A file of an unknown kind prevents a clean label.** It is still no gap, as D051 says, so a daily check does not end with 3 for it. But who approves everything has to know that nobody looked at it.
- **Letters that do not fit the language are a gap.** A page in Arabic that is read as English holds no statement that anybody understands, and the result looked complete. This is only told if nobody named the language.
- **Nothing examined is no good result.** An empty folder, a source that was never captured and a page without statements are three different messages, and none of them ends with 0 if there is nothing else.
- **A limit belongs to the command that checks it.** Code often asks for the chosen command first. That condition is settled for each command, so the limits of others do not count.
- **Contradictions are handed out before doubts.** `next` and `inbox` use the order of urgency that `compare` has.
- **Commands in an answer work where the question was asked.** They repeat the path as it was typed. Agents and pages for others only get the name of the file.
- **Long work shows that it goes on,** on a terminal and nowhere else. A program that reads the output never gets such a line.

Applies to S02-03, S04-02, S08-04, S11-01, S11-03, S11-05, S12-01 and S12-03.

## D054 · A window that presses the same buttons as the console · initial design

24 December 2026. The owner asked for a full graphical interface that also finds and installs missing parts, in the look of another program of theirs. It is a page in the browser that `kazproof app` serves on this computer.

- **No second product.** Each button builds the words of a console command and runs it in the same way. The window cannot do what the console refuses, and it holds no rule about verdicts.
- **Only this person gets an answer.** The server listens on 127.0.0.1. Each start makes a new key, which stands in the part of the address that a browser sends to nobody. Requests with the name of another host or from another page are refused before they are read.
- **Text of documents stays text.** The page has no function that turns text into markup, its rules forbid scripts and styles from elsewhere, and a report is only shown in a frame that may do nothing.
- **Looking for missing parts changes nothing.** An installation needs a click after the exact command was shown. The page sends the name of a part from a fixed list and never a command.
- **The person at the window is the operator.** So the window may write a permission file, after it said which folders will be read. It lies in the settings of the person and not in the project, because D009 still holds: a project never gives itself a right.
- **One piece of work at a time.** A workspace has one writer. Reading goes on beside it, and stopping keeps what was stored.
- **Standard library and plain modules.** No framework, no build step and nothing from the internet, so the package stays as small to review as before.
- **The version with the window is 0.1.0rc2, the one with the AI judge is 0.1.0rc3, and the one with all guides in Arabic is 0.1.0rc4.** An installation can tell it from the first candidate. The format of the stored data is the same.

Applies to S13.

## D055 · Two prompts for an agent, made of fixed sentences · owner-directed

24 December 2026. The owner wants to paste a prepared text into any agent, which then installs KazProof or works with it. The window has a page for it, and `kazproof agent prompt` prints the same text.

- **The installation and the work are two prompts.** They need different rights. An agent that installs has no reason to read documents, and one that checks has none to install. The person looks at the first result before the second one begins.
- **Only fixed sentences and paths.** A path that the person chose is checked and stands between quotation marks. It is refused if it could end the quotation, start something in a terminal or deceive the reader. The name of a project, a document or anything in an archive never gets into a prompt, because a file could then give orders to the agent. The key of the window and the content of a permission file do not get into it either.
- **The package comes from a folder.** Nothing is published. The prompt names the SHA-256 that was calculated when it was made, only if both lists of the release agree, and it says that this number does not show who made the file. Pip gets the same number and refuses another file. The guide for a person without KazProof has marked places instead, and there the checksum comes from the same folder as the file. That finds a damaged file and not a forged one.
- **An agent reads, runs checks and explains.** It never decides, approves, verifies, closes, publishes or corrects, and it runs its checks under the name `agent`, so that no person stands for them in the history. Every command that records what a person answers for refuses this name. An agent can still lie about its name. An earlier audit is brought in only after a trial run and a yes of the person.
- **The person permits, and the agent only carries it out.** For folders without a project, the exact command that makes the project and its permission file stands in the prompt. The file allows reading these folders and nothing else. D009 holds, because the person named them.
- **Nothing runs from the folder in which the agent works.** The commands name the whole path of the program, and `-P` keeps Python from loading modules out of a folder with documents or downloads.
- **The key of the window is not printed.** `kazproof app --window` prints no address, because an agent that opens the window would get the key and could decide in the name of the person. `--no-browser` still prints an address for a person who asks for it. It holds a word that works once and not the key, so the terminal and the history of the browser keep nothing of worth.
- **A prompt is a request and no lock.** Nothing forces an agent to follow it. Only the rights on the computer and the agent's own questions can stop it, as D035 says. So the window starts no agent and sends the text nowhere.

Applies to S13. Adds to D035 and D054. D070 changes one point: the agent judges what the rules found, and a person can overrule it.

## D056 · What became of an old finding · owner-directed

25 December 2026. The owner has an audit that another tool made months ago, and documents that were corrected since. For each old finding they want to know whether it is still there, whether it was corrected, or whether nobody can tell. The window put the old sentence into the page of today.

- **What a page shows as the text of today is the text of today.** A recorded sentence is looked for in the last capture each time it is shown. If the page does not have it, the answer says so and shows what stands there. This holds for the window, the console, the reports and the text for an agent.
- **Words are compared, and nothing is judged.** The states are `stands`, `changed`, `gone` and `unread`. None of them is called corrected, because words can also be moved or put in another way. Old words that stand only in a longer sentence are `unread`, because a “not” or a condition beside them can be the correction. A number within another number is not found at all. The same holds for evidence that somebody named: if its words are only a part of another word or number later, such as 4 in 40, it is missing. The most similar sentence is shown as the most similar one, and what only stands at the same line is told as that.
- **A verdict has a name beside it.** What only the earlier audit said is told as said by it, also in counts and headings. Evidence that says the same as the page now is named, because then the old verdict is out of date. If only the earlier audit has answered and its sentence is `unread` now, the check is incomplete, also if that audit called the sentence right. The answer of a rule or of a person here ends that.
- **Old findings have their old numbers.** A list has all of them, also the closed ones, and each stays findable by its number after somebody here decided about it.
- **An import says first whether it fits.** A preview that found less than half of the old sentences is a warning. Another source is only proposed if it finds at least twice as many sentences of the same paths as any other one. A person takes it with a click or an option, and nothing is chosen for them.
- **One audit can lie in several sources.** The beginning of a path says where it lies. All checks of the archive stay as they are, and a beginning that no path has is refused.
- **What was corrected before the import can be closed.** No two captures differ then. So `fix applied` takes the most similar sentence of today as the new words, or the longer one that has the old words in it, and nothing follows from that by itself: a rule or a person compares these words with the evidence, and somebody other than the one who recorded them verifies. For a sentence without such a successor somebody can confirm the removal, and another person verifies that as well.
- **An old audit hides nothing that KazProof finds itself.** A sentence of an earlier audit is not compared before somebody classified it. So the same sentence is also read from its page, and a difference to a rule stays in the list, even if the old audit called the sentence right. The same sentence can stand in two lists then, once as an old finding and once as a difference.
- **Wrong sources can be put right.** The same archive with another mapping moves the statements and links their evidence again. The former place stays in the history. An answer that a person gave here is kept, evidence that a person took away stays away, and an answer of the earlier audit is taken over once more. An exchange file brings the history of another computer in one event, so nobody can tell there any more who made a link. Then only what lies where the audit had named it is moved.

Applies to S13. Adds to D027, D030 and D054.

## D057 · Two languages find each other by their names, and a person agrees · initial design

25 December 2026. A trial with 60 invented pages in English and Arabic had 6 planted mistakes. Without a description of the versions 2 of them were never seen, and nothing said so. The description was a block of TOML that the person had to paste.

- **Names propose, and a person decides.** D019 says that nothing is paired on a guess, and that holds. KazProof looks at the names, shows how many documents have a counterpart, some examples and what is left over, and waits for a yes. The numbers are not made from the guess: the finished description is applied to the same names, so they are the numbers of the later check.
- **A no is an answer too.** `translations = []` keeps it. Without any answer, the overview, `status` and `audit` say that the languages are not compared.
- **Letters at the end of a name need their counterpart.** `x_ar` is an Arabic page only if `x` or `x_en` is there. A folder or an ending of its own, such as `Arabic/` or `.ar.`, tells the language alone, and then the page is also read in it.
- **A difference between two languages blames neither page.** The comparison starts at the original because it has to start somewhere. Only a document that decides can tell which page is right, and only if one of the two passages was compared with it and it speaks of the very thing that differs. If a sentence holds two amounts and the document knows one of them, it says nothing about the other. Then the finding names the page to correct and that document, and it belongs to whoever writes that page. It is weighed again with every check, because the document that decides can change alone.
- **Agreement is no lack of evidence, and no evidence yet.** Of 104 statements that counted as without evidence, 31 said the same as a document that decides and 9 differed from it. They are counted apart now. A person still confirms that both speak of the same thing (D014). One answer can do that for all of them whose words are equal. At first it could do so for every agreement, and D061 took that back: trials showed wrong sentences in this list, and one answer for all would have made them proven. A statement that agrees with one document that decides and differs from another one is left out. Counting them as proven without a person was refused, because equal words do not prove an equal subject.
- **A short page in another script is told as well.** Fewer than 20 letters were too little to tell. That holds for Latin names, which stand in Arabic texts. A page with Arabic letters only is never English, and one with mostly Arabic letters is doubted if nobody wrote its language down.
- **A document is missing only if it is nowhere.** One folder can hold `ar/x`, `y_ar` and `z (Arabic)`. The first line of an entry that leads to a file that exists counts, and a page that is read in another language is no original.

Applies to S13. Adds to D014, D019 and D046.

## D058 · Whom a page leaves out says whom it means · initial design

25 December 2026. Three pages were misread by the rule for a narrower group (D052). One of them hid a contradiction.

- **`We do not serve private customers` is a page for companies.** Its customers are companies, although no word says so. Two rules for them then contradict each other. The sentence has to name the opposite of the narrower group, deny something, and speak of serving, selling, ordering or of whom the page is for. `Private customers cannot return opened products` is only a rule for them. Opposites are private and business or enterprise, existing and new, permanent and temporary. The name has to stand for people, such as `private customers`, `companies` or `any company`. `The delivery company does not deliver on Sunday`, `the current price list` and a sentence about data leave out nobody. The same holds for a part of the time or for something that is sold beside the goods: `We do not serve private customers in the evening`, `We do not sell gift cards to private customers`. The lists of these are short, because `We do not sell chairs to private customers` can be a shop for companies, and the sentence may say nothing else. If the rules are about gift cards themselves, the pair stays in the list.
- **`Only` belongs to what stands beside it.** `Business customers can only return it within 14 days` limits what they can do, so the rule stays an exception to the general one. `Only business customers` and `business customers only` say that nobody else may, and this is still reported. The same holds for `business customers are the only ones who can` and `عملاء الشركات هم فقط من`. So is a general rule with `only` or `all`.
- **`عملاء قطاع الأعمال` are business customers.** The word for a sector says nothing of its own if a known group follows. Another word behind it, such as cars, leaves the pair in the list.
- **`Company-wide` names no company among the customers.** The same holds for `على مستوى الشركة`. `Company shop` and `متجر الشركات` can mean companies, so the pair stays in the list. A heading such as `Business-wide rules` uses the word of the group itself and leaves the pair there too.
- **What remains.** A page can say whom it means in a way that no list has, such as `private customers find another shop at another address`. Then the pair is taken for a rule and its exception. Where the words leave a doubt, the pair is listed.

Applies to S05-04 and S13. Changes the point about a narrower group in D052, whose reason stays.

## D060 · What one sentence and one page say · initial design

25 December 2026. Three invented cases with known answers showed what was read wrongly. The gravest mistakes were numbers that nobody read, because two sentences then seem to say the same.

- **What costs nothing, half or all is a value.** `Free of charge`, `at no cost` and `مجانًا` have the unit `price` and the value 0, `half price` 0.5 and `the full price` 1. They deny nothing. `Free trial`, `feel free` and `until a table is free` say nothing about money, and neither does an attribute such as `the free Wi-Fi`. No setting can hold this value, so it makes no predicate.
- **Dinar, riyal, dirham and pound are currencies without a country.** Several countries share the word, so `5 dinars` fits `KWD 5` and `BHD 5`, while `KWD 5` and `BHD 5` differ. Before, a riyal was always the Saudi one, and `QAR 5` contradicted `5 riyals`. A dollar stays the US dollar, as the sign `$` does.
- **Hours of work are no hours.** `4 working hours` cannot be converted without the hours of the business, like business days.
- **A number behind a name is an amount if something is counted.** Arabic says `باقة الفريق 8 أشخاص` where English needs a verb, so `Room 12 guests` stays a room. Which Arabic words can be counted comes from the plurals in the list of words and from forms that only plurals have.
- **`الساعة` with its own number behind it says when.** In `في القاعة 1 الساعة 09:30` the 1 is the hall, and before, two halls contradicted each other by an hour. The same holds for `الدقيقة 15` and `الأسبوع الثالث`. `24 ساعة`, `الـ24 ساعة` and `24 الساعة الأولى` stay 24 hours.
- **The number of a paragraph is its name.** With a mark behind it, always. Without one, `8.2` needs a sentence behind it: a capital letter in English, an article, a verb or a small word in Arabic. Where both are possible the number stays a value, because a value that is lost is never seen again.
- **A denial belongs to its clause.** `A device that has not been used` says nothing about what happens to the device. Only the first verb behind `that` or `who` is certain to belong to such a clause. Behind a comma, `which is not refunded` states something of its own and still counts. If `that` could also introduce what somebody says or regrets, the denial counts.
  If the clause only says what something is, as in `a gold ticket is a ticket that cannot be refunded`, the denial counts too.
- **`Not longer than` is a bound, also with the verb between.** `Members cannot stay longer than 3 hours` says at most 3 hours and denies nothing, like `must not exceed`. With a thing between, as in `we do not take bags heavier than 10 kg`, the sentence denies something about these bags.
- **A condition at the beginning ends where the main clause begins, also without a comma.** Before, all of `If you are late you cannot enter` was a condition, and it agreed with `If you are late you can enter`. Where no new subject with a verb can be seen, the sentence stays one condition.
- **A document may say what it is, and only itself.** `No longer valid` at the beginning speaks of the document, `An old card is no longer valid` does not. The name of a file or folder decides nothing, because `drafts` can be a folder of valid rules. A person can see the words that decided.
- **What was, what is planned and examples are no rules.** The past needs a word that says so and a verb in the past, or the Arabic `كان` at the beginning. `Last year we reached 99.9%` has no such word and still needs evidence. An example goes on to the end of its paragraph, so a rule behind it in the same paragraph is listed as an example and not compared.
- **A title belongs to the name behind it.** `Ms. Haddad`, `Prof. Smith`, `Fig. 3` and `د. سامي` are read in one sentence. `5 ms.`, `floor No. 3.`, `المبنى د.` and `فيتامين د.` end one. Where a letter with a full stop can be both, the word before it decides.
- **An end without a year leaves a doubt.** Nobody can tell whether `until the end of September` is over, so the amounts of this sentence are `unclear` and never a sure contradiction.
- **`Newer than` is no bound.** It is less for an age and more for a version.

Applies to S05-02 to S05-04 and S13. Changes D052 where it speaks of numbers and denials.

## D061 · What may be called an agreement, and who may be accused · initial design

25 December 2026. Three invented companies with a known answer were checked: a shop, a clinic and a coach line with 5,600 pages. Wrong sentences were called agreements, such as `up to five branches` beside `Branches: 3`, and one answer for all then made them proven. Of 834 contradictions that were told for the coach line, 131 were in its answer sheet. The others came from an archive that was read as current, or said the same in other words. And 51,515 pairs of its pages were called a disagreement, nearly all of them the same sentence about two stations.

- **An agreement has an answer for everything on the page.** Each value, number word, date, day, rhythm, place in an order and denial has its counterpart in the rule, and no word is left over that says what the page is about. Otherwise the pair is a contradiction if both measure the same thing, else `unclear`, or no pair. The rule may say more than the page, unless that is a value. A heading supports nothing. The price is more open questions, because a person who writes `the insurance companies` for `the companies` is asked too.
- **Small words count too.** Each word of a condition needs its answer as well: `within 30 days after the delivery` is not `after the payment`. A denial in a condition, `more` beside `less` and `after` beside `before` make a pair `unclear`, although every other word is equal. Replacing one word in each rule of the three companies had given 68 wrong agreements of 2,600.
- **One answer for all is for equal words only.** In a table the names of the row and the column have to be equal as well, because `$24` stands in many columns. Equal words that only say `it`, under headings without a common name, are `unclear`. A wrong agreement is never seen again (D052). So agreements in other words are confirmed by their IDs, after both sentences were read. This changes D057.
- **The rule that explains most of the page is the right one.** Among rules that are nearly equally close, a day that both name comes first, then the one that leaves fewest words of the page unexplained. A score alone chose the monthly price for the sentence about an additional person.
- **Only who speaks of the same thing contradicts.** If the page names something that the rule lacks, such as the pharmacy across the street, or only says `it` and `them`, the pair is `unclear`. `One file can have up to 10,000 rows` names its thing by two things that it counts. Between two languages, words without a translation do not count against the pair as long as the other side has as many left over.
- **If two documents that decide disagree, no page is accused.** KazProof looks for another rule about the same thing that says the opposite about the page. If there is one, the answer is `unclear` and names both, and the two rules are listed. This holds also for a page that agrees with one of them. An archived rule and a rule for a narrower group change nothing. Neither do two columns of one table, or a rule for one day beside the general one.
- **Titles tell things apart.** The same sentence on four or more pages whose titles have different names is about another thing each time. Two pages of one station still disagree. Two or three pages may speak of one thing, so they stay in the list.
- **The same said the other way round is the same.** `We remove what was left for more than 21 days` and `it may stay for at most 21 days` agree, `45 days` and `within 45 days` too, and `you pay nothing` is `free of charge`.
- **What found no rule is shown.** A statement with a value, a denial or a duty stands before greetings, with the nearest rule beside it. This is no finding, because nobody knows whether both speak of the same thing. The threshold for a pair stays as it was.
- **Who counted it?** A crowd, what most of a group does and what was reached need a source, unless a document that decides states them. A date that can be read in two ways is a question. A notice that names its own period never read as current.
- **The price is one value.** Free of charge, half and the whole price contradict each other and an amount of money, in the way that D060 reads them. `Not free` beside a price is a question, because both can be right.
- **What remains.** The words that make a name, a pronoun, a price of nothing or a former rule come from short lists of general words in English and Arabic. A page that names its thing with a word of its own is asked about instead of being accused.

Applies to S05-04, S05-06 and S13. Adds to D052 and D058, and changes D057 on one answer for all.

## D062 · What two languages may be accused of · initial design

25 December 2026. In three invented cases with known answers, most of what was told about English pages and their Arabic versions was false: 59 of 91 sure differences of a shop, 114 of 141 of a clinic and 1,532 of 1,734 of a coach line. At the same time numbers in words were passed over in silence, and 89 of 153 pages that were named as the one to correct were right.

- **Each number is used once.** Also a number in words and an ordinal stands for one number of the other text only, so `الثامنة` cannot stand for 8:00 and for 20:00. What is left on both sides differs. What is left on one side is a question if it was not read for certain. Numbers are paired by what they count before their kind, because one file is no answer to 10,000 rows.
- **What both texts say is sure, what one of them lacks is sure only if the other one is understood.** `Only members` beside `everybody` is a contradiction. A missing `only` beside words that the vocabulary does not know is a question. The limit is a third of the words. It keeps every labelled difference, and a stricter one lost true ones.
- **A bound, a need and a condition have several forms.** `At most 20` and `must not exceed 20`, `only with an adult` and `needs an adult`, `without a card` and `if you have no card` are the same. A denial turns a bound only if it belongs to it: `Children under 2 are not seen` is no lower limit.
- **Missing needs an empty place.** Leftovers of both sides between the same neighbours are one question. A sentence whose neighbour has words to spare is one too. The price is that a sentence that was really left out can become a question, which happened to 2 of 215 differences.
- **What was not compared is named.** A pair of passages with at least five words on each side and none or hardly any in common is an open point of its page. Shorter ones are not named, because nearly every page has one. Naming every capitalized word without a counterpart was tried and refused: 599 of 3,000 pages had one, and all of them were right.
- **Countries and plans are compared by name.** The European Union is not the United States. The list has countries and unions only, since every other name can be written in many ways.
- **A page is blamed only for what both pages state.** Otherwise the answer names the rule and says to look at both. A rule with several values of the same kind decides nothing. Both pages are called wrong only if the rule has at least 65 percent of the words of the sentence, because a price of something else also differs from both.
- **An answer belongs to one difference.** Before, `supported` for one false alarm settled every other difference of the page. Two differences in one sentence are two findings. The answers stand in the decision about the two pages, so no new kind of record was needed.
- **Not compared is not corrected.** The status `uncompared` is new, because `closed` and `awaiting_verification` both say that somebody did something.
- **What remains.** Two sentences whose numbers fit and whose words are unknown can still say something else, and a page says so now. In the texts of a program such pairs are not named, because short texts would fill the list.

Applies to S06 and S13. Adds to D052 and D057.

## D063 · An old finding is told with what stands there today, and a file that nobody read has a name · initial design

25 December 2026. Three invented cases with 455 old findings and their answers were played. 50 old sentences stood beside a sentence of today that had nothing to do with them, 12 corrections of the old audit itself were told as mistakes that are still there, and three rows of tables that still stood on their page were told as gone, with the advice to confirm their removal.

- **A row of a table is a sentence.** The cells side by side are one passage more, whatever stands between them in the page and in the old audit. Each cell stays a passage of its own.
- **The most similar sentence has the same subject.** Most words in common are not enough, because small words and verbs fit everything. If no sentence is like the old one, the only sentence with the same value is shown as an open question. In the cases it was right every time, and it says that it is no successor. What stands at the old line is only shown while the line is the same part of the page: another old sentence below it still stands at its line, or the subject is the same.
- **A line is not needed.** Many audits name none. KazProof makes none up and looks for the words alone. A table or a report is not read as it is, because nobody can tell what its columns mean. The message says what to write instead.
- **What the audit corrected itself is no mistake that is still there.** The finding is about the sentence that an earlier pass had called wrong. A pass that called it wrong again counts.
- **A document that decides speaks beside the old audit.** The pairs of the comparison are shown at the same place. Agreement is only told if every value of the sentence is in both, because a pair can agree in one of two values. Nothing is judged and nothing is closed. D056 holds.
- **An approval is for the words at the place.** The record of a cell also names its row and its column. Those have to stay as they were, and the approved words are compared with the cell alone.
- **A preview only proposes sources that find more.** Fewer than half of the sentences stays a warning, as D056 says, only where another choice can help. Otherwise the same number is told without one.
- **A file that nobody read stands by name.** Pictures, empty documents, and files that a page links to and that are not there are states of their own. No question of a check waits for them, so they do not make it incomplete, and a picture that says nothing blocks no approval. A document that decides and that nobody read is told as such, because no list can show what contradicts it. Links to the internet, to the root of a site, to a folder and out of the source are not looked at, a file whose name differs only in the size of its letters is there, and nobody has to look at pictures in the frame of a page, of a style sheet or with an empty description.

Applies to S13. Adds to D014, D051 and D056.

## D064 · What a person has to see before they say yes · initial design

25 December 2026. Five trials with invented collections, one of them with 5,600 pages, showed where the window and the steps of a new check led people to a wrong answer or left them without one. The answer sheets were known, so every wrong click could be counted.

- **Nobody confirms what was not shown.** A button confirmed every statement that seemed to agree with a document that decides, and with it wrong sentences became proven. KazProof only says now that both sentences seem to say the same and that it can be wrong. Each pair stands there with both sentences to their end and every number marked, one answer covers the 25 pairs of one page at most, and `They differ` takes a pair out. All at once is possible only for pairs with exactly the same words. An answer counts only for the pair that was shown, so one that changed meanwhile is refused.
- **The names of the documents choose the main language, and not the window.** With `page` and `ar/page` a project that begins with Arabic reads every English page as Arabic. For each order the program counts how many pages find their counterpart, proposes the best one, and says what another choice costs. Whoever changes it later keeps the documents of the former main language, because they get the signs that nobody had to write before. The whole path of one document decides its language before any pattern.
- **A name such as `archive` or `drafts` is a reason to ask and never to decide.** Rules of 2019 decided beside those of today, and no step showed them. Now the step cannot be passed without an answer for each such folder. The console says it and takes `--exclude`. `Archive policy` can hold rules that count, so nothing is left out in silence.
- **Work begins with what is sure.** First what contradicts a document that decides, grouped by that document, then two languages of which one is known to be wrong, then other differences, then questions, and at the end old findings whose sentence is gone. Within each part, what a person or the AI judged comes before what only rules found (D070), and then severity and place count as before. As long as something waits for the judge, the overview names that first. `next`, `review search`, `inbox`, the overview and the text for an agent have one order.
- **What KazProof could not compare is named as work.** More than a thousand statements without a rule stood in one list. Those with a number, a denial or a duty come first and have a count of their own, and the page says that KazProof does not understand every wording. A document that decides and that nobody could read is always named, however many others there are.
- **People know a source by its folder.** The ID says nothing about the folder on purpose, because it stands in every report (D046). So only the window replaces it, and shows the ID where two folders have one name. Names of owners and readers can have letters of every script. An ID cannot.
- **An advice stands beside its reason.** Where a page says which of two pages to correct, the words of the document that decides stand beside it.
- **An agent tries a new check before it makes one.** The trial names old folders, pairs and another main language, and the person answers. So no name of a folder that nobody chose gets into the text. The text also says that findings are proposals, that pairs which seem to agree are never confirmed for the person, and how to go on until nothing is left. If the project has a judge, the agent gets those pairs as questions of its own and proves each answer (D070).

Applies to S13. Adds to D046, D052 and D055, and changes the point about agreement in D057.

## D065 · A check repeats what something changed, and says how far it is · initial design

25 December 2026. In an invented project with 5,600 pages, 57,000 open differences and 2,900 pairs of pages, a check without any change took two to five minutes, the next piece after one decision ten to twenty seconds, and a report 1.4 GB of memory.

- **A sentence of the program is no statement of a document.** What KazProof writes down about a pair of pages was compared like a sentence that somebody wrote, because two names collided. It gave thousands of differences between numbers in file names, and every first check compared everything twice.
- **An answer stands as long as everything that it rests on is the same.** For each pair of pages this is the release, the rules, the description of the project, the list of files of both sources, every file that was read with its content, and the earlier words of both pages with the time since when they stood there. A pair without such a mark, or with evidence that somebody wrote since, is compared. Everything that a page of a site shows can explain another page, so any changed file compares the whole site again. The files themselves are read in every check, because only that proves that they are the same. `watch --full` uses nothing that is known.
- **Who links or confirms something changes no words.** Then the statements are not compared again. An answer still counts for an equal pair that was open, as before.
- **Lists take a few fields of many records and prove each of them.** Totals and lists read only the fields that they need from the database and hold every record against its digest. A record is put together only if it is shown. A window keeps this, and after a change it reads only what the change wrote. What rests on something that was taken back, restored or withdrawn is not used, because the digest of the last change is compared first. An index with these fields in the database was not chosen. It would need a new format, and reading 170,000 records takes only a few seconds.
- **A report is written row by row.** The bytes are the same.
- **Each long part tells what it does and how much is done, and asks whether it has to stop.** This goes through `domain/pace.py`, because comparing and writing lie below the interfaces and must not know them. A stop loses at most one batch, or the comparison of statements, which has no part that could be kept.

Applies to S13. Adds to D012, D014, D019 and D053.

## D070 · An AI agent judges, and a person can overrule it · owner-directed

25 December 2026. The owner decided: "make the AI agent the judge inside KazProof and make it optional but ON by default." Fixed rules find and compare, but they do not understand. In realistic cases about two thirds of what they called a contradiction was none, and half of the real mistakes were missed.

- **What it replaces.** D035 said that an agent only asks, and that nothing which writes is offered to it. D055 said that an agent never decides. Both stay true for approving, verifying a correction, closing, publishing, and for changing documents, settings and permissions. They no longer hold for the verdict about a sentence, a pair of texts or a difference between two languages. The server offers one tool that writes, `judge_record`, and only if the project has a judge. D013 and D014 stay as they are for the rules: what they find is a proposal.
- **A person wins over the judge, and the judge over the rules.** A verdict of the judge is a decision with the role `judge` and the basis `judged`, in the same chain of revisions as every other. So every place that asks how a statement stands gets it without a second way beside the first. An answer of a person is never handed out and never replaced, also if its evidence changed since. Then it waits for a person.
- **KazProof checks what it can check.** Each quotation has to stand letter by letter in the captured version. Only spaces and line breaks may differ. The sentence is no proof of itself, a verdict that needs a proof has one, and the sentence with its lines is still the one of the package. A wrong answer is refused alone. Whether the proof shows the point, no program can tell. That is why the answer is marked as judged by AI and a person can overrule it.
- **A package is a page, and everything stands in it once.** The first form handed out questions one by one, each with its own copy of the lines and passages around it. For 113 KB of pages that made 5.9 MB, and an agent never saw the page as a reader does. Now one text holds the page with its versions, what decides and a numbered list of sentences, and one answer settles the sentences and the differences between the languages. The numbers count all statements of a page, so they do not move while others judge, and a digest in the name of the package tells whether it is still the same page. Single questions with their ID stay possible for programs.
- **What is not called different is not different.** A judge that has read both pages and names a sentence elsewhere has answered the question of the rule as well. Asking it again would double the work and get the same answer. A sentence that is left out is no answer and waits.
- **Code is shown as whole files, and there is a second round.** A line of code that speaks of a page often says the opposite of what the program does, because a default, a switch or a caller stands elsewhere. In a measured case, whole files and one second round for files that the model asked for found every mistake, and passages alone did not. The second round is one per page, holds only captured files that decide and that the permission names, and asks only what was left undecided.
- **What nothing decides is compared once more across the pages.** Two pages can contradict each other without any rule that speaks of it, and no page alone shows that. These sentences are few and short enough to stand in one request, so one question at the end finds them. The result is always a conflict for a person. The judge cannot say which page is right, and it does not guess.
- **A proof belongs to one place.** The same sentence on another page can stand beside another condition. So the evidence that a judge names is bound to the place, and rules never decide with it.
- **What was read is evidence too, if nothing was found.** `insufficient` names the files. If one of them changes, the question waits again.
- **A false alarm of a rule is withdrawn by the judge.** Nobody corrected anything, so there is nothing to verify. After a real mistake that somebody corrected, the finding waits for a person as before.
- **What only rules found is called that.** As long as the judge is on and has not looked, every output says "found by rules, not judged yet". The exit codes and the limits of a gate stay as they were, because a check in a build has no agent at hand. Counting unjudged results as incomplete was refused for that reason.
- **Of two judges the first one counts.** Another one is refused with the name of the first. The same agent can correct itself. Otherwise the last agent would always win, and nobody would see that two of them disagree.
- **Off means as before.** The rules decide again, the evidence of the judge counts for nothing, and its verdicts stay in the history. Switched on again, they count as far as they rest on the same words. The switch is a key of the project file and evaluates at once. A project file without it has a judge, also an old one.
- **A new KazProof throws no answer away.** What a person or the judge said rests on what they read: the sentence with its headings and scope, the words of the evidence, the rules and the dates. The version of KazProof is no part of that, and neither is what it recognizes in a sentence. So these answers have a key of their own. A decision by rules keeps the version in its key, because another version can decide differently. If a new version reads other words in a file, that is a change of the text, and the question waits again. If it only reads the same words in another way, for example a date in them as the time for which they hold, nobody is asked. Answers of earlier versions carry the old key. KazProof builds that key again from its history, to see that nothing else differs. If it cannot, it asks once more and says that the update is the reason.
- **What waits is read once and then followed.** In a project with 40,000 questions, each page read every record four times, which took half a minute. Now the open workspace keeps the list, and the log of events tells which records changed, whoever changed them. Only their places are looked at again. If the documents, the last check or the history are others, everything is read again. Tests compare the list with one that is read afresh after every kind of answer.
- **What the judge has to judge again waits for the judge.** While the judge is on, a verdict of an AI whose evidence changed is no work for a person, and it is counted once. A sentence that is gone from its page still waits for a person, who confirms the removal.
- **On sends nothing.** KazProof opens no connection and starts no agent by itself. A person pastes the text into an agent, connects one to the server, or names a permission file for `judge run`. Everything about permissions, limits, receipts and private texts holds there as for every request to a model.
- **Suggestions stay.** `assist` still suggests beside the queue and decides nothing. It is for a person who wants to decide everything alone, usually with the judge off. The instructions of both are different, so one was not made from the other.

An agent can lie about its name and about what it understood. The name in the history is what it says itself. Applies to S13. Replaces parts of D035 and D055, adds to D009, D011 and D057.
- **The last question gets every sentence of at least four words.** Until 25 December 2026 a rule left out what the judge had called `no_claim` and what named no value and nothing to do. The rule did not know instructions such as "Put the probe in the middle of the room", so in a measured case two of six contradictions between pages were never shown to the judge. A remark too many costs one line. An instruction that is left out is a mistake that nobody sees.

## D071 · A person picks an AI program of this computer, and it judges · owner-directed

25 December 2026. The judge is on in every project (D070), but whoever wanted KazProof to ask a model had to write a permission file and a program around the model. Most people have an AI program with a plan already. Now they choose it once.

- **A known program, no free command.** A table in the library says for each program where it lies, how it is asked and how its answer is read. `claude` and `grok` are ready. A program is only offered after somebody tried it, and only if it works without tools. `codex` has no single option that takes away all of its tools. The free models of `opencode` gave no answer yet when they were tried. `gemini` was not installed where this was written. All three are named and not offered.
- **The model gets one text and nothing else.** The program starts in an empty folder, with few environment variables and no key. The texts go in through a file or the standard input, because others can read a command line. `claude` leaves out the settings, instructions and memory of the person by its options. `grok` gets a home of its own and only the place of the sign-in.
- **An option is no proof.** An empty list of tools left all of them in one program. So KazProof reads what the program itself reports about its tools before it uses an answer. If a tool is there, or if the report is missing, the answer is not used and the run ends. A new version of a program can stop the judge this way. That is better than a model with tools that nobody noticed.
- **Requests and tokens are the limits.** A plan has no price for a request. KazProof cannot see how much of the plan is left, and it says so wherever somebody allows a program. A new permission counts from what was used before, so `--requests 200` means 200 more.
- **The permission stays a file of the person.** `kazproof judge allow` writes it outside of the project, where the window keeps its permissions, and changes no other line in it. `judge run` takes this file if nobody names another one. A project file still permits nothing, and an agent cannot allow. The command asks for the name of the person, like every other decision. D009 holds: nothing is sent before a person allowed it.
- **An answer of another model is not used.** The program can fall back to another model. Then the name in the history would be wrong.
- **What no form can hold is left out.** Nothing makes these programs keep to the form of an answer. Text around the answer and members that the form does not have are dropped. Everything else passes the same checks as before, and what is missing or wrong is refused, each entry by itself. The same holds for every other provider that judges.
- **Small slips cost no verdict.** The first real run found contradictions on both pages of a pair and wrote both letters where one was expected. All of these verdicts were refused. Which page has to change, how grave it is, the cause and the line of a quotation are a help for the reader. They are read as generously as possible, and what stays unclear is told in a note. The verdict, the numbers of the sentences and every quotation stay strict, because the result rests on them.
- **A refused answer is asked once more, and no second time.** An agent sees its refusals and corrects them. A model that a run asks could not, so these questions stayed open and nobody noticed. The request holds only these sentences, each with its reason, and counts like any other. A model that fails twice would fail again, so the question then waits. The question across the pages no longer waits for it.
- **What is sent is said as it is.** A request holds whole pages and mostly whole documents and files of code. The page, `judge allow` and the guide say so. Whatever may not be sent is left out, and the result names it for the person. The model does not read these names.

What remains: the program adds a few lines of its own, such as the date, the system and the path of the empty folder, and KazProof cannot see what its maker keeps. Applies to S13. Adds to D009, D057 and D070.

## D072 · One sentence to an agent is enough · owner-directed

25 December 2026. Whoever wanted an agent to judge had to copy a long text each time. The owner asked for the way that agents have for this: open Claude, or any other agent, and tell it to use KazProof. No provider is built into KazProof for it.

- **Instructions, no connection.** `kazproof agent skill` and one button in the window write the same folder in the open format for agent skills to two places in the home folder: `.claude/skills`, which Claude reads, and `.agents/skills`, the common place that Codex, Grok and OpenCode read. KazProof starts no agent there, sends nothing and changes no settings.
- **Only when asked.** Nothing is written by an installation, a check or an update. `--state` looks, and `--remove` takes out what KazProof wrote.
- **Its own files only.** KazProof notes the digest of each file that it wrote. So an update can replace these, and a file that somebody changed stops the whole command.
- **The skill stays short.** It says how to find the project (`kazproof agent projects`) and lets `kazproof agent prompt work` print the steps. So there is one text for the steps, and it always fits the installed version. The limits of the agent are those of D070.

## D073 · KazProof is parked · owner-confirmed

26 December 2026. The owner parked KazProof after it was compared with Claude alone, on the same documents.

- **Why.** On 50 real files, Claude alone found 146 real mistakes in 9 minutes. KazProof found 65 in about 26 minutes. On three small invented collections both found all 77 mistakes, and KazProof needed 3 to 10 times as much text from the model. Its promise of cheap repeated checks lost its value too: after 20 of 5,600 pages had changed, Claude alone checked them again in one minute. KazProof was stopped before it finished the check of these 5,600 pages, so there is no result for it.
- **What speaks for it.** It found 34 real mistakes in the 50 files that Claude alone missed. The builder of KazProof also ran and judged the comparison, and no independent person has repeated it.
- **What parked means.** Nothing more is built or tested. The code, the history and version 0.1.0rc4 stay. The 15 open tasks stay pending: they are neither done nor dropped. Documents are checked with Claude alone.
- **What would bring it back.** Somebody really needs a recorded approval by a second person, checks without any AI, or a window for people who use no AI agent. Then the owner decides again.

Applies to all stages. It changes no earlier decision about how KazProof works.

## Pending owner choices

| ID | Must resolve before | Decision | Safe default meanwhile |
| --- | --- | --- | --- |
| P01 | Any public distribution | License, ownership notices, stewardship, name clearance and distribution channels | Private, no license grant or external reservations |
| P02 | Real archive replay or sharing | Approved input scope, evidence access, redaction and selected examples | Synthetic fixtures only |
| P03 | Provider evaluation involving external data | Models, allowed fields, retention and cost limits | Offline stubs and no spend |
| P04 | Installing external integrations | Target repositories, permissions, publication mode and thresholds | Local advisory output |
| P05 | Operating a service | Hosting, identity, tenant boundaries, residency, retention and support | Single-user local mode |
| P06 | Each public release | Exact revision, artifact digests, public examples, rollback owner and release authorization | Hold distribution |

Resolve a pending item with a new decision. Earlier tasks remain available whenever they can proceed under the documented default.
