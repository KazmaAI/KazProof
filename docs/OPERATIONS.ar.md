# متابعة الفحص يومًا بعد يوم

[This guide in English](OPERATIONS.md)

يحتاج الفحص الذي يتكرر كل يوم إلى قليل من العناية: يبدؤه أحد، ويحتفظ بنسخة مما يعرفه، ويلاحظ انتهاء استثناء، ويغلق مصدرًا أمام من يغادر. تعرض هذه الصفحة شهرًا من ذلك. وفي آخرها تقول كم يمكن أن يبلغ حجم المجموعة، وما الذي لم يُحل بعد.

المثال هو شركة الطرود المتخيَّلة في دليل [العمل في فريق](TEAM.ar.md). وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py` وقد جُعل فيه التقويم على الأيام المذكورة، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا. [ثبّت KazProof](FIRST-STEPS.ar.md#1-التثبيت) أولًا، حتى يوجد الأمر `kazproof`. ولحفظ مشروع واستعادته دون أوامر استخدم [النافذة](WINDOW.ar.md#العناية-بالمشروع).

```sh
cp -r examples/team sample
cd sample
```

<!-- 2027-07-01 -->

في 1 يوليو يُنشأ المشروع ويُقيَّم أول مرة.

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

تَعِد إحدى الصفحات بمدة 90 يومًا، ويحفظ المنتج موقع الطرد 60. ستُعاد كتابة الصفحة في يوليو على أي حال، ولذلك تقبل Rita الخطأ حتى 1 أغسطس. ويذكر `next` السبب المشترك الذي يحتاج إليه الأمر.

```console
$ kazproof review triage project.toml cause:6e7c2247a93a6462fe6f48ab --status accepted --until 2027-08-01T00:00:00Z --reason "The page is rewritten in July" --actor rita
accepted  Medium  docs  The position of a parcel is kept for 90 days.
```

## 1. تكراره كل يوم

لا يبدأ KazProof شيئًا من تلقاء نفسه. اجعل مجدول المهام في نظامك يشغّل هذا الأمر، مثلًا كل صباح:

```console
$ kazproof watch project.toml --as-of now
No change since the evaluation at 2027-07-01T00:00:00Z.
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 0 open findings, 2 points to review in documents
```

**الخيار `--as-of now` مهم هنا.** الوقت في `project.toml` ثابت، حتى يحصل الجميع على النتيجة نفسها من الملفات نفسها. وبدون `--as-of now` لا يمر الوقت: لا ينتهي أي استثناء، ولا تبدأ أي سياسة.

ويستطيع مجدول المهام أن يتصرف حسب رمز الخروج.

| الرمز | معناه | ما العمل |
| --- | --- | --- |
| 0 | لا شيء جديد يحتاج إلى انتباه | لا شيء |
| 1 | شيء صار خطأ، أو لم يعد مثبتًا، أو جديد، أو انتهى استثناء | انظر في `kazproof inbox project.toml` |
| 2 | رُفض الأمر، مثلًا لأن ملفًا من ملفات المشروع غير صحيح، أو ما زال أمر آخر يكتب، أو امتلأ القرص، أو البيانات المحفوظة تالفة أو للقراءة فقط | اقرأ الرسالة |
| 3 | تعذّرت قراءة شيء، أو شيء غير مثبت. وهذا مقدّم على 1 | تذكر الأسطر التي تبدأ بكلمة `Incomplete` ما تعذّرت قراءته، أول عشرة منها، ويعرضها `--json` كلها. ولا يُقال أبدًا عن شيء منها إنه صحيح |
| 4 | عطل في KazProof | احتفظ بالرسالة وأبلغ عنها |
| 130 | أُنهي التشغيل | شغّله من جديد. ويتابع من حيث كان |

إذا توقف الجهاز في المنتصف، يجد التشغيل التالي آخر خطوة اكتملت. ولا يكتب في وقت واحد إلا أمر واحد. ينتظر الأمر الثاني خمس ثوانٍ على الأكثر عند كل خطوة، ويُرفض إذا وصل إلى عمل يقوم به الأول. لذلك شغّل الأوامر واحدًا بعد الآخر. أما الأوامر التي لا تفعل إلا القراءة، مثل `report` أو `workspace check`، فيمكن أن تعمل بجانبها. ترى هذه الأوامر حالة واحدة من البداية إلى النهاية، والأمر الذي يريد الكتابة في هذه الأثناء ينتظرها، خمس دقائق على الأكثر.

يقول `kazproof status project.toml` في أي وقت أين وصل المشروع: متى انتهى آخر فحص، وما الذي ينتظر إنسانًا، وما الذي تغيّر منذ الفحص الذي قبله، وما لم يُقرأ، وما العمل التالي. ومع `--now` ينظر أيضًا في الملفات كما هي الآن ويذكر التي تختلف. ولا يحفظ شيئًا. وإذا كان مصدر خارج المشروع، فاذكر الملف الذي يأذن به مع `--permissions`.

يعرض `kazproof documents project.toml` الملفات وما آل إليه كل منها. ولا يعرض `--state refused` إلا التي تعذّرت قراءتها مع السبب، ولا يعرض `--state open` إلا التي فيها ما ينتظر إنسانًا. ويبحث `--find` عن كلمات في المسار. ويعرض الأمر 50 ملفًا. ويغيّر `--limit` هذا العدد حتى 500، ويترك `--skip` الملفات التي قبلها.

في الطرفية يقول الأمر الذي يستغرق أكثر من عشر ثوانٍ من حين إلى آخر كم مضى على عمله، وما آخر ما حفظه، وماذا يفعل الآن وكم أُنجز منه. ولا تصل هذه الأسطر أبدًا إلى مجدول المهام ولا إلى البرامج الأخرى.

## 2. حفظه واستعادته

في المجلد `.kazproof` كل مستند مقروء وكل قرار والسجل كله. ولا يستطيع أحد أن يصنع ذلك من جديد من المستندات وحدها، لأن فيه قرارات أشخاص. احفظه بعد كل يوم قرر فيه أحد شيئًا.

```console
$ kazproof workspace backup project.toml ../saved
Saved 12 events and 9 content files.
```

النسخة الاحتياطية كاملة ومفحوصة، أو لا تُكتب أصلًا. وتحتاج في كل مرة إلى مجلد جديد. وفيها كل ما في البيانات المحفوظة، فاحمِها بالطريقة نفسها. وإذا تعذّرت قراءة ملف الأذونات، تُكتب النسخة مع ذلك، لكن لا يستطيع أحد أن يتحقق هل تقع بين مستندات خارج المشروع. وتقول الطرفية والنافذة ذلك، والسبب في `unlooked` مع `--json`.

والآن يتعطل القرص. ولأجل ذلك ينقل المثال البيانات المحفوظة من مكانها.

```console
$ mv .kazproof lost

