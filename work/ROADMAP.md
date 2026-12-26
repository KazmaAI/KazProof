# Stage and task register

**PARKED since 26 December 2026 ([D073](../docs/DECISIONS.md)). Start no task, also if the register shows one as ready, until the owner says otherwise.**

This is the machine-readable work order. Run `python -B tools/work.py next` for live priorities. Each row is an independently resumable task. Dependencies are space-separated IDs in earlier rows. A dash means none. Keep the five columns, put new dependencies first and never reuse a retired ID. See [workflow](README.md), [plan](../docs/PLAN.md), [design](../docs/DESIGN.md) and [quality gates](../docs/QUALITY.md).

Each stage ends with an engineering exit and a separate independent acceptance ([D008](../docs/DECISIONS.md)). The builder performs the exit: it records the exact revision, scope, test results, residual risks and return path, and the next stage requires it. A failed exit opens corrective work before it can pass. The acceptance belongs to a reviewer who did not build the stage. It stays pending until that reviewer records a decision, and the final readiness decision requires every one of them. The ordered register is the default priority within a stage.

## S00 · Handoff foundation

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S00-01 | - | Product plan, engineering contracts, task workflow and durable history | Establish the repository and versioned documents | Tracker tests, link checks and an actionable next task in a clean checkout |

## S01 · Local foundation

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S01-01 | S00-01 | Installable local library and CLI skeleton | Create pyproject.toml, src/kazproof and a CLI smoke test for help, version and invalid arguments | Build a wheel and run the installed CLI outside the source tree, with no network or project changes |
| S01-02 | S01-01 | Project schema, policy, paths and doctor command | Translate the TOML example into typed records and diagnostics | Valid fixture resolves from another directory. Invalid keys, escaped roots and unapproved I/O fail before acquisition |
| S01-03 | S01-01 | Domain records and versioned wire schema | Specify IDs, occurrence lineage, evidence revisions, scopes and verdicts | English and Arabic round trips, invalid references and unsupported major versions tested |
| S01-04 | S01-02 S01-03 | Durable storage, event log, migrations and run cursor | Build an isolated SQLite store and immutable content directory | Forced cancellation, simultaneous writers, interrupted migration and restoration exercise the previous state |
| S01-05 | S01-04 | Foundation review | Install and initialize a temporary external workspace | Repeated init is safe, offline tests pass and no source or user configuration was mutated |
| S01-06 | S01-05 | Independent acceptance of S01 | A reviewer who did not build the stage checks out the commit named by S01-05 and repeats evidence/S01.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S02 · Inputs and reuse

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S02-01 | S01-05 | File and Git source manifests | Capture two revisions and a second local source with stable relative locations | Renames, ignored files, missing revision, binary input and partial reads are distinguishable |
| S02-02 | S02-01 | Versioned JSONL and CSV audit import | Build a synthetic archive with prior passes, withdrawals, duplicate text and limited checks | Original IDs, scope, metadata, group membership and superseded history reconcile by ID |
| S02-03 | S02-02 | Transactional import, export and resume | Stage an archive and interrupt at a packet boundary | Repeated import is idempotent. Reimport into a fresh workspace matches. Corrupt or incomplete input cannot activate |
| S02-04 | S02-01 | Hand-authored claim and selector manifest | Map one policy and one setting to two occurrences without historical data | A first-time user can create the same records as an import. Ambiguous locators are unresolved |
| S02-05 | S02-03 S02-04 | Ingestion review | Replay the two paths from untouched fixtures | Run the reconciliation matrix and record remaining fidelity limits. Keep private replay optional and external |
| S02-06 | S02-05 | Independent acceptance of S02 | A reviewer who did not build the stage checks out the commit named by S02-05 and repeats evidence/S02.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S03 · Evidence and baselines

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S03-01 | S02-05 | Region and selector resolver | Implement byte, heading, structured key and symbol anchors | Unrelated inserted lines preserve identity. Ambiguous moves and deleted keys invalidate binding |
| S03-02 | S03-01 | Scoped authority and decision engine | Model behavior, obligation and publication as separate questions | A current scoped policy beats a draft. Equal authorities conflict. Missing proof stays unknown |
| S03-03 | S03-02 | Reverse dependency indexes | Add selector, context, copy, time, inventory and scope edges | Every direct consumer has an explanation. Cyclic links terminate. Rebuilt indexes match |
| S03-04 | S03-03 | Immutable audit baseline and verification | Bind revision sets, policy, scope and decisions to a manifest | Repeated freeze is reproducible. Modified members fail validation. Open issues prevent clean promotion |
| S03-05 | S03-04 | Baseline review | Restore on a new path without the original cache | Verify manifest and deterministic decisions, including unresolved inherited evidence |
| S03-06 | S03-05 | Independent acceptance of S03 | A reviewer who did not build the stage checks out the commit named by S03-05 and repeats evidence/S03.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S04 · Observer milestone

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S04-01 | S03-05 | Scoped changes and selector invalidation | Compare two snapshots across code, policy and website | Distinguish comments, moves, changed values, deletions, new entries, changed scope and inaccessible sources |
| S04-02 | S04-01 | Impact propagation and ranking | Emit direct changes first, then priority gaps and related groups | Synthetic noise replay preserves every direct impact, limits related display and exports complete paths |
| S04-03 | S04-02 | Incremental recheck, expiry and reconciliation | Implement impact, one-shot watch and safe resume | Time alone triggers expiry. Lost base widens scope. Full and incremental decisions agree on replay |
| S04-04 | S04-03 | Minimal end-to-end operator experience | Provide an offline walkthrough and machine-readable impact results | Imported and native fixtures both produce a quiet unchanged run and correct changed-source reports |
| S04-05 | S04-04 | Observer review | Repeat the walkthrough from a clean checkout and compare to an exhaustive oracle | Zero missed seeded direct changes and reproducible receipts. Archive replay results are labeled by actual scope |
| S04-06 | S04-05 | Independent acceptance of S04 | A reviewer who did not build the stage checks out the commit named by S04-05 and repeats evidence/S04.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S05 · Claim extraction and document comparison

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S05-01 | S04-05 | Markdown, HTML, plain text and structured document parsers | Build fixture pages with frontmatter, code, tables, captions and fragments | Exact ranges survive normalization. Unsupported or malformed regions stay visible |
| S05-02 | S05-01 | Claim decomposition and review queue | Break a qualified sentence into linked assertions, retaining scope | Negation, shared exceptions, sequence and modality survive. All regions have a disposition |
| S05-03 | S05-02 | Collection matching and conflict checks | Match approved sources to a dated public export using scoped retrieval | Conflicts, duplicates, missing steps, edition differences and unknown matches reconcile to a labeled set |
| S05-04 | S05-02 | Quantities, prices, dates and benchmark evidence | Bind units, revisions, effective dates and populations | Stale figures, currency changes and absent denominators are detected without equating incompatible scopes |
| S05-05 | S05-03 S05-04 | Document-only review | Run the policy change scenario without Git or models | A scheduled change triggers only applicable comparisons. Missing evidence remains actionable |
| S05-06 | S05-05 | Independent acceptance of S05 | A reviewer who did not build the stage checks out the commit named by S05-05 and repeats evidence/S05.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S06 · Code, sites and languages

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S06-01 | S05-05 | Python, configuration and CLI fact adapters | Resolve declared options, precedence and execution paths in fixtures | Wrong argument meaning and conditional defaults fail even with valid option names |
| S06-02 | S06-01 | Public inventory, reverse coverage and obligations | Compare registry and test receipts against guides and policy | New public option with zero claims is detected. A failed product obligation cannot be hidden by editing a guide |
| S06-03 | S05-05 | Source and rendered site mapping | Ingest prebuilt pages, locale maps and explicit transformations | Detect deleted sections, stale generated strings, missing ports, metadata, errors and alternate views |
| S06-04 | S06-03 | Multilingual alignment and catalogs | Build paired English and Arabic fixtures plus an unpaired locale | Negation, terminology, grammatical agreement, plural, fallback and scope checks retain per-language evidence |
| S06-05 | S06-03 | Opt-in live snapshots | Add a bounded, permission-aware capture adapter against local fixtures | Redirect, inaccessible rendering, changed permissions and partial sampling cannot appear as complete coverage |
| S06-06 | S06-02 S06-04 S06-05 | Cross-surface review | Execute the retention and missing-warning scenarios | Each current occurrence, old edition and publication has its expected disposition and owner |
| S06-07 | S06-06 | Independent acceptance of S06 | A reviewer who did not build the stage checks out the commit named by S06-06 and repeats evidence/S06.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S07 · Reports people can act on

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S07-01 | S06-06 | Versioned report view and machine exports | Build a single projection for JSON, JSONL and CSV | Totals reconcile by scope, cause, ownership, severity and occurrence. Withdrawals remain distinct |
| S07-02 | S07-01 | Brief and detailed HTML and Markdown | Render both levels in English and Arabic from one snapshot | Every count drills down to evidence, including unknowns. Mixed direction, offline links and layout are reviewed |
| S07-03 | S07-02 | Sharing policy, PDF, XLSX and SARIF | Implement explicit selection before rendering and safe output sinks | No restricted fields, active markup or spreadsheet formulas escape. Schemas, links and PDF pagination pass |
| S07-04 | S07-03 | Report review | Reproduce all outputs from a restored snapshot | Cross-format parity for included rows and audience scope. A public-safe export passes disclosure review |
| S07-05 | S07-04 | Independent acceptance of S07 | A reviewer who did not build the stage checks out the commit named by S07-04 and repeats evidence/S07.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S08 · Remediation and verified baseline

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S08-01 | S07-04 | Cause grouping, triage, disputes and ownership | Group a shared cause across copies and preserve distinct conditions | Merge, split and withdrawal leave all prior IDs and counts recoverable |
| S08-02 | S08-01 | Patch proposals and generated references | Produce a dry-run diff with before and after references | No implicit edits. Generated tables reproduce from their authority and retain provenance |
| S08-03 | S08-02 | Independent fix verification | Record editor, verifier, revisions, tests and every affected occurrence | Self-approval, missing publication and failed controls cannot close a group. Regression reopens it |
| S08-04 | S08-03 | Promotion, exception and rollback rules | Implement clean, provisional and exception-bearing views | Missing scope or outstanding exceptions block a clean label. A superseded baseline remains reproducible |
| S08-05 | S08-04 | Remediation review | Replay the journey from imported backlog to verified fixture release | Closure evidence accounts for all copies. Rollback preserves the audit and every review decision |
| S08-06 | S08-05 | Independent acceptance of S08 | A reviewer who did not build the stage checks out the commit named by S08-05 and repeats evidence/S08.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S09 · Optional model assistance and execution

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S09-01 | S08-05 | Provider-neutral contracts and budgets | Implement local stub, redaction, usage receipts and spend ceilings | No off-device data by default. Refusal, quota, injection-like prose and invalid output yield review work |
| S09-02 | S09-01 | Assisted extraction and second review | Verify cited passages and compare structured proposals against rules | Unsupported citations are rejected and material disputes escalate. Provider loss preserves deterministic work |
| S09-03 | S09-02 | Blinded 50-case evaluation | Lock independent labels before running the model under test | Publish internal per-slice errors, evidence quality, cost and a bounded decision on permitted roles |
| S09-04 | S08-05 | Optional isolated example runner | Define disposable fixtures and explicit execution permission | A safe example and negative control pass. Missing isolation refuses execution. Cleanup is demonstrated |
| S09-05 | S09-03 S09-04 | Assistance review | Reproduce the audit with assistance disabled and enabled | Baseline functions remain offline. Any enabled capability has receipts, limits and documented exclusions |
| S09-06 | S09-03 | Measured pilot with an approved provider | Obtain the owner decision P03, then freeze independently made labels and run the 50 cases once | Raw denominators, per-slice errors, cost and a bounded role decision. A simulated provider never satisfies this task |
| S09-07 | S09-05 | Independent acceptance of S09 | A reviewer who did not build the stage checks out the commit named by S09-05 and repeats evidence/S09.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S10 · Agent and developer integrations

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S10-01 | S09-05 | Portable agent skill and read-only MCP interface | Wrap impact, explain and bounded next-packet requests | Agent responses equal CLI results and retain scope. No implicit edit, closure, network or publication |
| S10-02 | S09-05 | PR and local change checks | Add opt-in advisory integration with a trusted base policy | Fork, missing base, duplicate notification, cancellation and stale head controls pass on fixtures |
| S10-03 | S10-02 | Policy gates and release comparisons | Configure explicit thresholds for newly introduced findings | Existing debt remains visible. Errors are distinguishable from policy results. Disable path is documented |
| S10-04 | S10-01 S10-03 | Integration review | Replay the same revision through CLI, agent and CI | Identical IDs and priorities, bounded comments, no duplicated findings or unauthorized actions |
| S10-05 | S10-04 | Independent acceptance of S10 | A reviewer who did not build the stage checks out the commit named by S10-04 and repeats evidence/S10.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S11 · Large knowledge collections

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S11-01 | S10-04 | Rich input adapters | Ingest PDF, office, OCR and API schemas with extraction receipts | Pages, tables, confidence and failures are traceable to exact source regions |
| S11-02 | S10-04 | Connector SDK and synchronization | Implement versioned, paged, scoped deltas with tombstones and retry cursors | Duplicate events, partial sync, revoked reads and delayed updates cannot leak or falsely delete data |
| S11-03 | S11-02 | Access-scoped jobs, review inbox and dashboard | Expose local summary, owner queues, history and optional service boundaries | Cross-principal and stale-cache tests cover counts, excerpts, exports, job cancellation and retention |
| S11-04 | S11-01 S11-03 | Capacity and recovery trial | Generate the documented multi-collection workload and simulate restarts | Record time, memory, storage, queue depth, retrieval recall and full-versus-incremental parity |
| S11-05 | S11-04 | Operations review | Run restore, permission revocation and scheduled expiry exercises | Document supported capacity and unresolved operational limits without extrapolation |
| S11-07 | S11-02 | Folders outside of the project | Let a source lie anywhere, with a place that only the operator names | A project file cannot name such a folder, the folder is only read, its path is stored nowhere, and overlaps with the state or other sources are refused |
| S11-06 | S11-05 S11-07 | Independent acceptance of S11 | A reviewer who did not build the stage checks out the commit named by S11-05 and repeats evidence/S11.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |

