# Known limitations

What KazProof cannot do, does only in part or was never tried with. The [evidence](../evidence/README.md) of each stage has more details. If something is missing here, that is a defect of this page.

## Never tried

- **A real audit.** Everything was built and tested with invented data. KazProof was never run on the private archive of the owner, and nothing out of it went into the program or its tests (decision P02).
- **An AI service with a key of its own.** The two web interfaces follow published descriptions and ran against an invented service (P03). The programs `claude` and `grok` of the owner's computer did judge, with invented documents only. [The judge](#the-ai-judge) says how well. The 60 cases of the older trial of suggestions have one author, who also wrote this program, and say nothing about any model.
- **A real connector and a real CI service.** The connector and the change checks ran on this computer with counterparts written for the tests (P04). Of the agents, only Claude Code followed the instructions of KazProof to the end. Codex, Grok and OpenCode read the same open format for skills according to their own descriptions, and nobody tried them with it here.
- **Other people.** Two language models that the builder started tried the guides and attacked the program. No person but the builder has used a guide, labelled a set, judged a translation or reviewed a result. An Arabic speaker should review the vocabulary, the labelled sets and the Arabic texts.
- macOS, Podman, network drives, a loss of power, screen readers and browsers other than one Chromium.
- A type checker. None was installed, and nothing was downloaded.

## The AI judge

- **An AI can be wrong, also with a true quotation.** KazProof checks letter by letter that the quoted words stand in the named file. It cannot check whether the conclusion follows from them. A person can overrule every answer.
- **The numbers come from four invented collections** that the builder wrote, with an answer sheet that the model did not see. Real documents are less tidy. [Evidence](../evidence/S13.md) has the numbers for each model.
- Smaller models miss more in program code and in traps. The page shows which model answered.
- A mistake that no other document contradicts is not found. Neither is one in a document that could not be read, and KazProof names these.
- What the judge reads goes to the company of the model. The person agrees to that for each project and each program. Passwords and addresses are taken out as far as KazProof knows their form.
- An AI program changes with its updates. KazProof reads what the program reports about its tools and stops if one is there. It cannot see what a program does not report.
- An old finding has an answer only if KazProof finds a sentence on the page that it can compare with the old one. The others say **Not judged**.
- The answers of one model are not repeated by a second one.

## What it understands

- **Rules see words, values and scope, not meaning.** A paraphrase without a common word is not matched. A wrong explanation in words that no rule covers is not found. Everything that no rule can decide waits for a person, and real collections can have much of that.
- Vocabulary exists for English and Arabic. Pages in other languages are read, and their statements wait for a person.
- A plan is recognized by its noun. Other limits, such as `for new customers`, `in Germany` or `versions 3 and 4`, are only noticed if the project declares them. The same is true for a plan that only a heading of the governing document names.
- **Arabic pages are compared with English rules only by known words.** In a made-up collection about lanterns, breweries and similar things, 29 of 1,145 Arabic sentences found a rule, and one of these was the wrong one. When the project listed its words in `[[terms]]`, 997 found the right one and 49 a wrong one. `compare` says how many found nothing. `translations` covers pages that are translations of others.
- In a collection of similar pages, a page without a rule can be paired with the rule of a neighbor. [The measurements](PERFORMANCE_REPORT.md) say how often. A person has to dismiss such a pair.
- `compare` without a governing document reports harmless differences too, such as the dates in a list of decisions.
- Command lines are read only from Python programs that use `argparse`, `click` or `typer`. Limits that a program computes stay open. Symbols are found only in Python, other code by key, line or quotation.
- A default that stands in plain words without code format is only compared right behind "default … is".
- A setting does not say whether it is a limit. Whoever links it says so with `--limit`.
- A wrong name with the right number counts as a statement without a rule. A paragraph that stands twice on a page of a site is not reported.
- An extracted statement with evidence from a person stays beside a recorded one for the same sentence.
- Site pages are read without running their scripts. Some selectors, colors and sizes are not judged. Pages that nobody links to, lists or expects are not found.

## Files

- Recognized text can be wrong with a high confidence, and headings are often missed there. The recognition program is one that the operator installs and permits. It runs with the rights of the operator.
- PDF: a lone sign at the edge of an Arabic cell can stand on the wrong side. Tables without lines are read row by row, which is told. Pictures stored as JBIG2, JPEG 2000 or byte-aligned fax are not recognized. Text that something else covers is not noticed.
- Excel: values that depend on today through other cells, and texts that conditional formats hide, are not noticed. Word: a style with an unusual name can count as a heading. PowerPoint: tried with files of other programs only.
- There is no reader for OpenDocument, RTF, EPUB, AsciiDoc, LaTeX, Org, Textile, wiki text, notebooks, mail, Pages, Numbers and the Office formats before 2007. Such files are named and make the result incomplete. A site that only links to one leaves it out, listed with the rule `no page`.
- What stands inside a frame, a video, a canvas, a formula or a drawing with words on a web page is not read. The page counts as read in part.
- Files without lines cannot be corrected by a patch.

## Reports

- The PDF has no tags for screen readers. The HTML report is the accessible one. The PDF depends on the fonts of the computer, needs about 820 MB of memory for 5,000 findings, and draws scripts such as Devanagari letter by letter, which it says.
- Explanations by rules stay English in an Arabic report if the catalog has no translation for them.
- The filters of the HTML report need a browser that knows `:has()`.
- SARIF was checked against the text of the specification and not against the official schema.
- A report for others quotes the statements as they are. Whether a page itself says something private, only a reader can tell.

## People and rights

