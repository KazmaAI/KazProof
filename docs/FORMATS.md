# Data formats

[هذا الدليل بالعربية](FORMATS.ar.md)

Reference for the persisted and exchanged data. This page states what the code enforces. Every format has an integer major version. A reader refuses versions it does not know. A changed meaning needs a new major version, a migration and a test.

## Records, wire schema 1

Defined in `kazproof/domain/records.py`. A record is one JSON object in canonical form with `schema`, `kind`, `id`, `rev`, `project` and the fields of its kind.

| Rule | Detail |
| --- | --- |
| Canonical text | UTF-8, sorted keys, no spaces, explicit `null`, no duplicate keys, no unpaired surrogates |
| Numbers | Integers, or exact decimals written as `{"decimal":"19.90"}`. Binary floating point is refused |
| Time | UTC in whole seconds, `2027-07-01T00:00:00Z` |
| Digest | Lowercase hexadecimal SHA-256 of the exact bytes |
| ID | `kind:name` in ASCII. Occurrences use `occ:`, remediations use `fix:`. The ID never changes when the text, path or heading does |
| Open reference | `claim:x` names the identity and follows its newest revision |
| Pinned reference | `claim:x@2` names one immutable revision |
| Unknown field | Refused with its name. Fields of an imported row that have no counterpart stay in `extra` |
| Origin | `namespace` and `id` keep the identifier of the earlier system verbatim, with the digest and row of the raw record |

The kinds are `source`, `snapshot`, `artifact`, `region`, `coverage`, `claim`, `occurrence`, `selector`, `binding`, `evidence`, `receipt`, `decision`, `finding`, `cause`, `remediation`, `baseline`, `run`, `packet`, `comparison`, `usage`, `proposal` and `event`.

Some rules hold for every writer, including imports and tests.

- `supported` and `contradicted` need evidence. `conflict` needs two pieces. `partial` lists its parts. `out_of_scope` names a policy. An imported decision keeps its earlier verdict with `basis` set to `imported` and is never presented as verified here. The `basis` is `verified` for a rule, `reviewed` for a person and `judged` for an AI, whose decision also has the `role` `judge` and may have the verdict `no_claim`.
- A `binding` with a `place` counts only for this one place of the statement. A `comparison` with the `role` `judge` was answered by an AI. Both fields are left out if they have no value.
- A page that was sampled or partly inaccessible cannot be `checked`. A partial snapshot names its gaps.
- A remediation is `verified` only by somebody other than its editor, with checks, a new revision and nothing outstanding. Its two receipts name one stored document, `kazproof-verification` schema 1, with every place, its state now, what the check said about the former state, and everything else that was found around it.
- A `clean` baseline has no open findings, unknowns or exceptions and names its approver. The labels `exceptions` and `provisional` need an approver and an end.
- A claim revision that changes the predicate, modality, polarity, quantifier, conditions, exceptions or scope is material and needs new decisions.

## Scope

`dims` maps a dimension to its values. The dimensions are product, plan, version, edition, region, jurisdiction, language, audience, tenant and platform. `*` means any. A version can be `2`, `2.x` or a range such as `>=2 <3`. A missing dimension is unknown and never counts as a match. `effective_from` is included and `effective_to` is excluded.

## Workspace state, format 7

The state directory holds `kazproof.sqlite3`, `blobs/`, `backups/` and a `.gitignore` that excludes everything. Its format number is separate from the wire schema.

| Part | Contract |
| --- | --- |
| Events | One event per committed change with actor, reason, time and a digest over the written revisions. Each event includes the digest of the previous one |
| Revisions | Append only. Triggers refuse updates and deletions. The digest is checked on every read |
| Content | Files named by their SHA-256, written beside their final place and renamed. Checked on every read |
| Derived tables | The newest revision, the reference index and a lookup of searched fields such as paths, subjects and expiry dates. `kazproof workspace rebuild` writes them again from the history |
| Runs | Operation, input digest, cursor, attempt and a ten-minute lease. The cursor commits together with its output. A worker that lost its lease cannot advance. As long as a run is under way, its process holds a lock on a file in `running`. A second command for the same work waits up to five seconds and then ends with code 2. If a process was killed, the system gives the lock back, and the next command of the same person goes on with the run at once |

One writer works at a time. Readers keep the last committed view. If the output of a command cannot be written completely, because a disk is full or the program that reads it has ended, the exit code is 2 and what the command did is kept. An interrupted change, migration, backup or restore leaves the previous state. `kazproof workspace check` reports every inconsistency, `workspace backup` writes a verified copy, `workspace restore` accepts only a complete one and `workspace upgrade` saves the old database before it migrates.

