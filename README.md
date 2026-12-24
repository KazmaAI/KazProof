# KazProof

**Verify what your documentation promises. Find what needs another look when a source changes.**

A limit changes from 30 to 14 days. Which support answers, command examples, translations and live pages still say 30? Which statements describe older releases and should stay unchanged? KazProof traces each answer to its governing source and shows reviewers the evidence.

**Local development preview.** KazProof captures local files (text, web pages, [PDF, Office files and scans](docs/FILES.md)), Git revisions and saved web pages, and published sites and other systems if you permit it. It checks recorded statements against them and reports what a change affects. It reads the statements of your pages itself, and can also start from your own list or from an existing audit. It uses Python 3.11+ with no runtime packages, opens no connection unless a [permission file](docs/LIVE.md) names the site, starts no [connector](docs/CONNECTORS.md) that such a file does not name, and asks no AI model and executes no example unless such a file [names it](docs/ASSISTANCE.md). Distribution and licensing await the owner's decision.

## See it work

If you never used a terminal, begin with [the guide to the window](docs/WINDOW.md) ([بالعربية](docs/WINDOW.ar.md)). It installs KazProof on Windows and leads through a first check with a mouse.

[Your first audit](docs/FIRST-STEPS.md) installs KazProof and goes the whole way in the console with a small sample in English and Arabic: find, correct, confirm, approve, follow the next release. It ends with your own documents. The [walkthrough](docs/WALKTHROUGH.md) changes a setting in a small fictional product and shows which help pages, web pages and translations are wrong now, which need a person and which stay as they are. The [second walkthrough](docs/POLICY-CHANGE.md) has no code at all: a policy takes effect on a date and contradicts help pages in two languages.

## Inspect a ledger without a workspace

From the checkout in PowerShell, run these commands separately.

```powershell
$env:PYTHONPATH = (Resolve-Path ./src).Path
python -B -m kazproof doctor examples/project.toml
python -B -m kazproof verify examples/retention
python -B -m kazproof impact examples/retention --lines settings.toml:2,1
python -B -m kazproof find examples/retention "الاحتفاظ"
```

The fictional ledger has two open findings and one withdrawn finding. The change touches one citation, one other direct dependency and three related claims. [CLI and bundle guide](docs/PREVIEW.md) covers installation, expected results, the Python review API and limits.

## Start here

| If you want to… | Open |
| --- | --- |
| Install it and begin with a window and a mouse | [Use KazProof in its window](docs/WINDOW.md), [بالعربية](docs/WINDOW.ar.md) |
| Install it and begin in the console | [Your first audit](docs/FIRST-STEPS.md) |
| Find a guide: by example, for the results, or to connect it | [Guides](docs/README.md) |
| Know how a verdict is reached | [Audit reference](docs/AUDIT.md) |
| Read or write the data | [Formats](docs/FORMATS.md) |
| Build a release and check it as a stranger would | [Verification and release plan](docs/QUALITY.md#build-and-check-a-release) |
| Understand the product, priorities and delivery stages | [Comprehensive plan](docs/PLAN.md) |
| Review the finished program independently | [Handoff for the audit](handoff/INDEPENDENT_AUDIT_HANDOFF.md) |
| Know what is built, what is limited and what is open | [Implementation report](handoff/IMPLEMENTATION_REPORT.md) and [known limitations](handoff/KNOWN_LIMITATIONS.md) |
| Build or resume work | [Agent rules](AGENTS.md) and [handoff procedure](work/README.md) |
| Continue development in a new session | [Foundation handoff](work/FOUNDATION.md) |
| Choose an implementation task | [Stage and task register](work/ROADMAP.md) |
| Understand the data, algorithms and interfaces | [Technical design](docs/DESIGN.md) |
| Test an implementation or approve a release | [Verification and release plan](docs/QUALITY.md) |
| Inspect decisions and remaining owner choices | [Decision record](docs/DECISIONS.md) |
| See who attempted a task and what happened | [Task histories](work/events/) |

From the repository root, with Python 3.11+ and Git, run these commands separately.

```sh
python -B tools/work.py check
python -B tools/work.py status
python -B tools/work.py next
```

The register describes the work. Committed events describe progress. Git preserves the implementation behind each checkpoint. A fresh clone can reconstruct the handoff without chat history or access to a private dataset.

## Scope

The same claim can be checked against executable behavior, an approved document, a published website and another language. Each comparison keeps its own scope and verdict. A conflict between an obligation and actual behavior stays visible until an accountable reviewer resolves it.

Local operation, reproducible evidence and independent verification are fundamental. A team can start with two documents, without a code repository, remote model or hosted service.
