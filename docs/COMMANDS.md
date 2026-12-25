# Every command

[هذا الدليل بالعربية](COMMANDS.ar.md)

This page lists the commands of KazProof with all of their options. It is written from the program, so it belongs to exactly this version. `kazproof COMMAND --help` shows the same in the terminal. What the commands are for stands in the [guides](README.md).

In the first line of each command, `[…]` is optional and `…` can be repeated. `CONFIG` is the project file, usually `project.toml`. If the last column of a table is empty, the meaning says what happens without the option. Three options mean the same everywhere and are not explained again:

| Option | Meaning |
| --- | --- |
| `--json` | Return the full result as JSON |
| `--state-dir PATH` | Keep or look for the state in this folder instead of the one of the project. The path is absolute |
| `--help` | Show the command with its options |

## Contents

- Single commands: [doctor](#kazproof-doctor), [verify](#kazproof-verify), [gate](#kazproof-gate), [find](#kazproof-find), [focus](#kazproof-focus), [impact](#kazproof-impact), [compare](#kazproof-compare), [new](#kazproof-new), [permit](#kazproof-permit), [init](#kazproof-init), [snapshot](#kazproof-snapshot), [sources](#kazproof-sources), [extract](#kazproof-extract), [read](#kazproof-read), [documents](#kazproof-documents), [statements](#kazproof-statements), [claims](#kazproof-claims), [inventory](#kazproof-inventory), [site](#kazproof-site), [translations](#kazproof-translations), [status](#kazproof-status), [audit](#kazproof-audit), [watch](#kazproof-watch), [resume](#kazproof-resume), [reference](#kazproof-reference), [next](#kazproof-next), [inbox](#kazproof-inbox), [dashboard](#kazproof-dashboard), [explain](#kazproof-explain), [report](#kazproof-report), [uses](#kazproof-uses), [import](#kazproof-import), [export](#kazproof-export), [access](#kazproof-access), [runs](#kazproof-runs), [history](#kazproof-history), [app](#kazproof-app)
- `workspace`: [check](#kazproof-workspace-check), [status](#kazproof-workspace-status), [tidy](#kazproof-workspace-tidy), [rebuild](#kazproof-workspace-rebuild), [upgrade](#kazproof-workspace-upgrade), [backup](#kazproof-workspace-backup), [restore](#kazproof-workspace-restore), [saved](#kazproof-workspace-saved), [repair](#kazproof-workspace-repair), [swap](#kazproof-workspace-swap)
- `connector`: [status](#kazproof-connector-status), [check](#kazproof-connector-check)
- `review`: [list](#kazproof-review-list), [search](#kazproof-review-search), [show](#kazproof-review-show), [earlier](#kazproof-review-earlier), [decide](#kazproof-review-decide), [accept](#kazproof-review-accept), [dismiss](#kazproof-review-dismiss), [classify](#kazproof-review-classify), [link](#kazproof-review-link), [unlink](#kazproof-review-unlink), [remove](#kazproof-review-remove), [triage](#kazproof-review-triage), [withdraw](#kazproof-review-withdraw)
- `judge`: [next](#kazproof-judge-next), [record](#kazproof-judge-record), [status](#kazproof-judge-status), [answers](#kazproof-judge-answers), [programs](#kazproof-judge-programs), [allow](#kazproof-judge-allow), [forbid](#kazproof-judge-forbid), [run](#kazproof-judge-run), [on](#kazproof-judge-on), [off](#kazproof-judge-off)
- `assist`: [check](#kazproof-assist-check), [show](#kazproof-assist-show), [run](#kazproof-assist-run), [list](#kazproof-assist-list), [accept](#kazproof-assist-accept), [dismiss](#kazproof-assist-dismiss), [usage](#kazproof-assist-usage)
- `trial`: [lock](#kazproof-trial-lock), [run](#kazproof-trial-run), [score](#kazproof-trial-score)
- `example`: [list](#kazproof-example-list), [show](#kazproof-example-show), [run](#kazproof-example-run)
- `group`: [list](#kazproof-group-list), [show](#kazproof-group-show), [confirm](#kazproof-group-confirm), [join](#kazproof-group-join), [merge](#kazproof-group-merge), [split](#kazproof-group-split), [withdraw](#kazproof-group-withdraw), [dispute](#kazproof-group-dispute), [assign](#kazproof-group-assign)
- `fix`: [list](#kazproof-fix-list), [show](#kazproof-fix-show), [propose](#kazproof-fix-propose), [approve](#kazproof-fix-approve), [reject](#kazproof-fix-reject), [applied](#kazproof-fix-applied), [verify](#kazproof-fix-verify)
- `baseline`: [freeze](#kazproof-baseline-freeze), [verify](#kazproof-baseline-verify), [compare](#kazproof-baseline-compare), [list](#kazproof-baseline-list), [promote](#kazproof-baseline-promote), [rollback](#kazproof-baseline-rollback)
- `change`: [check](#kazproof-change-check), [comment](#kazproof-change-comment)
- `settings`: [show](#kazproof-settings-show), [change](#kazproof-settings-change), [pairs](#kazproof-settings-pairs), [languages](#kazproof-settings-languages)
- `agent`: [serve](#kazproof-agent-serve), [skill](#kazproof-agent-skill), [projects](#kazproof-agent-projects), [prompt install](#kazproof-agent-prompt-install), [prompt work](#kazproof-agent-prompt-work)
- `setup`: [show](#kazproof-setup-show), [add](#kazproof-setup-add), [remove](#kazproof-setup-remove)

## kazproof doctor

Validate a local project without acquiring sources

```sh
kazproof doctor CONFIG [--json] [--state-dir PATH] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Also check this permission file and show what it allows | none |

## kazproof verify

Check ledger consistency and any supplied file digests

```sh
kazproof verify FOLDER [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Local ledger directory | required |

## kazproof gate

Return 1 for open ledger issues or incomplete review

```sh
kazproof gate FOLDER [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Local ledger directory | required |

## kazproof find

Search claims, findings and facts

```sh
kazproof find FOLDER QUERY [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Local ledger directory | required |
| `QUERY` | ID or text to look for | required |

## kazproof focus

Inspect a page or the first partial coverage entry

```sh
kazproof focus FOLDER [DOC] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Local ledger directory | required |
| `DOC` | Page to inspect. Default is the first that was only read in part |  |

## kazproof impact

Show what changed sources affect, or rank review candidates of a ledger for explicit paths

```sh
kazproof impact FOLDER [--json] [--change PATH…] [--lines PATH:START,COUNT…] [--related-limit RELATED_LIMIT] [--as-of TIME] [--no-snapshot] [--permissions FILE] [--keep-nothing] [--limit N] [--full] [--state-dir PATH]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Local ledger directory or project configuration | required |
| `--change` | Ledger: a file that changed, repeatable | none |
| `--lines` | Ledger: changed lines of the former file, where a count of 0 is an insertion, repeatable | none |
| `--related-limit` | Ledger: most related IDs that the text view shows | `5` |
| `--as-of` | Project: evaluation time in UTC, or now | none |
| `--no-snapshot` | Project: compare the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--keep-nothing` | Project: do not even keep the new captures | off |
| `--limit` | Project: only the first N entries of each list, the gravest first, and how many there are besides | none |
| `--full` | Project: recheck everything | off |

## kazproof compare

Compare governing documents with the pages they govern, or two UTF-8 files for line and number changes

```sh
kazproof compare LEFT [RIGHT] [--json] [--rule RULE] [--relation VALUE…] [--no-snapshot] [--permissions FILE] [--state-dir PATH] [--as-of TIME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `LEFT` | Project configuration, or the first of two files | required |
| `RIGHT` | The second file. Leave it out for a project | none |
| `--rule` | Project: only this rule | none |
| `--relation` | Project: list this kind, repeatable. Default is everything that needs a person. Allowed: `conflict`, `outdated`, `disagreement`, `stale`, `upcoming`, `unclear`, `qualifier`, `basis`, `missing`, `extra`, `order`, `agrees`, `same` |  |
| `--no-snapshot` | Project: compare the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof new

Make a folder with a project file for a first check

```sh
kazproof new FOLDER [--json] [--governing] [--documents PATH…] [--decided-by PATH…] [--exclude PATH…] [--permissions FILE] [--language TAG…] [--pairs VALUE] [--name NAME] [--example] [--dry-run] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | A folder that does not exist yet | required |
| `--governing` | Also a folder for documents that decide what is right, such as a policy | off |
| `--documents` | A folder with documents to check that stays where it is, repeatable. Write ar=PATH if everything in it is in this language | none |
| `--decided-by` | The same for a folder with documents that decide what is right, such as a policy, repeatable | none |
| `--exclude` | Leave out this folder in one of them, such as an archive or drafts, repeatable | none |
| `--permissions` | A new permission file outside of the project, which says where `--documents` and `--decided-by` lie. Later commands need it | none |
| `--language` | Language of the documents such as en or ar, the main one first, repeatable | none |
| `--pairs` | Yes compares pages in two languages that belong together by their names, no says that none do. Without it `--dry-run` shows which ones they are, and nothing pairs them. Allowed: `yes`, `no` | none |
| `--name` | Name of the project, otherwise made from the name of the folder | none |
| `--example` | Fill the folder with an invented library, to try everything without documents of your own | off |
| `--dry-run` | Check everything and say what would be made, without writing | off |
| `--actor` | Name recorded in the event history | `operator` |

## kazproof permit

Say in a permission file where the sources outside of the project lie

```sh
kazproof permit CONFIG --permissions FILE [--state-dir PATH] [--json] [--folder SOURCE=PATH…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--folder` | The folder of a source with elsewhere = true, repeatable | none |
| `--permissions` | The permission file. A new one is made, and in an existing one everything else stays as it is. The file lies outside of the project | required |

## kazproof init

Create or confirm the local workspace without reading sources

```sh
kazproof init CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--aside] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--aside` | Begin anew although there is a state, for one that nothing can be done with any more. It is kept beside the new one | off |
| `--actor` | Name recorded in the event history | `operator` |

## kazproof workspace check

Verify history, references and content

```sh
kazproof workspace check CONFIG [--state-dir PATH] [--json] [--saved COPY]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--saved` | An earlier backup. The history has to go on from where it ends | none |

## kazproof workspace status

Tell in which form the stored state is, how large, and what can be removed. For the result of the last check use kazproof status

```sh
kazproof workspace status CONFIG [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |

## kazproof workspace tidy

Remove former states, old databases, copies for others or half finished folders, by the names that status tells

```sh
kazproof workspace tidy CONFIG [NAME…] [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `NAME` | What to remove, at least one | none |

## kazproof workspace rebuild

Write the indexes again from the history

```sh
kazproof workspace rebuild CONFIG [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |

## kazproof workspace upgrade

Migrate the state format after a backup

```sh
kazproof workspace upgrade CONFIG [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |

## kazproof workspace backup

Write a verified copy to a new directory

```sh
kazproof workspace backup CONFIG TARGET [--state-dir PATH] [--json] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `TARGET` | New directory for the copy | required |
| `--permissions` | Says where folders outside of the project lie, so that nothing is written among their documents. The file lies outside of the project | none |

## kazproof workspace restore

Rebuild missing state from a backup

```sh
kazproof workspace restore CONFIG SOURCE [--state-dir PATH] [--json] [--aside]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `SOURCE` | Directory of a backup | required |
| `--aside` | Put the backup in the place of the present state, which is kept beside it. Without this option a restore replaces nothing | off |

## kazproof workspace saved

Tell what a backup holds, whether it is complete, and what came later here

```sh
kazproof workspace saved CONFIG SOURCE [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `SOURCE` | Directory of a backup | required |

## kazproof workspace repair

Bring missing or altered content back from a backup. The history is not touched

```sh
kazproof workspace repair CONFIG SOURCE [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `SOURCE` | Directory of a backup | required |

## kazproof workspace swap

Put a former state back that made room for another one, and keep the present one in the same way

```sh
kazproof workspace swap CONFIG NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `NAME` | Name of the former state, as status tells it | required |

## kazproof snapshot

Capture configured sources as immutable revisions

```sh
kazproof snapshot CONFIG [--state-dir PATH] [--json] [--source ID…] [--full] [--retry] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--source` | Limit to a source, repeatable | none |
| `--full` | Other systems: list every document again, although the changes would be enough | off |
| `--retry` | Published sites: only ask for pages that the last capture did not get, and keep the others | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof sources

List each source as a whole, with its newest capture and gaps. For single files and what became of them use kazproof documents

```sh
kazproof sources CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--source ID…] [--entries]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--source` | Only this source, repeatable | none |
| `--entries` | With `--json`: every file as it was captured, every ignored path and every gap. What was read from a file tells kazproof documents | off |

## kazproof connector status

Show how far each scope is known, without asking the other system

```sh
kazproof connector status CONFIG [--state-dir PATH] [--json] [--source ID…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--source` | Only this source, repeatable | none |

## kazproof connector check

Try with real requests whether a connector keeps the rules that a capture relies on. Nothing is recorded

```sh
kazproof connector check CONFIG SOURCE [--state-dir PATH] [--json] [--permissions FILE] [--scope NAME…] [--limit N] [--pages N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `SOURCE` | Configured source of the kind feed | required |
| `--permissions` | Names the program that may be asked. The file lies outside of the project | none |
| `--scope` | Try only this scope, repeatable | none |
| `--limit` | Documents to ask for in one page | `500` |
| `--pages` | Most pages of one list, a longer one is not tried to its end | `200` |

## kazproof extract

Read pages into statements and keep earlier evidence and decisions

```sh
kazproof extract CONFIG [--state-dir PATH] [--json] [--source ID…] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--source` | Read this source, repeatable. Default is every publication, translation and obligation |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof read

Show what was read out of a captured file, with the place of every part and what is missing

```sh
kazproof read CONFIG SOURCE PATH [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--limit N] [--skip N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `SOURCE` | Configured source | required |
| `PATH` | Path of the file inside of the source | required |
| `--limit` | Number of parts to show, 200 without this | `200` |
| `--skip` | Number of parts to leave out before them | `0` |

## kazproof documents

List single files with what became of each: read, read in part, refused with the reason, or changed since. For the captures of whole sources use kazproof sources

```sh
kazproof documents CONFIG [--state-dir PATH] [--json] [--state VALUE…] [--source ID] [--path PAGE] [--find TEXT] [--limit N] [--skip N] [--permissions FILE] [--now]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--state` | Only files with this state, repeatable. open: something waits for a person there. Default is every document. Allowed: `refused`, `partly`, `unknown`, `missing`, `picture`, `empty`, `waiting`, `read`, `other`, `left-out`, `changed`, `open` |  |
| `--source` | Only this source | none |
| `--path` | Only this file, or every file below this folder | none |
| `--find` | Only files with these words in their path. Case, vowel marks and the forms of a letter do not matter | none |
| `--limit` | Show at most this many rows, 1 to 500. Default is 50 | `50` |
| `--skip` | Number of rows to leave out before them | `0` |
| `--permissions` | With `--now`: names the folders outside of the project that may be looked at. The file lies outside of the project | none |
| `--now` | Also look at the files as they are now, and tell which of them differ from the last capture. Nothing is stored | off |

## kazproof statements

List the recorded statements of a page or source with their meaning, and what waits for a person there

```sh
kazproof statements CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--source ID] [--path PAGE] [--disposition VALUE] [--lacking VALUE] [--find TEXT] [--limit N] [--skip N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--source` | Only statements in this source | none |
| `--path` | Only statements on this page, or on every page below this folder | none |
| `--disposition` | Only statements of this kind. Allowed: `checkable`, `procedure`, `narrative`, `example`, `unclassified` | none |
| `--lacking` | Only statements that kept the last check incomplete. evidence: they need some, and nothing was found that speaks of them. agrees: a document that decides says the same, and nobody confirmed it. proof: their evidence does not show enough. Allowed: `evidence`, `proof`, `agrees` | none |
| `--find` | Only statements with these words. Case, vowel marks and the forms of a letter do not matter | none |
| `--limit` | Show at most this many rows, 1 to 500. Default is all of them |  |
| `--skip` | Number of rows to leave out before them | `0` |

## kazproof claims

Record hand-written claims, evidence selectors and their locations

```sh
kazproof claims CONFIG CLAIMS [--state-dir PATH] [--json] [--name NAME] [--dry-run] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `CLAIMS` | TOML file with claims and selectors | required |
| `--name` | Origin name, default is the file name without its extension |  |
| `--dry-run` | Check the file without writing | off |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof inventory

List public commands, options and registry names that no document describes

```sh
kazproof inventory CONFIG [--state-dir PATH] [--json] [--status VALUE…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--status` | List the names with this status, repeatable. Allowed: `undocumented`, `example`, `elsewhere`, `documented`, `internal`, `hidden` | none |
| `--no-snapshot` | Use the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof site

Compare the written pages with a captured site

```sh
kazproof site CONFIG [--state-dir PATH] [--json] [--site ID…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--site` | Compare only this site, repeatable | none |
| `--no-snapshot` | Use the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof translations

Compare pages and program texts with their versions in other languages

```sh
kazproof translations CONFIG [--state-dir PATH] [--json] [--translation ID…] [--language TAG…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--translation` | Compare only this translation, repeatable | none |
| `--language` | Compare only versions in this language, repeatable | none |
| `--no-snapshot` | Use the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof status

Tell when the last check ran, what waits, what changed since the check before, what was not read, and what to do next. For the stored state itself use kazproof workspace status

```sh
kazproof status CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--now]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | With `--now`: names the folders outside of the project that may be looked at. The file lies outside of the project | none |
| `--now` | Also look at the files as they are now, and tell which of them differ from the last capture. Nothing is stored | off |

## kazproof audit

Capture sources, evaluate every linked statement and record decisions

```sh
kazproof audit CONFIG [--state-dir PATH] [--json] [--no-snapshot] [--permissions FILE] [--as-of TIME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--no-snapshot` | Evaluate the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof watch

Capture sources once, recheck what changed and record the result

```sh
kazproof watch CONFIG [--state-dir PATH] [--json] [--no-snapshot] [--permissions FILE] [--full] [--as-of TIME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--no-snapshot` | Compare the snapshots that already exist | off |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `--full` | Recheck everything and still report only differences | off |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof resume

Continue an interrupted audit or watch

```sh
kazproof resume CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof review list

Show statements that wait for a person

```sh
kazproof review list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |

## kazproof review search

Find review work by its kind, state, document, language or words

```sh
kazproof review search CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--kind VALUE…] [--state VALUE…] [--severity VALUE…] [--owner VALUE…] [--source ID…] [--document SOURCE/PATH…] [--language TAG…] [--judged VALUE…] [--text WORDS] [--skip N] [--limit N] [--around ID]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--kind` | Only this kind, repeatable. A finding is a statement that its evidence contradicts. Allowed: `finding`, `recheck`, `undecided`, `comparison`, `uncertain`, `unclassified`, `decided`, `conflict`, `outdated`, `disagreement`, `stale`, `upcoming`, `unclear`, `qualifier`, `basis`, `missing`, `extra`, `order` | none |
| `--state` | Only what is in this state, repeatable. Default is what waits. Allowed: `waiting`, `confirmed`, `corrected`, `deferred`, `accepted`, `answered`, `uncompared`, `closed`, `all` |  |
| `--severity` | Only findings that are this grave, repeatable. Allowed: `Critical`, `High`, `Medium`, `Low` | none |
| `--owner` | Only findings on which this side has to act, repeatable. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` | none |
| `--source` | Only what concerns this source, repeatable | none |
| `--document` | Only what concerns this document, on either side, repeatable | none |
| `--language` | Only statements in this language, repeatable | none |
| `--judged` | Only this, repeatable, in every state. waiting: only rules have looked. ai: the AI judge said it. disagree: it said the opposite of the rules. nothing: it found nothing that decides it. person: a person said it. Allowed: `waiting`, `ai`, `disagree`, `nothing`, `person` | none |
| `--text` | Only what holds all of these words, in the statements, the places or the reasons | none |
| `--skip` | Leave out the first ones | `0` |
| `--limit` | How many to show, at most 200 | `20` |
| `--around` | Also tell where this one stands, and which ones are before and after it | none |

## kazproof review show

Show one piece of review work with both sides, the reason, the possible answers and its history

```sh
kazproof review show CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `ID` | Finding, comparison, decision, statement or recheck, as review search and next name it | required |
| `--actor` | Who would answer. Some answers need another person than the one before | `operator` |

## kazproof review earlier

List the findings of an earlier audit by their own numbers, with what became of the sentence of each

```sh
kazproof review earlier CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--audit NAME] [--became VALUE…] [--answer VALUE…] [--text WORDS] [--skip N] [--limit N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--audit` | Only findings of this earlier audit | none |
| `--became` | Only these, repeatable. stands: the sentence is still there. changed: the page does not have it now. gone: the page is not there. unread: nobody can tell. Allowed: `stands`, `unread`, `changed`, `gone` | none |
| `--answer` | Only these, repeatable, by what the AI judge or a person says about the sentence of today. wrong: it is wrong. unsure: the documents do not tell. right: it is not wrong. nobody: nobody has judged it. Allowed: `wrong`, `unsure`, `right`, `nobody` | none |
| `--text` | Only what holds all of these words, such as an old number | none |
| `--skip` | Leave out the first ones | `0` |
| `--limit` | How many to show, at most 500 | `50` |

## kazproof review decide

Record a decision on the current evidence of a claim or one of its places

```sh
kazproof review decide CONFIG ID --verdict VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--question VALUE] [--as-of TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Claim, occurrence, decision or finding. A finding about two pages answers for its difference only | required |
| `--verdict` | What the evidence says about the statement. no_claim: nothing in it can be right or wrong. Allowed: `supported`, `contradicted`, `insufficient`, `conflict`, `partial`, `no_claim` | required |
| `--reason` | Why, for the history | required |
| `--question` | Which question is answered, needed if several are open. Allowed: `behavior`, `obligation`, `publication`, `measurement`, `translation` | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | The person who decides | required |

## kazproof review accept

Confirm that two statements are about the same subject, so that the governing one decides from then on

```sh
kazproof review accept CONFIG [ID…] --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--relation VALUE…] [--rule RULE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Comparison | none |
| `--relation` | All open comparisons of this kind, repeatable. Allowed: `same`, `agrees`, `conflict`, `outdated`, `upcoming`, `unclear`, `qualifier` | none |
| `--rule` | With `--relation`, only comparisons under this rule | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review dismiss

Set a difference between documents aside until one of its statements changes

```sh
kazproof review dismiss CONFIG [ID…] --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--relation VALUE…] [--rule RULE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Comparison | none |
| `--relation` | All open comparisons of this kind, repeatable. Allowed: `conflict`, `outdated`, `disagreement`, `stale`, `upcoming`, `unclear`, `qualifier`, `basis`, `missing`, `extra`, `order`, `agrees`, `same` | none |
| `--rule` | With `--relation`, only comparisons under this rule | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review classify

Say whether a statement needs evidence, such as after a reading left it open

```sh
kazproof review classify CONFIG ID… --as VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Claim or occurrence | required |
| `--as` | Checkable statements need evidence, the others do not. Allowed: `checkable`, `procedure`, `narrative`, `example` | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review link

Say which evidence answers a question about statements

```sh
kazproof review link CONFIG ID… --source ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--path PATH] [--key KEY | --symbol NAME | --run NAME | --lines FIRST-LAST | --quote TEXT | --option COMMAND] [--at PLACE] [--limit VALUE] [--question VALUE] [--context]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Claim or occurrence, or a finding or cause for all of its statements | required |
| `--source` | Source that holds the evidence | required |
| `--path` | File in that source | none |
| `--key` | Key of a structured file, such as limits.rows | none |
| `--symbol` | Function, class or constant of a Python file | none |
| `--run` | Recorded test or measurement of a results file | none |
| `--lines` | Lines of the file, such as 12-14 | none |
| `--quote` | Exact text in the file | none |
| `--option` | Command or option of a program, such as 'records export `--days`' | none |
| `--at` | With `--quote`: where the words stand, as kazproof read names the place, if the file holds the same words in several places. This is also the way for Word and PDF files, which have no lines | none |
| `--limit` | What the value of `--key` or `--symbol` is, if its name does not say so. Allowed: `maximum`, `minimum` | none |
| `--question` | Which question the evidence answers. Allowed: `behavior`, `obligation`, `publication`, `measurement` | `behavior` |
| `--context` | Show it to reviewers, but do not decide with it | off |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review unlink

Say that linked evidence does not answer the question

```sh
kazproof review unlink CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--question VALUE] [--selector ID]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Claim or occurrence | required |
| `--question` | Only the evidence for this question. Allowed: `behavior`, `obligation`, `publication`, `measurement` | none |
| `--selector` | Only this piece of evidence, as shown by kazproof explain | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review remove

Confirm that a statement which is no longer found was removed on purpose

```sh
kazproof review remove CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Claim or occurrence | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who confirms it | required |

## kazproof review triage

Decide who acts on a finding, how grave it is or whether it can wait

```sh
kazproof review triage CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--status VALUE] [--owner VALUE] [--severity VALUE] [--impact TEXT] [--until TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Finding, or a cause for all of its findings | required |
| `--status` | Deferred work stays open, an accepted finding is an exception. Allowed: `open`, `triaged`, `deferred`, `accepted` | none |
| `--owner` | Who has to act. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` | none |
| `--severity` | How grave the mistake is. Allowed: `Critical`, `High`, `Medium`, `Low` | none |
| `--impact` | What the mistake does to readers | none |
| `--until` | When an accepted or deferred finding opens again, needed for accepted ones | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof review withdraw

Say that a finding was wrong, after another person looked at its evidence with review decide

```sh
kazproof review withdraw CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--seen` | What you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded | none |
| `ID` | Finding, or a cause for all of its findings | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof judge next

Hand out the next package: one page with its versions in other languages, what decides, and its sentences as a numbered list, the gravest page first

```sh
kazproof judge next CONFIG [--state-dir PATH] [--json] [--share K/N] [--brief] [--seen MARK] [--output FILE] [--page SOURCE/PATH] [--with SOURCE/PATH…] [--items] [--limit N] [--kind VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--share` | Only pages of the K-th of N parts, such as 2/4, for several agents side by side. The parts stay the same while others judge | none |
| `--brief` | Without the instructions, for an agent that has read them | off |
| `--seen` | Leave out the documents that decide, if they still have this mark. The package before names it | none |
| `--output` | Write the package into this file instead, for a program that cuts long outputs. Only a file with an earlier package is replaced | none |
| `--page` | Only this page, whatever comes first | none |
| `--with` | For `--page`: these files of ALL FILES as a whole in place of those that KazProof chose, at most 12 | none |
| `--items` | For programs: one object for each question with everything beside it, instead of the page as one text | off |
| `--limit` | For programs: questions of one package, at most 50. Default is 15 |  |
| `--kind` | Only this kind. contradiction: rules say it is wrong. pair: two texts differ. open: no rule could decide. unlinked: nothing was found that decides it. agreement: rules say it is right. across: which undecided sentences contradict each other, after everything else. Allowed: `contradiction`, `pair`, `open`, `unlinked`, `agreement`, `across` | none |

## kazproof judge record

Check the answers of an agent and keep those that stand up to it. Repeating a file changes nothing

```sh
kazproof judge record CONFIG [FILE] [--state-dir PATH] [--json] [--answers JSON] [--agent NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `FILE` | File with the answer about the page as JSON, or with one object for each question. - reads the standard input | none |
| `--answers` | The answers themselves instead of a file | none |
| `--agent` | Name of the agent and model that judged, for the history | `ai` |

## kazproof judge status

Tell what was judged and by whom, what waits, what was refused, and where a person or the rules say something else

```sh
kazproof judge status CONFIG [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |

## kazproof judge answers

List what the judge said by its cause, the gravest first, with the sentence, the proof and what the rules had said

```sh
kazproof judge answers CONFIG [--state-dir PATH] [--json] [--which VALUE] [--skip N] [--limit N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--which` | Only answers of this kind. disagree is where the rules had said the opposite, and overruled where a person did. Default is wrong. Allowed: `wrong`, `true`, `unrelated`, `noclaim`, `nothing`, `partial`, `disagree`, `overruled` | `wrong` |
| `--skip` | Causes before this part of the list | `0` |
| `--limit` | Causes in this part, at most 100. Default is 20 | `20` |

## kazproof judge programs

List the AI programs of this computer that can judge. Nothing is sent

```sh
kazproof judge programs [--json]
```

## kazproof judge allow

Let an AI program of this computer judge this project, and say what it may see and how much it may use. Nothing is sent yet

```sh
kazproof judge allow CONFIG --program VALUE --actor NAME [--state-dir PATH] [--json] [--model NAME] [--effort VALUE] [--requests N] [--until DATE] [--source NAME…] [--hide WORD…] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--program` | The program, as kazproof judge programs names it. Allowed: `claude`, `grok`, `opencode`, `codex`, `gemini` | required |
| `--model` | The model. Default is the first one that kazproof judge programs names |  |
| `--effort` | How long the model thinks. More takes longer and uses more of your plan. Allowed: `low`, `medium`, `high`, `xhigh`, `max` | none |
| `--requests` | Most requests from now on. Each one holds one page. A page with code can need a second one, and a page with a refused answer gets one more. Default is 200 | `200` |
| `--until` | The last day, such as 2027-08-31. Default is 90 days from now |  |
| `--source` | A source that it may see, repeatable. Default is every source of the project |  |
| `--hide` | A name that nobody outside may read, repeatable. It is taken out of every text | none |
| `--permissions` | The permission file to write. Default is the one that the window uses for this project. Everything else in it stays. The file lies outside of the project |  |
| `--actor` | The person who allows it | required |

## kazproof judge forbid

Take the permission of such a program back. What it judged is kept

```sh
kazproof judge forbid CONFIG --program VALUE [--state-dir PATH] [--json] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--program` | The program. Allowed: `claude`, `grok`, `opencode`, `codex`, `gemini` | required |
| `--permissions` | The permission file to change. Default is the one that the window uses for this project. The file lies outside of the project |  |

## kazproof judge run

Let a permitted model judge. It gets the same pages, and its answers pass the same checks

```sh
kazproof judge run CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--limit N] [--jobs N] [--kind VALUE] [--dry-run] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Names the models that may be asked, what they may see and what they may use. The file lies outside of the project | none |
| `--provider` | Which of the permitted models, if there are several | none |
| `--limit` | Most pages of this run. A page with code can need a second request, a page with a refused answer gets one more, and the last one compares all pages. Default is 100 | `100` |
| `--jobs` | Requests at the same time, at most 16. The limits of the permission hold for all of them together. Default is 4 | `4` |
| `--kind` | Only this kind. Allowed: `contradiction`, `pair`, `open`, `unlinked`, `agreement`, `across` | none |
| `--dry-run` | Show word by word what would be sent. Nothing is | off |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof judge on

Let the judge have the last word after the rules. Its former verdicts count again, as far as nothing changed since

```sh
kazproof judge on CONFIG [--state-dir PATH] [--json] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--actor` | Who switches, for the history | `operator` |

## kazproof judge off

Let rules and people decide alone. The verdicts of the judge are kept and stop counting

```sh
kazproof judge off CONFIG [--state-dir PATH] [--json] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--actor` | Who switches, for the history | `operator` |

## kazproof assist check

Ask one question about an invented product, to see whether a provider answers

```sh
kazproof assist check CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Names the models that may be asked, what they may see and what they may use. The file lies outside of the project | none |
| `--provider` | Which of the permitted models, if there are several | none |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof assist show

Show word by word what would be sent, and what it could cost. Nothing is sent

```sh
kazproof assist show CONFIG [ID…] [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--purpose VALUE] [--limit N] [--again] [--as-of TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Names the models that may be asked, what they may see and what they may use. The file lies outside of the project | none |
| `--provider` | Which of the permitted models, if there are several | none |
| `--purpose` | Judge: look at the evidence of a statement. classify: say what a sentence is that no rule recognized. Allowed: `judge`, `classify` | `judge` |
| `--limit` | Most requests of this run | `20` |
| `--again` | Also ask what this model already answered | off |
| `ID` | Claims, occurrences or decisions, instead of everything that waits | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |

## kazproof assist run

Ask, and keep every answer as a suggestion that decides nothing

```sh
kazproof assist run CONFIG [ID…] [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--purpose VALUE] [--limit N] [--again] [--as-of TIME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Names the models that may be asked, what they may see and what they may use. The file lies outside of the project | none |
| `--provider` | Which of the permitted models, if there are several | none |
| `--purpose` | Judge: look at the evidence of a statement. classify: say what a sentence is that no rule recognized. Allowed: `judge`, `classify` | `judge` |
| `--limit` | Most requests of this run | `20` |
| `--again` | Also ask what this model already answered | off |
| `ID` | Claims, occurrences or decisions, instead of everything that waits | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof assist list

Show suggestions, and statements for which no usable answer came

```sh
kazproof assist list CONFIG [--state-dir PATH] [--json] [--all]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--all` | Also those that a person settled or that are out of date | off |

## kazproof assist accept

Take suggestions over as your own decision, if nothing speaks against them

```sh
kazproof assist accept CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--as-of TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Suggestions | required |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof assist dismiss

Set suggestions aside. The statements go on waiting for a person

```sh
kazproof assist dismiss CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Suggestions | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof assist usage

Show every request that was sent, what it used and what is left

```sh
kazproof assist usage CONFIG [--state-dir PATH] [--json] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Also show what is left of the limits in this file. The file lies outside of the project | none |

## kazproof trial lock

Settle cases and labels before a model is asked, and part them

```sh
kazproof trial lock CASES --output FOLDER --labels FILE [--json] [--seed TEXT]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CASES` | TOML file with cases and their labels | required |
| `--output` | New folder for the cases without their labels | required |
| `--labels` | New file for the labels, outside of that folder. Nobody and nothing that answers may read it | required |
| `--seed` | Decides the order of the cases. Default is a random one, which is kept with the labels |  |

## kazproof trial run

Ask every case once, without the labels

```sh
kazproof trial run CONFIG --packet FOLDER --output FILE [--state-dir PATH] [--json] [--limit N] [--actor NAME] [--permissions FILE] [--provider NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--packet` | Cases as kazproof trial lock wrote them | required |
| `--output` | File for the answers. If it exists already, the run goes on | required |
| `--limit` | Most cases of this run | none |
| `--actor` | Who runs this, for the history | `operator` |
| `--permissions` | Names the models that may be asked, what they may see and what they may use. The file lies outside of the project | none |
| `--provider` | Which of the permitted models, if there are several | none |

## kazproof trial score

Compare the answers with the labels, and say what the model may be used for

```sh
kazproof trial score CONFIG --packet FOLDER --labels FILE --answers FILE [--state-dir PATH] [--json] [--output FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--packet` | Cases as kazproof trial lock wrote them | required |
| `--labels` | The right answers that were put aside when the cases were locked | required |
| `--answers` | File that kazproof trial run wrote | required |
| `--output` | New file for the result as JSON | none |

## kazproof example list

Show the examples of the project and how their last run ended

```sh
kazproof example list CONFIG [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |

## kazproof example show

Show word by word what would be executed. Nothing is

```sh
kazproof example show CONFIG ID [--state-dir PATH] [--json] [--permissions FILE] [--place NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Example | required |
| `--permissions` | Also tell whether this file allows it. The file lies outside of the project | none |
| `--place` | Which place of the permission file. Needed if it has several | none |

## kazproof example run

Execute examples as they stand in the last captures, each with its planted mistakes

```sh
kazproof example run CONFIG [ID…] [--state-dir PATH] [--json] [--place NAME] [--receipts FILE] [--actor NAME] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--place` | Which place of the permission file. Needed if it has several | none |
| `--receipts` | Also write the results as recorded runs, which a source can hold as evidence | none |
| `--actor` | Who runs this, for the history | `operator` |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |
| `ID` | Examples, instead of all that the permission file allows | none |

## kazproof group list

Show causes, and proposals for findings without one

```sh
kazproof group list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--all]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--all` | Also show causes that were merged, split, withdrawn or resolved | off |

## kazproof group show

Show a cause or a proposal with each finding, its places and its history

```sh
kazproof group show CONFIG ID [--as NAME…] [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause or proposal | required |

## kazproof group confirm

Record a proposed cause, or one that you see in findings of your choice

```sh
kazproof group confirm CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Proposal, or findings that have one cause | required |
| `--title` | A short name for it | none |
| `--mechanism` | How the findings came about | none |
| `--remedy` | What settles all of them | none |
| `--owner` | Who has to act. Default is taken from the findings or causes. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group join

Add findings to a cause

```sh
kazproof group join CONFIG ID FINDING… --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `FINDING` | Finding, or a proposal for all of its findings | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group merge

Make one cause of several, which stay in the history

```sh
kazproof group merge CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `--title` | A short name for it | none |
| `--mechanism` | How the findings came about | none |
| `--remedy` | What settles all of them | none |
| `--owner` | Who has to act. Default is taken from the findings or causes. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group split

Make two causes of one, which stays in the history

```sh
kazproof group split CONFIG ID FINDING… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `FINDING` | Findings that have a cause of their own, described by the options | required |
| `--title` | A short name for it | none |
| `--mechanism` | How the findings came about | none |
| `--remedy` | What settles all of them | none |
| `--owner` | Who has to act. Default is taken from the findings or causes. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group withdraw

Say that findings have no common cause. They stay open

```sh
kazproof group withdraw CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group dispute

Say that somebody else has to act

```sh
kazproof group dispute CONFIG ID --owner VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `--owner` | Who has to act. Allowed: `docs`, `product`, `publication`, `translation`, `policy` | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof group assign

Decide who has to act, also to end a dispute

```sh
kazproof group assign CONFIG ID --owner VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Cause | required |
| `--owner` | Who has to act. Allowed: `docs`, `product`, `publication`, `translation`, `policy` | required |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof fix list

Show corrections, and causes without one

```sh
kazproof fix list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--all]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--all` | Also show corrections that were rejected or verified | off |

## kazproof fix show

Show what a correction changes at every place, and its history

```sh
kazproof fix show CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--output FOLDER]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `ID` | Correction, or its cause | required |
| `--output` | Write the patches there | none |

## kazproof fix propose

Write the correction that the evidence asks for and try it on a copy of the state

```sh
kazproof fix propose CONFIG ID --actor NAME [--state-dir PATH] [--json] [--summary TEXT] [--patch SOURCE=FILE…] [--words PLACE=TEXT…] [--claims FILE] [--output FOLDER] [--dry-run]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Confirmed cause | required |
| `--summary` | What the correction does. Default is the remedy of the cause |  |
| `--patch` | A patch that you wrote for a source, repeatable | none |
| `--words` | Your own words for one place, with its markup as fix show gives it in passage, repeatable. The rules write the others | none |
| `--claims` | Also write a patch for this file of claims | none |
| `--output` | Write the patches there | none |
| `--dry-run` | Show the correction without recording it | off |
| `--actor` | The person who answers for the words | required |

## kazproof fix approve

Agree with a proposal that somebody else wrote

```sh
kazproof fix approve CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--revision N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Correction, or its cause | required |
| `--revision` | The revision that you have read. If the correction has another one by now, nothing is decided | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof fix reject

Give a correction up, so that its findings wait for another one

```sh
kazproof fix reject CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--revision N]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Correction, or its cause | required |
| `--revision` | The revision that you have read. If the correction has another one by now, nothing is decided | none |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof fix applied

Look at the sources again after somebody changed them, and record the correction

```sh
kazproof fix applied CONFIG ID --actor NAME [--state-dir PATH] [--json] [--summary TEXT] [--as-of TIME] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Approved correction, or a confirmed cause that somebody corrected without a proposal | required |
| `--summary` | What was changed. Default is the summary of the proposal, or the remedy of the cause |  |
| `--as-of` | Evaluation time in UTC, or now. Default is the time of the last evaluation |  |
| `--actor` | The person who answers for the words, if they are not the approved ones | required |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |

## kazproof fix verify

Judge the new state and the former one again, and close the findings if every place is right

```sh
kazproof fix verify CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--inspected ID…] [--as-of TIME] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Correction, or its cause | required |
| `--inspected` | A place that you read because no rule can judge it, repeatable | none |
| `--as-of` | Evaluation time in UTC, or now. Default is the time of the last evaluation |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who verifies. Whoever wrote a part of the correction cannot do that | required |
| `--permissions` | What this run may do beyond reading local files, such as asking a published site. The file lies outside of the project | none |

## kazproof reference

Compare generated tables in the pages with the product, and write a patch for those that differ

```sh
kazproof reference CONFIG [REFERENCE…] [--state-dir PATH] [--json] [--edited] [--output FOLDER]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `REFERENCE` | Only these references of the project file | none |
| `--edited` | Also replace a table that somebody changed by hand | off |
| `--output` | Write the patches there | none |

## kazproof next

Show the next pieces of work with their evidence, the gravest first

```sh
kazproof next CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--limit N] [--after ID] [--kind VALUE…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--limit` | Pieces shown at once, at most 10. Default is 3 | `3` |
| `--after` | Go on after this piece | none |
| `--kind` | Only this kind, repeatable. Allowed: `disputed`, `correct`, `approve`, `apply`, `record`, `verify`, `recheck`, `undecided`, `comparison`, `uncertain`, `unclassified` | none |

## kazproof inbox

Show everything that waits for somebody, by the people who own it

```sh
kazproof inbox CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--owner NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `--owner` | Only what waits for this owner of sources, this side or this person | none |

## kazproof dashboard

Write one page about the state, the work that waits and the history

```sh
kazproof dashboard CONFIG [--as NAME…] [--state-dir PATH] [--json] [--output DIR] [--in VALUE…] [--open]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--output` | Folder for the files. Default is dashboard in the reports folder of the project |  |
| `--in` | Language of the page, repeatable. Default is en. Allowed: `en`, `ar` |  |
| `--open` | Show the page in your browser | off |

## kazproof explain

Show passages, evidence, alternatives and history of one statement

```sh
kazproof explain CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--as-of TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `ID` | Claim, occurrence, decision or finding | required |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |

## kazproof report

Write the result of the last evaluation, or of a baseline, for people and programs

```sh
kazproof report CONFIG [--as NAME…] [--state-dir PATH] [--json] [--font FILE…] [--for AUDIENCE] [--permissions FILE] [--format VALUE…] [--in VALUE…] [--output DIR] [--baseline ID] [--compared-with ID] [--severity VALUE…] [--owner VALUE…] [--status VALUE…] [--since VALUE…] [--question VALUE…] [--source ID…] [--language TAG…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `--font` | A TrueType font for PDF, used before those of this computer. May be repeated | none |
| `--for` | Write only what the permission file lets this audience see. Needs `--output` | none |
| `--permissions` | Says what each audience may see, used with `--for`. The file lies outside of the project | `False` |
| `--format` | Kind of file, repeatable. Default is html if a folder is named, otherwise only a summary is shown. Allowed: `html`, `markdown`, `pdf`, `xlsx`, `json`, `jsonl`, `csv`, `sarif` |  |
| `--in` | Language of the files that people read, repeatable. Default is en. Allowed: `en`, `ar` |  |
| `--output` | Folder for the files, default is the reports folder of the project |  |
| `--baseline` | Show the state that this baseline keeps instead of the newest one | none |
| `--compared-with` | Baseline to compare with, or none. Default is the newest one before the state that is shown |  |
| `--severity` | Only these findings, repeatable. Allowed: `Critical`, `High`, `Medium`, `Low` | none |
| `--owner` | Only findings for this side, repeatable. Allowed: `docs`, `product`, `publication`, `translation`, `policy`, `unassigned` | none |
| `--status` | Only findings with this status, repeatable. Allowed: `open`, `triaged`, `proposed`, `applied`, `awaiting_verification`, `closed`, `accepted`, `withdrawn`, `deferred`, `uncompared` | none |
| `--since` | Only findings that changed like this after the earlier state, repeatable. Allowed: `new`, `reopened`, `corrected`, `closed`, `withdrawn`, `accepted`, `passed` | none |
| `--question` | Only what concerns this question, repeatable. Allowed: `behavior`, `obligation`, `publication`, `measurement`, `translation` | none |
| `--source` | Only what stands in this source, repeatable | none |
| `--language` | Only what is written in this language, repeatable | none |

## kazproof baseline freeze

Bind snapshots, policy, statements and decisions to one manifest

```sh
kazproof baseline freeze CONFIG [--state-dir PATH] [--json] [--reason TEXT] [--as-of TIME] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--reason` | Why this state is kept, for the history | none |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof baseline verify

Check every member and decide every statement again from the frozen content

```sh
kazproof baseline verify CONFIG [ID] [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Baseline ID, or approved for the approval that counts now. Default is the newest state |  |

## kazproof baseline compare

Show what is new since an approved state, and compare it with the limits of the project

```sh
kazproof baseline compare CONFIG [ID] [--state-dir PATH] [--json] [--with BASELINE] [--limit NUMBER] [--gate-only]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Baseline ID, default is the last evaluation |  |
| `--with` | The earlier state. Default is approved, which is the approval that counts now | `approved` |
| `--limit` | Show at most this many entries of each list, 1 to 100 | none |
| `--gate-only` | Exit with 1 only if a limit in the [gate] table is exceeded. Without limits this only gives advice | off |

## kazproof baseline list

List baselines and approvals

```sh
kazproof baseline list CONFIG [--as NAME…] [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |

## kazproof baseline promote

Approve a verified baseline with nothing open, with its exceptions, or for a limited time

```sh
kazproof baseline promote CONFIG [ID] --approver APPROVER [--state-dir PATH] [--json] [--label VALUE] [--until TIME] [--reason TEXT]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Baseline ID, default is the newest state |  |
| `--approver` | A person who neither froze the baseline nor worked on its corrections or exceptions | required |
| `--label` | Clean needs that nothing is open, exceptions that nothing except accepted findings is, provisional names what is. Default is clean. Allowed: `clean`, `exceptions`, `provisional` | `clean` |
| `--until` | End of the approval, not for clean. Default for exceptions is the end of the first one |  |
| `--reason` | Needed for provisional | none |

## kazproof baseline rollback

Take the newest approval back, so that the one before counts again

```sh
kazproof baseline rollback CONFIG [ID] --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | The approval to return to, default is the one before |  |
| `--reason` | Why, for the history | required |
| `--actor` | The person who decides | required |

## kazproof uses

Show what depends on a file, statement or piece of evidence

```sh
kazproof uses CONFIG ITEM [--as NAME…] [--state-dir PATH] [--json] [--limit N] [--related]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |
| `CONFIG` | Project configuration file | required |
| `ITEM` | SOURCE/PATH or a record ID | required |
| `--limit` | Only the first N, the nearest first, and how many there are besides | none |
| `--related` | Follow copies, translations, shared topics and causes too | off |

## kazproof change check

Compare a change, or what is staged, with its base by the rules of the base

```sh
kazproof change check PROJECT [--json] [--base REVISION] [--head REVISION | --staged] [--policy REVISION] [--repository FOLDER] [--state-dir PATH] [--output FOLDER] [--format VALUE…] [--in VALUE…] [--for AUDIENCE] [--permissions FILE] [--limit NUMBER] [--gate-only] [--as-of TIME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `PROJECT` | The project file by its path in the repository, such as docs/project.toml | required |
| `--base` | Branch, tag or commit that the change is made for. Its project file and claims count. Default with `--staged` is HEAD |  |
| `--head` | Newest commit of the change. Default is HEAD | `HEAD` |
| `--staged` | Check what is staged for the next commit | off |
| `--policy` | Take the project file and claims from this revision. Only name one that you trust. Default is the revision of `--base` |  |
| `--repository` | A folder of the repository. Default is the present one | `.` |
| `--output` | Write the result and a short note here | none |
| `--format` | Also write a whole report of this kind, repeatable. Allowed: `html`, `markdown`, `pdf`, `xlsx`, `json`, `jsonl`, `csv`, `sarif` | none |
| `--in` | Language of the note and the report, repeatable. Default is English. Allowed: `en`, `ar` |  |
| `--for` | Leave out what the permission file does not allow this audience to see | none |
| `--permissions` | Permission file, outside of the repository | none |
| `--limit` | Show at most this many entries of each list, 1 to 100. Files hold all of them | none |
| `--gate-only` | Exit with 1 only if a limit in the [gate] table is exceeded. Without limits this only gives advice | off |
| `--as-of` | Evaluation time in UTC, or now. Default is as_of from the configuration |  |

## kazproof change comment

Say whether the note about a change belongs in a new comment, an earlier one or nowhere. Nothing is sent

```sh
kazproof change comment FOLDER --comments FILE --author NAME --head COMMIT [--json] [--in VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Folder that change check wrote | required |
| `--comments` | The comments that are there now, as JSON from the service | required |
| `--author` | The account that writes the notes. Notes of others are ignored | required |
| `--head` | The newest commit of the change now, as the service names it | required |
| `--in` | Language of the note. Default is English if there is one. Allowed: `en`, `ar` |  |

## kazproof import

Stage, reconcile and activate an earlier audit or a portable export

```sh
kazproof import CONFIG ARCHIVE [--state-dir PATH] [--json] [--permissions FILE] [--map NAME=SOURCE…] [--name NAME] [--dry-run] [--keep-local] [--actor NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | The permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project | none |
| `ARCHIVE` | Directory or ZIP file, opened read-only | required |
| `--map` | Which source holds the documents, the evidence or a citation prefix of the earlier audit, repeatable. Use Help/=guide for all paths that begin with Help/, if the source holds them without it, and Help/=guide/old/ if they lie in a folder of the source | none |
| `--name` | Namespace for a flat ledger that does not name itself | `ledger` |
| `--dry-run` | Check and reconcile without writing | off |
| `--keep-local` | Skip records that were reviewed here since the last import | off |
| `--actor` | Who runs this, for the history | `operator` |

## kazproof export

Write all history and content to one portable ZIP file

```sh
kazproof export CONFIG TARGET [--state-dir PATH] [--json] [--permissions FILE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `TARGET` | New ZIP file | required |
| `--permissions` | Says where folders outside of the project lie, so that nothing is written among their documents. The file lies outside of the project | none |

## kazproof settings show

Show what the project file says, what it cannot allow itself and which earlier versions are kept

```sh
kazproof settings show CONFIG [--json] [--permissions FILE] [--earlier NAME]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Also show what this file allows. The file lies outside of the project | none |
| `--earlier` | Show this earlier version. The file stays as it is | none |

## kazproof settings change

Change the project file and keep the version before. Notes, order and line breaks stay

```sh
kazproof settings change CONFIG [--json] [--with FILE] [--edit JSON] [--was DIGEST] [--dry-run]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--with` | A complete new project file, which is checked and copied | none |
| `--edit` | Single changes as a list, such as [{"at": "terms[0]", "remove": true}]. The others have "to" with a new value or "add" with a new row | none |
| `--was` | Only if the file still has this digest, which settings show tells with `--json` | none |
| `--dry-run` | Check the change and say what it means, without writing | off |

## kazproof settings pairs

Show which pages are compared with their version in another language, and which ones belong together by the names of their files

```sh
kazproof settings pairs CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--take] [--none] [--edit JSON] [--was DIGEST] [--dry-run]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Says where the folders outside of the project lie. The file lies outside of the project | none |
| `--take` | Compare the pages with each other that belong together by their names. This changes the project file | off |
| `--none` | Say that no page is the version of another one. This changes the project file too | off |
| `--edit` | Show what a change would cover, without writing. The form is the one of settings change | none |
| `--was` | Only if the project file still has this digest | none |
| `--dry-run` | With `--take` or `--none`, check everything without writing | off |

## kazproof settings languages

Show documents that KazProof took for another language than theirs, and with which main language most pages find their counterpart

```sh
kazproof settings languages CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--read SOURCE/PATH=TAG…] [--main TAG] [--order TAG…] [--was DIGEST] [--dry-run]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--permissions` | Says where the folders outside of the project lie. The file lies outside of the project | none |
| `--read` | Read this document in this language from now on, repeatable. This changes the project file | none |
| `--main` | Make this the main language, in which every document without a sign is read. The former one keeps the documents whose names tell it. This changes the project file too | none |
| `--order` | With `--main`: all languages of the project, if some are new or leave, repeatable | none |
| `--was` | Only if the project file still has this digest | none |
| `--dry-run` | With `--read` or `--main`: only say what would change | off |

## kazproof agent serve

Answer an agent over standard input and output (Model Context Protocol) until it disconnects

```sh
kazproof agent serve CONFIG [--state-dir PATH] [--json] [--as NAME…]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `--as` | Show only what this person or group may read, repeatable. Everything is evaluated without the rest | none |

## kazproof agent skill

Teach your agents to use KazProof, so that one sentence to them is enough

```sh
kazproof agent skill [--json] [--output FOLDER | --state | --remove]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `--output` | Put the folder kazproof here. Without it, it goes to .claude/skills and .agents/skills in your home folder, where Claude and most other agents look for skills | none |
| `--state` | Only tell whether your agents have it | off |
| `--remove` | Take out of your home folder what this command wrote there. A file that somebody changed stays | off |

## kazproof agent projects

List the projects that you opened in the window, for an agent that was told only a name

```sh
kazproof agent projects [--json]
```

## kazproof agent prompt install

Print the prompt with which an agent installs KazProof from the files of a release

```sh
kazproof agent prompt install [FOLDER] [--json] [--in VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `FOLDER` | Folder with the files of a release on this computer. Without it the prompt has marked places to fill in | none |
| `--in` | Language of the prompt. The agent answers in the language of the person. Allowed: `en`, `ar` | `en` |

## kazproof agent prompt work

Print the prompt with which an agent checks documents and explains the result

```sh
kazproof agent prompt work [PROJECT] [--json] [--task VALUE] [--documents PATH…] [--decided-by PATH…] [--language TAG…] [--place FOLDER] [--earlier PATH] [--permissions FILE] [--in VALUE]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `PROJECT` | Project file. Leave it out and name folders with `--documents` for a new check | none |
| `--task` | First: a first check. explain: what the last check found and what waits for a person. earlier: take over an earlier audit, first as a trial run. Allowed: `first`, `explain`, `earlier`, `judge` | `first` |
| `--documents` | A folder with documents to check, repeatable. Write ar=PATH if everything in it is in this language and its name does not say so | none |
| `--decided-by` | A folder with documents that decide what is right, repeatable | none |
| `--language` | Language of the documents such as en or ar, the main one first, repeatable | none |
| `--place` | The new folder that the agent makes for the check of `--documents` | none |
| `--earlier` | Folder or ZIP file of the earlier audit, for `--task` earlier | none |
| `--permissions` | The permission file that the commands of the prompt name. Default is the one that the window uses for this project. The file lies outside of the project |  |
| `--in` | Language of the prompt. The agent answers in the language of the person. Allowed: `en`, `ar` | `en` |

## kazproof access

Show who may read which sources, and the copies that were made for others

```sh
kazproof access CONFIG [NAME…] [--state-dir PATH] [--json] [--clear]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `NAME` | Show what these people or groups may read together | none |
| `--clear` | Remove all copies. They are made again when somebody uses `--as` | off |

## kazproof runs

List work that took a while, such as checks and imports, with its beginning and end. For single changes use kazproof history

```sh
kazproof runs CONFIG [ID] [--state-dir PATH] [--json] [--limit N] [--before ID]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `ID` | Show this run and all changes that were stored between its beginning and its end, also by others | none |
| `--limit` | Only the newest N, 1 to 200 | none |
| `--before` | Only what began before this run | none |

## kazproof history

List every stored change with its person, time and reason, the newest first. For whole checks and imports use kazproof runs

```sh
kazproof history CONFIG [NUMBER] [--state-dir PATH] [--json] [--limit N] [--before NUMBER]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `CONFIG` | Project configuration file | required |
| `NUMBER` | Show this single change and the records that it wrote | none |
| `--limit` | At most N changes, 1 to 200. Default is 20 | `20` |
| `--before` | Only changes before this one | none |

## kazproof setup show

Show how KazProof was installed here, where it lies and what starts it

```sh
kazproof setup show [--json]
```

## kazproof setup add

Put KazProof into the Start menu or on the desktop of Windows, or make the command kazproof work everywhere

```sh
kazproof setup add VALUE [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `VALUE` | What to change, for this account only. Allowed: `start-menu`, `desktop`, `command` | required |

## kazproof setup remove

Take one of these away again. KazProof itself stays

```sh
kazproof setup remove VALUE [--json]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `VALUE` | What to change, for this account only. Allowed: `start-menu`, `desktop`, `command` | required |

## kazproof app

Open the window of KazProof in the browser, only for this computer

```sh
kazproof app [PROJECT] [--port N] [--window | --no-browser] [--idle MINUTES]
```

| Argument or option | Meaning | Default |
| --- | --- | --- |
| `PROJECT` | Project file to open first. Default is the list of projects |  |
| `--port` | Port on this computer. Default is a free one | `0` |
| `--window` | Open it as a window of its own, with an installed Chrome or Edge. Without one of them it opens in the usual browser | off |
| `--no-browser` | Only print the address. It opens the window once. For another time, run this command again in a second terminal: it then prints a new address, which waits two minutes | off |
| `--idle` | End by itself if the page was closed for so long and no work is left. Without it the window stays until Ctrl+C | none |