Format 5 added lookups for interface selectors and for the files behind a piece of evidence, format 6 one for the pages of a site. Format 7 added what is known about [connected systems](#connected-systems): how far each scope was read, the newest version of every document, who may read it and which ones are withheld. `workspace upgrade` rebuilds the lookups and changes no revision.

`views/` holds the copies for [results for others](#results-for-others). They can be removed at any time and are not a part of a backup.

`workspace restore --aside`, `workspace swap` and `init --aside` never remove a state. They move it beside the new one as `<state>-before-restore-N`, with the first number that is free. If the move is interrupted by an error, the former state is where it was. If the computer stops between the two moves, the state stands only under its new name. Then every command says so and names `workspace swap`, which puts it back. Only `init --aside` begins anew then.

The event chain detects edits and gaps. It cannot detect that the newest events were cut off together with their index, unless you compare with an earlier backup, `kazproof workspace check --saved COPY`. The chain is not a signature, so somebody with write access could rebuild all of it.

## Project file, schema 1

[Check a project](PREVIEW.md#check-a-project-before-its-sources-are-read) explains the required fields and path rules. A source accepts these optional keys. `rules` is optional too.

| Key | Meaning | Default |
| --- | --- | --- |
| `elsewhere`, `max_age_days` | `elsewhere = true` instead of `root`: the folder lies outside of the project, see [below](#folders-outside-of-the-project) | |
| `include`, `exclude` | Path patterns. `*` stays in one directory, `**` crosses directories | everything, nothing |
| `revision` | Branch, tag or commit of a `git` source. Only committed content is read | `HEAD` |
| `max_file_bytes` | Larger files become a gap | 20 MiB |
| `address`, `start`, `max_pages`, `max_age_days` | Only for the kind `live`, see [below](#published-sites-and-permissions) | |
| `language`, `locales` | Language of the source, and patterns per language, such as `{ ar = ["**/ar/**"] }`. The whole path of one page counts before every pattern, whichever language stands first. `kazproof settings languages CONFIG` shows the pages that were read in the wrong language, and with `--read SOURCE/PATH=ar` a person says which one is right. If nothing names the language of a page and most of its letters belong to another script, the page has a gap `language`. The same holds if only letters in the name of the page do, as in `bazar_ar.md` with `**/*_ar.*`, and there is no `bazar.md` or `bazar_en.md` of which it would be the version. For Arabic it needs at least 20 letters, because Latin names stand in Arabic texts too. A page without a single letter of its language or of the Latin script has it always, however short it is | first project language |
| `scope`, `effective_from`, `effective_to` | Applicability inherited by everything in the source | unknown |
| `approval`, `owner`, `readers` | Approval state, responsible person or team, and the people and groups who may read it, see [results for others](#results-for-others). Names can have letters of every script and spaces | unstated, none, everybody |
| `scopes`, `accept_hidden`, `relist_days`, `max_age_days` | Only for the kind `feed`, see [below](#connected-systems) | |
| `scans` | Path patterns of pictures that are pages, such as `scans/**`. Every other picture only illustrates something. Their text is a gap until a program [may recognize it](#recognition-of-scanned-pages) | none |

The table `[judge]` has one key. `enabled = false` switches the [AI judge](JUDGE.md) off. Without the table it is on, also in a project that is older than the judge.

A `git` source may use the root `.`, because it reads committed objects and never the working copy.

### Changes with a command

`kazproof settings show CONFIG` says what the project file asks for and which earlier versions are kept. A damaged file is shown as well, with the line of the mistake. `kazproof settings change CONFIG` writes a new version, from a whole file (`--with FILE`) or from single changes (`--edit JSON`). The window uses the same two commands.

| Part of `--edit` | Meaning |
| --- | --- |
| `at` | The place, such as `terms[0].names.en`, `gate.new.High` or `sources`. Rows are counted from 0, as they stand in the file before the change |
| `to` | The new value of this place. A table or a list is replaced as a whole |
| `add` | A new row behind the last one of this list. A row of `terms` without an `id` gets one from its first word |
| `remove` | Always `true`. The key or the row goes away |

Notes, order and line breaks of everything else stay as they are. A value that holds a note itself is refused, because the note would be lost. A version that does not load as a project is never written, and neither is another project name once the history has begun. `--was DIGEST` refuses the change if the file is not the one that `settings show --json` described. `--dry-run` only checks.

The version before is kept as `<name of the project file>.earlier/<time>-<digest>.toml` beside the project file, and Git ignores that folder. `effects` says which parts the next check sees differently.

### Folders outside of the project

A `root` always lies below the project file. Documents and products often have their own place, so a source of the kind `files`, `html` or `git` can say `elsewhere = true` instead. A project can come from anybody, so it cannot say where that is. You do, in a [permission file](#published-sites-and-permissions) that lies outside of the project:

```toml
schema = 1
project = "sample-help"

[[folder]]
source = "docs"
path = "C:/work/help/docs"
```

| Key of `[[folder]]` | Meaning | Default |
| --- | --- | --- |
| `source` | The source that lies there | required |
| `path` | The whole path of the folder, on Windows with `/` or in single quotes | required |
| `until` | The last day in UTC, or an exact time | no end |

Nobody has to write either file by hand. `kazproof new` makes both for documents that stay where they are, and `kazproof permit` names the folders of a project that exists already, such as one that you got from somebody else or moved. It changes nothing else in the permission file, and an `until` of such a folder that is still ahead stays.

```sh
kazproof new my-check --documents C:/work/help/docs --decided-by C:/work/policy --permissions C:/work/allowed.toml
kazproof permit project.toml --folder docs=C:/work/help/docs --permissions C:/work/allowed.toml
```

Commands that read sources then need `--permissions FILE`. Without it the last capture counts until it is older than `max_age_days`, which is 7 unless you choose a number up to 3,650. The folder is only read. Its path stands in no record and no report. It cannot hold the state or the reports of the project or overlap with another source, except for a `git` source, which reads only committed content.

### Published sites and permissions

A source of the kind `live` has an `address` instead of a `root`. [Read a published site](LIVE.md) shows how to use it.

| Key | Meaning | Default |
| --- | --- | --- |
| `address` | The folder in which the site lies, such as `https://help.example/docs/`. It ends in a slash. Nothing outside of it is asked | required |
| `start` | Paths of the first pages below the address | the address itself |
| `max_pages` | Pages that one capture asks for, up to 50,000 | 1,000 |
| `max_age_days` | After this the last capture is a gap for every command that does not read the site again, up to 3,650 | 7 |

`base` of a [site](#sites) or a [translation](#translations) is the address of such a source, unless you name another.

The project file cannot allow anything. A permission file does, and `--permissions FILE` names it for one command. It must lie outside of the project folder and its Git repository, also if a link leads to it.

```toml
schema = 1
project = "sample-help"

[[network]]
source = "site"
origins = ["https://help.example"]
until = "2027-08-31"
```

| Key of `[[network]]` | Meaning | Default |
| --- | --- | --- |
| `source`, `origins` | One source and the places that it may ask, each as scheme and host, with a port if it is not the usual one | required |
| `until` | The last day in UTC, or an exact time such as `2027-08-31T12:00:00Z` | required |
| `private` | Whether the host may belong to this computer or its network | `false` |
| `ignore_robots` | Whether pages may be read that `robots.txt` closes to programs | `false` |

| Key of `[[sharing]]` | Meaning | Default |
| --- | --- | --- |
| `audience` | The name that `report --for` takes | required |
| `title` | What the report is called instead of the name of the project | required |
| `sources` | The sources whose statements the audience may see | required |
| `until` | The last day in UTC, or an exact time | required |
| `show` | The [details](REPORTS.md#7-a-report-for-others) that it may see: `conclusions`, `explanations`, `evidence`, `remarks`, `people`, `owners`, `scopes`, `revisions`, `ids`, `open`, `settled` | none |

Each `[[assistance]]` table lets one model see text. `kazproof assist`, `kazproof judge run` and `kazproof trial run` ask it.

```toml
[[assistance]]
name = "reader"
kind = "messages"
model = "the-name-of-the-model"
address = "https://models.example/v1/messages"
key = "READER_KEY"
sources = ["docs", "product"]
purposes = ["judge"]
until = "2027-08-31"
retention = "The provider keeps requests for 30 days and trains nothing with them."
calls = 200
input_tokens = 1000000
output_tokens = 200000
cost = "5.00"
currency = "USD"
price_input = "3"
price_output = "15"
```

`kazproof judge allow` writes such a table for [an AI program of this computer](JUDGE.md#an-ai-program-on-this-computer). It names no price, because the program works with your own plan.

```toml
[[assistance]]
name = "claude"
kind = "program"
program = "claude"
path = "/home/kim/.local/bin/claude"
model = "claude-opus-5-6"
effort = "medium"
sources = ["docs", "product"]
purposes = ["judge"]
retention = "The texts go to Anthropic. What is kept there follows from the terms and settings of that plan."
until = "2027-08-31"
calls = 200
input_tokens = 8000000
output_tokens = 6400000
seconds = 540
answer = 32000
```

| Key of `[[assistance]]` | Meaning | Default |
| --- | --- | --- |
| `name` | Its name in commands and receipts. The limits count everything that was ever asked under this name in the workspace | required |
| `kind` | `stub` runs here and always says that it cannot tell. `command` is a program of yours. `messages` and `chat` are the two usual web interfaces. `program` is a known AI program of this computer | required |
| `sources` | The sources whose text the model may see. A statement whose evidence lies elsewhere is not shown at all | required |
| `purposes` | `judge` (look at the evidence of a statement), `classify` (say what a sentence is) and `trial` | required |
| `until` | The last day in UTC, or an exact time | required |
| `calls`, `input_tokens`, `output_tokens` | The most that may be used | required |
| `model`, `retention` | The model, and what its provider does with the text as far as you know. The receipts repeat both | required, not for a stub |
| `cost`, `currency`, `price_input`, `price_output` | The most that it may cost, and the price of a million tokens. Amounts stand in quotes, so that they stay exact | required, not for a stub. `program` does not take them |
| `address` | The whole address that is asked, with `https`. Redirects are not followed | required for `messages` and `chat` |
| `private` | Whether the address may belong to this computer or its network. Only then `http` is possible | `false` |
| `key` | The name of the environment variable that holds the key. The key itself belongs into no file | none |
| `command` | The program with its options. It starts with a whole path and lies outside of the project | required for `command` |
| `program`, `path` | `claude` or `grok`, and the whole path of the program, outside of the project | required for `program` |
| `words` | Names that nobody outside may read. They are taken out like secrets | none |
| `seconds`, `answer` | The longest wait for one answer, up to 540, and its most tokens | 120, 4,096 |
| `effort`, `cap` | `effort` is passed on. `cap` says whether a chat service calls the longest answer `max_completion_tokens` or `max_tokens` | none, `max_completion_tokens` |
| `simulated` | Marks a model that is none, for example in a test. Its results never count as a measurement | `false` |

Each `[[execution]]` table lets `kazproof example run` execute examples of the project in [an isolated place](#examples-that-are-executed). Nothing else reads it.

```toml
[[execution]]
name = "local"
isolation = "docker"
program = "/usr/bin/docker"
image = "python:3.12-slim"
examples = ["count-rows"]
sources = ["docs", "product"]
until = "2027-08-31"
```

| Key of `[[execution]]` | Meaning | Default |
| --- | --- | --- |
| `name` | Its name in commands and records | required |
| `isolation` | `docker`, a container for Linux, or `bwrap`, a sandbox on Linux with the programs of the computer | required |
| `program` | The whole path of docker or bwrap. It lies outside of the project | required |
| `image` | An image that is already on the computer. None is loaded | required for `docker` |
| `examples`, `sources` | The examples that may be executed, and the sources that their files may come from | required |
| `until` | The last day in UTC, or an exact time | required |
| `reviewed` | Digests of examples that somebody looked at, as `kazproof example show` tells them. With this key a changed example is refused until its new digest stands here | every state of the example |
| `seconds` | The longest time of one run, up to 480. Making the place and reading its results get 20 seconds more, because a busy computer needs them | 60 |
| `memory`, `disk` | MiB of memory, and MiB in each of the two folders that can be written. These files lie in the memory | 512, 64 |
| `processes`, `output` | The most processes, and the most KiB that may come back | 64, 256 |

#### Recognition of scanned pages

`[[recognition]]` names a program that may recognize the text in pictures: files that match `scans` of their source, and pages of a document that hold only a picture. KazProof brings no such program, and it gives a picture only to one that this file names. The page **What KazProof needs** of the window looks whether Tesseract is installed and can install it, but that alone lets it read nothing.

```toml
[[recognition]]
name = "tesseract"
command = ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+ara", "--psm", "1", "hocr"]
sources = ["archive"]
until = "2027-08-31"
```

| Key of `[[recognition]]` | Meaning | Default |
| --- | --- | --- |
| `name` | Its name in the results. With another name or command every picture is read again | required |
| `command` | The whole path of a program and its arguments. It gets one picture as its input and answers with hOCR. It lies outside of the project, and it runs with your rights in an empty folder | required |
| `sources` | The sources whose pictures it may see. A source belongs to one program | required |
| `until` | The last day in UTC, or an exact time | required |
| `seconds` | The longest time for one picture, up to 540 | 60 |
| `pictures` | The most pictures in one run, up to 100,000. The next capture goes on with the rest. A file with more pictures than that is never read | 100 |

`snapshot` and every command that captures sources read a picture once. The text stays when the permission ends. The program gets a picture as the file stores it. `--psm 1` lets Tesseract turn pages that a scanner stored on their side. If the program fails, the picture stays a gap with the reason, and a text that was recognized earlier is kept.

#### Connected systems

A source of the kind `feed` gets its documents from a [connector](CONNECTORS.md): a program that `[[connection]]` allows, or a folder with pages that somebody exported.

| Key of the source | Meaning | Default |
| --- | --- | --- |
| `scopes` | The parts of the other system that are read. The connector knows what they mean | required |
| `root` | A folder in the project with exported pages. Then no program is started and no permission is needed | none |
| `accept_hidden` | Documents that the connector may not read are no gap. They stay withheld | `false` |
| `relist_days` | After this everything is listed again, although changes could be asked for, up to 3,650. This finds what a connector forgot. It does not apply to a folder | 30 |
| `max_age_days` | After this the last capture is a gap for every command that does not read the system again, up to 3,650 | 7 |

```toml
[[connection]]
name = "wiki-reader"
source = "wiki"
scopes = ["help"]
command = ["/usr/bin/python3", "/home/kim/wiki/connector.py"]
until = "2027-08-31"
keys = ["WIKI_TOKEN"]
```

| Key of `[[connection]]` | Meaning | Default |
| --- | --- | --- |
| `name` | Its name in results and in the history | required |
| `command` | The whole path of a program and its arguments. It lies outside of the project and runs with your rights | required |
| `source`, `scopes` | The source that it serves, and what it may read for it. A source belongs to one program | required |
| `until` | The last day in UTC, or an exact time | required |
| `keys` | Names of environment variables that the program gets, never a secret itself. It sees no other variable except those that a program needs to start | none |
| `seconds` | The longest time for one page, up to 540 | 60 |
| `requests`, `minutes` | The most requests and the longest time of one capture, up to 1,000,000 and 1,440. What was read until then is kept, and the next capture goes on | 1000, 30 |
| `rate` | The most requests in a minute, up to 6,000. 0 is no limit | 0 |

`snapshot --full` lists everything again. `connector status CONFIG [--source ID]` reads nothing. It returns for each source `by` (`program` or `folder`), `documents`, `withheld` (only whether, never how many) and `scopes` with `state` (`current`, `unread`, `incomplete`, `waiting` or `denied`), `known_until` and `listed_at`. `connector check CONFIG SOURCE` returns `rules` with `scope`, `rule`, `result` (`ok`, `failed` or `not tested`) and `detail`. It exits with 1 if a rule was broken and with 3 if a scope could not be read.

A request and its answer are one JSON object each, in UTF-8. An answer has at most 64 MiB.

| Field of a request | Content |
| --- | --- |
| `format`, `schema` | `kazproof.connector-request`, 1 |
| `scope`, `ask` | What is asked: `full`, `changes` or `content` |
| `cursor` | What `next` or `resume` of an earlier page said. A new `full` list has none |
| `ids` | Only for `content`: the documents that are wanted |
| `limit` | The most documents in the answer |

| Field of a page | Content |
| --- | --- |
| `format`, `schema` | `kazproof.connector-page`, 1 |
| `scope`, `ask`, `cursor` | As in the request, so that a late answer is never taken for another one |
| `position` | The number of the state of the system that the page speaks about. It never falls and is the same for all scopes |
| `items` | The documents, at most 1,000 |
| `next` or `resume` | The cursor of the following page, or on the last page the one with which later changes are asked for. At most 4,096 characters. `content` has neither |
| `stable`, `names_hidden` | Promises about a full list, see [the guide](CONNECTORS.md#write-a-connector) |
| `error` | Instead of documents: `busy`, `expired` (the cursor), `denied` (the whole scope) or `failed` |
| `retry_after`, `detail` | Seconds to wait if it is `busy`, and a sentence for the operator that is never stored |
| `at` | When the system was in this state, if that is not now. Pages in a folder need it, because nobody could tell their age otherwise |

| Field of a document | Content |
| --- | --- |
| `id`, `version` | The ID stays the same if the document is moved. The version rises with every change of its content |
| `state` | `present`, `deleted` or `hidden`. The last two have nothing else but a position |
| `path` | Its place and name in the source, with an ending such as `.md` that tells its type |
| `text` or `base64` | The content. If both are missing, it is asked for as soon as this version is not known yet |
| `media_type`, `language`, `address`, `readers` | Its type, language, the address for people and who may read it, if the system knows |
| `position` | When this happened, if it is earlier than the position of the page |

Pages in a folder are files ending in `.json`. Their names mean nothing. The newest answer to the same request counts. A damaged page makes the capture incomplete, and so do two different answers of the same time, until there is a newer one.

A withheld document takes everything with it that rests on it, in every command. A snapshot with withheld documents has the gap `withheld`. A baseline has `"withheld": true` if it was approved for more than can be shown now, and then only its label and its dates are told.

An unknown key is an error. The history of the workspace names the digest of the file that allowed a capture or a request, and not its content.

Optional tables name lists of public names and exceptions from them.

| Table | Keys |
| --- | --- |
| `[[registries]]` | `id`, `source`, `path` (a pattern), `names` (`keys`, `symbols`, `headings`, `files` or `operations`, default `keys`) and `key`, the table or list that holds the names. `operations` are the calls of an OpenAPI or Swagger description, such as `GET /records/{id}`. A page names one if it writes the method and the path, also with the address of a server or another name for a parameter. A list can hold strings, or rows with `name`, `id` or `key`. A row with `internal = true`, `hidden = true` or `public = false` is not public |
| `[[internal]]` | `id`, `names` and `reason`. `records dump` covers the command and everything below it, `records * --trace` the option in every command, `settings retention` everything below that entry |

```toml
[[registries]]
id = "settings"
source = "product"
path = "config/options.json"
key = "options"

[[internal]]
id = "support"
names = ["records dump", "records * --trace"]
reason = "Only for the support team"
```

### Sites

`[[sites]]` names the captured pages of a site and the written pages behind them. [Compare a site](SITES.md) shows how to use it.

| Key | Meaning | Default |
| --- | --- | --- |
| `id`, `source`, `rendered` | A name, the source with the written pages and the source with the built ones. Both have the role `publication`, or `translation` for the written ones | required |
| `pages` | Tables with `from` and `to`. `{lang}` is a language, `{page}` a path with any number of folders, every other name one part of a path. The first line that fits decides | required |
| `languages` | How the site writes a language in its addresses, such as `pt-BR = "br"` | the language itself |
| `base` | Path or address under which the site is published. Links and lists of pages are resolved with it | `/` |
| `content` | Element with the text of a page, such as `div.article` | `main`, `article` or `body` |
| `views` | Further captures of every page, such as `small = "small/{target}"`. `{target}` is the path of the page itself | none |
| `strings` | Files with the labels of the site, in any [catalog format](#program-texts) | none |
| `generated` | Other texts that the site adds. `*` stands for any text | none |
| `own` | Path patterns of pages that nobody wrote as a page | none |
| `variables` | Expressions and what the generator puts in their place, such as `"{{ version }}" = "2.4"` | none |
| `includes` | Instructions that insert another file, such as `{% include "{path}" %}` | none |
| `outside` | Beginnings of addresses whose style sheets hide no text | none |

`[[sites.omissions]]` has an `id`, a `reason` and at least one of `pages`, `headings` and `texts`. `views` limits it to some of the captured views, or to `page`, `screens`, `paper` and `setting` for the page itself, its narrow and wide screens, its print and the settings of the reader. It only covers text that is missing or hidden. A wrong value stays wrong. One that covers nothing is reported.

### Translations

`[[translations]]` names files that are versions of each other. [Compare translations](TRANSLATIONS.md) shows how to use it.

| Key | Meaning | Default |
| --- | --- | --- |
| `id`, `source` | A name, and the source with the originals. Its role is `publication`, `translation` or `behavior` | required |
| `versions` | The source with the versions | the same source |
| `original` | Language of the originals | first project language |
| `languages` | Languages that need a version | all others of the project |
| `pages`, `catalogs` | Tables with `from` and `to`, at least one of both keys. `{lang}` is a language, `{page}` a path with any number of folders, every other name one part of a path. Both sides use the same names. They may be the same path if `versions` is a source of its own, such as `{page}.md` in a folder for each language. The first line that fits decides, unless only a later one leads to a file that exists. A page that is read in another language of the project is no original. A catalog that holds the original texts itself, such as XLIFF or gettext, only needs `to` | required |
| `names` | How paths write a language, such as `pt-BR = "br"` or `ar = "Arabic"` | the language itself |
| `fallback` | Language that readers get if a page or the texts of the program are missing, such as `fr = "en"` | none, so a missing page is a gap |
| `labels` | Tables with `source` and `path`, the catalogs of the program that the pages describe. Names of folders from `from` can be used in the path, so that each edition is compared with its own release | none |
| `variables` | Expressions and what the generator puts in their place | none |
| `base`, `content` | The same as for [sites](#sites), for versions that are captured web pages | `/`, the main element |
| `review` | `true` if no version counts as proven before a person has confirmed it | `false` |

`translations = []` says that no page is the version of another one. Without the key nobody has said anything, and `audit` and `status` tell which languages are not compared.

`kazproof settings pairs CONFIG --json` returns `now` (what the file covers), `found` (what the names tell besides, or null), `orders` (how many pages have a counterpart by their names with each language as the main one) and `first` (the language with which more of them have one than now, or an empty text). `now` and `found` have `languages`, one row for each further language with `originals`, `pages`, `paired`, `without`, `alone`, and examples in `lacking` and `extra`, and `rows`, one for each entry and language with `examples`. `found` also has the entries in `translations`, and in `edits` the changes as `settings change --edit` takes them. With `--edit` a change is only measured: `tried` has the same fields, and its `edits` also hold the patterns that let a source read the versions in their language. `kazproof new --json` has the same under `pairs`, and in `old` the folders whose names say that their documents are old or unfinished, with `source`, `folder` and the number of `documents`, which is 0 if there was no time to look into it. `kazproof settings languages CONFIG --json` has `languages`, `orders` and `first`, and in `misread` each document that was read in the wrong language, with `read` and with `next`, the language of the next check. With `--read` or `--main` it has the `edits` too.

A difference in `kazproof translations --json` has `settles` if a document that decides was compared with one of the two passages and speaks of what differs: a sentence that names the page to correct. `kazproof review show --json` has the same for a finding between two languages in `deciding`: `original` and `version` are `fits`, `differs` or empty, `right` is `original`, `version`, `neither` or empty, and `governing` names the places that decide. `right` is only filled if both pages state what differs: each its own value, or each the opposite of the other. If one page only seems to lack a value, or if a word tells the difference, `right` is empty and the sentence says to look at both pages. A governing row with several values of the same kind decides nothing.

A point of `translations` with `open` is a question. `opposed` is true if both texts say something about it, each the opposite. `part` tells several differences of the same two sentences apart, so each one is its own finding. A point of the kind `added` has no `text`, because nothing stands in the original, and `shown` has the words of the version. These questions have a fixed form:

| Kind | Question |
| --- | --- |
| `value` | A number in words that nothing stands for, a date that can be read in two ways, and times in two time zones, which are never converted |
| `missing` | Sentences of both sides at the same place that could not be matched, as one point with both texts, and a sentence that its neighbour can say as well |
| `meaning`, `scope` | A word that only one side has, while the other side has words that nobody could explain. They are worded `may differ` |
| `unread` | Passages with at least five words on each side that share none or hardly any. Their numbers, denials and conditions were compared, and their words were not |

`says` of a version without a difference tells how many passages have the same figures, denials and conditions. Whether every word was translated well is nothing that a rule can say. A version is not compared if one of the two files has no text.

`kazproof review decide CONFIG FINDING` answers for the differences of this finding only. `extra.points` of the decision about the two pages keeps each answer by the first 16 characters of the key of its difference, with `verdict`, `actor`, `reason` and `at`. A difference that was answered with `supported` no longer counts. The pages differ until none is left, and the answer holds as long as the difference is the same. An answer that names the decision or the two pages counts for all differences at once, and `settles` in the result says how many.

`[[translations.exceptions]]` has an `id`, a `reason` and at least one of `headings`, `texts` and `kinds`. `pages` and `languages` limit it further. The kinds are the last part of the type of a finding, such as `section` in `translation/section`. An exception that covers nothing is reported.

A name in `[[terms]]` belongs to the comparison too. Its `names` are the agreed words in each language and `avoid` lists the others. A term with a `scope` has to appear in both versions. `gender` says how an Arabic text has to treat a name, for example `ar = "feminine"`.

```toml
[[terms]]
id = "workspace"
names = { en = ["workspace"], ar = ["مساحة العمل"] }
avoid = { ar = ["بيئة العمل"] }
gender = { ar = "feminine" }
```

#### Program texts

| Format | Files |
| --- | --- |
| Nested or flat tables | `.json`, `.yaml`, `.yml`, `.toml`, also with plural forms such as `files_one` and `files: {one: …}` |
| Application resources | `.arb`, and the `messages.json` of browser extensions |
| gettext | `.po`, `.pot` |
| XLIFF 1.2 and 2 | `.xlf`, `.xliff` |
| Android, .NET, Java | `strings.xml`, `.resx`, `.properties` |
| Apple | `.strings` |

Placeholders such as `{name}`, `{{count}}`, `%1$s` and `%(user)s`, markup, and the plural and select forms of ICU messages are compared as such. Which plural forms a language needs comes from a table in KazProof. A file that cannot be read completely is reported and never counts as translated.

#### Vocabulary of a language

English and Arabic are built in. Python code can call `kazproof.extract.languages.register` with a `Language` to add one. `meanings` maps folded words to English ones, and the other fields hold units, numbers, denials, duties, conditions, times of day and names of days and months. Without a vocabulary a version is compared as far as figures, code, links and structure go, and the answer is `insufficient`.

### Generated tables

`[[references]]` describes a table that is written from the product. [Tables that write themselves](REMEDIATION.md#tables-that-write-themselves) shows how to use it.

| Key | Meaning |
| --- | --- |
| `id`, `source` | Name used in the marker, and the source that states the content |
| `command` | A command such as `records export`. Its Python code is read and never run |
| `path`, `key` | Instead of `command`: a JSON, YAML or TOML file, and a table or list in it |
| `show` | `options` (default) or `commands` for a command, `values` (default) or `rows` for a file |
| `columns` | For options `name`, `takes`, `default`, `allowed` and `meaning`, by default `name`, `default` and `meaning`. For commands `name` and `meaning`, for values `name` and `value`. For rows `name` and any key that a row has |
| `words` | Words of a language that is not built in, such as `words.fr = { option = "Option", default = "Valeur par défaut" }`. A missing word is reported with its name |

The marker of a filled table is `<!-- kazproof:reference ID from SOURCE/PATH sha256:CHECK -->`, where `CHECK` is the beginning of a digest over the cells. Spaces that align the columns do not count. A marker stands alone on its line, and one inside a code sample means nothing.

`kazproof reference CONFIG [ID…]` returns `references` with `source`, `revision`, `snapshot`, `stated_in`, `files` with their digests, `rows`, `left_out` and `places`, then `tables` with `place`, `line`, `reference`, `state`, `reason` and `columns`, the pages that were `unread`, and `patches` by source. Exit codes: 0 if every table is current, 1 if one is not or a reference has no place, 3 if a table could not be made or a page not be read. The state is not changed.

## Snapshot manifest, schema 1

One capture of one source. `entries` lists every selected file with status, content digest, size, media type and language. `ignored` lists skipped paths with the responsible rule. `gaps` lists what was selected but not read: links, submodules, large file pointers, oversized, unreadable and unstable files, and unsafe paths. A capture with gaps is `partial`, and the command exits with 3 until you fix the cause or exclude the path on purpose. Links are never followed. A missing source is reported and never treated as deleted. A `coverage` record with the method `capture` keeps this until the source can be read again, with the `reason` `source_unavailable` or `missing_revision`. Until then no report, comparison or baseline is complete. The same content always produces the same snapshot.

The capture of a published site has more. `policy` holds its limits and, if it was completed later, `since`, the time of its oldest page. `address` of an entry says where the site shows the page if its path does not. `absent` lists the paths that were asked for and do not exist, `redirects` those that lead elsewhere. A path in neither was not asked for, and nothing is known about it. A missing path only counts as removed if it is in one of them. A site that is read again without a change keeps its snapshot, and `retrieved_at` of the new revision tells the time.

Results that rest on an earlier capture of a site have `not_read` with its source and time.

## Where a project stands

`kazproof status CONFIG --json` puts together what the other commands know. It writes nothing.

| Field | Meaning |
| --- | --- |
| `check`, `before` | The last check that reached its end, and the one before it. `null` if there is none |
| `interrupted` | Work that did not reach its end. `under_way` says that another program still does it |
| `complete` | `true` only if no question is open in what was checked. It never says that the documents are right |
| `reach` | How far the check came, decided in one place for every command, page and report: `complete`, `waiting` if every question has an answer but there are documents that nobody has read yet, `partial` if something is open, or empty before the first check |
| `waiting` | What waits for a person, counted by kind of work, severity and relation. `decide` counts what nobody has decided yet, `correct` the findings that somebody confirmed and that wait for their correction, `corrected` those that the last check found no more and that nobody has verified |
| `since` | Files and points that came, changed or went between the two checks |
| `begin` | With what to begin: `stage` as in [`next`](#pieces-of-work), `count` pieces that nobody decided yet, the `document` that decides about more of them than any other, and about how many `places`. `null` if nothing waits. As long as something waits for the judge, `next` names that instead |
| `files`, `unread`, `listed` | Files by state, how many nobody has read or only in part, with pictures, empty and missing files, and the first of them with the reason. Those of a source that decides have `decides` and stand first, and none of them is left out |
| `standing` | The totals of the last check. `stated` counts the statements without evidence that give a value, deny something or name a duty. They stand first in `statements --lacking evidence`, each with `stated`, because a mistake in them costs somebody something |
| `never_read` | Sources from which no statement was taken |
| `earlier` | How many findings came from an earlier audit, whatever their state is now |
| `judge` | `on`, how many questions wait for the AI judge in `waiting`, by kind and in `total`, and how many answers in `judged` are its own. In `standing`, `unjudged` counts the answers that only a rule gave, and `doubted` the outstanding findings among them, both 0 without the judge |
| `languages` | Whether pages in several languages are compared with each other: `declared`, `apart` for `translations = []`, and in `pairs` one row for each further language with `originals`, `pages`, `paired`, `without` and `alone`. `null` if the pages are in one language |
| `outdated` | What was decided or changed since the last check |
| `now` | With `--now`: files that differ from the last capture, and sources that were not asked |
| `next` | The next step: `add`, `check`, `continue`, `wait`, `judge`, `review`, `correct`, `documents` or `report` |

`kazproof documents CONFIG --json` has one row for each file with its `state`: `refused`, `partly`, `unknown` (no reader for this ending), `missing` (a page links to it and it is not in the source), `picture` (nobody read what is in it), `empty` (nothing stands in it), `waiting` (not read by a check yet), `read`, `other` (no document) or `left-out` (by a rule of the project). `why` names every part that is missing. For a picture it names the pages that show it (`shown`), and for a missing file those that link to it (`linked`). Only relative links inside of the source count. `decides` is true if a rule names its source as what decides. Then a file that was not read may hold a rule that no page was compared with. The field `change` is `new`, `changed`, `moved` or `gone` if the file differs from the last capture, and `unsure` if it cannot be read now. It is `null` if nobody looked at the files of today. `open` counts what waits for a person there.

`kazproof runs CONFIG --json` lists work that took a while in `runs`. `kazproof runs CONFIG ID --json` returns one `run`, and in `changes` what was stored between its beginning and its end, also by others. `more` counts the changes that are not listed.

| Field of a run | Meaning |
| --- | --- |
| `operation`, `status`, `attempt`, `cursor` | What was done, how it ended, how often it was begun, and how far it came |
| `started_at`, `finished_at` | Its time in whole seconds. `changes` goes by the numbers in the history. Only a run of an earlier version is told by its time |
| `stats` | The results of the work, with other keys for each `operation`. Keys can be added, so ignore those that you do not know |
| `stats.event` | Only in a completed `audit`: the number of the newest change when it ended. A later check tells with it what is new since. It fits `kazproof history CONFIG NUMBER` |
| `stats.compared` | Only in a completed `audit` or `watch` with a site or translations: the digest of a JSON object in the content store. For each selector of the form `counterpart` it holds the evidence that has the answer, and a mark of everything that this answer rests on. The next check takes over an answer only if the mark is the same. Nothing is lost without this object, the pages are only compared once more |
| `diagnostics` | What stayed incomplete |

## Files without lines

PDF files, Office files, answers of recognition programs (`.hocr`) and scans have no lines. They are read once, when they are captured, and their text is stored with the place of every part. [The guide](FILES.md) lists the formats and shows examples. `kazproof read CONFIG SOURCE PATH` prints what was read. It shows files with lines in the same way. It prints 200 parts. `--limit` changes that number, and `--skip` leaves out the parts before them. `--json` always holds all parts. There, `lines` holds the first and the last line of a part, and `symbol` its name in a Python file.

| Field of `read --json` | Meaning |
| --- | --- |
| `reader`, `version` | What read the file. A file is read again if this changes, and results that rest on the older text keep it |
| `recognizer`, `pictures` | The program that recognized characters, and the number of pictures that hold text or can hold it |
| `parts` | In reading order with `at`, `form` (`heading`, `paragraph`, `item`, `cell` and others), `text`, the headings above it in `under`, and `confidence` in percent if a program recognized it |
| `left_out` | What was left out on purpose, with its number, such as hidden rows or lines that repeat on every page |
| `problems` | What could not be read, with its place. The capture or the page is incomplete because of it |

Places have the same form in every result, in the field `at` of JSON output and in `spot.pointer` and `spot.page` of a report:

| Place | Meaning |
| --- | --- |
| `:12` or `:12-14` | Lines, in a file that has them |
| `page 2 box 60 144 191 154` | Left, upper, right and lower edge on the second page. In a PDF these are points (1/72 inch) as the page is shown, in a scan they are pixels of the picture |
| `word/document.xml /body/p[3]` | The third paragraph of a Word file, by the part of the file and the way through its elements |
| `Prices!B4` | A cell of a workbook |
| `page 2 ppt/slides/slide2.xml …` | An element of the second slide |

`line` is null for such a place. A statement is found again by its words, so a box that moved changes nothing. Recognized text below 90 percent is not decided by rules. A picture without a permission for recognition is a gap with the reason `unrecognized`, and a missing or failing program has the reason `recognition`.

A description of a web interface (OpenAPI 3, Swagger 2) has lines, whether it is JSON or YAML. Its titles, summaries and descriptions are read as Markdown, and its operations are an [inventory](#project-file-schema-1). References to other files are counted and not followed.

## Audit archive, schema 1

A directory or ZIP file with `archive.json` and JSON Lines or CSV members. The folder `examples/backlog/audit` is a complete small example. The archive is opened read-only and never extracted. Unsafe names, links, encryption, oversized or extremely compressed members are refused.

| Field of `archive.json` | Meaning |
| --- | --- |
| `format`, `schema`, `archive` | `kazproof.audit-archive`, `1`, and a short name that becomes the namespace of every original ID |
| `passes` | Ordered audit runs with `id`, `scope` (`full` or `sample`), `members`, and optional `performed_at`, `predecessor`, `limits`, `revisions`, `question` and `declared` totals |
| `files` | Byte count and SHA-256 of every member. An unlisted, unused or altered member stops the import |
| `namespaces` | Binds `documents`, `evidence` or a citation prefix to a source of the project. `--map` overrides it, and with `--map FOLDER/=SOURCE` or `SOURCE/FOLDER/` it can say for the beginning of a path where it lies. Anything else gets a placeholder source |
| `verdicts`, `owners`, `fields` | Maps for the vocabulary and column names of the earlier tool |

Findings, withdrawals, coverage and groups refer to the IDs of the claims and findings. `inherited_from` in a claim names an earlier pass. Fields without a counterpart are kept in `extra`, and the raw row stays reachable through its content digest and row number.

### The simple form of an earlier audit

A table such as CSV or Excel, or a written report, is not imported as it is, because nobody can tell for sure what its columns mean. A person or an agent writes it into a new folder once, and the original stays as it is. Two files are enough: `claims.jsonl` with the sentences that were judged, and `findings.jsonl` with what was wrong about them. Each line is one JSON object. The folder `examples/old-findings` is a complete small example for the pages of `examples/policy-change`: `kazproof import project.toml ../old-findings --map help/=help --map training/=training --map policy/=policy --dry-run` shows there what would come in.

| File and field | | What to write |
| --- | --- | --- |
| `claims.jsonl` `id` | needed | Any name that no other claim has, such as `C-1` |
| `doc` | needed | Path of the page as the audit names it, with `/` between folders. `--map` says later which source holds it |
| `lang` | needed | Language of the page, such as `en` or `ar` |
| `claim` | needed | The sentence of the page word for word, and not a description of it. KazProof finds it again by these words. For a row of a table write its cells in their order with a bar between them: `Team \| 24 \| 8`. If the audit did not quote the page, write what it says it had read. The list then tells that these words are not on the page |
| `verdict` | needed | `TRUE`, `FALSE`, `PARTIAL`, `UNVERIFIED`, `CONFLICT` or `OUT_OF_SCOPE` |
| `line` | if known | Line of the sentence, counted from 1. Leave it out if the audit names none, and for a PDF or Office file. Never make one up: without a line KazProof looks for the words alone |
| `also_at` | if known | List of further lines with the same sentence |
| `evidence` | if known | List of places that prove it, as `PATH:LINE`, `PATH:START-END` or `NAMESPACE:PATH:LINE` |
| `evidence_files` | if known | List of files that prove it, if the audit names no line. For a rule number such as “rule 5.1” write the file of the rules here and the number into `actual` of the finding |
| `findings.jsonl` `id` | needed | The number that the audit gave it, such as `AF-07`. People find it again by this number |
| `claim_id` | needed | `id` of its claim |
| `severity` | needed | `Critical`, `High`, `Medium` or `Low` |
| `topic` | if known | A short title |
| `actual` | if known | What the audit found, in its own words |
| `suggested_fix` | if known | What it wanted to write instead |
| `fix_in` | if known | Who has to act: `docs`, `product`, `publication`, `translation` or `policy` |
| `withdrawn.jsonl` `id`, `reason` | if any | A finding that the audit took back itself, with its reason. It stays in `findings.jsonl` too |
| `coverage.csv` `doc`, `lang`, `status` | if known | Pages that were looked at: `CHECKED`, `PARTIAL`, `NOT_INSPECTED` or `INACCESSIBLE`. If this file is there, every page of a claim has a row |

This form does not say when the audit was made, and it gives no totals. A note tells that. For an audit with several passes, dates or totals write `archive.json` beside these files as described above. The claims, findings and groups in it have the same fields.

### What the import tells

The result of `kazproof import` has `fit`, which compares the archive with the last captures and is about this moment only. `captured` is false if no source was read yet. Otherwise `found` counts the old sentences that are `found` in the chosen sources, `changed` (the page is there without them), `absent` (their page is not), `unread` and `unmapped` (no source was chosen), and `evidence` does the same for the places of evidence. `warning` names the largest of these reasons if fewer than half of the sentences were found. If it is `changed` and there is no `proposal`, the sources are probably right and there is nothing to choose. `proposal` is null, or a mapping in `all` that finds more sentences or more places of evidence, with what would be `found` with it. A source is only proposed if it finds at least twice as many sentences as any other one for the same paths. `folders` lists the first folders in the paths of the archive. `moved` counts the statements that change their source, because the same archive was imported before with other ones. It can have further passes by then. They go on from what is here, whether the statements moved before or move with them.

What the import guarantees and what it does not:

- Repeated passes become revisions of the same record. A withdrawn finding keeps its history. A claim that a later pass skipped keeps its last result and is listed under `not_repeated`.
- Every declared total is compared with the rows. One broken row, unknown verdict or unresolved ID keeps the whole import out of the active view, with member and line of each problem.
- The import is staged in batches. An interrupted import continues from its cursor. A changed archive starts a linked new run. The same archive is recognized and changes nothing.
- A record that was reviewed here since the last import stops the next one. `--keep-local` keeps the local history of those records and lists them.
- A finding continues with the decision that somebody makes about its statement here. An imported verdict does not apply to a statement that was reworded later.
- Imported verdicts have `basis` set to `imported`. Nothing is verified until the evidence is resolved against a snapshot.
- A group becomes a `cause`. A finding keeps the first group that names it, and `notes` lists the others. A group that a later pass does not repeat keeps the findings that no other group took. If none is left, it is `merged` and keeps its list.

The flat ledger from the [preview](PREVIEW.md) is the simple form too. Its own command `kazproof verify` asks for more than the import does: all four files, and a line for each claim.

### What became of an old finding

`kazproof review earlier CONFIG` lists the findings of earlier audits, ordered by their own numbers. In `--json`, `counts` has how many old sentences are in each state, `audits` how many findings each audit has, and `unmapped` how many findings no source holds. Each of `findings` has its old `number`, the name of its `audit`, what the audit `found`, its `fix`, the present `status` and `became`. `places` tells the same for each place: `said` is the sentence that the audit had read, `judged` is true if a rule or a person here has answered since, and `also` names other documents with the same sentence.

| `became` | Meaning |
| --- | --- |
| `stands` | The page has this sentence now. Signs of emphasis, quotation marks, capital letters and a missing full stop make no difference. A row of a table is one sentence, whatever stands between its cells: `Team \| 24 \| 8` and `Team 24 8` are the same row. A cell with several paragraphs is one cell. If the old row has a bar for every column of the page, a cell that was empty has to be empty now as well |
| `changed` | The page is there and does not have the sentence. `today.text` is what it says now. If `today.near` is true, this is the sentence with most words in common, at least 60 percent, and it speaks of the same subject. If `today.corrected` is true as well, a later pass of the same audit had recorded this sentence as the right one. If `today.valued` is true, KazProof found no sentence that is like the old one, and only this one has the same value, such as “two weeks” for “14 days”. It can be the old one in other words. Otherwise it only stands at the old line, and nothing is like the old one either. It is empty if there is none of these, if the audit named no line, or if other old sentences of the page show that its lines have moved |
| `gone` | The page is not in the source |
| `unread` | Nobody can tell. `today.why` says why. If `today.text` is not empty, the page has the old words only in this longer sentence. A “not” or a condition in it can make it another statement. Otherwise the page could not be read, and `today.unmapped` is true if the import did not say which source holds the page |

A finding with several places has the state that needs somebody most, in the order `stands`, `unread`, `changed`, `gone`. All of this compares words with the last capture. `became` is no verdict: a sentence that is gone can be corrected, moved or put in another way.

`decides` in each place tells what the documents that decide say today about it, as `kazproof compare` found it, or null if none speaks of it. `says` is `same` if one of them says what stands at the place now, with every value, `against` if one says something else, and `words` if nothing there is like the old sentence and another sentence of the page has its value and differs from such a document. `old` is true if the old sentence itself still stands there. `pairs` holds up to three of them, each with the sentence of the `page`, the `governing` one and the ID of the `comparison`. `who` is `rules` if the project has an AI judge and nobody has judged such a pair yet, and otherwise null. An old finding that a document speaks against stays open until a person or the judge decides.

`answer` in each place is what the AI judge or a person says about the sentence of today, or null if nobody has judged it: its `verdict`, the `reason`, the `proof`, `who` (`ai` or `person`) and `by`. `old` is true if that is the old sentence itself. Otherwise it is the one in `today`, or the one that `decides` names with `words`. `answer` of the whole finding is `wrong`, `nobody`, `unsure` (the documents do not tell) or `right`, the first of these that fits one of its places. `answers` counts them, and `--answer wrong` lists only what is still wrong. An answer that waits to be given again does not count.

`today` also stands beside a recorded sentence wherever its page does not have it now, and is absent otherwise: in `sides` of `review show`, in the `statement` of `next`, in `members[].places` of `group show`, in `statements`, in `explain` and in `since.listed_points` of `status`. `review show` has `earlier` for each finding of an earlier audit, and `equal` at evidence that says word for word what the page says now. `review search` has `number`, `became`, `said` and `today` for each entry. There and in tables, `today` holds only a sentence that is like the old one.

## Portable export, schema 1

`kazproof export` writes one ZIP file with every revision in the order it was written, the event log, finished runs, all needed content and `export.json` with sizes and digests. Equal states give identical bytes. `kazproof import` loads it into a fresh workspace of the same project and keeps every ID and revision. The original event log is stored as content, and the new workspace records its own import event. Use `workspace backup` to keep the event chain itself. The file is refused in a folder that is read as a source, because its text would become a document. Only the permission file says where a folder outside of the project lies, so name it with `--permissions`. The same holds for `workspace backup`. An export only goes into a project with the same history or with none, and `--dry-run` says so too. In the window, **Make an exchange file** in the care of the project writes it.

## Statements read from pages

`kazproof extract CONFIG` reads every page of the publication, translation and obligation sources, or of the sources named with `--source`. `kazproof statements CONFIG` lists the result with its meaning, scope and place. From then on `audit` and `watch` read new and changed pages of these sources before they evaluate. Reading an unchanged page again writes nothing.

`kazproof statements CONFIG --find TEXT` lists only statements with these words. Case, vowel marks and the forms of an Arabic letter do not matter. `--limit` shows at most 500 of them, and `--skip` leaves out the ones before. In `--json`, `total` counts all statements that fit. In `answers`, each statement has the newest one for each question, whose `basis` is `imported` if only an earlier audit said it, and `open` with what waits for a person there. `--lacking evidence` lists the statements that had no evidence in the last evaluation, and `--lacking proof` those whose evidence does not show enough. In the list of those without evidence, statements that give a value, deny something or name a duty or a limit come first. If a governing statement comes near one of them, it stands in `closest` with `source`, `path`, `line`, `at`, `text`, `language` and `score`, a decimal from 0 to 1. KazProof could not tell whether both speak of the same thing, so this is no finding. Between two languages, an equal value counts as a sign too.

Every sentence, table cell, list item, caption and image text becomes a claim with a disposition: `checkable`, `procedure` (a step), `narrative`, `example` or `unclassified`. So does every command in a code sample, as an `example` with the form `command`. Text that no language pack describes is `unclassified`. A sentence that tells how something was ("Until September 2026 the free trial lasted 14 days"), a plan, or the words of an old document is `narrative`. An example is an `example`, to the end of its paragraph. `extra.why` says which of them it is, and none of them is compared with a rule. The coverage record of a page counts all of them, together with the regions that hold no statement, such as code samples and comments. Regions that cannot be read are gaps, and the command returns 3, also when it is repeated. The same holds for [documents without a reader](FILES.md#5-what-is-read). `unknown` in the result lists files whose ending says nothing. They are no gap, but they prevent the label `clean`. A source without any page is named, and if no source has one, the command returns 3.

| Field | How it is filled |
| --- | --- |
| `text` | The sentence. A cell, a list item or a part of a sentence is shown with the words it depends on, for example `Basic › Rows: 100`, `[Members can] delete drafts` or `[Files are kept for] 90 days on Team`. `extra.said` then holds the exact words |
| `parent` | The whole sentence, if it makes several assertions. The parts have a place and are counted. The sentence has neither |
| `conditions`, `exceptions` | Exact phrases. A phrase that applies to the whole sentence is repeated in every part |
| `predicate` | Only if the assertion states exactly one value outside of its conditions |
| `scope` | The nearest mention wins: the assertion, its table or list, its headings from inside out, the page. An exception never says where a statement applies |

The page can state its own scope in front matter or `meta` elements: `product`, `plan`, `version`, `edition`, `region`, `jurisdiction`, `audience`, `tenant`, `platform`, `effective` or `effective_from`, `expires` or `valid_until`, `status` (`draft`, or a word for a page that no longer applies, such as `archived`, `withdrawn` or `replaced`), `id` and `supersedes`. Lines such as `Effective: 1 July 2027`, `This policy applies from 1 July 2027` and `In force from 1 January 2021 to 31 December 2025` count too. What a page says about itself before its second heading counts like a `status`: `Status: withdrawn`, `No longer valid`, `Draft, not decided`, `Everything here is history`, also in Arabic. `extra.told` of its coverage record keeps these words. The name of a file or folder decides nothing. A date stands for midnight UTC. `until 30 June` includes that day.

Names in the text are recognized through optional terms in the project file. A name with a capital letter only matches with one, and the longest name wins.

```toml
[[terms]]
id = "plan.basic"
names = { en = ["Basic plan", "Basic"], ar = ["الخطة الأساسية"] }
scope = { plan = "basic" }
```

A claim is identified by its text, context and scope. The same sentence under another heading is another claim, so evidence is never reused where it might not apply. When a sentence changes, its place continues with a new claim whose `lineage` names the earlier one. Evidence moves along and the answer is decided again. A sentence that disappears is dropped if nothing depends on it. Otherwise it is reported, and `kazproof review remove` confirms the removal. If the sentence stands on its page again after that, or after its finding was closed, the next check records its place again and opens the finding, whose history goes on. `kazproof review classify` corrects a disposition. That answer holds until the text changes.

A page with a `document_id`, `doc_id` or `policy_id` is a controlled document. So is one with an `id` and a date or `supersedes`. Its `version` then counts its editions and says nothing about a version of the product. A later edition in the same source ends the earlier one on its effective date, or at once if neither names a date. Statements of the earlier edition carry that date in `ended`.

Statements of a source with the role `obligation` are evidence for others. They are listed and compared. Those that name a command or option are also checked against the product, as [duties](AUDIT.md#duties-of-the-product). The others need no evidence. Neither do statements on archived pages, drafts and earlier editions. `standing.set_aside` counts those. `standing.review` counts the answers that a person has to confirm again, and `standing.again` the verdicts that the judge has to give again.

The others without an answer are counted by what is known of them. `standing.unlinked` counts statements that nobody named evidence for and that no document that decides was found to speak of. `stated` counts those of them that give a value, deny something or name a duty or a limit. `agreeing` counts those that say the same as a document that decides. KazProof can be wrong about that, so they wait for somebody who compares both sentences: `kazproof review accept` confirms the pairs whose IDs are named, and with `--relation same` all pairs with exactly the same words. `differing` counts those that differ from it, and each of them is one of the `comparisons` too. All three keep a check incomplete. `kazproof statements --lacking evidence` and `--lacking agrees` list the first two, the second one with the statement that decides in `agrees_with`. Its `comparison` is the ID to confirm, `seen` the same with its revision for `--seen`, and its `relation` is `same` if both have exactly the same words. `pieces` holds each sentence in parts with its numbers marked. If somebody confirmed the pair after the last check, `agrees_with.confirmed` is true, and `confirmed` counts those in the whole list. `same` counts the pairs with the same words that nobody confirmed yet. One answer for many leaves out a statement from which another document that decides differs.

## Commands and options in code

`audit` and `watch` read the command lines of every source with the role `behavior` and link statements of publication, translation and obligation sources to them. Nothing is executed or imported. Python programs built with `argparse`, `click` or `typer` are supported. A program is found through `[project.scripts]` in `pyproject.toml`, through a `__main__` block or `__main__.py`.

For each option the reader records what decides whether a sentence about it is right.

| Fact | Source |
| --- | --- |
| `names`, `off`, `takes`, `required`, `choices`, `repeatable`, `excludes` | The declaration, through helper functions, loops, shared parents and constants of other modules |
| `default` | One row per case with its condition, followed from the declaration into the code that uses the value: `if args.days is None`, `args.days or …`, a dictionary, a settings file or an environment variable |
| `order` | The places that are looked up in turn, such as `--days`, `RECORDS_DAYS`, `store/settings.toml retention.days` |
| `least`, `most` | Click ranges, checks that end in an error, and conversion functions |
| `effect` | `read`, `none found` if no code uses it, or `unknown` if its value goes somewhere the reader cannot follow |
| `open` | What only a run can show. Such a fact is never reported as known |

The page decides which command a sentence is about: the names in the sentence, its headings, then the page. An option that several commands share is judged for each of them. A program name that two files of one source define is not guessed. A page that never mentions a program is left alone.

A link that KazProof made has the binding `method` `derived`. It is made again when the page or the code changes. If a link no longer applies, its `role` becomes `none` and its history stays. `kazproof review link` sets the evidence by hand and replaces derived links for that question. It takes several statements, and for a finding or a cause all statements of it. If an earlier audit named only the line of the value, the new link takes its place, and what the statement says is read from its page, so that a rule can decide from then on. `kazproof review unlink` refuses one, and it is not made again. The run that links has the operation `link`. It continues after an interruption and writes nothing if nothing changed.

### Public names

`kazproof inventory CONFIG` captures the sources, reads the pages and returns `catalogs`, one entry per program or registry, and `names`, one row per public name with `status`, `kind`, `source`, `path`, `line`, `languages`, the occurrences in `statements` and `examples`, and `reason`. The states are explained under [public names](AUDIT.md#public-names-without-a-statement). `--status` selects some of them. Exit codes: 0 without a gap, 1 for undocumented names, 3 if a program or registry could not be read completely.

The result is stored as `coverage` records with the `method` `inventory`: `completed` lists the documented names, `excluded` the hidden and internal ones with their reason, `inaccessible` what could not be read, and `extra` the rest, with the names `missing` in each language that describes others. `audit` and `watch` update them. The run has the operation `inventory`, and nothing is written if nothing changed.

A name of a registry is found in the text and headings of a statement as a whole word. This shows that a page speaks about it and not that it is right. A key such as `retention.days` is safe, a common word such as `name` is not.

## Comparisons between documents

`kazproof compare CONFIG` compares the pages of each rule with its governing documents. It reads pages that were not read before. Only rules with a source of the role `obligation`, `publication` or `translation` as authority take part. `within` counts for either side of a pair. Pages that no rule covers are compared with each other, and their `rule` is null. The command also works in a project without any rule. Once a workspace has a comparison, `audit`, `watch` and `impact` repeat it when a statement, a rule, a term or an effective date changed it.

| `relation` | Meaning |
| --- | --- |
| `same`, `agrees` | Equal wording, in a table also of the row and the column, or everything that the page says has its answer in the governing statement: each value, number word, date, day, rhythm, place in an order and denial, and each word that says what it is about. The governing statement may say more, unless that is a value. A heading supports nothing |
| `conflict` | A value, a count, a currency, a code, a denial, a state such as `open` and `closed`, or a relation such as `before` and `after` differs, and the statements are clearly about the same subject: both name it, and the page names nothing that the governing statement lacks |
| `outdated` | The page repeats an earlier edition. `since` names the date of the change |
| `upcoming` | The page is right until the governing statement of `since` takes effect. `also` names what governs until then |
| `disagreement` | Two governing statements contradict each other, or two pages that no document governs. If each of them names something that the other one lacks, a difference `wording` names these words, and the pair is a question |
| `unclear` | A difference that needs a person: a weak match, a date such as 01/03/2027 that can be read in two ways, two counts in sentences with different words, a unit without an exact conversion, or plans that differ while the page names none. Also a page that says something for which the governing statement has no answer, and a page about which two governing statements say the opposite. Then `also` names the second one, and both are listed as a `disagreement` |
| `qualifier` | Another condition, exception, bound or strength, such as `should` for `must`, or a governing statement that holds only for a plan or a version that the page does not mention. A page that speaks about less than the governing statement is right |
| `missing` | A governing statement or step without a counterpart on a page that covers its neighbors |
| `extra`, `order` | A step that the governing list does not have, or a step at another position |
| `basis` | A measured figure on a published page that does not say how it was measured. See [figures and dates](#figures-and-dates) |
| `stale` | A statement that reads as current although its date has passed, or a figure that is too old |

Rules of the same form for different things are told apart. Where at least four different statements differ in one word only, such as the name of a warehouse, this word names a thing, and a sentence about another thing is not compared with them. The same holds for things with a number, such as room 12 and room 15, and for the two sides of an action, such as import and export. Two pages or two governing documents contradict each other only if at least one of them names nothing that the other one lacks, or if both count the same thing in other words. A sentence that stands on at least four pages whose titles name different things, such as one page for each station, is about another thing each time, and the hours of two different days do not contradict each other. A name in a table that is a common word elsewhere, such as a plan called `Start`, only meets a name.

A rule for a narrower group in the same section is an exception to the general rule and no `disagreement`: `customers` have 30 days, `business customers` 14. The same holds for a page in another document or language that repeats this exception. This holds only for groups that KazProof knows in English and Arabic: business, enterprise, private, premium, student, new and temporary, each beside the people that it narrows. `Corporate customers` and `business customers` are the same group, so two rules for them disagree. The pair is still reported if the general rule says `all` or `always`, if a heading, the path or a sentence of the page says that the page is about the narrower group, if a sentence says that the page does not serve the others (`we do not serve private customers`), if `only` stands beside the group (`only business customers`), or if the word is not one of these. `Business customers can only return it within 14 days` is still an exception. Then dismiss it with a reason.

**Two languages meet in words.** A sentence finds its counterpart in another language only by numbers, codes and words that KazProof knows in both: common words of offices and software, and every name in [`[[terms]]`](#translations). Your products, places and things belong there, each with all of its forms, such as `names = { en = ["parcel", "parcels"], ar = ["طرد", "طرود"] }`. Attached Arabic particles are recognized. `foreign` counts for each rule the statements without a counterpart in a language that no governing document of the rule uses, and `compare` prints this number. A page that is the translation of another one is checked more completely by [`[[translations]]`](#translations), because its place says which sentences belong together.

A comparison has a `status`: `open`, `accepted`, `dismissed`, or `closed` when its pair no longer exists. `differences` lists each `aspect` with both sides. `page` names another document that a difference mentions, as source and path, for example the one that lacks a statement. The result also names statements without a counterpart on either side, repeated sentences, and why statements were left out, for example because their page is a draft. `aside` lists the pages that hold no more or not yet, each with `source`, `path`, `state` (`archived`, `draft` or `ended`), `told` (its own words, if it says so itself) and `governs`, which is true for a document that would decide otherwise. `kazproof status` has the same list from the last comparison.

- `kazproof review accept CONFIG ID… --reason TEXT --actor NAME` confirms that two statements are about the same subject. The governing statement becomes evidence for the page through a `statement` selector, and the next evaluation decides. Both statements are followed from then on. `--relation same` accepts all open pairs with the same words, and `--relation` works for the kinds that name a difference. `--relation agrees` is refused with exit code 2: an agreement in other words is confirmed by its ID after both sentences were compared, because a wrong one would hide a mistake for good.
- `kazproof review dismiss CONFIG ID… --reason TEXT --actor NAME` sets a difference aside until one of its statements changes. For an accepted pair it takes the acceptance back.

An answer also holds for the next edition of a document if its sentence is unchanged. An accepted pair with the relation `same` or `agrees` is supported as long as neither statement changes. After a change, the rules decide again, and a pair without a comparable value goes back to a person.

### Figures and dates

`compare` also looks at each statement of the sources with the role `publication` or `translation` alone. It judges what the text tells, never whether the number is right.

| Figure | Has to name |
| --- | --- |
| A share of a group, such as `82% of customers`, and a score such as an accuracy | `population` and `date` |
| A change, such as `40% faster` or `reduced by 35%` | `reference` and `date` |
| An average, a median, a latency or a throughput | `revision`, which is a version or an environment, and `date` |
| What most of a group does or how fast, such as `most shops are ready within 20 minutes` | `population` and `date` |
| How large a crowd is or how much was reached, such as `more than 4,000 shops` or `we reached 99.9%` | `date` |
| Any date such as 04/05/2027 that can be read in two ways, unless the page shows with another date which number is the day | `notation` |

The sentence can name them itself, or a sentence such as `In March 2027 we asked 400 teams` in the same section or above it. A survey of teams is no basis for a share of invoices. Prices, discounts, taxes, limits, thresholds, promises and duties are not measured and need no basis. Neither does a statement of which a document speaks that decides. The `differences` of a `basis` entry name what is lacking.

A `stale` entry has one of four aspects. `ended` is a last day in the sentence, `over` is the end of a period of which the sentence names both days, such as the notice that a lift was out of order from one day to another. It never read as current and stands at the end of every list. `page` is the end of the whole page, and `age` is a figure that was measured, or a statement that was checked, too long ago. Sentences about the past are left alone, and so is a page with a later edition. The age is only checked if the project file sets a limit:

```toml
[figures]
max_age_days = 365
```

These entries can be dismissed with a reason. They close when the text states what was missing. A statement with a linked `receipt` is not listed, because the evaluation judges the recorded run.

A recorded run supports a figure only if it measured the same thing. If the sentence names a population, a period or a version, the run has to name it too. The run's own `scope` has to fit as well. Otherwise the answer is `insufficient`, even if both values are equal. After `max_age_days` a run no longer counts.

## Hand-written claims

`kazproof claims CONFIG CLAIMS.toml [--dry-run]` records claims without any earlier audit. The file uses schema 1 and unknown keys are errors.

| Table | Keys | Notes |
| --- | --- | --- |
| top level | `schema`, `project` | `project` is optional and must match the configuration |
| `[[selectors]]` | `id`, `source`, `path`, one of `key`, `lines`, `quote`, or none for the whole file, `form`, `context`, `scope`, `effective_from`, `effective_to`, `dependency`, `limit`, `at` | Names the place that decides a claim. `limit` is `maximum` or `minimum` if the value of a `key`, `symbol` or `cell` is one and its name does not say so. `at` says where a `quote` stands if the file holds its words more than once, with the name that `kazproof read` gives the place, such as `word/document.xml /body/p[6]` or `line 12`. When the document changes, KazProof follows these words by what stands beside them. If that no longer tells which place is meant, the evidence counts as missing and a person looks. The same holds for every `quote` whose words are only a part of another word or number later, such as 4 in 40 |
| `[[claims]]` | `id`, `text`, `language`, `subject` with `operator`, `value`, `unit`, `modality`, `polarity`, `quantifier`, `conditions`, `exceptions`, `context`, `scope`, `effective_from`, `effective_to`, `question` or `questions`, `evidence`, `context_evidence`, `disposition` | `evidence` lists selector IDs. `unit` is a word or sign of the language of the claim, so `day`, `days` and `d` mean the same |
| `[[claims.occurrences]]` | `source`, `path`, `id`, `quote`, `line`, `page`, `heading`, `language`, `edition`, `state`, `translation_of`, `copy_of` | `quote` defaults to the claim text |

An occurrence is `resolved` only when its quote matches exactly one place in the newest snapshot. White space and invisible direction marks are ignored, wording is not. Several matches give `ambiguous`, none gives `missing`, an unread file gives `inaccessible`, and the command exits with 3. Add `line` to choose between matches, or `page` in a file that has pages and no lines. Running the command again writes only what changed. An occurrence that was removed from the file is marked `removed` and keeps its history. Evidence that a claim no longer names is no longer used. What a person linked with `review link` stays.

The file can be recorded before or after `kazproof extract`, with the same result. A sentence that the file names is not counted a second time as an extracted statement, unless a person already linked evidence to that one. A sentence that the file no longer names is read from the page again.

Optional `severity` (Critical, High, Medium, Low) and `impact` on a claim describe a finding that it may open. Without them the severity is Medium until a reviewer sets it.

### Evidence selectors

| Form | Names | Example |
| --- | --- | --- |
| `key` | A value in JSON, JSON Lines, TOML, YAML, INI, properties, `.env`, CSV or front matter | `plans[id=basic].days`, `items[0]`, `"dotted.name".x` |
| `symbol` | A Python module value, function, class or method. Nothing is executed | `Settings.retention_days` |
| `quote` | An exact passage | `quote = "Records are kept for 30 days."` |
| `lines`, `bytes` | A range that is followed when the file changes | `lines = [4, 6]` |
| `heading` | A section by its heading path | `Settings > Retention` |
| `element` | An HTML element by a simple selector | `table#prices td.amount` |
| `cell` | A table cell by row and column name, or the name of a cell in a workbook | `Basic \| Price`, `Prices!B4` |
| `receipt` | A recorded test or measurement by name | `export.speed` |
| `inventory` | All `files`, `keys`, `symbols`, `headings` or `operations` under a path pattern | path `config/*.toml`, key `files` |
| `absence` | Proof that `quote:`, `key:`, `symbol:` or `file:` matches nothing | `file:legacy/**` |
| `file` | The whole file | |
| `interface` | A command or an option of a program. Its content is what the code defines, so moved lines or comments change nothing | `records export --days` |
| `invocation` | A whole command, checked against the program without running it | `records export out.csv --days 7` |
| `statement` | A statement of a governing document. Created by `review accept`, not in a claims file | |
| `counterpart` | A page of a site and the written page behind it. Created from `[[sites]]`, not in a claims file | |

YAML is read as a documented subset: block and flow collections, quoted and plain scalars that may go on in the next lines, literal and folded blocks and comments. A flow collection stands on one line. Anchors, aliases, tags and merge keys are refused with their position, never guessed. Python values are read only from literals.

## Change report

`impact` and `watch` return the same `result`. `impact` runs the same evaluation and records nothing but the snapshots. The [walkthrough](WALKTHROUGH.md) shows both.

| Field | Meaning |
| --- | --- |
| `base`, `moment` | Time of the evaluation compared with, and of this one |
| `quiet` | Nothing that could matter changed since then |
| `full` | Why everything was rechecked: no earlier evaluation, an unavailable snapshot, another engine, an earlier time or a request. Empty for an incremental run |
| `assessed` | Answers computed in this run |
| `changes` | Per source: `kind` (`added`, `removed`, `renamed`, `modified`, `moved`, `layout`, `metadata`, `unknown`), `entity` (`file`, `key`, `symbol`, `text`, `heading`), `path`, `name`, `before`, `after`, `line` |
| `policy` | Changed rules, changed meaning of sources and another age limit |
| `direct` | Every statement whose answer changed, in order of urgency. `before`, `after`, `state` (`new`, `revised`, `stale`, `gone`), `reason`, `severity`, `owner` of a wrong answer, `place`, `question`, and `path` with each step from the change to the statement |
| `ended` | Findings whose exception or delay is over at this time. `status` is `open` if the page is still wrong, otherwise `awaiting_verification`, and `reason` names the end and the words of the person who set it. Each one is told once |
| `comparisons` | New differences, figures and dates in documents, as described under [comparisons](#comparisons-between-documents) |
| `gaps` | New or changed content that no recorded statement or evidence covers, and content that could not be read |
| `related` | Groups of statements that share a text, translation, cause, parent or subject with a direct effect. They were not rechecked |
| `undocumented` | Public names that are in no document since this run, with `mentioned`, the lines that contain the name without a statement about it |
| `never_read` | Captured sources of which no statement is known, because nobody used `kazproof extract` or named one in a claims file. If this holds for all of them, nothing was examined, and the command ends with 3 instead of 0 |
| `standing` | Totals of the current state. `unfound` counts statements that are not at their place in the documents, and those that only an earlier audit has answered and whose words the page has only in a longer sentence now. `undocumented`, `unread` and `duties` count public names without a statement, incomplete inventories and duties that nobody compared. `unread_pages` counts pages that could not be read. As long as there is one, the command ends with 3 instead of 0. `waiting_pages` counts captured documents that nobody has read yet: no command read their statements, no person reviewed the whole page, and no comparison of whole pages looked at them. No report, no page and no `status` calls the check complete then. The exit code of `audit` does not change, because it speaks of the statements that somebody named. `partial_pages` counts pages with a part that could not be read, such as an embedded video. `audit` is incomplete then, `watch` only tells their number |

`unexplained` is true for an answer that a full recheck changed although the incremental comparison saw no reason. The run is then reported as incomplete, corrects the answer and names the problem under `diagnostics`.

`severity` and `owner` are those of the gravest open finding about the statement. The order of `direct` is: now wrong, lost its place, needs a new review, not proven, still wrong for another reason, now supported. The console view groups equal effects and prints every place. It shows ten gaps and five related groups, with totals. JSON holds everything.

Exit codes: 0 without anything that needs attention, 1 for wrong, unproven or lost answers, exceptions that are over while the page is still wrong and new entries about documents, 3 for incomplete input, which outweighs 1. An interrupted run is continued with `kazproof resume CONFIG`, which uses the same snapshots and time.

`kazproof review list` shows what waits for a person: `recheck` (evidence of a reviewed or imported answer changed, or of a verdict of the judge while it is off), `undecided` (no rule can decide it), `comparison`, `uncertain` (rules could not compare a version or page completely) and `unclassified`. `review decide` records an answer with its reason and the person who gave it.

`review triage` and `review withdraw` return the changed `findings` or the IDs in `withdrawn`. Values that a person decided are kept in `extra.decided`, the end of an exception in `extra.until`. The effects are explained under [findings](AUDIT.md#findings).

`--limit N` keeps the first N entries of each list and adds `more`, the number of entries that each list has besides. Totals, `status` and `completeness` stay those of the whole result, and `suppressed` counts what is left out. In `related`, `count` is the size of a group and `members` its first N. `impact --keep-nothing` also forgets the snapshots.

### Pieces of work

`kazproof next CONFIG [--limit N] [--after ID] [--kind KIND]` reads the state of the last evaluation. It captures and evaluates nothing. Without an evaluation it ends with 2.

| Field | Meaning |
| --- | --- |
| `items` | At most N pieces, 3 without `--limit` and never more than 10. Fewer if the answer would get longer than 60,000 characters, but always one |
| `waiting`, `left` | Pieces in this selection, and those after the ones shown |
| `after` | The ID that leads to the next pieces, or nothing at the end |
| `kinds` | Number of pieces of every kind, whatever was selected |
| `moment`, `standing` | Time and totals of the last evaluation |

The pieces come in the order in which somebody best begins, and `review search`, `inbox` and the window have the same order. `review search` names it in `stage`:

| `stage` | What stands there |
| --- | --- |
| `rule` | What contradicts a document that decides. Causes first, then the differences, ordered by that document, the one with the most places first, because one correction often settles several of them |
| `translation` | Two languages differ, and a document that decides tells which one to correct. `rules` holds its words |
| `sure` | Other differences, about which no document decides, and old findings whose sentence still stands |
| `question` | What KazProof cannot tell |
| `past` | Findings of an earlier audit whose sentence or page is gone |

In each of them causes come first: those that a person or the AI judged before those that only rules found, then by severity, owner, number of places and ID, and the questions of `review list` follow in their order there. Findings that are closed, accepted or deferred do not wait.

| `kind` | Waits for |
| --- | --- |
| `disputed` | A decision about who has to act |
| `correct`, `approve`, `apply`, `verify` | The next step of a correction. A step that failed or was reopened starts with `correct` again |
| `record` | The evidence no longer speaks against any of the places, but nobody recorded a correction. Whoever corrected them uses `fix applied`, and somebody else verifies it |
| `recheck`, `undecided`, `comparison`, `uncertain`, `unclassified` | The answers of a person described above |

A statement or piece of evidence has its `text` with at most 2,000 characters, `complete`, and `speaks_to_a_model` with the words that try to instruct a reader. With `whole_page` a statement was made by KazProof about two pages, such as that both say the same, and the finding says that this is wrong. A cause shows five places and counts the others in `more_places`. Its `evidence` lists every passage once under a `name`, and each place names those that belong to it. `set_aside` tells why a passage does not count. If sources, rules or statements changed since the last evaluation, the answer has the diagnostic `outdated` and ends with 3.

### Work by owner

`kazproof inbox CONFIG [--owner NAME]` returns the same pieces in the same order as `next`, without their evidence and with the people they wait for.

| Field | Content |
| --- | --- |
| `moment`, `seen_at` | The time for which the audit was made, and now |
| `waiting`, `queues` | How many pieces wait, and for each owner `waiting`, `kinds`, `severity`, `oldest`, `days` and the IDs in `items`. A piece with several owners stands in several queues and counts once in `waiting` |
| `items` | The pieces with `id`, `kind`, `severity`, `text`, `language`, `place`, the number of `places`, `question` and `commands` |
| `side`, `owners` | Who can act: a side such as `docs`, or `review` if it only needs a decision. `owners` are the `owner` of the sources that they act on: for the side `product` the behavior that the evidence was read from, for `policy` the obligation, for all others the place itself. Without an owner it is the side |
| `person`, `without` | Who has to do it, for example the editor of an approved correction, and who must not, for example the editor when somebody has to verify it |
| `since`, `days` | When the state began in which it waits. A new evaluation with the same result does not begin a new one |

`--owner` compares names of owners, sides and persons without regard to capital letters.

### Answers for agents

`kazproof agent serve CONFIG` speaks the Model Context Protocol over standard input and output: version 2026-07-28, where every request names its version, and 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05 after `initialize`. [Let an agent read along](AGENT-ACCESS.md) shows the four tools that read. A project with a judge has two more: `judge_next`, and `judge_record`, the only one that stores something. Its `annotations` say so with `readOnlyHint` `false`.

- `structuredContent` is the envelope that the command prints with `--json`, and `content` holds the same as text. `_meta` has `kazproof/exit-code`.
- `isError` is true for an invalid question (2) and an internal failure (4). The envelope then has `status` `error`, `completeness` `unknown` and `error` with the reason, and no `result`. Findings (1) and incomplete input (3) are no errors.
- A message has at most 1,000,000 bytes and a result 200,000 characters. A longer result is refused as a whole. At most 32 calls wait, and they run one after the other. `notifications/cancelled` ends a call without an answer.
- When the input ends, calls under way have two seconds to finish.

### The judge

`kazproof judge next CONFIG` returns one page. It writes nothing. [Let an AI agent judge](JUDGE.md) explains the work with it.

| Field | Meaning |
| --- | --- |
| `on`, `left`, `after` | Whether the judge is on, how many questions wait by kind and in `total`, and how many remain after this package |
| `package` | `null` if nothing waits. Otherwise `name`, `page`, `part` and `parts` of a long page, `files` with the letter of each page, the number of `questions`, `pages_left`, `complete`, which is `false` if passages stand in place of whole files, and `seen`, the mark of the documents that decide for `--seen`, or empty text |
| `text` | The package as an agent reads it, with the instructions, or without them after `--brief`. Empty after `--output FILE`, and then `output` names the file |
| `unreadable` | Only if nothing waits: the documents that nobody can read, each with `file` and `why` |
| `record`, `not_searched` | The command that takes the answer, and large files in which nobody looked for the closest places |

`package.name` is the name of the page, `#2` for the second part of a long one, and after `@` a digest of all its sentences, the lines beside them and their numbers. The numbers count all statements of the page and of its versions in reading order, whether somebody judged them or not. So they stay the same until the page changes. `--page SOURCE/PATH` gives this page, and with `--with` up to 12 files that decide stand in it as a whole in place of those that KazProof chose. `--share 2/4` gives only pages of the second of four parts, `--kind` only pages with such a question.

The answer is one object. Any other field is refused.

| Field | Content |
| --- | --- |
| `package` | The name at the head of the package. If the page or its questions changed since, the whole answer is refused |
| `wrong` | A list of objects with `q`, `verdict` (`contradicted`, `different` or `conflict`), `reason`, `proof`, `change`, `severity` and `cause` |
| `supported` | A list of objects with `q` and `proof` |
| `partial` | A list of objects with `q`, `reason`, `proof` and `parts` (`subject`, `verdict`, `reason`) |
| `no_claim`, `undecided` | Lists of numbers |
| `look` | Up to 12 files that decide, as `SOURCE/PATH`, which the judge needs for its `undecided` sentences. These stay open for a second round. Files that it saw already, and names that are none, count for nothing |
| `looked` | Files as `SOURCE/PATH` that were read besides the package. An `undecided` sentence waits again if one of these or of the texts in the package changes |

`q` is one number or a list. `proof` is a list of `file` and `quote`, and `line` if the words stand in the file more than once. `file` is `SOURCE/PATH` or the letter of a page, or both as the package shows them (`A: guide/returns.md`), if they belong together. `change` is the letter or the name of the page that has to be corrected, or several of them (`A, B`), or `rule`, `code` or `none`. If a passage is missing, it is the page that lacks it. A sentence of a page that is named is stored with `page`, and one of another page with `other`. A `change`, `severity`, `cause` or `line` that cannot be used refuses nothing. The entry is stored without it, with the severity `Medium`, or with the closest place of the quotation, and `notes` says so. `different` can name a sentence that also stands in another entry of `wrong`. Every other sentence stands in one place.

If a rule had called something a difference between two languages and no entry says `different` about its sentences, that finding is withdrawn. With two other values, `contradicted` and `conflict` confirm it as well. If one such entry names sentences on both sides and quotes neither page, both sides have the same mistake, so the finding is withdrawn.

When no page waits any more, or when `judge run` has asked about every page, the package with the name `across@` and a digest holds the sentences that nothing decides, from all pages: those with the verdict `insufficient`, and those with `no_claim` and at least four words, because advice can contradict advice. `questions` is their number, `page` is empty, and `complete` is `false` if some do not stand in it. Its answer has only `package` and `wrong`, with at least two numbers in `q`, `reason`, `severity`, and `cause` if you like. The verdict is always `conflict`. A sentence that a refused entry names is asked again, and so is every sentence if an entry names none. A decision keeps in `extra.across` the `package`, and in `with` the statements that it contradicts.

`--items` returns one object for each question instead, for programs. So does `--limit`.

| Field | Meaning |
| --- | --- |
| `on`, `left`, `after` | Whether the judge is on, how many questions wait by kind and in `total`, and how many remain after this package |
| `package` | The page with the gravest item: `file`, `language`, the number of items by kind in `kinds`, and `more_here` for those that found no room. `null` if nothing waits |
| `instructions`, `answer`, `record` | How to judge, an example of an answer, and the command that takes the answers |
| `look`, `not_searched` | The sources with their role and folder, as seen from the project file, and large files in which nobody looked for the closest places |
| `items` | `id`, `revision`, `kind`, `statement`, `passages`, `question` and `hint`. For two texts also `other`, for a page that lacks something `page`, and for two whole pages `pages` |

`kind` is `contradiction`, `pair`, `open`, `unlinked` or `agreement`, in this order. `across` in the counts is the last question, which no item has. A side has `text`, `file` as `SOURCE/PATH`, `line` or, for a file without lines, `at`, `language`, `around` with the lines beside it, `under` with the headings, `holds_for`, `occurrence`, and `speaks_to_a_model` if words in it try to give orders. A passage also has `id`, `source`, `role`, `decides`, `chosen` if the rules compared it, and `why`. `hint` tells who said what before: `rules`, `earlier` or `ai`.

An answer about a single question has these fields. Any other one is refused.

| Field | Content |
| --- | --- |
| `id`, `revision` | As in the item. The revision covers the sentence and the lines beside it |
| `verdict` | `supported`, `contradicted`, `partial`, `conflict`, `insufficient` or `no_claim` for one sentence. `same`, `different`, `unrelated` or `insufficient` for two texts |
| `reason` | Why, at most 4,000 characters |
| `proof` | A list of `file`, `line` and `quote`. Needed for `supported`, `contradicted`, `partial`, `conflict` (two) and `different`. If the words stand once in the file at another line, the right line is stored and told in `notes` |
| `change`, `severity` | What has to change: `page`, `other`, `rule`, `code` or `none`, and how grave it is. Needed if something is wrong. `none` with `different` means that nothing decides which text is right |
| `cause` | The same words for all places of one mistake |
| `parts` | For `partial`: `subject`, `verdict` and `reason` of each part |
| `looked` | For `insufficient`: the files that were read, at least one |
| `also` | IDs of other items that get the same answer |

`kazproof judge record CONFIG FILE` takes the answer about a page, or a JSON list or one object in each line with answers about single questions, at most 4 MB, or `-` for the standard input. It returns `stored`, `unchanged`, `refused`, `missing` with the sentences that have no answer yet, `open` with those that wait for a second round, `left`, and in `items` the `state`, `reason` and `notes` for each, for a page with `q` and `page`. If something was refused, is missing or is open, it ends with 3, and the others are stored. A decision of the judge keeps in `extra` what the `rules` had said, `change`, `severity`, `cause`, `looked`, `notes`, the `comparisons` that it answered, `versions` if two languages differ and nothing decides, `lacks` with the pages that do not have the words, and `beside` if nothing decides the sentence and its difference to the other language was judged. A finding about two languages has the verdict in `extra.judged`.

`kazproof judge status CONFIG` returns `on`, `judged`, `waiting`, `verdicts`, `agents`, `refused`, `overruled`, `disagree`, `kept` for verdicts that do not count while the judge is off, `unreadable` as above, and `evaluated`. `disagree` lists the same answers as `judge answers --which disagree` and `review search --judged disagree`: the opposite of what the rules had said. `kazproof judge run CONFIG --permissions FILE` returns the same as `record`, with `requests`, `asked_again` for the number of sentences that were asked once more because nothing could be stored for them, `stored_then` for those of them that have an answer since, `unclear`, `not_shown` for the number of questions that the model did not get, `kept_back` for the names of the pages, documents and sources that were not sent, `stopped` and `usage`. It needs a model with the purpose `judge`.

### Checks of a change

`[change]` in the project file says how `kazproof change check` works. [Check a change](CHECKS.md) shows how to use it. The table counts as it stands in the revision with the rules, which is the base unless `--policy` names another one.

| Key of `[change]` | Meaning | Default |
| --- | --- | --- |
| `claims` | Paths of files with [hand-written claims](#hand-written-claims), relative to the project file | none |
| `extract` | IDs of the sources from which statements are read | all sources with the role `publication`, `translation` or `obligation` |
| `compare` | Whether statements are compared with each other | `false` |
| `comment` | Whether `change comment` may answer `create` or `update` | `false` |

With `--state-dir` the statements, claims and decisions of that workspace count. Only the last key of this table has an effect then.

`[gate]` sets limits for `change check` and `baseline compare`. Without the table there are none. A table without any limit is refused, because everything would pass.

| Key of `[gate]` | Meaning | Default |
| --- | --- | --- |
| `new` | A table with the most new findings that are allowed for `Critical`, `High`, `Medium` and `Low` | no limit for a severity that is not named |
| `questions` | The most new open questions, without statements that only lack evidence | no limit |
| `tables` | The most generated tables that a change makes outdated | no limit |
| `enabled` | Whether the limits count | `true` |

`change.json` has the usual envelope with `exit_code` and this `result`:

| Field | Meaning |
| --- | --- |
| `id` | The same for the same commits, rules, moment, engine, given workspace and audience |
| `base`, `head` | `name` as it was given and `commit`. Both are `null` in `head` if the check is about staged files |
| `tree`, `merged` | The Git tree that was judged, and whether it is the result of a merge that was only computed |
| `policy` | `file`, the `commit` that it comes from, and in `changed` the files with rules that the change edits |
| `state` | `given`, or `built from the base` |
| `moment` | The time for which everything was evaluated. Captures and answers of the check carry it as well |
| `new`, `changed`, `settled` | Findings that are new or open again, that are wrong in another way than before, and that are no longer wrong |
| `existing` | Outstanding findings that the change did not touch, by severity |
| `unplaced` | Claims that the base itself does not fit, with `claims`, `place`, `status` and `reason`. They were not checked |
| `questions` | Open rows of a [report](#reports) that were not open before. `id` is a name that every workspace knows: the source of a `gap`, the place of a statement for `recheck`, and otherwise the record itself |
| `tables` | Generated tables that the change makes outdated |
| `gate` | `state` is `passed`, `failed`, `undecided` for an incomplete check, `off` or `not_configured`. `limits` has `what`, `allowed` and `found` for each. `without_limit` counts what is new and has no limit. `not_compared` names limits that cannot be checked here. For an audience there is only `state` |
| `audience`, `comment` | For whom the result was made. Whether a comment is allowed, and which sources have `readers` that forbid it |
| `effects` | What `watch` tells about the change. Left out for an audience |

Each finding has its places, and `file` is the path in the repository. Findings and places have the same IDs as in a workspace that recorded the same claims and saw the same content. If limits count, the status is `findings` if one is exceeded. Otherwise it is `findings` if there is anything new or changed, a table to renew, or a new question other than a statement without evidence, and with `--gate-only` it is `ok`. A finding counts for a limit if it is new, open again or graver than before.

A note begins with `<!-- kazproof:change ID -->`. The ID is made from the name of the project and does not tell it. `manifest.json` lists the files with their digests, and `change comment` refuses files that do not fit.

`change comment` returns `action`, `reason`, the `comment` to replace, the `file` with the text, `repeated` notes of the same account, and the `change` and `head` that the result is about.

| Reason | Action |
| --- | --- |
| `first` | `create` |
| `changed` | `update` |
| `unchanged`, `nothing_new`, `stale_head`, `not_allowed`, `limited_source` | `none` |

### Suggestions of a model

`kazproof assist` asks a model that a [permission file](#published-sites-and-permissions) names about `undecided` and `recheck` statements (`judge`) and about unclassified sentences (`classify`). `assist show` prints what would be sent, word by word, and sends nothing.

| Record | Content |
| --- | --- |
| `usage` | One request. It is written before anything is sent, so an interrupted one counts as well. `request` and `response` name the exact texts, after private ones were taken out. `redacted` counts those. `counted` tells whether the numbers come from the provider (`report`), are the most that was possible (`reserve`) or are none because the provider did not work (`nothing`) |
| `proposal` | What a model suggests about one place and question. `outcome` is `proposed` or `unresolved`, and `reason` tells why. `key` is the digest of everything that was shown, so the same question is asked once |

Both are kept beside the audit. No rule, finding, report or baseline reads them. `review list` shows them under `suggestions` of a statement, which still waits for a person.

Every answer is checked against the passages that were shown, before anybody sees it as a suggestion.

| Check | If it fails |
| --- | --- |
| Every citation names a passage that was shown, and its words stand there. Only space between the words may differ (`verbatim`, otherwise `altered` or `unknown`) | `unresolved`. The verdict is only told in the reason |
| `supported`, `contradicted` and `partial` cite something, and `conflict` cites two passages | `unresolved` |
| The words that make a sentence `checkable` stand in it | `unresolved` |
| Every number of a statement that is called `supported` stands in a cited passage, also in another unit | Listed in `against` |
| No rule found a difference, nobody decided something else about the former evidence, and every passage was shown as a whole | Listed in `against` |
| A `narrative` or an `example` promises, forbids, denies and counts nothing | Listed in `against` |
| No other model says something else about the same statement | Both are `disputed` |

A suggestion with something in `against`, or one that another model contradicts, is `disputed`. It comes first in `review list` and cannot be taken over. A suggestion counts only for the words and the evidence that it was made for. After a change it is `outdated`.

`assist accept` records your own decision, as `review decide` and `review classify` do. `suggested` in the decision or statement names the suggestion, and `kazproof explain` tells it. `assist dismiss` sets a suggestion aside. The statement goes on waiting, and the same model is not asked the same again.

| `status` of a request | Meaning | Asked again by the next run |
| --- | --- | --- |
| `answered` | The answer has the form that was asked for | no |
| `refused`, `invalid` | The model declined, or its answer cannot be used | no, unless with `--again` |
| `busy`, `timeout`, `failed`, `cancelled` | There was no answer | yes |

A run ends early if a limit could be broken, if the service refuses the key or asks for a payment, or if it used more than a request may use. The exit code is 3 then, and the rest stays with people. A passage that speaks to a model, such as one that asks to ignore instructions, is not sent.

A program of the kind `command` reads one JSON object from its input: `schema` 1, `purpose`, `instructions`, `material` (a text that is JSON itself), `answer_schema`, `max_output_tokens` and `model`. It writes one object: `schema` 1, `status` (`answered`, `refused`, `busy` or `failed`), `text` (the answer as JSON), and if known `model`, `detail`, `wait` in seconds and `usage` with `input_tokens` and `output_tokens`. The input is ASCII with escapes, so that every alphabet arrives whatever a program expects. The output is UTF-8 or the same. It starts in an empty folder with a small environment and the one variable that `key` names. It ends, with everything it started, when its time is over.

### Trials of a model

`kazproof trial` tries a model with cases whose right answers were settled before. It has three steps, so that whoever answers never sees the labels. [An example](../examples/trial/cases.toml) with 60 invented cases exists to try the way. Its labels come from its author alone, so a result with it is a rehearsal.

```text
kazproof trial lock cases.toml --output packet --labels ../kept/labels.json
kazproof trial run project.toml --packet packet --output answers.json --permissions ../allowed.toml
kazproof trial score project.toml --packet packet --labels ../kept/labels.json --answers answers.json
```

The file with the cases has `schema` 1, a `name` and one `[[case]]` for each of them:

| Field | Meaning |
| --- | --- |
| `id`, `cause` | Name of the case, and what one would have to correct. Cases with one cause stay on one side |
| `set` | `evaluation`, or `development` for cases that were used while instructions were written. Only the first are locked |
| `slice` | `accurate`, `stale`, `conditional`, `bilingual` or `obligation` |
| `question`, `text`, `under`, `holds_for` | The statement as a model gets it, with its headings and scope |
| `passages` | The evidence, each with `kind`, `text` and, if a part is left out, `complete = false` |
| `critical` | Whether a mistake here would do harm |
| `labels` | What each person says is right, on their own: `by`, `verdict`, `evidence` with the numbers of the passages that decide it, and `reason` |
| `decided` | The label of somebody else, if the labels differ. The first labels stay |

`lock` refuses a set with fewer than 10 cases in a slice, without a statement that has too little evidence, without a critical mistake, with only one outcome in the last three slices, or with a case for practice that has the cause or nearly the words of another one. The folder then holds `cases.json` in a random order with new names and without everything that people said, and `lock.json` with digests of the cases, the labels, the instructions and the scoring rules. If one of them changes, `run` and `score` refuse to go on, because a changed instruction needs new cases.

`run` needs a permission with the purpose `trial`. Its `sources` can be `[]`, because no text of the project is sent. Every case is asked once, through the same gate and with the same instructions as in `kazproof assist`. A repeated command goes on where the last one stopped. A case is asked again only if there was no answer, and what the first attempt used counts as well. The workspace notes every answer together with its receipt. A file that somebody edited is refused, and so is an older copy of it after a later run went on, because otherwise a model could be asked until it is right. If the process ended before the last answer was in the file, the next run adds it.

The workspace also knows who saw the cases before. A model stays the same if the service names it as before, whatever the permission calls it, and a case stays the same in another order or with other words taken out. Other models that saw the cases are listed with the result.

`score` compares everything with the labels and gives counts with their denominators:

- `correct`, `without_verdict`, `false_alarms` among the statements that are not wrong, `missed` among the wrong ones, and `critical_missed`. An answer that is missing, has no valid form, abstains or cites words that are not there is a mistake.
- `citations` that stand in a passage that decides the case. A missing citation counts in the denominator.
- `slices` with their own errors, seconds, requests, tokens, and the cost for each right verdict.
- `role`: what the model may be used for.

A model may suggest verdicts to people if 90% of its verdicts are right, every answer has a valid form, 95% of the citations decide their case, none is invented, and no critical mistake is missed. A slice with less than 80% right verdicts is left out. The result counts only if two people labelled every case, none of them is the model, the model saw the cases for the first time, every case was asked, and the provider is not simulated. The exit code is 1 if the model may not be used. No result allows closing a finding, approving a baseline or skipping a review.

### Examples that are executed

A page can hold an example that fits every declared option and still does not work. `kazproof example` executes such a sample, if the operator allows it, and never anything else that a document says. [An example project](../examples/executed/project.toml) shows it with [its permission](../examples/executed/allowed.example.toml).

```text
kazproof example list project.toml
kazproof example show project.toml count-rows --permissions ../allowed.toml
kazproof example run project.toml --permissions ../allowed.toml
```

The project file describes an example. That allows nothing by itself.

```toml
[[examples]]
id = "count-rows"
source = "docs"
path = "export.md"
block = "rows.py"
file = "example.sh"
run = ["sh", "example.sh"]
files = [{ source = "product", path = "." }]
expect = { shown = "name,rows", files = { "rows.log" = ["finished 3"] } }
controls = [
  { id = "wrong-format", replace = "--as csv", by = "--as cvs", because = ["invalid choice"] },
  { id = "no-data", without = "data.csv" },
]
```

| Key of `[[examples]]` | Meaning |
| --- | --- |
| `source`, `path`, `block` | The page, and words that stand in exactly one of its samples. In a terminal session only the lines after a prompt are taken |
| `file`, `run` | The file that the sample is written to, and the program with its arguments that is started. No shell reads them, unless `run` names one |
| `files` | Files of a source, or a folder with everything in it, and `to`, where they go. All of them come from the last capture, never from the folder itself |
| `expect` | What has to happen: `code` (default 0), `output` and `absent` with texts in the output, `files` that have to exist with texts in them, and `shown`, words of the sample in which the page shows the output. Its lines have to follow in the real output. Lines can be missing on either side of `...`, and a page may leave lines out |
| `controls` | At least one mistake that has to be noticed: `replace` with `by`, words that stand once in the sample, or `without` one of the files. `because` names texts that have to be in the output then |

`list` tells how the last run ended and whether something changed since. `show` prints word by word what would be executed, with its digest, and executes nothing.

`run` first makes an empty place and lets it tell about itself. It has to have no network, no special rights, another user than the administrator, no variables and no mounted folder of the computer, a system that cannot be written, and the limits of the permission. If one of these is missing or not told, nothing is executed and the exit code is 2. Then the sample runs as written, and once with every mistake, each time in a new place. The files of the example reach it through a pipe, and what comes back is read in memory and never written. After every run KazProof looks whether the place is gone, and stops if it is not. Ctrl+C removes it as well, and places that a killed run left behind are removed by the next one.

| Outcome | Meaning | Exit code |
| --- | --- | --- |
| `passed` | As written it does what the project expects, and every mistake was noticed for its reason | 0 |
| `failed` | As written it does not | 1 |
| `error` | Nothing can be said: a mistake was not noticed, a limit was reached, or the result did not come back | 3 |

Every outcome becomes a receipt with the method `example-run`. Its file, `kazproof-example` schema 1, holds the digests of all files, the command, what the place told about itself, the limits, and the output of every run. A finding never appears or closes because of it. With `--receipts FILE` the results are also written as [recorded runs](#evidence-selectors), so that a source can hold them and a person can link one as evidence.

### Causes

`kazproof group list CONFIG` returns `causes`, `proposals`, and the totals `open`, `in_causes` and `in_proposals`, where the first is the sum of the others. `--all` prints the causes that were merged, split, withdrawn or resolved too, which JSON always holds. A row has `id`, `status`, `severity` of the gravest finding, `owner`, `title`, `mechanism`, `remedy`, `findings`, `statuses` with counts, `places`, and `until`, the earliest end of a postponed finding. A proposal has `joins`, the recorded cause that it continues. A cause has `reason`, `lineage` with the pinned causes it was made from, `positions` of a dispute, and `fixes`.

`kazproof group show CONFIG ID` returns one row in `cause`. It adds `members` with each finding and what is said at its `places`, `same` with the proposals that continue this cause, and `history`.

The other `group` commands return the changed rows in `causes`. They need `--reason` and `--actor`. Exit codes: 0 when recorded, 2 if the request does not fit the recorded state.

A statement or piece of evidence that disappears keeps its last known place. If its file is renamed later, `page` holds the new path, and the statement is found there when it returns.

### Corrections

`kazproof fix propose CONFIG CAUSE` returns `recorded` and `fix`, which `fix show`, `fix approve` and `fix reject` return too:

| Field | Meaning |
| --- | --- |
| `id`, `revision`, `status`, `cause`, `title` | `proposed`, `approved`, `rejected`, and the later states up to `verified` |
| `editor`, `editors`, `approved_by`, `verifier`, `summary`, `reason` | Who answers for what. `editors` has everybody who wrote a part, in lower case. None of them can approve or verify |
| `before`, `after` | Snapshots from which the correction started, and those that show it |
| `places` | One row for each place as it was: `occurrence` with its revision, `place`, `decision` that said what is wrong, `way` (`text`, `publish`, `product` or `policy`), `before`, `after`, `value`, `note`, and `state` in the trial (`settled`, `wrong`, `review`, `unwritten`, `publish`, `product`, `policy`), or `changed` and `open` once it was applied. `words` is what a person wrote for the place |
| `places[].passage` | Only with `fix show`: the statement as its file has it, with markup. Empty if nobody can write other words for it there |
| `verifications` | Only with `fix show`: every verification with `outcome`, `verifier`, `at`, `reason`, `receipts`, and what it said about each of the `places`. `withheld` is true if these readers may not see the details |
| `opened` | What would be wrong elsewhere. `kind` is `finding`, `comparison`, or `unpublished` for pages that only wait for the site to be built |
| `files` | Digest of every file before and after, and whether a person wrote the patch |
| `patches` | A unified diff for each source, as Git writes and reads it |
| `claims` | Hand-written claims that have to follow, with their file |

`fix approve` and `fix reject` take `--revision N`, the one that you have read. If the correction has another one by now, they refuse. Exit codes: 0 if the trial found no new problem, 1 if it did, 2 if the request does not fit the recorded state. Patches describe UTF-8 files, and keep the line ends and a byte order mark. `--output` writes a folder with one file for each source and `manifest.json`. A folder that KazProof did not write is never replaced.

The workspace keeps the content of a correction as one file, `kazproof-fix` schema 1, with `patches`, `states` of the places in the trial, `opened`, `claims`, `files` and `words`. The last one has the words of a person by the ID of the occurrence, and is empty if all words come from the evidence. It is missing in corrections of earlier versions, and then nobody can tell who wrote them.

`kazproof fix applied` and `kazproof fix verify` return `fix` with other fields. `fix verify` adds `verified`:

| Field | Content |
| --- | --- |
| `status`, `editor`, `editors`, `approved_by`, `verifier`, `reason` | Who did what. `editors` has everybody who wrote a part since the last verification, in lower case |
| `states` | Number of places by state: `right`, `gone`, `wrong`, `waits`, `record`, `unread`, `own`, `same`, `review`, `inspect` or `untested`. The [guide](REMEDIATION.md#record-what-was-changed) explains each of them |
| `places` | Each with `place`, `occurrence`, `finding`, the earlier `decision`, `state`, `note`, the words `before` and `after`, and the `differences` of a compared page |
| `places[].control`, `witness` | What the check says about the former state. `contradicted` means that it finds the mistake there. `witness` is `a person` or `an earlier audit` if no rule can repeat the answer |
| `outstanding` | Places that somebody has to change or publish |
| `followers` | Findings that were added to the cause, because these pages have to follow the new words |
| `unpublished`, `others`, `disagreeing`, `brought` | What else keeps the cause open: published pages of another cause, findings of the same kind outside of the cause, documents that contradict the new words, and new mistakes on the corrected pages |
| `eased` | Only with `fix verify`: findings whose severity an editor lowered |
| `before`, `after`, `checks` | Captures of the former and of the new state, and the receipts |

## Reports

`kazproof report CONFIG --format json` writes the report view. [Write a report](REPORTS.md) shows the command. The file has `format` `kazproof.report` and `schema` 1. A reader refuses another schema, unknown fields, references to missing rows and totals that do not match the rows.

| Field | Meaning |
| --- | --- |
| `project`, `moment` | The project, and the time at which statements were judged |
| `name` | What the folder of the project is called, only there if the project got its ID from a folder with letters that an ID cannot hold: «عملاء 2026» gives `2026`, and a folder without Latin letters or digits gives `check`. Titles show it in place of `project` |
| `engine`, `release` | The rules that decided, and the release that wrote the report |
| `complete` | Whether the audit examined everything that it had to. It speaks of the whole audit, also in a narrowed report, and it is false exactly when `audit` ends with 3. With `waiting`, no report calls the audit complete |
| `waiting` | True if every question has an answer, but there are documents that nobody has read yet. `kazproof compare` or **Check now** in the window reads them. The manifest and SARIF have it only then |
| `baseline`, `since` | The frozen state that is shown, and the one that it is compared with. Null for the newest evaluation and for no comparison. `created_at` is the time when it was frozen. `approval` has `at`, `until`, `by`, `reason`, `revoked_at` and `standing`, which is `current`, `superseded` or `revoked`. It does not say `expired`, so that the same state always gives the same report |
| `selection`, `left_out` | What the reader asked for, and how many rows of each table are missing because of it |
| `sources` | Role, approval, scope, revision, capture time and completeness of each source |
| `findings` | Status, severity, `owner`, texts, `answers`, `places`, `differences` between two pages, `since` and earlier states in `history`. A finding of an earlier audit has its old number in `origin`, the name in `audit`, and in `earlier` for each `place` the sentence `said` by the audit with `now`, which has `became`, `text`, `near`, `line`, `corrected` and `valued` as [above](#what-became-of-an-old-finding) |
| `places` | Each statement where a reader meets it, and each page that is compared with another one. `kind` is `statement`, `page` (written and shown) or `version` (original and translation). `standing` tells whether it is `decided`, or why not. `today` is only there if the page does not have the words of `text` now |
| `answers` | Verdict, basis, reason and evidence for one question at one place. `current` is false for an answer that only explains an old finding. `before` is the verdict in the earlier state |
| `proofs` | The evidence: place, status, observed value, excerpt and capture |
| `open` | What nobody knows yet, see below |
| `causes` | Causes that findings share, with their status, `owner`, `remedy` and `findings`. `since` is `new`, `reopened` or `resolved` compared with the earlier state. `correction` has the status, `editor`, `approved_by`, `verifier` and `reason` of the newest correction, and in `outstanding` the places that still have to follow. `words` lists `place`, `before` and `after` for each place of the report with new words. A page that only has to be made again has none |
| `totals` | `table`, `by`, `total` and `counts`. The tables are `findings`, `outstanding`, `affected`, `places`, `answers`, its parts `statements`, `pages` and `versions`, `open`, `changes`, `causes` and `decisions`. The last one counts what a person has to decide next, by `dispute`, `approve`, `verify` and `triage`. A cause that was split, merged or withdrawn is not counted |

`owner` is the side that has to act. `impact` is empty if nobody rated the effect, the severity is then only the default. `stated` and `observed` hold a value with `form`, `unit` and `relation`, which is `le` for "at most 30 days". `since` of a finding is `new`, `reopened`, `corrected` (nobody has verified it), `closed`, `withdrawn`, `accepted`, or `passed` if it came and went between the two states. `person` marks a reason that somebody wrote. `rests_on` lists every source that a row can quote, over all its revisions. If the comparison behind an old finding is no longer configured, all sources are listed.

| `kind` in `open` | Meaning |
| --- | --- |
| `recheck` | Evidence of a reviewed or imported answer changed |
| `rejudge` | Evidence of a verdict by an AI changed, and the judge is on. The judge looks again |
| `undecided`, `insufficient`, `partial` | No rule can decide it, evidence is missing, or only a part was compared |
| `comparison` | A difference between documents waits for an answer |
| `agrees` | A document that decides says the same as a statement, and nobody confirmed that both speak of the same thing |
| `unlinked`, `unclassified` | Nobody named evidence for a statement and no document that decides was found to speak of it, or nobody said what it is |
| `place`, `evidence` | A statement or a piece of evidence cannot be located |
| `undocumented`, `unread` | A public name without a statement, or a part of a source that could not be examined. With the `detail` `never_read` no statement of the whole source is known. This is only told if nothing was examined at all, because the report would be empty and incomplete without a reason |
| `gap` | A source or file that was not captured, or a capture that is too old |
| `unseen` | A picture, an empty document or a file that is linked and not there, or a document that decides and that nobody read. An audit is complete with it |
| `duty` | An obligation that nobody compared with the product. An audit is complete with it |

`report.jsonl` holds the same data, one object per line. `row` names the kind: first `report` with everything outside of the tables, then `source`, `finding`, `place`, `answer`, `proof`, `open` and `cause`, and last `end` with the number of lines before it. A file without its last line was cut.

`shared` names the `audience` of a [prepared report](REPORTS.md#7-a-report-for-others) and lists under `hidden` the details that its permission does not show. In such a report a hidden text is empty, an owner is `unassigned`, and records are numbered, for example `finding:3`. It is null in every other report.

The CSV files are flat extracts in UTF-8 with a byte order mark. `findings.csv` has one line for each place of a finding, so count different values of `finding` for the number of findings. `words_before` and `words_after` hold the old and the new words of the newest correction of its cause, also before anybody approved it. `causes.csv` tells how far it got. A cell that a spreadsheet would run as a formula starts with an apostrophe. Control characters and marks that reorder text are written as `[U+202E]`. Columns are only added at the end of a file. `number`, `audit`, `earlier_statement`, `became` and `today` tell what an earlier audit had read there and what [became of it](#what-became-of-an-old-finding). `statements.csv` has `became` and `today` for a statement that its page does not have now. The spreadsheet leaves out those of them that are empty in every row.

`report.LANGUAGE.xlsx` has the sheets Summary, Findings, Statements, Evidence, Common causes, Open questions and Sources. Rows and columns are those of the CSV files, heads and fixed values are translated. All cells are texts or whole numbers. A cell holds at most 32,767 characters, a longer text ends with a note.

`report.sarif` follows SARIF 2.1.0 with one run.

| Property | Content |
| --- | --- |
| `results` | One for each finding that is not closed or withdrawn, with every place under `locations` and the evidence under `relatedLocations`. An accepted finding and one that is no longer compared have a `suppression` |
| `level` | `error` for Critical and High, `warning` for Medium, `note` for Low |
| `artifactLocation` | The path inside of the source, and as `uriBaseId` the name of the source. Where that source lies is not written, only described |
| `partialFingerprints` | `kazproofFinding/v1` is the ID of the finding. It stays the same as long as the finding does |
| `baselineState` | `new`, `unchanged` or `updated` compared with the baseline |
| `properties` of a result | Among others `correction`, if new words were proposed: its `status`, and in `words` the `statement`, `before` and `after` of each place |
| `properties` of the run | `notInThisFile`, `selection`, `leftOutBySelection`, `leftOutForAudience` |

The PDF files are of version 1.7 with embedded fonts and an outline. They have no script, form, attachment or web link. They are not tagged for screen readers, use the HTML files for that.

The result of the command names what the files leave out: `left_out` because of the selection, `hidden` because of the audience, and `not_read` with the reasons why documents were not examined.

`manifest.json` names the project, moment, baseline and selection, and lists each file with size and SHA-256. It is replaced last. As long as `manifest.next.json` exists, writing was interrupted, and repeating the command finishes it.

### Dashboard

`kazproof dashboard CONFIG [--in LANGUAGE] [--output DIR] [--open]` writes `dashboard.LANGUAGE.html` and beside it `report.LANGUAGE.html`, to which its numbers lead. `manifest.json` has the format `kazproof.dashboard-files` with `project`, `moment`, `made_at`, `release` and the files. The page needs an evaluation that is up to date, like a report. Unlike a report it depends on the clock, because it tells how long something waits.

If a state is approved, `since` in the report beside it compares with that state and otherwise with the newest frozen one. The history counts a finding as outstanding from the day on which it was found until the day on which it was closed, withdrawn or accepted, and again if it was reopened. All days are days in UTC.

## Results for others

`--as NAME` can be repeated and stands for one person with all of their groups. Commands that have it only read. The names are compared exactly with `readers` of a source in the project file and with `readers` of a [document from another system](#connected-systems).

| Readers | Who may read it |
| --- | --- |
| None named | Everybody |
| An empty list for a document | Nobody |
| Names | Whoever is asked for with at least one of them. If a document lies in several scopes that name readers, each of them has to allow it, and its source as well |

What is closed is hidden together with everything that rests on it, as for a [withheld document](CONNECTORS.md#4-when-a-document-may-no-longer-be-read), and the audit is decided again. A rule, site, translation, table or example that needs a closed source is left out. If only documents of a source are closed, its completeness is `partial` with the reason `withheld`. If the whole source is closed, nothing names it. The result has `shown_to` with the names, in the answer of a command, in a report and in its manifest.

`kazproof access CONFIG [NAME…]` shows the readers of every source, or for names whether it is `open` and which paths in it are closed. `--clear` removes the copies that were made for `--as`. A copy is used again as long as the rights, the project file, the state and the release of KazProof are the same, and it is removed after 30 days without use.

## Baselines

`kazproof baseline freeze CONFIG` brings the evaluation up to date and binds the state to a manifest: evaluation inputs, rules, and the ID, revision and digest of every source, needed snapshot, statement, selector, evidence, decision, finding, cause, fix, coverage and review record. The baseline ID follows from the manifest. Freezing an unchanged state returns the same baseline.

`baseline verify` recalculates every digest, checks all captured content and decides every statement again from that content. It needs neither the sources nor the network. It exits with 1 if a member was modified or a decision does not follow from its evidence. If a later release changed the decision rules, only verdicts are compared.

`baseline promote --approver NAME [--label LABEL]` adds an [approval](REMEDIATION.md#approve-the-result), which is a baseline record of its own with the label `clean`, `exceptions` or `provisional`. Contradicted, undecided, imported, expired and unlocated statements, open and accepted findings, review work, incomplete captures, files that nobody can tell the kind of and pages without a finished review all prevent the label `clean`, and each reason is listed with a count in `blockers`. With `exceptions`, accepted findings and their statements are left out of this list. Names are recorded as given. The tool does not authenticate people. Where two people are needed, names are compared without regard to capital letters, spaces, wide letters and characters that nobody sees. Letters of another alphabet that only look the same are not recognized.

| Field of a baseline | Content |
| --- | --- |
| `label`, `manifest`, `parent` | `audit` for the frozen state itself. An approval has the same manifest and names the state in `parent` |
| `created_at`, `frozen_by`, `approved_by`, `reason` | Who did it, when and why. `created_at` of an approval is the time of the approval |
| `open_findings`, `unknowns` | Counts of the state. Zero for `clean` and `exceptions` |
| `exceptions`, `expires_at` | Accepted findings that the approval names, and its end |
| `left_open` | For `provisional`: each `reason` and `count` that would prevent the label `clean` |
| `revoked_by`, `revoked_at` | Set by `baseline rollback`, whose reason replaces the former one. The earlier revision keeps that |
| `standing` | Not stored: `current`, `superseded`, `expired` or `revoked`, and empty for a frozen state |

`baseline compare CONFIG [ID] [--with BASELINE]` returns `new`, `changed`, `settled`, `existing`, `questions` and `gate` as a [check of a change](#checks-of-a-change) does. `later` is the frozen state `ID`, or the last evaluation with its `moment`. `earlier` is the state that it is compared with, `complete` tells whether that one had no gaps, and `unread` how many of its documents nobody had read, or only in part. What is new in them may be old. `accepted` counts accepted findings by severity. They are not new problems. A gap in the later state makes the result `partial` and the gate `undecided`. An approval that expired or was revoked is refused with exit code 2, and so is a later state that is older than the earlier one.

`baseline rollback CONFIG [ID] --reason TEXT --actor NAME` returns `revoked`, the approval that counts now in `current`, and `problems` if its content is damaged. It exits with 0 when recorded, 1 if there are problems, and 2 if there is nothing to take back.
