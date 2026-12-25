# قراءة موقع منشور

[This guide in English](LIVE.md)

المجلد المبني يبيّن ما كتبه مولّد موقعك. أما القراء فيصلهم ما يرسله الخادم، وقد يكون ذلك نسخة أقدم أو تحويلًا إلى عنوان آخر أو صفحة تسجيل دخول أو لا شيء. والمصدر الذي نوعه `live` يسأل الموقع نفسه. يشرح دليل [مقارنة موقع](SITES.ar.md) ما الذي يُقارن بعد ذلك. وهذه الصفحة عن القراءة نفسها: من يسمح بها، وما الذي يُطلب، ولماذا لا تُعد الصفحة التي لم يستطع أحد قراءتها مفحوصة أبدًا.

لا يفتح KazProof أي اتصال إلا إذا ذكرت ملف أذونات في سطر الأوامر. ولا يستطيع ملف المشروع أن يسمح بذلك، لأن كل من يقترح تغييرًا يستطيع تعديل ذلك الملف.

يعرض المثال صفحات المساعدة المتخيَّلة من جهازك أنت. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا.

```sh
cp -r examples/published-help sample
cd sample
```

شغّل خادمًا في نافذة ثانية، في المجلد نفسه.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

## 1. تحديد الموقع

```diff
--- project.toml
-kind = "html"
-root = "site"
+kind = "live"
+address = "http://127.0.0.1:8000/"
+start = ["en/", "ar/"]
```

`address` هو المجلد الذي يوجد فيه الموقع، ولا يُطلب شيء خارجه. ويحدد `start` الصفحات الأولى إذا لم تكن عند العنوان نفسه.

```console
$ kazproof init project.toml
Created workspace for published-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
pages  changed  8 files  complete  content:113758ee21cc4a1b
site  not captured  0 files  unknown
  not inspected: site (not_permitted) reading a published site needs a permission file, name it with --permissions
```

لم يُسأل الموقع. وتقول النتيجة ذلك، وهي غير مكتملة.

## 2. السماح به

احفظ هذا الملف خارج مجلد المشروع وخارج مستودع Git الخاص به. ويرفضه KazProof في أي مكان داخلهما.

```toml
# ../allowed.toml
schema = 1
project = "published-help"

[[network]]
source = "site"
origins = ["http://127.0.0.1:8000"]
until = "2027-12-31"
private = true
```

يخص الإذن مشروعًا واحدًا ومصدرًا واحدًا وموقعًا واحدًا، وله نهاية. ولا تلزم `private = true` إلا لموقع لا يستطيع كل الناس الوصول إليه، مثل هذا الموقع على جهازك. ويعرض `kazproof doctor project.toml --permissions ../allowed.toml` ما يسمح به الملف دون أن يسأل أي موقع.

```console
$ kazproof snapshot project.toml --permissions ../allowed.toml
pages  unchanged  8 files  complete  content:113758ee21cc4a1b
site  changed  6 files  complete  content:45bc74c2b5905c8e
```

## 3. مقارنة ما يصل إلى القراء

```console
$ kazproof site project.toml --permissions ../allowed.toml
1 page as written, 5 pages different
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
```

سأل KazProof أيضًا عن كل صفحة يتوقعها المشروع، سواء وُجد رابط إليها أم لا. ولذلك فمن المؤكد أن الصفحة العربية عن التصدير غير موجودة.

## 4. بدون الإذن

يأخذ `audit` و`watch` وكل أمر آخر الخيار نفسه. وبدونه تستخدم هذه الأوامر آخر نسخة مقروءة وتذكر يومها.

```console
$ kazproof audit project.toml
Evaluated at 2027-07-02T00:00:00Z
pages shown differently          5
pages shown as written           1
open findings                    6  (publication 6)
not linked                       0
statements waiting for a person  0
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
site was not read now, this is the capture of 2027-07-01
```

بعد عدد الأيام في `max_age_days`، وهو 7 إذا لم تحدد شيئًا، تصبح آخر نسخة مقروءة قديمة أكثر من اللازم، وتصبح النتيجة غير مكتملة. فالموقع قد يتغير في أي يوم دون أثر في ملفاتك.

## ما الذي يُطلب

