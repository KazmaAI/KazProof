# مقارنة موقع بصفحاته المكتوبة

[This guide in English](SITES.md)

قد تكون الصفحة كما يجب في المستودع، وخطأ عند قرائها. يُسقط مولّد الموقع قسمًا، أو تخفي ورقة أنماط تحذيرًا، أو تبقى تسمية قديمة، أو لا تُبنى صفحة أصلًا. يخبر `[[sites]]` البرنامج أي صفحة مقروءة من الموقع تعرض أي صفحة مكتوبة، ومنذ ذلك الحين تُفحص كل صفحة مكتوبة على الموقع أيضًا. ولا يُعرض هنا شيء في متصفح ولا يُطلب شيء من الشبكة: الموقع هو مجلد فيه الصفحات التي كتبها مولّد موقعك. أما [قراءة موقع منشور](LIVE.ar.md) فتسأل الخادم نفسه.

المثال صفحات مساعدة من نسج الخيال بالإنجليزية والعربية. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا.

```sh
cp -r examples/published-help sample
cd sample
```

## 1. وصف الموقع

```toml
[[sites]]
id = "help"
source = "pages"
rendered = "site"
base = "https://help.example/"
strings = ["i18n/{lang}.json"]
pages = [
  { from = "{lang}/index.md", to = "{lang}/index.html" },
  { from = "{lang}/{page}.md", to = "{lang}/{page}/index.html" },
]
own = ["404.html"]
```

في `source` الصفحات المكتوبة، وفي `rendered` الصفحات المبنية. وكلاهما مصدر عادي. ويربط `pages` المسارات بعضها ببعض، ويحدد أول سطر مناسب. يرمز `{lang}` إلى إحدى لغات المشروع، ويرمز `{page}` إلى مسار فيه أي عدد من المجلدات، ويرمز كل اسم آخر إلى جزء واحد من المسار. ولا يخمّن KazProof أي عنوان. والصفحة المكتوبة التي ليس لها عنوان تجعل النتيجة غير مكتملة.