## S12 · Release readiness

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S12-01 | S11-05 | Reproducible public-safe sample and guides | Build a fictional bilingual example with two revisions, expected outputs and corrections | A new operator reproduces the full journey without private data, accounts or a conversation |
| S12-02 | S12-01 | Packaging and release engineering | Verify artifacts, dependencies, provenance, contents and the disclosure checklist | Clean install, upgrade, uninstall, rollback and archive restoration tested. Every open owner decision is listed with its safe default |
| S12-04 | S12-02 | Owner decisions for distribution | Present P01, P04 and P06 with the prepared options | License, name clearance, channels, supported versions, disclosure contact and rollback owner are recorded as owner-confirmed decisions |
| S12-03 | S12-02 S12-04 S09-06 S01-06 S02-06 S03-06 S04-06 S05-06 S06-07 S07-05 S08-06 S09-07 S10-05 S11-06 | Final readiness decision | Obtain independent release review and record the owner's explicit scope decision | Record go or hold with evidence, artifact digests, known limitations and recovery steps. Publishing requires separate authorization |

## S13 · Window

| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S13-01 | S12-02 | Window of this computer | Serve one page to the own browser, with a key for each start and one worker for long work | Requests from other pages, other hosts and without the key get nothing. Work shows progress, stops as Ctrl+C does, and its result is the one of the console |
| S13-02 | S13-01 | Start, new check and needed parts | Build the first journey without a terminal, and the page that finds missing programs | A person starts a check by clicks. Looking changes nothing. Only programs of a fixed list are installed, after a click that shows the command |
| S13-03 | S13-01 | Results and review | Show the last check, documents and waiting problems, and record answers | Every answer leaves the same record as the console command. Gaps stay visible, and text of documents never becomes part of the page |
| S13-04 | S13-03 | Corrections, approved states and care | Show each correction with its next step, approved states, backups and runs | Rules on who may approve or verify hold in the window. Dangerous steps say what changes before the click |
| S13-05 | S13-01 | Reports and settings of a project | Offer each report, and edit words, sources and limits without losing a comment | A file that does not load is never written. A preview runs nothing. No project gives itself a permission |
| S13-06 | S13-01 | Program for Windows | Set up, open in an own window and remove without a terminal | Setup, update, failure in the middle and removal tested without touching projects. The same revision gives the same file |
| S13-07 | S13-02 S13-04 S13-05 S13-06 | Trial and attack of the window | Let newcomers and attackers use it in both languages, and test it on every supported system | Findings are corrected with tests, open limits are written down, and the guide was followed step by step |
| S13-09 | S13-01 | Prompts for an agent | Compose one text that asks an agent to install KazProof and one that asks it to check documents, from fixed sentences and from paths that the person chose | A new agent followed both texts to the end. Nothing out of a project, a document or an archive becomes a sentence. Every command that records a decision of a person refuses the name of the agent |
| S13-10 | S13-03 S13-09 | AI judge | Let an AI judge every place that the rules found, on in every project and with a switch, through an AI program of this computer or through an agent | Every answer quotes words that stand in the named file. A person overrules each one, and no answer of a person is replaced. Measured with invented cases whose answer sheet the model did not see. Nothing is sent before a person agreed |
| S13-11 | S13-10 | One sentence to an agent, old findings and guides | Teach the agents of an account with one command or button, show what the judge says about the findings of an earlier audit, and rewrite the start page for users | An agent did a whole check after one message. An update replaces only files that KazProof wrote. An old finding shows an answer only about its own sentence or the one that took its place |
| S13-12 | S13-11 | Guides in Arabic | Write every guide for users in Arabic too, with the list of commands, and correct what the translation finds in the program | A test fails if a guide has no Arabic page or if the two differ in headings, lines, code, links or numbers. Each defect found on the way has a test that fails without its correction |
| S13-08 | S13-07 S13-09 S13-10 S13-11 S13-12 | Independent acceptance of S13 | A reviewer who did not build the stage checks out the commit named by S13-07 and repeats evidence/S13.md | Reviewer identity, revision, scope, own negative controls, findings and an accept or reject decision |
