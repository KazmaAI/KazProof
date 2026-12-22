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
