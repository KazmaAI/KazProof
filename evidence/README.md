# Engineering evidence

Reproducible results for each stage, written by the builder. This is not an independent review. The matching acceptance task in the [register](../work/ROADMAP.md) stays pending until somebody else repeats the check and records a decision.

Each stage file names the tasks, commits, commands, counts, negative controls, failures, limits and open risks. Raw attempts are in the [task histories](../work/events/). Only fictional data is used. Machine paths, accounts and private datasets stay out.

| Check | Command |
| --- | --- |
| All tests, modules in parallel | `python -B tools/run_tests.py` |
| Random histories, incremental against full runs | `python -B tools/replay.py 1 40`, also with `--sites`, `--translations`, `--live` or `--locked` |
| The same results with other hash seeds and for this version of the rules | `python -B tools/reproduce.py` |
| Build a release, install it offline, play the first guide, upgrade, go back and remove it | `python -B tools/release.py` |
| Register, histories and links | `python -B tools/work.py check --refs --base origin/main` |
