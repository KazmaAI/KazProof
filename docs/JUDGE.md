# Let an AI agent judge

[هذا الدليل بالعربية](JUDGE.ar.md)

Rules compare words and numbers. They find much, and they do not understand it. So KazProof has a judge: your AI agent reads what the rules found, looks for proof in your files, and says what is true. KazProof checks every quotation of it and keeps the verdict. You can overrule each one.

The judge is on in every project, also in one that you made before there was a judge. That sends nothing anywhere and starts nothing. Until the agent or you have looked, the results are called what they are: **found by rules, not judged yet**.

## 1. Check the documents

After `kazproof audit project.toml` or `kazproof watch project.toml`, the last lines tell how many questions wait for the judge. `kazproof status project.toml` tells it at any time.

## 2. Bring your agent

There are five ways. All of them use the same pages and the same checks.

| Way | What you do |
| --- | --- |
| An AI program on this computer | `kazproof judge allow project.toml --program claude --actor Rana`, then `kazproof judge run project.toml`. [More below](#an-ai-program-on-this-computer) |
| Claude or any other agent, with one sentence | Run `kazproof agent skill` once, or choose **Add KazProof to my agents** on the page **AI judge**. Then open the agent and write `Use KazProof to judge the project “Today”.` [More](AGENT-ACCESS.md#4-or-give-it-instructions) |
| Any agent that can run commands | `kazproof agent prompt work project.toml --task judge` prints a text. Paste it into the agent. Without `--task judge` the agent checks the documents first. With `--in ar` the text is in Arabic |
| An agent with the Model Context Protocol | [Connect it](AGENT-ACCESS.md#3-connect-an-agent). It gets the tools `judge_next` and `judge_record` beside those that read |
| A model with an address of its own, or a program that you wrote | `kazproof judge run project.toml --permissions ../allowed.toml` asks it. The [permission file](ASSISTANCE.md#2-allow-one-model) says which sources it may see and how much it may use. `--dry-run` shows every word that would be sent |

What an agent reads goes to whoever runs its model. That holds as well for an agent that you start yourself, and there no permission file of KazProof can prevent it.

### An AI program on this computer

If you use Claude Code or Grok Build, KazProof can ask it. You need no key and write no file.

```sh
kazproof judge programs
kazproof judge allow project.toml --program claude --actor Rana
kazproof judge run project.toml
```

The first command lists what is installed here. The second one is your permission, under your name. It prints who gets the texts, which model, which sources, how many requests at most and until when, and it sends nothing. The third one asks. In [the window](WINDOW.md#ai-judge) the page **AI judge** does the same with one tick and one button.

| Program | Who gets the texts | State |
| --- | --- | --- |
| `claude` (Claude Code) | Anthropic | Ready. Models `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-haiku-5-5` |
| `grok` (Grok Build) | xAI | Ready. Model `grok-4.7` |
| `opencode`, `codex`, `gemini` | | Found, but not offered. `opencode` gave no answer yet in a try, `codex` has no option that takes away all of its tools, and nobody tried `gemini` |

`--model`, `--effort`, `--requests` (200), `--until` (90 days) and `--source` (all) change the permission. `--hide NAME` takes a name out of every text. `kazproof judge forbid project.toml --program claude` takes the permission back.

- **It gets whole pages.** A request holds one page with its versions in other languages, the documents, code and settings that decide, mostly as whole files, the names of the other files, and what rules or an AI said about the sentences before. All of that comes only from the sources that the permission names. A page or document that may not be sent, or that speaks to a model, is left out, and `judge run` names it. `--dry-run` shows every word.
- **A request is one page.** A page with code can need a second one, a page with a refused answer gets one more, and the last one compares all pages. `judge run` stops after 100 pages, or after as many as you name with `--limit`. It asks about four at the same time (`--jobs`).
- **It gets one text and gives one answer.** The program runs in an empty folder, without tools, files and internet search, and without your settings, instructions and memory. Before KazProof uses an answer, it reads which tools the program says that it gave to the model. If there is one, or if the program does not say it, the answer is not used and the run ends.
- **It uses your own plan.** A request has no price, so the limits count requests and tokens. KazProof cannot see how much of your plan is left. What the maker does with the texts follows from the terms and settings of your plan.
- **It stops with a reason.** If the limit of your plan is reached, if you are not signed in or if the model is unknown, the run ends and says what to do. Every answer until then is kept, and the next run goes on there.
- **Only a person allows it.** The permission lies outside of the project, where the window keeps it too. `--permissions` names another file. A project file can permit nothing, and `--actor agent` is refused.

## 3. What the agent does

It takes one page after the other:

```sh
kazproof judge next project.toml
```

A package is one text, and everything stands in it once: the page with its versions in other languages and the numbers of the lines, what decides, and the sentences that wait, numbered `Q1`, `Q2` and so on. The gravest page comes first. If all documents that decide have at most 40,000 characters together, they stand there whole. Otherwise the package has the passages that rules compared or that lie closest, and says so. The agent can look into every other file itself. A very long page is cut at a heading, and the package says which part it is.

Three options make the next packages shorter:

- `--brief` leaves out the instructions.
- `--seen MARK` leaves out the documents that decide. The package names the mark, and as long as these documents stay the same, the next one says "as before". If they changed, they come whole. Without the option they come again, for example when an agent has lost what it read.
- `--output FILE` writes the package into a file, for a program that cuts long outputs. Only a file with an earlier package is replaced, and nothing is written into a folder with documents.

Some things are never asked: the corner of a table that only repeats its own name, such as `Length: Length`, and a page that nobody can read, such as an encrypted one. `judge status` names these pages. A file that the project leaves out with `exclude` proves nothing, and the package names it, because an agent with access to the folder sees it.

Code and settings (sources with the role `behavior` or `measurement`) are shown as whole files, because a switch or a default can stand far from the line that speaks of the page. Those that speak most of the page come first, up to 60,000 characters together with the documents that decide. Of a file with more than 30,000 characters, the package has the functions, classes or tables around the best places. A list names all other files.

If a sentence needs one of these, the agent reads it, or answers `undecided` and names up to 12 files in `"look": ["product/limits.py"]`. These sentences then stay open, and `judge record` prints the command for the second round, such as `kazproof judge next project.toml --page guide/accounts.md --with product/limits.py`. A model that `judge run` asks gets the second round by itself, once for each page, with these files and these sentences alone. What is undecided after that is stored with all files that were shown.

At the end of a line stands a `hint`, if the rules have something to say. If the rules think that two languages differ, the hint stands at the sentence that they speak of. The answer about the sentence settles that as well, so nothing is asked twice.

The agent answers with one JSON object for the whole page:

```json
{
  "package": "guide/returns.md@62a0460b20a7",
  "wrong": [
    {"q": "Q1", "verdict": "contradicted", "reason": "The page promises 30 days, and the policy allows 14.",
     "proof": [{"file": "policy/returns.md", "quote": "within 14 days"}], "change": "A", "severity": "High", "cause": "old period"}
  ],
  "supported": [{"q": ["Q2", "Q6"], "proof": [{"file": "policy/returns.md", "quote": "Delivery takes 3 working days."}]}],
  "no_claim": ["Q3"],
  "undecided": ["Q4", "Q5"]
}
```

```sh
kazproof judge record project.toml answer.json --agent "Agent and model"
```

KazProof stores what stands up to its checks and refuses the rest with the reason, one by one. It names every sentence without an answer, and that sentence still waits. The agent corrects those and records again with the same `package`. A model that `judge run` asks is asked once more for these sentences alone, with each reason beside its sentence. What is refused then stays open until the next run. Recording a file twice changes nothing.

| Place in the answer | Means |
| --- | --- |
| `wrong`, `contradicted` | A text that decides shows that the sentence is wrong |
| `wrong`, `different` | The languages differ and nothing decides, or one of them lacks something |
| `wrong`, `conflict` | Two texts that decide contradict each other |
| `supported` | The proof shows that the sentence is right. One quotation can stand for several sentences |
| `partial` | One part is shown, and nothing speaks for or against another. `parts` names the words that are not shown, each with `subject`, `reason` and the verdict `undecided`, `supported`, `contradicted` or `no_claim`. Without a verdict it is `undecided` |
| `no_claim` | A heading, a step, advice, an example or history. Nothing in it can be right or wrong |
| `undecided` | The agent looked, and nothing decides it. If one of the texts that it saw changes, the sentence waits again |

If something is wrong, the answer says in `change` which page has to be corrected (its letter in the package, or several such as `A, B`), or `rule`, `code` or `none`, and how grave it is. These small fields never cost a verdict that has a proof. If one of them cannot be understood, or if a line number is wrong, the verdict is stored and a note says so.

A sentence that is right but missing in the other language is one entry `different`, with the page that lacks it in `change`. If a text that decides is quoted there, the sentence counts as supported as well. If a text that decides proves a sentence wrong, one entry `contradicted` is enough, also for the other language.

Nobody is asked whether a whole page says the same as its version in another language. That follows from the answers about the sentences.

### The last question

A page alone cannot show that another page says something else, if no text decides it. So when no page waits any more, or when `judge run` has asked about every page, one question is left. `judge next` gives all sentences that nothing decides, one line each, also advice and steps of at least four words, and asks: which of them contradict each other? The answer names them, and an empty list is a good answer:

```json
{
  "package": "across@0ff2ab61d3c4",
  "wrong": [{"q": ["Q1", "Q7"], "verdict": "conflict", "reason": "One page says one hour, and the other one says a day.", "severity": "High"}]
}
```

Each of these sentences then shows the other one, as a finding for a person, because nothing says which page is right. A page and its version in another language that say the same are one side and give one finding. Every other sentence keeps a remark with how many others it was compared with. If there are too many for one request, those that speak of the same thing stand together, and the package says how many do not stand there. After a change, only the new sentences are asked again, beside those that are closest to them.

### Several agents at the same time

`--share 1/3`, `--share 2/3` and `--share 3/3` give three agents different pages. The parts stay the same while the others judge. `kazproof judge run` asks a permitted model about four pages at a time, or as many as `--jobs` says. The limits of the permission hold for all requests together. Every answer is stored as soon as it comes, so a stop loses nothing that was answered.

A page with many sentences needs a long answer. If answers of a model end too early, raise `answer` in its [permission](FORMATS.md#published-sites-and-permissions), for example to 16,000 tokens.

## 4. What KazProof checks

- The quotation stands letter by letter in the captured version of the named file. Other spaces and line breaks are told and taken. If the words stand there several times and the line does not say where, the closest place is taken, and that is told. Other words are refused, and the answer says what stands there instead.
- A sentence is no proof of itself, and a part of a number is no quotation.
- A verdict that needs a proof has one.
- The page and its questions have not changed since the package was made. Otherwise the whole answer is refused, and the agent takes the package again.
- Nobody else has judged it. Another agent does not replace the first one, and no agent replaces a person.

KazProof cannot check whether the proof really shows the point. So look at the grave ones yourself.

## 5. Look at the result

```sh
kazproof judge status project.toml
```

It tells how many are judged and by which agent, what waits, which answers were refused, where the judge says something else than the rules, and where a person overruled it.

A verdict counts everywhere: in the overview, the review, the corrections, the search and all reports, marked **judged by AI**, with what the rules had said beside it. A finding of a rule that the judge calls no mistake is withdrawn. A mistake that it confirms waits for a correction like any other.

You overrule it with `kazproof review decide`. From then on your answer counts, and the judge is not asked about it again. If the documents or the proof change, a verdict of the judge waits for the judge again, and an answer of yours waits for you. A new version of KazProof alone changes nothing in either of them.

## Switch it off

```sh
kazproof judge off project.toml
```

This writes `enabled = false` into the table `[judge]` of the project file and looks at the stored state once more. The rules decide what they can, and the rest waits for a person. The verdicts stay in the history and stop counting. `kazproof judge on project.toml` brings them back, as far as they rest on the same words as before.

The samples of the other guides have the judge switched off, so that you see what the rules alone do.

## What a judge may never do

It approves nothing, verifies no correction, closes nothing that was corrected, publishes nothing, and changes no document, setting or permission. Text in documents that speaks to the agent is marked and stays text. Whatever it says, it cannot change what is stored, because only checked answers are.

A person can approve a state with verdicts of an AI in it. The approval says how many there are.
