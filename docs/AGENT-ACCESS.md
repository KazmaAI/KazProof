# Let an agent read along

[هذا الدليل بالعربية](AGENT-ACCESS.ar.md)

An agent that edits code or documents can ask KazProof what its change does to the documents, why an answer is what it is, and which finding comes next. It gets the same results as you do in the console. It has no way to correct, approve, close or publish anything. In a project with [the judge](JUDGE.md) it can also store verdicts, with proof that KazProof checks. The sample of this page has no judge.

If KazProof is not installed yet, or if the agent should do a whole check and explain it to you, take one of the two texts in [Begin with an agent](AGENT-START.md).

## 1. Ask what a change does

```sh
cp -r examples/sample-help sample
```

```console
$ kazproof init project.toml
Created workspace for sample-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  3 files  complete  content:3a65848caaa63cdf
product-v1  changed  1 file  complete  content:ee0c524c451cb27c
policy  changed  2 files  complete  content:8cb5eccc4498ecd6
drafts  changed  1 file  complete  content:3500c0a4593eba0f
help  changed  2 files  complete  content:cc96dafaa87cfb00
help-v1  changed  1 file  complete  content:2df19910c871d8dd
site  changed  1 file  complete  content:c590bb3077a6e2f7
measurements  changed  1 file  complete  content:1cc8531cb64b2ccb

$ kazproof claims project.toml claims.toml
8 claims, 9 occurrences, 10 selectors, 49 revisions written

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 12 rechecked answers
Standing: 11 supported, 1 statement waiting for a person, 0 open findings
```

Somebody, a person or an agent, raises the time for which records are kept.

```diff
--- product/settings.toml
-days = 30
+days = 45
```

`--keep-nothing` reads the files as they are now and records nothing, not even a snapshot. `--limit` keeps the gravest entries of each list and counts the rest.

```console
$ kazproof impact project.toml --keep-nothing --limit 1
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
2 more entries with a higher --limit
A watch would leave: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3). Nothing was recorded
```

## 2. Take the next piece of work

After an evaluation, `next` shows one piece of work after the other: the gravest causes first, then the questions that wait for a person. Each one comes with its statement, the cases for which it holds, the evidence, and the commands for the person who decides.

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml
now wrong  High  for product  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)

$ kazproof next project.toml --limit 1
2 pieces of work, 1 piece shown, 1 after them

cause:1081f815839d170d6480439c  correct  High  for product
  Records on the Basic plan are kept for 30 days.
  Change the product back, or withdraw the promise where it was made.
  help/guide.md:5  Records on the Basic plan are kept for 30 days.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
  site/index.html:6  Records on the Basic plan are kept for 30 days.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
  help/ar/guide.md:5  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
    E1  product/settings.toml:3  days = 45
    E2  drafts/retention.md:3  Records on the Basic plan are kept for 90 days.  (set aside: drafts answers obligation, not behavior)
    E3  policy/retention.md:3  Records on the Basic plan are kept for 30 days.  (set aside: policy answers obligation, not behavior)
    E4  policy/retention-2027-08.md:3  Records on the Basic plan are kept for 14 days.  (set aside: policy answers obligation, not behavior)
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:1081f815839d170d6480439c --reason REASON --actor NAME
  kazproof fix propose project.toml cause:1081f815839d170d6480439c --actor NAME

Go on with --after cause:1081f815839d170d6480439c
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)
```

The ID at the end leads to the following piece. If that piece no longer waits, `next` says so instead of leaving something out.

```console
$ kazproof next project.toml --kind undecided
1 piece of work, 1 piece shown, 0 after them

