# فحصك الأول

[This guide in English](FIRST-STEPS.md)

مكتبة صغيرة تخبر أعضاءها بالعربية والإنجليزية كم يومًا يمكنهم الاحتفاظ بالكتاب. في إحدى الصفحات خطأ، وسقطت من إحدى الترجمات كلمة، ثم تتغير القواعد. يسير هذا الدليل الطريق كله: تجد الأخطاء، وتصحّحها، ويتحقق شخص آخر من التصحيح، وتُعتمد النتيجة، ثم تتابع الإصدار التالي. يستغرق ذلك نصف ساعة تقريبًا، ولا يحتاج إلى حساب ولا إلى اتصال بالإنترنت، وينتهي بمستنداتك أنت.

في هذا الدليل أوامر تكتبها بنفسك. إذا أردت العمل بنافذة وفأرة فاقرأ [دليل النافذة](WINDOW.ar.md) ([بالإنجليزية](WINDOW.md)) بدلًا منه.

كل ما في المربعات التي تبدأ بالعلامة `$` يشغّله الاختبار `tests/test_walkthrough.py`، فالمعروض هنا هو ما يعرضه البرنامج فعلًا. اكتب ما يأتي بعد `$`. ستختلف على جهازك التواريخ والرموز التي تأتي بعد `baseline:`. أما بقية الرموز فهي واحدة عند الجميع. يكتب KazProof في الطرفية بالإنجليزية، ويشرح النص حول كل مربع ما فيه.

## 1. التثبيت

على Windows يكفي ملف واحد، ولا تكتب شيئًا. الجزء التالي عن هذا الملف، ثم يتابع معك [دليل النافذة](WINDOW.ar.md). أما هذا الدليل فيحتاج إلى الأسطر التي بعده، لأنه يستخدم الأمثلة الجاهزة أيضًا.

### على Windows بملف التثبيت

في الملف `KazProof-Setup-VERSION.cmd` البرنامج كله. افتحه بنقرة مزدوجة. يعرض أولًا ما سيضيفه، ولا يغيّر شيئًا قبل أن تختار «تثبيت». بعد نصف دقيقة تجد KazProof في قائمة ابدأ، ويُفتح في نافذة خاصة به.