يحدد `strings` الملفات التي فيها التسميات التي يضيفها الموقع، ويحدد `own` الصفحات التي لم يكتبها أحد على أنها صفحات. وفي [دليل الصيغ](FORMATS.ar.md#المواقع) كل الخيارات.

## 2. المقارنة

```console
$ kazproof init project.toml
Created workspace for published-help. No source was read. Continue with kazproof snapshot.

$ kazproof site project.toml
1 page as written, 6 pages different
High  pages/ar/delete.md:4 and 1 other page
    “يمكن للمسؤولين فقط حذف السجلات. لا يمكن التراجع عن ذلك.” is not shown on screens up to 600 px, site.css:4 hides it
High  pages/ar/export.md
    The site has no page for ar/export.md. It belongs at ar/export/index.html
High  pages/en/export.md:3
    The passage “An export contains at most 5000 records.” differs: “5000” became “500” (en/export/index.html:12)
Medium  pages/ar/index.md
    The link “تصدير السجلات” leads to ar/export/index.html, which does not exist (ar/index.html:14)
Medium  pages/en/delete.md:11
    The section “For the support team” with 1 passage is not shown
Medium  pages/en/export.md:6
    The example “records export --days 30” differs: “--days” became “—days” (en/export/index.html:13)
Medium  site/en/old-export/index.html
    The site shows en/old-export/index.html, but there is no en/old-export.md
```

قاعدة واحدة في ورقة الأنماط تخفي التحذير في اللغتين، ولذلك هي بند واحد له موضعان. ومقاسات الشاشة مأخوذة من ورقة الأنماط. وسقط رقم من حد أقصى، وسقطت شرطة من أمر ينسخه القراء كما هو.

## 3. السماح بما تُرك عن قصد

القسم الخاص بفريق الدعم ليس للقراء. اكتب السبب، فيُذكر على أنه قرار وليس خطأ. تشمل القاعدة هذا العنوان في هذه الصفحة ولا تشمل غيره. وإذا عاد القسم، أو لم تعد القاعدة تشمل شيئًا، يُقال لك ذلك.

```diff
--- project.toml
-own = ["404.html"]
+own = ["404.html"]
+
+[[sites.omissions]]
+id = "support"
+reason = "Only the support team reads this."
+pages = ["en/delete.md"]
+headings = ["For the support team"]
```

## 4. حفظ الحالة

ينظر `site` فقط. أما `audit` فيسجّل إجابة لكل صفحة وملاحظة لكل اختلاف. والسبب الذي تشترك فيه صفحات كثيرة ملاحظة واحدة.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
pages shown differently          6
pages shown as written           1
open findings                    6  (publication 6)
not linked                       0
statements waiting for a person  0
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
```

## 5. تغيير شيء

تأخذ إحدى التسميات نصًا آخر، ولا يُبنى الموقع من جديد.

```diff
--- pages/i18n/en.json
-  "edit": "Edit this page",
+  "edit": "Improve this page",
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  pages  1 value modified

Direct effects: 3 of 5 rechecked answers
now wrong  Medium  for publication  Readers get pages/en/index.md as written at site/en/index.html
    pages/en/index.md  en
  publication: supported → contradicted. site/en/index.html: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now.
  because of pages/i18n/en.json
still wrong for another reason  High  for publication  Readers get pages/en/delete.md as written at site/en/delete/index.html
    pages/en/delete.md  en
  publication: still contradicted
    new: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now
  because of pages/i18n/en.json
still wrong for another reason  High  for publication  Readers get pages/en/export.md as written at site/en/export/index.html
    pages/en/export.md  en
  publication: still contradicted
    new: The site still shows “Edit this page”. i18n/en.json says “Improve this page” now
  because of pages/i18n/en.json
Standing: 7 pages shown differently, 0 statements waiting for a person, 7 open findings (publication 7)
```

عُرفت التسمية القديمة لأنها كانت في نسخة مقروءة سابقة. وينطبق ذلك على المقاطع وعلى العناوين في القوائم أيضًا: تذكر الإجابة آخر نسخة كانت تقول ذلك.

ثم يصحّح أحد ورقة الأنماط.

```diff
--- site/site.css
-  .sidebar, .warning { display: none; }
+  .sidebar { display: none; }
```

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-02T00:00:00Z

Changed
  site  1 passage modified

Direct effects: 2 of 5 rechecked answers
still wrong for another reason  Medium  for publication  Readers get pages/en/delete.md as written at site/en/delete/index.html
    pages/en/delete.md  en
  publication: still contradicted
    no longer: “Only administrators can delete records. This cannot be undone.” is not shown on screens up to 600 px, site.css:4 hides it
  because of site/site.css
now supported  High  Readers get pages/ar/delete.md as written at site/ar/delete/index.html
    pages/ar/delete.md  ar
  publication: contradicted → supported. site/ar/delete/index.html: readers get what was written, 5 of 5 passages were compared.
  because of site/site.css
Standing: 6 pages shown differently, 1 page shown as written, 0 statements waiting for a person, 7 open findings (publication 7, 1 to verify)
```

تنتظر الملاحظة الآن من يتحقق منها. ولا يغلق الموقع المصحّح ملاحظة من تلقاء نفسه أبدًا.

## ما الذي يُقارن

| في الصفحة | ما يُذكر |
| --- | --- |
| المقاطع والجداول والأمثلة والتنبيهات | غير موجودة، أو مخفية، أو متغيرة، أو بترتيب آخر، أو مضافة، أو من نسخة سابقة |
| الأرقام والتواريخ والنفي والواجبات والاستثناءات | تُذكر على أنها تغيّر في المعنى، بخطورة أعلى من تغيّر الصياغة |
| الصور والروابط | ملفات وأوصاف غير موجودة، وعناوين لا وجود لها، وروابط إلى صفحة غير المكتوبة |
| العنوان والوصف واللغة والاتجاه | تختلف عن الصفحة المكتوبة، أو غير موجودة مع أن الصفحة تذكرها |
| التسميات حول الصفحة | قديمة، أو من لغة أخرى، أو مفتاح بدل نصه |
| الصفحة كلها | غير موجودة، أو صفحة خطأ، أو تحويل إلى عنوان آخر، أو مسودة، أو نص لغة أخرى أو صفحة أخرى |
| الصفحات وقوائم الصفحات | صفحات لم يكتبها أحد، وبنود في `sitemap.xml` و`llms.txt` وفهارس البحث لا تؤدي إلى أي مكان |

لا تُذكر الاختلافات التي يصنعها كل مولّد مواقع، مثل علامات التنصيص والشرطات الطباعية خارج الأمثلة، والأرقام العربية أو الغربية، والأيقونات وأرقام الأسطر.

## ما لا يمكنه رؤيته

- هل يرسل الخادم الصفحات نفسها، إلا إذا [قرأته](LIVE.ar.md).
- النص الذي تكتبه البرامج النصية. احفظ الصفحات بعد أن تعمل هذه البرامج. والصفحة الفارغة بدونها يُذكر أنها غير مثبتة.
- القواعد التي لا يحسمها إلا المتصفح، مثل `:nth-child(3n)`. تُذكر على أنها مفتوحة. ولا تُقيَّم الألوان ولا المقاسات ولا المواقع، ولذلك لا يُكتشف نص أبيض على خلفية بيضاء.
- مقطع يرد مرتين في الصفحة. فكثير من المواقع يكرر النص عن قصد.
- اختلافات في عرض لم تحفظه. اذكر النسخ الأخرى تحت `views`، مثل نسخة للشاشات الصغيرة.