- **Names are what the operator types.** KazProof keeps the editor, the verifier and the approver apart. It cannot prove who sits at the keyboard, and one person can use two names. Capital letters, blanks and characters that nobody sees make no other person, but a letter of another alphabet that looks the same does.
- After a portable export and import, all history shows the importer as author and one time. Whoever imported a workspace cannot approve the exceptions in it.
- The state folder holds everything, also what `--as` hides. Only the results are safe to hand over. Numbers of events and revisions can tell that something exists.
- With `--as`, histories follow the rights of today and not those of the past. A cause that nobody confirmed can have another ID for another reader, and after a right comes back one finding can stand in two causes. If only one of several governing documents is closed, the answer does not say so.
- Withheld content is not erased. It stays in the database, in backups and in reports that were written before.
- A connector that does not say which names are hidden makes a missing document count as hidden and not as deleted.
- An agent with a console can run every command. Only the rights of the computer prevent that. The server for agents runs with the rights of the operator, and what it returns goes to the agent and its model.
- Texts that try to instruct a model are found by patterns. A new attack can mislead a model. Its answer remains a suggestion that has to stand up to its sources, and it never decides, connects or starts anything.
- Private texts are found by patterns and by the words that a permission names. A secret in an unusual form is not found.
- An isolated place for examples is as strong as Docker, bwrap and the kernel. Only Linux examples can run. An example can write its own results.

## Corrections

- A rule rewrites a sentence only if it has one number in digits. Everything else needs a writer.
- Generated references read Python command lines, settings and registry files.
- `reference` works on the last capture. `fix applied` and `fix verify` begin again if they are interrupted.
- Other documents that contradict corrected words are only seen if the project uses `compare`.
- If somebody corrects a sentence and adds its former words to another part of the same page, the place counts as not corrected.

## Operation

- **One computer and one writer.** There is no service, no queue and no lock over a network.
- KazProof sends no message and starts nothing by itself. A scheduler has to run it, and an exception that is over is noticed at the next run.
- **One changed sentence repeats the comparison of the whole collection.** See [the measurements](PERFORMANCE_REPORT.md).
- The history only grows. Nothing can be erased except by a new workspace. A saved copy is always whole, and old ones are not removed.
- A part of the database that holds nothing can be overwritten without being noticed. Everything that holds something is checked by `workspace check`.
- The history is a chain and not a signature. Somebody who can write to the state and to the saved copy can build another one.
- An interrupted run whose sources change before it goes on does not report the changes that the first part had found. The answers are right.
- `watch` tells only once that a source was never read, if others were. The report names it only if nothing was examined at all.
- The setup program exists for Windows only. On Linux and macOS the package is installed with pip, and `kazproof app` opens the window in the usual browser.

## Window

- **No person has used it.** The newcomers, attackers and editors of S13 were agents that the builder started. They found and corrected much, and they share the builder's blind spots. The Arabic of the window, the guide and the prompts was read by no Arabic speaker.
- **The Arabic guides were written by a Claude agent.** Tests compare their structure, code, links and numbers with the English pages, not what the sentences mean. The five pages for builders and the files in `handoff` are in English only.
- Tried with Chrome and Edge on Windows. The server, the actions and the guides also ran on Linux. No other browser, no screen reader, no touch screen, no screen with strong scaling.
- **The setup was tested with stand-ins** for the registry, the Start menu and `winget`, and its windows on a desktop that nobody sees. A real click in the Start menu, a real download of Python or another program, Smart App Control, a second account and Windows in Arabic were never tried. The setup file is not signed, so Windows warns about it.
- The window serves one person on one computer. Whoever can run programs under the same account can use it, as with every program. On Linux, other accounts can read the one-time word of a start in the list of processes. The address that `--no-browser` prints holds the key until the window ends.
- Some sentences that the program writes stay English in the Arabic window: messages of the readers about damaged files, some explanations of rules and some refusals. The page then says that these are the words of KazProof in English.
- Places in Word and PDF files have no lines. Words that stand twice in such a file cannot be named as evidence for one of the two places.
- A general rule beside one for a narrower group in the same section is no contradiction any more. Still listed: an exception written as "Business customers can only …". No longer understood: a page that only says whom it does not serve.
- With tens of thousands of open differences the first look at the overview takes many seconds. After that the window keeps what it read.
- After a program was ended by force, folders named `.tmp-*`, `.kazproof-backup-*` and `kazproof-window-*` can stay behind. They harm nothing, and `workspace tidy` names what can go.
- **Chrome and Edge sign in to Windows with an empty password when they start with a new profile**, to find out whether the account has one, and Windows counts that as a wrong password. The tests of the window started a browser with a new profile for each class, and on the builder's computer that locked the account of its user many times in one evening. The window did the same once at its first start. A profile now says before the start when the password was looked at, and the browser then does not ask. This was proven with Chrome and Edge of December 2026 on one computer by the count of wrong passwords. Another version of a browser can behave differently.
- **A prompt for an agent asks and cannot force.** KazProof refuses the name `agent` wherever a person answers for something, and an agent can lie about its name. The checksum in the prompt comes from the same folder as the package, so it finds damage and no forgery. No agent of another maker was given a prompt.
- Once, a class of three tests ended with an empty answer where JSON was expected. It never came again, and its cause was not found.
- Without a font that has Arabic letters, a PDF report fails with a sentence about `--font`, which a person at the window cannot follow. The page "What KazProof needs" names the font.

## Change checks

- Merge drivers, filters and submodules of a repository are not applied. Git 2.38 is needed.
- A change can edit the workflow that checks it. The [guide](../docs/CHECKS.md) says what follows.
- Limits count findings, not places or causes.
- Decisions of people are only known with `--state-dir`.
