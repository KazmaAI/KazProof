# KazProof

**Verify what your documentation promises. Find what needs another look when a source changes.**

A limit changes from 30 to 14 days. Which support answers, command examples, translations and live pages still say 30? Which statements describe older releases and should stay unchanged? KazProof will trace each answer to its governing source and show reviewers the evidence.

**Planning stage.** The development tracker works today. The audit CLI, integrations and examples in the design are planned. No installation or account is required to read this repository. This repository is private during development. Distribution and licensing await the owner's decision.

## Start here

| If you want to… | Open |
| --- | --- |
| Understand the product, priorities and delivery stages | [Comprehensive plan](docs/PLAN.md) |
| Build or resume work | [Agent rules](AGENTS.md) and [handoff procedure](work/README.md) |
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
