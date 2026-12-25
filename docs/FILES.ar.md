# فحص ملفات PDF وOffice والصفحات الممسوحة ضوئيًا وأوصاف الواجهات

[This guide in English](FILES.md)

كثير مما يصدّقه القراء موجود في ملف PDF أو في ملف Word أو في جدول أسعار. وليس في هذه الملفات أسطر، فلا يستطيع أحد أن يقول «السطر 12». تبيّن هذه الصفحة كيف يقرؤها KazProof، وكيف يسمّي موضعًا تستطيع أن تجده في الملف، وماذا يحدث لصفحة ليست إلا صورة.

المثال مكتبة من نسج الخيال. وكل ما هنا يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض أدناه هو ما يعرضه البرنامج فعلًا. [ثبّت KazProof](FIRST-STEPS.ar.md#1-التثبيت) أولًا، حتى يوجد الأمر `kazproof`. ولا تحتاج إلى أي برنامج آخر.

```sh
cp -r examples/documents sample
cd sample
```

## 1. وضع الملفات في مصدر

```toml
[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
owner = "writers"
```

لا يوجد شيء تفعّله. يقرأ المصدر الصيغ المذكورة [أدناه](#5-ما-الذي-يُقرأ) أينما كانت. ويكتب ملفات هذا المثال برنامج صغير، حتى تستطيع أن تنظر فيها وتغيّرها.

```console
$ python make.py

$ kazproof init project.toml
Created workspace for sample-library. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  1 file  complete  content:308ba5461451519c
api  changed  1 file  complete  content:414c2a3aaadf560d
help  changed  3 files  partial  content:757f1657f25f41fd
  not inspected: handbook.pdf (unrecognized) 1 picture of text in it was not recognized
  not inspected: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions

$ kazproof read project.toml help handbook.pdf
help/handbook.pdf
  14 parts, read as pdf, 3 pages
  not read: page 3 box 60 82 460 142: the text of this picture was not recognized
  page 1 box 60 55 273 77  heading  Member handbook
  page 1 box 60 111 107 125  heading  Loans
  page 1 box 60 144 191 154  paragraph  Books are lent for 28 days.
  page 1 box 60 174 303 184  paragraph  A member can borrow 10 books at the same time.
  page 2 box 60 61 96 75  heading  Fees
  page 2 box 66 110 104 119  cell  Medium
  page 2 box 206 110 263 119  cell  Loan period
  page 2 box 326 110 382 119  cell  Fee per day
  page 2 box 66 132 89 141  cell  Book
  page 2 box 206 132 241 141  cell  28 days
  page 2 box 326 132 369 141  cell  0.20 EUR
  page 2 box 66 154 85 163  cell  Film
  page 2 box 206 154 235 163  cell  7 days
  page 2 box 326 154 369 163  cell  1.00 EUR
```

يعرض `read` نص ملف واحد كما يفهمه KazProof. ولكل جزء موضع: صفحة ومستطيل فيها. وتعدّ أرقام المستطيل النقاط من الزاوية العليا اليسرى للصفحة: أولًا إلى الحافة اليسرى والعليا، ثم إلى اليمنى والسفلى. وعرض صفحة A4 هو 595 نقطة، وارتفاعها 842.

استخدم هذا الأمر أولًا إذا كنت لا تعرف الملف. فالخطأ هنا خطأ في كل إجابة بعده.

الصفحة الثالثة في الكتيب ممسوحة ضوئيًا. نصها صورة فقط، فلا يُعرف عنها شيء، وتقول النتيجة ذلك إلى أن [يجعل أحد برنامجًا يقرؤها](#3-قراءة-الصفحات-الممسوحة-ضوئيًا-ببرنامج).

## 2. مقارنة ما تقوله الملفات

لدى المكتبة وصف لخدمتها بصيغة OpenAPI، ومالك المنتج هو المسؤول عنه. ويجعله ملف المشروع المستند المرجعي لصفحات المساعدة.

```toml
[[rules]]
id = "service"
question = "obligation"
within = "all"
authority = ["api"]
targets = ["help"]
require_approval = true
```

```console
$ kazproof compare project.toml
service  3 conflict, 1 unclear
  5 statements without a governing one, 1 governing without a page
    1 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
1 sentence repeated at 2 places

conflict  Books are lent for 21 days.  (api/openapi.yaml:5)
  help/handbook.pdf page 1 box 60 144 191 154  Books are lent for 28 days.  comparison:4160cb0fe2a7be77ca8fc15c
    value: 28 days, governing: 21 days
  help/welcome.docx word/document.xml /body/p[2]  Books are lent for 28 days.  comparison:760b6638e239127d4992f077
    value: 28 days, governing: 21 days
conflict  A member can borrow 8 books at the same time.  (api/openapi.yaml:10)
  help/handbook.pdf page 1 box 60 174 303 184  A member can borrow 10 books at the same time.  comparison:743773238f79c3fcb62dcb5f
    value: 10, governing: 8
unclear  Books are lent for 21 days.  (api/openapi.yaml:5)
  help/handbook.pdf page 2 box 206 132 241 141  Book › Loan period: 28 days  comparison:92b2ec4caaeb47d064000844
    value: 28 days, governing: 21 days
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
```

في ملف PDF وملف Word خطأ في مدة الإعارة، وفي ملف PDF خطأ في عدد الكتب. ويقول ملف Word العربي 21 يومًا، وهذا صحيح. ولا يعطي الجدول في ملف PDF مدة إلا للكتب، ولذلك يقرر إنسان هل تعني القاعدة العامة الشيء نفسه.

ويمكن أيضًا مقارنة رقم بخلية في مصنف. يسمّيها المحدد بصفها وعمودها.

```toml
[[selectors]]
id = "seats"
source = "product"
path = "branches.xlsx"
form = "cell"
key = "Harbour | Seats"
```

```console
$ kazproof claims project.toml claims.toml
1 claim, 1 occurrence, 1 selector, 4 revisions written

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                       1
open findings                      1  (docs 1)
not linked                         4
statements waiting for a person    0
points to review in documents      4  (conflict 3, unclear 1)
statements that nobody classified  1
pages read in part                 1
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof next project.toml --kind correct
1 piece of work, 1 piece shown, 0 after them

cause:52614d54ad96c3086d0c0b76  correct  Medium  for docs
  The branch at the harbour has 60 seats.
  State “40” in every place, or show why the statement is right.
  help/welcome.docx word/document.xml /body/p[3]  The branch at the harbour has 60 seats.
    seats: stated 60 seats, observed 40 seats.  E1
    E1  product/branches.xlsx Branches!B2  40
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:52614d54ad96c3086d0c0b76 --reason REASON --actor NAME
  kazproof fix propose project.toml cause:52614d54ad96c3086d0c0b76 --actor NAME
Without evidence, but with a value, a denial or a duty: 4 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 4 without evidence, 0 statements waiting for a person, 1 open finding (docs 1), 4 points to review in documents, 1 page read in part
```

`word/document.xml /body/p[3]` هي الفقرة الثالثة في نص ملف Word. و`Branches!B2` هي الخلية B2 في ورقة العمل Branches.

## 3. قراءة الصفحات الممسوحة ضوئيًا ببرنامج

لا يتعرف KazProof على الحروف في الصور، ولا يعطي الصور لأي برنامج لم تذكره. إذا كان لديك برنامج كهذا، يذكره ملف أذونات خارج المشروع. وهذا الملف يذكر Tesseract باللغتين الإنجليزية والعربية.

```toml
schema = 1
project = "sample-library"

[[recognition]]
name = "tesseract"
command = ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+ara", "--psm", "1", "hocr"]
sources = ["help"]
until = "2027-08-31"
```

مع `--psm 1` يجد Tesseract اتجاه النص بنفسه. فكثيرًا ما يحفظ الماسح الضوئي الصفحة مقلوبة على جانبها، ويكتفي بالإشارة إلى أنها يجب أن تُدار. وبدون هذا الخيار يصبح نص صفحة كهذه بلا معنى، ويقول KazProof إن كلماتها لم تكد تُعرف. ويمكن ذكر أي برنامج آخر يأخذ صورة ويجيب بصيغة hOCR، وهي الصيغة المعتادة لهذه البرامج.

```sh
kazproof snapshot project.toml --permissions ../allowed.toml
```

لا يشغّل الاختبار هذا الأمر، لأنه يحتاج إلى ذلك البرنامج. وتُقرأ الصورة مرة واحدة فقط. ويُحفظ نصها مع النسخة المقروءة، ويبقى بعد انتهاء الإذن.

النص المأخوذ من صورة لا يبلغ أبدًا يقين النص المكتوب:

- مع كل كلمة درجة تأكد البرنامج منها. يضع `read` علامة على الأجزاء التي تقل عن 90 بالمئة، ولا تحسم أي قاعدة وحدها عبارة تستند إلى كلمة كهذه.
- الكلمات التي لم تكد تُعرف، والمناطق التي ظنها البرنامج صورة فوتوغرافية، تُذكر مع موضعها.
- وحتى الكلمة التي درجتها عالية قد تكون خطأ. في قياساتنا على صفحات من نسج الخيال كان الخطأ في نحو 3 من كل 100 رقم فوق هذا الحد. انظر إلى الصورة قبل أن تتصرف بناءً على رقم.

الصورة التي هي ملف مستقل تُقرأ بالطريقة نفسها إذا ذكرها المصدر بالإعداد `scans = ["scans/**"]`. وكل الصور الأخرى تُذكر بأسمائها بين الملفات التي لم يقرأها أحد، مع الصفحة التي تعرضها، لأن الصورة قد تكون فيها أسعار أو قواعد. أما الشعارات والرموز في إطار الصفحة أو في ورقة أنماط فلا تُذكر. ويمكن ترك صورة لا تقول شيئًا بالإعداد `exclude`.

## 4. تصحيح ملف بلا أسطر

ملف التغيير يستبدل أسطرًا، ولذلك لا يوجد لهذه الملفات. يذكر التصحيح الموضع والقيمة الجديدة، ويغيّر إنسان الملف بالبرنامج الذي كتبه. وهنا يفعل ذلك البرنامج الصغير.

```console
$ python make.py 21 8 40

$ kazproof compare project.toml
service  3 same
  6 statements without a governing one, 1 governing without a page
    1 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
2 sentences repeated at 5 places
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                          1
open findings                         1  (docs 1, 1 to verify)
not linked                            6
agree, not confirmed                  3
statements waiting for a person       1
statements that were not found again  1
statements that nobody classified     1
pages read in part                    1
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete: help handbook.pdf (unrecognized) 1 picture of text in it was not recognized
Incomplete: help (recognition) recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions
Incomplete: help handbook.pdf page 3 box 60 82 460 142 (unsupported) the text of this picture was not recognized
The pages in ar are not compared with the same pages in en. kazproof settings pairs shows which ones belong together
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof next project.toml
3 pieces of work, 3 pieces shown, 0 after them

cause:52614d54ad96c3086d0c0b76  record  Medium  for docs
  The branch at the harbour has 60 seats.
  State “40” in every place, or show why the statement is right.
  help/welcome.docx word/document.xml /body/p[3]  The branch at the harbour has 60 seats.
    Not on the page now. The most similar sentence: “The branch at the harbour has 40 seats.” (help/welcome.docx word/document.xml /body/p[3])
    seats: stated 60 seats, observed 40 seats.  E1
    E1  product/branches.xlsx Branches!B2  40
  The evidence no longer speaks against these places, but nobody recorded a correction. Whoever corrected them records it, and somebody else verifies it.
  kazproof group confirm project.toml cause:52614d54ad96c3086d0c0b76 --reason REASON --actor NAME
  kazproof fix applied project.toml cause:52614d54ad96c3086d0c0b76 --actor NAME

packet:1bd076535abea46c31ac5ae2  recheck  help/welcome.docx word/document.xml /body/p[3]
  The branch at the harbour has 60 seats.
  Not on the page now. The most similar sentence: “The branch at the harbour has 40 seats.” (help/welcome.docx word/document.xml /body/p[3])
  Lost statement. the statement is no longer in welcome.docx
    E1  product/branches.xlsx Branches!B2  40
  The evidence changed after somebody decided. A person decides again.
  kazproof review decide project.toml occ:seats.1 --question behavior --verdict VERDICT --reason REASON --actor NAME

occ:e2aa004be56da8dd97ce68e3  unclassified  api/openapi.yaml:9
  Lend a book
  no rule recognizes a statement
  Nobody knows yet whether this sentence needs evidence. A person says what it is.
  kazproof review classify project.toml claim:950abb9039749e336ab4d675 --as KIND --reason REASON --actor NAME
Waiting for somebody who compares both sentences: 3 statements that agree with a document that decides. kazproof statements --lacking agrees lists them with both
Without evidence, but with a value, a denial or a duty: 6 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 6 without evidence, 3 agreeing with a document that decides, 1 statement waiting for a person, 1 open finding (docs 1, 1 to verify), 1 page read in part
```

الكلمات صحيحة من جديد، لكن أحدًا لم يقل ذلك بعد. يسجّل التصحيح من قام به، ويتحقق منه شخص آخر، كما في [كل تصحيح](REMEDIATION.ar.md).

## 5. ما الذي يُقرأ

| الملفات | الموضع | لا يُقرأ، لكن يُعد أو يُذكر |
| --- | --- | --- |
| PDF | `page 2 box 60 144 191 154` | التعليقات، والملفات المرفقة، والبرامج النصية، والكلمات المخفية، والكلمات التي يصفها الملف بأنها زينة، والأسطر المتكررة في كل صفحة |
| Word: `.docx`، `.docm`، `.dotx`، `.dotm` | `word/document.xml /body/p[3]` | الكلمات المخفية والمشطوبة والمحذوفة، والتعليقات، ورأس الصفحة وتذييلها |
| Excel: `.xlsx`، `.xlsm`، `.xltx`، `.xltm` | `Branches!B2` | أوراق العمل والصفوف والأعمدة المخفية، والتعليقات، ووحدات الماكرو، والرسوم البيانية |
| PowerPoint: `.pptx`، `.pptm`، `.potx`، `.potm`، `.ppsx`، `.ppsm` | `page 2 ppt/slides/slide2.xml …` | الشرائح المخفية، وتعليقات المتحدث، والنصوص التي يكررها التخطيط، والرسوم البيانية |
| نتائج برنامج التعرف على الحروف: `.hocr` | `page 1 box 60 82 460 142` | |
| الصور الممسوحة ضوئيًا التي يذكرها المصدر: PNG وJPEG وTIFF وBMP وGIF وWebP | `page 1 box 60 82 460 142` | |
| أوصاف واجهات الويب: OpenAPI 3 وSwagger 2، بصيغة JSON أو YAML | سطر، كما في أي ملف نصي | نصوص الإحالات إلى ملفات أخرى |

وتُقرأ الملفات النصية أيضًا: Markdown وHTML والنص العادي وreStructuredText، وكذلك `README` و`CHANGELOG` و`CONTRIBUTING` دون امتداد.

**المستند الذي لا يستطيع أحد قراءته يُذكر بالاسم.** لا قارئ هنا لصيغ OpenDocument وRTF وEPUB وAsciiDoc وLaTeX وOrg وTextile، ولا لنصوص الويكي ودفاتر الشيفرة والبريد، ولا لملفات Pages وNumbers. يجعل ملف كهذا النتيجة غير مكتملة في كل مرة، إلى أن تحفظه بصيغة أخرى أو تستثنيه بالإعداد [`exclude`](FORMATS.ar.md#ملف-المشروع-الصيغة-1). والملف الذي لا يدل امتداده على شيء لا يُعد نقصًا، لكن `extract` يعرضه تحت `Not looked at` (لم يُنظر فيه)، ولا يمكن اعتماد حالة على أنها `clean` إلى أن يتغير اسمه أو يُستثنى.

يعرض `read` ما تُرك عن قصد مع عدده. أما ما تعذّرت قراءته فأمر آخر: يجعل النتيجة غير مكتملة إلى أن يصلح أحد الملف أو يستثنيه.

| ما يقوله `read` | ما يمكنك فعله |
| --- | --- |
| `it is encrypted` أو `protected by a password` | الملف محمي بكلمة مرور. احفظ نسخة بلا كلمة مرور |
| `save it in the current one` | الملف بصيغة Office 97 إلى 2003. احفظه بالامتداد `.docx` أو `.xlsx` أو `.pptx` |
| `there is no reader for …` | لا قارئ لهذه الصيغة. احفظ الملف بصيغة أخرى مثل `.docx` أو PDF، أو استثنه بالإعداد `exclude` |
| `the file does not say which letters … stand for` | لم يذكر البرنامج الذي أنشأ ملف PDF ما تعنيه رموزه. أنشئ الملف من جديد، أو اجعل برنامجًا يتعرف على حروف الصفحة كأنها صورة |
| `the text of this picture was not recognized` | لم يُتعرف على نص هذه الصورة. اذكر برنامج تعرف على الحروف، أو أضف صفحة فيها النص |
| `not every row fits` | الكلمات مرتبة بعضها تحت بعض كما في جدول، لكن دون خطوط. قُرئت صفًا بعد صف، فتحقق من أن كل قيمة ما زالت بجانب اسمها |
| `the order of … is not certain` | في السطر عربية وإنجليزية جنبًا إلى جنب، ولا يبيّن ملف PDF كيف يُقرأ. انظر إلى السطر |

## 6. ما يجب أن تعرفه

- **ملف PDF لا يقول إلا أين تقع الحروف.** تُستنتج العناوين والقوائم والجداول وترتيب الأعمدة من مواقعها، إلا إذا ذكر الملف بنيته. والملفات التي يصدّرها Word أو المتصفح أو LibreOffice مع الوسوم تذكرها.
- **الاقتباس أضمن من الموضع.** عندما يُكتب الملف من جديد قد يتحرك كل مستطيل. وتُوجد العبارة المسجّلة من جديد بكلماتها، فيستمر سجلها.
- **لا يُشغَّل ولا يُفتح شيء داخل الملف.** وحدات الماكرو والبرامج النصية والروابط تبقى بيانات.
- **تُقرأ الملفات مرة واحدة لكل إصدار.** بعد تحديث KazProof لا يُقرأ الملف من جديد إلا إذا تغيّر قارئه. ويُحفظ ما استندت إليه نتيجة سابقة.
- تُقرأ المصنفات بالقيم التي حفظها Excel. وإذا كتب الملف برنامج آخر دون حساب صيغه، يُذكر ذلك.