$ kazproof workspace restore project.toml ../saved
Restored and verified 12 events.

$ kazproof workspace check project.toml --saved ../saved
Problems    0
Events      12
binding     1
claim       6
comparison  2
coverage    4
decision    1
evidence    1
finding     1
occurrence  6
selector    1
snapshot    4
source      4

$ kazproof watch project.toml --as-of now
No change since the evaluation at 2027-07-01T09:00:00Z.
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 0 open findings, 2 points to review in documents
```

لا يحتاج شيء إلى قراءة جديدة أو قرار جديد. وينجح الأمر نفسه على جهاز آخر: انسخ إليه مجلد المشروع والمجلد المحفوظ، ثم شغّل `workspace restore`.

إذا تلف جزء واحد فقط، يذكره `workspace check`، وكثيرًا ما توجد طريقة أصغر من الرجوع إلى آخر نسخة:

| ما يقوله الفحص | ما يساعد |
| --- | --- |
| `content 0d6e… was altered on disk` أو `missing content 0d6e…` | ملف محفوظ تغيّر أو غير موجود. يعيد `kazproof workspace repair project.toml ../saved` الملفات من نسخة احتياطية. واسم الملف هو بصمة ما فيه، فلا يمكن أن يدخل شيء خطأ بهذه الطريقة. وتبقى القرارات التي اتُّخذت بعد النسخة |
| `the lookup index differs from history` | يختلف فهرس البحث عن السجل. `kazproof workspace rebuild project.toml` |
| `claim:…@1` تالفة، أو حدث لا يتطابق، أو `the workspace database is damaged` | السجل نفسه تالف. يضع `kazproof workspace restore project.toml ../saved --aside` آخر نسخة مكانه ويُبقي الحالة التالفة بجانبها. وينظر الفحص مع ذلك في كل ما يمكن قراءته، ولذلك قد يذكر أكثر من موضع |
| مع `--saved`: تنتهي النسخة بعد السجل، أو حدث يختلف عن مثله | أعاد أحد حالة أقدم، أو كتب السجل من جديد. والنسخة هي الأفضل |

بعد إصدار جديد من KazProof قد يطلب أحد الأوامر `kazproof workspace upgrade project.toml`. يحتفظ هذا الأمر بقاعدة البيانات القديمة في `.kazproof/backups`، فيمكن استخدام الإصدار الأقدم معها.

تساعد الأوامر التالية قبل يوم كهذا وبعده:

| الأمر | ما يقوله أو يفعله |
| --- | --- |
| `kazproof workspace status project.toml` | هل يمكن استخدام البيانات المحفوظة، وصيغتها وحجمها، وآخر تغيير، وما الذي يمكن إزالته. ويجيب أيضًا عن بيانات تالفة أو أقدم |
| `kazproof workspace saved project.toml ../saved` | ما الذي في نسخة احتياطية، وهل هي كاملة، وكم جاء هنا بعدها |
| `kazproof workspace swap project.toml .kazproof-before-restore-1` | يعيد حالة أُخرجت من مكانها لتحل أخرى محلها. وتُحفظ الحالية بالطريقة نفسها |
| `kazproof workspace tidy project.toml NAME` | يزيل ما يذكره `status`: الحالات السابقة، وقواعد البيانات القديمة من قبل تحويل الصيغة، والنسخ المعدة لآخرين، والمجلدات التي تركها جهاز توقف في المنتصف. ولا يوجد هناك اسم لغير ذلك. وما أُزيل لا يمكن إعادته. وما دامت الحالة الحاضرة غير موجودة أو تالفة، تبقى الحالات السابقة وقواعد البيانات القديمة |
| `kazproof init project.toml --aside` | يبدأ ببيانات فارغة إذا لم توجد نسخة احتياطية. وتبقى التالفة محفوظة |
| `kazproof history project.toml` | كل تغيير محفوظ مع اسم الشخص والوقت والسبب، والأحدث أولًا. ومع رقم يعرض ما كتبه تغيير واحد. ويفعل `kazproof runs project.toml ID` ذلك لتشغيل واحد |

ما تركه برنامج غير مكتمل لأن أحدًا أنهاه بالقوة يزيله KazProof بنفسه: النافذة عند تشغيلها التالي، والطرفية حالما تعمل في المكان نفسه من جديد. ولا يأخذ إلا الملفات والمجلدات التي لها الأسماء التي يعطيها هو، مثل `.kazproof-tmp-…` و`.kazproof-backup-…` و`kazproof-window-…`. وتبقى ما دام البرنامج الذي أنشأها يعمل. وإذا لم يستطع هذا الجهاز أن يعرف هل يعمل، مثلًا لأن العمل لجهاز آخر على قرص مشترك، تبقى يومًا. ويعرف ذلك من ملف صغير `kazproof-alive-…` بين الملفات المؤقتة في حسابك، يذكر المجلدات التي يجري فيها نسخ احتياطي أو استعادة. ويزول هذا الملف مع البرنامج، أو بعد يوم من برنامج أُنهي بالقوة.

## 3. ما الذي ينتهي من تلقاء نفسه

<!-- 2027-08-02 -->

بعد شهر ما زالت الصفحة تقول 90 يومًا. ويقول التشغيل اليومي ذلك من جديد وينتهي بالرمز 1.

```console
$ kazproof watch project.toml --as-of now
Compared with the evaluation at 2027-07-01T09:00:00Z, now at 2027-08-02T09:00:00Z

