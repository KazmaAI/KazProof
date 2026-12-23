# Resume after the portable foundation

This is a checkpoint guide for S01-01, not a live status page. For current status use [the task tracker](README.md). Use a full Git checkout. Check fetched branches even if the default branch still shows an earlier task.

## Paste into a fresh agent session

> Continue KazProof in this repository. Follow AGENTS.md and work/README.md. Read work/FOUNDATION.md and docs/PREVIEW.md. Fetch and inspect unmerged branches, then check the history of S01-01. If the implementation is still on codex/s01-01-cli, use that reviewed checkpoint as your base and preserve its commits. Run the tracker, the offline tests and the wheel check. Resume any unfinished attempt first. If the foundation is complete, begin the first dependency-ready task, normally S01-02. Preserve the compatibility layer and its tests. Commit work and event receipts separately. No external datasets, publishing or changes to other projects.

## Establish the right starting point

```sh
git status --short --branch
git fetch --all
python -B tools/work.py branches
python -B tools/work.py check --refs --base origin/main
python -B tools/work.py history S01-01
python -B tools/work.py next
python -B -m unittest discover -s tests -v
python -B tools/check_wheel.py
```

If a fresh clone only has the tracker, inspect `git log --oneline origin/codex/s01-01-cli`. For an authorized continuation before integration, start the new task branch from that remote tip after checking its receipt. Use main once the checkpoint is integrated. Never recreate the initial task just because an older checkout reports it as pending.

## Map of the extracted tool

| Original responsibility | Current module | Work still to do |
| --- | --- | --- |
| ID normalization, row invariants, conflict and grouping checks | [domain/ledger.py](../src/kazproof/domain/ledger.py) | New identities and revision lineage in S01-03. Preserve the compatibility formula. |
| Flat ledger, revision and digest checks | [sources/bundle.py](../src/kazproof/sources/bundle.py) | Transactional archive staging, reconciliation and immutable raw history in S02 |
| Summary, gate, text search and review packets | [app](../src/kazproof/app/__init__.py) | Source-aware coverage, rule selection and richer packets in S03–S06 |
| Citation hunks, direct hits, copy propagation and facts | [observe/impact.py](../src/kazproof/observe/impact.py) | Derive changes from pinned sources, resolve uncertain links and compare incremental with full results in S03–S04 |
| Line alignment and locale-aware numeric differences | [compare/pages.py](../src/kazproof/compare/pages.py) | Page transforms, scoped comparisons and semantic parity in S05–S06 |
| In-memory review staging | [review.py](../src/kazproof/review/pages.py) | Explicit persistence, attestations, owner decisions and independent verification |
| Platform launcher | [interfaces/cli.py](../src/kazproof/interfaces/cli.py) | Additional commands should call the library, including all future integrations |

The earlier script depended on fixed roots, named repositories, pinned releases, manually curated rules, a specific publishing pipeline and automatic writes during startup. These were deliberately left outside the package. No original ledger, statement library, project-specific labels or operational snapshots are needed. The read-only preview does not supersede a production audit process.

## First implementation step after this checkpoint

For S01-02 start with the [workspace contract](../docs/DESIGN.md). Write failing tests for a config loaded from a different directory, unknown keys, path escapes and unapproved I/O. Make `doctor` validate configuration without reading sources or creating a workspace. Keep the installed wheel working outside the checkout. S01-03 is separately eligible after S01-01. Storage waits for both tasks.

Read [the decision record](../docs/DECISIONS.md) before any private-data, network, publishing or provider decision. External archive replay remains untested. Work on synthetic inputs can continue without those approvals.
