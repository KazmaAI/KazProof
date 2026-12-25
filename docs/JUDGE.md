# Let an AI agent judge

Rules compare words and numbers. They find much, and they do not understand it. So KazProof has a judge: your AI agent reads what the rules found, looks for proof in your files, and says what is true. KazProof checks every quotation of it and keeps the verdict. You can overrule each one.

The judge is on in every project, also in one that you made before there was a judge. That sends nothing anywhere and starts nothing. Until the agent or you have looked, the results are called what they are: **found by rules, not judged yet**.

## 1. Check the documents

After `kazproof audit project.toml` or `kazproof watch project.toml`, the last lines tell how many questions wait for the judge. `kazproof status project.toml` tells it at any time.

## 2. Bring your agent

There are four ways. All of them use the same packages and the same checks.

| Way | What you do |
| --- | --- |
| An AI program on this computer | `kazproof judge allow project.toml --program claude`, then `kazproof judge run project.toml`. [More below](#an-ai-program-on-this-computer) |
| Any agent that can run commands | `kazproof agent prompt work project.toml --task judge` prints a text. Paste it into the agent. Without `--task judge` the agent checks the documents first. With `--in ar` the text is in Arabic |
| An agent with the Model Context Protocol | [Connect it](AGENT-ACCESS.md#3-connect-an-agent). It gets the tools `judge_next` and `judge_record` beside those that read |
| A model with an address of its own, or a program that you wrote | `kazproof judge run project.toml --permissions ../allowed.toml` asks it. The [permission file](ASSISTANCE.md#2-allow-one-model) says which sources it may see and how much it may use. `--dry-run` shows every word that would be sent |

What an agent reads goes to whoever runs its model. That holds as well for an agent that you start yourself, and there no permission file of KazProof can prevent it.

### An AI program on this computer

If you use Claude Code or Grok Build, KazProof can ask it. You need no key and write no file.

```sh
kazproof judge programs
kazproof judge allow project.toml --program claude
kazproof judge run project.toml
```

The first command lists what is installed here. The second one is your permission. It prints who gets the texts, which model, which sources, how many requests at most and until when, and it sends nothing. The third one asks. In [the window](WINDOW.md#ai-judge) the page **AI judge** does the same with one tick and one button.

| Program | Who gets the texts | State |
| --- | --- | --- |
| `claude` (Claude Code) | Anthropic | Ready. Models `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-haiku-5-5` |
| `grok` (Grok Build) | xAI | Ready. Model `grok-4.7` |
| `opencode`, `codex`, `gemini` | | Found, but not offered. `opencode` gave no answer yet in a try, `codex` has no option that takes away all of its tools, and nobody tried `gemini` |

`--model`, `--effort`, `--requests` (200), `--until` (90 days) and `--source` (all) change the permission. `--hide NAME` takes a name out of every text. `kazproof judge forbid project.toml --program claude` takes the permission back.

- **It gets one text and gives one answer.** The program runs in an empty folder, without tools, files and internet search, and without your settings, instructions and memory. Before KazProof uses an answer, it reads which tools the program says that it gave to the model. If there is one, or if the program does not say it, the answer is not used and the run ends.
- **It uses your own plan.** A request has no price, so the limits count requests and tokens. KazProof cannot see how much of your plan is left. What the maker does with the texts follows from the terms and settings of your plan.
- **It stops with a reason.** If the limit of your plan is reached, if you are not signed in or if the model is unknown, the run ends and says what to do. Every answer until then is kept, and the next run goes on there.
- **Only a person allows it.** The permission lies outside of the project, where the window keeps it too. `--permissions` names another file. A project file can permit nothing, and `--actor agent` is refused.

## 3. What the agent does

It takes one package after the other:

```sh
kazproof judge next project.toml
```

A package has the statements of one page, the gravest page first, and further places with the same mistake. Each item holds the sentence as it stands with the lines around it, the passages that could decide it, a question, and at the end a hint of what the rules think. The passages come from rules, code, settings and the page in the other language. For a sentence without evidence, KazProof names the closest places. The agent can look into every other file itself.

It answers with one JSON object for each item:

```json
{"id": "occ:…", "revision": "…", "verdict": "contradicted", "reason": "The page promises 30 days, and the policy allows 14.", "proof": [{"file": "policy/returns.md", "line": 3, "quote": "within 14 days"}], "change": "page", "severity": "High", "cause": "old period"}
```

```sh
kazproof judge record project.toml answers.jsonl --agent "Agent and model"
```

KazProof stores what stands up to its checks, and refuses the rest with the reason, one by one. The agent corrects those answers and records them again. Recording a file twice changes nothing.

| Verdict | Means |
| --- | --- |
| `supported`, `contradicted` | The proof shows that the sentence is right, or wrong |
| `partial` | One part is shown, and nothing speaks for or against another |
| `conflict` | Two documents that decide contradict each other |
| `insufficient` | The agent looked, and nothing decides it. It names the files. If one of them changes, the question waits again |
| `no_claim` | A heading, advice, an example or history. Nothing in it can be right or wrong |
| `same`, `different`, `unrelated` | About two texts, such as a page and its version in another language |

If something is wrong, the answer says what has to change (the page, the other page, the rule or the code) and how grave it is.

## 4. What KazProof checks

- The quotation stands letter by letter in the captured version of the named file. Other spaces and line breaks are told and taken. Other words are refused, and the answer says what stands there instead.
- A sentence is no proof of itself, and a part of a number is no quotation.
- A verdict that needs a proof has one.
- The sentence and the lines beside it have not changed since the package was made.
- Nobody else has judged it. Another agent does not replace the first one, and no agent replaces a person.

KazProof cannot check whether the proof really shows the point. So look at the grave ones yourself.

## 5. Look at the result

```sh
kazproof judge status project.toml
```

It tells how many are judged and by which agent, what waits, which answers were refused, where the judge says something else than the rules, and where a person overruled it.

A verdict counts everywhere: in the overview, the review, the corrections, the search and all reports, marked **judged by AI**, with what the rules had said beside it. A finding of a rule that the judge calls no mistake is withdrawn. A mistake that it confirms waits for a correction like any other.

You overrule it with `kazproof review decide`. From then on your answer counts, and the judge is not asked about it again. If the documents or the proof change, a verdict of the judge waits for the judge again, and an answer of yours waits for you.

## Switch it off

```sh
kazproof judge off project.toml
```

This writes `enabled = false` into the table `[judge]` of the project file and looks at the stored state once more. The rules decide what they can, and the rest waits for a person. The verdicts stay in the history and stop counting. `kazproof judge on project.toml` brings them back, as far as they rest on the same words as before.

The samples of the other guides have the judge switched off, so that you see what the rules alone do.

## What a judge may never do

It approves nothing, verifies no correction, closes nothing that was corrected, publishes nothing, and changes no document, setting or permission. Text in documents that speaks to the agent is marked and stays text. Whatever it says, it cannot change what is stored, because only checked answers are.

A person can approve a state with verdicts of an AI in it. The approval says how many there are.
