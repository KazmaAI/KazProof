# Read a published site

[هذا الدليل بالعربية](LIVE.ar.md)

A built folder shows what your generator wrote. Readers get what the server sends, and that can be an older build, a redirect, a sign-in page or nothing. A source of the kind `live` asks the site itself. [Compare a site](SITES.md) explains what is compared then. This page is about reading it: who allows it, what is asked, and why a page that nobody could read never counts as checked.

KazProof opens no connection unless you name a permission file on the command line. A project file cannot allow it, because everybody who proposes a change can edit that file.

The example serves the fictional help on your own computer. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

```sh
cp -r examples/published-help sample
cd sample
```

Start a server in a second window, in the same folder.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

## 1. Name the site

```diff
--- project.toml
-kind = "html"
-root = "site"
+kind = "live"
+address = "http://127.0.0.1:8000/"
+start = ["en/", "ar/"]
```

`address` is the folder in which the site lies, and nothing outside of it is asked. `start` names the first pages if they are not at the address itself.

```console
$ kazproof init project.toml
Created workspace for published-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
pages  changed  8 files  complete  content:113758ee21cc4a1b
site  not captured  0 files  unknown
  not inspected: site (not_permitted) reading a published site needs a permission file, name it with --permissions
```

The site was not asked. The result says so and is incomplete.

## 2. Allow it

Save this file outside of the project folder and its Git repository. KazProof refuses it anywhere inside.

```toml
# ../allowed.toml
schema = 1
project = "published-help"

[[network]]
source = "site"
origins = ["http://127.0.0.1:8000"]
until = "2027-12-31"
private = true
```

The permission belongs to one project, one source and one place, and it ends. `private = true` is only needed for a site that not everybody can reach, as this one on your own computer. `kazproof doctor project.toml --permissions ../allowed.toml` shows what a file allows without asking anybody.

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
pages  unchanged  8 files  complete  content:113758ee21cc4a1b
site  changed  6 files  complete  content:45bc74c2b5905c8e
```

## 3. Compare what readers get

```console
$ kazproof site project.toml --permissions ../allowed.toml
1 page as written, 5 pages different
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
```

KazProof also asked for each page that the project expects, whether anybody links to it or not. That the Arabic page about exports is missing is therefore known for sure.

## 4. Without the permission

`audit`, `watch` and every other command take the same option. Without it they use the last capture and tell its day.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
pages shown differently          5
pages shown as written           1
open findings                    6  (publication 6)
not linked                       0
statements waiting for a person  0
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
site was not read now, this is the capture of 2027-07-01
```

After `max_age_days`, 7 if you say nothing, the last capture is too old and the result is incomplete. A site can change on any day without a trace in your files.

## What is asked

- The site is read from its first pages, from the pages that the project expects, from those of the last capture, and from `sitemap.xml` or the lists that `robots.txt` names. From there links are followed inside the address.
- One request follows the other, with a pause between them. It names `KazProof` and the language. There are no cookies, no sign-in, no proxy and nothing about you or your project.
- `robots.txt` is obeyed. A page that it closes is a gap. `ignore_robots = true` in the permission file is meant for your own site. If the server cannot say whether there are such rules, nothing is read.
- The host is looked up once. If any of its addresses belongs to your computer or network, nothing is asked without `private = true`, and every later request goes to the address that was checked. An encrypted site needs a valid certificate.
- A capture ends after `max_pages` (1,000 if you say nothing), 1 GiB, 30 minutes, or 5 pages in a row without an answer. `max_file_bytes` limits a page.

## When a page counts as read

| The site | The capture |
| --- | --- |
| Answers with a page | Stored as it was sent. Other character sets are converted |
| Says that the page does not exist, or shows the same text as for an address that cannot exist | Known to be missing. If that text could also be a page before its scripts ran, a gap |
| Asks for a sign-in or a password, or refuses | A gap, `denied` |
| Does not answer completely, is too busy or reports an error | A gap, `unavailable` |
| Leads readers to another page | No page of its own. If the project expects this page, a gap |
| Leads readers elsewhere only for now, and the page was there before | A gap, not a deletion |
| Shows no text before its scripts ran | A gap, `unrendered`. Scripts are never run |
| Answers in another language if the reader prefers it | A gap, `negotiated`, because only one was read |
| Shows other text at `?tab=2` than without it | A gap, `query` |
| Shows other text at the end of the capture than at the start | A gap, `changed_while_reading` |
| Has more pages than the limit | A gap. The pages that were found and not asked are listed |

A capture with a gap is `partial`, and every command that uses it exits with 3. That includes later runs with `--no-snapshot`. Exclude pages on purpose with `exclude`, or complete the capture:

```sh
kazproof snapshot project.toml --source site --retry --permissions ../allowed.toml
```

`--retry` only asks for what is missing and keeps the rest. The age of the capture stays that of its oldest page.

If nothing of the site can be read, there is no new capture. The last one stays, and nothing counts as deleted.

## What it cannot see

- Text that scripts write. Capture the pages after the scripts ran, for example with the tool that builds or tests your site, and compare that folder as [the other guide](SITES.md) shows.
- Pages that nobody links to, lists or expects.
- What readers get after a sign-in, in another country, on another device or in an experiment.
- Addresses that only differ after the `?`. One of each form is tried, up to five for a page.
- Pictures and downloads. They are listed and not read, unless `include` names them.
