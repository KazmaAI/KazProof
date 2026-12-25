# فحص تغيير قبل قبوله

[This guide in English](CHECKS.md)

يقترح أحد تغييرًا في مستودع. يستطيع KazProof أن يقول ما الذي يفعله التغيير بالمستندات قبل أن يقبله أحد: أي العبارات ستصبح خطأ، وأي الترجمات لن تعود مناسبة، وما الذي يصلحه التغيير. وما كان خطأ من قبل يُعد، لكن لا يُنسب إلى التغيير.

النتيجة نصيحة. لا يُرسل شيء، ولا يُكتب شيء في المستودع، ولا يُشغَّل شيء من التغيير.

## 1. تحديد طريقة فحص التغييرات

```sh
cp -r examples/change-checks sample
```

في ملف المشروع جدول لذلك.

| المفتاح في `[change]` | معناه | الافتراضي |
| --- | --- | --- |
| `claims` | الملفات التي فيها عبارات وأدلة تخص المشروع | لا شيء |
| `extract` | المصادر التي تُقرأ منها العبارات تلقائيًا | كل المصادر التي فيها صفحات |
| `compare` | هل تُقارن العبارات أيضًا بعضها ببعض | `false` |
| `comment` | هل يجوز عرض الملخص القصير حيث يناقش الناس التغيير | `false` |

```console
$ git init -q -b main

$ git add -A

$ git commit -q -m "The free plan"

$ git checkout -q -b more-files
```

## 2. فحص فرع

يجب أن يحتفظ المنتج بعدد أكبر من الملفات. يغيّر أحد المنتج والصفحة الإنجليزية، وينسى الصفحة العربية.

```diff
--- product/limits.toml
-kept = 30
+kept = 50
```

```diff
--- guide/en/limits.md
-You can keep 30 files.
+You can keep 50 files.
```

```console
$ git commit -q -a -m "Keep more files"

$ kazproof change check project.toml --base main
Compared 94a9146b2a09 (main) with 862401c14245 (HEAD)
The rules are those of project.toml in 94a9146b2a09

New problems: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
  Medium  for docs  يمكنك الاحتفاظ بـ 30 ملفًا.
      guide/ar/limits.md:3  ar
    kept: stated 30, observed 50.
No longer wrong: 0
New open questions: 1
  recheck  guide/en/limits.md:3  You can keep 30 files.  Lost statement. the statement is no longer in en/limits.md
Found before this change: 0
```

في الصفحة العربية خطآن: لا تقول ما يفعله المنتج، ولا تقول ما تقوله الصفحة الإنجليزية. والجملة الإنجليزية جديدة، ولم يؤكدها أحد بعد. ولذلك هي سؤال وليست مشكلة.

## 3. لا يقرر التغيير كيف يُقيَّم

يؤخذ ملف المشروع والملفات التي فيها العبارات من الفرع الذي أُعدّ التغيير له. وإلا لاستطاع التغيير أن يزيل القاعدة التي يخالفها.

```diff
--- project.toml
-ar = ["ar/**"]
+ar = ["none/**"]
```

```console
$ git commit -q -a -m "Do not look at Arabic"

$ kazproof change check project.toml --base main --limit 1
Compared 94a9146b2a09 (main) with f8e90fd7d3e4 (HEAD)
The rules are those of project.toml in 94a9146b2a09
The change also edits project.toml. That did not count for this check

New problems: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
No longer wrong: 0
New open questions: 1
  recheck  guide/en/limits.md:3  You can keep 30 files.  Lost statement. the statement is no longer in en/limits.md
Found before this change: 0
1 more entry with a higher --limit
```

```console
$ git reset -q --hard HEAD~1
```

بعد النظر في القواعد أو العبارات التي تغيّرت، يعرض `--policy REVISION` النتيجة بها. وتذكر النتيجة ذلك. وهذه أيضًا طريقة التغيير الذي يضيف أول ملف مشروع. ولا تذكر إلا نسخة تثق بها.

وما الذي يؤخذ من التغيير غير ذلك؟ محتواه فقط. يعطيه Git من مخزنه الخاص، ولذلك لا تُحسب الملفات الموجودة على القرص ولا الروابط ولا المرشحات ولا البرامج التلقائية (hooks) في المستودع. وإذا قُبلت تغييرات أخرى في هذه الأثناء، ينظر الفحص في نتيجة الدمج. وإذا تعذّر دمج الاثنين، فلا توجد نتيجة.

## 4. قبل تسجيل التغيير

يفحص `--staged` ما أُعدّ للتسجيل التالي في Git.

```diff
--- guide/ar/limits.md
-يمكنك الاحتفاظ بـ 30 ملفًا.
+يمكنك الاحتفاظ بـ 50 ملفًا.
```

