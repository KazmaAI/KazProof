# KazProof

> **PARKED since 26 December 2026.** Nothing more is built or tested. The code and version 0.1.0rc4 stay as they are. [Why, and what would bring it back](docs/DECISIONS.md#d073--kazproof-is-parked--owner-confirmed)

**Find where your documents contradict each other, their rules or their translation, with the proof beside each answer.**

[بالعربية](README.ar.md)

A rule says 14 days. A help page still says 30, and the Arabic page says 21. KazProof reads all of them, puts the sentences beside each other, and lets an AI judge which ones are really wrong. Each answer quotes the words that show it. You have the last word, and KazProof changes no document.

![The page AI judge lists the mistakes with their proof](docs/images/judge.png)

## What it does

1. **It reads your documents**: text, web pages, PDF, Word, Excel, PowerPoint, scans, program settings and published sites, in English and Arabic.
2. **It finds what may not fit**: against the documents that decide, between two languages, and since the last check.
3. **An AI judges each place.** That is on in every project, and you can switch it off. KazProof refuses an answer whose quotation does not stand in the document.
4. **You decide.** Agree, overrule, correct with a second person, approve a state and write a report.
5. **The next check asks only about what changed.** An earlier audit can be taken over with its old numbers.

It runs on your computer, needs no account and no other package, and sends nothing by itself.

## Begin

| You want to… | Do this |
| --- | --- |
| use a window and a mouse | Open the setup file on Windows and follow [the guide to the window](docs/WINDOW.md) ([بالعربية](docs/WINDOW.ar.md)) |
| tell Claude or another agent to do it | Run `kazproof agent skill` once, or choose **Add KazProof to my agents** in the window. Then write to your agent: `Use KazProof to check my documents.` [More](docs/AGENT-ACCESS.md#4-or-give-it-instructions) |
| use the console | Follow [your first audit](docs/FIRST-STEPS.md) with a small sample |

It needs Python 3.11 or newer. The setup file looks for it and helps if it is missing.

## Read more

| If you want to… | Read |
| --- | --- |
| let an AI judge, and know what it may do | [The judge](docs/JUDGE.md) |
| take over an earlier audit | [From an old audit to a release](docs/BACKLOG.md) |
| compare two languages | [Translations](docs/TRANSLATIONS.md) |
| correct what was found | [Correct what was found](docs/REMEDIATION.md) |
| hand over a report | [Write a report](docs/REPORTS.md) |
| know how an answer is reached | [How a verdict is reached](docs/AUDIT.md) |
| see every guide, by example and by task | [Guides](docs/README.md) |
| look up a command | [Every command](docs/COMMANDS.md) |
| know what KazProof cannot do | [Known limitations](handoff/KNOWN_LIMITATIONS.md) |
| change KazProof itself | [Work on KazProof](docs/DEVELOP.md) |

## What it does not promise

An empty list means that nothing is open in what was checked. There can be mistakes that no document contradicts, and an AI can be wrong. So every answer says whether the rules, an AI or a person gave it, and only a person can approve.

This is a preview for local use. It is not published, and no license was chosen yet.
