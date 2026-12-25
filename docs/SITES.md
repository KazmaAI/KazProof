# Compare a site with its written pages

[هذا الدليل بالعربية](SITES.ar.md)

A page can be right in the repository and wrong for its readers. The generator drops a section, a style sheet hides a warning, a label stays old, a page is never built. `[[sites]]` tells KazProof which captured page shows which written one, and from then on every written page is checked on the site as well. Nothing is rendered or fetched here: the site is a folder with the pages that your generator wrote. [Read a published site](LIVE.md) asks the server instead.

The example is a fictional help in English and Arabic. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

```sh
cp -r examples/published-help sample
cd sample
```

## 1. Describe the site

```toml
[[sites]]
id = "help"
source = "pages"
rendered = "site"
base = "https://help.example/"
strings = ["i18n/{lang}.json"]
pages = [
  { from = "{lang}/index.md", to = "{lang}/index.html" },
  { from = "{lang}/{page}.md", to = "{lang}/{page}/index.html" },
]
own = ["404.html"]
```

`source` holds the written pages and `rendered` the built ones. Both are ordinary sources. `pages` maps paths, and the first line that fits decides. `{lang}` stands for a language of the project, `{page}` for a path with any number of folders, every other name for one part of a path. KazProof does not guess an address. A written page without one makes the result incomplete.

`strings` names the files with the labels that the site adds, `own` the pages that nobody wrote as a page. [Formats](FORMATS.md#sites) lists all options.

## 2. Compare

```console
$ kazproof init project.toml
Created workspace for published-help. No source was read. Continue with kazproof snapshot.

$ kazproof site project.toml
1 page as written, 6 pages different
High  pages/ar/delete.md:4 and 1 other page
    “يمكن للمسؤولين فقط حذف السجلات. لا يمكن التراجع عن ذلك.” is not shown on screens up to 600 px, site.css:4 hides it
High  pages/ar/export.md
    The site has no page for ar/export.md. It belongs at ar/export/index.html
High  pages/en/export.md:3
    The passage “An export contains at most 5000 records.” differs: “5000” became “500” (en/export/index.html:12)
Medium  pages/ar/index.md
    The link “تصدير السجلات” leads to ar/export/index.html, which does not exist (ar/index.html:14)
Medium  pages/en/delete.md:11
    The section “For the support team” with 1 passage is not shown
Medium  pages/en/export.md:6
    The example “records export --days 30” differs: “--days” became “—days” (en/export/index.html:13)
Medium  site/en/old-export/index.html
    The site shows en/old-export/index.html, but there is no en/old-export.md
```

One rule of the style sheet hides the warning in both languages, so it is one entry with two places. The widths come from the style sheet. A limit lost a digit, and a command lost a dash that readers copy with it.

## 3. Allow what is left out on purpose

The section for the support team is not for readers. Write down why, and it is listed as a decision instead of a mistake. The rule covers this heading on this page and nothing else. If the section returns or the rule covers nothing, you are told.

```diff
--- project.toml
-own = ["404.html"]
+own = ["404.html"]
+
+[[sites.omissions]]
+id = "support"
+reason = "Only the support team reads this."
+pages = ["en/delete.md"]
+headings = ["For the support team"]
```

## 4. Keep the state

`site` only looks. `audit` records an answer for each page and a finding for each difference. A cause that many pages share is one finding.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
pages shown differently          6
pages shown as written           1
open findings                    6  (publication 6)
not linked                       0
statements waiting for a person  0
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
```

## 5. Change something

A label gets another text, and the site is not built again.

```diff
--- pages/i18n/en.json
-  "edit": "Edit this page",
+  "edit": "Improve this page",
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  pages  1 value modified

Direct effects: 3 of 5 rechecked answers
now wrong  Medium  for publication  Readers get pages/en/index.md as written at site/en/index.html
    pages/en/index.md  en
  publication: supported → contradicted. site/en/index.html: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now.
  because of pages/i18n/en.json
still wrong for another reason  High  for publication  Readers get pages/en/delete.md as written at site/en/delete/index.html
    pages/en/delete.md  en
  publication: still contradicted
    new: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now
  because of pages/i18n/en.json
still wrong for another reason  High  for publication  Readers get pages/en/export.md as written at site/en/export/index.html
    pages/en/export.md  en
  publication: still contradicted
    new: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now
  because of pages/i18n/en.json
Standing: 7 pages shown differently, 0 statements waiting for a person, 7 open findings (publication 7)
```

The old label is recognized because an earlier capture had it. The same works for passages and for titles in menus: the answer names the last revision that said so.

Then somebody corrects the style sheet.

```diff
--- site/site.css
-  .sidebar, .warning { display: none; }
+  .sidebar { display: none; }
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  site  1 passage modified

Direct effects: 2 of 5 rechecked answers
still wrong for another reason  Medium  for publication  Readers get pages/en/delete.md as written at site/en/delete/index.html
    pages/en/delete.md  en
  publication: still contradicted
    no longer: “Only administrators can delete records. This cannot be undone.” is not shown on screens up to 600 px, site.css:4 hides it
  because of site/site.css
now supported  High  Readers get pages/ar/delete.md as written at site/ar/delete/index.html
    pages/ar/delete.md  ar
  publication: contradicted → supported. site/ar/delete/index.html: readers get what was written, 5 of 5 passages were compared.
  because of site/site.css
Standing: 6 pages shown differently, 1 page shown as written, 0 statements waiting for a person, 7 open findings (publication 7, 1 to verify)
```

The finding waits for a verification now. A corrected site never closes a finding by itself.

## What is compared

| On the page | Reported |
| --- | --- |
| Passages, tables, examples, notices | Missing, hidden, changed, in another order, added, from an earlier revision |
| Numbers, dates, denials, duties and exceptions | As changed meaning, with a higher severity than other wording |
| Pictures and links | Missing files and descriptions, addresses that do not exist, links to another page than the written one |
| Title, description, language and direction | Different from the page, or missing where the page states them |
| Labels around the page | Old, from another language, or a key instead of its text |
| The whole page | Absent, an error page, a redirect, a draft, the text of another language or of another page |
| Pages and lists of pages | Pages that nobody wrote, and entries of `sitemap.xml`, `llms.txt` and search indexes that lead nowhere |

Differences that every generator makes are not reported, such as typographic quotes and dashes outside of examples, Arabic or Western digits, icons and line numbers.

## What it cannot see

- Whether the server sends the same pages, unless you [read it](LIVE.md).
- Text that scripts write. Capture the pages after the scripts ran. A page that is empty without them is reported as not proven.
- Rules that only a browser can decide, such as `:nth-child(3n)`. They are reported as open. Colors, sizes and positions are not judged, so white text on white ground is not found.
- A passage that stands twice on the page. Many sites repeat text on purpose.
- Differences in a view that you did not capture. Name further captures under `views`, for example one for small screens.
