# كتابة تقرير

[This guide in English](REPORTS.md)

يحدد `audit` و`watch` ما هو صحيح. أما `report` فيعرض ذلك على شخص آخر: ما هو الخطأ وأين، وما لا يعرفه أحد، وما حدث منذ حالة سابقة. يقرأ البيانات المحفوظة ولا يغيّر فيها شيئًا. وفي [النافذة](WINDOW.ar.md#التقارير) تُنشئ صفحة **التقارير** الملفات نفسها.

المثال هو الإصدار الوارد في دليل [إصدار واحد في كل مكان](RELEASE.ar.md). المعروض أدناه هو ما يعرضه البرنامج فعلًا، ويشغّله الاختبار `tests/test_walkthrough.py`.

```sh
cp -r examples/one-release sample
cd sample
```

## 1. حالة تستحق تقريرًا

```console
$ kazproof init project.toml
Created workspace for one-release. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  2 files  complete  content:ed2575dfe2e92517
product-1  changed  2 files  complete  content:429512ddbb7ce980
policy  changed  1 file  complete  content:366957fd84939463
guide  changed  9 files  complete  content:cf8323032a9efd2a
guide-1  changed  1 file  complete  content:fe0e995ad5da31ba
site  changed  7 files  complete  content:b4a37b95ad1ddcaf

$ kazproof claims project.toml claims.toml
8 claims, 14 occurrences, 5 selectors, 45 revisions written

$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
supported                             20
pages shown as written                6
translations not compared completely  2
translations as the original          2
open findings                         0
not linked                            0
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof baseline freeze project.toml --reason "Before the change"
Froze baseline:5a1f386ccfcd045bea6e1dca
label       audit
manifest    e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding     28
claim       18
decision    30
evidence    15
occurrence  24
selector    15
snapshot    6
source      6
2 reasons prevent a clean label. Run kazproof baseline verify to see them.
```

بعد ذلك يحفظ المنتج السجلات 14 يومًا، في كل خطة.

```diff
--- product/settings.toml
-days = 30
+days = 14
```

```diff
--- product/plans.json
-    {"id": "regulated", "retention_days": 30}
+    {"id": "regulated", "retention_days": 14}
```

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
contradicted                          13
supported                             7
pages shown as written                6
translations not compared completely  2
translations as the original          2
open findings                         13  (docs 6, product 7)
not linked                            0
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

## 2. قراءة الملخص

```console
$ kazproof report project.toml
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.
```

لا يُكتب شيء إذا لم تذكر صيغة ولا مجلدًا. وتُقارن الحالة بأحدث حالة مجمّدة. ويحدد `--compared-with` حالة أخرى، أو `approved` أي [الاعتماد الساري الآن](REMEDIATION.ar.md#اعتماد-النتيجة)، أو `none` أي لا شيء. واعتماد حالة أقدم لا يغيّر ما يُقارن به التقرير.

يعرض التقرير نتيجة تقييم، فيجب أن يوجد تقييم ما زال ساريًا. إذا قُرئت مصادر أو سُجّلت عبارات بعده، يقول الأمر ذلك ويتوقف.

## 3. ملفات للناس

```console
$ kazproof report project.toml --format html --format markdown --in en --in ar
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.

Wrote 8 files to reports
  brief.ar.html
  brief.ar.md
  brief.en.html
  brief.en.md
  report.ar.html
  report.ar.md
  report.en.html
  report.en.md
```

لكل لغة ملفان يكمل أحدهما الآخر.

| الملف | ما فيه |
| --- | --- |
| `brief.en.html` | شاشة واحدة أو صفحة مطبوعة واحدة: هل الفحص مكتمل، وكم ملاحظة عند كل جهة وما خطورتها، وما الأشد إلحاحًا، وما الذي تغيّر، وما لا يعرفه أحد، وأي المصادر قُرئت وبأي نسخة، وكم قرارًا ينتظر إنسانًا |
| `report.en.html` | القرارات التي تنتظر إنسانًا، ومع كل منها الأمر اللازم وصفحة النافذة التي تفعل الشيء نفسه، والأسباب المشتركة بين الملاحظات مع تصحيحاتها. وكل الملاحظات مع المقاطع بنصها، وما وُجد بدلًا منها، والكلمات القديمة والجديدة في التصحيح، والأسطر عند الجانبين، والأدلة، والإجابات الأخرى عن الموضع نفسه، وما الذي يغلقها. ثم الأسئلة المفتوحة، والتغييرات، وكل العبارات حسب الإجابة، وكل الأدلة، والمصادر، والحدود |

كل رقم في الملفين رابط إلى الصفوف التي يعدّها. ونسخ الخطأ الواحد لها شرح واحد إذا كانت الجهة التي يجب أن تتصرف واحدة والدليل الذي يحسم واحدًا.

- **القرارات التالية** هي الخطوات التي لا يستطيعها إلا إنسان: من المسؤول عن سبب مشترك مختلف عليه، وهل الكلمات المقترحة صحيحة، وهل يمكن إغلاق تصحيح، وماذا تعني ملاحظة جديدة. والموضع الذي ما زال على أحد أن يغيّره عمل وليس قرارًا، ولذلك لا يطلب التصحيح التحقق منه إلا عندما لا يبقى أي موضع. والملاحظات التي تُقرأ معًا تُعد قرارًا واحدًا.
- **الأسباب المشتركة** تبيّن من كتب [التصحيح](REMEDIATION.ar.md) ومن وافق عليه ومن تحقق منه، وكم موضعًا بقي. والكلمات القديمة والجديدة مذكورة عند الملاحظة، حتى بعد التحقق من التصحيح. والسبب الذي قُسم أو دُمج أو تُرك لا يُعرض، ويبقى سجله محفوظًا.
- **العنوان** يذكر اسم المشروع. ولا يمكن أن يكون في الرمز التعريفي إلا حروف لاتينية وأرقام. ولذلك فإن المشروع الذي أخذ رمزه من مجلد اسمه بحروف أخرى يعرض اسم المجلد بدلًا منه.
- **المواضع** في الملفات التي بلا أسطر تُذكر بالكلمات، مثل «الشريحة 2، الفقرة 1» أو «الصفحة 3». وتضيف قوائم الأسئلة المفتوحة والعبارات والأدلة الموضع الدقيق كما حفظه KazProof، مثل المستطيل في الصفحة. أما الملفات المخصصة للبرامج الأخرى وأوراق المصنف فليس فيها إلا الموضع الدقيق.
- **اللغات.** يحدد `--in` لغة التقرير، `en` أو `ar`، ويمكن تكراره. وتحتفظ الاقتباسات بلغتها واتجاهها، وتُكتب الأوامر والمسارات دائمًا من اليسار إلى اليمين. تكتب القواعد الشروح بالإنجليزية. ويعرضها التقرير العربي على أنها اقتباسات، وكل ما عداها بالعربية.
- **HTML** ملف واحد بلا برامج نصية. لا يحمّل شيئًا من الإنترنت، فيمكن قراءته دون اتصال وإرساله كما هو. ولا تحتاج التصفية أيضًا إلى برنامج نصي، بل إلى متصفح يعرف `:has()` فقط (Chrome 105 وSafari 15.4 وFirefox 121). والمتصفح الأقدم يعرض كل شيء. وهناك تنسيقات للورق والشاشات الداكنة والهواتف.
- **Markdown** يستخدم الجداول والروابط الداخلية كما يعرضها GitHub وGitLab. وتُكتب النصوص المأخوذة من المصادر بحيث لا تنشئ رابطًا ولا إشارة إلى شخص ولا عنوانًا.
- **PDF** يُنشأ بالخيار `--format pdf`. التقرير المختصر صفحة واحدة، وأرقامه روابط إلى `report.en.pdf` إذا كان الملفان في مجلد واحد. وفي الملفات الخطوط التي تستخدمها. ولا يأتي KazProof بأي خط، بل يأخذ DejaVu أو Noto Sans أو Segoe UI أو Arial أو Liberation من هذا الجهاز. ويحدد `--font FILE` خط TrueType آخر، ويمكن تكراره للخط العريض أو للشيفرة أو لكتابة أخرى. والحرف الذي لا يوجد في أي خط يظهر رمزًا مثل `[U+65E5]`، وتقول الصفحة الأولى ذلك. وإذا لم توجد حروف التقرير نفسه، فلا يُكتب شيء.

أما `--language` فشيء آخر: يقصر التقرير على العبارات المكتوبة بلغة واحدة.

## 4. ملفات للبرامج الأخرى

```console
$ kazproof report project.toml --format json --format jsonl --format csv --format xlsx --format sarif
State of 2027-07-02T00:00:00Z
outstanding findings  13  (docs 6, product 7)
affected places       13
open questions        2  (insufficient 2)
since 2027-07-01      new 13
The audit is incomplete.

Wrote 11 files to reports
  causes.csv
  evidence.csv
  findings.csv
  open.csv
  report.en.xlsx
  report.json
  report.jsonl
  report.sarif
  sources.csv
  statements.csv
  totals.csv
```

| الملف | استخدامه |
| --- | --- |
| `report.json` | التقرير الكامل. وكل ما عداه يُصنع من الصفوف نفسها |
| `report.jsonl` | الصفوف نفسها، كل صف في سطر. ويقول السطر الأخير كم عددها |
| `findings.csv` | سطر لكل موضع في كل ملاحظة |
| `statements.csv` | كل عبارة وكل صفحة مقارَنة مع إجاباتها |
| `open.csv` | ما لا يعرفه أحد بعد |
| `causes.csv` | الأسباب المشتركة بين الملاحظات، مع تصحيحاتها |
| `evidence.csv` | كل دليل مع موضعه وقيمته وحدوده |
| `sources.csv`، `totals.csv` | ما قُرئ، وكل الأرقام |
| `report.en.xlsx` | الجداول نفسها أوراقًا في مصنف واحد، مع ملخص وتصفية وعناوين مترجمة. ليس فيه أي صيغة حسابية ولا رابط. ويكتب `--in ar` الملف `report.ar.xlsx` من اليمين إلى اليسار |
| `report.sarif` | الملاحظات للمحررات ومواقع استضافة الشيفرة، بصيغة SARIF 2.1.0 |
| `manifest.json` | ما تعرضه الملفات، مع بصمة كل منها. ويُكتب آخرًا |

لا تتسع صيغة SARIF إلا للملاحظات. وتعدّ `properties` فيها ما ليس في الملف: الأسئلة المفتوحة، والملاحظات المغلقة والمسحوبة، وكل ما تركه الاختيار. ويظهر الفحص غير المكتمل فيها تحذيرًا.

المجلد هو `reports` في المشروع، أو الذي يحدده `--output`، وهذا يكتب HTML إذا لم تُذكر صيغة. ولا يجوز أن يتداخل مع مصدر ولا مع البيانات المحفوظة. والتقرير المكرر يحل محل ملفاته هو. أما الملف الذي عدّله أحد أو أضافه فلا يُستبدل ولا يُحذف أبدًا. والحالة نفسها تعطي دائمًا الملفات نفسها بايتًا ببايت، حتى من [نسخة مستعادة](FORMATS.ar.md#البيانات-المحفوظة-الصيغة-7) من البيانات. وفي PDF وXLSX يصح هذا على جهاز واحد، لأن الخطوط ومكتبة الضغط تختلف من جهاز إلى آخر. والقيمة `view` في `manifest.json` هي بصمة المحتوى، وهي نفسها في كل مكان.

ويصف جزء [التقارير في دليل الصيغ](FORMATS.ar.md#التقارير) كل حقل.

## 5. جزء منه

```console
$ kazproof report project.toml --owner docs --language ar
State of 2027-07-02T00:00:00Z
outstanding findings  2  (docs 2)
affected places       2
open questions        0
since 2027-07-01      new 2
left out              11 findings, 16 places, 20 answers, 2 open
The audit is incomplete.
```

تقصر `--owner` و`--severity` و`--status` و`--since` التقرير على بعض الملاحظات. وتقصر `--source` و`--language` و`--question` التقرير كله، فلا يبقى في الملاحظة إلا المواضع الباقية. ويذكر التقرير المقصور دائمًا كم ترك.

## 6. حالة سابقة

يعرض `--baseline ID` الحالة المجمّدة كما حُفظت، مع أدلة ذلك الوقت، مهما تغيّر بعدها. ويعرض `kazproof baseline list` رموزها، وتعني `approved` الاعتماد الساري الآن. ويذكر تقرير الحالة المعتمدة أيضًا وصف الاعتماد، ومن اعتمدها، ومتى ينتهي الاعتماد، وهل سُحب أو جاء بعده اعتماد آخر.

## 7. تقرير لآخرين

يقتبس التقرير الكامل كل شيء: إعدادات المنتج، والأسباب التي كتبها الزملاء، والأسماء، والنسخ. يُعدّه `--for` لجمهور معيّن، ويحدد ملف الأذونات ما يجوز لهذا الجمهور أن يراه. احفظ هذا الملف خارج مجلد المشروع وخارج مستودع Git الخاص به، مثل ملف [المواقع المنشورة](LIVE.ar.md#2-السماح-به).

```toml
# ../sharing.toml
schema = 1
project = "one-release"

[[sharing]]
audience = "customers"
title = "Help of the record service"
sources = ["guide", "site"]
until = "2027-12-31"
show = ["conclusions", "owners"]
```

```console
$ kazproof report project.toml --for customers --permissions ../sharing.toml --format markdown --format csv --output ../shared
Prepared for customers, without explanations, evidence, remarks, people, scopes, revisions, ids, open, settled
State of 2027-07-02T00:00:00Z
outstanding findings  12  (docs 6, product 6)
affected places       12
since 2027-07-01      new 12
The audit is incomplete.

Wrote 9 files to shared
  brief.en.md
  causes.csv
  evidence.csv
  findings.csv
  open.csv
  report.en.md
  sources.csv
  statements.csv
  totals.csv
```

- **لا يظهر شيء لم يُذكر.** لا ترد إلا العبارات من المصادر المذكورة. ولا يُشار إلى المصادر الأخرى، لا بالاسم ولا بعدد الصفوف التي تُركت.
- **يقول التقرير أي نوع من الأشياء ترك**، مثل الشروح أو الأدلة، حتى لا يحسبه أحد الفحص كله.
- **تُحسب المجاميع من جديد** من الصفوف الباقية، ويحل `title` محل اسم المشروع.
- **المهم كلمات النص، لا موضعه وحده.** يُعرض الشرح إذا كان كل ما يمكن أن يقتبسه مذكورًا. وإذا كرر ما كتبه إنسان، فإنه يحتاج أيضًا إلى `remarks`.

| `show` | ما يسمح به |
| --- | --- |
| `conclusions` | الإجابات التي تستند إلى مصدر غير مذكور. يعرف القراء عندئذ أن عبارة ما خطأ، ولا يعرفون شيئًا عن السبب |
| `explanations`، `evidence` | الأسباب التي كتبتها القواعد، وكيف وُجدت الإجابة، وما الذي يغلق ملاحظة. والمقاطع مع القيم. وكلاهما من المصادر المذكورة فقط |
| `remarks`، `people` | ما كتبه الأشخاص، ومن قرر ماذا ومتى. وتحتاج كلمات التصحيح إلى `remarks` و`open` |
| `owners`، `scopes`، `revisions` | من يجب أن يتصرف، ولأي طبعة أو خطة أو وقت تسري العبارة، وأي نسخة قُرئت ومتى |
| `ids` | رموز السجلات. وبدونها تُرقّم، لأن الرمز قد يكون فيه اسم |
| `open`، `settled` | الأسئلة المفتوحة، والملاحظات المغلقة أو المسحوبة أو المقبولة |

لأعضاء فريقك الذين لا يجوز لهم أن يقرؤوا كل المصادر، استخدم [`--as`](TEAM.ar.md) بدلًا من ذلك. والمصدر الذي له `readers` في ملف المشروع يبقى مغلقًا أمام كل من عداهم، مهما قال الإذن. وينتهي الإذن في `until`. ويستطيع اختيار مثل `--severity` أن يقصر التقرير أكثر، ولا يعدّ عندئذ إلا الصفوف التي يجوز للجمهور أن يراها.

**اقرأ الملفات قبل أن تسلّمها.** العبارات نفسها تُقتبس دائمًا، مع مسارها وسطرها. وإذا كان في صفحة سر، فهو في تقريرها أيضًا.
