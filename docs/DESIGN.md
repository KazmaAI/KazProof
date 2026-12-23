# Implementation contracts

Proposed design for S01–S12. Examples below describe the future product. See [the local preview](PREVIEW.md) for implemented behavior and limitations. Changes to persisted meanings require a version and migration test.

## 1. Runtime and ownership

Use Python 3.11+ for the initial CLI and library. Start with SQLite, a content store and portable UTF-8 files. Keep the core usable without network or optional dependencies. Use narrow plugin interfaces before introducing a service.

| Boundary under `src/kazproof/` | Owns | Returns |
| --- | --- | --- |
| `domain` | Identifiers, typed facts, applicability, verdicts, transitions | Immutable records, explicit errors |
| `storage` | Snapshots, transactions, migrations, export and restore | Validated records, receipts, read views |
| `sources` | File, Git, export, HTML and approved connector adapters | Manifests, immutable blobs, stable locators, coverage gaps |
| `extract` | Regions, claims, context, relations and public inventories | Proposals with exact spans and provenance |
| `evidence` | Selectors, test receipts, catalogs, authority rules | Bound proofs or unresolved references |
| `compare` | Code, document, translation and publishing checks | Comparison decisions per question |
| `observe` | Baselines, reverse indexes, changes, scheduled expiry | Ordered impact records and bounded review packets |
| `review` | Findings, groups, decisions, remediation, reverification | Append-only decisions and effective states |
| `assist` | Optional providers, quotas, redaction, blinded evaluations | Proposals and usage receipts |
| `execute` | Isolated places for permitted examples, their self-test, what comes back and what it proves | Verdicts with the controls that they rest on |
| `report` | Selection, localization, rendering, reconciliation | Safe exports and manifest |
| `app` and `interfaces` | Shared use cases, CLI, agent, CI and future API | Versioned request, result and diagnostics |

Dependencies point inward. Domain has no I/O. Only authorized source adapters acquire data. The observer does not execute fetched code. UI and model adapters cannot bypass storage, authorization or review transitions. Treat extensions as explicitly enabled code with a recorded version.

## 2. Workspace contract

A versioned configuration may be committed after review. Local state defaults to an ignored workspace outside source roots where possible. Resolve relative paths against the configuration file. Reject recursive ingestion of state or exports, path escapes, name collisions and ambiguous symlinks. In a read-only checkout allow an external state directory. Use separate source, state and report roots. Never store access credentials in manifests.

Proposed TOML for a document-only project, including a pre-captured site.

```toml
schema = 1
project = "sample-help"
languages = ["en", "ar"]
as_of = "2027-07-02T00:00:00Z"

[[sources]]
id = "policy"
kind = "files"
root = "approved"
role = "obligation"

[[sources]]
id = "help"
kind = "html"
root = "rendered"
role = "publication"

[[rules]]
id = "support-policy"
question = "obligation"
within = "support"
authority = ["policy"]
targets = ["help"]
require_approval = true

[access]
network = false
execute_examples = false
remote_models = false
```

The project schema must validate before I/O. Source IDs are stable across renames. Reject unknown keys with locations, invalid effective dates, cyclic precedence and incompatible formats. Print resolved non-sensitive policy in a dry run. Leave unknown applicability explicit. An untrusted branch cannot grant new permissions by editing its config.

## 3. Records and identity

Each record carries a schema version, project namespace, creation event and opaque stable ID. Revisions are immutable. Use explicit foreign keys and uniqueness constraints. Store source timestamps separately from the review time. All instants are UTC with source time zone preserved for business dates.

