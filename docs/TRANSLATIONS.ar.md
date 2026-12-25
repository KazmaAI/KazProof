# مقارنة الترجمات

[This guide in English](TRANSLATIONS.md)

قد تُقرأ الترجمة بسلاسة وتقول شيئًا آخر. قد تتحول عبارة «المسؤولون فقط» إلى «جميع المستخدمين»، وتتحول 30 يومًا إلى 14، ويضيع نفي، ويسقط تحذير، ويكون للزر اسم آخر في البرنامج. يجب أن يعرف KazProof أي الملفات نسخ بعضها من بعض. ومنذ ذلك الحين تُقارن كل نسخة بأصلها مقطعًا بعد مقطع. وتعمل المقارنة دون شبكة ولا خدمة ترجمة ولا نموذج. وهي لا تقيّم الأسلوب.

المثال صفحات مساعدة من نسج الخيال بالإنجليزية والعربية والفرنسية، مع نصوص برنامجها. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا.

```sh
cp -r examples/translated-help sample
cd sample
```

## 1. تحديد النسخ

لا يحتاج أحد إلى كتابة الجدول بيده. فأسماء الملفات تدل على معظمه، ويقول إنسان هل هذا صحيح:

- يعرض `kazproof new … --language en --language ar --dry-run` كم صفحة لها مقابل باللغة الأخرى، وبعض الأمثلة، وما بقي بلا مقابل. ويأخذ `--pairs yes` هذه الأزواج، ويقول `--pairs no` إنه لا توجد أزواج.
- يعرض `kazproof settings pairs CONFIG` الشيء نفسه لمشروع موجود. ويكتب `--take` الأزواج في ملف المشروع ويحتفظ بالنسخة السابقة، ويكتب `--none` فيه `translations = []`.
- تسأل النافذة عن ذلك في **الفحص الجديد** بعد اللغات، وفي **الإعدادات** نموذج لذلك تحت **المستندات بلغتين**.

تُعرف الأسماء التالية في كل أنواع الملفات، وداخل المجلدات الأخرى أيضًا:

| الأصل | النسخة |
| --- | --- |
| `en/page.md` | `ar/page.md` |
| `page.md` | `ar/page.md` |
| `page.en.md` | `page.ar.md` |
| `page.md` | `page.ar.md`، `page_ar.md`، `page (Arabic).md` |
| `English/page.md` | `Arabic/page.md`، `عربي/page.md`، `ar-SA/page.md` |
| `page.md` في مصدر | `page.md` في مصدر آخر لغته العربية |

الأسماء مجرد إشارة، ولذلك لا يُقارن شيء قبل أن يوافق شخص. وما دام لم يُجب أحد، يقول `audit` و`status` وصفحة **نظرة عامة** إن اللغات لا تُقارن. والحروف مثل `_ar` في آخر الاسم لا تُحسب إلا إذا وُجدت الصفحة الأخرى، وإلا لكانت `war_ar.md` صفحة عربية.

إذا لم تناسب الأسماء، أو كان للصفحات برنامج له نصوصه، فاكتب ذلك بنفسك:

```toml
[[translations]]
id = "help"
source = "help"
pages = [{ from = "{lang}/{page}.md", to = "{lang}/{page}.md" }]
labels = [{ source = "app", path = "{lang}.json" }]
fallback = { fr = "en" }

[[translations]]
id = "app"
source = "app"
languages = ["ar"]
catalogs = [{ from = "{lang}.json", to = "{lang}.json" }]
```

