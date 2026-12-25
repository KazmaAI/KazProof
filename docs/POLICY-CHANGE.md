# Walkthrough: a policy changes on a date

[هذا الدليل بالعربية](POLICY-CHANGE.ar.md)

A fictional shop has an approved returns policy and a support policy. From 1 July 2027 products can be returned within 14 days instead of 30. Help pages, an Arabic translation and a training guide still promise the old period. This walkthrough finds them before the date, reports them on the day and follows the correction. It needs no code, Git repository, network, account or model. Everything here is run by `tests/test_walkthrough.py`, so the output below is the real one.

```sh
cp -r examples/policy-change sample
cd sample
```

## 1. Compare the policies with the pages

`project.toml` names four folders and one rule: the folder `policy` governs `help`, `training` and `archive`. Nobody has to list statements first.

```console
$ kazproof init project.toml
Created workspace for sample-shop. No source was read. Continue with kazproof snapshot.

$ kazproof compare project.toml
support-policy  4 agrees, 1 conflict, 1 missing, 3 upcoming
  2 statements without a governing one, 0 governing without a page
  not compared: 1, the page is an archive
Set aside, and compared with nothing: 1 page
  archive/returns-2025.md  holds no more: status: archived
published pages  1 basis
2 sentences repeated at 4 places

conflict  Support requests are answered within 2 days.  (policy/support.md:8)
  training/first-week.md:5  Answer support requests within 3 days.  comparison:18d3b7bb61910afc055a84fa
    value: at most 3 days, governing: at most 2 days
upcoming  Customers can return a product within 14 days after delivery.  (policy/returns-2027.md:9)  from 2027-07-01
  help/ar/returns.md:3  يمكن للعملاء إرجاع المنتج خلال 30 يومًا بعد التوصيل.  comparison:f8c84b755b3515f1d15dcfb1
    value: at most 30 days, governing: at most 14 days
  help/returns.md:3  You can return a product within 30 days after delivery.  comparison:47e2ae69b7df01ac7babba2f
    value: at most 30 days, governing: at most 14 days
  training/first-week.md:3  Tell customers that they can return a product within 30 days after delivery.  comparison:47473a7dbfb91c7564f61f45
    value: at most 30 days, governing: at most 14 days
basis  82% of customers keep their first order.
  help/returns.md:9  comparison:36dbd069804e3893f3a0c77c
    does not say how many were counted, when it was measured
missing  Phone support is available for customers in Germany.  (policy/support.md:10)
  comparison:c321c866c76f058116f91b01
    statement: not on help/support.md, governing: Phone support is available for customers in Germany.
```

The new edition of the policy is known already, so three places are announced for 1 July. One training page is wrong today. The archived page of 2025 is not compared, because it describes its own time.

KazProof only proposes. A person confirms that the pairs are about the same subject, and may dismiss what is no problem. Agreements in other words are confirmed by their IDs, after somebody read both sentences, because a wrong one would hide a mistake for good.

```console
$ kazproof statements project.toml --lacking agrees
4 statements

help/ar/returns.md
  5  checkable  تُدفع المبالغ المستردة خلال 10 أيام.
      agrees with policy/returns-2026.md:10  Refunds are paid within 10 days.
      claim:5d5a0d92f2c34fbdb0fb8876  comparison:154b8165b8a66c67a3e36cbd, waits for somebody who compares both sentences

help/returns.md
  5  checkable  We pay refunds within 10 days.
      agrees with policy/returns-2026.md:10  Refunds are paid within 10 days.
      claim:f9ceca6d095c41cfbac15132  comparison:d340ae1f8529f92eaac07860, waits for somebody who compares both sentences
  7  checkable  You cannot return opened software.
      agrees with policy/returns-2026.md:12  Opened software cannot be returned.
      claim:076de3fb9c20d154e4e2163d  comparison:436ff146d02421f4fd22a0f3, waits for somebody who compares both sentences

help/support.md
  3  checkable  We answer support requests within 2 days.
      agrees with policy/support.md:8  Support requests are answered within 2 days.
      claim:60ff9ecd2b7844eb239df055  comparison:3522559a4aafc3ffda8f5075, waits for somebody who compares both sentences

$ kazproof review accept project.toml comparison:154b8165b8a66c67a3e36cbd comparison:3522559a4aafc3ffda8f5075 comparison:436ff146d02421f4fd22a0f3 comparison:d340ae1f8529f92eaac07860 --reason "Same subject" --actor mona
accepted  comparison:154b8165b8a66c67a3e36cbd  help/ar/returns.md:5  تُدفع المبالغ المستردة خلال 10 أيام.
accepted  comparison:3522559a4aafc3ffda8f5075  help/support.md:3  We answer support requests within 2 days.
accepted  comparison:436ff146d02421f4fd22a0f3  help/returns.md:7  You cannot return opened software.
accepted  comparison:d340ae1f8529f92eaac07860  help/returns.md:5  We pay refunds within 10 days.
Run kazproof watch to decide them.

$ kazproof review accept project.toml --relation upcoming --relation conflict --reason "Same subject" --actor mona
accepted  comparison:18d3b7bb61910afc055a84fa  training/first-week.md:5  Answer support requests within 3 days.
accepted  comparison:47473a7dbfb91c7564f61f45  training/first-week.md:3  Tell customers that they can return a product within 30 days after delivery.
accepted  comparison:47e2ae69b7df01ac7babba2f  help/returns.md:3  You can return a product within 30 days after delivery.
accepted  comparison:f8c84b755b3515f1d15dcfb1  help/ar/returns.md:3  يمكن للعملاء إرجاع المنتج خلال 30 يومًا بعد التوصيل.
Run kazproof watch to decide them.

$ kazproof review dismiss project.toml --relation missing --reason "Internal rule" --actor mona
dismissed  comparison:c321c866c76f058116f91b01  policy/support.md:10  Phone support is available for customers in Germany.

$ kazproof watch project.toml
First evaluation at 2027-06-15T00:00:00Z

Direct effects: 1 of 8 rechecked answers
now wrong  Medium  for docs  Answer support requests within 3 days.
    training/first-week.md:5  en
  obligation: not decided → contradicted. policy/support.md:8: “Support requests are answered within 2 days” differs in value: at most 3 days instead of at most 2 days.
Standing: 1 contradicted, 7 supported, 2 without evidence, 0 statements waiting for a person, 1 open finding (docs 1), 1 point to review in documents
```

