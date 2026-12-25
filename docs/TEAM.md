# Share the work of an audit in a team

[هذا الدليل بالعربية](TEAM.ar.md)

An audit ends with work for several people: writers correct a page, the legal team decides which of two dates counts, the builders repair the product. Not everybody may read every document. This page shows how to say who owns a source and who may read it, how everybody finds their part, and how to make a page about the whole audit that opens in a browser.

The example is an invented parcel service. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one. [Install KazProof](FIRST-STEPS.md#1-install) first, so that the command `kazproof` exists.

```sh
cp -r examples/team sample
cd sample
```

## 1. Say who owns a source and who may read it

```toml
[[sources]]
id = "drafts"
kind = "files"
root = "drafts"
role = "publication"
owner = "legal"
readers = ["legal", "mona"]
```

`owner` is the name of a team or a person who looks after the source. `readers` are the people and groups who may read it. A source without `readers` is open for everybody who gets results of this audit. The drafts of the example are only for the legal team and for Mona.

```console
$ kazproof init project.toml
Created workspace for sample-parcels. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
policy  changed  1 file  complete  content:0ef652df616e99d2
product  changed  1 file  complete  content:8a5019fd8d2815ab
help  changed  2 files  complete  content:c36305d56617d90b
drafts  changed  1 file  complete  content:4808a26dbf9b6986

$ kazproof claims project.toml claims.toml
1 claim, 1 occurrence, 1 selector, 4 revisions written

$ kazproof compare project.toml
terms  2 conflict
  2 statements without a governing one, 0 governing without a page

conflict  Customers can return a parcel within 30 days.  (policy/terms-2027.md:3)
  help/returns.md:3  Customers can return a parcel within 14 days.  comparison:160c9fe858198346bed14733
    value: at most 14 days, governing: at most 30 days
conflict  A lost parcel is refunded within 10 days.  (policy/terms-2027.md:5)
  drafts/terms-2028.md:3  A lost parcel is refunded within 5 days.  comparison:fc94230625ad9e543b28a44b
    value: at most 5 days, governing: at most 10 days

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                     1
open findings                    1  (docs 1)
not linked                       1
statements waiting for a person  0
points to review in documents    2  (conflict 2)
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

The help says 14 days where the terms say 30, a draft says 5 days where the terms say 10, and the product keeps the position of a parcel for 60 days instead of 90.

## 2. Find your part

```console
$ kazproof inbox project.toml
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 0 days  (correct 1, comparison 1)
  correct  Medium  since 2027-07-01, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 0 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-07-01, 0 days  (comparison 1)
  comparison  since 2027-07-01, 0 days  comparison:fc94230625ad9e543b28a44b
    A lost parcel is refunded within 5 days.
    drafts/terms-2028.md:3
    kazproof review accept project.toml comparison:fc94230625ad9e543b28a44b --reason REASON --actor NAME
```

Every piece of work stands with the owner of the source that they can change or decide about. A mistake that has to be corrected in the product stands with the owner of the product. If several teams own the places of one mistake, it stands with each of them and is counted once. If a source has no owner, the inbox names the side that can act, such as `docs` or `product`.

Below each piece stand its place, since when it waits and the command that takes it one step further. Words in capital letters are for you to fill in.

```console
$ kazproof inbox project.toml --owner legal
1 piece of work for legal

legal  1 waiting, the oldest since 2027-07-01, 0 days  (comparison 1)
  comparison  since 2027-07-01, 0 days  comparison:fc94230625ad9e543b28a44b
    A lost parcel is refunded within 5 days.
    drafts/terms-2028.md:3
    kazproof review accept project.toml comparison:fc94230625ad9e543b28a44b --reason REASON --actor NAME
```

`--owner` also takes a side, or the name of a person who has to do the next step of a correction.

## 3. Give everybody only what they may read

```console
$ kazproof access project.toml
drafts   legal, mona
help     everybody
policy   everybody
product  everybody

$ kazproof access project.toml writers
drafts   closed
help     open
policy   open
product  open
No source or document names writers as a reader, so writers sees what everybody may read

$ kazproof inbox project.toml --as writers
Only what may be read by writers
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 0 days  (correct 1, comparison 1)
  correct  Medium  since 2027-07-01, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 0 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-07-01, 0 days  (comparison 1)
  comparison  since 2027-07-01, 0 days  comparison:961eed2b459f18719c45a243
    A lost parcel is refunded within 10 days.
    policy/terms-2027.md:5
    kazproof review dismiss project.toml comparison:961eed2b459f18719c45a243 --reason REASON --actor NAME
```

With `--as`, the audit is decided again without everything that these people may not read. The conflict in the draft is gone, together with every number that would tell of it. For these readers no page repeats the sentence about lost parcels, so it is listed as one that a page may lack. Asking for it by its ID gets the same answer as asking for something that never existed. Several names count together, for example a person and their groups: `--as kim --as writers`.

These commands take `--as`: `sources`, `statements`, `read`, `uses`, `next`, `inbox`, `explain`, `report`, `dashboard`, `review list`, `review search`, `review show`, `group list`, `group show`, `fix list`, `fix show`, `baseline list` and `agent serve`. All of them only read.

An answer can differ for somebody who may read less. If the only source that proves a mistake is closed, the page is an open question for them and no mistake. The first line always says for whom a result was made.

## 4. Open the dashboard

```console
$ kazproof dashboard project.toml --in en --in ar
outstanding findings  1
waiting for somebody  3  (writers 2, legal 1)
The audit is incomplete.

Wrote 4 files to reports/dashboard
  dashboard.ar.html
  dashboard.en.html
  report.ar.html
  report.en.html
```

Add `--open` to see it at once in your browser. The files lie in `reports/dashboard`, and you can also open `dashboard.en.html` there with a double click.

| Part | What it shows |
| --- | --- |
| Summary | Outstanding findings, waiting work, statements with an answer, sources that were read completely, and the approval with what is new since then |
| Outstanding findings | Who can act and how grave it is. Each number leads to its places and evidence in the detailed report beside it |
| Waiting for somebody | The inbox, with filters for the owner, the kind of work and the severity. At most 300 pieces of work, the gravest first. `kazproof inbox` has the rest |
| History | How many findings were outstanding at the end of each day, and every state that was frozen or approved |
| Sources | Who owns each source, how old its last reading is and whether it was complete |

The page is a file. It holds no program, contacts nothing and changes nothing. It shows the moment in which it was made and says how to make it again, so run the command after each audit. To correct, decide or approve something, use the commands that stand in it, or do it in [the window](WINDOW.md).

A page for others needs a folder of its own, so that it never replaces yours.

```console
$ kazproof dashboard project.toml --as writers --output for-writers
Only what may be read by writers
outstanding findings  1
waiting for somebody  3  (writers 2, legal 1)
The audit is incomplete.

Wrote 2 files to for-writers
  dashboard.en.html
  report.en.html
```

It shows no commands, because they write into the workspace, which only its operator has.

[Keep an audit running](OPERATIONS.md) shows how to repeat all this every day, how to save it and what to do when somebody leaves.

## 5. What this protects, and what it does not

- **The names come from you.** KazProof knows no accounts and no passwords. Whoever runs the command decides for whom a result is made.
- **Hand over results, never the workspace.** The folder `.kazproof` holds every captured document and all history, and a backup of it as well. `--as` works on a copy inside of that folder. The copy belongs to you too. It is made again when the rights, the project or the results change, and it is removed after 30 days without use.
- **A file that you gave away stays as it is.** If somebody loses the right to read a source, make their page again and remove the old one where it lies.
- **Rights count for the whole history.** Whoever may read a document today may read what KazProof kept of its earlier versions, and whoever lost the right sees none of them.
- **Something can be missing without a name.** Results for others say that something may be missing if a document of a source that they know is closed. A source that is closed as a whole is never mentioned.

A service for many people needs more than this: it has to know who somebody is, take the names for `--as` from there and from nowhere else, answer each of them only from their own copy, keep no shared cache of answers, stop work for people who lost their rights and delete files that it made for them. Such a service is not a part of KazProof.