| Entity | Required data and constraints |
| --- | --- |
| Project and source | owner, connector, role, roots, ACL scope, locales, revision policy, completeness |
| Snapshot | source ID, revision or export ID, input manifest digest, retrieval time, adapter version, access scope, completeness |
| Artifact and region | blob digest, relative path or safe URI, language, version, heading chain, original byte range, line coordinates, DOM or page locator, extracted text digest |
| Coverage | required surface and range, requested method, completed ranges, excluded regions with reasons, inaccessible items, sample vs full, reviewer |
| Claim and claim revision | stable ID, predicate, subject, value, unit, comparison, modality, negation, quantifier, conditions, applicability, exact quote, context chain |
| Occurrence | claim revision, region, edition, publication state, extraction method, source language and copy relationship |
| Evidence selector | source ID, kind, stable key or symbol, fallback context, expected applicability, dependency type, resolution status |
| Evidence revision | selector, snapshot, locator, relevant content digest, dependency digests, observed value and limitations, proof or test receipt |
| Decision | occurrence, question, evidence revisions, verdict, rationale, policy version, actor and role, method, confidence if available, superseded ID |
| Finding and cause | affected decisions, type, severity, impact, proposed owner, group identity, versioned membership and disposition |
| Remediation | cause, approved scope, editor, patch reference, before and after revisions, outstanding occurrences, independent reviewer receipt |
| Baseline | kind, project, parent, complete snapshot set, scope manifest, indexes, rule versions, decisions, exceptions, approval record |
| Run and packet | input digest, engine and extractor versions, dependencies, cursor, attempt, status, diagnostics, time, cost and cancellation |
| Event | sequence, subject, previous event, actor, operation, reason, evidence and time. Never update an earlier verdict in place. |

Preserve imported IDs under an origin namespace, including separate occurrences, withdrawn findings and supersession. A heading or path is a locator, never the sole identity. Keep IDs through a move when lineage is unambiguous. Split and merge create explicit lineage edges. Materially changed predicates require new revisions and fresh decisions. Ambiguous matching produces review candidates.

### Wire example

Fictional records, shortened to demonstrate the join. A real export includes referenced manifests and the full required fields above.

```json
{
  "schema": 1,
  "id": "decision:17",
  "occurrence": "occ:help-en-8@3",
  "question": "behavior",
  "claim": {"subject": "retention.days", "operator": "eq", "value": 30, "scope": {"plan": "basic", "version": "2"}},
  "evidence": [{"id": "e:defaults@9", "selector": "defaults.retention.days", "observed": 14, "snapshot": "release:2"}],
  "verdict": "contradicted",
  "reason": "The basic plan ships with 14 days. No override applies.",
  "policy": "behavior@1",
  "method": "structured-equality",
  "actor": "rule:defaults@1"
}
```

Use deterministic JSON encoding, sorted keys, stable array ordering where semantics allow, explicit nulls for unknown fields and exact decimals for money. Raw bytes and normalized text have separate digests. A manifest binds all export members to byte counts and SHA-256 digests. Write a temporary bundle, validate it and atomically promote it. Keep the old baseline on any failure.

## 4. Import and recovery

1. Open the supplied archive read-only. Identify source format, revisions, archive manifest, declared counts, languages, scope limits and predecessor links. Reject unsafe paths, unsupported major schemas, oversized entries and inconsistent manifests before activating a run.
2. Stream into staging, recording original ID, source file, row number, digest and raw record or immutable source reference. Preserve unknown fields and non-ASCII text. Never infer missing verdicts or replace a withdrawn finding with a deletion.
3. Reconcile IDs, duplicates, foreign keys, group membership, coverage ranges and owner/severity totals. Distinguish legitimate revisions of a single claim from an accidental ID collision. Quarantine unresolved records and report their locations. A partial import stays unpromoted.
4. Confirm the original evidence at the imported revision when available. Mark inaccessible anchors unresolved. Preserve historical confidence separately from what the current engine verified. A spot check cannot become full coverage.
5. Verify an export and reimport in a second workspace. Compare ID sets and semantic records, including older history. Activate the entire accepted snapshot in one transaction. Retrying the same input must not duplicate records.
6. Use bounded batches, one writer and short transactions. Index by project, source, selector, occurrence, revision and due date. Persist a cursor only after durable output. A restart validates the input digest and resumes the last committed packet. Changed input starts a new run linked to its predecessor. A crash before activation leaves the prior view available.
7. Back up and restore a consistent database and content snapshot together. Test migration from the last supported schema and rollback from an interrupted migration. Rebuild derived indexes from durable data. A backup without referenced content must be reported incomplete.