- **يحذّرك Windows.** الملف بلا توقيع، لأن شهادة التوقيع مدفوعة. قد يسألك المتصفح هل تحتفظ بالملف، ثم يقول Windows إنه لا يعرف الناشر. قارن رقم التحقق قبل أن تختار التشغيل: يجب أن يعطي الأمر `Get-FileHash KazProof-Setup-VERSION.cmd` في PowerShell الرقم الموجود في سطر هذا الملف في `SHA256SUMS`. ويمكن قراءة بداية الملف بأي محرر نصوص.
- **يمنع Smart App Control تشغيله.** لا يستثني هذا الحاجز برنامجًا واحدًا. وإيقافه يرفع هذه الحماية عن كل البرامج، فالأفضل أن تستخدم الأسطر التي فيها `pip` أدناه.
- **تظهر نافذة سوداء لحظة.** تبحث عن Python 3.11 أو أحدث. إذا لم يوجد، يظهر مربع فيه الأمر الذي ينزّل Python من python.org بواسطة `winget` ويثبّته، ويسألك. لا يُنزَّل شيء قبل موافقتك. لا يمكن استخدام إصدار أقدم من Python ولا نسخة Microsoft Store، ويمكن أن يبقيا. وإذا كان Python موجودًا فيمكنك أيضًا تغيير اسم الملف لينتهي بالامتداد `.pyzw`، وعندئذ لا تظهر أي نافذة سوداء.
- **لا يحتاج إلى مسؤول النظام.** لا تشغّله بصفة مسؤول، لأن KazProof يصبح عندئذ في حساب المسؤول. كل شيء يوضع في حسابك أنت: المجلد `%LOCALAPPDATA%\Programs\KazProof`، والبند في قائمة ابدأ، والبند في قائمة التطبيقات المثبتة، وإن أردت أيضًا رابط على سطح المكتب والأمر `kazproof`. إذا تعذّرت خطوة أُزيل كل ما أضيف. وإذا كتب أحد كلمة مرور حساب آخر مع ذلك، يقول برنامج التثبيت هذا ولا يضيف شيئًا.
- **الإصدار الأحدث** له ملف تثبيت خاص به. أنهِ KazProof ثم افتح الملف. تبقى مشاريعك وإعداداتك.
- **إذا أزال أحد Python الذي يستخدمه KazProof،** فافتح KazProof من قائمة ابدأ كعادتك. يُفتح بدلًا منه برنامج التثبيت، ويخبرك بذلك، ويعرض عليك تثبيت KazProof من جديد. وإذا لم يوجد Python آخر، يسألك أولًا هل يجوز له أن ينزّله. وقد تظهر لحظة عند كل تشغيل نافذة سوداء صغيرة في شريط المهام. إنها تتأكد من وجود كل شيء.
- **إذا كان عندك KazProof مثبّت بواسطة `pip`** فإنه يبقى بجانب الجديد، ويستطيع كلاهما فتح المشاريع نفسها. ويشغّل الأمر `kazproof` بعد ذلك الجديد. لإزالة الأقدم استخدم `python -m pip uninstall kazproof`.
- **لإزالته** افتح إعدادات Windows، واختر «التطبيقات المثبتة» ثم KazProof. يُحذف ما أضافه برنامج التثبيت، ولا يُحذف أبدًا مشروع أو مستند أو Python. ويسألك هل تُحذف إعدادات النافذة أيضًا.

### باستخدام Python

تحتاج إلى Python 3.11 أو أحدث، وإلى ملفين من ملفات الإصدار: `kazproof-VERSION-py3-none-any.whl` هو البرنامج، وفي `kazproof-VERSION-guides.zip` هذه الأدلة والأمثلة. ضع الملفين في مجلد جديد، وفُكّ ضغط الثاني فيه. لا يُثبَّت شيء آخر، ولا يُنزَّل شيء. اكتب في PowerShell وأنت في هذا المجلد:

```powershell
python -m venv kazproof-env
kazproof-env/Scripts/python -m pip install --no-index (Get-Item kazproof-*.whl)
$env:Path = "$PWD/kazproof-env/Scripts;$env:Path"
kazproof --version
```

على Linux أو Mac:

```bash
python3 -m venv kazproof-env
kazproof-env/bin/python -m pip install --no-index kazproof-*.whl
export PATH="$PWD/kazproof-env/bin:$PATH"
kazproof --version
```

إذا قال السطر الأول على Linux إن `ensurepip` غير متاح، فهناك جزء من Python غير موجود. يضعه Debian وUbuntu في حزمة مستقلة: `sudo apt install python3-venv`. بعدها احذف المجلد `kazproof-env` وابدأ من السطر الأول من جديد.