Direct effects: 0 of 0 rechecked answers

Over: 1 exception or delay
  open again  Medium  for docs  The position of a parcel is kept for 90 days.
    It was accepted until 2027-08-01. The page is rewritten in July
Standing: 1 contradicted, 1 without evidence, 0 statements waiting for a person, 1 open finding (docs 1), 2 points to review in documents

$ kazproof inbox project.toml --owner writers
2 pieces of work for writers

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME
```

| ما الذي ينتهي | متى | ما الذي يحدث |
| --- | --- | --- |
| ملاحظة مقبولة مؤقتًا أو مؤجلة | عند `--until`، أو قبل ذلك إذا تغيّرت أدلتها | تُفتح من جديد. ويذكر التشغيل ذلك مرة واحدة |
| اعتماد | عند `--until` الخاص به، أو حالما يوجد أحدث منه | تقول التقارير و`baseline list` ولوحة المتابعة إنه انتهى |
| سياسة أو عبارة لها تاريخ | في تاريخها | تُقيَّم من جديد العبارات التي تعتمد عليها |
| اختبار مسجّل | بعد `max_age_days` في المشروع | لا يعود دليلًا على شيء، وتُفتح الإجابات التي تستند إليه |
| إذن لموقع أو موصل أو نموذج | عند `until` في ملف الأذونات | يُرفض الأمر، ولا يُفتح أي اتصال |
| نسخة أُنشئت من أجل `--as` | بعد 30 يومًا من آخر استخدام لها | تُزال مع إنشاء النسخة التالية |

لا تُلاحظ النهاية إلا بتشغيل. وإذا لم يشغّل أحد `watch`، فلا يُفتح شيء من جديد.

## 4. عندما لا يعود يجوز لأحد أن يقرأ مصدرًا

يجوز لمنى أن تقرأ المسودات، وإحداها تخالف السياسة.

```console
$ kazproof inbox project.toml --as mona
Only what may be read by mona
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-07-01, 32 days  (comparison 1)
  comparison  since 2027-07-01, 32 days  comparison:fc94230625ad9e543b28a44b
    A lost parcel is refunded within 5 days.
    drafts/terms-2028.md:3
    kazproof review accept project.toml comparison:fc94230625ad9e543b28a44b --reason REASON --actor NAME
