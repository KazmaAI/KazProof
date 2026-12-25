# Your first audit

[هذا الدليل بالعربية](FIRST-STEPS.ar.md)

A small library tells its members in English and Arabic how long they can keep a book. One page is wrong, one translation lost a word, and then the rules change. This guide goes the whole way: find the mistakes, correct them, have somebody else confirm it, approve the result, and follow the next release. It takes about half an hour, needs no account and no connection, and ends with your own documents.

This guide types commands. If you want to work with a window and a mouse, read [the guide to the window](WINDOW.md) ([بالعربية](WINDOW.ar.md)) instead.

Everything in the boxes that begin with `$` is run by `tests/test_walkthrough.py`, so the output is the real one. Type what follows the `$`. Dates of your own computer and the codes behind `baseline:` differ from those below. All other codes are the same for everybody.

## 1. Install

On Windows, one file does it without typing anything. The next part is about that file, and [the guide to the window](WINDOW.md) goes on from there. This guide needs the lines after it, because it also uses the samples.

### Windows, with the setup file

`KazProof-Setup-VERSION.cmd` holds the whole program. Open it with a double click. It shows first what it will add, and it changes nothing before you choose Install. After half a minute KazProof is in the Start menu and opens in a window of its own.

- **Windows warns you.** The file has no signature, because a certificate costs money. The browser can ask whether you want to keep the file, and Windows then says that it does not know the publisher. Compare the checksum before you choose Run: `Get-FileHash KazProof-Setup-VERSION.cmd` in PowerShell has to give the line of the file `SHA256SUMS`. The beginning of the file can be read with any editor.
- **Smart App Control does not let it start.** It allows no exception for one program. Turning it off takes this protection from every program, so rather use the lines with `pip` below.
- **A black window appears for a moment.** It looks for Python 3.11 or later. If there is none, a box shows the command that downloads and installs Python from python.org through `winget`, and asks. Nothing is downloaded before you agree. An older Python and one from the Microsoft Store cannot be used, and they can stay. If Python is there already, you can also rename the file so that it ends with `.pyzw`. Then no black window appears.
- **It needs no administrator.** Do not start it as one, because KazProof would then belong to the account of the administrator. Everything belongs to your account: the folder `%LOCALAPPDATA%\Programs\KazProof`, the entry in the Start menu, the entry in the list of installed apps and, if you want them, a link on the desktop and the command `kazproof`. If a step does not work, everything is taken back. If somebody typed the password of another account anyway, the setup says so and adds nothing.
- **A newer version** comes with its own setup file. Quit KazProof and open it. Your projects and settings stay.
- **If somebody removed the Python that KazProof uses,** open KazProof in the Start menu as always. The setup opens instead, says so and offers to install KazProof again. If there is no other Python, it asks first whether it may download one. A small black window can appear in the taskbar for a moment at every start. It looks whether everything is there.
- **A KazProof that came with `pip`** stays beside the new one, and both can open the same projects. The command `kazproof` then starts the new one. To remove the older one, use `python -m pip uninstall kazproof`.
- **To remove it,** open the settings of Windows, choose Installed apps and then KazProof. It deletes what the setup added, and never a project, a document or Python. It asks whether the settings of the window should go as well.

### With Python

You need Python 3.11 or later and two files of a release: `kazproof-VERSION-py3-none-any.whl` is the program, and `kazproof-VERSION-guides.zip` holds these guides and the samples. Put both in a new folder and unpack the second one there. Nothing else is installed, and nothing is downloaded. In PowerShell, in this folder:

```powershell
python -m venv kazproof-env
kazproof-env/Scripts/python -m pip install --no-index (Get-Item kazproof-*.whl)
$env:Path = "$PWD/kazproof-env/Scripts;$env:Path"
kazproof --version
```

On Linux or a Mac:

```bash
python3 -m venv kazproof-env
kazproof-env/bin/python -m pip install --no-index kazproof-*.whl
export PATH="$PWD/kazproof-env/bin:$PATH"
kazproof --version
```

If the first line says on Linux that `ensurepip` is not available, a part of Python is missing. Debian and Ubuntu keep it in a package of its own: `sudo apt install python3-venv`. Then delete the folder `kazproof-env` and begin again with the first line.

