# توزيع عمل الفحص في فريق

[This guide in English](TEAM.md)

ينتهي الفحص بعمل لعدة أشخاص: يصحّح الكتّاب صفحة، ويقرر الفريق القانوني أي التاريخين يسري، ويصلح المطوّرون المنتج. ولا يجوز لكل شخص أن يقرأ كل مستند. تبيّن هذه الصفحة كيف تحدد مالك المصدر ومن يجوز له أن يقرأه، وكيف يجد كل شخص نصيبه، وكيف تُنشئ صفحة عن الفحص كله تُفتح في المتصفح.

المثال شركة طرود من نسج الخيال. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا. [ثبّت KazProof](FIRST-STEPS.ar.md#1-التثبيت) أولًا، حتى يوجد الأمر `kazproof`.

```sh
cp -r examples/team sample
cd sample
```

## 1. تحديد مالك المصدر ومن يجوز له أن يقرأه

```toml
[[sources]]
id = "drafts"
kind = "files"
root = "drafts"
role = "publication"
owner = "legal"
readers = ["legal", "mona"]
```

`owner` هو اسم الفريق أو الشخص الذي يعتني بالمصدر. و`readers` هم الأشخاص والمجموعات الذين يجوز لهم أن يقرؤوه. والمصدر الذي ليس له `readers` مفتوح لكل من يحصل على نتائج هذا الفحص. ومسودات المثال للفريق القانوني ولمنى فقط.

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

تقول المساعدة 14 يومًا حيث تقول الشروط 30، وتقول مسودة 5 أيام حيث تقول الشروط 10، ويحفظ المنتج موقع الطرد 60 يومًا بدلًا من 90.

## 2. العثور على نصيبك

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

ترد كل مهمة عند مالك المصدر الذي يستطيع أن يغيّره أو يقرر فيه. والخطأ الذي يجب تصحيحه في المنتج يرد عند مالك المنتج. وإذا كان لمواضع خطأ واحد أكثر من مالك، يرد عند كل منهم ويُعد مرة واحدة. وإذا لم يكن للمصدر مالك، تذكر القائمة الجهة التي تستطيع التصرف، مثل `docs` أو `product`.

تحت كل مهمة موضعها، ومنذ متى تنتظر، والأمر الذي ينقلها خطوة إلى الأمام. والكلمات المكتوبة بحروف كبيرة عليك أنت أن تملأها.

```console
$ kazproof inbox project.toml --owner legal
1 piece of work for legal

legal  1 waiting, the oldest since 2027-07-01, 0 days  (comparison 1)
  comparison  since 2027-07-01, 0 days  comparison:fc94230625ad9e543b28a44b
    A lost parcel is refunded within 5 days.
    drafts/terms-2028.md:3
    kazproof review accept project.toml comparison:fc94230625ad9e543b28a44b --reason REASON --actor NAME
```

ويأخذ `--owner` أيضًا جهة، أو اسم شخص عليه أن يقوم بالخطوة التالية في تصحيح.

## 3. إعطاء كل شخص ما يجوز له أن يقرأه فقط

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

مع `--as` تُحسم الإجابات من جديد دون كل ما لا يجوز لهؤلاء أن يقرؤوه. زال التعارض الذي في المسودة، وزال معه كل رقم يدل عليه. وبالنسبة إلى هؤلاء القراء لا تكرر أي صفحة الجملة عن الطرود المفقودة، ولذلك تُذكر على أنها جملة قد تنقص صفحة. والسؤال عن التعارض برمزه يعطي الإجابة نفسها التي يعطيها السؤال عن شيء لم يوجد قط. وتُحسب عدة أسماء معًا، مثل شخص ومجموعاته: `--as kim --as writers`.

تأخذ الأوامر التالية `--as`: `sources` و`statements` و`read` و`uses` و`next` و`inbox` و`explain` و`report` و`dashboard` و`review list` و`review search` و`review show` و`group list` و`group show` و`fix list` و`fix show` و`baseline list` و`agent serve`. وكلها لا تفعل إلا القراءة.

قد تختلف الإجابة لمن يجوز له أن يقرأ أقل. إذا كان المصدر الوحيد الذي يدل على خطأ مغلقًا، تكون الصفحة عندهم سؤالًا مفتوحًا، ولا تُعد خطأ. ويقول السطر الأول دائمًا لمن أُعدت النتيجة.

## 4. فتح لوحة المتابعة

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

أضف `--open` لتراها فورًا في متصفحك. توجد الملفات في `reports/dashboard`، ويمكنك أيضًا أن تفتح `dashboard.en.html` هناك بنقرة مزدوجة.

| الجزء | ما يعرضه |
| --- | --- |
| الملخص | الملاحظات القائمة، والعمل المنتظر، والعبارات التي لها إجابة، والمصادر التي قُرئت كاملة، والاعتماد مع الجديد بعده |
| الملاحظات القائمة | من يستطيع التصرف، وما درجة الخطورة. ويؤدي كل رقم إلى مواضعه وأدلته في التقرير المفصل بجانبه |
| بانتظار شخص | قائمة المهام مع تصفية حسب الجهة المسؤولة ونوع العمل والخطورة. فيها 300 مهمة على الأكثر، والأشد خطورة أولًا. والباقي في `kazproof inbox` |
| السجل | كم ملاحظة كانت قائمة في نهاية كل يوم، وكل حالة جُمّدت أو اعتُمدت |
| المصادر | من يملك كل مصدر، وكم مضى على آخر قراءة له، وهل كانت كاملة |

الصفحة ملف. ليس فيها برنامج، ولا تتصل بشيء، ولا تغيّر شيئًا. تعرض اللحظة التي أُنشئت فيها وتقول كيف تُنشأ من جديد، فشغّل الأمر بعد كل فحص. ولتصحيح شيء أو البت فيه أو اعتماده استخدم الأوامر الواردة فيها، أو افعل ذلك في [النافذة](WINDOW.ar.md).

الصفحة التي تُعدها لآخرين تحتاج إلى مجلد خاص بها، حتى لا تحل أبدًا محل صفحتك.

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

لا تعرض هذه الصفحة أوامر، لأن الأوامر تكتب في البيانات المحفوظة، وهي عند من يدير المشروع وحده.

يبيّن دليل [متابعة الفحص](OPERATIONS.ar.md) كيف تكرر هذا كله كل يوم، وكيف تحفظه، وماذا تفعل عندما يغادر أحد.

## 5. ما الذي يحميه هذا وما الذي لا يحميه

- **الأسماء تأتي منك.** لا يعرف KazProof حسابات ولا كلمات مرور. ومن يشغّل الأمر هو الذي يحدد لمن تُعد النتيجة.
- **سلّم النتائج، ولا تسلّم البيانات المحفوظة أبدًا.** في المجلد `.kazproof` كل مستند مقروء وكل السجل، وكذلك في نسخته الاحتياطية. ويعمل `--as` على نسخة داخل هذا المجلد. وهذه النسخة لك أنت أيضًا. تُنشأ من جديد إذا تغيّرت الأذونات أو المشروع أو النتائج، وتُزال بعد 30 يومًا دون استخدام.
- **الملف الذي سلّمته يبقى كما هو.** إذا فقد شخص حق قراءة مصدر، فأنشئ صفحته من جديد وأزل القديمة من مكانها.
- **يسري الحق على السجل كله.** من يجوز له أن يقرأ مستندًا اليوم يجوز له أن يقرأ ما حفظه KazProof من نسخه السابقة، ومن فقد الحق لا يرى أيًّا منها.
- **قد ينقص شيء دون ذكر اسمه.** تقول النتائج المعدة لآخرين إن شيئًا قد يكون غير معروض إذا أُغلق مستند في مصدر يعرفونه. أما المصدر المغلق كله فلا يُذكر أبدًا.

الخدمة التي يستخدمها كثيرون تحتاج إلى أكثر من هذا: يجب أن تعرف من هو الشخص، وأن تأخذ الأسماء للخيار `--as` من هناك فقط، وأن تجيب كل شخص من نسخته وحدها، وألا تحتفظ بإجابات مشتركة، وأن توقف العمل لمن فقد حقه، وأن تحذف الملفات التي أعدتها له. وخدمة كهذه ليست جزءًا من KazProof.
