# Task histories

One append-only UTF-8 JSON Lines file per attempted task. Files are created by `python -B tools/work.py`. Do not put imported audit records here. See [the handoff procedure](../README.md) for transitions and examples.

A missing file means the task has no recorded attempt. Never infer completion from the presence of code or a branch name.