The line with `Path` counts for this window only. If a new window does not know `kazproof`, enter it again. Without a release, use the program from a checkout as the [preview guide](PREVIEW.md#run-from-source) shows, and write `python -m kazproof` instead of `kazproof`.

A newer version is installed into the same environment, with `--upgrade` after `--no-index`. If it needs the stored data in another form, it says so and names the command, and it keeps a copy of the old data. To remove KazProof, delete the folder `kazproof-env`. Your projects stay as they are.

`kazproof app` opens KazProof in the browser, and [the guide to the window](WINDOW.md) shows what is there. With `--window` it gets a window of its own, if Chrome or Edge is installed. On Windows, `kazproof setup add start-menu` puts it into the Start menu, `kazproof setup add desktop` puts it on the desktop, and `kazproof setup add command` lets every new terminal know `kazproof`. `kazproof setup remove` takes each of them away again, which you do before you remove KazProof. `kazproof setup show` tells what is there.

The address of the page opens KazProof for whoever knows it, and only on this computer. A browser that KazProof starts gets an address that works once, because other programs of your account can read the command line of the browser. On Linux, all accounts can read it, so KazProof looks there from which account the page asks, and refuses any other one. On a Mac it cannot see that. The address in the terminal opens the window once as well, so do not pass it on. If you need it again, `kazproof app --no-browser` in a second terminal prints a new one.

## 2. Copy the sample

Stay in the folder that holds `docs` and `examples`.

```sh
cp -r examples/journey sample
cd sample
```

| What | Holds |
| --- | --- |
| `policy` | The rules of the library. They decide what is right |
| `product` | The settings of its program |
| `help` | What members read, in English and Arabic |
| `project.toml` | Which folder is what, and which decides about which |
| `release-2` | The files of the next release, for step 7 |

KazProof only reads these folders. It writes its own notes to a new folder `.kazproof` beside them, and reports to `reports`.

## 3. Compare the documents

```console
$ kazproof init project.toml
Created workspace for sample-library. No source was read. Continue with kazproof snapshot.

$ kazproof compare project.toml
lending  1 agrees, 1 conflict, 1 qualifier, 1 same, 1 unclear
  3 statements without a governing one, 0 governing without a page
    2 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
1 sentence repeated at 2 places

conflict  A book is returned within 21 days.  (policy/lending.md:5)
  help/en/loans.md:5  Return a book within 30 days.  comparison:c1cc90a13f8543124b67b3b0
    value: at most 30 days, governing: at most 21 days
unclear  A book is returned within 21 days.  (policy/lending.md:5)
  help/ar/loans.md:5  أعد الكتاب خلال 30 يومًا.  comparison:012ec1221f1dbd0456dc6b3a
    value: at most 30 days, governing: at most 21 days
qualifier  Only librarians can delete a member account.  (policy/lending.md:7)
  help/ar/account.md:3  يمكن لجميع الأعضاء حذف حساب العضو.  comparison:be3b5395d9ab246fefda4c61
    quantifier: all, governing: only
```

The rules say 21 days, and the English page says 30. The Arabic page says 30 as well, but across two languages KazProof is less sure that both sentences speak about the same thing, so it says `unclear`. The last entry is about another Arabic page: it says that all members can delete an account, and the rules say that only librarians can. These are proposals. A person decides whether two sentences really mean the same thing.

```console
$ kazproof review accept project.toml comparison:c1cc90a13f8543124b67b3b0 --reason "The rules decide" --actor kim
accepted  comparison:c1cc90a13f8543124b67b3b0  help/en/loans.md:5  Return a book within 30 days.
Run kazproof watch to decide them.
```

`--actor` is the name of whoever acts. In the sample these are Kim, Lee, Ann and Rita. Use your own name for your own documents.

Does the program keep the rule itself? Name the setting that decides it:

```console
$ kazproof statements project.toml --path lending.md
3 statements

policy/lending.md
  3  checkable  A member can borrow at most 5 books at a time.
      claim:c770823c6eb7c6fdf5d2ef58  no evidence
  5  checkable  A book is returned within 21 days.
      claim:a14d61fd6ef9db5de4d37ff5  no evidence
  7  checkable  Only librarians can delete a member account.
      claim:989559e1a538adbf82e82a37  no evidence

$ kazproof review link project.toml claim:a14d61fd6ef9db5de4d37ff5 --source product --path settings.toml --key loans.days --limit maximum --reason "The program lends with this setting" --actor kim
linked  A book is returned within 21 days.
  behavior: product/settings.toml:3 loans.days, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                     1
supported                        1
translations different           1
translations as the original     1
open findings                    2  (docs 1, translation 1)
not linked                       3
agree, not confirmed             2
statements waiting for a person  0
points to review in documents    2  (qualifier 1, unclear 1)
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

One statement is contradicted now, one is supported, and one translation differs. `Incomplete` means that nobody has said yet what the other seven statements rest on. Nothing was found that speaks of three of them, two differ from the policy, and two say the same as the policy and wait for somebody who confirms it. KazProof never counts any of them as right.

## 4. See what has to be done

```console
$ kazproof next project.toml --limit 2
4 pieces of work, 2 pieces shown, 2 after them

cause:bca118cd6b8b512bdf28e8ca  correct  Medium  for docs
  Return a book within 30 days.
  State “A book is returned within 21 days.” in every place, or show why the statement is right.
  help/en/loans.md:5  Return a book within 30 days.
    policy/lending.md:5: “A book is returned within 21 days” differs in value: at most 30 days instead of at most 21 days.  E1
    E1  policy/lending.md:5  A book is returned within 21 days.
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:bca118cd6b8b512bdf28e8ca --reason REASON --actor NAME
  kazproof fix propose project.toml cause:bca118cd6b8b512bdf28e8ca --actor NAME

cause:f584ce4039c85eb83f23de9d  correct  High  for translation
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
  Correct help/ar/account.md. help/en/account.md says the same as policy/lending.md:7, which decides.
  help/ar/account.md
    The passage “Only librarians can delete a member account.” differs: the restriction is missing  E1
    decides: policy/lending.md:7  “Only librarians can delete a member account.”
    E1  help/en/account.md  Line 3: The passage “Only librarians can delete a member account.” differs: the restriction is missing
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:f584ce4039c85eb83f23de9d --reason REASON --actor NAME
  kazproof fix propose project.toml cause:f584ce4039c85eb83f23de9d --actor NAME

Go on with --after cause:f584ce4039c85eb83f23de9d
Waiting for somebody who compares both sentences: 2 statements that agree with a document that decides. kazproof statements --lacking agrees lists them with both
Without evidence, but with a value, a denial or a duty: 3 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 1 supported, 1 translation different, 1 translation as the original, 3 without evidence, 2 agreeing with a document that decides, 0 statements waiting for a person, 2 open findings (docs 1, translation 1), 2 points to review in documents
```

Look at the same in a browser, with filters, in English or with `--in ar` in Arabic. Add `--open` and your browser opens it.

```console
$ kazproof dashboard project.toml
outstanding findings  2
waiting for somebody  4  (writers 4)
The audit is incomplete.

Wrote 2 files to reports/dashboard
  dashboard.en.html
  report.en.html
```

## 5. Correct it

Kim agrees that both are mistakes, and Lee asks for a correction of the first.

```console
$ kazproof group confirm project.toml cause:bca118cd6b8b512bdf28e8ca cause:f584ce4039c85eb83f23de9d --reason "Both are mistakes" --actor kim
cause:bca118cd6b8b512bdf28e8ca  1 finding for docs  Return a book within 30 days.
cause:f584ce4039c85eb83f23de9d  1 finding for translation  The passage “Only librarians can delete a member account.” differs: the restriction is missing

$ kazproof fix propose project.toml cause:bca118cd6b8b512bdf28e8ca --actor lee --output reports/patches
fix:f4f67603944de3c8a157323f  proposed  by lee  for cause:bca118cd6b8b512bdf28e8ca
  Return a book within 30 days.
  State “A book is returned within 21 days.” in every place, or show why the statement is right.

1 place: 1 right with the patch
  help/en/loans.md:5  right with the patch
    - Return a book within 30 days.
    + Return a book within 21 days.

The correction would lead to
  help/ar/loans.md  The passage “Return a book within 21 days.” says 21 days, the Arabic version says 30 days

Patches: help for 1 file. No source was changed
Wrote help.patch to reports/patches. Apply a patch in the folder of its source, for example with git apply

$ kazproof fix approve project.toml cause:bca118cd6b8b512bdf28e8ca --reason "Agrees with the rules" --actor kim
fix:f4f67603944de3c8a157323f is approved. Agrees with the rules
```

The Arabic page says 30 days as well. As long as the English page was wrong too, both agreed. KazProof says in advance that it has to follow. Lee changes both pages, and the sentence that lost a word:

```diff
--- help/en/loans.md
-Return a book within 30 days.
+Return a book within 21 days.
--- help/ar/loans.md
-أعد الكتاب خلال 30 يومًا.
+أعد الكتاب خلال 21 يومًا.
--- help/ar/account.md
-يمكن لجميع الأعضاء حذف حساب العضو.
+يمكن لأمناء المكتبة فقط حذف حساب العضو.
```

A changed page does not close anything yet. Lee reports it, and Ann, who wrote none of it, looks at the pages and confirms it.

```console
$ kazproof fix applied project.toml cause:bca118cd6b8b512bdf28e8ca --actor lee
fix:f4f67603944de3c8a157323f  awaiting_verification  by lee, approved by kim
  Return a book within 30 days.
1 place
  help/en/loans.md:5  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix applied project.toml cause:f584ce4039c85eb83f23de9d --actor lee
fix:fd37aaa3187653448c535a23  awaiting_verification  by lee
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
1 place
  help/ar/account.md  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:bca118cd6b8b512bdf28e8ca --reason "I read both pages" --actor lee
kazproof: lee wrote a part of this correction, somebody else has to verify it

$ kazproof fix verify project.toml cause:bca118cd6b8b512bdf28e8ca --reason "I read both pages" --actor ann
fix:f4f67603944de3c8a157323f  verified
  Return a book within 30 days.
1 place
  help/en/loans.md:5  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now

$ kazproof fix verify project.toml cause:f584ce4039c85eb83f23de9d --reason "I read both pages" --actor ann
fix:fd37aaa3187653448c535a23  verified
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
1 place
  help/ar/account.md  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now
```

## 6. Approve the state

```console
$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
supported                        2
translations as the original     2
open findings                    0
not linked                       5
agree, not confirmed             2
statements waiting for a person  0
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof baseline freeze project.toml --actor kim
Froze baseline:5a1f386ccfcd045bea6e1dca
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      5
cause        2
claim        16
comparison   5
coverage     5
decision     4
evidence     4
finding      2
occurrence   14
receipt      4
remediation  2
selector     4
snapshot     4
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita --reason "Release 1"
Not promoted. A clean label needs all of this resolved:
  5 statements without evidence
  2 statements that agree with a document that decides, not confirmed

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2035-12-31T00:00:00Z --reason "Release 1, the other seven follow"
baseline:91c07d35be2246f8a03d61b2  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
  open: 5 statements without evidence
  open: 2 statements that agree with a document that decides, not confirmed
```

Nothing is wrong any more, and still the state is not approved without a condition: five statements have no evidence yet, and nobody has confirmed that two others agree with the policy. Rita approves it for a limited time, and the approval says what was left open. For a full approval confirm the two with `kazproof review accept`, and link the others as in step 3 or decide them with `kazproof review decide`.

A report for others comes in the formats that you name:

```console
$ kazproof report project.toml --format html --format xlsx
State of 2027-07-01T00:00:00Z
outstanding findings  0
affected places       0
open questions        7  (agrees 2, unlinked 5)
since 2027-07-01      no change
The audit is incomplete.

Wrote 3 files to reports
  brief.en.html
  report.en.html
  report.en.xlsx
```

`--format pdf` makes PDF files as well. They need a font of your computer. If a small server has none that fits, the command says so, and `--font` names one.

## 7. The next release

The library decides on 28 days. The rules, the program and the English page follow. This command puts the files of the next release in their place:

```console
$ python release.py

$ kazproof watch project.toml
Compared with the evaluation at 2027-07-01T00:00:00Z

Changed
  help  1 passage modified
  policy  1 passage modified
  product  1 value modified

Direct effects: 1 of 3 rechecked answers
now wrong  High  for translation  help/ar/loans.md says the same in Arabic as help/en/loans.md
    help/ar/loans.md  ar
  translation: supported → contradicted. help/en/loans.md: The passage “Return a book within 28 days.” says 28 days, the Arabic version says 21 days.
  because of help/en/loans.md

In documents: 1 new point
  unclear  A book is returned within 28 days.  (policy/lending.md:5)
    help/ar/loans.md:5  أعد الكتاب خلال 21 يومًا.  comparison:012ec1221f1dbd0456dc6b3a
      value: at most 21 days, governing: at most 28 days
Standing: 2 supported, 1 translation different, 1 translation as the original, 4 without evidence, 2 agreeing with a document that decides, 0 statements waiting for a person, 1 open finding (translation 1), 1 point to review in documents
```

`watch` checks only what the change can touch. The rule and the program agree again. The Arabic page was forgotten.

```diff
--- help/ar/loans.md
-أعد الكتاب خلال 21 يومًا.
+أعد الكتاب خلال 28 يومًا.
```

```console
$ kazproof group confirm project.toml cause:7ea19e60de7f88ffe0b11e10 --reason "The page was forgotten" --actor kim
cause:7ea19e60de7f88ffe0b11e10  1 finding for translation  en/loans.md changed and a version did not follow

$ kazproof fix applied project.toml cause:7ea19e60de7f88ffe0b11e10 --actor lee
fix:5d9c90e1290ae5be7b7ff936  awaiting_verification  by lee
  en/loans.md changed and a version did not follow
1 place
  help/ar/loans.md  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:7ea19e60de7f88ffe0b11e10 --reason "I read both pages" --actor ann
fix:5d9c90e1290ae5be7b7ff936  verified
  en/loans.md changed and a version did not follow
1 place
  help/ar/loans.md  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now

$ kazproof baseline compare project.toml
Compared the last evaluation with baseline:91c07d35be2246f8a03d61b2 (provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z)

New problems: 0
No longer outstanding: 0
Outstanding in both: 0

$ kazproof baseline freeze project.toml --actor kim
Froze baseline:d84b20f6715a9cce3f0e7a18
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      7
cause        3
claim        19
comparison   5
coverage     5
decision     4
evidence     4
finding      3
occurrence   14
receipt      6
remediation  3
selector     4
snapshot     8
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2035-12-31T00:00:00Z --reason "Release 2, the other seven follow"
baseline:2e6f9b1047cd83a5f1b2906c  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
  open: 5 statements without evidence
  open: 2 statements that agree with a document that decides, not confirmed

$ kazproof baseline list project.toml
2027-07-01T09:00:00Z  audit       baseline:5a1f386ccfcd045bea6e1dca  0 open  7 unknown
2027-07-01T09:00:00Z  provisional baseline:91c07d35be2246f8a03d61b2  0 open  7 unknown
  provisional, superseded, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
2027-07-01T09:00:00Z  audit       baseline:d84b20f6715a9cce3f0e7a18  0 open  7 unknown
2027-07-01T09:00:00Z  provisional baseline:2e6f9b1047cd83a5f1b2906c  0 open  7 unknown
  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
```

Release 2 is taken back. This returns to the approval of release 1, and both stay in the history.

```console
$ kazproof baseline rollback project.toml --reason "Release 2 was taken back" --actor rita
Took back baseline:2e6f9b1047cd83a5f1b2906c, provisional, approved by rita on 2027-07-01
Now counts baseline:91c07d35be2246f8a03d61b2  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
```

## 8. Your own documents

The window does this in five steps, and the documents stay where they are: [choose the documents](WINDOW.md#choose-the-documents). In the console, this command makes a folder with a project file, so that you need not write one:

```console
$ kazproof new ../my-check --governing --language en --language ar
Made my-check with a project file and a folder for the documents.

1. Copy the documents to check into ../my-check/documents
   and those that decide what is right into ../my-check/governing
   Those in ar belong into the folder of that name inside. Everything else counts as en
2. Compare what they say:
   kazproof compare ../my-check/project.toml
3. Evaluate it:
   kazproof audit ../my-check/project.toml
4. See the result in your browser:
   kazproof dashboard ../my-check/project.toml --open
```

Copy the documents that you want to check into `documents`, and those that decide what is right into `governing`. Leave out `--governing` if there are none: then your documents are compared with each other. Your originals stay where they are, and KazProof changes neither them nor the copies. Text, Markdown, web pages, [PDF, Word, Excel and PowerPoint files](FILES.md) can be read.

Documents can also stay where they are. [Folders outside of the project](FORMATS.md#folders-outside-of-the-project) shows the options for it. To try something without documents of your own, make a second library with `kazproof new FOLDER --example`.

Arabic documents belong into the folder `ar` inside each of them, because KazProof reads a page in the first language if nobody says otherwise. It notices when the letters do not fit and says so. Between two languages, sentences find each other by the words that KazProof knows. It cannot know your products and things, so list them: the last lines of `project.toml` show how. `compare` says how many sentences found nothing in the other language.

Then enter the commands that it names. If something is found, go on with step 3. A difference between two documents is a proposal, and `audit` counts it as a point to review. It becomes a finding when somebody has accepted the pair.

`as_of` in `project.toml` is the moment at which you made the folder, so that a result can be repeated. For later days, add `--as-of now` to `audit` and `watch`, or change it.

| If you want to… | Read |
| --- | --- |
| name programs, settings and code as evidence | [A product changes](WALKTHROUGH.md) |
| check a site as readers get it | [Compare a site](SITES.md) |
| bring in the list of an earlier audit | [From a backlog to a release](BACKLOG.md) |
| work with others who may not all read everything | [Work in a team](TEAM.md) |
| repeat it every day, save it and restore it | [Keep an audit running](OPERATIONS.md) |

## What this does not decide

- A comparison finds sentences about the same thing by their words and values. It can miss a pair that is worded in a very different way, and it can propose one that means something else. This is why a person accepts each of them.
- `supported` means that the named evidence agrees. It does not mean that the evidence is right.
- The names behind `--actor` and `--approver` are the ones that you enter. KazProof cannot know who sits at the keyboard.
