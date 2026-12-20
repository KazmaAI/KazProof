# KazProof product and delivery plan

This document defines the product. [The register](../work/ROADMAP.md) divides it into testable tasks. [Design](DESIGN.md) defines contracts. [Quality](QUALITY.md) defines how to challenge the results. [Decisions](DECISIONS.md) separates initial engineering choices from approvals still required. These are forward-looking specifications.

## 1. The decision a reviewer needs

When a source changes, answer five questions in order.

1. What changed, in which revision, for whom and from when?
2. Which promises, procedures, examples or obligations could this affect?
3. What still holds, what conflicts, and what evidence is missing?
4. Which underlying causes explain the affected occurrences, and who decides how to resolve them?
5. Can a second reviewer reproduce the result and verify every affected surface after the correction?

A warning must lead to a place to inspect and a decision to make. Every supported verdict needs inspectable evidence. Silence must distinguish unchanged, unsupported, skipped, inaccessible and never inspected content.

## 2. Who uses it

| User | Starting material | Useful outcome |
| --- | --- | --- |
| Solo maintainer | Git checkout and a documentation site | A small list of claims to review before merging |
| Technical writer | Two document collections and a glossary | Conflicting passages with applicable versions, audiences and suggested owners |
| Support or policy team | Approved policy history, internal answers and published pages | Advice that has gone stale, with effective dates and the correct governing passage |
| Release lead | Product builds, test results and translated guides | Evidence that the release describes shipped behavior in all supported locales |
| Reviewer | Prior report, proposed fix, pinned revisions | Independent reproduction, residual exceptions and a recorded disposition |
| Agent | Local workspace or explicitly authorized snapshot | Bounded, resumable work packets with stable IDs and no implicit write access |

The open-source goal is a useful local engine, CLI, file formats, exporters, example workspace, skill and automation without a mandatory account or model. Hosted features, pricing and licensing are separate decisions.

## 3. Scenarios that drive acceptance

### A. Behavior and promises

A guide promises a 30-day retention period. The default changes to 14 days. A policy still requires 30 days for one regulated plan. The code adapter identifies the changed default, its override order and the plans affected. One comparison flags stale general documentation. Another flags a potential product obligation for the regulated plan. Preserve both. Changing the policy text must never silently resolve a product defect.

### B. Document to document, with no code

An approved internal support policy takes effect on 1 July. Public help articles, training guides and archived editions contain older advice. Import a dated document export and the published snapshot. Map eligible documents by product, audience, jurisdiction, version and effective interval. Keep older editions valid in their own context. Show before-and-after passages and expiry dates. If two current approvals disagree, route to the policy owner. A scheduled run must revisit the effective date even when no file changes.

### C. Translations and publishing

An English source qualifies a feature with “only for administrators.” A translation loses the qualifier and a site component removes the warning on small screens. Compare source to translation, source to rendered page, and rendered page to its localized counterpart. Capture the build, selected locale, viewport and extraction scope. A successful source check cannot clear the published warning. Distinguish a deliberate omission from an undocumented one.

### D. Reuse an existing audit

An owner has a large, private archive with stable IDs, historical corrections, multiple passes, translated pages, limited live checks and duplicate occurrences. Read a copy through an adapter. Preserve every original byte or a verified reference to the pinned source. Reconcile totals and individual identities. Keep prior assessments attributed to the earlier run. Start observation immediately using an audit snapshot. Recheck doubtful inherited evidence before treating it as current proof. No bulk re-audit solely because the storage format changed.

### E. A new feature with no existing claim

A new public option appears in a registry. No existing text points to it. Reverse coverage compares the public inventory with documented obligations and produces a missing-documentation candidate. An internal-only option stays out of scope with a recorded reason. Missing links are a coverage problem even if every existing sentence is correct.

## 4. What ships in which order

| Milestone | Stages | Review demonstration |
| --- | --- | --- |
| Foundation | S00–S01 | A clean clone can resume an interrupted task. A local workspace records immutable inputs and versions. |
| Working observer | S02–S04 | Import an audit or create hand-linked claims from scratch. A changed source identifies exact consumers, including copies. A no-change run is quiet. |
| Useful audit | S05–S07 | Check both documents and code, rendered output, languages, numbers and obligations. Export a concise summary and a drill-down. |
| Verified remediation | S08 | Group repeated causes, adjudicate ownership, check fixes independently and promote a clean baseline. |
| Assisted and integrated use | S09–S10 | Optional models pass a blinded trial. An agent and a PR can request the same bounded analysis as the CLI. |
| Organization scale | S11 | Authorized collections, incremental refresh, recoverable jobs, organization reports and measured capacity. |
| Public release | S12 | Reproduce a complete synthetic example, package and install offline, pass disclosure review and obtain explicit publication approval. |

Build a usable path through the system in each stage. A first-time user must be able to run S04 from a small hand-authored manifest. A mature organization can begin with the import adapter. Both paths share the same observer.

## 5. Capabilities and boundaries

### Intake and provenance

