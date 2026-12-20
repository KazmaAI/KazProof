# Resume or hand off work

The [register](ROADMAP.md) is the scope and order. [Events](events/) hold attempts. The current state is computed from events. There is no manually maintained progress counter. The implementation source of truth is Git. Commands below run separately at the root of a full, non-shallow checkout with Git and Python 3.11 or later.

## One prompt for any agent

> Read AGENTS.md, then work/README.md. Fetch and inspect unmerged branches before choosing work. Use tools/work.py to validate history, see the queue, read the last attempt and continue the first eligible task. Honor ownership and approvals. Verify the relevant revision and actual files. Preserve failures and finish with a committed task event and a precise next action. Do not publish or change another project.

## Arrive

```sh
git status --short --branch
git remote -v
git log -5 --oneline --decorate
git fetch --all
python -B tools/work.py check --refs
python -B tools/work.py branches
python -B tools/work.py status
python -B tools/work.py next
```

`branches` examines local and fetched refs that contain commits outside HEAD. It does not fetch or reserve work. Check the repository's open reviews too. If your branch is behind, inspect differences and fast-forward only when safe. Never integrate unrelated work just to clear this list. Work on a task branch is tentative until integrated. Resume the same branch, or explicitly branch from its approved checkpoint. A checkout cannot discover unsaved work on another machine.

`next` shows active, failed, paused and blocked attempts, then the first dependency-ready unclaimed task and other eligible IDs. A blocked task tells you what must change. If you cannot resolve it, take only independent ready work. After a stage review fails, add a new corrective task before that review, require it for subsequent progress, and reference both IDs. Do not rewrite an earlier completion. Newly discovered regressions get new IDs and their own regression tests. Do not add unfinished dependencies to rows already attempted. If necessary add a new follow-up gate ahead of the first unattempted dependent, and document why.

## Claim or resume

These are examples for a fresh task. Substitute the actual task ID, actor, branch, paths and evidence. Use short, stable actor IDs such as `agent-07`. Include agent/model identity where known without credentials or personal data. Run one state transition at a time.

```sh
python -B tools/work.py show S01-01
python -B tools/work.py history S01-01
git switch -c codex/s01-01-cli
python -B tools/work.py start S01-01 --actor agent-07 --summary "Claim CLI bootstrap" --evidence "Inspected register and current tree, no implementation present" --next "Write CLI help, version and invalid argument tests"
git add -- work/events/S01-01.jsonl
git commit -m "Claim S01-01 for CLI bootstrap"
```

Share the task branch when permitted. A local lock protects a single checkout only. Before two contributors touch the same task, agree on an owner and a branch. For an existing attempt inspect `git show <commit>` and the subsequent commits, then use `resume` on the same work history. Never start the same ID twice.

| Command | From | Result and required substance |
| --- | --- | --- |
| `start` | pending | active, with a checked base revision and first step |
| `checkpoint` | active | active, with a stable intermediate artifact and exact next step |
| `pause` | active | paused, safe continuation after an ordinary stop |
| `fail` | active | failed, with the command, error, diagnosis and next experiment |
| `block` | active | blocked, with the missing dependency, decision owner and unblock condition |
| `handoff` | active | paused, with prior owner, transfer reason and coordination evidence |
| `resume` | paused, failed, blocked | active, with a new or returning actor and the changed condition or retry plan |
| `done` | active | done, with a verified commit, acceptance checks, review reference and limitations |

An active task belongs to the last actor. Only a coordinated transfer may use `handoff` for another actor. The tool records attribution and does not authenticate it. For a crash, contact the recorded owner or obtain confirmation of takeover, inspect uncommitted changes, then append `handoff` and `resume` with a reason. Never infer abandonment from age. If `work/events/.writing` survives a crash, establish that there is no live writer, preserve interrupted files outside the log and validate the last complete history before removing only that stale lock. If independent branches added conflicting events, preserve both branches and consult the owners to replay their events in real order. Never silently discard an attempt.

## Record actual outcomes

Every write records the current **HEAD**, current branch, UTC time, actor, task ID, per-task sequence and transition. First commit the work it describes, even for a safe partial checkpoint. For failures with no saved code, record the failing base and exact reproduction. Explicitly identify uncommitted or untested work. Do not stage unrelated files. The event is a second commit, avoiding a circular commit reference.

Examples below illustrate an interrupted attempt. Run only the command corresponding to the actual result, and commit its event before continuing.

```sh
python -B tools/work.py fail S01-01 --actor agent-07 --summary "Wheel omits entry point" --evidence "Installed CLI smoke test exited 1 in a clean temporary environment" --next "Inspect project.scripts in pyproject.toml and repeat the install outside the checkout"
python -B tools/work.py resume S01-01 --actor agent-08 --summary "Reproduced missing entry point" --evidence "Replayed previous failure at its saved revision" --next "Add the missing entry point and repeat the wheel test"
```

## Verify and share

```sh
python -B -m unittest discover -s tests -v
python -B tools/work.py check --refs --base origin/main
git diff --check
git diff --cached --check
```

Add product-specific tests as the project grows. Inspect the diff and record the actual commands, test counts, failures and any review or artifact reference. Use a stable repository-relative evidence path for longer results. `check` validates the register, local Markdown file targets, event structure and transitions. `--refs` checks that referenced commits exist locally. `--base` protects previously committed event prefixes. These checks cannot judge whether a written claim is honest or the test is sufficient.

```sh
python -B tools/work.py done S01-01 --actor agent-08 --summary "CLI installed and verified outside checkout" --evidence "Replace with precise passing commands, results and review evidence"
git add -- work/events/S01-01.jsonl
git diff --cached --check
git commit -m "Record S01-01 acceptance and handoff"
python -B tools/work.py check --refs --base origin/main
python -B tools/work.py next
git status --short --branch
```

When authorized, push the task branch and verify its remote head. Use a merge that preserves checkpoint commits. Before deleting any branch verify that its implementation and log are reachable on the shared branch. For a private hold, leave a clear account of where the branch exists. On the first repository initialization there is no `origin/main`, so omit `--base` until the initial branch exists.

## Extending the register

Use a new unique `Snn-nn` ID within the stage. Add its five fields to the table after dependencies and before consumers. Include the task being corrected, first reproducible step and objective acceptance evidence. Keep Markdown table cells free of literal pipes. Review the resulting dependency graph with `check` and `next`. Record scope changes in the [decision log](../docs/DECISIONS.md).
