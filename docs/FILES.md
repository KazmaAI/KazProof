# Check PDF files, Office files, scans and API descriptions

[هذا الدليل بالعربية](FILES.ar.md)

Much of what readers believe stands in a PDF, in a Word file or in a table of prices. These files have no lines, so nobody can say "line 12". This page shows how KazProof reads them, how it names a place that you can find in the file, and what happens with a page that is only a picture.

The example is an invented library. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one. [Install KazProof](FIRST-STEPS.md#1-install) first, so that the command `kazproof` exists. No other program is needed.

```sh
cp -r examples/documents sample
cd sample
```

## 1. Put the files into a source

```toml
[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
owner = "writers"
```

There is nothing to switch on. A source reads the formats [below](#5-what-is-read) wherever they lie. The files of the example are written by a small script, so that you can look at them and change them.

```console
$ python make.py

$ kazproof init project.toml
Created workspace for sample-library. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  1 file  complete  content:308ba5461451519c
api  changed  1 file  complete  content:414c2a3aaadf560d
help  changed  3 files  partial  content:757f1657f25f41fd
  not inspected: handbook.pdf (unrecognized) 1 picture of text in it was not recognized
  not inspected: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions

$ kazproof read project.toml help handbook.pdf
help/handbook.pdf
  14 parts, read as pdf, 3 pages
  not read: page 3 box 60 82 460 142: the text of this picture was not recognized
  page 1 box 60 55 273 77  heading  Member handbook
  page 1 box 60 111 107 125  heading  Loans
  page 1 box 60 144 191 154  paragraph  Books are lent for 28 days.
  page 1 box 60 174 303 184  paragraph  A member can borrow 10 books at the same time.
  page 2 box 60 61 96 75  heading  Fees
  page 2 box 66 110 104 119  cell  Medium
  page 2 box 206 110 263 119  cell  Loan period
  page 2 box 326 110 382 119  cell  Fee per day
  page 2 box 66 132 89 141  cell  Book
  page 2 box 206 132 241 141  cell  28 days
  page 2 box 326 132 369 141  cell  0.20 EUR
  page 2 box 66 154 85 163  cell  Film
  page 2 box 206 154 235 163  cell  7 days
  page 2 box 326 154 369 163  cell  1.00 EUR
```

`read` shows the text of one file as KazProof understands it. Every part has its place: a page, and a box on it. The numbers of a box count points from the upper left corner of the page, first to the left and upper edge, then to the right and lower one. An A4 page is 595 points wide and 842 high.

Use this command first when you do not know a file. What is wrong here is wrong in every later answer.

The third page of the handbook is a scan. Its text is only a picture, so nothing is known about it, and the result says so until somebody [lets a program read it](#3-let-a-program-read-the-scans).

## 2. Compare what the files say

The library has a description of its service in the OpenAPI format, and the owner of the product answers for it. The project file makes it the document that governs the help.

```toml
[[rules]]
id = "service"
question = "obligation"
within = "all"
authority = ["api"]
targets = ["help"]
require_approval = true
```

```console
$ kazproof compare project.toml
service  3 conflict, 1 unclear
  5 statements without a governing one, 1 governing without a page
    1 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
1 sentence repeated at 2 places

conflict  Books are lent for 21 days.  (api/openapi.yaml:5)
  help/handbook.pdf page 1 box 60 144 191 154  Books are lent for 28 days.  comparison:4160cb0fe2a7be77ca8fc15c
    value: 28 days, governing: 21 days
  help/welcome.docx word/document.xml /body/p[2]  Books are lent for 28 days.  comparison:760b6638e239127d4992f077
    value: 28 days, governing: 21 days
conflict  A member can borrow 8 books at the same time.  (api/openapi.yaml:10)
  help/handbook.pdf page 1 box 60 174 303 184  A member can borrow 10 books at the same time.  comparison:743773238f79c3fcb62dcb5f
    value: 10, governing: 8
unclear  Books are lent for 21 days.  (api/openapi.yaml:5)
  help/handbook.pdf page 2 box 206 132 241 141  Book › Loan period: 28 days  comparison:92b2ec4caaeb47d064000844
    value: 28 days, governing: 21 days
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
```

The PDF and the Word file are wrong about the loan period, and the PDF is wrong about the number of books. The Arabic Word file says 21 days, which is right. The table in the PDF gives a period only for books, so a person decides whether the general rule means the same.

A number can also be checked against a cell of a workbook. A selector names it by its row and its column.

```toml
[[selectors]]
id = "seats"
source = "product"
path = "branches.xlsx"
form = "cell"
key = "Harbour | Seats"
```

```console
$ kazproof claims project.toml claims.toml
1 claim, 1 occurrence, 1 selector, 4 revisions written

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                       1
open findings                      1  (docs 1)
not linked                         4
statements waiting for a person    0
points to review in documents      4  (conflict 3, unclear 1)
statements that nobody classified  1
pages read in part                 1
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof next project.toml --kind correct
1 piece of work, 1 piece shown, 0 after them

cause:52614d54ad96c3086d0c0b76  correct  Medium  for docs
  The branch at the harbour has 60 seats.
  State “40” in every place, or show why the statement is right.
  help/welcome.docx word/document.xml /body/p[3]  The branch at the harbour has 60 seats.
    seats: stated 60 seats, observed 40 seats.  E1
    E1  product/branches.xlsx Branches!B2  40
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:52614d54ad96c3086d0c0b76 --reason REASON --actor NAME
  kazproof fix propose project.toml cause:52614d54ad96c3086d0c0b76 --actor NAME
Without evidence, but with a value, a denial or a duty: 4 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 4 without evidence, 0 statements waiting for a person, 1 open finding (docs 1), 4 points to review in documents, 1 page read in part
```

`word/document.xml /body/p[3]` is the third paragraph of the text of the Word file. `Branches!B2` is the cell B2 of the sheet Branches.

## 3. Let a program read the scans

KazProof does not recognize characters in pictures, and it gives them to no program that you did not name. If you have such a program, a permission file outside of the project names it. This one names Tesseract with the languages English and Arabic.

```toml
schema = 1
project = "sample-library"

[[recognition]]
name = "tesseract"
command = ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+ara", "--psm", "1", "hocr"]
sources = ["help"]
until = "2027-08-31"
```

`--psm 1` lets Tesseract find the direction of the text by itself. Scanners often store a page lying on its side and only note that it has to be turned. Without this option such a page becomes nonsense, and KazProof tells that its words were hardly recognized. Any other program can be named that takes a picture and answers with hOCR, the usual format of such programs.

```sh
kazproof snapshot project.toml --permissions ../allowed.toml
```

This command is not run by the test, because it needs that program. A picture is only read once. Its text is kept with the capture and stays when the permission ends.

Recognized text is never as certain as written text:

- Every word carries how sure the program was. `read` marks parts below 90 percent, and no rule decides alone about a statement that rests on such a word.
- Words that were hardly recognized, and regions that the program took for a photo, are told with their place.
- Even a word with a high value can be wrong. In our measurement with invented pages about 3 of 100 numbers above that limit were. Look at the picture before you act on a number.

A picture that lies as a file of its own is read in the same way if the source names it with `scans = ["scans/**"]`. All other pictures stand by name among the files that nobody read, with the page that shows them, because a picture can hold prices or rules. Logos and signs in the frame of a page or in a style sheet are left out. A picture that says nothing can be left out with `exclude`.

## 4. Correct a file without lines

A patch replaces lines, so there is none for these files. A correction names the place and the new value, and somebody changes the file with the program that wrote it. Here the script does it.

```console
$ python make.py 21 8 40

$ kazproof compare project.toml
service  3 same
  6 statements without a governing one, 1 governing without a page
    1 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
2 sentences repeated at 5 places
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                          1
open findings                         1  (docs 1, 1 to verify)
not linked                            6
agree, not confirmed                  3
statements waiting for a person       1
statements that were not found again  1
statements that nobody classified     1
pages read in part                    1
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof next project.toml
3 pieces of work, 3 pieces shown, 0 after them

cause:52614d54ad96c3086d0c0b76  record  Medium  for docs
  The branch at the harbour has 60 seats.
  State “40” in every place, or show why the statement is right.
  help/welcome.docx word/document.xml /body/p[3]  The branch at the harbour has 60 seats.
    Not on the page now. The most similar sentence: “The branch at the harbour has 40 seats.” (help/welcome.docx word/document.xml /body/p[3])
    seats: stated 60 seats, observed 40 seats.  E1
    E1  product/branches.xlsx Branches!B2  40
  The evidence no longer speaks against these places, but nobody recorded a correction. Whoever corrected them records it, and somebody else verifies it.
  kazproof group confirm project.toml cause:52614d54ad96c3086d0c0b76 --reason REASON --actor NAME
  kazproof fix applied project.toml cause:52614d54ad96c3086d0c0b76 --actor NAME

packet:1bd076535abea46c31ac5ae2  recheck  help/welcome.docx word/document.xml /body/p[3]
  The branch at the harbour has 60 seats.
  Not on the page now. The most similar sentence: “The branch at the harbour has 40 seats.” (help/welcome.docx word/document.xml /body/p[3])
  Lost statement. the statement is no longer in welcome.docx
    E1  product/branches.xlsx Branches!B2  40
  The evidence changed after somebody decided. A person decides again.
  kazproof review decide project.toml occ:seats.1 --question behavior --verdict VERDICT --reason REASON --actor NAME

occ:e2aa004be56da8dd97ce68e3  unclassified  api/openapi.yaml:9
  Lend a book
  no rule recognizes a statement
  Nobody knows yet whether this sentence needs evidence. A person says what it is.
  kazproof review classify project.toml claim:950abb9039749e336ab4d675 --as KIND --reason REASON --actor NAME
Waiting for somebody who compares both sentences: 3 statements that agree with a document that decides. kazproof statements --lacking agrees lists them with both
Without evidence, but with a value, a denial or a duty: 6 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 6 without evidence, 3 agreeing with a document that decides, 1 statement waiting for a person, 1 open finding (docs 1, 1 to verify), 1 page read in part
```

The words are right again, but nobody said so yet. Whoever corrected them records it, and somebody else verifies it, as for [every correction](REMEDIATION.md).

## 5. What is read

| Files | Place | Not read, but counted or told |
| --- | --- | --- |
| PDF | `page 2 box 60 144 191 154` | Comments, attached files, scripts, hidden words, words that the file marks as decoration, lines that repeat on every page |
| Word: `.docx`, `.docm`, `.dotx`, `.dotm` | `word/document.xml /body/p[3]` | Hidden, struck out and deleted words, comments, headers and footers |
| Excel: `.xlsx`, `.xlsm`, `.xltx`, `.xltm` | `Branches!B2` | Hidden sheets, rows and columns, comments, macros, charts |
| PowerPoint: `.pptx`, `.pptm`, `.potx`, `.potm`, `.ppsx`, `.ppsm` | `page 2 ppt/slides/slide2.xml …` | Hidden slides, notes of the speaker, texts that a layout repeats, charts |
| Answers of a recognition program: `.hocr` | `page 1 box 60 82 460 142` | |
| Scans that a source names: PNG, JPEG, TIFF, BMP, GIF, WebP | `page 1 box 60 82 460 142` | |
| Descriptions of web interfaces: OpenAPI 3 and Swagger 2, in JSON or YAML | A line, as in any text file | Texts of references to other files |

Text files are read as well: Markdown, HTML, plain text and reStructuredText, and a `README`, `CHANGELOG` or `CONTRIBUTING` without an ending.

**A document that nobody can read is named.** There is no reader for OpenDocument, RTF, EPUB, AsciiDoc, LaTeX, Org, Textile, wiki text, notebooks, mail, Pages and Numbers. Such a file makes the result incomplete, each time, until you save it in another format or leave it out with [`exclude`](FORMATS.md#project-file-schema-1). A file whose ending says nothing is no gap, but `extract` lists it under `Not looked at`, and an approval as `clean` is not possible until it is renamed or left out.

`read` lists what was left out on purpose, with its number. What could not be read is another matter: it makes the result incomplete until somebody repairs the file or excludes it.

| What `read` says | What you can do |
| --- | --- |
| `it is encrypted` or `protected by a password` | Save a copy without the password |
| `save it in the current one` | The file has the format of Office 97 to 2003. Save it as `.docx`, `.xlsx` or `.pptx` |
| `there is no reader for …` | Save the file in another format, such as `.docx` or PDF, or leave it out with `exclude` |
| `the file does not say which letters … stand for` | The program that made the PDF left out what its signs mean. Create the PDF again, or have the page recognized as a picture |
| `the text of this picture was not recognized` | Name a recognition program, or add a page with text |
| `not every row fits` | Words stand below each other as in a table, but without lines. They were read row by row, so check whether a value still stands with its name |
| `the order of … is not certain` | Arabic and English stand side by side in a line, and the PDF does not tell how to read them. Look at the line |

## 6. What you should know

- **A PDF only says where letters stand.** Headings, lists, tables and the order of columns are found from their positions unless the file tells its structure. Files that Word, a browser or LibreOffice export with tags tell it.
- **A quote is safer than a place.** When a file is written anew, every box can move. A recorded statement is found again by its words, so its history goes on.
- **Nothing in a file is run or opened.** Macros, scripts and links stay data.
- **Files are read once per version.** After an update of KazProof a file is read again only if its reader changed. What an earlier result rested on is kept.
- Workbooks are read with the values that Excel stored. If a file was written by another program without computing its formulas, this is told.
