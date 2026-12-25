# Verification and release plan

This is a test design. No product results are claimed. Initial thresholds are development targets and must be replaced or reaffirmed using measured results. Keep development task receipts separate from audit findings.

## Minimum evidence for each change

Record task and revision, environment, exact command or review procedure, fixtures and expected result, observed result, failed attempts, limitations and next step. Capture timing and resource use for new gates. Include one example that should pass and a nearby case that must fail. On a regression demonstrate the old failure first. Run deterministic tests offline on temporary workspaces with fixed inputs, fake clocks and stubbed connectors. Retain a safe path to reproduce the result.

Review stage exits at their pinned commits. For closure, release readiness and blinded labels, use a separate reviewer who did not produce the proposed result. Record reviewer identity, scope and decision. When independent review is unavailable, record a block. A model grading its own output does not satisfy independence.

## Reference workspace to build

Build a fictional support product called Sample Help in `tests/fixtures/`. No real customer, company data or inherited numeric results belong in fixtures. Keep a human-readable manifest of expected IDs, dependencies, scopes and outcomes independent of the engine.

| Change | Expected behavior | Negative control |
| --- | --- | --- |
| v1 retention default 30 days becomes 14 in v2 | Current basic plan occurrences invalidated | Pinned v1 stays valid |
| Override leaves enterprise at 30 | Check resolved precedence and scoped rule | Do not report a blanket change |
| Published obligation remains 30 for a plan with changed behavior | Product review alongside any documentation work | Editing a guide cannot close it |
| Approved policy takes effect at midnight | Due-date run catches it without a commit | A newer unapproved draft stays out |
| Clause drops “only when online” | Weaker condition is reported separately | Equivalent rewording stays valid |
| English “administrators only” becomes Arabic “all users” | A localized scope conflict is recorded | Equivalent Arabic reordering passes |
| Arabic UI label, numeral or feminine pronoun changes | Compare correct release catalog and entity rules | A different grammatical subject stays valid |
| Site template removes a warning or changes an image description | Published evidence differs from source | Exempt deliberate omission only with scoped policy |
| CLI argument exists but parameter meaning changes | Example needs review with the changed selector | A comment-only edit leaves behavior unaffected |
| Test count, price or benchmark loses its revision | Mark proof insufficient | A pinned historical measure retains its historical scope |
| Same sentence appears in 30 pages | Preserve all 30 occurrences and show one shared cause where justified | Similar wording with a different fix remains separate |
| One source is inaccessible or partially synchronized | Incomplete coverage with retry cursor | No false deletion or clean state |
| Symbol moves, is removed, or splits | Preserve identity only for a confident move | A deleted selector cannot continue as supported |
| New setting has no inbound links | Reverse coverage opens a gap | Internal-only control remains excluded by rule |
| Provider invents a quote or refuses | Reject the quote or mark unresolved, preserve deterministic results | Exact cited text still requires applicable scope |

## Import qualification

Create a small fixture with old and new passes, inherited claims, two source revisions, multiple occurrences, withdrawals, changed verdicts, limited samples, sibling locales and evidence paths. Compare input and output manifests, original IDs, field values, references, status totals, group incidence and raw record preservation. Verify both a rollback and a second import. A missing file, broken row, illegal path or unresolved foreign key must produce a targeted diagnostic and no new active snapshot.

An owner-authorized private trial runs on a read-only copy outside Git. Use that archive's own final manifest and declared totals. Record only a permitted, non-identifying receipt here. Check every ID and reference mechanically, then sample inherited proof independently. If the adapter cannot interpret a field, preserve it and describe the gap. Never expose raw archive rows in reports intended for publication. No private fixture may be required for a contributor to run the suite.

## Observer qualification

