# Walkthrough: from a promise to a recheck

A small fictional product keeps records for 30 days. Its help pages, its website, an Arabic translation and two policies talk about that. This walkthrough changes the product, moves the date and shows what KazProof reports. It needs no network, account or model. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

Install the package as described in the [preview guide](PREVIEW.md), then copy the example. KazProof writes only to a `.kazproof` folder inside the copy.

```sh
cp -r examples/sample-help sample
cd sample
```

## 1. Start from your own list of statements

`project.toml` names the sources and says which one decides what. `claims.toml` lists statements, where they appear and which setting, function, policy sentence or measurement decides them.

```console
$ kazproof init project.toml
Created workspace for sample-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  3 files  complete  content:3a65848caaa63cdf
product-v1  changed  1 files  complete  content:ee0c524c451cb27c
policy  changed  2 files  complete  content:8cb5eccc4498ecd6
drafts  changed  1 files  complete  content:3500c0a4593eba0f
help  changed  2 files  complete  content:cc96dafaa87cfb00
help-v1  changed  1 files  complete  content:2df19910c871d8dd
site  changed  1 files  complete  content:c590bb3077a6e2f7
measurements  changed  1 files  complete  content:1cc8531cb64b2ccb

$ kazproof claims project.toml claims.toml
8 claims, 9 occurrences, 10 selectors, 49 revisions written

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 12 rechecked answers
Standing: 11 supported, 1 waiting for a person, 0 open findings
```

Statements with a value were checked by rule. One statement describes a command. No rule can decide that, so it waits for a person.

```console
$ kazproof review list project.toml
1 statement waiting for a person
Run `sample export --days 7` to save the records of the last 7 days.
  help/guide.md:11  behavior  claim:export-example
  The statement has no value that can be checked by rule. A reviewer has to decide.

$ kazproof review decide project.toml claim:export-example --verdict supported --reason "Read the function" --actor reviewer-1
supported  behavior  occ:export-example.1@1

$ kazproof watch project.toml
No change since the evaluation at 2027-07-15T00:00:00Z.
Standing: 12 supported, 0 waiting for a person, 0 open findings
```

A run without changes says so in one line and ends with status 0.

## 2. Change the product

The default retention becomes 14 days.

```diff
--- product/settings.toml
-days = 30
+days = 14
```

`impact` shows the effect without recording a decision. `watch` shows the same and records it.

```console
$ kazproof impact project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
  because of product/settings.toml
now wrong  High  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
A watch would leave: 3 contradicted, 9 supported, 0 waiting for a person, 3 open findings. Nothing was recorded

$ kazproof watch project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
  because of product/settings.toml
now wrong  High  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 3 contradicted, 9 supported, 0 waiting for a person, 3 open findings
```

Three places are wrong now, among them the translation. The Enterprise plan has its own setting and version 1 has its own product, so their statements are listed only as related. The status is 1 because something new needs attention.

Ask why one of them is wrong, or what depends on a file.

```console
$ kazproof explain project.toml claim:retention-basic
Records on the Basic plan are kept for 30 days.
claim   claim:retention-basic@1
scope   plan basic
states  retention.days eq 30 day
help/guide.md:5  en  resolved
  behavior: contradicted  default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
    product/settings.toml retention.days  settings.toml:3  days = 14
    set aside: drafts answers obligation, not behavior
    set aside: policy answers obligation, not behavior
  obligation: supported  policy-days: stated 30 days, observed 30 days.
    policy/retention.md Records on the Basic plan are kept for 30 days.  retention.md:3  Records on the Basic plan are kept for 30 days.
    set aside: product is no authority under rule retention-policy
    set aside: drafts is a draft
    set aside: it takes effect on 2027-08-01T00:00:00Z
site/index.html:6  en  resolved
  behavior: contradicted  default-days: stated 30 days, observed 14 days. The policy asks for what the statement says, so the product has to be looked at first.
    product/settings.toml retention.days  settings.toml:3  days = 14
    set aside: drafts answers obligation, not behavior
    set aside: policy answers obligation, not behavior
  obligation: supported  policy-days: stated 30 days, observed 30 days.
    policy/retention.md Records on the Basic plan are kept for 30 days.  retention.md:3  Records on the Basic plan are kept for 30 days.
    set aside: product is no authority under rule retention-policy
    set aside: drafts is a draft
    set aside: it takes effect on 2027-08-01T00:00:00Z

$ kazproof uses project.toml product/plans.json
product/plans.json has 8 dependents
  product/plans.json plans[id=basic].price  selector:basic-price  reads key plans[id=basic].price
  product/plans.json plans[id=enterprise].retention_days  selector:enterprise-days  reads key plans[id=enterprise].retention_days
    The Basic plan costs $5 per month.  claim:price-basic  is decisive for the question of behavior
    Records on the Enterprise plan are kept for 30 days.  claim:retention-enterprise  is decisive for the question of behavior
      site/index.html:7  occ:price-basic.1  is stated in index.html
      help/guide.md:7  occ:retention-enterprise.1  is stated in guide.md
        behavior: supported  decision:0eb7ac24bae14f9c465f9f50  was decided for behavior
        behavior: supported  decision:db5cdd6e4fb018ea823ef1df  was decided for behavior
```

