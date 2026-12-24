# Handoff for the independent audit

For the reviewer who did not build KazProof. The builder cannot accept their own work, so eleven acceptance tasks are open and stay open until you record a decision for each.

## What to audit

| | |
| --- | --- |
| Repository | `KazmaAI/KazProof`, private |
| Branch | `claude/s12-release` |
| Last commit that changes the program, its tests, tools, guides or samples | `bc7278485199e7db3530911b5ed95bb3a02c7544` |
| Commits after it | Only `handoff/` and `work/events/`. `git diff --stat bc7278485199 HEAD -- . ":!handoff" ":!work/events"` prints nothing |
| Version | `0.1.0rc1` |

The branch is the top of a stack of draft pull requests, one for each stage. `main` still holds the first plan. Nothing was merged, and nothing was published.

**One command checks everything that a computer can check.** It needs a full clone with its history, Python 3.11 or later with pip and setuptools, and Git. It installs only into temporary folders and downloads nothing.

```sh
git clone --branch claude/s12-release https://github.com/KazmaAI/KazProof.git
cd KazProof
git checkout bc7278485199
python -B tools/verify.py
```

It ends with `ALL OK` or names the checks that failed. A green result proves that the program does what its author expected. It does not prove that the author expected the right things. That is your part.

## 1. Install and run it

```sh
python -B tools/release.py build --output ../kazproof-release
```