One statement is wrong. The figure without a basis stays on the list until somebody answers it.

## 2. Change one policy today

```diff
--- policy/support.md
-Support requests are answered within 2 days.
+Support requests are answered within 1 day.
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-06-15T00:00:00Z

Changed
  policy  1 passage modified

Direct effects: 2 of 2 rechecked answers
now wrong  Medium  for docs  We answer support requests within 2 days.
    help/support.md:3  en
  obligation: supported → contradicted. policy/support.md:8: “Support requests are answered within 1 day” differs in value: at most 2 days instead of at most 1 day.
  because the statement or its evidence was recorded or edited
still wrong for another reason  Medium  for docs  Answer support requests within 3 days.
    training/first-week.md:5  en
  obligation: contradicted → contradicted. policy/support.md:8: “Support requests are answered within 1 day” differs in value: at most 3 days instead of at most 1 day.
  because the statement or its evidence was recorded or edited
Standing: 2 contradicted, 6 supported, 2 without evidence, 0 statements waiting for a person, 2 open findings (docs 2), 1 point to review in documents
```

Only the two statements about support requests were rechecked. The pages about returns have nothing to do with this change.

## 3. Let the date pass

No file changes. The last moment of June is quiet.

```console
$ kazproof watch project.toml --as-of 2027-06-30T23:59:59Z
No change since the evaluation at 2027-06-15T00:00:00Z.
Standing: 2 contradicted, 6 supported, 2 without evidence, 0 statements waiting for a person, 2 open findings (docs 2), 1 point to review in documents

$ kazproof watch project.toml --as-of 2027-07-01T00:00:00Z
Compared with the evaluation at 2027-06-30T23:59:59Z, now at 2027-07-01T00:00:00Z

Direct effects: 3 of 6 rechecked answers
now wrong  Medium  for docs  Tell customers that they can return a product within 30 days after delivery.
    training/first-week.md:3  en
  obligation: supported → contradicted. policy/returns-2027.md:9: “Customers can return a product within 14 days after delivery” differs in value: at most 30 days instead of at most 14 days.
  because a date passed on 2027-07-01T00:00:00Z
now wrong  Medium  for docs  You can return a product within 30 days after delivery.
    help/returns.md:3  en
  obligation: supported → contradicted. policy/returns-2027.md:9: “Customers can return a product within 14 days after delivery” differs in value: at most 30 days instead of at most 14 days.
  because a date passed on 2027-07-01T00:00:00Z
now wrong  Medium  for docs  يمكن للعملاء إرجاع المنتج خلال 30 يومًا بعد التوصيل.
    help/ar/returns.md:3  ar
  obligation: supported → contradicted. policy/returns-2027.md:9: “Customers can return a product within 14 days after delivery” differs in value: at most 30 days instead of at most 14 days.
  because a date passed on 2027-07-01T00:00:00Z

Related: 1 statement in 1 group, not rechecked
  1  the same subject You can return a product within … after delivery
Standing: 5 contradicted, 3 supported, 2 without evidence, 0 statements waiting for a person, 5 open findings (docs 5), 1 point to review in documents
```

