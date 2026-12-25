# Release readiness

**Recommendation of the builder: hold.** The program is complete enough for an independent audit. It is not ready for a public release, because nobody else has reviewed it and the owner has not decided how it may be distributed. Nothing was published.

## State of the release checklist

The checklist stands in [QUALITY](../docs/QUALITY.md#release-checklist).

| Item | State | Why |
| --- | --- | --- |
| Every task has an outcome | Done for the tasks of the builder | [Matrix](ACCEPTANCE_MATRIX.md). 15 tasks need somebody else |
| Installation, sample, upgrade, return and removal | Done | See the table below. The setup file for Windows was tried with stand-ins for the registry and the Start menu only |
| Formats, commands, codes and limits fit the behavior | Tested, not yet reviewed | [S12](../evidence/S12.md), [S13](../evidence/S13.md). KazProof checks its own guides, and a test plays the guide to the window in a browser. Key promises need an independent look |
| The same package from a clean build | Done | Two builds of the commit have the same bytes |
| Archives and reports compared with the list of what may leave | Tested, not yet reviewed | The second reviewer is missing |
| License, distribution, versions, contact, scope and return | Open | Decision of the owner |
| Separate approval for publishing | Open | Decision of the owner |

## Tried systems

| System | Python | Tests, none failed | Checks of the release |
| --- | --- | --- | --- |
| Windows 11 | 3.15.2 | 4,335, 7 left out | All passed |
| Windows 11 | 3.14.10 | 4,335, 9 left out | All passed |
| Windows 11 | 3.13.18 | 4,335, 9 left out | All passed |
| Ubuntu in WSL | 3.14.4 | 4,335, 306 left out | Not tried, this system has no pip |
| Debian container without Git, fonts, browser and network | 3.12.16 | 4,325, 413 left out | All passed |
| Debian container without Git, fonts, browser and network | 3.11.18 | 4,325, 414 left out | All passed |

Tests are left out where the system lacks something they need, such as Git, a browser, an isolated container or the right to make links, and where they test what only Windows has. Each names its reason.

With Python 3.14 the first run beside two others had one failure: the browser did not answer in time. The test then passed 24 times in a row, and all tests passed in a run without the others. The table shows that run. A run of the commit before had one failure of the same kind with Python 3.13, when Windows had no buffer space left for connections.

macOS was never tried. Older versions than Python 3.11 are refused by the installer.

## Files of the release

`python -B tools/release.py build --output FOLDER` writes them from a commit. With setuptools 78.1.0 the revision that the [handoff](INDEPENDENT_AUDIT_HANDOFF.md) names gives:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `kazproof-0.1.0rc3-py3-none-any.whl` | 6,212,732 | `52d4d09755e65da1f0c082781c61c4d533be0421b7919bbb69d768b490186ebd` |
| `kazproof-0.1.0rc3-guides.zip` | 1,589,169 | `276f8b32f2ab83ec89d8b5cf1cd1e4531802319b38d5a54ba7e2c45177487c8e` |
| `KazProof-Setup-0.1.0rc3.cmd` | 6,346,902 | `523084189eb0e29a59af823b005e8c0addfac5867a63d18438f5e059567e8447` |

The files are not signed. `SHA256SUMS` finds damage and no forgery, so the digests have to reach the reader on another way than the files.

## Open decisions

Each has a default that harms nobody if it is never decided.

| ID | Question | Options and what follows from them | Default now |
| --- | --- | --- | --- |
| P01 | Under which license, name and channel may others get it? | A permissive license lets everybody use and change it, also in closed products. A copyleft license asks for changes in return. A source-available or commercial license keeps control and needs more care. Without a license nobody may use it. The name was not cleared, and no domain or package name was reserved. This needs legal advice that the builder cannot give | No license, private, the package refuses public indexes |
| P02 | May the real archive be used for a trial? | A read-only copy outside of Git, after the independent audit. The result stays with the owner, and only a receipt without names comes into the repository | Invented data only |
| P03 | May a real model be tried, with which data and how much money? | Never. Or with the 60 invented cases, which contain nothing private. Or with labelled real cases, which need two independent people first | The owner decided for invented cases: the judge was measured with the owner's own plans of `claude` and `grok`. Real documents are open. A model is asked only after a person permitted it for the project |
| P04 | Where may checks of changes, agents and connectors be installed? | Nowhere. Or in one repository that only advises. Limits that stop a change come later, after false alarms were counted | Examples only, nothing installed |
| P05 | Should there ever be a service for many people? | It needs identities, separated tenants, quotas and somebody who operates it. Nothing of that exists | One person on one computer |
| P06 | Which revision becomes public, and who can take it back? | Name the commit, the digests, the public samples, the contact for security reports and the person who decides about a withdrawal | Nothing becomes public |

**Wishes of the owner that became S13.** A window for every step, a setup for Windows that also finds missing programs, and texts with which an agent installs KazProof and checks documents. D054 and D055 say how they were built. On 25 December 2026 the owner also asked for an AI agent as the judge, on in every project with a switch (D070), and for a way to use any agent with one sentence and without a provider inside KazProof (D072). The window is a page that a small server on this computer shows to the own browser. There is still no service for several people.

## How to go back

- **Program:** install the older package into the same environment. After the setup for Windows, remove KazProof under "Installed apps" first.
- **Stored data:** a newer program upgrades the state only when it is told to, and keeps a copy of the former database. The older program refuses newer data and says so. Go on with the backup that was made before the upgrade. Whatever was recorded after it is not in there.
- **A published release:** files that others have cannot be taken back. That is the reason for the decision P06.

## Before "go"

1. The twelve independent acceptances and the review of the release are recorded.
2. The owner has decided P01, P04 and P06, recorded as S12-04.
3. The measured pilot is done, or assistance is named as unproven and left out of the scope.
4. A private trial with a real archive was done, or the release says that there was none.
5. The files are built again from the approved commit and have the approved digests.
