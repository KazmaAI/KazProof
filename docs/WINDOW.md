# Use KazProof in its window

[هذا الدليل بالعربية](WINDOW.ar.md)

KazProof reads your documents and shows where they may say different things. An AI agent of your choice can judge these places. You have the last word on what is right, and you correct your documents. This guide shows how to do that with a window and a mouse. You type no commands.

Names in **bold** stand on the screen exactly as they stand here. Everything in the example is invented.

KazProof says what was checked and what was not. It never says that a document is right.

## 1. Install

You need a computer with Windows and the file `KazProof-Setup-VERSION.cmd`. A number stands in place of `VERSION`. You get the file from the person who gives you KazProof. On Linux or a Mac, somebody who knows the terminal [installs it with Python](FIRST-STEPS.md#with-python).

1. Open the file with a double click.
2. Answer what Windows asks. The table below helps.
3. Read the page **Install KazProof**. It shows what will be added. Nothing was changed yet. Below it are two boxes, and you can leave both empty.
4. Choose **Install**. This takes about half a minute.
5. Choose **Open KazProof**.

| What you see | What it means | What you do |
| --- | --- | --- |
| Your browser asks whether to keep the file, or Windows does not know the publisher | The file has no signature, because a certificate costs money | Go on only if you know who gave you the file. To be sure, [compare its checksum](FIRST-STEPS.md#windows-with-the-setup-file) |
| A black window for a moment | The file looks for Python, the program that runs KazProof | Wait. It closes by itself |
| A box says that Python is missing or does not fit | KazProof needs Python 3.11 or newer, and not the one from the Microsoft Store. The box shows the command that downloads it from python.org and installs it | Agree if you want that. Nothing is downloaded before. Then leave the black window open until KazProof goes on. An older Python can stay |
| Smart App Control does not let the file start | It makes no exception for a single program | Leave this protection on. Ask somebody to [install KazProof with Python](FIRST-STEPS.md#with-python) |

You need no administrator. Do not start the file as one, because KazProof would then belong to that account and not to yours. If a step does not work, the setup takes back what it added and gives the reason. If something cannot be taken back, the page says what helps.

A newer version has its own setup file. Choose **Quit KazProof** first, then open the new file. Your projects and settings stay.

## 2. Start it for the first time

Open KazProof in the Start menu. It gets a window of its own if Chrome or Edge is installed. If not, it opens in your browser.

1. The window speaks English and Arabic. To change the language, choose **Language and look** at the top.
2. Write your name under **Your name in the history** and choose **Save the name**. It stays beside each of your decisions. There is no account and no password.

The list at the side leads to all places of KazProof. In a narrow window you open it with **Menu**.

You can close the window at any time. Work that has begun goes on to its end, and a few minutes later KazProof ends by itself. **Quit KazProof** ends it at once. Work that is running then ends after its current step. Everything that was stored is kept, and you find it again at the next start.

## 3. Your first check

The example is a small library. Its rules say that a book is returned within 21 days. Its help page says 30 days. You find this mistake, correct it and approve the result.

### Write two documents

1. Make a new folder with the name `Library`, for example on the desktop. Make two folders in it, `Rules` and `Help`.
2. Open Notepad, write the first sentence and save it as `loans.txt` in the folder `Rules`.
3. Write the second sentence in a new file, and save it as `loans.txt` in the folder `Help`.

```text
A book is returned within 21 days.
```

```text
Return a book within 30 days.
```

If you want to write nothing, choose **Try an example** on the page **Projects**, and then **Create the example**. This makes a larger library with more than one mistake, and checks it. Then go on with [Decide](#decide). More pieces wait there, and their words are others.

### Choose the documents

1. On the page **Projects**, choose **Start a new check**.
2. **Folders with documents**: choose **Add a folder…**. A list of the folders on your computer opens. Open `Library` and then `Rules`, and choose **Choose this folder**. Add the second folder in the same way. The list then opens in `Library`, so you only open `Help`. Then choose **Next**.
3. **Documents that decide**: tick the folder `Rules`. What stands there counts, and the help is compared with it. Choose **Next**.
4. **Languages of the documents**: the language of the window is ticked already. This fits here, because both documents are in English. Choose **Next**.
5. **Folder for the results**: give the new folder a name, such as `Library check`. Choose **Next**.
6. **Summary of your choice**: read which folders KazProof may read and what it writes. Choose **Create and check**.

Your two documents stay where they are. The new folder holds the results, your decisions and the text that was read. Protect it as you protect your documents. KazProof proposes a folder `KazProof` on the drive of your documents, and the next time the place that you chose last. It never proposes a folder that OneDrive, Dropbox, Google Drive or iCloud copies to the internet. If you choose such a folder, the page tells you. It does not know every service, so look yourself if nothing may leave your computer.

After a few seconds the page **First check finished** appears. KazProof read two statements and found one difference. The page proposes **Let the AI judge**. This small example goes without an AI, so you see each step yourself. [AI judge](#ai-judge) shows how an agent takes this work over.

### Decide

1. Choose **Show the differences**, and then **Start with the first one**. Both sentences stand beside each other. Below them you see what differs: at most 30 days, and at most 21 days.
2. Choose **Confirm the difference**. Write a reason, such as “The rules decide”, and choose **Save and continue**.
3. Choose **Check again**. KazProof takes your decision into account. The help page contradicts the rules now, so a finding is in the list.
4. Choose **Start with the first one** again, and then **Confirm the finding**. Write a reason and choose **Save and continue**.

Why two decisions? KazProof finds sentences that seem to speak about the same thing. Only a person knows whether they do. To confirm the difference means that they do, and that the rules count from now on. If two sentences speak about different things, choose **Dismiss the difference**. The second decision says that the mistake is real.

The list is empty now. This does not mean that your documents are right. It means that every question of the last check has a decision.

### Correct

1. Choose **Go to the corrections**, and then **Show the cause**.
2. Write a reason and choose **Begin the correction**. You confirmed the finding before, on the page **Review**. With several findings this step says that one correction settles all of them, and the button is called **Confirm the cause**.
3. Choose **Propose a correction**. KazProof shows the sentence before and after: 30 days become 21 days. Your document is unchanged.
4. Now a second person is needed, because nobody approves their own correction. That person comes to your computer, chooses **Language and look** and writes their name under **Your name**. In this example you can write an invented name, such as Karim.
5. Karim writes a reason and chooses **Approve the correction**.
6. Open `loans.txt` in the folder `Help` with Notepad. Write 21 in place of 30, and save. KazProof never does this for you.
7. Back in the window, choose **Read the documents again**.
8. Karim writes a reason and chooses **Verify the correction**. Only this closes the finding.

### Approve

1. Write your own name again under **Language and look**.
2. Go to the page **Overview** and choose **Check now**. Then you read **The last check is complete**. Every document that KazProof found was read, and no question is open in what was checked.
3. Go to the page **Approved states**. Choose **Freeze the present state**, and then **Freeze this state**. KazProof keeps this result, and it never changes after that.
4. Choose **Look at the state**. The second person writes their name under **Who approves?**, leaves the choice at **Approved, nothing open** and chooses **Approve this state**.

Now you have a state on which two people agreed. When a document has changed, choose **Check now** again. **Compare with the present** on the page **Approved states** then shows what moved away from this state.

### Go on with your own documents

- Text, web pages, PDF, Word, Excel and PowerPoint files can be read. [What KazProof reads in them](FILES.md) says more.
- Old versions and drafts. If the name of a folder says that its documents are old or unfinished, such as `archive`, `Old versions` or `drafts`, the step **Documents that decide** asks what to do with it. Choose **Leave them out** if they do not count. Otherwise a rule of 2019 decides beside the one of today.
- Two languages. Tick both at **Languages of the documents**. KazProof knows the language by a folder such as `ar` or `Arabic`, or by a name such as `page.ar.docx`. A document without such a sign is read in the main language. KazProof proposes the one with which most documents find their counterpart, and says why. The next step, **Documents in two languages**, shows which documents belong together by their names, how many have no counterpart, and some examples. Say whether that is right. Only after **Yes, compare each pair** each pair is compared, sentence by sentence. Without it a difference between two languages can stay unseen, and the page **Overview** says so. You can change the answer in **Settings** under **Documents in two languages**.
- A document was read in the wrong language. The page **Overview** says so. Choose **Set the languages**, and then the right language beside each document. The next check reads it again.
- Two languages in two folders. Add both folders, and say at **Language of each folder** which language each one holds. A folder with a name such as `Arabic` is chosen already.
- Your own names for things. List them in **Settings** under **Words in several languages**. KazProof does not know them, and it finds more sentences that belong together with them.
- The check stays incomplete. This is usual, and the page **Overview** names the reasons. One of them is **Statements without evidence**. No document that decides speaks of them, and nobody named evidence. So KazProof does not count them as right. Choose this line, open a statement and choose **Name the evidence**. Then choose the file and the place that shows it. The page says what the next check makes of it. Another line leads to **Seem to say the same**. Each entry there shows a statement and a sentence of a document that decides, with the numbers marked. KazProof can be wrong about them, so compare both. Choose **They differ** where they do not say the same, and then **Confirm these 25** below for the rest of the page. All at once can only be confirmed what has exactly the same words.
- You want to approve although something is open. Choose **Approved provisionally**, a last day and a reason. The approval then says what was open.
- Another day. Some rules begin or end on a date. KazProof judges for the day on which you made the project. On a later day, tick **Judge the documents for today** before you choose **Check now**.

## 4. The places of the window

The first two are always there. The next nine belong to the open project.

### Projects

**Projects** lists your checks. Here you start a new one, choose **Open a project** for one that somebody else made, or choose **Import an earlier audit**. **Remove from the list** deletes nothing.

An import takes over what another tool or person found in your documents earlier. Check the project once before it.

1. Choose the folder or ZIP file of the earlier audit. If a folder is the right one, the dialog says **This folder holds an earlier audit. Take it with “Choose this folder”.**
2. Choose **Preview the import**. Nothing is written yet. The page counts the old sentences whose words are in your documents, how many are **Not on their page now**, and how many places of the evidence are there.
3. If you read **Most of the old sentences were not found**, look at the reason. If KazProof finds sources that suit the audit better, you see **These sources fit better**. Choose **Use these sources**. An audit of a whole product often has several folders, such as `Help/` and `Website/`. Then each of them can have its own source. You can also choose them yourself under **More choices**.
4. Choose **Import**, and then **Show the old findings**.

**Old findings** lists each finding by its old number, with what the audit had read and what became of it:

![Each old finding with what became of it and what the AI says](images/earlier.png)

| You read | It means |
| --- | --- |
| **Still there** | The page still has the old sentence |
| **Not on the page now** | The page has other words now. You see the most similar sentence about the same subject. If there is none, you see the only sentence that still has the old value, or what stands at the old line now. Whether that is a correction is for you to say, because KazProof only compares the words |
| **The page is not there now** | The page was removed or has another name. If the same sentence stands in another document, you see where |
| **Not known** | The page has the old words only in a longer sentence, for example with a new condition. You see that sentence. Or the page could not be read, or the import did not say which source holds it |

If a document that decides speaks about the same place today, it stands there too. It can say the same as the old sentence. Then the earlier audit may have been wrong. KazProof closes no finding because of that.

Then choose **Check now**, and let the [AI judge](#ai-judge) go on. After that, each old finding also says whether the sentence of today is wrong, with the reason and the proof. **What the AI or a person says** shows only one kind, such as **Still wrong**. **Not judged** means that KazProof found no sentence on the page that it can compare with the old one, or that nobody has judged it.

You find this list again on the page **Overview** and through **Old findings by their number** on the page **Review**. If you imported with the wrong sources, import the same audit again with the right ones. What you decided stays. [From an old audit to a release](BACKLOG.md) says more.

### New check

**New check** leads through the steps of [the first check](#choose-the-documents). With two languages there is one more. It writes a new folder for the results and a permission to read your folders. Your documents stay as they are.

### Overview

**Overview** says what the last check found, what is new since the one before, and under **What was not read** what nobody knows. There you also find pictures, empty documents and files that a document links to and that are not there. **Check now** reads all documents again. You can stop a check. What it stored is kept, and **Continue** goes on with it. A check changes no document. [How an answer is reached](AUDIT.md) explains the rules.

![The overview shows what is open and what was not read](images/overview.png)

### Documents

**Documents** lists every file that KazProof found, and whether it could be read. Open one to see the statements that were taken from it. **Statements** shows those of all documents, with a search. Here you only look.

### AI judge

The rules of KazProof compare words and numbers, and they do not understand a text. Much of what they find is no mistake. So after a check, **AI judge** is the next step: an AI agent reads each place, says what is true there, and quotes what shows it. KazProof refuses an answer whose quotation does not stand in the document. This is on in every project, and nothing is sent or started by itself.

![The AI judge shows each mistake with the sentence, its evidence and the reason](images/judge.png)

There are two ways, and you can use either.

![Two ways: an AI program of this computer, or your own agent](images/agent.png)

- **With an AI program of this computer**. If Claude Code or Grok Build is installed here, the page has chosen it already. It shows who gets the texts, from which sources, and how many requests it may use at most. Tick the box and choose the button below it. KazProof asks the program without tools and files, and it uses your own plan. If the limit of that plan is reached, the page says so and every answer is kept. **Take the permission back** ends it.
- **With your own agent**. An agent is a program such as Claude or Codex that can work on this computer. Choose **Add KazProof to my agents** once. From then on you open your agent and write one sentence, such as `Use KazProof to judge the project “Today”.` The page shows the sentence for your project. For an agent that knows no skills, choose **Copy the text** and paste it as a message. The agent takes one package after the other. The page counts the answers by itself, and you can close it meanwhile. If the agent stops halfway, tell it to go on. Every answer until then is kept.

There is a third way for a model that has an address of its own. **How to permit a model** shows the lines for the permission file. After that the page shows who gets the text, what is sent, what it may cost, and the first text word for word. Only after you tick the box and choose **Let the model judge** something is sent.

Under **What the AI found** you see first what needs a correction, the gravest causes at the top. What is supported, does not belong together or cannot be checked is one line with a number. Each answer shows the sentence, its evidence, the reason, and what the rules had said before. Choose **Agree**, or **Overrule…** with a reason. Your decision counts more than the AI, and the AI never replaces it.

| You read | It means | What you do |
| --- | --- | --- |
| **Found by rules, not judged yet** | Only fixed rules saw this place | Let the AI judge it, or decide yourself |
| **The agent stopped before the end** | For ten minutes no answer came | Tell the agent to go on, or copy the text again |
| **Answers that KazProof refused: 2** | Most often a quotation did not stand in the document | Nothing. The agent was told why, and the place still waits |
| **Wait again, because a document changed: 10** | The AI read other words than those of today | Let the agent go on |

You want no AI? Choose **Judge by yourself**, or **Switch the AI judge off** for this project. **Switch the AI judge on** takes that back, and **Settings** has the same switch. **Other texts for an agent** leads to two more texts: one installs KazProof on another computer, and one lets an agent begin a check of documents. [Begin with an agent](AGENT-START.md) and [Let an AI agent judge](JUDGE.md) say more.

### Review

**Review** shows what waits for a decision, one piece after the other. **Who judged** chooses between what only the rules found, what the AI judged and what a person decided. If the AI judged a piece, its answer stands above both sides. You confirm a finding, choose **Postpone** or choose **Accept for a time**. If two languages of one document differ, neither of them is wrong by itself. If a document that decides speaks of it, the page names that document and the page to correct. **Other decisions** and **Not possible now** show the rest, with the reasons. Each decision needs a reason and stays in the history. After the last one, **Check and show corrections** begins the check that takes your decisions into account, and leads to what has to change. Under **Show or change the evidence** you see what a statement rests on, name more or remove it. Your documents stay as they are.

![The review lists what waits for a decision, the gravest first](images/review.png)

### Corrections

**Corrections** leads through five steps: confirm the cause, propose, approve, change the documents, verify. You change the documents yourself, in the program that you always use. KazProof prepares the words and reads the documents again. [Correct what was found](REMEDIATION.md) explains each step.

### Approved states

**Approved states** holds what somebody answers for with a name. You freeze a state, another person approves it, and later you compare. **Take back the approval** ends an approval. The state itself stays, and no document goes back to an earlier version.

### Care of the project

**Care of the project** is about the data that KazProof stored. Choose **Make a backup** after every day with decisions, best on another disk. The backup holds decisions, history and the text that was read. It does not hold your documents and the project file. **Restore a backup** tries it in a separate folder first. **Make an exchange file** writes the history into one file, for KazProof on another computer or for another program. To be safe, take the backup, because only that one brings this project back. **History** shows who changed what, and when. [Keep an audit running](OPERATIONS.md#2-save-it-and-bring-it-back) says more.

### Reports

**Reports** makes a file for other people: a web page, a PDF, a table and more. Choose a kind and a language, and then **Make the report**. Look at it, download it, or choose **Save in the project**. A report quotes your documents, so read it before you hand it on. [Write a report](REPORTS.md) shows what stands in it.

### Settings

**Settings** says what is read, which documents decide, in which languages, which documents belong together in two languages, and what the project may do. KazProof reads a changed file as a test before it saves it, and it keeps the version before under **Earlier versions**. [Formats](FORMATS.md#project-file-schema-1) explains every entry.

### Outside of a project

**What KazProof needs** shows which other programs are there. The next part is about it. **KazProof on this computer** shows how KazProof was installed and adds it to the desktop. **Help** explains the usual way, five ideas and the keys.

## 5. When another program is needed

KazProof alone reads documents, compares them and writes reports. Some things need another program. Look at **What KazProof needs** to see what is there.

| You want to… | You need | Without it |
| --- | --- | --- |
| read pages that are only pictures | Tesseract, with the data for English and Arabic | These pages stay unread, and KazProof names them |
| read a Git folder with its history | Git | KazProof reads the files as they are now |
| try out examples of your documents | Docker, or bubblewrap on Linux | The examples are not tried |
| write a report in Arabic as a PDF | A font with Arabic letters. Windows has one | The other kinds of reports still work |

1. Choose **Install…** beside the program. This installs nothing yet. A question shows the exact command, the publisher and that it uses the internet.
2. Accept the terms and choose **Install** if you agree. Windows can ask for your permission as well.
3. KazProof then looks again and says what it found.

Tesseract and Docker also need your permission in each project. **Use Tesseract in a project** shows the line for it. The page **Permissions** in **Settings** names the file in which the line belongs. Open this file with Notepad. Docker also needs an image that is on your computer already, because KazProof downloads none. [Scans](FILES.md#3-let-a-program-read-the-scans) and [examples](ASSISTANCE.md#execute-the-examples-of-a-page) show the whole entry.

## 6. Two people and one project

Some steps need a second person. Whoever wrote a correction can neither approve nor verify it. Whoever froze a state cannot approve it.

- At one computer, one after the other. Each person writes their own name in **Language and look** before they decide. KazProof cannot know who sits there. So agree that everybody uses their own name.
- With an account of their own on this computer. The second person installs KazProof too, chooses **Open a project** and takes the folder of the check. It has to lie where both accounts may read and write. The page **Folders of the project** then asks where the documents are, because each person gives this permission themselves. **Allow reading** ends it.
- At two computers. Do not work on one project from two computers. There is no lock over a network, and the stored data can be damaged. Hand over a report instead, or move the project with [a backup](OPERATIONS.md#2-save-it-and-bring-it-back).

[Work in a team](TEAM.md) shows how to say who looks after a source and who may read it.

## 7. What the window never does

- It sends nothing. The page comes from your own computer and answers only there. It loads nothing from the internet, and nobody counts what you do. KazProof uses the internet only for what you allowed: a site that a permission names, or a program that you install with a click. It asks an AI model or an AI program only if you agreed to it on the page **AI judge**. An agent that you gave the text to is another program. What it reads can reach the company that runs it. A cloud service that copies a folder of yours is another program, and KazProof cannot stop it.
- It changes no document. It reads your folders. You make each correction yourself.
- It gives itself no permission. What a project may do stands in a file outside of the project. The window writes into it only when you choose a button that says so, and only for folders.
- It hides nobody behind a result. Every answer says whether the rules, an AI or a person gave it. An AI can approve nothing, verify no correction and publish nothing. That takes a person with a name and a reason.
- It promises nothing. An empty list means that nothing is open in what was checked. There can be mistakes that no document contradicts.

## 8. If something does not work

| What happens | What helps |
| --- | --- |
| The page says that KazProof was ended | Start it again in the Start menu. What was stored is still there |
| The page says that it belongs to an earlier start | Close it, and use the window that opened last |
| No statement was found | Look whether the folders and the languages fit. A document in Arabic that is read as English gives no statements |
| Documents were not read | Look at **What was not read** on the page **Overview**. The reason stands beside each file. If it is among the documents that decide, no page was compared with it, and the page says so |
| A PDF file was not written | A font with the letters of the report is missing. Choose **Show the needed parts** and follow what stands there |
| A folder was moved | Choose **Choose the folders** on the page **Projects** and show where it is now |
| A step is closed to you | You wrote a part of the correction or froze the state. [Another person](#6-two-people-and-one-project) does this step |
| **Read the documents again** says **The old words are still in the documents** | Look whether you saved the document, and whether it is the one in the folder that you chose |
| A long check has to stop | Choose **Stop**. Later **Continue** goes on with it |
| **KazProof cannot start** appears instead of KazProof | The Python that it used was removed. Choose **Install again**. Your projects stay |
| A box with the title “Python venv launcher is sorry to say” appears | The same, with an older version of KazProof. Open the setup file again |
| The stored data cannot be read | Delete nothing. **Care of the project** shows **The safe way** |
| KazProof does not start, and a box names a reason | Start it once more. If the box comes back, the file that it names says more. Installing KazProof again repairs the program and keeps your projects |

A sentence that KazProof adds in English comes from the program itself. Pass it on word for word when you ask somebody for help. In the Arabic window its Arabic words stand above it. What a document says is never translated. What a person wrote stays as it is, unless it is exactly a sentence of the program.

## 9. Remove KazProof

1. Choose **Quit KazProof**.
2. Open the settings of Windows, choose “Installed apps”, then KazProof, and remove it there.
3. The page **Remove KazProof?** shows what will be deleted. Tick **Also delete the settings of the window** if your name, the list of projects and the permissions should go as well.
4. Choose **Remove**.

Your documents, projects and reports stay. If you do not need the folder of a check any more, delete it yourself. Python stays too, because other programs can use it.

## 10. If you know the terminal

`kazproof app` opens the same window in your browser. `kazproof app project.toml` opens a project in it.

| Option | What it does |
| --- | --- |
| `--window` | Opens a window of its own, with an installed Chrome or Edge. It prints no address |
| `--no-browser` | Only prints the address. It opens the window once, so do not pass it on. If you need it again, run the same command in a second terminal: it prints a new address, which waits two minutes |
| `--port N` | Uses this port. Without it, KazProof takes a free one. If the page of another program comes up at an address that you typed or pasted, that program had the port before. Start KazProof without this option. When KazProof opens the browser itself, it first removes what pages of other programs stored in the browser for this port |
| `--idle MINUTES` | Ends KazProof when the page was closed for so long and no work is left. Without it, the window stays until you quit it or press Ctrl+C |

The buttons run the commands of the console, so both give the same answers and follow the same rules.

| Button | Command |
| --- | --- |
| **Check now** | `kazproof audit` |
| **Confirm the difference** | `kazproof review accept` |
| **Save the evidence** | `kazproof review link` |
| **Propose a correction** | `kazproof fix propose` |
| **Switch the AI judge off** | `kazproof judge off` |
| **Let the model judge** | `kazproof judge run` |
| **Take the permission back** | `kazproof judge forbid` |
| **Freeze this state** | `kazproof baseline freeze` |
| **Make the report** | `kazproof report` |
| **Make a backup** | `kazproof workspace backup` |
| **Make the exchange file** | `kazproof export` |

One thing differs. The window knows the permission file of each project, and in the console you name it with `--permissions`. The page **Permissions** shows where it lies. [Your first audit](FIRST-STEPS.md) goes the whole way in the console, and [Every command](COMMANDS.md) lists the rest.