Then follow [your first audit](../docs/FIRST-STEPS.md#1-install) with the two files in that folder. From the checkout it also runs without an installation: set `PYTHONPATH` to the folder `src` and write `python -m kazproof`. All commands are in [this list](../docs/COMMANDS.md).

## 2. Repeat every demonstration

Each page below can be typed by hand. `tests/test_walkthrough.py` plays the same page and compares every line of the output.

| Demonstration | Page | Play it |
| --- | --- | --- |
| The whole way with a small sample in two languages | [First steps](../docs/FIRST-STEPS.md) | `test_first_steps` |
| A setting changes | [Walkthrough](../docs/WALKTHROUGH.md) | `test_product_change` |
| A policy starts on a date, without Git or a model | [Policy change](../docs/POLICY-CHANGE.md) | `test_policy_change_needs_no_other_program` |
| A built site differs from its source | [Sites](../docs/SITES.md) | `test_site` |
| English and Arabic differ | [Translations](../docs/TRANSLATIONS.md) | `test_translations` |
| A published site is read | [Live sites](../docs/LIVE.md) | `test_published_site` |
| One release on all surfaces | [Release](../docs/RELEASE.md) | `test_release` |
| Reports in all formats, and for others | [Reports](../docs/REPORTS.md) | `test_reports` |
| An old audit becomes a verified release | [Backlog](../docs/BACKLOG.md) | `test_backlog` |
| A model suggests, an example is run | [Assistance](../docs/ASSISTANCE.md) | `test_assistance` |
| An agent asks | [Agent access](../docs/AGENT-ACCESS.md) | `test_agent_access` |
| A change is checked before it is merged | [Checks of changes](../docs/CHECKS.md) | `test_checks_of_changes` |
| Another system is read, and a right is lost | [Connectors](../docs/CONNECTORS.md) | `test_connectors` |
| PDF, office files, scans | [Files](../docs/FILES.md) | `test_files_without_lines` |
| Owners, readers, inbox and dashboard | [Team](../docs/TEAM.md) | `test_team` |
| Daily runs, backup, damage, expiry | [Operations](../docs/OPERATIONS.md) | `test_operations` |

```sh
python -B tests/test_walkthrough.py WalkthroughTests.test_first_steps
```

## 3. Where each capability is implemented

The [acceptance matrix](ACCEPTANCE_MATRIX.md) names the files for each requirement. The shape in short:

| Folder in `src/kazproof` | Task |
| --- | --- |
| `domain` | Records, their written form, scopes. No input or output |
| `extract`, `compare` | Read pages, code and quantities. Compare them. Pure functions |
| `sources`, `storage` | Capture without changing anything. Keep records and content |
| `evidence`, `observe`, `review` | Find evidence, decide, follow changes, group causes, make patches |
| `assist`, `execute` | Optional models and isolated examples |
| `report` | One view, eight formats, dashboard |
| `app`, `interfaces` | One function for each command. Console and agent server |

`tests/test_layers.py` refuses imports in the wrong direction and a network module in the wrong place. Decisions with their reasons are in [DECISIONS](../docs/DECISIONS.md), D008 to D053 are the builder's.

## 4. Where each acceptance test is

The matrix names test classes for each requirement and each task of the register. The [evidence](../evidence/README.md) says for each stage what was tried, which rules were broken on purpose, and which defects were found.

## 5. What may still be wrong

The builder's own list, the most doubtful first.

Before this handoff the builder let two language models review the commit `c74c60b`: one as a newcomer with only the guides, one as an attacker. They found 33 defects, among them contradictions that were called agreement and a finding that could be closed although the page was still wrong. [S12](../evidence/S12.md#two-reviews-by-the-builders-own-agents) lists them with their corrections. **This is no independent review:** the builder chose the tasks and wrote the corrections. It shows what kind of defect the tests had missed, so look for more of the same kind.

1. **Rules for language.** They were made with invented sentences by the person who also wrote the expected answers. Expect false alarms and missed differences in real pages. The check of KazProof's own guides, the first text that was not written as a sample, showed 67 false alarms and mistakes in one page. A reviewer's 90 pairs of sentences got 32 misleading answers. The rules were corrected afterwards for those sentences, and 74 pairs that were not looked at meanwhile got 1 misleading answer. Write pairs of your own: `tests/fixtures/pairs.txt` shows the form, and `tests/test_pairs.py` judges them.
2. **Pairs in large collections of similar pages.** A sentence without a rule can be paired with the rule of a neighbor. In the measured collections about every fifth reported contradiction was wrong for this reason. [The report](PERFORMANCE_REPORT.md) has the numbers.
3. **Arabic.** Most Arabic sentences find no English rule unless the project lists its words in `[[terms]]`: 28 of 1,145 did in a collection of 10,000 pages, and 997 with such a list. `compare` says how many found none. Vocabulary, plurals, gender and the texts of the reports were judged by no Arabic speaker.
4. **Readers for PDF and office files.** They were written from the specifications and held against other programs, but real files find new ways to be unusual.
5. **Withheld content.** The rule is that nothing rests on a document that may not be read. The tests compare with a workspace that never had the document. A path that no command offers in the tests could still leak.
6. **Verification of corrections.** This part has the most states. Broken rules found many gaps in its tests while it was built, and the attacker found a way around it afterwards.
7. **Simultaneous commands on Windows.** One failure in 240 commands was found late and corrected by repeating the step.
8. **Reasons.** A verdict can be right with a reason that misleads. Tests compare most reasons, but nobody judged whether a reader understands them.

## 6. What the builder could not verify

A real audit, model, connector, agent and CI service, macOS, a type checker, screen readers, other browsers, the official SARIF schema, a loss of power, and whether anybody else can follow the guides. [Known limitations](KNOWN_LIMITATIONS.md) has the whole list.

## 7. What the owner has to decide

[Release readiness](RELEASE_READINESS.md#open-decisions) lists each decision with its safe default.

## 8. How to challenge it

- **Do not begin with the tests.** Write a page and a product of your own, note what should be found, and only then run `kazproof new`, `compare`, `audit`.
- **Break a rule.** Change one condition in `compare/`, `evidence/assess.py`, `app/verifying.py` or `storage/withheld.py` and run the tests that the matrix names. If nothing fails, a test is missing. The builder did this with about 2,700 rules, listed in the evidence since S05. About 28 % of them were unnoticed at first, so there are probably more.
- **Write your own oracle.** `tests/support/world.py` decides without the resolver of the engine, but it has the same author. `tools/replay.py FIRST LAST` plays random histories with seeds that you choose, for example `python -B tools/replay.py 5000 5100 --translations`.
- **Attack the inputs.** Damaged archives, a project file from somebody else, a page that speaks to a model, a connector that lies, a font that never ends, a cell that begins with `=`.
- **Attack the borders.** Close a source and look for its words, titles and counts in every output, also in `runs`, error messages and `--json`. Try to close a finding as its editor, with a changed claim, a lower severity or a new baseline.
- **Attack the state.** End a command by force at a random moment, start two at once, change one byte in `.kazproof`, restore an older copy. Then compare `kazproof audit --json` with a new workspace.
- **Read an Arabic report** as a reader, and the table of terms in `report/texts.py`.
- **Distrust the numbers.** `python -B tools/scale.py --internal 900 --published 100 --folder ../large` makes a collection by a seed and knows the truth about it. Change the seed or the shape.
- **Compare claims with code.** Take ten sentences of [FORMATS](../docs/FORMATS.md) and find out whether they are true.

## Record your decision

For each stage check out the commit of its last engineering task, repeat the evidence page and record the result with your own name:

```sh
python -B tools/work.py history S01-05
python -B tools/work.py start S01-06 --actor YOUR-NAME --summary "Begin the independent acceptance" --evidence "Checked out the commit named by S01-05" --next "Repeat evidence/S01.md with own negative controls"
python -B tools/work.py done S01-06 --actor YOUR-NAME --summary "Accepted or rejected, with the scope" --evidence "Commands, results, own controls and findings"
```

A rejection is a finding with a way to repeat it. The corrective work gets a new row in the [register](../work/ROADMAP.md), and the acceptance stays open.