1. Freeze each fictional base and produce a complete reference result for each target revision.
2. Replay isolated edits and combinations, including history divergence, renames, new defaults, changed parent headings, policy selection, permissions, site transforms and clock-only changes.
3. Compare effective verdicts, evidence keys, direct impacts and unexplained deltas with the reference. Record retrieval misses separately from judgment errors. Require zero missed seeded direct changes and no unexplained semantic differences before trusting incremental reuse.
4. Include a noisy synthetic diff with dozens of direct impacts and at least a thousand loosely related references. Every direct impact must remain reachable from the opening view. Initially show at most five related groups plus totals and the full export.
5. Force an incomplete manifest, stale source, policy change, interrupted write, corrupt index and mismatched restore. Each case must widen review or pause with a reason. A no-op rerun produces no duplicate incidents.
6. Use an independent oracle for a subset. Comparing two paths that share the same resolver cannot catch every defect. Inspect changed, unchanged and excluded claims.

## Blinded pilot for optional models

Start with 50 independently labeled cases. Freeze prompts, evidence snapshots, evaluation rules and expected outcomes before showing any candidate model the inputs. Hold expected decisions, historical findings, filenames encoding labels and other answers out of packets. Shuffle IDs. Use identical evidence and budgets for comparisons. Separate near duplicates by cause between development and evaluation.

| Slice | Cases | What to challenge |
| --- | ---: | --- |
| Accurate claims | 10 | Unnecessary warnings and valid historical scope |
| Incorrect or stale claims | 10 | Wrong defaults, prices, flags and measurements |
| Conditional promises | 10 | Exceptions, precedence and alternate paths |
| English and Arabic | 10 | Equivalent wording, lost obligations and UI vocabulary |
| Complex product obligations | 10 | Cross-source evidence, high impact, unknown or conflicting authority |

Include both outcomes in the last three slices and at least one insufficient-evidence case. Preserve original labels and adjudicate disputes independently. Count abstentions and invalid outputs in the denominator. Track exact verdict accuracy, false positives, false negatives, per-slice errors, grounded citations, missed high-impact cases, latency, total input/output volume, retries and cost per accepted case.

Proposed pilot floor for assisted triage is 45 of 50 correct verdicts, at least 95% valid applicable citations, 50 of 50 schema-valid final responses, no fabricated evidence and no missed critical case. Report raw denominators, including missing citations. A zero denominator cannot pass. The pilot is too small to authorize unattended closure. Escalate consequential judgments to a stronger independent reviewer. Recalibrate on new held-out cases after model or prompt changes. Stubs can prove plumbing and never substitute for a measured pilot.

## Report acceptance

Use one permission-filtered projection per audience. Brief reports fit on one primary screen or page where feasible. Include revision set, scope and limitations, new and resolved causes, outstanding severity and owner totals, changes since baseline, material unknowns and the next decisions. Detailed reports include exact passages, questions, observed evidence, locators, old and new values, affected copies, priority, suggested owner, remediation prerequisites and review history. The machine export retains all authorized IDs, raw status and lineage.

Test an empty result, thousands of findings, multilingual text, long links, escaped markup, formula-like cells and missing fonts. Compare totals across HTML, Markdown, CSV, JSON, PDF and spreadsheet views under identical filters. State any excluded categories in SARIF. Check UTF-8, RTL flow, copyable commands, keyboard navigation, printable page breaks and offline operation. Select public examples explicitly. Recompute counts after redaction to prevent disclosure.

## Capacity and resilience

Proposed reproducible workloads are a 20-page smoke set, 1,000-page project, 150,000-claim import, then 50,000 internal documents paired with 5,000 published pages. Generate deterministically with stated hardware, fan-out, file sizes, edits, seeds and cache state. Repeat cold and warm runs, reporting median and p95 with trial count. Measure elapsed time, peak memory, storage, I/O, retrieval recall, retries and estimated operator effort. Establish budgets from measurements on supported runners. Do not advertise intended capacity as demonstrated performance.

Exercise cancellation at each durable boundary, simultaneous starts, job lease loss, deletion, access revocation, delayed events, broken output and restoration to a new root. Verify no unauthorized excerpts or counts, no repeated external action and no lost committed decisions. Review the before and after state of every protected input.

## The guides of KazProof

