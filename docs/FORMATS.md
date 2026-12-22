# Data formats

Reference for the persisted and exchanged data. The [design](DESIGN.md) explains the intent, this page states what the code enforces. Every format has an integer major version. A reader refuses versions it does not know. A changed meaning needs a new major version, a migration and a test.

## Records, wire schema 1

Defined in [records.py](../src/kazproof/domain/records.py). A record is one JSON object in canonical form with `schema`, `kind`, `id`, `rev`, `project` and the fields of its kind.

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

The kinds are `source`, `snapshot`, `artifact`, `region`, `coverage`, `claim`, `occurrence`, `selector`, `binding`, `evidence`, `receipt`, `decision`, `finding`, `cause`, `remediation`, `baseline`, `run`, `packet` and `event`.

Some rules hold for every writer, including imports and tests.

- `supported` and `contradicted` need evidence. `conflict` needs two pieces. `partial` lists its parts. `out_of_scope` names a policy. An imported decision keeps its earlier verdict with `basis` set to `imported` and is never presented as verified here.
- A page that was sampled or partly inaccessible cannot be `checked`. A partial snapshot names its gaps.
- A remediation is `verified` only by somebody other than its editor, with checks, a new revision and nothing outstanding.
- A `clean` baseline has no open findings, unknowns or exceptions and names its approver.
- A claim revision that changes the predicate, modality, polarity, quantifier, conditions, exceptions or scope is material and needs new decisions.

## Scope

`dims` maps a dimension to its values. The dimensions are product, plan, version, edition, region, jurisdiction, language, audience, tenant and platform. `*` means any. A version can be `2`, `2.x` or a range such as `>=2 <3`. A missing dimension is unknown and never counts as a match. `effective_from` is included and `effective_to` is excluded.

## Workspace state, format 1

The state directory holds `kazproof.sqlite3`, `blobs/`, `backups/` and a `.gitignore` that excludes everything. Its format number is separate from the wire schema.

| Part | Contract |
| --- | --- |
| Events | One event per committed change with actor, reason, time and a digest over the written revisions. Each event includes the digest of the previous one |
| Revisions | Append only. Triggers refuse updates and deletions. The digest is checked on every read |
| Content | Files named by their SHA-256, written beside their final place and renamed. Checked on every read |
| Derived tables | The newest revision and the reference index. `Store.rebuild` recreates them from history |
| Runs | Operation, input digest, cursor, attempt and a ten-minute lease. The cursor commits together with its output. A worker that lost its lease cannot advance |

One writer works at a time. Readers keep the last committed view. An interrupted change, migration, backup or restore leaves the previous state. `kazproof workspace check` reports every inconsistency, `workspace backup` writes a verified copy, `workspace restore` accepts only a complete one and `workspace upgrade` saves the old database before it migrates.

The event chain detects edits and gaps. It cannot detect that the newest events were cut off together with their index, unless you compare with the last event digest in a backup or baseline. The chain is not a signature, so somebody with write access could rebuild all of it.

## Project file, schema 1

[PREVIEW](PREVIEW.md) explains the required fields and path rules. A source accepts these optional keys. `rules` is optional too.

| Key | Meaning | Default |
| --- | --- | --- |
| `include`, `exclude` | Path patterns. `*` stays in one directory, `**` crosses directories | everything, nothing |
| `revision` | Branch, tag or commit of a `git` source. Only committed content is read | `HEAD` |
| `max_file_bytes` | Larger files become a gap | 20 MiB |
| `language`, `locales` | Language of the source, and patterns per language | first project language |
| `scope`, `effective_from`, `effective_to` | Applicability inherited by everything in the source | unknown |
| `approval`, `owner`, `readers` | Approval state, responsible person or team, permitted principals | unstated, none, unrestricted |

A `git` source may use the root `.`, because it reads committed objects and never the working copy.

## Snapshot manifest, schema 1

One capture of one source. `entries` lists every selected file with status, content digest, size, media type and language. `ignored` lists skipped paths with the responsible rule. `gaps` lists what was selected but not read: links, submodules, large file pointers, oversized, unreadable and unstable files, and unsafe paths. A capture with gaps is `partial`, and the command exits with 3 until you fix the cause or exclude the path on purpose. Links are never followed. A missing source is reported and never treated as deleted. The same content always produces the same snapshot.