The three promises of 30 days are wrong from this moment, in both languages. The refund period and the rule about software are the same in both editions. Their answers were rechecked and did not change.

## 4. Correct the pages

```diff
--- help/returns.md
-You can return a product within 30 days after delivery.
+You can return a product within 14 days after delivery.
```

```diff
--- help/returns.md
-82% of customers keep their first order.
+82% of 1,200 customers kept their first order in May 2027.
```

```diff
--- help/ar/returns.md
-يمكن للعملاء إرجاع المنتج خلال 30 يومًا بعد التوصيل.
+يمكن للعملاء إرجاع المنتج خلال 14 يومًا بعد التوصيل.
```

```console
$ kazproof watch project.toml --as-of 2027-07-01T00:00:00Z
Compared with the evaluation at 2027-07-01T00:00:00Z

Changed
  help  3 passages modified

Direct effects: 2 of 5 rechecked answers
now supported  Medium  You can return a product within 14 days after delivery.
    help/returns.md:3  en
  obligation: contradicted → supported. policy/returns-2027.md:9: the governing statement says the same: “Customers can return a product within 14 days after delivery”.
  because the statement or its evidence was recorded or edited
now supported  Medium  يمكن للعملاء إرجاع المنتج خلال 14 يومًا بعد التوصيل.
    help/ar/returns.md:3  ar
  obligation: contradicted → supported. policy/returns-2027.md:9: the governing statement says the same: “Customers can return a product within 14 days after delivery”.
  because the statement or its evidence was recorded or edited

Not covered: 1
  help/returns.md:9  1 statement without evidence  Returns

Related: 1 statement in 1 group, not rechecked
  1  the same subject You can return a product within … after delivery
Standing: 3 contradicted, 5 supported, 2 without evidence, 0 statements waiting for a person, 5 open findings (docs 5, 2 to verify)
```

The corrected statements are supported. The figure names its basis now and leaves the list. The training guide was not corrected and stays wrong. The findings stay open, because an edit alone does not close them.

## 5. When the evidence is lost

Somebody removes a sentence from the policy. The help page still makes the promise.

```diff
--- policy/returns-2027.md
-Opened software cannot be returned.
+Returns are free.
```

```console
$ kazproof watch project.toml --as-of 2027-07-01T00:00:00Z
Compared with the evaluation at 2027-07-01T00:00:00Z

Changed
  policy  1 passage modified

Direct effects: 1 of 6 rechecked answers
not proven  Medium  You cannot return opened software.
    help/returns.md:7  en
  obligation: supported → insufficient. policy/returns-2027.md:13: its place is missing, the statement was removed. A reviewer has to decide.
  because the statement or its evidence was recorded or edited

In documents: 1 new point
  missing  Returns are free.  (policy/returns-2027.md:13)
    comparison:3a23e6b454876a46c3150eab
      statement: not on help/ar/returns.md, governing: Returns are free.
Standing: 3 contradicted, 4 supported, 2 without evidence, 1 statement waiting for a person, 5 open findings (docs 5, 2 to verify), 1 point to review in documents

$ kazproof review list project.toml
1 statement waiting for a person, 1 point in documents
You cannot return opened software.
  help/returns.md:7  obligation  claim:076de3fb9c20d154e4e2163d
  policy/returns-2027.md:13: its place is missing, the statement was removed. A reviewer has to decide.

In documents. Use kazproof review accept or dismiss
  missing  Returns are free.  (policy/returns-2027.md:13)
    comparison:3a23e6b454876a46c3150eab
      statement: not on help/ar/returns.md, governing: Returns are free.
```

Nothing proves the statement any more, and nothing contradicts it either. It waits for a person instead of keeping its old answer.

## 6. When two policies disagree

```diff
--- policy/support.md
-Phone support is available for customers in Germany.
+Refunds are paid within 20 days.
```

```console
$ kazproof watch project.toml --as-of 2027-07-01T00:00:00Z
Compared with the evaluation at 2027-07-01T00:00:00Z

Changed
  policy  1 passage modified

Direct effects: 0 of 3 rechecked answers

In documents: 1 new point
  disagreement  Refunds are paid within 10 days.  (policy/returns-2027.md:11)
    policy/support.md:10  Refunds are paid within 20 days.  comparison:898fbc200e223f35b61b2079
      value: at most 20 days, first: at most 10 days
Standing: 3 contradicted, 4 supported, 2 without evidence, 1 statement waiting for a person, 5 open findings (docs 5, 2 to verify), 2 points to review in documents
```

Both policies are approved and in force. KazProof does not choose between them. The owner of the policies has to.