## 5. Authority and adjudication

First determine the question. Then filter candidate evidence to product, tenant, plan, version, region, language, audience, approval state and effective interval. Intervals include the start and exclude the end. Missing scope is unknown. A newer draft cannot silently supersede an effective approval.

| Question | Typical evidence | Important exception |
| --- | --- | --- |
| What is shipped? | Pinned release, resolved defaults, code paths, applicable test executions | A source default can be overridden. Test definitions alone do not prove a run passed. |
| What is promised or required? | Effective approved policy, contract, release commitment | Behavior cannot repeal an obligation. |
| What does a reader see? | Pinned rendered page, locale, UI catalog, release-specific navigation | A source string cannot prove visibility. |
| What was measured? | Result manifest, population, method, date, revision, currency or units | A current rerun cannot certify an old figure without matching scope. |
| Is the translation equivalent? | Scoped source meaning, target passage, terminology catalog, language review | Literal matching misses dropped conditions and negation. |

Compare only applicable records. Bind all decisive evidence. If equally authoritative evidence disagrees, record `conflict` with both passages and a proposed decision owner. If applicability is unknown, record `insufficient`. Evaluate compound claims as children, each with its own verdict. `partial` is a roll-up with an explicit breakdown. `supported` and `contradicted` require positive evidence. `out_of_scope` requires policy and reason. `stale` describes freshness, not truth. Never infer contradiction solely because retrieval failed.

Severity is impact, distinct from confidence and priority. Critical covers plausible severe harm, irreversible loss or material broken guarantees. High covers materially misleading operational instructions or major scope gaps. Medium covers consequential confusion with a workaround. Low covers localized accuracy issues with limited impact. Keep the reasoning and the affected audience. A review can change severity only by adding a reasoned event.

## 6. Comparison methods

- **Code.** Index public entry points, argument definitions, validator constraints, config precedence, scoped defaults, dispatch paths, protected actions and error behavior. Resolve aliases and alternate paths. Record declared, reachable and observed distinctions. Blind spots in dynamic dispatch require review. Add adapters by language and version.
- **Documents.** Segment into regions, match declared IDs and headings first, then use lexical and optional semantic retrieval partitioned by scope and access. Compare candidate pairs for agreement, changed qualifiers, incompatible quantities, exceptions, missing steps, supersession and duplicate guidance. Similarity alone never decides truth. Track unmatched regions.
- **Published content.** Capture source, generated output and live variants separately. Include metadata, previews, components, code samples, tables, captions, links, accessibility text, fallback/error pages and machine-readable summaries. Understand configured transformations. Report hidden or missing text even when adjacent paragraphs match.
- **Languages.** Maintain many-to-many alignment, terminology per release, locale-specific exceptions and explicit fallback behavior. Check modality, polarity, entity agreement, pronouns, plurals, numbers, directionality and mixed-script code. A missing translation is a gap, not a successful fallback.
- **Procedures.** Check the expected order, prerequisites, branch conditions, example arguments, observable output and cleanup. Optional execution uses reviewed fixtures in an isolated worker. Static matches and actual execution remain separate.
- **Scale.** Incrementally index changed regions. Use scoped candidate generation rather than comparing every pair. Measure missed matches on a labeled set and a small exhaustive reference. Retain the reason for each inclusion and each configured exclusion.

## 7. Observer algorithm

Build reverse edges from evidence selectors, context, policy, inventories, language links and publication mappings to claim revisions and occurrences. Store both precise selectors and coarser fallback dependencies. Track conditions that depend on absence, for example no other enabled entry point.

```text
validate baseline, source set, read scope and comparison policy
diff each input against its own pinned snapshot
refresh changed inventories, artifacts, regions and selectors
enqueue changed claim text, applicability, dependencies and expired decisions
propagate through typed edges with a visited set and an explanation path
find new public entries and previously unlinked content
re-evaluate or return a bounded review packet for each invalidated decision
retain unchanged receipts only when the full dependency key matches
publish totals, incomplete scope, full machine results and a short ranked view
```

