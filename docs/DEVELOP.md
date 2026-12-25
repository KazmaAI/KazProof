# Work on KazProof itself

This page is for people and agents who change the program. If you want to use it, begin with [the guides](README.md).

| If you want to… | Open |
| --- | --- |
| Build a release and check it as a stranger would | [Verification and release plan](QUALITY.md#build-and-check-a-release) |
| Understand the product, priorities and delivery stages | [Comprehensive plan](PLAN.md) |
| Review the finished program independently | [Handoff for the audit](../handoff/INDEPENDENT_AUDIT_HANDOFF.md) |
| Know what is built, what is limited and what is open | [Implementation report](../handoff/IMPLEMENTATION_REPORT.md) and [known limitations](../handoff/KNOWN_LIMITATIONS.md) |
| Build or resume work | [Agent rules](../AGENTS.md) and [handoff procedure](../work/README.md) |
| Continue development in a new session | [Foundation handoff](../work/FOUNDATION.md) |
| Choose an implementation task | [Stage and task register](../work/ROADMAP.md) |
| Understand the data, algorithms and interfaces | [Technical design](DESIGN.md) |
| Test an implementation or approve a release | [Verification and release plan](QUALITY.md) |
| Inspect decisions and remaining owner choices | [Decision record](DECISIONS.md) |
| See who attempted a task and what happened | [Task histories](../work/events/) |

## The register of the work

From the repository root, with Python 3.11+ and Git, run these commands separately.

```sh
python -B tools/work.py check
python -B tools/work.py status
python -B tools/work.py next
```

The register describes the work. Committed events describe progress. Git preserves the implementation behind each checkpoint. A fresh clone can reconstruct the handoff without chat history or access to a private dataset.

## Inspect a ledger without a workspace

From the checkout in PowerShell, run these commands separately.

```powershell
$env:PYTHONPATH = (Resolve-Path ./src).Path
python -B -m kazproof doctor examples/project.toml
python -B -m kazproof verify examples/retention
python -B -m kazproof impact examples/retention --lines settings.toml:2,1
python -B -m kazproof find examples/retention "الاحتفاظ"
```

The fictional ledger has two open findings and one withdrawn finding. The change touches one citation, one other direct dependency and three related claims. [CLI and bundle guide](PREVIEW.md) covers installation, expected results, the Python review API and limits.
