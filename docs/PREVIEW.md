# Local preview guide

The first package is a portable extraction of a working audit script. It operates on explicitly named local files and writes results to stdout. There is no implicit checkout discovery, network access, model invocation or input update. All records in [the example](../examples/retention/) are fictional.

## Run from source

Use Python 3.11 or later. On Windows set `$env:PYTHONPATH = (Resolve-Path ./src).Path` in PowerShell. On a POSIX shell set `export PYTHONPATH="$PWD/src"`. Run from the checkout.

```sh
python -B -m kazproof --version
python -B -m kazproof verify examples/retention
python -B -m kazproof gate examples/retention
python -B -m kazproof find examples/retention "الاحتفاظ"
python -B -m kazproof focus examples/retention
python -B -m kazproof focus examples/retention guide.ar.md --json
python -B -m kazproof impact examples/retention --lines settings.toml:2,1 --related-limit 1
python -B -m kazproof impact examples/retention --change commands.txt --json
python -B -m kazproof compare examples/retention/guide.md examples/retention/guide.ar.md
```

Run each separately. The example `gate` intentionally exits 1. To exercise a real wheel, run `python -B tools/check_wheel.py` from the root with local pip 23+ and setuptools 77+ available. It stages the package in a temporary directory, builds with indexes and build isolation disabled, installs in an isolated temporary environment, exercises both entry points outside the checkout and removes that environment. To keep an installation in your own prepared virtual environment, use `python -m pip install --no-index --no-build-isolation --no-deps .` there. The installed command is `kazproof`.

## What each operation means

| Operation | Result | Limits |
| --- | --- | --- |
| `verify DIR` | Structural validity, coverage totals, active vs withdrawn, heuristic groups, missing references and verdict disagreements | Status 0 means the ledger was parsed and reconciled. It may contain open findings. |
| `gate DIR` | Same summary, exit 1 for a provisional state | Empty claims, partial pages, open findings, missing references or conflicting wording block this limited gate. It never grants clean release status. |
| `find DIR TEXT` | Normalized substring search across serialized facts, claims and findings | If multiple records with the same ID match, the last matching record is shown. |
| `focus DIR [DOC]` | Original records and withdrawals for a full ledger path, or the first partial row in CSV order | Does not read the page body or advance coverage. |
| `impact DIR` | Citation matches, other direct dependencies, unmapped paths and related review candidates | Supply at least one `--change PATH` or `--lines PATH:START,COUNT`. Both repeat. No automatic Git diff. |
| `compare LEFT RIGHT` | One-based line edits, matching lines and numeric differences including Arabic digits and percent signs | Whole-file hints only. Equal tokens do not prove equivalent meaning or rendered visibility. |

All commands support `--json` after the subcommand. Invalid arguments or malformed inputs return 2. Search, focus and change reports can include original text and identifiers. Keep console output and redirections inside the authorized audience. Do not publish raw records.

## Walkthrough

In the fixture two guides describe a 30-day default. The fictional setting is 14 days. The issues are already recorded in the input. The CLI does not infer these statements from prose. The English guide cites line 2 of `settings.toml` directly. Its Arabic counterpart cites a policy and lists the settings file as a further dependency. A withdrawn wording issue remains in the history. An archival page still needs review.

- `verify` should report 5 claims, 2 checked pages, 1 partial, 2 active issues, 1 withdrawal and 1 candidate group. All declared input digests match.
- `--lines settings.toml:2,1` means the old side of a change starting at line 2 and covering one old line. It yields one citation hit, a separate direct hit on the Arabic page and three related occurrences. A count of zero denotes insertion after START and flags adjacent old lines. START may be zero for an insertion before line one.
- `--related-limit` defaults to five related IDs in text output. Direct matches and unknown files remain visible. JSON retains all related IDs and citation reasons. Related does not mean incorrect. A review candidate can be a historically withdrawn item.
- A new unmapped path prompts manual review. Changes outside declared references, missing graph edges and unrecorded claims can be missed. Supply the exact path spelling used by the records. A namespaced key such as `product:settings.toml` can resolve an unqualified citation through an explicit entry in `evidence.json`.
- `compare` finds the same numeric token in both languages even though the sentences differ. Semantic parity still needs review.

## Flat compatibility bundle

Supply a trusted local directory with UTF-8 files. A UTF-8 BOM is accepted. Data is held in memory. No ZIP extraction, crawling, source execution or live data is needed. The adapter opens only the names below. Record contents such as document paths and URLs are treated as labels.

| File | Expected data |
| --- | --- |
| `claims.jsonl` | One object per legacy ID with doc, lang, claim, line, verdict, evidence array and optional severity, source, also_at, evidence_files, truth_ids, repo_claim_id or english_claim_id |
| `findings.jsonl` | One row for each non-TRUE ID, including withdrawn rows. Same identity fields plus severity, fix_in, topic and actual. Owners are docs or product. |
| `withdrawn.jsonl` | Historical finding ID and reason per row. An empty file means none. |
| `coverage.csv` | Unique doc, lang and status (CHECKED or PARTIAL). Optional claims and findings columns count all claims and active findings respectively. Retain scope and review ranges. |
| `manifest.json` | Optional files map of relative member name to lowercase SHA-256. When present, every consumed data member must match. Unrelated files in a larger export are outside the check. |
| `dependencies.json` | Optional object mapping a source key to downstream keys. Cycles are allowed. |
| `evidence.json` | Optional object mapping an evidence key to claim IDs. References must resolve. |
| `facts.jsonl` and `hints.jsonl` | Optional named facts with truth_id and occurrences, and hints with truth_id and doc. A hint is a review prompt. |

If revision columns ending in `_sha` exist on the manifest, coverage, claims or findings, the same values are required across the three ledgers. File digests alone cannot authenticate a producer. The tool checks references structurally without opening the cited files. The manifest status `absent` distinguishes an unpinned export. This reader does not import archives, verify old releases, enforce site-specific rules or replace independent review.

Compatibility IDs are the exact document path, `#` and the first 16 hexadecimal characters of SHA-256 over the UTF-8 claim after NFKC normalization, case folding and whitespace collapse. Multiple locations for identical text use `also_at`. Preserve this calculation for previous IDs only. Native persistent claims need explicit revision and scope identity. Candidate groups use owner, normalized topic and actual behavior. Never bulk-close findings using this grouping.

## Library operations

```python
from pathlib import Path

from kazproof.app import summary
from kazproof.observe.impact import Hunk, impact
from kazproof.review import PageReview
from kazproof.sources.bundle import read_bundle

bundle = read_bundle(Path("examples/retention"))
print(summary(bundle)["open_findings"])
print(impact(bundle, [], [Hunk.parse("settings.toml:2,1")])["citation"])

draft = PageReview(bundle.ledger, "archive.md", {"archive.md": 2, "commands.txt": 1})
draft.recheck("archive.md#37a2b8a3fff2c65b")
proposals = draft.prepare()
```

`PageReview.add` stages a claim with at least one bounded citation. Non-TRUE proposals also require severity, topic, actual behavior, suggested fix and owner. Repeated compatible claims retain additional locations. Conflicting decisions require review. `prepare` requires every prior ID and returns detached rows. No draft method writes files, changes page status, certifies a full review or closes a finding.