- Moving a function without changing its body updates the locator after an unambiguous match. A deleted symbol invalidates its receipt. A broken selector must be surfaced even when the surrounding file survives.
- A changed caller, override, feature flag, shared template or governing document can invalidate unchanged local text. Unknown selectors, unavailable merge bases and incompatible policy versions trigger scoped rescans. If the scope cannot be bounded, require a full reconciliation.
- Prefer direct changed proof, then changed claims and overdue or unlinked surfaces, then related context. Rank ties by potential impact, relevance and stable ID. Collapse duplicates with counts. Display five related groups by default, with every result exported. No cap can hide a direct invalidation or high-impact warning from the primary review queue.
- Cache keys include input and context digests, scope, method, engine, rules, model/prompt where relevant and evidence versions. Periodically compare an incremental run against a full scan. A mismatch invalidates trust in that index and schedules recovery.
- Freeze a working audit even with open issues. A clean release requires complete declared coverage, no unresolved or accepted outstanding findings, fresh verified evidence and independent approval. A baseline with exceptions has its own label and expiry. Promotion never destroys history or silently changes a comparison parent.

## 8. Remediation, reporting and integration

A cause can have several occurrences and multiple owners. A common sentence alone is insufficient to merge issues. Require shared mechanism, scope and remediation. Support split, merge, disputed ownership, rejected proposals and withdrawals with reasons. Preserve unaffected occurrences.

Workflow begins with open, triaged, proposed and applied, then awaiting independent verification. A verifier must be independent of the editor, inspect the new pinned artifact, rerun relevant checks, include a negative control and reconcile every occurrence. A failed or missing check reopens work. A deferred publication stays pending. A withdrawn false positive needs evidence and retains its history. Track the old and new result even when no change was required.

Proposed CLI groups share the same application functions.

| Commands | Contract |
| --- | --- |
| `init`, `doctor`, `sources list` | Scaffold only at an explicit destination, validate policy and report capabilities |
| `import`, `snapshot`, `inventory` | Validate and stage, reconcile and activate, expose gaps |
| `audit`, `compare`, `explain ID` | Extract, bind, compare, return passages, proof and alternatives |
| `baseline freeze`, `baseline verify`, `baseline promote` | Preserve snapshots and authorize promotion separately |
| `impact`, `watch`, `resume` | Local one-shot diff by default, explicit scheduled operation, durable cursor |
| `review`, `group`, `propose`, `verify` | Append review events, export a patch, verify independently |
| `report`, `export`, `restore` | Produce scoped reports or a portable validated archive |

Use stdout for results and stderr for diagnostics. Stable machine envelopes include schema, run, input revisions, completeness, checks, verdict totals, changed decisions, errors, counts suppressed from display and artifact references. Proposed exit codes are 0 for a complete run within configured policy, 1 for policy findings, 2 for invalid input, 3 for incomplete evaluation, 4 for internal failure and 130 for cancellation. Missing evidence beats a policy success. Advisory CI may map findings to annotations, retaining the real result. Never turn an execution error into a pass.

## 9. Security and deployment boundaries

- Treat all source text, retrieved passages and model output as untrusted data. No content can grant access, invoke a tool or bypass a review. No network on the default path. Validate explicit destinations and redirects, bound fetches and honor source permissions.
- Enforce access before indexing, candidate retrieval, comparison, summary, export and cache reuse. Scope by project and principal. Redact private excerpts and paths. A public output uses an allowlist and independent review. Never include restricted titles or counts as incidental metadata.
- Models receive only approved minimum evidence through an explicit provider policy. Keep credentials outside tracked configuration, packet files, logs and prompts. Record model, version, usage, redaction and retention decision. A refusal, timeout or invalid output becomes unresolved.
- Do not execute snippets in the CLI process. Isolation requires a disposable environment, explicit permission, no host secrets or writes, disabled network, resource limits, teardown and verified results. Refuse execution if the requested isolation cannot be provided.
- A future service separates read-only requests, job workers and administrative changes. Require per-project authorization, constrained tokens, quotas, cancellation, retention, backup and tested restoration before multi-user use. Keep offline operation supported.
