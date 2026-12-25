# فحص مستندات موجودة في نظام آخر

[This guide in English](CONNECTORS.md)

مركز المساعدة أو الويكي أو القرص السحابي ليس مجلدًا. تتغير صفحاته في أي وقت، وتُنقل، وتتغير حقوق قراءتها، وتختفي، ولا يخبر أحد من يفحصها. والمصدر الذي نوعه `feed` يحصل على هذه المستندات من خلال **موصل**: برنامج صغير من عندك يسلّمها صفحة بعد صفحة. تعرض هذه الصفحة موصلًا، وكيف تجرّبه، وماذا يحدث عندما يتغير مستند أو لا تعود قراءته جائزة.

لا يأتي KazProof بموصل لأي منتج حقيقي، ولا يتصل بأي منتج. أنت من يقرر أي برنامج يعمل وما الذي يجوز له أن يقرأه. والمثال ويكي من نسج الخيال في ملف. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا.

```sh
cp -r examples/connected sample
cd sample
```

يمثّل المجلد `wiki` النظام الآخر. انقله إلى مكان آخر، مثل `/home/kim/wiki`. فالموصل يعمل بأذونات حسابك، ولذلك لا يجوز أن يكون في مشروع يستطيع آخرون تغييره.

## 1. تحديد المصدر

```toml
[[sources]]
id = "wiki"
kind = "feed"
scopes = ["help"]
role = "publication"
```

**النطاق** (`scope`) جزء من النظام الآخر يُقرأ كاملًا، مثل مساحة أو مجلد أو فئة. وما اسمه أمر بينك وبين الموصل.

```console
$ kazproof init project.toml
Created workspace for connected-help. No source was read. Continue with kazproof snapshot.
```

يستطيع ملف المشروع أن يسمّي مصدرًا، ولا يستطيع أبدًا أن يشغّل برنامجًا. يحتاج ذلك إلى ملف أذونات خارج المشروع.

## 2. السماح بالموصل وتجربته

```toml
# ../allowed.toml
schema = 1
project = "connected-help"

[[connection]]
name = "wiki-reader"
source = "wiki"
scopes = ["help"]
until = "2027-12-31"
command = ["/usr/bin/python3", "/home/kim/wiki/connector.py", "/home/kim/wiki/pages.json"]
```

جرّب كل موصل جديد قبل أن تثق به. يسأله هذا الفحص ما تسأله القراءة أيضًا، ولا يحفظ شيئًا.

```console
$ kazproof connector check project.toml wiki --permissions ../allowed.toml
help
  ok          the list of all documents ends, and every page answers its request
  ok          lists and single documents tell what is true now, and not when something changed last
  ok          no page holds more documents than were asked for
  ok          the position of lists and single documents never falls, and neither does the one of changes on their way to the last page
  ok          one version of a document always has the same content
  ok          every path belongs to one document
  ok          a second list with smaller pages names the same documents
  ok          single documents can be asked for, and their content is the same as in the list
  ok          a document that does not exist is left out, or called deleted or hidden
  ok          the changes since the list end, and asking again gives the same ones
  ok          a cursor that is not known is called expired
No rule was broken, 10 requests. Nothing was recorded.
```

القاعدة التي لم تتحقق تعطي رمز الخروج 1. لا تستخدم موصلًا كهذا: فقد يفوته تغيير، أو يقول عن مستند موجود إنه حُذف، أو لا ينتهي أبدًا.

## 3. الحصول على المستندات

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
wiki  changed  3 files  complete  content:9ed87684b6be9c58
product  changed  1 file  complete  content:aa2d6aca8ff88465

$ kazproof claims project.toml claims.toml
2 claims, 2 occurrences, 2 selectors, 8 revisions written

