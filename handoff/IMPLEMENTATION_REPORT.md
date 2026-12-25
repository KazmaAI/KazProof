# Implementation report

KazProof finds out which statements in documents are still true, shows why, and follows them when something changes. This report says what was built from S01 to S13 and what is open. The builder wrote it, so it is a claim and not an acceptance.

## Result

- **All 69 tasks of the builder are done.** 15 tasks are open because they need somebody else: twelve independent acceptances, the pilot with a real model, the decisions about distribution and the final decision.
- Of 197 requirements in plan, design, quality checks and register, 167 are implemented and tested, 5 wait for the judgement of somebody else, 4 are done in part, 20 are blocked and one is left out on purpose. The [matrix](ACCEPTANCE_MATRIX.md) has them all.
- The package needs only Python 3.11 or later. It opens no connection, starts no AI program and asks no model unless a person permitted it.

| | |
| --- | ---: |
| Lines of the program in Python | 81,389 |
| Lines of the page of the window, without its texts | 5,036 |
| Lines of tests and their helpers | 68,200 |
| Tests | 4,350 |
| Commands | 121 |
| Pages for users, each in English and Arabic | 26 |
| Rules broken on purpose to test the tests | about 3,000 |

## What it can do

| Question of a reader | Answer | Guide |
| --- | --- | --- |
| Does the page say what the program does? | Compares statements with settings, code and command lines | [How a verdict is reached](../docs/AUDIT.md) |
| Does a page exist for everything public? | Lists commands, options and settings that no page names | [Audit](../docs/AUDIT.md) |
| Do our documents agree with each other and with the policy? | Compares by scope, version and date | [Policy change](../docs/POLICY-CHANGE.md) |
| Do readers get what was written? | Compares source, built site and published site | [Sites](../docs/SITES.md), [live sites](../docs/LIVE.md) |
| Does the translation say the same? | Compares numbers, conditions, duties, terms and grammar in English and Arabic | [Translations](../docs/TRANSLATIONS.md) |
| Our help is a PDF, an office file, a scan or in another system | Reads them and names page and position | [Files](../docs/FILES.md), [connectors](../docs/CONNECTORS.md) |
| What has to be looked at after a change? | Names the statements that depend on it, and why | [Walkthrough](../docs/WALKTHROUGH.md), [checks of changes](../docs/CHECKS.md) |
| Who has to do what? | Groups findings by cause and owner | [Team](../docs/TEAM.md) |
| Is the correction right? | Tries a patch, and somebody else verifies every place | [Correct what was found](../docs/REMEDIATION.md) |
| Can I give this to others? | Eight formats, two languages, and only what a permission names | [Reports](../docs/REPORTS.md) |
| Can I use it without a terminal? | A window in English and Arabic for every step, a setup file for Windows, and a page that finds missing programs | [The window](../docs/WINDOW.md) |
| Can an agent set it up and do a first check? | Two texts to paste into an agent, made of fixed sentences | [Begin with an agent](../docs/AGENT-START.md) |
| Which of the places are really wrong? | An AI judges each one and quotes the proof, and a person can overrule it. On in every project, with a switch | [The judge](../docs/JUDGE.md) |
| Can I just tell Claude to do it? | One command or button teaches the agents of the account. Then one sentence is enough | [Agents](../docs/AGENT-ACCESS.md#4-or-give-it-instructions) |
| What became of the findings of an old audit? | A list by the old numbers: still there, changed or gone, and what the judge says about the sentence of today | [Backlog](../docs/BACKLOG.md) |
| Can a model or an agent help? | Suggestions that have to stand up to their sources, and a server that only reads | [Assistance](../docs/ASSISTANCE.md), [agents](../docs/AGENT-ACCESS.md) |

## How it was built

Each task began with tests for the expected result and for a near case that must not be reported. Afterwards the rules were broken one at a time in a copy. Wherever no test failed, one was added or the rule was removed. Failures were recorded and not hidden, and the [evidence](../evidence/README.md) lists the defects of each stage with the way in which they were found.

| Stage | Content | Pull request |
| --- | --- | --- |
| S01 | Project, records, storage | 1, 2 |
| S02 to S08 | Sources, evidence, observer, documents, code and sites, reports, corrections | 3 to 9 |
| S09 | Models and isolated examples | 10 |
| S10 | Agents, checks of changes, limits | 11 |
| S11, and the sample, guides and release tool of S12 | Files, connectors, rights, size, operation | 12 |
| S12 | This handoff and the one command that checks everything | 13 |
| S13 | The window, the setup for Windows, the prompts for agents, the AI judge and the skill for agents | 14 |

All of them are drafts, stacked on each other. `main` was not changed.

## What the last stages found

The three most useful tests were not planned as tests. **KazProof read its own guides** and found that a new project could be told "no findings" although nothing had been read, that 81 options stood in no guide, and that its own rules raised false alarms on correct sentences. **A collection of 1,000 pages** showed thousands of false disagreements between similar rules. **Two language models** that the builder let review the finished program found 33 defects, among them contradictions that were called agreement. All of it lies now in the suite. It also says what to expect from the first real documents and the first independent reviewer: more of the same.

**The window (S13) was built by nine agents at once and then tried by others**, as newcomers in both languages, as attackers, as editors and as reviewers of the code. They left 47 open points, and a last round corrected most of them, each correction checked by a second agent. The work found defects in what S12 had handed over: an approval could revive a rejected correction, a program that was ended while it saved could leave a state that nothing opened, and a database from somebody else could bring a trigger that changed results while they were stored. [S13](../evidence/S13.md) lists them. These agents are not independent of the builder, so the acceptance of S13 is as open as all others.

## What is open

- [Known limitations](KNOWN_LIMITATIONS.md)
- [Measurements](PERFORMANCE_REPORT.md)
- [Decisions of the owner and the state of the release](RELEASE_READINESS.md)
- [How to audit it](INDEPENDENT_AUDIT_HANDOFF.md)