```

تنتقل منى إلى فريق آخر، فيُحذف اسمها.

```diff
--- project.toml
-readers = ["legal", "mona"]
+readers = ["legal"]
```

```console
$ kazproof access project.toml mona
drafts   closed
help     open
policy   open
product  open
No source or document names mona as a reader, so mona sees what everybody may read
Copy for mona  made 2027-08-02T09:00:00Z

$ kazproof inbox project.toml --as mona
Only what may be read by mona
3 pieces of work for 2 owners

writers  2 waiting, the oldest since 2027-07-01, 32 days  (correct 1, comparison 1)
  correct  Medium  since 2027-08-02, 0 days  cause:6e7c2247a93a6462fe6f48ab
    The position of a parcel is kept for 90 days.
    help/tracking.md:3
    kazproof group confirm project.toml cause:6e7c2247a93a6462fe6f48ab --reason REASON --actor NAME
  comparison  since 2027-07-01, 32 days  comparison:160c9fe858198346bed14733
    Customers can return a parcel within 14 days.
    help/returns.md:3
    kazproof review accept project.toml comparison:160c9fe858198346bed14733 --reason REASON --actor NAME

legal  1 waiting, the oldest since 2027-08-02, 0 days  (comparison 1)
  comparison  since 2027-08-02, 0 days  comparison:961eed2b459f18719c45a243
    A lost parcel is refunded within 10 days.
    policy/terms-2027.md:5
    kazproof review dismiss project.toml comparison:961eed2b459f18719c45a243 --reason REASON --actor NAME
