# Check a change before it is accepted

Somebody proposes a change to a repository. KazProof can tell what the change does to the documents, before anybody accepts it: which statements would become wrong, which translations would no longer fit, and what the change repairs. What was wrong before is counted, but it is not blamed on the change.

The result is advice. Nothing is sent, nothing is written to the repository, and nothing of the change is executed.

## 1. Say how changes are checked

```sh
cp -r examples/change-checks sample
```

The project file has a table for this.

| Key of `[change]` | Meaning | Default |
| --- | --- | --- |
| `claims` | Files with statements and evidence that belong to the project | none |
| `extract` | Sources from which statements are read automatically | all sources that hold pages |
| `compare` | Whether statements are also compared with each other | `false` |
| `comment` | Whether the short note may be shown where people discuss the change | `false` |

```console
$ git init -q -b main

$ git add -A

$ git commit -q -m "The free plan"

$ git checkout -q -b more-files
```

## 2. Check a branch

The product shall keep more files. Somebody changes the product and the English page, and forgets the Arabic one.

```diff
--- product/limits.toml
-kept = 30
+kept = 50
```

```diff
--- guide/en/limits.md
-You can keep 30 files.
+You can keep 50 files.
```

```console
$ git commit -q -a -m "Keep more files"

$ kazproof change check project.toml --base main
Compared e14f15ce36e3 (main) with da5bfc7d98e4 (HEAD)
The rules are those of project.toml in e14f15ce36e3

New problems: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
  Medium  for docs  يمكنك الاحتفاظ بـ 30 ملفًا.
      guide/ar/limits.md:3  ar
    kept: stated 30, observed 50.
No longer wrong: 0
New open questions: 1
  recheck  guide/en/limits.md:3  You can keep 30 files.  Lost statement. the statement is no longer in en/limits.md
Found before this change: 0
```

Two things are wrong with the Arabic page: it does not say what the product does, and it does not say what the English page says. The English sentence is new, and nobody has confirmed it yet. So it is a question and not a problem.

## 3. The change does not decide how it is judged

The project file and the files with claims come from the branch that the change is made for. Otherwise a change could remove the rule that it breaks.

```diff
--- project.toml
-ar = ["ar/**"]
+ar = ["none/**"]
```

```console
$ git commit -q -a -m "Do not look at Arabic"

$ kazproof change check project.toml --base main --limit 1
Compared e14f15ce36e3 (main) with a3250029eac0 (HEAD)
The rules are those of project.toml in e14f15ce36e3
The change also edits project.toml. That did not count for this check

New problems: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
No longer wrong: 0
New open questions: 1
  recheck  guide/en/limits.md:3  You can keep 30 files.  Lost statement. the statement is no longer in en/limits.md
Found before this change: 0
1 more entry with a higher --limit
```

```console
$ git reset -q --hard HEAD~1
```

After a look at the changed rules or claims, `--policy REVISION` shows the result with them. The result then says so. This is also the way for a change that adds the first project file. Only name a revision that you trust.

What else is taken from the change? Only its content. Git delivers it from its own store of objects, so the files on the disk, links, filters and hooks of the repository do not count. If other changes were accepted in the meantime, the check looks at the result of a merge. If the two cannot be merged, there is no result.

## 4. Before the commit

`--staged` checks what is staged for the next commit.

```diff
--- guide/ar/limits.md
-يمكنك الاحتفاظ بـ 30 ملفًا.
+يمكنك الاحتفاظ بـ 50 ملفًا.
```

```console
$ git add guide

$ kazproof change check project.toml --staged
Compared da5bfc7d98e4 (HEAD) with what is staged
The rules are those of project.toml in da5bfc7d98e4

New problems: 0
No longer wrong: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
  Medium  for docs  يمكنك الاحتفاظ بـ 30 ملفًا.
      guide/ar/limits.md:3  ar
    kept: stated 30, observed 50.
New open questions: 1
  recheck  guide/ar/limits.md:3  يمكنك الاحتفاظ بـ 30 ملفًا.  Lost statement. the statement is no longer in ar/limits.md
Found before this change: 0
Not checked, because the base itself does not fit its claims: 1
  claims.toml  en/limits.md  the quoted text was not found
```

The Arabic page is right again. One claim was not checked: the commit before changed the English sentence, and nobody has changed the claim about it in `claims.toml`. That stays visible until somebody does. It does not count against this change.

[This hook](../examples/change-checks/integrations/pre-commit) does it before each commit. To use it, copy it to `.git/hooks/pre-commit`. To end it, delete it there. `git commit --no-verify` goes on without it once.

`kazproof impact` remains the way to look at the working copy, with everything that a workspace knows.

