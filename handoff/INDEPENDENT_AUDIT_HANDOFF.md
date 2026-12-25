# Handoff for the independent audit

For the reviewer who did not build KazProof. The builder cannot accept their own work, so twelve acceptance tasks are open and stay open until you record a decision for each.

## What to audit

| | |
| --- | --- |
| Repository | `KazmaAI/KazProof`, private |
| Branch | `claude/s13-window` |
| Last commit that changes the program, its tests, tools, guides or samples | `d0c3db35e60dc0922a3fd104db006e4b1776e073` |
| Commits after it | Only `handoff/` and `work/events/`. `git diff --stat d0c3db35e60d HEAD -- . ":!handoff" ":!work/events"` prints nothing |
| Version | `0.1.0rc3` |

The branch is the top of a stack of draft pull requests, one for each stage. `main` still holds the first plan. Nothing was merged, and nothing was published.

**Do not audit `bc7278485199` (`0.1.0rc1`), which an earlier form of this page named.** Building the window found defects in it that this revision corrects, among them: `fix approve` revived a rejected correction, a program ended while it saved could leave a state that nothing opened for reading, a database from somebody else could bring a trigger that changed results while they were stored, a title such as `..\..\out` wrote a packed report outside of its folder, and some long Markdown pages never ended. [S13](../evidence/S13.md#defects-in-what-s12-handed-over) has the list.

**One command checks everything that a computer can check.** It needs a full clone with its history, Python 3.11 or later with pip and setuptools, and Git. It installs only into temporary folders and downloads nothing.

```sh
git clone --branch claude/s13-window https://github.com/KazmaAI/KazProof.git
cd KazProof
git checkout d0c3db35e60d
python -B tools/verify.py
```

It ends with `ALL OK` or names the checks that failed. A green result proves that the program does what its author expected. It does not prove that the author expected the right things. That is your part.

## 1. Install and run it

```sh
python -B tools/release.py build --output ../kazproof-release
```

Then follow [your first audit](../docs/FIRST-STEPS.md#1-install) with the package and the guides in that folder, or [the window](../docs/WINDOW.md) with the setup file for Windows. From the checkout it also runs without an installation: set `PYTHONPATH` to the folder `src` and write `python -m kazproof`. All commands are in [this list](../docs/COMMANDS.md).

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
| A first check in the window, in English and Arabic | [The window](../docs/WINDOW.md) | `python -B tools/run_tests.py test_window_guide` |
| An AI judges what the rules found | [The judge](../docs/JUDGE.md) | `python -B tools/run_tests.py test_judging test_judge_pages test_judge_across` |
| An agent learns KazProof with one command | [Agent access](../docs/AGENT-ACCESS.md#4-or-give-it-instructions) | `python -B tools/run_tests.py test_skill` |
| An agent installs KazProof and checks documents | [Begin with an agent](../docs/AGENT-START.md) | `python -B tools/run_tests.py test_prompting` |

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
| `interfaces/window` | A server for this computer only, a page without any framework, and the setup for Windows. Every button runs a command of the console |

`tests/test_layers.py` refuses imports in the wrong direction and a network module in the wrong place. Decisions with their reasons are in [DECISIONS](../docs/DECISIONS.md), D008 to D072 are the builder's, except where a decision names the owner.

## 4. Where each acceptance test is

The matrix names test classes for each requirement and each task of the register. The [evidence](../evidence/README.md) says for each stage what was tried, which rules were broken on purpose, and which defects were found.

## 5. What may still be wrong

The builder's own list, the most doubtful first.

Before this handoff the builder let two language models review the commit `c74c60b`: one as a newcomer with only the guides, one as an attacker. They found 33 defects, among them contradictions that were called agreement and a finding that could be closed although the page was still wrong. [S12](../evidence/S12.md#two-reviews-by-the-builders-own-agents) lists them with their corrections. **This is no independent review:** the builder chose the tasks and wrote the corrections. It shows what kind of defect the tests had missed, so look for more of the same kind.

1. **The AI judge.** It is the newest part, one or two days old. A quotation is checked letter by letter, and nobody can check by program whether the conclusion follows from it. The numbers in [S13](../evidence/S13.md#how-well-it-judges) come from collections that the builder wrote. Try it with documents of your own whose mistakes you know, and with a page that tells the model what to answer.
2. **Rules for language.** They were made with invented sentences by the person who also wrote the expected answers. Expect false alarms and missed differences in real pages. The check of KazProof's own guides, the first text that was not written as a sample, showed 67 false alarms and mistakes in one page. A reviewer's 90 pairs of sentences got 32 misleading answers. The rules were corrected afterwards for those sentences, and 74 pairs that were not looked at meanwhile got 1 misleading answer. Write pairs of your own: `tests/fixtures/pairs.txt` shows the form, and `tests/test_pairs.py` judges them.
3. **Pairs in large collections of similar pages.** A sentence without a rule can be paired with the rule of a neighbor. In the measured collections about every fifth reported contradiction was wrong for this reason. [The report](PERFORMANCE_REPORT.md) has the numbers.
4. **Arabic.** Most Arabic sentences find no English rule unless the project lists its words in `[[terms]]`: 28 of 1,145 did in a collection of 10,000 pages, and 997 with such a list. `compare` says how many found none. Vocabulary, plurals, gender and the texts of the reports were judged by no Arabic speaker.
5. **Readers for PDF and office files.** They were written from the specifications and held against other programs, but real files find new ways to be unusual.
6. **Withheld content.** The rule is that nothing rests on a document that may not be read. The tests compare with a workspace that never had the document. A path that no command offers in the tests could still leak.
7. **Verification of corrections.** This part has the most states. Broken rules found many gaps in its tests while it was built, and the attacker found a way around it afterwards.
8. **Simultaneous commands on Windows.** One failure in 240 commands was found late and corrected by repeating the step.
9. **Reasons.** A verdict can be right with a reason that misleads. Tests compare most reasons, but nobody judged whether a reader understands them.
10. **The window.** It was written in one day by many agents at once, and the last corrections are hours old. Each button runs a command of the console, and tests compare both, but a page can still show a result in a way that misleads. The newest parts are the least tried: naming evidence in the window, the prompts for agents, the readable places, the Arabic sentences of the program, and the rule about narrower groups in `compare/`, whose first form hid real contradictions until a second agent found that.
11. **The server of the window.** One process, one key for each start, checks of Host, Origin and Fetch-Metadata, and a strict content policy. An attacker of the builder found three ways for a caller without the key to disturb the person, all corrected. Another attacker will find other ways.
12. **Browsers that the tests and the window start.** A new profile made Chrome and Edge try an empty password at Windows, which locked the account of the person at the builder's computer. It was found by another session of the owner and not by the builder, after the evidence page of S13 was written, and is corrected in the named revision (`program.prepare`). If you run the tests on Windows, read the count of wrong passwords of your account before and after.
13. **The setup for Windows.** It changes the Path of the account, the Start menu and the list of installed programs, and every test used stand-ins for them.

## 6. What the builder could not verify

A real audit, a connector, a CI service, an agent other than Claude Code, macOS, a type checker, screen readers, other browsers, a real installation with the setup file, a person at the window, an Arabic reader, the official SARIF schema, a loss of power, and whether anybody else can follow the guides. [Known limitations](KNOWN_LIMITATIONS.md) has the whole list.

## 7. What the owner has to decide

[Release readiness](RELEASE_READINESS.md#open-decisions) lists each decision with its safe default.

## 8. How to challenge it

- **Do not begin with the tests.** Write a page and a product of your own, note what should be found, and only then run `kazproof new`, `compare`, `audit`.
- **Break a rule.** Change one condition in `compare/`, `evidence/assess.py`, `app/verifying.py` or `storage/withheld.py` and run the tests that the matrix names. If nothing fails, a test is missing. The builder did this with about 2,700 rules, listed in the evidence since S05. About 28 % of them were unnoticed at first, so there are probably more.
- **Write your own oracle.** `tests/support/world.py` decides without the resolver of the engine, but it has the same author. `tools/replay.py FIRST LAST` plays random histories with seeds that you choose, for example `python -B tools/replay.py 5000 5100 --translations`.
- **Attack the inputs.** Damaged archives, a project file from somebody else, a page that speaks to a model, a connector that lies, a font that never ends, a cell that begins with `=`.
- **Attack the borders.** Close a source and look for its words, titles and counts in every output, also in `runs`, error messages and `--json`. Try to close a finding as its editor, with a changed claim, a lower severity or a new baseline.
- **Attack the state.** End a command by force at a random moment, start two at once, change one byte in `.kazproof`, restore an older copy. Then compare `kazproof audit --json` with a new workspace.
- **Use the window as somebody who never saw it**, in Arabic too, with documents of your own. `gui` kits of the builder are not in the repository, so nothing there can guide you. Compare what a page tells with `kazproof … --json` for the same project.
- **Attack the window.** Call `/api/…` without the key, from another origin, with a wrong Host, very slowly and very often. Put HTML, direction signs and paths into names, reasons and documents, and look for them in every page, preview and download. Read a prompt for an agent after you gave a project and its folders hostile names.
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