$ kazproof audit project.toml --permissions ../allowed.toml
Evaluated at 2027-07-02T00:00:00Z
supported                        2
open findings                    0
not linked                       0
statements waiting for a person  0
```

من الآن لا يُسأل إلا عن التغييرات. يعدّل أحد صفحة في الويكي.

```diff
--- /home/kim/wiki/pages.json
- "position": 3,
- "log": [
+ "position": 4,
+ "log": [
+  {"position": 4, "id": "page-101", "version": 2, "state": "present", "path": "keep.md", "text": "# Keep records\n\nRecords are kept for 14 days.\n"},
```

```console
$ kazproof watch project.toml --permissions ../allowed.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  wiki  1 passage modified

Direct effects: 1 of 1 rechecked answer
lost its place  Medium  Records are kept for 30 days.
    wiki/keep.md:3  en
  behavior: was supported. the statement is no longer in keep.md
  because of wiki/keep.md

Not covered: 1
  wiki/keep.md:3  text without a recorded statement  Keep records
Standing: 2 supported, 1 statement waiting for a person, 0 open findings
```

يُعثر على موضع العبارة من جديد بكلماتها أو من ملف العبارات، كما في كل مصدر آخر. وتحتفظ العبارات عن الصفحات التي لم تتغير بإجاباتها.

## 4. عندما لا تعود قراءة مستند جائزة

تتغير حقوق صفحة في النظام الآخر، ويقول الموصل ذلك.

```diff
--- /home/kim/wiki/pages.json
- "position": 4,
- "log": [
+ "position": 5,
+ "log": [
+  {"position": 5, "id": "page-101", "version": 2, "state": "hidden"},
```

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
wiki  changed  2 files  partial  content:dddcfb467e65a9a3
  not inspected: wiki (withheld) some documents may not be read, and nothing that rests on them is shown
product  unchanged  1 file  complete  content:aa2d6aca8ff88465

$ kazproof statements project.toml
1 statement

wiki/share.md
  3  checkable  A list can be shared with 5 people.
      claim:sharing  1 piece of evidence

$ kazproof connector status project.toml
wiki  2 documents  some may not be read
  help  current  known until 2027-07-01T09:00:00Z  listed 2027-07-01T09:00:00Z
```

لا يُقال إن الصفحة حُذفت، لأن أحدًا لا يستطيع أن يعرف. ويُحجب فورًا كل ما يستند إليها: نصها، والعبارات والإجابات والملاحظات، والنسخ المقروءة الأقدم، وحتى الأعداد التي تدل على مقداره. ولا تقول النتائج إلا أن شيئًا غير معروض. ويقيّم `audit` التالي ما بقي.

ولا يضيع شيء. إذا عادت قراءة الصفحة جائزة، يعود كل شيء مع سجله.

```diff
--- /home/kim/wiki/pages.json
- "position": 5,
- "log": [
+ "position": 6,
+ "log": [
+  {"position": 6, "id": "page-101", "version": 3, "state": "present", "path": "keep.md", "text": "# Keep records\n\nRecords are kept for 30 days.\n"},
```

```console
$ kazproof watch project.toml --permissions ../allowed.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  wiki  1 passage modified

Direct effects: 1 of 1 rechecked answer
now supported  Medium  Records are kept for 30 days.
    wiki/keep.md:3  en
  behavior: gone → supported.
  because its place was missing before this source changed
Standing: 2 supported, 0 statements waiting for a person, 0 open findings
```

السجلات المحجوبة ما زالت محفوظة على جهازك. يُبعدها الحجب عن الإجابات والتقارير، ولا يُبعدها عمن يستطيع فتح ملفات البيانات المحفوظة. والتقارير التي أنشأتها من قبل تبقى في مكانها. وما دام شيء محجوبًا، لا يمكن اعتماد حالة، ويُرفض التصدير لآخرين، لأن أحدًا لا يستطيع أن يفحص كل ما فيه.

ويمكن أيضًا أن يبقى المستند مقروءًا لبعض الناس فقط. يذكرهم الموصل في `readers`، وتترك [النتائج المعدة لآخرين](TEAM.ar.md) المستند لكل من عداهم.

## القواعد التي تتبعها كل قراءة

- **لا تحل نسخة أقدم محل أحدث أبدًا**، مهما كان ترتيب وصول الصفحات. والصفحة التي تأتي مرتين لا تغيّر شيئًا.
- **لا يُعد المستند محذوفًا إلا إذا قال النظام ذلك.** والمستند الذي لا يرد في قائمة كاملة يُسأل عنه وحده. وإذا لم يقل الموصل عنه شيئًا، يُعد محجوبًا.
- **القائمة التي لم تكتمل لا تقول شيئًا عما لا يرد فيها.** يُحفظ ما قُرئ، وتتابع القراءة التالية من حيث توقفت هذه.
- **المستند الذي يُنقل يبقى هو نفسه.** يبقى رمزه كما هو، ولذلك لا يعني مسار جديد أو نطاق آخر أنه حُذف.
- **تُذكر المتاعب ولا تُخفى أبدًا.** بلا إجابة تبقى آخر المستندات، وتكون النتيجة غير مكتملة، ويذكر `connector status` السبب. وصفحة في المجلد لا يمكن قراءتها مشكلة أيضًا، لأنها قد تحمل خبر سحب مستند.

## كتابة موصل

يشغّل KazProof البرنامج مرة واحدة لكل طلب، في مجلد فارغ. ويكتب كائن JSON واحدًا إلى دخله، ويقرأ كائنًا واحدًا من خرجه. ورمز خروج غير 0 يعني أن الطلب لم ينجح، ويُعرض عليك ما يكتبه البرنامج إلى خرج الأخطاء. ولا يُحفظ أبدًا.

```json
{"format": "kazproof.connector-request", "schema": 1, "scope": "help", "ask": "full", "limit": 500}
```

| `ask` | يجيب البرنامج بما يلي |
| --- | --- |
| `full` | كل مستند في النطاق تجوز قراءته. وتقول الصفحة الأخيرة في `resume` من أين تبدأ التغييرات منذ بداية هذه القائمة |
| `changes` | ما حدث منذ `cursor`، ومنه الحذف وفقدان حقوق القراءة. وفي الصفحة الأخيرة `resume` جديد |
| `content` | المستندات التي لها هذه `ids` كما هي الآن |

```json
{"format": "kazproof.connector-page", "schema": 1, "scope": "help", "ask": "full", "position": 3, "stable": true, "resume": "since-3",
 "items": [{"id": "page-101", "version": 1, "path": "keep.md", "text": "Records are kept for 30 days.\n"}]}
```

أربعة أمور تحدد هل يمكن الوثوق به:

1. **القيمة `position` عدد يزيد مع كل ما يحدث في النظام**، مثل رقم آخر تغيير فيه أو وقت بأجزاء الألف من الثانية. وهي واحدة لكل النطاقات. وتتحدث القوائم والمستندات المفردة عن الآن. والتغييرات وحدها تذكر القيمة التي حدث عندها كل منها.
2. **تزيد `version` مع كل تغيير في النص**، وللنسخة الواحدة النص نفسه دائمًا.
3. **المؤشر الذي ضاع هو `expired`.** ولو جاءت بدلًا منه صفحة فارغة لأخفت كل تغيير منذ ذلك الحين.
4. **حقوق القراءة جزء من الإجابة.** الصفحة التي لم تعد قراءتها جائزة هي `hidden`، والنطاق كذلك هو `denied`. وإذا لم يستطع نظامك التمييز بين صفحة محذوفة وصفحة مخفية، فقل `hidden`.

وهناك وعدان اختياريان لا يستطيع `connector check` تجربتهما. يقول `stable` إن القائمة تذكر كل مستند لم يتغير أثناء قراءتها. والقائمة التي تتابع بعد آخر رمز تفعل ذلك، أما التي تعدّ المواضع فلا. ويقول `names_hidden` إن القوائم تذكر أيضًا ما لا تجوز قراءته، فيكون كل ما عداه محذوفًا.

البرنامج الذي لا يعرف التغييرات يترك `resume`. وعندئذ تقرأ كل قراءة القائمة كاملة. ويصف [دليل الصيغ](FORMATS.md#connected-systems) كل حقل، وحدود الإذن، والأسرار التي يحتاج إليها البرنامج، والمجلدات التي فيها صفحات مصدَّرة ولا تحتاج إلى أي برنامج.