يجمع `pages` المستندات المتقابلة، ويجمع `catalogs` نصوص البرنامج. ويحدد أول سطر مناسب، ولا يُخمَّن شيء. واللغة الأولى في المشروع هي الأصل، إلا إذا حددت لغة أخرى بالإعداد `original`. ويقول `labels` أين يحفظ البرنامج الأسماء التي تذكرها الصفحات، ويقول `fallback` أي لغة يحصل عليها القراء حيث لا توجد نسخة عن قصد. وفي [دليل الصيغ](FORMATS.ar.md#الترجمات) كل الخيارات وصيغ ملفات النصوص.

## 2. المقارنة

```console
$ kazproof init project.toml
Created workspace for translated-help. No source was read. Continue with kazproof snapshot.

$ kazproof translations project.toml
1 version translated, 5 versions different, 1 version not proven
High  app/ar.json:11
    offline: the text “You cannot upload files without a connection.” differs: the denial is missing (en.json:8)
High  help/ar/members.md:3
    The passage “Only administrators can invite members.” differs: “administrators” became “المستخدمين”, the restriction is missing (en/members.md:3)
High  help/ar/members.md:10
    The passage “The files of a removed member are kept for 30 days.” says 30 days, the Arabic version says 14 days (en/members.md:10)
Medium  app/ar.json:5
    files: the Arabic text has no form for few (en.json:5)
Medium  app/ar.json:10
    deleted: the Arabic text leaves out “name” (en.json:7)
Medium  help/ar/backups.md
    The section “Fax” with 1 passage is missing in the Arabic version (en/backups.md:9)
Medium  help/ar/members.md:6
    The program calls “Invite” “دعوة”, which this passage does not name (en/members.md:6)
Low  help/fr/index.md
    There is no French version of en/index.md. Readers get it in English, as the project declares
Low  help/fr/members.md
    There is no French version of en/members.md. Readers get it in English, as the project declares
open  help/fr/backups.md
    There is no vocabulary for French, so only figures, code, links and the number of passages were compared
```

نفي ضاع في نص من نصوص البرنامج، ورقم واحد، وكلمة واحدة: كل منها يغيّر ما يفعله القراء. أما `٧ أيام` المكتوبة بأرقام عربية في الصفحة نفسها فصحيحة، وكذلك الجملة عن النسخ الاحتياطي التي تغيّر ترتيب كلماتها. ولا يُذكر أي منهما على أنه اختلاف.

الصفحة الفرنسية غير الموجودة تُذكر بخطورة منخفضة، لأن المشروع يحدد ما يحصل عليه القراء بدلًا منها. وبدون `fallback` تكون نقصًا بخطورة متوسطة. والصفحة الفرنسية الموجودة نفسها تبقى مفتوحة. فلدى KazProof مفردات للإنجليزية والعربية، ولذلك لا يقارن في أي لغة أخرى إلا الأرقام والشيفرة والروابط والأسماء الواردة في البرنامج وعدد المقاطع، ويقول إن هذا لا يدل على شيء في الباقي.

## 3. السماح بما يختلف عن قصد

اكتب لماذا تختلف نسخة، فيصبح الاختلاف قرارًا مقصودًا. تشمل القاعدة هذا العنوان في هذه الصفحة ولا تشمل غيره. وإذا لم تعد تشمل شيئًا، يُقال لك ذلك.

```diff
--- project.toml
-fallback = { fr = "en" }
+fallback = { fr = "en" }
+
+[[translations.exceptions]]
+id = "fax"
+reason = "The fax is only offered in Europe."
+pages = ["ar/backups.md"]
+headings = ["Fax"]
```

## 4. حفظ الحالة

ينظر `translations` فقط. أما `audit` فيسجّل إجابة لكل نسخة وملاحظة لكل اختلاف. والجهة المسؤولة عن هذه الملاحظات هي `translation`.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
translations different                4
translations not compared completely  1
translations as the original          2
open findings                         8  (translation 8)
not linked                            0
statements waiting for a person       0
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof review list project.toml
0 statements waiting for a person, 1 page not compared completely

Not compared completely. Use kazproof review decide
  occ:a49cce4d6370a6543f766090  help/fr/backups.md says the same in French as help/en/backups.md
    help/en/backups.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared.
```

يقرأ الصفحة شخص يعرف الفرنسية ويؤكدها. وتسري الإجابة حتى تتغير إحدى الصفحتين. ومع `review = true` يلزم ذلك لكل نسخة.

```console
$ kazproof review decide project.toml occ:a49cce4d6370a6543f766090 --verdict supported --reason "Read against the English page" --actor claire
supported  translation  occ:a49cce4d6370a6543f766090@1
```

## 5. تغيير الأصل

تتغير السياسة، وتتغير معها الصفحة الإنجليزية.

```diff
--- help/en/backups.md
-Backups run every night. They are encrypted.
+Backups run every hour. They are encrypted.
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  help  1 passage modified

Direct effects: 2 of 3 rechecked answers
now wrong  High  for translation  help/ar/backups.md says the same in Arabic as help/en/backups.md
    help/ar/backups.md  ar
  translation: supported → contradicted. help/en/backups.md: The passage “Backups run every hour. They are encrypted.” says every hour, the Arabic version says every day.
  because of help/en/backups.md
not proven  Medium  help/fr/backups.md says the same in French as help/en/backups.md
    help/fr/backups.md  fr
  translation: supported → insufficient. help/en/backups.md: There is no vocabulary for French, so only figures, code, links and the number of passages were compared. The original changed from “Backups run every night. They are encrypted.” to “Backups run every hour. They are encrypted.”, the French version did not change since.
  because of help/en/backups.md

Not covered: 1
  help/en/backups.md:3  text without a recorded statement  Backups
Standing: 5 translations different, 1 translation not compared completely, 1 translation as the original, 0 statements waiting for a person, 9 open findings (translation 9)
```

تقول النسخة العربية الآن شيئًا آخر، ولم يعد تأكيد النسخة الفرنسية ساريًا، لأنه كان عن نص آخر. وإعادة الصياغة التي لا تستطيع أي قاعدة مقارنتها تطرح السؤال نفسه: الأصل أحدث من نسخته.

ثم تُصحّح النسخة العربية من الصفحة الأولى.

```diff
--- help/ar/members.md
-يمكن لجميع المستخدمين دعوة الأعضاء.
+يمكن للمسؤولين فقط دعوة الأعضاء.
```

```diff
--- help/ar/members.md
-لمدة 14 يومًا
+لمدة 30 يومًا
```

```diff
--- help/ar/members.md
-**إرسال**
+**دعوة**
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  help  3 passages modified

Direct effects: 1 of 1 rechecked answer
now supported  High  help/ar/members.md says the same in Arabic as help/en/members.md
    help/ar/members.md  ar
  translation: contradicted → supported. help/en/members.md: 6 of 6 passages have the same figures, denials and conditions in the Arabic version.
  because of help/ar/members.md
Standing: 4 translations different, 1 translation not compared completely, 2 translations as the original, 0 statements waiting for a person, 9 open findings (translation 9, 3 to verify)
```

تنتظر الملاحظات الآن من يتحقق منها. ولا تغلق النسخة المصحّحة ملاحظة من تلقاء نفسها أبدًا.

## ما الذي يُقارن

| في النسخة | ما يُذكر |
| --- | --- |
| المقاطع والأقسام وصفوف الجداول وأعمدتها والخطوات والصور | غير موجودة، أو مضافة، أو بترتيب آخر، أو غير مترجمة، أو مترجمة جزئيًا فقط |
| الأرقام والوحدات والأسعار والتواريخ والإصدارات والنسب | قيمة أخرى. ويجوز أن تختلف الأرقام المكتوبة والفواصل بين اللغات، وكذلك المقادير المتساوية مثل 2 weeks و14 days |
| الأوقات | تكرار آخر، أو يوم أو شهر أو ساعة أخرى، و`before` (قبل) التي أصبحت `after` (بعد). و`2:30 pm` و`14:30` و`الساعة الثانية والنصف مساءً` شيء واحد |
| النفي والواجبات والأذونات والشروط والاستثناءات | غير موجودة أو مضافة |
| من يجوز له أن يفعل شيئًا | كلمة «فقط» سقطت، أو مجموعة أخرى من الناس |
| التنبيهات | غير موجودة، أو من نوع أضعف مما في الأصل |
| الشيفرة والأوامر والروابط | تغيّرت، أو تشير إلى صفحة باللغة الخطأ |
| الأسماء الواردة في البرنامج | اسم غير الموجود في نصوص البرنامج، والأسماء التي يذكرها `[[terms]]` تحت `avoid` |
| المطابقة النحوية في العربية | أعداد وصفات وأفعال لا تناسب الكلمة التي تتبعها |
| نصوص البرنامج | مفاتيح ومواضع للقيم وصيغ جمع غير موجودة، وكل ما سبق مما ينطبق على النصوص القصيرة |
| السجل | مقاطع تغيّر أصلها بعد ترجمتها |

يجوز أن تكون الأقسام والجمل بترتيب آخر، ويجوز أن تُدمج الجمل أو تُقسم. وليس أي من ذلك اختلافًا.

لا يُقال عن جملة إنها غير موجودة إلا إذا لم يوجد في مكانها ما يمكن أن يكون مقابلها. وإذا بقيت جمل على الجانبين، فهي سؤال واحد فيه النصان. وبالطريقة نفسها تكون `Only administrators` اختلافًا مؤكدًا بجانب `all users`، لكنها سؤال بجانب جملة فيها كلمات لا يعرفها KazProof. وتُصاغ أسئلة كهذه بالكلمات `may differ` (قد يختلف) أو `could not be compared` (تعذّرت مقارنته)، ولا يُلام أحد عليها.

## ما لا يمكنه رؤيته

- الكلمات الخطأ التي لا تشملها أي قاعدة، مثل مصطلح تقني غير صحيح. أضف المصطلحات المهمة إلى `[[terms]]`، واجعل إنسانًا يؤكد الصفحات المهمة جدًا.
- الأسلوب والنبرة وما زاد من النحو على القواعد المذكورة.
- المعنى في غير الإنجليزية والعربية. لا تقول أي قاعدة أبدًا إن هذه النسخ صحيحة، وقد تمر جملة قصيرة زائدة دون أن تُلاحظ. ويمكن تسجيل [مفردات](FORMATS.ar.md#الترجمات) للغات أخرى.
- هل تقول جملتان الشيء نفسه إذا لم يكن في مفرداته شيء يُذكر من كلماتهما. يقارن عندئذ أرقامهما ونفيهما وشروطهما، ويذكر هذه المقاطع.
- النص داخل الصور. والصفحة التي ليست إلا صورة لا تُقارن.
- هل تتوافق أوقات في منطقتين زمنيتين. تُذكر ولا تُحوَّل أبدًا.
- أي الجانبين صحيح، ما دام لا مستند يحسم ذلك. لا يحمّل الاختلاف أيًّا من الصفحتين الخطأ. وإذا كانت في المشروع [قاعدة](FORMATS.ar.md#المقارنات-بين-المستندات)، وقارن `kazproof compare` أحد المقطعين بمستند مرجعي، يذكر `translations` و`next` والنافذة الصفحة التي يجب تصحيحها وذلك المستند. وإذا كان الأصل هو الخطأ، فالملاحظة من مسؤولية `docs` لا `translation`.
