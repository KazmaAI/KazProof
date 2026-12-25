# من تدقيق قديم إلى إصدار معتمد

[This guide in English](BACKLOG.md)

ترك تدقيق من الشتاء الماضي قائمة ملاحظات. صُحّح بعضها منذ ذلك الحين، ونُسخ بعضها إلى صفحات أخرى، وتطلب إحداها دليلًا لا يملكه أحد. يبيّن هذا الدليل كيف تُحسم قائمة كهذه حتى لا يبقى منها شيء مفتوح، وكيف يتحمل شخص مسؤولية النتيجة، وكيف يمكن سحب ذلك.

كل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا. ويشرح دليل [تصحيح ما وُجد](REMEDIATION.ar.md) كل خطوة بصورة عامة. وتستطيع [النافذة](WINDOW.ar.md#المشاريع) أيضًا أن تستورد تدقيقًا قديمًا، مع معاينة أولًا.

```sh
cp -r examples/backlog sample
cd sample
```

| المجلد | ما هو |
| --- | --- |
| `audit` | التدقيق القديم: ست عبارات وست ملاحظات، [بصيغة أرشيف التدقيق](FORMATS.ar.md#أرشيف-التدقيق-الصيغة-1) |
| `product` | إعدادات المنتج كما هي اليوم |
| `guide` | المساعدة بالإنجليزية والعربية |
| `site` | المساعدة المنشورة، يصنعها `build.py` من دليل الاستخدام |

## 1. قراءة التدقيق القديم

```console
$ kazproof init project.toml
Created workspace for export-help. No source was read. Continue with kazproof snapshot.

$ kazproof import project.toml audit
Imported winter-audit.
claims     6
findings   6
withdrawn  0
documents  4
groups     0
winter  full  6 claims, 6 findings, 0 withdrawn
No source was read yet, so nobody can tell whether the sentences of this audit stand in your documents. Read them first with kazproof snapshot
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.

$ kazproof snapshot project.toml
product  changed  1 file  complete  content:232814d174efdb0c
guide  changed  4 files  complete  content:6ddcb450b2151076
site  changed  4 files  complete  content:228f6a2b6cbb4adf

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     5
insufficient                     1
said by the earlier audit only   6
pages shown as written           4
translations as the original     2
open findings                    6  (docs 6)
not linked                       0
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

يقول هذا الأرشيف بنفسه أي مصادر المشروع يقصد. وأغلب التدقيقات لا تقول ذلك، فانظر أولًا مع `--dry-run`. لا يكتب شيئًا، ويعدّ كم وُجد من الجمل القديمة ومن مواضع الأدلة:

```console
$ kazproof import project.toml audit --dry-run --map documents=site
Dry run. Nothing was written.
This audit was imported before with other sources. 6 statements would lie in the chosen ones now, and what was decided here stays.
claims     6
findings   6
withdrawn  0
documents  4
groups     0
winter  full  6 claims, 6 findings, 0 withdrawn
Of 6 old sentences, the words of 0 are in the chosen sources
  6 are on pages that the chosen source does not have
Of 2 places of evidence, 2 are there
Warning: most of the old sentences were not found. The chosen source does not have these pages, so it is probably another one
These sources fit better, 6 sentences and 2 places of evidence are found with them:
  --map documents=guide --map product=product
Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.
```

إذا لم توجد أغلب الجمل، فذلك تحذير. وإذا كانت مصادر أخرى أنسب بوضوح، يذكرها الأمر. يأخذ `--map documents=guide` مصدرًا واحدًا لكل المستندات. وكثيرًا ما يذكر تدقيق منتج كامل مساراته من أعلى المنتج، مثل `Help/en/start.md` و`Website/index.html`، وهناك كل مجلد مصدر مستقل. عندئذ يُعطى المصدر لبداية المسار: `--map Help/=guide --map Website/=site`. ويتابع المسار داخل المصدر بدون هذه البداية. وإذا كانت الصفحات أعمق هناك، فاذكر ذلك المجلد أيضًا، مثل `--map Help/=guide/v2/`. وتُؤخذ أطول بداية مناسبة، للمستندات وللأدلة. والبداية التي لا توجد في أي مسار تُرفض.

هل استوردت التدقيق بمصادر غير مناسبة؟ استورد التدقيق نفسه مرة أخرى بالمصادر المناسبة. تنتقل العبارات إليها، ويبقى ما تقرر هنا.

الإجابة المستوردة من تدقيق قديم هي ما قاله أحد في يناير. يحفظها KazProof، لكنها لا تُعد متحققًا منها. ولذلك يعدّها الفحص على حدة.

أي الجمل القديمة ما زال موجودًا؟ في هذه القائمة أرقام التدقيق القديم. وهي لا تقارن إلا الكلمات، وتقول ذلك. وبعد أن يجيب [تقييم الذكاء الاصطناعي](JUDGE.ar.md) أو إنسان، تقول أيضًا هل جملة اليوم خطأ. ولا يعرض `--answer wrong` إلا هذه الجمل.

```console
$ kazproof review earlier project.toml --text F-1
1 finding of an earlier audit
  the sentence still stands there  1
What the AI judge or a person says:
  nobody has judged the sentence of today  1

F-1  High  open  Its sentence still stands there
  How long export files are kept
  guide/en/export.md:3  Export files are kept for 30 days.
  finding:68b83de14b11cf3365d6b88c

What became of a sentence compares only words. A sentence that is not there any more can be corrected, moved or only put in another way
```

هل صُحّحت جملة قبل أن تستورد التدقيق؟ عندئذ لا توجد في KazProof نسخة مقروءة تُظهر الخطأ. أكّد السبب واستخدم `fix applied` كما يرد أدناه. يسجّل KazProof أقرب جملة إليها من جمل اليوم، ويقارنها أحد بالأدلة، ويتحقق منها شخص لم يسجّلها.

إذا كانت في الصفحة كلمات أخرى الآن، تعرض القائمة أقرب جملة من جمل اليوم. ولا يعرض `--became changed` إلا هذه الجمل، ولا يعرض `--became gone` إلا ما كان في صفحات لم تعد موجودة. وكل قائمة أخرى وكل تقرير يذكران الجملة القديمة بالطريقة نفسها: لا يذكرانها أبدًا على أنها نص اليوم إذا لم تكن في الصفحة.

والملاحظات مجموعة من قبل، لأن التدقيق القديم ذكر لأربع منها السطر نفسه من المنتج والتصحيح نفسه.

```console
$ kazproof group list project.toml
6 open findings. 0 in 0 causes, 6 in 3 proposals

Proposed. Use kazproof group confirm
cause:818793e87c089de7a943c49b  proposal  High  docs  4 findings in 4 places
  How long export files are kept
  The product deletes them after 14 days.
  Fix: Say 14 days.
    guide/en/export.md:3
    guide/en/questions.md:3
    guide/ar/export.md:3
    guide/ar/questions.md:3
cause:a486f7e679afe0a39d93366c  proposal  Medium  docs  1 finding in 1 place
  Size of an export
  The product stops after 400 rows.
  Fix: Say 400 rows, or raise the limit.
    guide/en/export.md:5
cause:57e49641d9a452c4273b42eb  proposal  Low  docs  1 finding in 1 place
  Speed of an export
  Nobody has measured it.
  Fix: Measure it, or remove the promise.
    guide/en/export.md:7
```

## 2. الاتفاق على الأسباب وتحديد الأدلة

ذكر التدقيق القديم أسطرًا فقط، ولا تستطيع أي قاعدة أن تقارن سطرًا بجملة. وربط واحد يعطي كل عبارات السبب قيمة تستطيع قاعدة أن تفحصها من الآن. وما تقوله كل جملة يُقرأ من صفحتها.

```console
$ kazproof group confirm project.toml cause:818793e87c089de7a943c49b cause:a486f7e679afe0a39d93366c cause:57e49641d9a452c4273b42eb --reason "Each has one reason" --actor kim
cause:818793e87c089de7a943c49b  4 findings for docs  How long export files are kept
cause:a486f7e679afe0a39d93366c  1 finding for docs  Size of an export
cause:57e49641d9a452c4273b42eb  1 finding for docs  Speed of an export

$ kazproof review link project.toml cause:818793e87c089de7a943c49b --source product --path settings.toml --key export.days --reason "This setting deletes the files" --actor kim
linked  Export files are kept for 30 days.
linked  Export files are kept for 30 days.
linked  تُحفظ ملفات التصدير لمدة 30 يومًا.
linked  تُحفظ ملفات التصدير لمدة 30 يومًا.
  behavior: product/settings.toml:2 export.days
The next audit or watch decides with it.

$ kazproof review link project.toml cause:a486f7e679afe0a39d93366c --source product --path settings.toml --key export.rows --limit maximum --reason "The product stops there" --actor kim
linked  An export has at most 500 rows.
  behavior: product/settings.toml:3 export.rows, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     4
insufficient                     1
supported                        1
said by the earlier audit only   1
pages shown as written           4
translations as the original     2
open findings                    6  (docs 6, 1 to verify)
not linked                       0
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

لا يقول الاسم `rows` إنه أكبر ما يمكن أن يحتويه ملف التصدير، ولذلك يقوله الربط. وقد تغيّر المنتج منذ التدقيق القديم، ويسمح الآن بـ 500 صف. وتلك العبارة صحيحة اليوم، وتنتظر ملاحظتها من يؤكد ذلك.

## 3. تصحيح كل مواضع السبب الأول

```console
$ kazproof fix propose project.toml cause:818793e87c089de7a943c49b --actor lee --output ../patches
fix:c2c851e69a4eca9aa4d74c65  proposed  by lee  for cause:818793e87c089de7a943c49b
  How long export files are kept
  Say 14 days.

4 places: 4 right with the patch
  guide/ar/export.md:3  right with the patch
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/ar/questions.md:3  right with the patch
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/en/export.md:3  right with the patch
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.
  guide/en/questions.md:3  right with the patch
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.

4 pages would wait for the site to be published again

Patches: guide for 4 files. No source was changed
Wrote guide.patch to patches. Apply a patch in the folder of its source, for example with git apply

$ kazproof fix approve project.toml cause:818793e87c089de7a943c49b --reason "Agrees with the product" --actor kim
fix:c2c851e69a4eca9aa4d74c65 is approved. Agrees with the product
```

والآن يغيّر أحد الصفحات. ولا يفعل KazProof ذلك أبدًا.

```diff
--- guide/en/export.md
-Export files are kept for 30 days.
+Export files are kept for 14 days.
--- guide/en/questions.md
-Export files are kept for 30 days.
+Export files are kept for 14 days.
--- guide/ar/export.md
-تُحفظ ملفات التصدير لمدة 30 يومًا.
+تُحفظ ملفات التصدير لمدة 14 يومًا.
--- guide/ar/questions.md
-تُحفظ ملفات التصدير لمدة 30 يومًا.
+تُحفظ ملفات التصدير لمدة 14 يومًا.
```

```console
$ kazproof fix applied project.toml cause:818793e87c089de7a943c49b --actor lee
fix:c2c851e69a4eca9aa4d74c65  applied  by lee, approved by kim
  How long export files are kept
8 places
  site/ar/export/index.html  still has the former state
    The passage “تُحفظ ملفات التصدير لمدة 14 يومًا.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/ar/questions/index.html  still has the former state
    The passage “تُحفظ ملفات التصدير لمدة 14 يومًا.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/en/export/index.html  still has the former state
    The passage “Export files are kept for 14 days.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  site/en/questions/index.html  still has the former state
    The passage “Export files are kept for 14 days.” differs: “14” became “30”. The site shows the text of revision content:6ddcb450b215
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
4 findings about pages that have to follow now belong to the cause
Record it again with kazproof fix applied when the other places have followed
```

لم ينظر التدقيق القديم في الموقع قط. وصفحاته تتبع دليل الاستخدام، ولذلك تدخل في السبب ما دامت تعرض الكلمات السابقة.

```console
$ python build.py

$ kazproof fix applied project.toml cause:818793e87c089de7a943c49b --actor lee
fix:c2c851e69a4eca9aa4d74c65  awaiting_verification  by lee, approved by kim
  How long export files are kept
8 places
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
  site/ar/export/index.html  is right now
  site/ar/questions/index.html  is right now
  site/en/export/index.html  is right now
  site/en/questions/index.html  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:818793e87c089de7a943c49b --actor lee --reason "I read all pages"
kazproof: lee wrote a part of this correction, somebody else has to verify it

$ kazproof fix verify project.toml cause:818793e87c089de7a943c49b --actor ann --reason "I read all pages"
fix:c2c851e69a4eca9aa4d74c65  verified
  How long export files are kept
8 places
  guide/ar/export.md:3  is right now
  guide/ar/questions.md:3  is right now
  guide/en/export.md:3  is right now
  guide/en/questions.md:3  is right now
  site/ar/export/index.html  is right now
  site/ar/questions/index.html  is right now
  site/en/export/index.html  is right now
  site/en/questions/index.html  is right now
8 findings closed. The check finds the mistake in the former state of every place, and in none now
```

من كتب التصحيح لا يستطيع أن يغلقه. أما مع شخص آخر، فتقيّم القاعدة نفسها صفحات اليوم وصفحات المرة السابقة، وتُغلق كل المواضع معًا.

## 4. حسم السببين الآخرين

صُحّح الحد الأقصى في المنتج. ولا يستطيع أحد أن يبيّن بدليل كم يستغرق التصدير، ولذلك تُحذف الجملة.

```diff
--- guide/en/export.md
-
-Most exports are ready within a minute.
--- guide/ar/export.md
-
-تكون معظم ملفات التصدير جاهزة خلال دقيقة.
```

```console
$ python build.py

$ kazproof fix applied project.toml cause:a486f7e679afe0a39d93366c --actor sam
fix:b48938c8a490b5a6755df12c  awaiting_verification  by sam
  Size of an export
1 place
  guide/en/export.md:5  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:a486f7e679afe0a39d93366c --actor ann --reason "The product allows 500 rows since spring"
fix:b48938c8a490b5a6755df12c  verified
  Size of an export
1 place
  guide/en/export.md:5  is right now
1 finding closed. The mistake in the former state was found by an earlier audit at 1 place. No rule could repeat that

$ kazproof fix applied project.toml cause:57e49641d9a452c4273b42eb --actor lee
fix:f351a859e280ff0503d941c7  awaiting_verification  by lee
  Speed of an export
1 place
  guide/en/export.md:7  no longer says it
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:57e49641d9a452c4273b42eb --actor ann --reason "No page promises it any more"
fix:f351a859e280ff0503d941c7  verified
  Speed of an export
1 place
  guide/en/export.md:7  no longer says it
1 finding closed. The mistake in the former state was found by an earlier audit at 1 place. No rule could repeat that
```

## 5. قراءة ما لم يقرأه التدقيق القديم

إغلاق الملاحظات لا يجعل الإصدار جاهزًا. كان في التدقيق القديم ست عبارات، ولا يعرف أحد ما الذي تقوله الصفحات غير ذلك.

```console
$ kazproof extract project.toml --source guide
4 pages read
guide  6 statements: 6 to check
Since the last reading: 1 new, 5 recorded by hand

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        5
pages shown as written           4
translations as the original     2
open findings                    0
not linked                       1
statements waiting for a person  0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof statements project.toml --path ar/export.md
2 statements

guide/ar/export.md
  3  checkable  تُحفظ ملفات التصدير لمدة 14 يومًا.
      claim:0eac512fad8d13ad90690226  1 piece of evidence
  5  checkable  يحتوي التصدير على 500 صف كحد أقصى.
      claim:5a942f9aa2518dc36b8f8a78  no evidence
```

تذكر الصفحة العربية الحد الأقصى أيضًا، وقد فات ذلك التدقيق القديم.

```console
$ kazproof review link project.toml claim:5a942f9aa2518dc36b8f8a78 --source product --path settings.toml --key export.rows --limit maximum --reason "The same limit" --actor kim
linked  يحتوي التصدير على 500 صف كحد أقصى.
  behavior: product/settings.toml:3 export.rows, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        6
pages shown as written           4
translations as the original     2
open findings                    0
not linked                       0
statements waiting for a person  0
```

## 6. اعتماد النتيجة

```console
$ kazproof baseline freeze project.toml --actor finn
Froze baseline:5a1f386ccfcd045bea6e1dca
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      21
cause        3
claim        17
coverage     4
decision     19
evidence     10
finding      10
occurrence   13
packet       1
receipt      6
remediation  3
selector     10
snapshot     7
source       3
Nothing prevents a clean label.

$ kazproof baseline promote project.toml --approver lee
kazproof: lee worked on fix:c2c851e69a4eca9aa4d74c65, another person has to approve

$ kazproof baseline promote project.toml --approver rita --reason "The findings of the winter are settled"
baseline:91c07d35be2246f8a03d61b2  clean, current, approved by rita on 2027-07-01

$ kazproof report project.toml --baseline approved
State of 2027-07-02T00:00:00Z, kept by baseline:91c07d35be2246f8a03d61b2
outstanding findings  0
affected places       0
open questions        0
```

## 7. شيء يتغير، واعتماد يُسحب

```diff
--- product/settings.toml
-rows = 500
+rows = 300
```

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                     2
supported                        4
pages shown as written           4
translations as the original     2
open findings                    2  (docs 2)
not linked                       0
statements waiting for a person  0

$ kazproof group list project.toml
2 open findings. 1 in 1 cause, 1 in 1 proposal

Causes
cause:a486f7e679afe0a39d93366c  confirmed  Medium  docs  1 finding in 1 place
  Size of an export
  product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
  Fix: State 300 rows in every place, or show why the statement is right.
    guide/en/export.md:5

Proposed. Use kazproof group confirm
cause:646211338bb2093b52bd0b2b  proposal  Medium  docs  1 finding in 1 place
  يحتوي التصدير على 500 صف كحد أقصى.
  product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
  Fix: State 300 rows in every place, or show why the statement is right.
  The same as in cause:a486f7e679afe0a39d93366c. Use kazproof group join
    guide/ar/export.md:5
```

عاد السبب الذي وُجد في الشتاء، بكلمات اليوم. وتصحيحه مفتوح من جديد، ويبقى مسجّلًا ما تم التحقق منه من قبل.

ماذا يعني ذلك للإصدار التالي؟ يقارن هذا الحاضر بالحالة التي اعتمدتها Rita. ويستطيع المشروع أن [يضع حدودًا](CHECKS.ar.md#8-حدود-توقف-التغيير) لما يجوز أن يكون جديدًا.

```console
$ kazproof baseline compare project.toml
Compared the last evaluation with baseline:91c07d35be2246f8a03d61b2 (clean, current, approved by rita on 2027-07-01)

New problems: 2
  Medium  for docs  Size of an export
      guide/en/export.md:5  en
    product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows. The earlier audit said: The product stops after 400 rows.
  Medium  for docs  يحتوي التصدير على 500 صف كحد أقصى.
      guide/ar/export.md:5  ar
    product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.
No longer outstanding: 0
Outstanding in both: 0
```

```console
$ kazproof baseline freeze project.toml --actor finn
Froze baseline:d84b20f6715a9cce3f0e7a18
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      21
cause        3
claim        17
coverage     4
decision     19
evidence     10
finding      11
occurrence   13
packet       1
receipt      6
remediation  3
selector     10
snapshot     8
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita
Not promoted. A clean label needs all of this resolved:
  2 findings that are not closed
  2 statements that are contradicted or in conflict

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2027-08-01T00:00:00Z --reason "The guide follows next week"
baseline:2e6f9b1047cd83a5f1b2906c  provisional, current, approved by rita on 2027-07-01, until 2027-08-01T00:00:00Z
  open: 2 findings that are not closed
  open: 2 statements that are contradicted or in conflict
```

يجد أحد أن ذلك كان تساهلًا أكثر من اللازم.

```console
$ kazproof baseline rollback project.toml --reason "Readers would count on 500 rows" --actor olga
Took back baseline:2e6f9b1047cd83a5f1b2906c, provisional, approved by rita on 2027-07-01
Now counts baseline:91c07d35be2246f8a03d61b2  clean, current, approved by rita on 2027-07-01

$ kazproof baseline list project.toml
2027-07-01T09:00:00Z  audit       baseline:5a1f386ccfcd045bea6e1dca  0 open  0 unknown
2027-07-01T09:00:00Z  clean       baseline:91c07d35be2246f8a03d61b2  0 open  0 unknown
  clean, current, approved by rita on 2027-07-01
2027-07-01T09:00:00Z  audit       baseline:d84b20f6715a9cce3f0e7a18  2 open  0 unknown
2027-07-01T09:00:00Z  provisional baseline:2e6f9b1047cd83a5f1b2906c  2 open  0 unknown
  provisional, revoked, approved by rita on 2027-07-01, until 2027-08-01T00:00:00Z, taken back by olga on 2027-07-01: Readers would count on 500 rows

$ kazproof baseline verify project.toml approved
baseline:91c07d35be2246f8a03d61b2  clean  verified
clean, current, approved by rita on 2027-07-01
members              127
modified             0
decided differently  0

$ kazproof report project.toml --compared-with approved
State of 2027-07-02T00:00:00Z
outstanding findings  2  (docs 2)
affected places       2
open questions        0
since 2027-07-01      new 1, reopened 1

$ kazproof fix show project.toml cause:818793e87c089de7a943c49b
fix:c2c851e69a4eca9aa4d74c65  verified  by lee, approved by kim  for cause:818793e87c089de7a943c49b
  How long export files are kept
  Say 14 days.
  I read all pages. 8 places are right now.

4 places: 4 changed
  guide/ar/export.md:3  changed
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/ar/questions.md:3  changed
    - تُحفظ ملفات التصدير لمدة 30 يومًا.
    + تُحفظ ملفات التصدير لمدة 14 يومًا.
  guide/en/export.md:3  changed
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.
  guide/en/questions.md:3  changed
    - Export files are kept for 30 days.
    + Export files are kept for 14 days.

2027-07-01T09:00:00Z  proposed by lee
2027-07-01T09:00:00Z  approved by kim  Agrees with the product
2027-07-01T09:00:00Z  applied by lee  4 places are right now. 4 places still have the former state.
2027-07-01T09:00:00Z  awaiting_verification by lee  8 places are right now.
2027-07-01T09:00:00Z  verified by ann  I read all pages. 8 places are right now.
```

يسري الاعتماد الأول من جديد. ولم يضع مع الثاني شيء من الملاحظات أو القرارات أو التصحيحات، وما زال التحقق من الحالتين ممكنًا.