```

تُذكر الجملة عن الطرود المفقودة الآن لأن أي صفحة لم تعد تكررها بالنسبة إلى منى. وليس في النتيجة التالية المعدة لمنى شيء من المسودات، ولا حتى ما وُجد عندما كانت قراءتها ما زالت مسموحة، ولا تدل أرقامها على أن شيئًا غير معروض. ويبقى عليك أمران:

- **الملفات التي سُلّمت.** الصفحات والتقارير التي كُتبت من قبل تبقى كما هي. أزلها من أماكنها.
- **البيانات المحفوظة نفسها.** من يستطيع فتح `.kazproof` أو نسخة احتياطية يستطيع أن يقرأ كل شيء. أغلق هذه المجلدات بأذونات نظامك.

إذا قال نظام آخر إن مستندًا لم تعد قراءته جائزة، يخبر [موصله](CONNECTORS.ar.md) KazProof بذلك، ويُحجب كل ما يستند إلى المستند عن الجميع مع القراءة التالية.

## 5. كم يمكن أن يبلغ حجم المجموعة

قيست هذه الأحجام على جهاز واحد بنظام Windows 11 فيه 32 معالجًا وقرص سريع، بينما كانت برامج أخرى تعمل. والمستندات من نسج الخيال: تسعة من كل عشرة قواعد داخلية، وواحد من كل عشرة صفحة مساعدة منشورة، وبعضها بالعربية، وفي كل منها ست قواعد. والأرقام لأمر واحد وبالثواني.

| | 1,000 مستند | 10,000 مستند | 55,000 مستند |
| --- | ---: | ---: | ---: |
| `snapshot`، أول مرة | 13 | 73 | 554 |
| `extract`، أول مرة | 12 | 178 | 1,490 |
| `compare`، أول مرة | 14 | 248 | 1,456 |
| `audit`، أول مرة | 5 | 46 | 322 |
| `watch`، لم يتغير شيء | 2 | 13 | 101 |
| `watch`، تغيّرت جملة واحدة | 14 | 232 | 1,011 |
| `watch`، تغيّر مستند من كل ستة عشر | 15 | 271 | 1,222 |
| `next` | 2 | 7 | 51 |
| `dashboard` | 3 | 29 | 160 |
| أكبر ذاكرة احتاج إليها أمر، بالميغابايت | 144 | 752 | 2,987 |
| حجم `.kazproof` بعد أول فحص، بالميغابايت | 24 | 243 | 1,329 |
| حجم `.kazproof` في النهاية، بالميغابايت | 51 | 509 | 2,782 |

عند كل حجم أُنهي أمر بالقوة أيضًا ثم أُكمل. وكانت النتيجة في كل مرة هي نفسها نتيجة بيانات جديدة.

- **جزء كبير من المساحة في النهاية نسخة** للقارئ الذي ذُكر مع `--as`.
- **لا يكرر الفحص إلا ما مسّه تغيير.** تُقرأ الملفات كل مرة، لأن محتواها وحده يدل على أنها هي نفسها. وتُقارن صفحتان بلغتين من جديد إذا تغيّرت إحداهما، أو ملف تؤديان إليه، أو كلماتهما السابقة، أو قائمة الملفات، أو كلمات المشروع أو قواعده، أو إصدار KazProof. ويُقارن الموقع كله من جديد. وتُقارن العبارات من جديد إذا تغيّرت إحداها أو لم يُعثر عليها، أو تغيّرت قاعدة أو كلمة في المشروع، أو إذا بدأ سريان عبارة أو انتهى بين اليومين. ويقارن `kazproof watch project.toml --full` كل الصفحات ويقيّم كل شيء من جديد، مهما كان معروفًا.

- **الجملة التي تغيّرت تكرر المقارنة كلها بين المستندات.** فمعرفة أي الجمل يتبع بعضها بعضًا تتوقف على ندرة كلماتها في المجموعة كلها. وإذا طال ذلك، فقسّم المجموعة إلى مشاريع لا علاقة بين مستنداتها، أو اترك `compare` خارج التشغيل اليومي وشغّله ليلًا.
- **لا يُقال شيء عن أحجام أخرى.** قِس مجموعتك قبل أن تَعِد بشيء: ينشئ `python tools/scale.py --internal 900 --published 100 --folder ../large` في نسخة من المستودع مجموعة كهذه، ويشغّل عليها كل شيء، ويعرض هذا الجدول. ويحتفظ المستودع بكل الأرقام وبالطريقة في `handoff/PERFORMANCE_REPORT.md`.

## 6. ما الذي لم يُحل

- **جهاز واحد وكاتب واحد.** لا توجد خدمة ولا طابور مهام ولا قفل عبر الشبكة. لا تضع `.kazproof` على قرص تكتب فيه عدة أجهزة.
- **لا يُخبَر أحد من تلقاء نفسه.** لا يرسل KazProof أي رسالة. ويستطيع مجدول المهام أو الإنسان أن يستخدم رمز الخروج وقائمة المهام.
- **النسخة الاحتياطية كاملة دائمًا.** تكبر مع البيانات المحفوظة، ولا تُزال القديمة بدلًا منك.
- **لا يُنسى شيء أبدًا.** السجل لا يفعل إلا أن يكبر. ولا يوجد أمر يزيل النسخ المقروءة القديمة، والمستند الذي يجب محوه لأسباب قانونية يحتاج إلى بيانات جديدة بدونه.
- **السجل سلسلة وليس توقيعًا.** تُكتشف التغييرات والفجوات. ومن يستطيع الكتابة في البيانات المحفوظة يستطيع أن يبنيها كلها من جديد. ويكتشف `workspace check --saved` ذلك أيضًا، ما دام لم يستطع أحد أن يكتب في النسخة الاحتياطية كذلك.
