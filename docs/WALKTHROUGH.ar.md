# مثال كامل: منتج يتغير

[This guide in English](WALKTHROUGH.md)

منتج صغير من نسج الخيال يحفظ السجلات 30 يومًا. وتتحدث عن ذلك صفحات المساعدة فيه وموقعه وترجمة عربية وسياستان. يغيّر هذا المثال المنتج، ثم يغيّر التاريخ، ويبيّن ما يقوله KazProof. ولا يحتاج إلى شبكة ولا حساب ولا نموذج. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا.

[ثبّت KazProof](FIRST-STEPS.ar.md#1-التثبيت)، ثم انسخ المثال. لا يكتب KazProof إلا في المجلد `.kazproof` داخل النسخة.

```sh
cp -r examples/sample-help sample
cd sample
```

## 1. البدء بقائمة عبارات من عندك

يحدد `project.toml` المصادر، ويقول أيها يحسم ماذا. وفي `claims.toml` قائمة عبارات، مع المواضع التي ترد فيها، والإعداد أو الدالة أو جملة السياسة أو القياس الذي يحسم كلًّا منها.

```console
$ kazproof init project.toml
Created workspace for sample-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  3 files  complete  content:3a65848caaa63cdf
product-v1  changed  1 file  complete  content:ee0c524c451cb27c
policy  changed  2 files  complete  content:8cb5eccc4498ecd6
drafts  changed  1 file  complete  content:3500c0a4593eba0f
help  changed  2 files  complete  content:cc96dafaa87cfb00
help-v1  changed  1 file  complete  content:2df19910c871d8dd
site  changed  1 file  complete  content:c590bb3077a6e2f7
measurements  changed  1 file  complete  content:1cc8531cb64b2ccb

$ kazproof claims project.toml claims.toml
8 claims, 9 occurrences, 10 selectors, 49 revisions written

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 12 rechecked answers
Standing: 11 supported, 1 statement waiting for a person, 0 open findings
```

العبارات التي فيها قيمة فُحصت بقاعدة. وهناك عبارة تصف أمرًا. لا تستطيع أي قاعدة أن تحسمها، ولذلك تنتظر إنسانًا.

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
Standing: 12 supported, 0 statements waiting for a person, 0 open findings
```

التشغيل الذي لم يتغير فيه شيء يقول ذلك في سطر واحد، وينتهي بالرمز 0.

## 2. تغيير المنتج

تصبح مدة الحفظ الافتراضية 14 يومًا.

```diff
--- product/settings.toml
-days = 30
+days = 14
```

يعرض `impact` الأثر دون تسجيل إجابة. ويعرض `watch` الشيء نفسه ويسجّله.

```console
$ kazproof impact project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml
now wrong  High  for product  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
A watch would leave: 3 contradicted, 9 supported, 0 statements waiting for a person, 3 open findings (product 3). Nothing was recorded

$ kazproof watch project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml
now wrong  High  for product  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 14 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 3 contradicted, 9 supported, 0 statements waiting for a person, 3 open findings (product 3)
```

ثلاثة مواضع خطأ الآن، ومنها الترجمة. ولخطة Enterprise إعداد خاص بها، وللإصدار 1 منتج خاص به، ولذلك تُذكر عباراتهما على أنها ذات صلة فقط. ورمز الخروج هو 1 لأن شيئًا جديدًا يحتاج إلى انتباه.

اسأل لماذا صار أحدها خطأ، أو ما الذي يعتمد على ملف.

```console
$ kazproof explain project.toml claim:retention-basic
Records on the Basic plan are kept for 30 days.
claim   claim:retention-basic@1
scope   plan basic
states  retention.days eq 30 day
help/guide.md:5  en  resolved
  behavior: contradicted  default-days: stated 30 days, observed 14 days.
    finding for product: High  open  The policy asks for what the statement says, so the product has to be looked at first.
    product/settings.toml retention.days  settings.toml:3  days = 14
    set aside: drafts answers obligation, not behavior
    set aside: policy answers obligation, not behavior
  obligation: supported  policy-days: stated 30 days, observed 30 days.
    policy/retention.md Records on the Basic plan are kept for 30 days.  retention.md:3  Records on the Basic plan are kept for 30 days.
    set aside: product is no authority under rule retention-policy
    set aside: drafts is a draft
    set aside: it takes effect on 2027-08-01T00:00:00Z
site/index.html:6  en  resolved
  behavior: contradicted  default-days: stated 30 days, observed 14 days.
    finding for product: High  open  The policy asks for what the statement says, so the product has to be looked at first.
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

يقول دليل الاستخدام 30 يومًا، وتقول ذلك أيضًا السياسة المعتمدة. المنتج هو الذي تغيّر، ولذلك تقع هذه الملاحظات على الجهة المسؤولة `product`. ومن يكتفي بتصحيح دليل الاستخدام يسجّل وعدًا لم يُوفَ به.

## 3. مرور الوقت

لا يتغير هنا أي ملف. تسري سياسة جديدة من أغسطس، وحتى ذلك الحين تسري القديمة.

```console
$ kazproof watch project.toml --as-of 2027-07-31T23:59:59Z
No change since the evaluation at 2027-07-15T00:00:00Z.
Standing: 3 contradicted, 9 supported, 0 statements waiting for a person, 3 open findings (product 3)

$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z
Compared with the evaluation at 2027-07-31T23:59:59Z, now at 2027-08-01T00:00:00Z

Direct effects: 3 of 6 rechecked answers
now wrong  High  for docs  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  obligation: supported → contradicted. policy-days-august: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z
now wrong  High  for docs  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  obligation: supported → contradicted. policy-days-august: stated 30 days, observed 14 days.
  because a date passed on 2027-08-01T00:00:00Z

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 6 contradicted, 6 supported, 0 statements waiting for a person, 6 open findings (docs 6)
```

من أغسطس تقول السياسة أيضًا 14 يومًا. والآن دليل الاستخدام هو الذي يجب أن يتغير، ولذلك تنتقل ملاحظات القسم 2 إلى الجهة المسؤولة `docs`. وتقول الملاحظات الثلاث الجديدة إن دليل الاستخدام يخالف السياسة.

## 4. النقل وإعادة الصياغة

تُنقل صفحة إلى مجلد، ويتغير تنسيق جملة. ولا يغيّر أي منهما ما تَعِد به الصفحة.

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
Standing: 6 contradicted, 6 supported, 0 statements waiting for a person, 6 open findings (docs 6)
```

والآن تختفي الجملة. ولا يخمّن KazProof هل تعني الصياغة الجديدة الشيء نفسه.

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
Standing: 6 contradicted, 6 supported, 1 statement waiting for a person, 6 open findings (docs 6)

$ kazproof watch project.toml --as-of 2027-08-01T00:00:00Z --full
No change since the evaluation at 2027-08-01T00:00:00Z.
Standing: 6 contradicted, 6 supported, 1 statement waiting for a person, 6 open findings (docs 6)
```

يفحص `--full` كل شيء من جديد من المحتوى نفسه، ويقارن الإجابات بإجابات الفحص الذي تناول التغيير وحده. وأي اختلاف بينهما يُذكر على أنه إجابة قديمة لم تُكتشف.

## 5. البدء من تدقيق موجود

خذ نسخة جديدة.

```sh
cp -r examples/sample-help sample
cd sample
```

في المجلد `audit` نتيجة تدقيق سابق [بصيغة التدقيق المحفوظ](FORMATS.ar.md). تُحفظ إجاباته مع أصلها. ولا يعرضها KazProof على أنها إجاباته.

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
spring  full  5 claims, 1 finding, 0 withdrawn
No source was read yet, so nobody can tell whether the sentences of this audit stand in your documents. Read them first with kazproof snapshot
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 5 rechecked answers
Never read: policy, drafts, help-v1, site. Use kazproof extract to find what their pages state
Standing: 1 insufficient, 4 supported, 5 of these said by the earlier audit only, 0 statements waiting for a person, 1 open finding (docs 1)

$ kazproof watch project.toml
No change since the evaluation at 2027-07-15T00:00:00Z.
Standing: 1 insufficient, 4 supported, 5 of these said by the earlier audit only, 0 statements waiting for a person, 1 open finding (docs 1)
```

يُذكر `Never read` (لم يُقرأ قط) مرة واحدة. جاءت العبارات الخمس مع التدقيق السابق، ولم يبحث أحد بعد عن غيرها في هذه المصادر.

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
Standing: 1 insufficient, 4 supported, 5 of these said by the earlier audit only, 2 statements waiting for a person, 1 open finding (docs 1)

$ kazproof review list project.toml
2 statements waiting for a person
تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
  help/ar/guide.md:5  behavior  claim:5a0bae227d19a7fa0831a805
  was supported by archive:spring-audit. Changed evidence. settings.toml:3: “days = 30” became “days = 14”
Records on the Basic plan are kept for 30 days.
  help/guide.md:5  behavior  claim:273ddc0c78d16ef8d17534d0
  was supported by archive:spring-audit. Changed evidence. settings.toml:3: “days = 30” became “days = 14”
```

ليس في التدقيق السابق قاعدة لهذه العبارات، بل إجابة والسطر الذي استندت إليه. وقد تغيّر هذا السطر، فيجب أن ينظر فيها إنسان من جديد. وتبقى العبارات الثلاث الأخرى كما هي.

## نتائج للبرامج

يقبل كل أمر الخيار `--json`. وحقول `impact` و`watch` مذكورة في [دليل الصيغ](FORMATS.ar.md). ورمز الخروج هو 0 إذا لم يوجد جديد يحتاج إلى انتباه، و1 إذا كان هناك أثر مباشر جديد، و3 إذا تعذّرت قراءة مصدر كاملًا. والتشغيل الذي أُوقف ينتهي بالرمز 130، ويكمله `kazproof resume project.toml` بالنسخ المقروءة نفسها والوقت نفسه.