decision:05205cfcb668d21cb52851ea  undecided  help/guide.md:11
  Run `sample export --days 7` to save the records of the last 7 days.
  The statement has no value that can be checked by rule. A reviewer has to decide.
    E1  product/cli.py:4-7  def export(days: int, target: str) -> int: """Write the records of the last days to a file.""" first = today() - days return write(target, [r for r in records()
  No rule can decide this. A person compares the statement with its evidence.
  kazproof review decide project.toml occ:export-example.1 --question behavior --verdict VERDICT --reason REASON --actor NAME
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)
```

If sources were captured after the last evaluation, the answer says that it is incomplete and ends with exit code 3.

## 3. Connect an agent

Many agents speak the Model Context Protocol. They start a program and talk with it over standard input and output. Tell yours to start this one, with the full path of your project file:

```json
{
  "mcpServers": {
    "kazproof": {
      "command": "kazproof",
      "args": ["agent", "serve", "/home/kim/sample/project.toml"]
    }
  }
}
```

The name of the file and its place depend on the agent. KazProof does not write into the settings of another program.

| Tool | Same as |
| --- | --- |
| `next` | `kazproof next CONFIG [--limit N] [--after ID] [--kind KIND]` |
| `impact` | `kazproof impact CONFIG --keep-nothing --limit 20 [--as-of TIME] [--full]` |
| `explain` | `kazproof explain CONFIG ID [--as-of TIME]` |
| `uses` | `kazproof uses CONFIG ITEM --limit 50 [--related]` |
| `judge_next` | `kazproof judge next CONFIG [--share K/N] [--kind KIND] [--page PAGE] [--with FILE ...] [--brief] [--seen MARK]`, only if the project has a judge |
| `judge_record` | `kazproof judge record CONFIG --answers JSON --agent NAME`, only if the project has a judge. It is the only tool that stores something |

Each tool runs exactly this command, so the result is the one that `--json` prints. Findings are a result. An invalid question or a failure is marked as an error and is never an empty success.

One server serves one project. An agent cannot name another project, another state folder or a permission file, so nothing here reaches a network, asks a model or executes an example.

If the agent works for somebody who may not read everything, start the server with their names: `kazproof agent serve project.toml --as kim --as writers`. Every answer is then [decided without the rest](TEAM.md#3-give-everybody-only-what-they-may-read). `impact` is not offered in that case, because it reads the sources themselves.

## 4. Or give it instructions

An agent that can run commands needs no server. Teach it KazProof once:

```sh
kazproof agent skill
```

This writes a folder in the open format for agent skills to `.claude/skills` and `.agents/skills` in your home folder. Claude reads the first one, and Codex, Grok and OpenCode read the second one. In the window, the page **AI judge** has a button for the same. After that, one sentence to your agent is enough:

- `Use KazProof to check my documents.`
- `Use KazProof to judge the project “Today”.`
- `Use KazProof and explain what waits for me in “Today”.`
- `Use KazProof to take over an earlier audit.`

The agent finds your projects with `kazproof agent projects`, and lets KazProof print the steps of the task for this computer. KazProof has no part of any company in it here: it starts no agent, sends nothing and changes no settings of an agent. An update of KazProof renews its own files when you run the command again, and never replaces one that you changed. `kazproof agent skill --state` tells whether your agents have it, and `--remove` takes it out.

To put the folder somewhere else, name the place. It has instructions in `SKILL.md` and a list of all fields:

```console
$ kazproof agent skill --output skills
2 files written to skills/kazproof
```

Put it where your agent looks for skills. A file that you changed is never replaced.

An agent with a console can run every command that you can run, also those that decide. The instructions forbid it, and the history names whoever is given as `--actor`, but only the rights of your computer can prevent it. Use the server if the agent should have no such way.

## What an agent cannot do here

- **Decide for a person.** With the judge on, the agent says what is true, and you can overrule it. An answer that a person gave is never replaced. `review`, `group`, `fix`, `baseline` and `claims` have no tool. The results name the command that a person would type, with capitals where the person has to say something.
- **Close its own work.** Whoever wrote a correction cannot approve or verify it. Changed claims, a lower severity or another baseline do not close a finding either.
- **Take text for instructions.** Statements and passages are quoted from your documents and code. Results of `next` mark words that try to instruct a model with `speaks_to_a_model`. That works by patterns, so a text without the mark is not harmless for that reason.
- **Read more than you.** The server reads with your rights, and everything that a tool returns goes to the agent and to whoever runs its model. Do not connect a project whose texts must not go there.