- Accept explicitly selected roots, file manifests, Git revisions, exported knowledge bases and offline site captures. Separate snapshot identity from retrieval time. Record unsupported formats and permission failures.
- Begin with Markdown, plain text, HTML and structured data. Add API schemas, manuals, PDF, office documents and scanned pages behind adapters with fidelity tests. Preserve headings, tables, footnotes, frontmatter, alt text, redirects, linked assets and generated fragments.
- For remote inputs prefer a versioned export. Later connectors support pagination, rate budgets, retry checkpoints, deletions, visibility changes and full reconciliation. A partial sync cannot infer deletion from absence.
- Every adapter states what it can inspect and what cannot be reconstructed. For a PDF keep page and region references. For a dynamic page keep the exact rendered variant and a safe capture identifier.

### Understanding documentation

- Split independent assertions, preserve shared conditions, quantifiers, negation, exclusions, modality, examples and claim boundaries. Record implied prerequisites and order-sensitive steps separately. A heading can provide necessary scope.
- Track dates, amounts, currencies, units, versions, pricing tiers, defaults, override precedence, flags, argument semantics, UI navigation, messages, permissions and operational guarantees.
- Keep non-checkable prose with a disposition. A compact narrative entry may cover multiple spans only when every independently testable assertion keeps an addressable child. Do not turn counts into an extraction quota.
- Preserve exact duplicates by occurrence. Reuse proof only when text, scope, context, source versions and policy match. Cross-language equivalents need their own semantic and terminology checks.

### Evidence and judgment

- Prefer deterministic comparisons for structured facts. Use review and optional model assistance for open prose or complex behavior. Evidence quality and claim correctness are separate attributes.
- Record support, contradiction, partial support, unresolved conflict, insufficient proof and out-of-scope reasons. Reviewers can contest decisions without erasing them. Show missing proof as work.
- Apply project-defined authority rules by question and scope. A guide, a release binary and a governing policy may each be authoritative for a different question. No global “newest wins.”
- Provide reverse coverage, examples as isolated tests, and eventually generated references with provenance and reproducible diffs. No undocumented commands run in the default path.

### Observe, prioritize, resolve

- Freeze immutable source snapshots, comparison rules, claim revisions, evidence links, review decisions and scope. Distinguish imported history, working audit, accepted exceptions and verified clean releases.
- Directly changed evidence appears first, followed by changed claims, missing coverage and time-triggered work. Explain each dependency path. Collapse related material by cause and cap only its initial display.
- Track occurrence, root cause and remediation separately. Product, documentation, publication, translation and policy owners can share one cause. Preserve a split or merge history with individual dispositions.
- Suggest corrections in a separate reviewable patch. An agent cannot close its own work by changing the claim, lowering severity or resetting a baseline. Recheck after deployment when a published surface matters.

### Interfaces and exports

- One engine supplies CLI, machine output, a read-only agent skill, editor or pre-commit integration, MCP, CI and optional dashboard. Keep configuration and exit codes consistent across entry points.
- Provide a short decision report, a detailed engineering report and a full evidence export. Support English and Arabic from the first rendered report, including RTL layout, precise catalog terms and accessible formatting.
- Use local HTML and Markdown first, then JSON/JSONL, CSV, XLSX, PDF and SARIF as appropriate. Export only approved data. A shareable sample is a separate artifact with its own selection manifest and review.
- CI begins in advisory mode. Blocking, automated comments, uploads, background crawls and changes to a target project require explicit policy. A team can use local reports indefinitely.

## 6. A complete worked outcome

For a fictional workspace, the current guide and two translations describe 30 days. A released configuration changes to 14. An older edition is unchanged. A support policy mandates 30 days for one plan.

| Evidence | Outcome | Next action |
| --- | --- | --- |
| Current default changed | Three current occurrences, one likely docs cause | Verify the per-plan scope and correct applicable passages |
| Old edition remains pinned | No new incident | Preserve its original evidence |
| Policy and behavior disagree on a plan | One product investigation | Obtain the plan-specific execution trace and owner ruling |
| Published translation could not be fetched | Coverage incomplete | Retry that surface without rerunning the entire corpus |

A summary should state the number of causes, affected occurrences, uncertain surfaces and decisions needed. The detailed report must permit navigation from each count to the relevant passages and evidence. A release cannot be called clean while the required published translation is unverified.

## 7. Operating principles and success measures

- Default to read-only local evaluation. User input stays local unless an explicit outbound policy names the destination, allowed fields and budget.
- Optimize for missed material changes and reviewer usefulness. Record precision, recall, missing-evidence rate, stale-reference rate, review time, false alarms per change, direct vs related volume and uncovered scope.
- A changed line is a reason to re-evaluate. It does not automatically prove a statement false. A skipped check never proves anything.
- Schedule reconciliation of selectors and new sources even after successful incremental runs. Cache hits require matching dependencies and rules.
- Keep the product independent of the original archive, paths, accounts, provider, implementation language of the inspected code and hosting vendor. All build and test steps must run on public-safe synthetic inputs.
- Defer bulk rewriting, unattended publication and a hosted multi-tenant deployment until their respective controls and approvals exist. The first release must be useful to someone with two folders and a terminal.

The register defines stage exits and sequencing. If a product decision changes, add a decision with rationale and affected task IDs, then update the plan, tests and register together.