السطر الذي فيه `Path` يسري في هذه النافذة وحدها. إذا لم تعرف نافذة جديدة الأمر `kazproof` فاكتب هذا السطر مرة أخرى. وإذا لم يكن لديك إصدار، فشغّل البرنامج من شيفرته المصدرية كما يبيّن [دليل السجل القديم](PREVIEW.ar.md#التشغيل-من-الشيفرة-المصدرية)، واكتب `python -m kazproof` بدلًا من `kazproof`.

يُثبَّت الإصدار الأحدث في البيئة نفسها، مع `--upgrade` بعد `--no-index`. إذا احتاج إلى تحويل البيانات المحفوظة إلى صيغة أخرى، فإنه يخبرك ويذكر الأمر اللازم، ويحتفظ بنسخة من البيانات القديمة. لإزالة KazProof احذف المجلد `kazproof-env`. تبقى مشاريعك كما هي.

يفتح `kazproof app` البرنامج في المتصفح، ويبيّن [دليل النافذة](WINDOW.ar.md) ما تجده هناك. ومع `--window` تكون له نافذة خاصة، إذا كان Chrome أو Edge مثبّتًا. وعلى Windows يضيفه `kazproof setup add start-menu` إلى قائمة ابدأ، ويضيفه `kazproof setup add desktop` إلى سطح المكتب، ومع `kazproof setup add command` تعرف كل طرفية جديدة الأمر `kazproof`. ويزيل `kazproof setup remove` أيًّا منها، وافعل ذلك قبل أن تزيل KazProof. ويعرض `kazproof setup show` ما هو موجود.

عنوان الصفحة يفتح KazProof لكل من يعرفه، لكن على هذا الجهاز وحده. وعندما يشغّل KazProof المتصفح بنفسه يعطيه عنوانًا يعمل مرة واحدة، لأن البرامج الأخرى في حسابك تستطيع قراءة سطر أوامر المتصفح. وعلى Linux تستطيع كل الحسابات قراءته، ولذلك ينظر KazProof هناك من أي حساب يأتي طلب الصفحة، ويرفض أي حساب آخر. أما على Mac فلا يستطيع أن يرى ذلك. والعنوان الظاهر في الطرفية يفتح النافذة مرة واحدة أيضًا، فلا تعطه لأحد. إذا احتجت إليه مرة أخرى فاكتب `kazproof app --no-browser` في طرفية ثانية، فتعرض عنوانًا جديدًا.

## 2. نسخ المثال

ابقَ في المجلد الذي فيه `docs` و`examples`.

```sh
cp -r examples/journey sample
cd sample
```

| المجلد أو الملف | ما فيه |
| --- | --- |
| `policy` | قواعد المكتبة، وهي المرجع في تحديد الصحيح |
| `product` | إعدادات برنامج المكتبة |
| `help` | ما يقرؤه الأعضاء، بالعربية والإنجليزية |
| `project.toml` | ما هو كل مجلد، وأيها مرجع لأيها |
| `release-2` | ملفات الإصدار التالي، للخطوة 7 |

لا يفعل KazProof بهذه المجلدات إلا أن يقرأها. يكتب ما يدوّنه في مجلد جديد بجانبها اسمه `.kazproof`، ويكتب التقارير في `reports`.

## 3. مقارنة المستندات

```console
$ kazproof init project.toml
Created workspace for sample-library. No source was read. Continue with kazproof snapshot.

$ kazproof compare project.toml
lending  1 agrees, 1 conflict, 1 qualifier, 1 same, 1 unclear
  3 statements without a governing one, 0 governing without a page
    2 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists
1 sentence repeated at 2 places

conflict  A book is returned within 21 days.  (policy/lending.md:5)
  help/en/loans.md:5  Return a book within 30 days.  comparison:c1cc90a13f8543124b67b3b0
    value: at most 30 days, governing: at most 21 days
unclear  A book is returned within 21 days.  (policy/lending.md:5)
  help/ar/loans.md:5  أعد الكتاب خلال 30 يومًا.  comparison:012ec1221f1dbd0456dc6b3a
    value: at most 30 days, governing: at most 21 days
qualifier  Only librarians can delete a member account.  (policy/lending.md:7)
  help/ar/account.md:3  يمكن لجميع الأعضاء حذف حساب العضو.  comparison:be3b5395d9ab246fefda4c61
    quantifier: all, governing: only
```

تقول القواعد 21 يومًا، وتقول الصفحة الإنجليزية 30. وتقول الصفحة العربية 30 أيضًا، لكن KazProof أقل يقينًا بين لغتين بأن الجملتين تتحدثان عن الشيء نفسه، فيكتب `unclear`، أي أن التوافق غير واضح. والبند الأخير عن صفحة عربية أخرى: تقول إن كل الأعضاء يستطيعون حذف الحساب، وتقول القواعد إن ذلك لأمناء المكتبة وحدهم. هذه كلها اقتراحات. الإنسان هو من يقرر هل تعني الجملتان الشيء نفسه فعلًا.

```console
$ kazproof review accept project.toml comparison:c1cc90a13f8543124b67b3b0 --reason "The rules decide" --actor kim
accepted  comparison:c1cc90a13f8543124b67b3b0  help/en/loans.md:5  Return a book within 30 days.
Run kazproof watch to decide them.
```

بعد `--actor` يأتي اسم من يقوم بالعمل. في هذا المثال هم Kim وLee وAnn وRita. اكتب اسمك أنت عندما تعمل على مستنداتك.

هل يلتزم البرنامج نفسه بالقاعدة؟ حدد الإعداد الذي يدل على ذلك:

```console
$ kazproof statements project.toml --path lending.md
3 statements

policy/lending.md
  3  checkable  A member can borrow at most 5 books at a time.
      claim:c770823c6eb7c6fdf5d2ef58  no evidence
  5  checkable  A book is returned within 21 days.
      claim:a14d61fd6ef9db5de4d37ff5  no evidence
  7  checkable  Only librarians can delete a member account.
      claim:989559e1a538adbf82e82a37  no evidence

$ kazproof review link project.toml claim:a14d61fd6ef9db5de4d37ff5 --source product --path settings.toml --key loans.days --limit maximum --reason "The program lends with this setting" --actor kim
linked  A book is returned within 21 days.
  behavior: product/settings.toml:3 loans.days, a maximum
The next audit or watch decides with it.

$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
contradicted                     1
supported                        1
translations different           1
translations as the original     1
open findings                    2  (docs 1, translation 1)
not linked                       3
agree, not confirmed             2
statements waiting for a person  0
points to review in documents    2  (qualifier 1, unclear 1)
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.
```

صارت عبارة واحدة تخالفها الأدلة، وعبارة واحدة مدعومة، وترجمة واحدة مختلفة. وتعني `Incomplete` أن الفحص غير مكتمل: لم يقل أحد بعد إلى أي دليل تستند العبارات السبع الباقية. ثلاث منها لم يوجد ما يتحدث عنها، واثنتان تختلفان عن القواعد، واثنتان تقولان ما تقوله القواعد وتنتظران من يؤكد ذلك. لا يعدّ KazProof أيًّا منها صحيحة.

## 4. معرفة ما يجب عمله

```console
$ kazproof next project.toml --limit 2
4 pieces of work, 2 pieces shown, 2 after them

cause:bca118cd6b8b512bdf28e8ca  correct  Medium  for docs
  Return a book within 30 days.
  State “A book is returned within 21 days.” in every place, or show why the statement is right.
  help/en/loans.md:5  Return a book within 30 days.
    policy/lending.md:5: “A book is returned within 21 days” differs in value: at most 30 days instead of at most 21 days.  E1
    E1  policy/lending.md:5  A book is returned within 21 days.
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:bca118cd6b8b512bdf28e8ca --reason REASON --actor NAME
  kazproof fix propose project.toml cause:bca118cd6b8b512bdf28e8ca --actor NAME

cause:f584ce4039c85eb83f23de9d  correct  High  for translation
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
  Correct help/ar/account.md. help/en/account.md says the same as policy/lending.md:7, which decides.
  help/ar/account.md
    The passage “Only librarians can delete a member account.” differs: the restriction is missing  E1
    decides: policy/lending.md:7  “Only librarians can delete a member account.”
    E1  help/en/account.md  Line 3: The passage “Only librarians can delete a member account.” differs: the restriction is missing
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:f584ce4039c85eb83f23de9d --reason REASON --actor NAME
  kazproof fix propose project.toml cause:f584ce4039c85eb83f23de9d --actor NAME

Go on with --after cause:f584ce4039c85eb83f23de9d
Waiting for somebody who compares both sentences: 2 statements that agree with a document that decides. kazproof statements --lacking agrees lists them with both
Without evidence, but with a value, a denial or a duty: 3 statements. kazproof statements --lacking evidence shows them first, with the nearest one that decides
Standing: 1 contradicted, 1 supported, 1 translation different, 1 translation as the original, 3 without evidence, 2 agreeing with a document that decides, 0 statements waiting for a person, 2 open findings (docs 1, translation 1), 2 points to review in documents
```

يمكنك رؤية ذلك في المتصفح مع تصفية، بالإنجليزية، أو بالعربية مع `--in ar`. أضف `--open` فيُفتح في متصفحك.

```console
$ kazproof dashboard project.toml
outstanding findings  2
waiting for somebody  4  (writers 4)
The audit is incomplete.

Wrote 2 files to reports/dashboard
  dashboard.en.html
  report.en.html
```

## 5. التصحيح

توافق Kim على أن كليهما خطأ، ويطلب Lee تصحيحًا للأول.

```console
$ kazproof group confirm project.toml cause:bca118cd6b8b512bdf28e8ca cause:f584ce4039c85eb83f23de9d --reason "Both are mistakes" --actor kim
cause:bca118cd6b8b512bdf28e8ca  1 finding for docs  Return a book within 30 days.
cause:f584ce4039c85eb83f23de9d  1 finding for translation  The passage “Only librarians can delete a member account.” differs: the restriction is missing

$ kazproof fix propose project.toml cause:bca118cd6b8b512bdf28e8ca --actor lee --output reports/patches
fix:f4f67603944de3c8a157323f  proposed  by lee  for cause:bca118cd6b8b512bdf28e8ca
  Return a book within 30 days.
  State “A book is returned within 21 days.” in every place, or show why the statement is right.

1 place: 1 right with the patch
  help/en/loans.md:5  right with the patch
    - Return a book within 30 days.
    + Return a book within 21 days.

The correction would lead to
  help/ar/loans.md  The passage “Return a book within 21 days.” says 21 days, the Arabic version says 30 days

Patches: help for 1 file. No source was changed
Wrote help.patch to reports/patches. Apply a patch in the folder of its source, for example with git apply

$ kazproof fix approve project.toml cause:bca118cd6b8b512bdf28e8ca --reason "Agrees with the rules" --actor kim
fix:f4f67603944de3c8a157323f is approved. Agrees with the rules
```

تقول الصفحة العربية 30 يومًا أيضًا. ما دامت الصفحة الإنجليزية خطأ مثلها، كانت الصفحتان متفقتين. يقول KazProof مسبقًا إن الصفحة العربية يجب أن تتبعها. يغيّر Lee الصفحتين، والجملة التي سقطت منها كلمة:

```diff
--- help/en/loans.md
-Return a book within 30 days.
+Return a book within 21 days.
--- help/ar/loans.md
-أعد الكتاب خلال 30 يومًا.
+أعد الكتاب خلال 21 يومًا.
--- help/ar/account.md
-يمكن لجميع الأعضاء حذف حساب العضو.
+يمكن لأمناء المكتبة فقط حذف حساب العضو.
```

تغيير الصفحة لا يغلق شيئًا بعد. يبلغ Lee عن التغيير، ثم تنظر Ann في الصفحات وتتحقق منه، وهي لم تكتب شيئًا منه.

```console
$ kazproof fix applied project.toml cause:bca118cd6b8b512bdf28e8ca --actor lee
fix:f4f67603944de3c8a157323f  awaiting_verification  by lee, approved by kim
  Return a book within 30 days.
1 place
  help/en/loans.md:5  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix applied project.toml cause:f584ce4039c85eb83f23de9d --actor lee
fix:fd37aaa3187653448c535a23  awaiting_verification  by lee
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
1 place
  help/ar/account.md  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:bca118cd6b8b512bdf28e8ca --reason "I read both pages" --actor lee
kazproof: lee wrote a part of this correction, somebody else has to verify it

$ kazproof fix verify project.toml cause:bca118cd6b8b512bdf28e8ca --reason "I read both pages" --actor ann
fix:f4f67603944de3c8a157323f  verified
  Return a book within 30 days.
1 place
  help/en/loans.md:5  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now

$ kazproof fix verify project.toml cause:f584ce4039c85eb83f23de9d --reason "I read both pages" --actor ann
fix:fd37aaa3187653448c535a23  verified
  The passage “Only librarians can delete a member account.” differs: the restriction is missing
1 place
  help/ar/account.md  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now
```

## 6. اعتماد الحالة

```console
$ kazproof audit project.toml
Evaluated at 2027-07-01T00:00:00Z
supported                        2
translations as the original     2
open findings                    0
not linked                       5
agree, not confirmed             2
statements waiting for a person  0
Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words
Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim.

$ kazproof baseline freeze project.toml --actor kim
Froze baseline:5a1f386ccfcd045bea6e1dca
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      5
cause        2
claim        16
comparison   5
coverage     5
decision     4
evidence     4
finding      2
occurrence   14
receipt      4
remediation  2
selector     4
snapshot     4
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita --reason "Release 1"
Not promoted. A clean label needs all of this resolved:
  5 statements without evidence
  2 statements that agree with a document that decides, not confirmed

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2035-12-31T00:00:00Z --reason "Release 1, the other seven follow"
baseline:91c07d35be2246f8a03d61b2  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
  open: 5 statements without evidence
  open: 2 statements that agree with a document that decides, not confirmed
```

لم تعد هناك عبارة تخالفها الأدلة، ومع ذلك لا تُعتمد الحالة دون شرط: خمس عبارات بلا أدلة بعد، ولم يؤكد أحد أن عبارتين أخريين تتفقان مع القواعد. تعتمدها Rita لمدة محددة، ويذكر الاعتماد ما بقي مفتوحًا. للاعتماد الكامل أكّد العبارتين بالأمر `kazproof review accept`، واربط الباقية بأدلتها كما في الخطوة 3، أو قرر فيها بالأمر `kazproof review decide`.

يُكتب التقرير للآخرين بالصيغ التي تذكرها:

```console
$ kazproof report project.toml --format html --format xlsx
State of 2027-07-01T00:00:00Z
outstanding findings  0
affected places       0
open questions        7  (agrees 2, unlinked 5)
since 2027-07-01      no change
The audit is incomplete.

Wrote 3 files to reports
  brief.en.html
  report.en.html
  report.en.xlsx
```

مع `--format pdf` تُكتب ملفات PDF أيضًا. تحتاج إلى خط موجود على جهازك. إذا لم يكن على خادم صغير خط مناسب، يقول الأمر ذلك، ويمكنك تحديد خط بالخيار `--font`.

## 7. الإصدار التالي

تقرر المكتبة أن تكون المدة 28 يومًا. تتبعها القواعد والبرنامج والصفحة الإنجليزية. يضع هذا الأمر ملفات الإصدار التالي في مكانها:

```console
$ python release.py

$ kazproof watch project.toml
Compared with the evaluation at 2027-07-01T00:00:00Z

Changed
  help  1 passage modified
  policy  1 passage modified
  product  1 value modified

Direct effects: 1 of 3 rechecked answers
now wrong  High  for translation  help/ar/loans.md says the same in Arabic as help/en/loans.md
    help/ar/loans.md  ar
  translation: supported → contradicted. help/en/loans.md: The passage “Return a book within 28 days.” says 28 days, the Arabic version says 21 days.
  because of help/en/loans.md

In documents: 1 new point
  unclear  A book is returned within 28 days.  (policy/lending.md:5)
    help/ar/loans.md:5  أعد الكتاب خلال 21 يومًا.  comparison:012ec1221f1dbd0456dc6b3a
      value: at most 21 days, governing: at most 28 days
Standing: 2 supported, 1 translation different, 1 translation as the original, 4 without evidence, 2 agreeing with a document that decides, 0 statements waiting for a person, 1 open finding (translation 1), 1 point to review in documents
```

لا يفحص `watch` إلا ما يمكن أن يمسّه التغيير. القاعدة والبرنامج متفقان من جديد. أما الصفحة العربية فقد نُسيت.

```diff
--- help/ar/loans.md
-أعد الكتاب خلال 21 يومًا.
+أعد الكتاب خلال 28 يومًا.
```

```console
$ kazproof group confirm project.toml cause:7ea19e60de7f88ffe0b11e10 --reason "The page was forgotten" --actor kim
cause:7ea19e60de7f88ffe0b11e10  1 finding for translation  en/loans.md changed and a version did not follow

$ kazproof fix applied project.toml cause:7ea19e60de7f88ffe0b11e10 --actor lee
fix:5d9c90e1290ae5be7b7ff936  awaiting_verification  by lee
  en/loans.md changed and a version did not follow
1 place
  help/ar/loans.md  is right now
Somebody who did not write it can verify it now with kazproof fix verify

$ kazproof fix verify project.toml cause:7ea19e60de7f88ffe0b11e10 --reason "I read both pages" --actor ann
fix:5d9c90e1290ae5be7b7ff936  verified
  en/loans.md changed and a version did not follow
1 place
  help/ar/loans.md  is right now
1 finding closed. The check finds the mistake in the former state of every place, and in none now

$ kazproof baseline compare project.toml
Compared the last evaluation with baseline:91c07d35be2246f8a03d61b2 (provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z)

New problems: 0
No longer outstanding: 0
Outstanding in both: 0

$ kazproof baseline freeze project.toml --actor kim
Froze baseline:d84b20f6715a9cce3f0e7a18
label        audit
manifest     e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9e0b9
binding      7
cause        3
claim        19
comparison   5
coverage     5
decision     4
evidence     4
finding      3
occurrence   14
receipt      6
remediation  3
selector     4
snapshot     8
source       3
2 reasons prevent a clean label. Run kazproof baseline verify to see them.

$ kazproof baseline promote project.toml --approver rita --label provisional --until 2035-12-31T00:00:00Z --reason "Release 2, the other seven follow"
baseline:2e6f9b1047cd83a5f1b2906c  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
  open: 5 statements without evidence
  open: 2 statements that agree with a document that decides, not confirmed

$ kazproof baseline list project.toml
2027-07-01T09:00:00Z  audit       baseline:5a1f386ccfcd045bea6e1dca  0 open  7 unknown
2027-07-01T09:00:00Z  provisional baseline:91c07d35be2246f8a03d61b2  0 open  7 unknown
  provisional, superseded, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
2027-07-01T09:00:00Z  audit       baseline:d84b20f6715a9cce3f0e7a18  0 open  7 unknown
2027-07-01T09:00:00Z  provisional baseline:2e6f9b1047cd83a5f1b2906c  0 open  7 unknown
  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
```

يُسحب الإصدار 2. فيعود اعتماد الإصدار 1، ويبقى الاثنان في السجل.

```console
$ kazproof baseline rollback project.toml --reason "Release 2 was taken back" --actor rita
Took back baseline:2e6f9b1047cd83a5f1b2906c, provisional, approved by rita on 2027-07-01
Now counts baseline:91c07d35be2246f8a03d61b2  provisional, current, approved by rita on 2027-07-01, until 2035-12-31T00:00:00Z
```

## 8. مستنداتك أنت

تفعل النافذة ذلك في خمس خطوات، وتبقى المستندات في مكانها: [اختيار المستندات](WINDOW.ar.md#اختيار-المستندات). أما في الطرفية فينشئ هذا الأمر مجلدًا فيه ملف مشروع، فلا تحتاج إلى كتابته بنفسك:

```console
$ kazproof new ../my-check --governing --language en --language ar
Made my-check with a project file and a folder for the documents.

1. Copy the documents to check into ../my-check/documents
   and those that decide what is right into ../my-check/governing
   Those in ar belong into the folder of that name inside. Everything else counts as en
2. Compare what they say:
   kazproof compare ../my-check/project.toml
3. Evaluate it:
   kazproof audit ../my-check/project.toml
4. See the result in your browser:
   kazproof dashboard ../my-check/project.toml --open
```

انسخ المستندات التي تريد فحصها إلى `documents`، والمستندات المرجعية إلى `governing`. إذا لم تكن لديك مستندات مرجعية فاحذف `--governing` من الأمر، وعندئذ تُقارن مستنداتك بعضها ببعض. تبقى الأصول في مكانها، ولا يغيّر KazProof الأصول ولا النسخ. يمكن قراءة النصوص وMarkdown وصفحات الويب و[ملفات PDF وWord وExcel وPowerPoint](FILES.ar.md).

ويمكن أيضًا أن تبقى المستندات في مكانها. يبيّن جزء [المجلدات خارج المشروع](FORMATS.md#folders-outside-of-the-project) الخيارات اللازمة لذلك. ولتجربة شيء دون مستندات خاصة بك أنشئ مكتبة ثانية بالأمر `kazproof new FOLDER --example`.

ضع المستندات العربية في المجلد `ar` داخل كل من المجلدين، لأن KazProof يقرأ الصفحة باللغة الأولى إذا لم يحدد أحد غير ذلك. وهو يلاحظ عدم توافق الحروف ويقول ذلك. وبين لغتين تجد الجمل مقابلها بالكلمات التي يعرفها KazProof. ولا يمكنه أن يعرف أسماء منتجاتك وأشيائك، فاكتبها في قائمة: تبيّن الأسطر الأخيرة من `project.toml` كيف. ويذكر `compare` كم جملة لم تجد شيئًا في اللغة الأخرى.

ثم اكتب الأوامر التي يذكرها. إذا وُجد شيء فتابع من الخطوة 3. الاختلاف بين مستندين اقتراح، ويعدّه `audit` موضعًا يحتاج إلى مراجعة. ويصبح ملاحظة عندما يؤكد شخص الاختلاف.

القيمة `as_of` في `project.toml` هي اللحظة التي أنشأت فيها المجلد، حتى يمكن تكرار النتيجة. في الأيام اللاحقة أضف `--as-of now` إلى `audit` و`watch`، أو غيّر هذه القيمة.

| تريد أن… | اقرأ |
| --- | --- |
| تحدد برامج وإعدادات وشيفرة لتكون أدلة | [منتج يتغير](WALKTHROUGH.ar.md) |
| تفحص موقعًا كما يصل إلى قرائه | [مقارنة موقع](SITES.ar.md) |
| تستورد قائمة تدقيق سابق | [من تدقيق قديم إلى إصدار](BACKLOG.ar.md) |
| تعمل مع آخرين لا يجوز لكل منهم قراءة كل شيء | [العمل في فريق](TEAM.ar.md) |
| تكرر الفحص كل يوم وتحفظه وتستعيده | [متابعة الفحص](OPERATIONS.ar.md) |

## ما لا يقرره هذا

- تجد المقارنة الجمل التي تتحدث عن الشيء نفسه من كلماتها وقيمها. وقد يفوتها زوج من الجمل صيغ بكلمات مختلفة جدًا، وقد تقترح زوجًا يعني شيئًا آخر. لذلك يؤكد إنسان كلًّا منها.
- تعني `supported` أن الدليل المحدد يتفق مع العبارة. ولا تعني أن الدليل صحيح.
- الأسماء بعد `--actor` و`--approver` هي التي تكتبها أنت. لا يستطيع KazProof أن يعرف من يجلس أمام لوحة المفاتيح.