```console
$ git add guide

$ kazproof change check project.toml --staged
Compared 862401c14245 (HEAD) with what is staged
The rules are those of project.toml in 862401c14245

New problems: 0
No longer wrong: 2
  High  for translation  The passage “You can keep 50 files.” says 50 files, the Arabic version says 30 files
      guide/ar/limits.md  ar
  Medium  for docs  يمكنك الاحتفاظ بـ 30 ملفًا.
      guide/ar/limits.md:3  ar
    kept: stated 30, observed 50.
New open questions: 1
  recheck  guide/ar/limits.md:3  يمكنك الاحتفاظ بـ 30 ملفًا.  Lost statement. the statement is no longer in ar/limits.md
Found before this change: 0
Not checked, because the base itself does not fit its claims: 1
  claims.toml  en/limits.md  the quoted text was not found
```

زال الخطأ من الصفحة العربية. ولم تُفحص عبارة واحدة: غيّر التسجيل السابق الجملة الإنجليزية، ولم يغيّر أحد العبارة عنها في `claims.toml`. ويبقى ذلك ظاهرًا إلى أن يغيّرها أحد. ولا يُحسب على هذا التغيير.

[هذا البرنامج التلقائي](../examples/change-checks/integrations/pre-commit) يفعل ذلك قبل كل تسجيل. لاستخدامه انسخه إلى `.git/hooks/pre-commit`. ولإيقافه احذفه من هناك. ومع `git commit --no-verify` يتم التسجيل بدونه مرة واحدة.

ويبقى `kazproof impact` طريقة النظر في الملفات التي تعمل عليها، بكل ما تعرفه البيانات المحفوظة.

## 5. ملفات الفحص

مع `--output FOLDER` يكتب الفحص نتيجته في `change.json`، وملخصًا قصيرًا في `comment.en.md`، وكل تقرير يذكره `--format`. ومع `--in ar` يكون الملخص بالعربية. وتظهر كل الملفات معًا في النهاية. والفحص الذي أُوقف لا يترك أي ملف.

```console
$ git commit -q -m "Arabic follows"

$ kazproof change check project.toml --base main --output ../check --in en --in ar --format sarif --limit 1
Compared 94a9146b2a09 (main) with 057268bc18a6 (HEAD)
The rules are those of project.toml in 94a9146b2a09

New problems: 0
No longer wrong: 0
New open questions: 2
  recheck  guide/ar/limits.md:3  يمكنك الاحتفاظ بـ 30 ملفًا.  Lost statement. the statement is no longer in ar/limits.md
Found before this change: 0
1 more entry with a higher --limit

Wrote 4 files to check
```

في الملخص عشر مشكلات على الأكثر، ويبقى أصغر من أكبر حجم تقبله الخدمات. ويقول كم بقي غيرها. ويذكر ملف SARIF كل موضع بمساره في المستودع، فتستطيع الخدمة التي تعرف هذه الصيغة أن تعرض الملاحظات بجانب الأسطر.

للملاحظات والمواضع الرموز نفسها التي لها في بياناتك المحفوظة، إذا كانت فيها العبارات نفسها. ويعرض `kazproof explain CONFIG finding:ID` هناك ما تكتفي النتيجة بذكره، ويحصل الوكلاء على الإجابة نفسها.

والتكرار يعطي الملفات نفسها بايتًا ببايت. وكل ما فيها يتحدث عن اللحظة `as_of` في ملف المشروع.

## 6. في طلب سحب