The guide says 30 days, and so does the approved policy. The product is what changed, so these findings go to the owner `product`. Whoever only corrected the guide would write down a broken promise.

## 3. Let time pass

No file changes here. A new policy applies from August. Until then the old one counts.

```console
$ kazproof watch project.toml --as-of 2027-07-31T23:59:59Z
No change since the evaluation at 2027-07-15T00:00:00Z.
Standing: 3 contradicted, 9 supported, 0 waiting for a person, 3 open findings

$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z
Compared with the evaluation at 2027-07-31T23:59:59Z, now at 2027-08-01T00:00:00Z

Direct effects: 6 of 6 rechecked answers
now wrong  High  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  obligation: supported → contradicted. policy-days-august: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z
now wrong  High  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  obligation: supported → contradicted. policy-days-august: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z
still wrong for another reason  High  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: contradicted → contradicted. default-days: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z
still wrong for another reason  High  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: contradicted → contradicted. default-days: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 6 contradicted, 6 supported, 0 waiting for a person, 6 open findings
```

From August the policy says 14 days as well. Now the guide is what has to change, so the findings of section 2 move on to the owner `docs`, with the date as the reason. The three new ones say that the guide contradicts the policy.

## 4. Move and reword

A page moves to a folder and a sentence is reformatted. Neither changes what the page promises.

```diff
--- help/guide.md
+++ help/start/guide.md
-Exports contain at most 5000 rows.
+Exports  contain at most **5000** rows.
```

```console
$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z
Compared with the evaluation at 2027-08-01T00:00:00Z

Changed
  help  1 file reformatted, 1 file renamed

Direct effects: 0 of 6 rechecked answers
Standing: 6 contradicted, 6 supported, 0 waiting for a person, 6 open findings
```

Now the sentence disappears. KazProof does not guess whether the new wording means the same.

```diff
--- help/start/guide.md
-Exports  contain at most **5000** rows.
+Exports are limited.
```

```console
$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z
Compared with the evaluation at 2027-08-01T00:00:00Z

Changed
  help  1 passage modified

Direct effects: 1 of 6 rechecked answers
lost its place  Medium  Exports contain at most 5000 rows.
    help/start/guide.md:13  en
  behavior: was supported. the statement is no longer in start/guide.md
  because of help/start/guide.md

Not covered: 1
  help/start/guide.md:13  text without a recorded statement  Sample Help > Export
Standing: 6 contradicted, 6 supported, 1 waiting for a person, 6 open findings

$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z --full
No change since the evaluation at 2027-08-01T00:00:00Z.
Standing: 6 contradicted, 6 supported, 1 waiting for a person, 6 open findings
```

`--full` rechecks everything from the content and compares the answers with the incremental ones. A difference would be reported as a missed invalidation.

## 5. Start from an audit that already exists

Take a fresh copy.

```sh
cp -r examples/sample-help sample
cd sample
```

The folder `audit` holds the result of an earlier audit in the [archive format](FORMATS.md). Its verdicts are kept with their origin. KazProof does not present them as its own.

```console
$ kazproof init project.toml
Created workspace for sample-help. No source was read. Continue with kazproof snapshot.

$ kazproof import project.toml audit
Imported spring-audit.
claims     5
findings   1
withdrawn  0
documents  2
groups     0
spring  full  5 claims, 1 findings, 0 withdrawn
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 5 rechecked answers
Standing: 1 insufficient, 4 supported, 0 waiting for a person, 1 open finding

$ kazproof watch project.toml
No change since the evaluation at 2027-07-15T00:00:00Z.
Standing: 1 insufficient, 4 supported, 0 waiting for a person, 1 open finding
```

```diff
--- product/settings.toml
-days = 30
+days = 14
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 2 of 3 rechecked answers
needs a new review  Medium  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
  behavior: was supported. settings.toml:3: “days = 30” became “days = 14”
  because of product/settings.toml
needs a new review  Medium  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: was supported. settings.toml:3: “days = 30” became “days = 14”
  because of product/settings.toml
Standing: 1 insufficient, 4 supported, 2 waiting for a person, 1 open finding

$ kazproof review list project.toml
2 statements waiting for a person
تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
  help/ar/guide.md:5  behavior  claim:5a0bae227d19a7fa0831a805
  was supported by archive:spring-audit. Changed evidence. settings.toml:3: “days = 30” became “days = 14”
Records on the Basic plan are kept for 30 days.
  help/guide.md:5  behavior  claim:273ddc0c78d16ef8d17534d0
  was supported by archive:spring-audit. Changed evidence. settings.toml:3: “days = 30” became “days = 14”
```

The archive has no rule for these statements, only a verdict and the line it was based on. That line changed, so a person has to look again. The other three statements stay as they are.

## Results for programs

Every command accepts `--json`. The fields of `impact` and `watch` are listed in the [format reference](FORMATS.md). The exit status is 0 when nothing new needs attention, 1 for a new direct effect and 3 if a source could not be read completely. An interrupted run ends with 130, and `kazproof resume project.toml` continues it with the same snapshots and the same time.