- يُقرأ الموقع من صفحاته الأولى، ومن الصفحات التي يتوقعها المشروع، ومن صفحات آخر نسخة مقروءة، ومن `sitemap.xml` أو القوائم التي يذكرها `robots.txt`. ومن هناك تُتبع الروابط داخل العنوان.
- يتبع كل طلب الذي قبله، وبينهما توقف قصير. ويذكر الطلب `KazProof` واللغة. ولا توجد ملفات تعريف ارتباط ولا تسجيل دخول ولا خادم وسيط، ولا شيء عنك أو عن مشروعك.
- تُحترم قواعد `robots.txt`. والصفحة التي يغلقها نقص. والإعداد `ignore_robots = true` في ملف الأذونات مخصص لموقعك أنت. وإذا لم يستطع الخادم أن يقول هل توجد قواعد كهذه، لا يُقرأ شيء.
- يُبحث عن عنوان الخادم في الشبكة مرة واحدة. وإذا كان أحد عناوينه يخص جهازك أو شبكتك، فلا يُطلب شيء بدون `private = true`، ويذهب كل طلب لاحق إلى العنوان الذي فُحص. والموقع المشفّر يحتاج إلى شهادة صالحة.
- تنتهي القراءة بعد عدد الصفحات في `max_pages` (وهو 1,000 إذا لم تحدد شيئًا)، أو بعد 1 غيبيبايت، أو 30 دقيقة، أو 5 صفحات متتالية بلا رد. ويحدد `max_file_bytes` أكبر حجم للصفحة.

## متى تُعد الصفحة مقروءة

| الموقع | النسخة المقروءة |
| --- | --- |
| يجيب بصفحة | تُحفظ كما أُرسلت. وتُحوَّل مجموعات الحروف الأخرى |
| يقول إن الصفحة غير موجودة، أو يعرض النص نفسه الذي يعرضه لعنوان لا يمكن أن يوجد | معروف أنها غير موجودة. وإذا أمكن أن يكون هذا النص صفحة قبل عمل برامجها النصية، فهي نقص |
| يطلب تسجيل الدخول أو كلمة مرور، أو يرفض | نقص، `denied` |
| لا يجيب كاملًا، أو مشغول أكثر من اللازم، أو يبلغ عن خطأ | نقص، `unavailable` |
| ينقل القراء إلى صفحة أخرى | لا صفحة خاصة بها. وإذا كان المشروع يتوقع هذه الصفحة، فهي نقص |
| ينقل القراء إلى مكان آخر مؤقتًا فقط، وكانت الصفحة موجودة من قبل | نقص، وليس حذفًا |
| لا يعرض نصًا قبل عمل برامجه النصية | نقص، `unrendered`. ولا تُشغَّل البرامج النصية أبدًا |
| يجيب بلغة أخرى إذا كان القارئ يفضلها | نقص، `negotiated`، لأن لغة واحدة فقط قُرئت |
| يعرض مع `?tab=2` نصًا غير الذي يعرضه بدونه | نقص، `query` |
| يعرض في نهاية القراءة نصًا غير الذي عرضه في بدايتها | نقص، `changed_while_reading` |
| فيه صفحات أكثر من الحد | نقص. وتُذكر الصفحات التي وُجدت ولم تُطلب |

النسخة المقروءة التي فيها نقص هي `partial`، وكل أمر يستخدمها ينتهي بالرمز 3. ويشمل ذلك التشغيل اللاحق مع `--no-snapshot`. استثنِ الصفحات عن قصد بالإعداد `exclude`، أو أكمل القراءة:

```sh
kazproof snapshot project.toml --source site --retry --permissions ../allowed.toml
```

لا يطلب `--retry` إلا ما ينقص، ويُبقي الباقي. ويبقى عمر النسخة المقروءة هو عمر أقدم صفحة فيها.

إذا تعذّرت قراءة أي شيء من الموقع، فلا توجد نسخة مقروءة جديدة. وتبقى الأخيرة، ولا يُعد شيء محذوفًا.

## ما لا يمكنه رؤيته

- النص الذي تكتبه البرامج النصية. احفظ الصفحات بعد أن تعمل هذه البرامج، مثلًا بالأداة التي تبني موقعك أو تختبره، ثم قارن ذلك المجلد كما يبيّن [الدليل الآخر](SITES.ar.md).
- الصفحات التي لا يوجد رابط إليها، ولا تذكرها قائمة، ولا يتوقعها أحد.
- ما يصل إلى القراء بعد تسجيل الدخول، أو في بلد آخر، أو على جهاز آخر، أو في تجربة.
- العناوين التي لا تختلف إلا بعد `?`. يُجرَّب عنوان واحد من كل شكل، حتى خمسة لكل صفحة.
- الصور والملفات المعدة للتنزيل. تُذكر ولا تُقرأ، إلا إذا ذكرها `include`.