[سير العمل هذا على GitHub](../examples/change-checks/integrations/github-workflow.yml) يفحص كل طلب سحب، ويعرض الملخص في صفحة المهمة. إنه ملف للنسخ، ولا يستخدمه شيء في هذا المستودع. ولا يستطيع إلا القراءة، ولا يحصل على أي أسرار. وما يجده لا يوقف المهمة، إلا إذا وضع مشروعك [حدودًا](#8-حدود-توقف-التغيير).

| رمز الخروج | معناه مع `--gate-only`، كما في المثال | المهمة |
| --- | --- | --- |
| 0 | لم يتجاوز التغيير أي حد، أو لا توجد حدود. اقرأ الملخص | تنجح |
| 1 | تجاوز التغيير حدًا | تتوقف |
| 2 | خيار أو ملف مشروع أو مجلد غير صحيح | تتوقف |
| 3 | الفحص غير مكتمل، أو لا توجد نتيجة | تتوقف |
| 4 | تعطّل KazProof نفسه | تتوقف |
| 130 | أُوقف الفحص | تتوقف |

- **الرمز 3 ليس نجاحًا.** يقول الملخص عندئذ إن الفحص غير مكتمل. ومن الأسباب: أساس غير موجود، أو نسخة من المستودع دون سجلها، أو تعارض في الدمج، أو مصدر لا يمكن قراءته، أو فرع تحرك أثناء الفحص.
- **ثبّت KazProof أولًا** كما في المثال، وشغّله باسم `kazproof`. أما `python -m kazproof` داخل نسخة من المستودع فقد يشغّل مجلدًا باسم `kazproof` جاء مع التغيير.
- **يستطيع التغيير أن يعدّل ملف سير العمل أيضًا.** تأخذ الخدمات سير العمل من طلب السحب نفسه. ويرى المراجعون ذلك في التغيير. وإذا كان يجب أن تصمد النتيجة أمام من يريد الخداع، فشغّل الفحص على جهاز أو في سير عمل لا يستطيع التغيير تعديله.
- **لإنهائه** احذف ملف سير العمل. لم يُعدّ شيء غيره.

## 7. تعليق، إذا أردت

لا يكتب KazProof في أي خدمة أبدًا. لكنه يستطيع أن يقول ماذا يجب أن يفعل برنامج من عندك. أعطه التعليقات الموجودة الآن كما تعرضها الخدمة، والحساب الذي يكتب الملخصات، وأحدث نسخة مسجّلة من التغيير.

```console
$ kazproof change comment ../check --comments integrations/comments.json --author checks-bot --head $(git rev-parse HEAD)
create  There is no note yet.
```

| الإجابة | متى |
| --- | --- |
| `create` | لا يوجد ملخص بعد، وهناك ما يقال |
| `update` | يقول الملخص الموجود شيئًا آخر، مثلًا لأن التغيير صُحّح |
| `none` | الملخص موجود من قبل، أو لم يُعثر على شيء، أو تقدّم التغيير بعد الفحص، أو التعليقات غير مسموحة، أو أحد المصادر ليس للجميع |

ولذلك فالإشعار الذي يصل مرتين لا يؤدي إلى تعليق ثانٍ. ولا تُحسب إلا تعليقات الحساب المذكور، لأن أي شخص يستطيع نسخ السطر الذي يميز الملخص.

- يجب أن يرد `comment = true` في ملف المشروع في الأساس. وبدونه تكون الإجابة دائمًا `none`.
- إذا كان لمصدر `readers`، فالإجابة `none`، إلا إذا أُجري الفحص مع `--for` و[ملف أذونات](REPORTS.ar.md). ويترك `--for` ما لا يجوز للجمهور أن يراه. ويبقى محسوبًا في رمز الخروج.
- لا تكتب التعليقات إلا من مهمة لا يستطيع التغيير تعديلها، وأجرِ الفحص في المهمة نفسها. فالملف الخارج من مهمة تخص التغيير قد يقول أي شيء.

## 8. حدود توقف التغيير

يقدم الفحص نصيحة إلى أن يقول مشروعك غير ذلك. ويفعل ذلك جدول في ملف المشروع.

```diff
--- project.toml
-comment = true
+comment = true
+
+[gate]
+new = { Critical = 0, High = 0, Medium = 1 }
```

| المفتاح في `[gate]` | معناه |
| --- | --- |
| `new` | لكل درجة خطورة عدد المشكلات الجديدة المسموح به. والدرجة التي لا تُذكر ليس لها حد |
| `questions` | عدد الأسئلة المفتوحة الجديدة المسموح به. ولا تُحسب العبارات التي بلا أدلة |
| `tables` | عدد الجداول المولَّدة التي يجوز للتغيير أن يتركها قديمة |
| `enabled` | يوقف `false` الحدود. وتبقى ظاهرة |

تسري الحدود فور وجودها في الفرع الذي تُعد التغييرات له.

```console
$ git add -A

$ git commit -q -m "Set limits"

$ git branch -q -f main

$ git checkout -q -b fewer-days
```

```diff
--- product/limits.toml
-days = 7
+days = 5
```

```console
$ git commit -q -a -m "Empty the bin sooner"

$ kazproof change check project.toml --base main --gate-only
Compared 52aef0c19ebd (main) with 0174e293e093 (HEAD)
The rules are those of project.toml in 52aef0c19ebd

New problems: 2
  Medium  for docs  Deleted files stay in the bin for 7 days.
      guide/en/limits.md:5  en
    days: stated 7 days, observed 5 days.
  Medium  for docs  تبقى الملفات المحذوفة في السلة 7 أيام.
      guide/ar/limits.md:5  ar
    days: stated 7 days, observed 5 days.
No longer wrong: 0
Found before this change: 0
Not checked, because the base itself does not fit its claims: 2
  claims.toml  en/limits.md  the quoted text was not found
  claims.toml  ar/limits.md  the quoted text was not found
Gate: failed
  Critical 0 (at most 0), High 0 (at most 0), Medium 2 (at most 1, too many)
```

ينتهي هذا برمز الخروج 1. وعند وجود حدود، هي وحدها التي تقرر بين 0 و1. وتعرض النتيجة كل مشكلة في الحالتين.

| | رمز الخروج 1 دون `--gate-only` | رمز الخروج 1 مع `--gate-only` |
| --- | --- | --- |
| لا يوجد جدول `[gate]`، أو `enabled = false` | شيء جديد يحتاج إلى انتباه | أبدًا |
| توجد حدود | تجاوز التغيير حدًا | تجاوز التغيير حدًا |

- **العطل ليس نجاحًا أبدًا.** إذا لم يكتمل الفحص، فلا يُبت في الحدود، ورمز الخروج 3. وإذا لم توجد نتيجة، فلا يُقال شيء عن الحدود.
- **ما كان خطأ من قبل لا يُحسب**، ولذلك يستطيع مشروع فيه مشكلات قديمة أن يبدأ اليوم بحدود صارمة. وتُعد المشكلة جديدة إذا كانت جديدة، أو فُتحت من جديد، أو أشد خطورة من قبل.
- **لا يستطيع التغيير أن يحرك حدوده.** تؤخذ من الأساس مثل كل القواعد. والتغيير الذي يعدّلها يُذكر ذلك في نتيجته.
- **يُحسب عدد الملاحظات**، لا عدد المواضع ولا الأسباب.

لإنهائها ضع `enabled = false` أو أزل الجدول في الفرع الذي تُعد التغييرات له. ولتسجيل واحد يوجد `git commit --no-verify`. أما ما تفعله الخدمة بمهمة توقفت فهو إعداد في تلك الخدمة.

## 9. قبل إصدار

يستخدم `kazproof baseline compare CONFIG` الحدود نفسها لإصدار. يقارن آخر تقييم بالحالة التي [اعتمدها](BACKLOG.md#7-something-changes-and-an-approval-is-taken-back) أحد، ويقول ما الجديد منذ ذلك الحين. لا يُكتب شيء، ولا يعتمد شيئًا.

| الخيار | معناه |
| --- | --- |
| `ID` | قيّم هذه الحالة المجمّدة، لا آخر تقييم |
| `--with BASELINE` | قارن بهذه الحالة. والافتراضي هو الاعتماد الساري الآن |
| `--gate-only` | كما في فحص التغيير |

الاعتماد الذي انتهى أو سُحب ليس مقياسًا، ولذلك يرفضه الأمر. وإذا تعذّرت قراءة مصدر أو لم يُقرأ كاملًا، فرمز الخروج 3. ولا يسري حد الجداول إلا حيث يُفحص تغيير.

## 10. ما يعرفه الفحص

إذا لم تكن هناك بيانات محفوظة، يبني الفحص كل شيء من الأساس: يقرأ المصادر، ويستخرج العبارات، ويسجّلها، ويقيّمها. وقرارات الناس ليست في المستودع، ولذلك لا يعرفها. ويبدأ `--state-dir FOLDER` من بيانات محفوظة تضعها في مكان آخر، بما فيها من قرارات. ولا تُستخدم إلا للقراءة.

لا يُستخدم مجلد داخل نسخة المستودع أبدًا على أنه بيانات محفوظة من تلقاء نفسه. ويُرفض المجلد الذي يمكن أن يكون التغيير قد ملأه، للبيانات المحفوظة وللنتائج.

| المصدر | ما الذي يُقارن |
| --- | --- |
| `files` و`html` | المجلد في الأساس وفي التغيير |
| `git` مع `HEAD` | كذلك |
| `git` مع نسخة محددة | تلك النسخة، على الجانبين |
| `live` | آخر نسخة مقروءة في البيانات المحفوظة المذكورة. ولا يُطلب شيء عبر الشبكة. وبدونها يكون الفحص غير مكتمل |
| الملفات التي لا يحفظها Git، مثل موقع مبني | آخر نسخة مقروءة في البيانات المحفوظة المذكورة. وبدونها يكون الفحص غير مكتمل |

## ما لا يستطيعه

- الملفات الكبيرة التي يحفظها Git في مكان آخر لا تُرى إلا إشارات إليها، ولا تُطبَّق مرشحات المستودع.
- يُحسب الدمج دون برامج الدمج الخاصة بالمستودع. ويحتاج إلى Git 2.38 أو أحدث.
- محتوى المستودعات الفرعية يخص مستودعات أخرى ولا يُقرأ.
- يُقارن ما تغيّر بين حالتين، لا من غيّره. وإذا تحرك الفرع الأساس أثناء الفحص، تقول النتيجة ذلك وتكون غير مكتملة.
- جُرّب سير العمل بأوامره في الطرفية، لا على GitHub نفسه.