KazProof checks its own guides. `kazproof.toml` in this repository names the code as the authority and every page for users as a publication, and `tests/test_own_guides.py` audits a copy of both together with a page that has three planted mistakes. The test fails if any other page contradicts the program, if a public command, option or argument stands in no guide, if a planted mistake is not found, or if a number that a guide promises is not the one in the code.

[Every command](COMMANDS.md) is written from the program. After a change of the command line run:

```sh
python -B tools/commands.py
```

It writes the page in both languages. The Arabic sentences stand in `tools/commands.ar.json`, one for each sentence that the program prints. The tool names each sentence that has none and then writes nothing.

Every guide for users has an Arabic page beside it, `NAME.ar.md`. `tests/test_guide_pairs.py` fails if one is missing, or if the two differ in their headings, lines, code blocks, words in code, link targets or numbers. A change of one page therefore needs the same change in the other. The five pages for builders stay in English: the plan, this page, the decisions, the design and the page on development. After a change of the example with a product that changes, `python -B tests/test_walkthrough.py --write` writes the output into both pages.

The pairs are not declared in `kazproof.toml`. A trial with them gave 180 differences between the two languages, and none was a wrong translation: links to the other language, names of commands that stay as they are, and sentences that say the same in another way. No test compares what the sentences mean, and no Arabic reader has approved the pages yet.

To look at the state yourself, run `kazproof init`, `snapshot`, `extract` and `audit` with `kazproof.toml` and a `--state-dir` outside of this repository. Many statements wait for a person there, because no rule can decide what a sentence about behavior means.

## Build and check a release

```sh
python -B tools/release.py
```

This builds a release from the last commit in a temporary folder and tries it the way a stranger would. It needs Git, and pip 23 and setuptools 77 or later on this computer. It opens no connection and publishes nothing.

| Check | Passes if |
| --- | --- |
| build, same bytes again | Only committed files are used, and a second build gives the same bytes |
| checksums, origin | `SHA256SUMS` and `release.json` fit the files, and every file is the one of the commit |
| package | It holds only files of KazProof, imports only the standard library, requires no package, and carries the mark that makes a public index refuse it |
| setup for Windows | It begins with the script of this version, holds the package of this release, and nothing else that runs but files of that package |
| guides | They hold only pages and samples, and every link leads to a place in them |
| private texts | No keys, addresses, personal paths, internal hosts or names of authors, users or computers |
| installation, first guide | The lines of [Your first audit](FIRST-STEPS.md) install it into an environment of its own, and every command there gives the output of the page |
| restoration | A backup into a lost workspace and an exchange file into another project give the same answer |
| upgrade and return | A workspace of the previous version is upgraded. The older program refuses the newer data and goes on with the backup |
| removal | Nothing is left behind, and the project and its history stay |

`python -B tools/release.py build --output FOLDER` writes the five files of a release: the package, the setup for Windows, the guides with their samples, `release.json` with the commit, and `SHA256SUMS`. `python -B tools/setup_file.py --output FOLDER` writes only the setup for Windows and its checksum. `python -B tools/icon.py` draws its icon after a change of the mark. `python -B tools/release.py check FOLDER --previous OLDER` repeats the checks on another computer, without Git or setuptools.

## Release checklist

- [ ] All release-scope tasks and stage reviews have traceable outcomes. Blocked or deferred capabilities are excluded and explained.
- [ ] Fresh install, example, upgrade, rollback and uninstall pass on declared operating systems and supported Python versions. At minimum exercise Windows and Linux before claiming portability.
- [ ] Document formats, CLI contracts, error codes, permissions and known limitations match measured behavior. Run the tool against its own documentation and independently inspect key promises.
- [ ] Reproduce the release artifact from a clean, pinned build. Inspect dependencies, notices, provenance, package contents and installed entry points.
- [ ] Verify archives and reports against the allowlist. Exclude private datasets, identifiers, links, logs, local state and unapproved examples. Record reviewer and result.
- [ ] Record the owner’s license, distribution, supported versions, disclosure contact, release scope and rollback decisions. Do not infer permission from a passing test.
- [ ] Keep a separate, explicit approval for public distribution. Record artifact digests, destination and post-release verification after any authorized release.