## 5. The files of a check

With `--output FOLDER` a check writes its result as `change.json`, a short note as `comment.en.md`, and any report that `--format` names. With `--in ar` the note is in Arabic. All files appear together at the end. A check that was stopped leaves none.

```console
$ git commit -q -m "Arabic follows"

$ kazproof change check project.toml --base main --output ../check --in en --in ar --format sarif --limit 1
Compared e14f15ce36e3 (main) with 5c0efe3f38bd (HEAD)
The rules are those of project.toml in e14f15ce36e3

New problems: 0
No longer wrong: 0
New open questions: 2
  recheck  guide/ar/limits.md:3  يمكنك الاحتفاظ بـ 30 ملفًا.  Lost statement. the statement is no longer in ar/limits.md
Found before this change: 0
1 more entry with a higher --limit

Wrote 4 files to check
```

The note holds at most ten problems and stays below the largest size that services accept. It says how many more there are. The SARIF file names each place by its path in the repository, so a service that knows this format can show the findings beside the lines.

A repetition gives the same files, byte for byte. Everything in them speaks about the moment `as_of` of the project file.

## 6. In a pull request

[This workflow for GitHub](../examples/change-checks/integrations/github-workflow.yml) checks each pull request and shows the note on the page of the job. It is a file to copy, and nothing in this repository uses it. It can only read, it gets no secrets, and it does not fail because of findings.

| Exit code | Meaning | What the example does |
| --- | --- | --- |
| 0 | Nothing new needs attention | success |
| 1 | Something new needs attention | success, with the note |
| 2 | A wrong option, project file or folder | failure |
| 3 | The check is not complete, or there is no result | failure |
| 4 | KazProof itself failed | failure |
| 130 | The check was stopped | failure |

- **Code 3 is no success.** The note then says that the check is incomplete. Reasons are a missing base, a clone without its history, a conflict, a source that cannot be read, or a branch that moved during the check.
- **Install KazProof first**, as the example does, and call it as `kazproof`. `python -m kazproof` in a checkout would run a folder `kazproof` that the change brings.
- **A change can edit the workflow file too.** Services take the workflow of a pull request from the pull request. Reviewers see that in the change. If the result has to hold against somebody who wants to deceive, run the check on a computer or in a workflow that the change cannot edit.
- **To end it**, delete the workflow file. Nothing else was set up.

## 7. A comment, if you want one

KazProof never writes to a service. It can say what a script of yours should do. Give it the comments that are there now, as the service lists them, the account that writes the notes, and the newest commit of the change.

```console
$ kazproof change comment ../check --comments integrations/comments.json --author checks-bot --head $(git rev-parse HEAD)
create  There is no note yet.
```

| Answer | When |
| --- | --- |
| `create` | There is no note yet, and there is something to say |
| `update` | The note that is there says something else, for example because the change was corrected |
| `none` | The note is there already, nothing was found, the change went on, comments are not allowed, or a source is not for everybody |

So a notification that arrives twice does not lead to a second comment. Only comments of the named account count, because anybody can copy the line that marks a note.

- `comment = true` has to stand in the project file of the base. Without it the answer is always `none`.
- If a source has `readers`, the answer is `none`, unless the check was made with `--for` and a [permission file](REPORTS.md). `--for` leaves out what the audience may not see. The exit code still counts it.
- Write comments only from a job that the change cannot edit, and make the check in that same job. A file that came out of a job of the change can say anything.

## 8. What a check knows

Without a workspace, a check builds everything from the base: it captures the sources, reads the statements, records the claims and evaluates them. Decisions of people are not in the repository, so it does not know them. `--state-dir FOLDER` starts from a workspace that you keep elsewhere, with its decisions. It is only read.

A folder in the checkout is never used as a workspace by itself. A folder that the change could have filled is refused, for the workspace and for the output.

| Source | What is compared |
| --- | --- |
| `files` and `html` | The folder in the base and in the change |
| `git` with `HEAD` | The same |
| `git` with a revision | That revision, on both sides |
| `live` | The last capture of the given workspace. Nothing is asked over the network. Without one, the check is incomplete |
| Files that Git does not hold, such as a built site | The last capture of the given workspace. Without one, the check is incomplete |

## Limits

- Large files that Git stores elsewhere are only seen as pointers, and filters of the repository are not applied.
- A merge is computed without the merge drivers of the repository. It needs Git 2.38 or later.
- Content of submodules belongs to other repositories and is not read.
- What changed between two states is compared, not who changed it. If a base branch moved during the check, the result says so and is incomplete.
- The workflow was tested with its commands in a shell, not on GitHub itself.
