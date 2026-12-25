# كل الأوامر

[This guide in English](COMMANDS.md)

تذكر هذه الصفحة أوامر KazProof مع كل خياراتها. وهي مكتوبة من البرنامج نفسه، ولذلك تخص هذا الإصدار تمامًا. ويعرض `kazproof COMMAND --help` الشيء نفسه في الطرفية، بالإنجليزية. أما الغرض من الأوامر فتشرحه [الأدلة](README.ar.md).

في السطر الأول من كل أمر يكون ما بين `[…]` اختياريًا، ويمكن تكرار ما بعده `…`. و`CONFIG` هو ملف المشروع، واسمه عادةً `project.toml`. وإذا كان آخر عمود في الجدول فارغًا، يقول المعنى ما الذي يحدث بدون الخيار. وهناك ثلاثة خيارات لها المعنى نفسه في كل مكان، ولا تُشرح مرة أخرى:

| الخيار | معناه |
| --- | --- |
| `--json` | اعرض النتيجة الكاملة بصيغة JSON |
| `--state-dir PATH` | احفظ البيانات في هذا المجلد أو ابحث عنها فيه، بدلًا من مجلد المشروع. ويُكتب المسار كاملًا |
| `--help` | اعرض الأمر مع خياراته، بالإنجليزية |

## المحتويات

- أوامر مفردة: [doctor](#kazproof-doctor)، [verify](#kazproof-verify)، [gate](#kazproof-gate)، [find](#kazproof-find)، [focus](#kazproof-focus)، [impact](#kazproof-impact)، [compare](#kazproof-compare)، [new](#kazproof-new)، [permit](#kazproof-permit)، [init](#kazproof-init)، [snapshot](#kazproof-snapshot)، [sources](#kazproof-sources)، [extract](#kazproof-extract)، [read](#kazproof-read)، [documents](#kazproof-documents)، [statements](#kazproof-statements)، [claims](#kazproof-claims)، [inventory](#kazproof-inventory)، [site](#kazproof-site)، [translations](#kazproof-translations)، [status](#kazproof-status)، [audit](#kazproof-audit)، [watch](#kazproof-watch)، [resume](#kazproof-resume)، [reference](#kazproof-reference)، [next](#kazproof-next)، [inbox](#kazproof-inbox)، [dashboard](#kazproof-dashboard)، [explain](#kazproof-explain)، [report](#kazproof-report)، [uses](#kazproof-uses)، [import](#kazproof-import)، [export](#kazproof-export)، [access](#kazproof-access)، [runs](#kazproof-runs)، [history](#kazproof-history)، [app](#kazproof-app)
- `workspace`: [check](#kazproof-workspace-check)، [status](#kazproof-workspace-status)، [tidy](#kazproof-workspace-tidy)، [rebuild](#kazproof-workspace-rebuild)، [upgrade](#kazproof-workspace-upgrade)، [backup](#kazproof-workspace-backup)، [restore](#kazproof-workspace-restore)، [saved](#kazproof-workspace-saved)، [repair](#kazproof-workspace-repair)، [swap](#kazproof-workspace-swap)
- `connector`: [status](#kazproof-connector-status)، [check](#kazproof-connector-check)
- `review`: [list](#kazproof-review-list)، [search](#kazproof-review-search)، [show](#kazproof-review-show)، [earlier](#kazproof-review-earlier)، [decide](#kazproof-review-decide)، [accept](#kazproof-review-accept)، [dismiss](#kazproof-review-dismiss)، [classify](#kazproof-review-classify)، [link](#kazproof-review-link)، [unlink](#kazproof-review-unlink)، [remove](#kazproof-review-remove)، [triage](#kazproof-review-triage)، [withdraw](#kazproof-review-withdraw)
- `judge`: [next](#kazproof-judge-next)، [record](#kazproof-judge-record)، [status](#kazproof-judge-status)، [answers](#kazproof-judge-answers)، [programs](#kazproof-judge-programs)، [allow](#kazproof-judge-allow)، [forbid](#kazproof-judge-forbid)، [run](#kazproof-judge-run)، [on](#kazproof-judge-on)، [off](#kazproof-judge-off)
- `assist`: [check](#kazproof-assist-check)، [show](#kazproof-assist-show)، [run](#kazproof-assist-run)، [list](#kazproof-assist-list)، [accept](#kazproof-assist-accept)، [dismiss](#kazproof-assist-dismiss)، [usage](#kazproof-assist-usage)
- `trial`: [lock](#kazproof-trial-lock)، [run](#kazproof-trial-run)، [score](#kazproof-trial-score)
- `example`: [list](#kazproof-example-list)، [show](#kazproof-example-show)، [run](#kazproof-example-run)
- `group`: [list](#kazproof-group-list)، [show](#kazproof-group-show)، [confirm](#kazproof-group-confirm)، [join](#kazproof-group-join)، [merge](#kazproof-group-merge)، [split](#kazproof-group-split)، [withdraw](#kazproof-group-withdraw)، [dispute](#kazproof-group-dispute)، [assign](#kazproof-group-assign)
- `fix`: [list](#kazproof-fix-list)، [show](#kazproof-fix-show)، [propose](#kazproof-fix-propose)، [approve](#kazproof-fix-approve)، [reject](#kazproof-fix-reject)، [applied](#kazproof-fix-applied)، [verify](#kazproof-fix-verify)
- `baseline`: [freeze](#kazproof-baseline-freeze)، [verify](#kazproof-baseline-verify)، [compare](#kazproof-baseline-compare)، [list](#kazproof-baseline-list)، [promote](#kazproof-baseline-promote)، [rollback](#kazproof-baseline-rollback)
- `change`: [check](#kazproof-change-check)، [comment](#kazproof-change-comment)
- `settings`: [show](#kazproof-settings-show)، [change](#kazproof-settings-change)، [pairs](#kazproof-settings-pairs)، [languages](#kazproof-settings-languages)
- `agent`: [serve](#kazproof-agent-serve)، [skill](#kazproof-agent-skill)، [projects](#kazproof-agent-projects)، [prompt install](#kazproof-agent-prompt-install)، [prompt work](#kazproof-agent-prompt-work)
- `setup`: [show](#kazproof-setup-show)، [add](#kazproof-setup-add)، [remove](#kazproof-setup-remove)

## kazproof doctor

يفحص مشروعًا محليًا دون قراءة مصادره

```sh
kazproof doctor CONFIG [--json] [--state-dir PATH] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | افحص أيضًا ملف الأذونات هذا، واعرض ما يسمح به | لا شيء |

## kazproof verify

يفحص توافق السجل القديم وبصمات الملفات إن وُجدت

```sh
kazproof verify FOLDER [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد السجل القديم على هذا الجهاز | إلزامي |

## kazproof gate

ينتهي بالرمز 1 إذا كانت في السجل القديم ملاحظات مفتوحة أو مراجعة غير مكتملة

```sh
kazproof gate FOLDER [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد السجل القديم على هذا الجهاز | إلزامي |

## kazproof find

يبحث في العبارات والملاحظات والحقائق

```sh
kazproof find FOLDER QUERY [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد السجل القديم على هذا الجهاز | إلزامي |
| `QUERY` | الرمز أو النص الذي تبحث عنه | إلزامي |

## kazproof focus

يعرض صفحة، أو أول صفحة قُرئ بعضها فقط

```sh
kazproof focus FOLDER [DOC] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد السجل القديم على هذا الجهاز | إلزامي |
| `DOC` | الصفحة التي تُعرض. الافتراضي هو أول صفحة قُرئ بعضها فقط |  |

## kazproof impact

يعرض ما تؤثر فيه المصادر المتغيرة، أو يرتب في سجل قديم ما قد يحتاج إلى مراجعة لمسارات تذكرها

```sh
kazproof impact FOLDER [--json] [--change PATH…] [--lines PATH:START,COUNT…] [--related-limit RELATED_LIMIT] [--as-of TIME] [--no-snapshot] [--permissions FILE] [--keep-nothing] [--limit N] [--full] [--state-dir PATH]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد السجل القديم على هذا الجهاز، أو ملف المشروع | إلزامي |
| `--change` | للسجل القديم: ملف تغيّر، ويمكن تكراره | لا شيء |
| `--lines` | للسجل القديم: الأسطر المتغيرة من الملف السابق، والعدد 0 يعني إضافة، ويمكن تكراره | لا شيء |
| `--related-limit` | للسجل القديم: أكثر عدد من الرموز ذات الصلة في العرض النصي | `5` |
| `--as-of` | للمشروع: وقت التقييم بتوقيت UTC، أو `now` | لا شيء |
| `--no-snapshot` | للمشروع: قارن النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--keep-nothing` | للمشروع: لا تحتفظ حتى بالنسخ المقروءة الجديدة | متوقف |
| `--limit` | للمشروع: أول N من البنود فقط في كل قائمة، والأشد خطورة أولًا، وكم يوجد غيرها | لا شيء |
| `--full` | للمشروع: افحص كل شيء من جديد | متوقف |

## kazproof compare

يقارن المستندات المرجعية بالصفحات التي تسري عليها، أو يقارن ملفين بترميز UTF-8 ليجد تغيّر الأسطر والأرقام

```sh
kazproof compare LEFT [RIGHT] [--json] [--rule RULE] [--relation VALUE…] [--no-snapshot] [--permissions FILE] [--state-dir PATH] [--as-of TIME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `LEFT` | ملف المشروع، أو أول الملفين | إلزامي |
| `RIGHT` | الملف الثاني. اتركه مع مشروع | لا شيء |
| `--rule` | للمشروع: هذه القاعدة فقط | لا شيء |
| `--relation` | للمشروع: اعرض هذا النوع، ويمكن تكراره. الافتراضي هو كل ما يحتاج إلى إنسان. القيم المسموح بها: `conflict`، `outdated`، `disagreement`، `stale`، `upcoming`، `unclear`، `qualifier`، `basis`، `missing`، `extra`، `order`، `agrees`، `same` |  |
| `--no-snapshot` | للمشروع: قارن النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof new

ينشئ مجلدًا فيه ملف مشروع لأول فحص

```sh
kazproof new FOLDER [--json] [--governing] [--documents PATH…] [--decided-by PATH…] [--exclude PATH…] [--permissions FILE] [--language TAG…] [--pairs VALUE] [--name NAME] [--example] [--dry-run] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد غير موجود بعد | إلزامي |
| `--governing` | مجلد آخر للمستندات المرجعية، مثل سياسة | متوقف |
| `--documents` | مجلد فيه مستندات تُفحص ويبقى حيث هو، ويمكن تكراره. اكتب `ar=PATH` إذا كان كل ما فيه بهذه اللغة | لا شيء |
| `--decided-by` | مثل ذلك لمجلد فيه مستندات مرجعية، مثل سياسة، ويمكن تكراره | لا شيء |
| `--exclude` | اترك هذا المجلد داخل أحدها، مثل أرشيف أو مسودات، ويمكن تكراره | لا شيء |
| `--permissions` | ملف أذونات جديد خارج المشروع، يقول أين توجد مجلدات `--documents` و`--decided-by`. وتحتاج إليه الأوامر اللاحقة | لا شيء |
| `--language` | لغة المستندات مثل `en` أو `ar`، واللغة الرئيسية أولًا، ويمكن تكراره | لا شيء |
| `--pairs` | تقارن `yes` الصفحات بلغتين التي تدل أسماؤها على أنها متقابلة، وتقول `no` إنه لا توجد صفحات كهذه. وبدون هذا الخيار يعرض `--dry-run` أيها كذلك، ولا يُقارن شيء منها. القيم المسموح بها: `yes`، `no` | لا شيء |
| `--name` | اسم المشروع، وإلا يُصنع من اسم المجلد | لا شيء |
| `--example` | املأ المجلد بمكتبة من نسج الخيال، لتجرّب كل شيء دون مستندات من عندك | متوقف |
| `--dry-run` | افحص كل شيء وقل ما الذي سيُنشأ، دون كتابة | متوقف |
| `--actor` | الاسم المسجّل في السجل | `operator` |

## kazproof permit

يحدد في ملف أذونات أين توجد المصادر التي خارج المشروع

```sh
kazproof permit CONFIG --permissions FILE [--state-dir PATH] [--json] [--folder SOURCE=PATH…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--folder` | مجلد مصدر فيه `elsewhere = true`، ويمكن تكراره | لا شيء |
| `--permissions` | ملف الأذونات. يُنشأ إذا كان جديدًا، وفي ملف موجود يبقى كل ما عدا ذلك كما هو. ويوجد الملف خارج المشروع | إلزامي |

## kazproof init

ينشئ البيانات المحفوظة على هذا الجهاز أو يؤكد وجودها، دون قراءة المصادر

```sh
kazproof init CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--aside] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--aside` | ابدأ من جديد مع أن هناك بيانات محفوظة، إذا لم يعد يمكن فعل شيء بها. وتبقى محفوظة بجانب الجديدة | متوقف |
| `--actor` | الاسم المسجّل في السجل | `operator` |

## kazproof workspace check

يفحص السجل والإشارات والمحتوى

```sh
kazproof workspace check CONFIG [--state-dir PATH] [--json] [--saved COPY]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--saved` | نسخة احتياطية أقدم. ويجب أن يتابع السجل من حيث تنتهي | لا شيء |

## kazproof workspace status

يقول بأي صيغة البيانات المحفوظة، وما حجمها، وما الذي يمكن إزالته. ولنتيجة آخر فحص استخدم `kazproof status`

```sh
kazproof workspace status CONFIG [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof workspace tidy

يزيل حالات سابقة أو قواعد بيانات قديمة أو نسخًا معدة لآخرين أو مجلدات لم تكتمل، بالأسماء التي يذكرها `status`

```sh
kazproof workspace tidy CONFIG [NAME…] [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `NAME` | ما الذي يُزال، اسم واحد على الأقل | لا شيء |

## kazproof workspace rebuild

يكتب الفهارس من السجل من جديد

```sh
kazproof workspace rebuild CONFIG [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof workspace upgrade

يحوّل صيغة البيانات المحفوظة بعد نسخ احتياطي

```sh
kazproof workspace upgrade CONFIG [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof workspace backup

يكتب نسخة مفحوصة في مجلد جديد

```sh
kazproof workspace backup CONFIG TARGET [--state-dir PATH] [--json] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `TARGET` | مجلد جديد للنسخة | إلزامي |
| `--permissions` | يقول أين توجد المجلدات التي خارج المشروع، حتى لا يُكتب شيء بين مستنداتها. ويوجد الملف خارج المشروع | لا شيء |

## kazproof workspace restore

يعيد بيانات غير موجودة من نسخة احتياطية

```sh
kazproof workspace restore CONFIG SOURCE [--state-dir PATH] [--json] [--aside]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `SOURCE` | مجلد نسخة احتياطية | إلزامي |
| `--aside` | ضع النسخة الاحتياطية مكان الحالة الحاضرة، وتبقى الحاضرة محفوظة بجانبها. وبدون هذا الخيار لا تحل الاستعادة محل شيء | متوقف |

## kazproof workspace saved

يقول ما الذي في نسخة احتياطية، وهل هي كاملة، وما الذي جاء هنا بعدها

```sh
kazproof workspace saved CONFIG SOURCE [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `SOURCE` | مجلد نسخة احتياطية | إلزامي |

## kazproof workspace repair

يعيد من نسخة احتياطية محتوى غير موجود أو متغيرًا. ولا يمسّ السجل

```sh
kazproof workspace repair CONFIG SOURCE [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `SOURCE` | مجلد نسخة احتياطية | إلزامي |

## kazproof workspace swap

يعيد حالة سابقة أُخرجت من مكانها لتحل أخرى محلها، ويحفظ الحاضرة بالطريقة نفسها

```sh
kazproof workspace swap CONFIG NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `NAME` | اسم الحالة السابقة، كما يذكرها status | إلزامي |

## kazproof snapshot

يقرأ المصادر المذكورة في المشروع ويحفظ نسخًا مقروءة لا تتغير

```sh
kazproof snapshot CONFIG [--state-dir PATH] [--json] [--source ID…] [--full] [--retry] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--source` | هذا المصدر فقط، ويمكن تكراره | لا شيء |
| `--full` | للأنظمة الأخرى: اطلب قائمة كل المستندات من جديد، مع أن التغييرات تكفي | متوقف |
| `--retry` | للمواقع المنشورة: اطلب فقط الصفحات التي لم تحصل عليها القراءة الأخيرة، واحتفظ بالأخرى | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof sources

يعرض كل مصدر جملةً، مع أحدث نسخة مقروءة منه وما ينقصها. ولملفات مفردة وما آلت إليه استخدم `kazproof documents`

```sh
kazproof sources CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--source ID…] [--entries]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--source` | هذا المصدر فقط، ويمكن تكراره | لا شيء |
| `--entries` | مع `--json`: كل ملف كما قُرئ، وكل مسار تُرك، وكل نقص. وما قُرئ من ملف يقوله kazproof documents | متوقف |

## kazproof connector status

يعرض إلى أين يُعرف كل نطاق، دون سؤال النظام الآخر

```sh
kazproof connector status CONFIG [--state-dir PATH] [--json] [--source ID…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--source` | هذا المصدر فقط، ويمكن تكراره | لا شيء |

## kazproof connector check

يجرّب بطلبات حقيقية هل يلتزم الموصل بالقواعد التي تعتمد عليها القراءة. ولا يُسجَّل شيء

```sh
kazproof connector check CONFIG SOURCE [--state-dir PATH] [--json] [--permissions FILE] [--scope NAME…] [--limit N] [--pages N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `SOURCE` | مصدر في المشروع نوعه `feed` | إلزامي |
| `--permissions` | يحدد البرنامج الذي يجوز سؤاله. ويوجد الملف خارج المشروع | لا شيء |
| `--scope` | جرّب هذا النطاق فقط، ويمكن تكراره | لا شيء |
| `--limit` | كم مستندًا يُطلب في صفحة واحدة | `500` |
| `--pages` | أكثر عدد من صفحات قائمة واحدة، والقائمة الأطول لا تُجرَّب إلى نهايتها | `200` |

## kazproof extract

يستخرج العبارات من الصفحات، ويُبقي الأدلة والقرارات السابقة

```sh
kazproof extract CONFIG [--state-dir PATH] [--json] [--source ID…] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--source` | اقرأ هذا المصدر، ويمكن تكراره. الافتراضي هو كل مصادر النشر والترجمة والالتزام |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof read

يعرض ما قُرئ من ملف، مع موضع كل جزء وما ينقص

```sh
kazproof read CONFIG SOURCE PATH [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--limit N] [--skip N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `SOURCE` | مصدر في المشروع | إلزامي |
| `PATH` | مسار الملف داخل المصدر | إلزامي |
| `--limit` | عدد الأجزاء المعروضة، وبدون هذا الخيار 200 | `200` |
| `--skip` | عدد الأجزاء المتروكة قبلها | `0` |

## kazproof documents

يعرض ملفات مفردة وما آل إليه كل منها: قُرئ، أو قُرئ بعضه، أو رُفض مع السبب، أو تغيّر منذ ذلك الحين. وللنسخ المقروءة من مصادر كاملة استخدم `kazproof sources`

```sh
kazproof documents CONFIG [--state-dir PATH] [--json] [--state VALUE…] [--source ID] [--path PAGE] [--find TEXT] [--limit N] [--skip N] [--permissions FILE] [--now]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--state` | الملفات التي لها هذه الحالة فقط، ويمكن تكراره. وتعني `open` أن شيئًا ينتظر إنسانًا هناك. الافتراضي هو كل المستندات. القيم المسموح بها: `refused`، `partly`، `unknown`، `missing`، `picture`، `empty`، `waiting`، `read`، `other`، `left-out`، `changed`، `open` |  |
| `--source` | هذا المصدر فقط | لا شيء |
| `--path` | هذا الملف فقط، أو كل ملف تحت هذا المجلد | لا شيء |
| `--find` | الملفات التي في مسارها هذه الكلمات فقط. ولا تؤثر حالة الحروف ولا حركات التشكيل ولا أشكال الحرف | لا شيء |
| `--limit` | اعرض هذا العدد من الصفوف على الأكثر، من 1 إلى 500. الافتراضي هو 50 | `50` |
| `--skip` | عدد الصفوف المتروكة قبلها | `0` |
| `--permissions` | مع `--now`: يحدد المجلدات خارج المشروع التي يجوز النظر فيها. ويوجد الملف خارج المشروع | لا شيء |
| `--now` | انظر أيضًا في الملفات كما هي الآن، وقل أيها يختلف عن آخر نسخة مقروءة. ولا يُحفظ شيء | متوقف |

## kazproof statements

يعرض العبارات المسجّلة من صفحة أو مصدر مع معناها، وما ينتظر إنسانًا هناك

```sh
kazproof statements CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--source ID] [--path PAGE] [--disposition VALUE] [--lacking VALUE] [--find TEXT] [--limit N] [--skip N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--source` | العبارات في هذا المصدر فقط | لا شيء |
| `--path` | العبارات في هذه الصفحة فقط، أو في كل صفحة تحت هذا المجلد | لا شيء |
| `--disposition` | العبارات من هذا النوع فقط. القيم المسموح بها: `checkable`، `procedure`، `narrative`، `example`، `unclassified` | لا شيء |
| `--lacking` | العبارات التي جعلت آخر فحص غير مكتمل فقط. `evidence`: تحتاج إلى أدلة، ولم يُعثر على ما يتحدث عنها. `agrees`: يقول مستند مرجعي الشيء نفسه، ولم يؤكد ذلك أحد. `proof`: لا تكفي أدلتها. القيم المسموح بها: `evidence`، `proof`، `agrees` | لا شيء |
| `--find` | العبارات التي فيها هذه الكلمات فقط. ولا تؤثر حالة الحروف ولا حركات التشكيل ولا أشكال الحرف | لا شيء |
| `--limit` | اعرض هذا العدد من الصفوف على الأكثر، من 1 إلى 500. الافتراضي هو كلها |  |
| `--skip` | عدد الصفوف المتروكة قبلها | `0` |

## kazproof claims

يسجّل عبارات مكتوبة باليد ومحددات أدلتها ومواضعها

```sh
kazproof claims CONFIG CLAIMS [--state-dir PATH] [--json] [--name NAME] [--dry-run] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `CLAIMS` | ملف TOML فيه العبارات والمحددات | إلزامي |
| `--name` | اسم الأصل، والافتراضي هو اسم الملف بدون امتداده |  |
| `--dry-run` | افحص الملف دون كتابة | متوقف |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof inventory

يعرض الأوامر والخيارات العامة وأسماء قوائم الأسماء التي لا يصفها أي مستند

```sh
kazproof inventory CONFIG [--state-dir PATH] [--json] [--status VALUE…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--status` | اعرض الأسماء التي لها هذه الحالة، ويمكن تكراره. القيم المسموح بها: `undocumented`، `example`، `elsewhere`، `documented`، `internal`، `hidden` | لا شيء |
| `--no-snapshot` | استخدم النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof site

يقارن الصفحات المكتوبة بموقع مقروء

```sh
kazproof site CONFIG [--state-dir PATH] [--json] [--site ID…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--site` | قارن هذا الموقع فقط، ويمكن تكراره | لا شيء |
| `--no-snapshot` | استخدم النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof translations

يقارن الصفحات ونصوص البرامج بنسخها بلغات أخرى

```sh
kazproof translations CONFIG [--state-dir PATH] [--json] [--translation ID…] [--language TAG…] [--no-snapshot] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--translation` | قارن هذه الترجمة فقط، ويمكن تكراره | لا شيء |
| `--language` | قارن النسخ بهذه اللغة فقط، ويمكن تكراره | لا شيء |
| `--no-snapshot` | استخدم النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof status

يقول متى أُجري آخر فحص، وما الذي ينتظر، وما الذي تغيّر منذ الفحص الذي قبله، وما الذي لم يُقرأ، وما العمل التالي. وللبيانات المحفوظة نفسها استخدم `kazproof workspace status`

```sh
kazproof status CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--now]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | مع `--now`: يحدد المجلدات خارج المشروع التي يجوز النظر فيها. ويوجد الملف خارج المشروع | لا شيء |
| `--now` | انظر أيضًا في الملفات كما هي الآن، وقل أيها يختلف عن آخر نسخة مقروءة. ولا يُحفظ شيء | متوقف |

## kazproof audit

يقرأ المصادر، ويقيّم كل عبارة مرتبطة بأدلة، ويسجّل القرارات

```sh
kazproof audit CONFIG [--state-dir PATH] [--json] [--no-snapshot] [--permissions FILE] [--as-of TIME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--no-snapshot` | قيّم النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof watch

يقرأ المصادر مرة واحدة، ويفحص من جديد ما تغيّر، ويسجّل النتيجة

```sh
kazproof watch CONFIG [--state-dir PATH] [--json] [--no-snapshot] [--permissions FILE] [--full] [--as-of TIME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--no-snapshot` | قارن النسخ المقروءة الموجودة من قبل | متوقف |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `--full` | افحص كل شيء من جديد، ولا تذكر مع ذلك إلا الاختلافات | متوقف |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof resume

يتابع أمر `audit` أو `watch` توقف قبل نهايته

```sh
kazproof resume CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof review list

يعرض العبارات التي تنتظر إنسانًا

```sh
kazproof review list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |

## kazproof review search

يبحث عن أعمال المراجعة بنوعها أو حالتها أو مستندها أو لغتها أو كلماتها

```sh
kazproof review search CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--kind VALUE…] [--state VALUE…] [--severity VALUE…] [--owner VALUE…] [--source ID…] [--document SOURCE/PATH…] [--language TAG…] [--judged VALUE…] [--text WORDS] [--skip N] [--limit N] [--around ID]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--kind` | هذا النوع فقط، ويمكن تكراره. والملاحظة `finding` هي عبارة تخالفها أدلتها. القيم المسموح بها: `finding`، `recheck`، `undecided`، `comparison`، `uncertain`، `unclassified`، `decided`، `conflict`، `outdated`، `disagreement`، `stale`، `upcoming`، `unclear`، `qualifier`، `basis`، `missing`، `extra`، `order` | لا شيء |
| `--state` | ما هو في هذه الحالة فقط، ويمكن تكراره. الافتراضي هو ما ينتظر. القيم المسموح بها: `waiting`، `confirmed`، `corrected`، `deferred`، `accepted`، `answered`، `uncompared`، `closed`، `all` |  |
| `--severity` | الملاحظات التي لها هذه الخطورة فقط، ويمكن تكراره. القيم المسموح بها: `Critical`، `High`، `Medium`، `Low` | لا شيء |
| `--owner` | الملاحظات التي على هذه الجهة أن تتصرف فيها فقط، ويمكن تكراره. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` | لا شيء |
| `--source` | ما يخص هذا المصدر فقط، ويمكن تكراره | لا شيء |
| `--document` | ما يخص هذا المستند فقط، في أي من الجانبين، ويمكن تكراره | لا شيء |
| `--language` | العبارات بهذه اللغة فقط، ويمكن تكراره | لا شيء |
| `--judged` | هذا فقط، ويمكن تكراره، في كل حالة. `waiting`: لم تنظر إلا القواعد. `ai`: قاله الذكاء الاصطناعي. `disagree`: قال عكس ما قالته القواعد. `nothing`: لم يجد ما يحسمه. `person`: قاله إنسان. القيم المسموح بها: `waiting`، `ai`، `disagree`، `nothing`، `person` | لا شيء |
| `--text` | ما فيه كل هذه الكلمات فقط، في العبارات أو المواضع أو الأسباب | لا شيء |
| `--skip` | اترك أول البنود | `0` |
| `--limit` | كم بندًا يُعرض، حتى 200 | `20` |
| `--around` | قل أيضًا أين يقع هذا البند، وأي البنود قبله وبعده | لا شيء |

## kazproof review show

يعرض عمل مراجعة واحدًا مع الجانبين والسبب والإجابات الممكنة وسجله

```sh
kazproof review show CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `ID` | ملاحظة أو مقارنة أو قرار أو عبارة أو سؤال أُعيد فتحه، بالاسم الذي يذكره review search وnext | إلزامي |
| `--actor` | من الذي سيجيب. وتحتاج بعض الإجابات إلى شخص غير الذي أجاب من قبل | `operator` |

## kazproof review earlier

يعرض ملاحظات تدقيق سابق بأرقامها هي، مع ما آلت إليه جملة كل منها

```sh
kazproof review earlier CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--audit NAME] [--became VALUE…] [--answer VALUE…] [--text WORDS] [--skip N] [--limit N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--audit` | ملاحظات هذا التدقيق السابق فقط | لا شيء |
| `--became` | هذه فقط، ويمكن تكراره. `stands`: ما زالت الجملة موجودة. `changed`: ليست في الصفحة الآن. `gone`: الصفحة غير موجودة. `unread`: لا يستطيع أحد أن يعرف. القيم المسموح بها: `stands`، `unread`، `changed`، `gone` | لا شيء |
| `--answer` | هذه فقط، ويمكن تكراره، حسب ما يقوله الذكاء الاصطناعي أو إنسان عن جملة اليوم. `wrong`: هي خطأ. `unsure`: لا تدل المستندات على ذلك. `right`: ليست خطأ. `nobody`: لم يقيّمها أحد. القيم المسموح بها: `wrong`، `unsure`، `right`، `nobody` | لا شيء |
| `--text` | ما فيه كل هذه الكلمات فقط، مثل رقم قديم | لا شيء |
| `--skip` | اترك أول البنود | `0` |
| `--limit` | كم بندًا يُعرض، حتى 500 | `50` |

## kazproof review decide

يسجّل قرارًا عن الأدلة الحالية لعبارة أو لأحد مواضعها

```sh
kazproof review decide CONFIG ID --verdict VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--question VALUE] [--as-of TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | عبارة أو موضع أو قرار أو ملاحظة. والملاحظة عن صفحتين تجيب عن اختلافها فقط | إلزامي |
| `--verdict` | ما الذي تقوله الأدلة عن العبارة. وتعني `no_claim` أنه لا شيء فيها يمكن أن يكون صوابًا أو خطأ. القيم المسموح بها: `supported`، `contradicted`، `insufficient`، `conflict`، `partial`، `no_claim` | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--question` | أي سؤال تجيب عنه، ويلزم إذا كانت عدة أسئلة مفتوحة. القيم المسموح بها: `behavior`، `obligation`، `publication`، `measurement`، `translation` | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review accept

يؤكد أن عبارتين عن الموضوع نفسه، فتكون المرجعية هي التي تحسم من ذلك الحين

```sh
kazproof review accept CONFIG [ID…] --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--relation VALUE…] [--rule RULE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | مقارنة | لا شيء |
| `--relation` | كل المقارنات المفتوحة من هذا النوع، ويمكن تكراره. القيم المسموح بها: `same`، `agrees`، `conflict`، `outdated`، `upcoming`، `unclear`، `qualifier` | لا شيء |
| `--rule` | مع `--relation`، المقارنات التابعة لهذه القاعدة فقط | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review dismiss

يضع اختلافًا بين مستندات جانبًا إلى أن تتغير إحدى عبارتيه

```sh
kazproof review dismiss CONFIG [ID…] --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--relation VALUE…] [--rule RULE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | مقارنة | لا شيء |
| `--relation` | كل المقارنات المفتوحة من هذا النوع، ويمكن تكراره. القيم المسموح بها: `conflict`، `outdated`، `disagreement`، `stale`، `upcoming`، `unclear`، `qualifier`، `basis`، `missing`، `extra`، `order`، `agrees`، `same` | لا شيء |
| `--rule` | مع `--relation`، المقارنات التابعة لهذه القاعدة فقط | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review classify

يقول هل تحتاج عبارة إلى أدلة، مثلًا بعد قراءة تركت ذلك مفتوحًا

```sh
kazproof review classify CONFIG ID… --as VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | عبارة أو موضع | إلزامي |
| `--as` | العبارات `checkable` تحتاج إلى أدلة، والأخرى لا تحتاج إليها. القيم المسموح بها: `checkable`، `procedure`، `narrative`، `example` | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review link

يقول أي أدلة تجيب عن سؤال عن عبارات

```sh
kazproof review link CONFIG ID… --source ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--path PATH] [--key KEY | --symbol NAME | --run NAME | --lines FIRST-LAST | --quote TEXT | --option COMMAND] [--at PLACE] [--limit VALUE] [--question VALUE] [--context]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | عبارة أو موضع، أو ملاحظة أو سبب لكل عباراتهما | إلزامي |
| `--source` | المصدر الذي فيه الأدلة | إلزامي |
| `--path` | ملف في ذلك المصدر | لا شيء |
| `--key` | مفتاح في ملف منظَّم، مثل `limits.rows` | لا شيء |
| `--symbol` | دالة أو صنف أو ثابت في ملف Python | لا شيء |
| `--run` | اختبار أو قياس مسجّل في ملف نتائج | لا شيء |
| `--lines` | أسطر الملف، مثل `12-14` | لا شيء |
| `--quote` | نص في الملف كما هو | لا شيء |
| `--option` | أمر أو خيار في برنامج، مثل `'records export --days'` | لا شيء |
| `--at` | مع `--quote`: أين توجد الكلمات، بالاسم الذي يعطيه kazproof read للموضع، إذا وردت الكلمات نفسها في الملف في عدة مواضع. وهذه أيضًا هي الطريقة لملفات Word وPDF التي ليست فيها أسطر | لا شيء |
| `--limit` | ما نوع قيمة `--key` أو `--symbol`، إذا لم يقل اسمها ذلك. القيم المسموح بها: `maximum`، `minimum` | لا شيء |
| `--question` | أي سؤال تجيب عنه الأدلة. القيم المسموح بها: `behavior`، `obligation`، `publication`، `measurement` | `behavior` |
| `--context` | اعرضه على من يراجع، لكن لا تحسم به | متوقف |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review unlink

يقول إن أدلة مرتبطة لا تجيب عن السؤال

```sh
kazproof review unlink CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--question VALUE] [--selector ID]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | عبارة أو موضع | إلزامي |
| `--question` | أدلة هذا السؤال فقط. القيم المسموح بها: `behavior`، `obligation`، `publication`، `measurement` | لا شيء |
| `--selector` | هذا الدليل فقط، كما يعرضه kazproof explain | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review remove

يؤكد أن عبارة لم يعد يُعثر عليها حُذفت عن قصد

```sh
kazproof review remove CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | عبارة أو موضع | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يؤكد ذلك | إلزامي |

## kazproof review triage

يقرر من يتصرف في ملاحظة، وما خطورتها، وهل يمكن أن تنتظر

```sh
kazproof review triage CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…] [--status VALUE] [--owner VALUE] [--severity VALUE] [--impact TEXT] [--until TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | ملاحظة، أو سبب لكل ملاحظاته | إلزامي |
| `--status` | العمل المؤجل يبقى مفتوحًا، والملاحظة المقبولة استثناء. القيم المسموح بها: `open`، `triaged`، `deferred`، `accepted` | لا شيء |
| `--owner` | من عليه أن يتصرف. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` | لا شيء |
| `--severity` | ما خطورة الخطأ. القيم المسموح بها: `Critical`، `High`، `Medium`، `Low` | لا شيء |
| `--impact` | ما أثر الخطأ على القراء | لا شيء |
| `--until` | متى تُفتح من جديد ملاحظة مقبولة أو مؤجلة، ويلزم للمقبولة | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof review withdraw

يقول إن ملاحظة كانت خطأ، بعد أن نظر شخص آخر في أدلتها باستخدام `review decide`

```sh
kazproof review withdraw CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--permissions FILE] [--seen ID@REVISION…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--seen` | ما الذي نظرت فيه، بالاسم الذي يذكره review show، ويمكن تكراره. وإذا غيّره أحد منذ ذلك الحين، أو حدد أدلة أخرى لعبارة منه، لا يُسجَّل شيء | لا شيء |
| `ID` | ملاحظة، أو سبب لكل ملاحظاته | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof judge next

يعطي الحزمة التالية: صفحة واحدة مع نسخها بلغات أخرى، وما يحسمها، وجملها في قائمة مرقّمة، والصفحة الأشد خطورة أولًا

```sh
kazproof judge next CONFIG [--state-dir PATH] [--json] [--share K/N] [--brief] [--seen MARK] [--output FILE] [--page SOURCE/PATH] [--with SOURCE/PATH…] [--items] [--limit N] [--kind VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--share` | صفحات الجزء K من N أجزاء فقط، مثل `2/4`، لعدة وكلاء يعملون في وقت واحد. وتبقى الأجزاء كما هي بينما يعمل الآخرون | لا شيء |
| `--brief` | بدون التعليمات، لوكيل قرأها من قبل | متوقف |
| `--seen` | اترك المستندات المرجعية إذا كانت ما زالت لها هذه العلامة. وتذكرها الحزمة السابقة | لا شيء |
| `--output` | اكتب الحزمة في هذا الملف بدلًا من عرضها، لبرنامج يقطع النصوص الطويلة. ولا يحل إلا محل ملف فيه حزمة سابقة | لا شيء |
| `--page` | هذه الصفحة فقط، أيًّا كانت التي ترد أولًا | لا شيء |
| `--with` | مع `--page`: هذه الملفات من `ALL FILES` كاملة بدلًا من التي اختارها KazProof، حتى 12 ملفًا | لا شيء |
| `--items` | للبرامج: كائن واحد لكل سؤال مع كل ما يخصه، بدلًا من الصفحة في نص واحد | متوقف |
| `--limit` | للبرامج: عدد الأسئلة في حزمة واحدة، حتى 50. الافتراضي هو 15 |  |
| `--kind` | هذا النوع فقط. `contradiction`: تقول القواعد إنه خطأ. `pair`: يختلف نصان. `open`: لم تستطع أي قاعدة أن تحسمه. `unlinked`: لم يُعثر على ما يحسمه. `agreement`: تقول القواعد إنه صحيح. `across`: أي الجمل التي لم تُحسم يناقض بعضها بعضًا، بعد كل ما عدا ذلك. القيم المسموح بها: `contradiction`، `pair`، `open`، `unlinked`، `agreement`، `across` | لا شيء |

## kazproof judge record

يفحص إجابات وكيل ويحفظ منها ما يجتاز الفحص. وتكرار ملف لا يغيّر شيئًا

```sh
kazproof judge record CONFIG [FILE] [--state-dir PATH] [--json] [--answers JSON] [--agent NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `FILE` | ملف فيه الإجابة عن الصفحة بصيغة JSON، أو فيه كائن لكل سؤال. وتقرأ `-` الدخل القياسي | لا شيء |
| `--answers` | الإجابات نفسها بدلًا من ملف | لا شيء |
| `--agent` | اسم الوكيل والنموذج الذي قيّم، من أجل السجل | `ai` |

## kazproof judge status

يقول ما الذي قُيّم ومن قيّمه، وما الذي ينتظر، وما الذي رُفض، وأين يقول إنسان أو تقول القواعد غير ذلك

```sh
kazproof judge status CONFIG [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof judge answers

يعرض ما قاله الذكاء الاصطناعي حسب السبب، والأشد خطورة أولًا، مع الجملة والدليل وما قالته القواعد

```sh
kazproof judge answers CONFIG [--state-dir PATH] [--json] [--which VALUE] [--skip N] [--limit N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--which` | الإجابات من هذا النوع فقط. وتعني `disagree` أن القواعد قالت العكس، وتعني `overruled` أن إنسانًا قال غير ذلك. الافتراضي هو `wrong`. القيم المسموح بها: `wrong`، `true`، `unrelated`، `noclaim`، `nothing`، `partial`، `disagree`، `overruled` | `wrong` |
| `--skip` | عدد الأسباب قبل هذا الجزء من القائمة | `0` |
| `--limit` | عدد الأسباب في هذا الجزء، حتى 100. الافتراضي هو 20 | `20` |

## kazproof judge programs

يعرض برامج الذكاء الاصطناعي على هذا الجهاز التي تستطيع التقييم. ولا يُرسل شيء

```sh
kazproof judge programs [--json]
```

## kazproof judge allow

يأذن لبرنامج ذكاء اصطناعي على هذا الجهاز بتقييم هذا المشروع، ويحدد ما يجوز له أن يراه وكم يجوز له أن يستهلك. ولا يُرسل شيء بعد

```sh
kazproof judge allow CONFIG --program VALUE --actor NAME [--state-dir PATH] [--json] [--model NAME] [--effort VALUE] [--requests N] [--until DATE] [--source NAME…] [--hide WORD…] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--program` | البرنامج، بالاسم الذي يذكره kazproof judge programs. القيم المسموح بها: `claude`، `grok`، `opencode`، `codex`، `gemini` | إلزامي |
| `--model` | النموذج. الافتراضي هو أول نموذج يذكره kazproof judge programs |  |
| `--effort` | كم يطيل النموذج التفكير. والأكثر يستغرق وقتًا أطول ويستهلك من اشتراكك أكثر. القيم المسموح بها: `low`، `medium`، `high`، `xhigh`، `max` | لا شيء |
| `--requests` | أكثر عدد من الطلبات من الآن. وفي كل طلب صفحة واحدة. وقد تحتاج صفحة لها شيفرة إلى طلبين، وتأخذ الصفحة التي رُفضت فيها إجابة طلبًا آخر. الافتراضي هو 200 | `200` |
| `--until` | آخر يوم، مثل `2027-08-31`. الافتراضي هو بعد 90 يومًا من الآن |  |
| `--source` | مصدر يجوز له أن يراه، ويمكن تكراره. الافتراضي هو كل مصادر المشروع |  |
| `--hide` | اسم لا يجوز أن يقرأه أحد في الخارج، ويمكن تكراره. ويُحذف من كل نص | لا شيء |
| `--permissions` | ملف الأذونات الذي يُكتب. الافتراضي هو الملف الذي تستخدمه النافذة لهذا المشروع. ويبقى كل ما عدا ذلك فيه كما هو. ويوجد الملف خارج المشروع |  |
| `--actor` | الشخص الذي يأذن بذلك | إلزامي |

## kazproof judge forbid

يسحب إذن برنامج كهذا. ويبقى محفوظًا ما قيّمه

```sh
kazproof judge forbid CONFIG --program VALUE [--state-dir PATH] [--json] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--program` | البرنامج. القيم المسموح بها: `claude`، `grok`، `opencode`، `codex`، `gemini` | إلزامي |
| `--permissions` | ملف الأذونات الذي يُغيَّر. الافتراضي هو الملف الذي تستخدمه النافذة لهذا المشروع. ويوجد الملف خارج المشروع |  |

## kazproof judge run

يجعل نموذجًا مأذونًا له يقيّم. ويحصل على الصفحات نفسها، وتمر إجاباته بالفحوص نفسها

```sh
kazproof judge run CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--limit N] [--jobs N] [--kind VALUE] [--dry-run] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يحدد النماذج التي يجوز سؤالها، وما يجوز لها أن تراه، وما يجوز لها أن تستهلكه. ويوجد الملف خارج المشروع | لا شيء |
| `--provider` | أي النماذج المأذون لها، إذا كانت عدة | لا شيء |
| `--limit` | أكثر ما يُرسل من صفحات في هذا التشغيل. وقد تحتاج صفحة لها شيفرة إلى طلبين، وتأخذ الصفحة التي رُفضت فيها إجابة طلبًا آخر، والطلب الأخير يقارن كل الصفحات. الافتراضي هو 100 | `100` |
| `--jobs` | عدد الطلبات في وقت واحد، حتى 16. وتسري حدود الإذن عليها كلها معًا. الافتراضي هو 4 | `4` |
| `--kind` | هذا النوع فقط. القيم المسموح بها: `contradiction`، `pair`، `open`، `unlinked`، `agreement`، `across` | لا شيء |
| `--dry-run` | اعرض كلمة بكلمة ما الذي سيُرسل. ولا يُرسل شيء | متوقف |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof judge on

يفعّل التقييم بالذكاء الاصطناعي بعد القواعد. وتسري إجاباته السابقة من جديد، ما دام لم يتغير شيء منذ ذلك الحين

```sh
kazproof judge on CONFIG [--state-dir PATH] [--json] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--actor` | من يغيّر ذلك، من أجل السجل | `operator` |

## kazproof judge off

يجعل القواعد والناس يقررون وحدهم. وتبقى إجابات الذكاء الاصطناعي محفوظة ولا تعود سارية

```sh
kazproof judge off CONFIG [--state-dir PATH] [--json] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--actor` | من يغيّر ذلك، من أجل السجل | `operator` |

## kazproof assist check

يسأل سؤالًا واحدًا عن منتج من نسج الخيال، ليعرف هل يجيب المزوّد

```sh
kazproof assist check CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يحدد النماذج التي يجوز سؤالها، وما يجوز لها أن تراه، وما يجوز لها أن تستهلكه. ويوجد الملف خارج المشروع | لا شيء |
| `--provider` | أي النماذج المأذون لها، إذا كانت عدة | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof assist show

يعرض كلمة بكلمة ما الذي سيُرسل، وكم يمكن أن يكلّف. ولا يُرسل شيء

```sh
kazproof assist show CONFIG [ID…] [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--purpose VALUE] [--limit N] [--again] [--as-of TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يحدد النماذج التي يجوز سؤالها، وما يجوز لها أن تراه، وما يجوز لها أن تستهلكه. ويوجد الملف خارج المشروع | لا شيء |
| `--provider` | أي النماذج المأذون لها، إذا كانت عدة | لا شيء |
| `--purpose` | `judge`: انظر في أدلة عبارة. `classify`: قل ما نوع جملة لم تعرفها أي قاعدة. القيم المسموح بها: `judge`، `classify` | `judge` |
| `--limit` | أكثر عدد من الطلبات في هذا التشغيل | `20` |
| `--again` | اسأل أيضًا عما أجاب عنه هذا النموذج من قبل | متوقف |
| `ID` | عبارات أو مواضع أو قرارات، بدلًا من كل ما ينتظر | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |

## kazproof assist run

يسأل، ويحفظ كل إجابة على أنها اقتراح لا يقرر شيئًا

```sh
kazproof assist run CONFIG [ID…] [--state-dir PATH] [--json] [--permissions FILE] [--provider NAME] [--purpose VALUE] [--limit N] [--again] [--as-of TIME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يحدد النماذج التي يجوز سؤالها، وما يجوز لها أن تراه، وما يجوز لها أن تستهلكه. ويوجد الملف خارج المشروع | لا شيء |
| `--provider` | أي النماذج المأذون لها، إذا كانت عدة | لا شيء |
| `--purpose` | `judge`: انظر في أدلة عبارة. `classify`: قل ما نوع جملة لم تعرفها أي قاعدة. القيم المسموح بها: `judge`، `classify` | `judge` |
| `--limit` | أكثر عدد من الطلبات في هذا التشغيل | `20` |
| `--again` | اسأل أيضًا عما أجاب عنه هذا النموذج من قبل | متوقف |
| `ID` | عبارات أو مواضع أو قرارات، بدلًا من كل ما ينتظر | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof assist list

يعرض الاقتراحات، والعبارات التي لم تصل عنها إجابة صالحة

```sh
kazproof assist list CONFIG [--state-dir PATH] [--json] [--all]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--all` | وأيضًا ما حسمه إنسان أو ما صار قديمًا | متوقف |

## kazproof assist accept

يأخذ اقتراحات على أنها قرارك أنت، إذا لم يعارضها شيء

```sh
kazproof assist accept CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--as-of TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | اقتراحات | إلزامي |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof assist dismiss

يضع اقتراحات جانبًا. وتظل العبارات تنتظر إنسانًا

```sh
kazproof assist dismiss CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | اقتراحات | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof assist usage

يعرض كل طلب أُرسل، وما استهلكه، وما بقي

```sh
kazproof assist usage CONFIG [--state-dir PATH] [--json] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | اعرض أيضًا ما بقي من الحدود في هذا الملف. ويوجد الملف خارج المشروع | لا شيء |

## kazproof trial lock

يحسم الحالات وإجاباتها قبل سؤال نموذج، ويفصل بينها

```sh
kazproof trial lock CASES --output FOLDER --labels FILE [--json] [--seed TEXT]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CASES` | ملف TOML فيه الحالات وإجاباتها المحسومة | إلزامي |
| `--output` | مجلد جديد للحالات بدون إجاباتها | إلزامي |
| `--labels` | ملف جديد للإجابات المحسومة، خارج ذلك المجلد. ولا يجوز أن يقرأه من يجيب، إنسانًا كان أو برنامجًا | إلزامي |
| `--seed` | يحدد ترتيب الحالات. الافتراضي هو ترتيب عشوائي، ويُحفظ مع الإجابات المحسومة |  |

## kazproof trial run

يسأل عن كل حالة مرة واحدة، بدون الإجابات المحسومة

```sh
kazproof trial run CONFIG --packet FOLDER --output FILE [--state-dir PATH] [--json] [--limit N] [--actor NAME] [--permissions FILE] [--provider NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--packet` | الحالات كما كتبها kazproof trial lock | إلزامي |
| `--output` | ملف للإجابات. وإذا كان موجودًا من قبل، يتابع التشغيل | إلزامي |
| `--limit` | أكثر عدد من الحالات في هذا التشغيل | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |
| `--permissions` | يحدد النماذج التي يجوز سؤالها، وما يجوز لها أن تراه، وما يجوز لها أن تستهلكه. ويوجد الملف خارج المشروع | لا شيء |
| `--provider` | أي النماذج المأذون لها، إذا كانت عدة | لا شيء |

## kazproof trial score

يقارن الإجابات بالإجابات المحسومة، ويقول لأي غرض يجوز استخدام النموذج

```sh
kazproof trial score CONFIG --packet FOLDER --labels FILE --answers FILE [--state-dir PATH] [--json] [--output FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--packet` | الحالات كما كتبها kazproof trial lock | إلزامي |
| `--labels` | الإجابات الصحيحة التي وُضعت جانبًا عند قفل الحالات | إلزامي |
| `--answers` | الملف الذي كتبه kazproof trial run | إلزامي |
| `--output` | ملف جديد للنتيجة بصيغة JSON | لا شيء |

## kazproof example list

يعرض أمثلة المشروع وكيف انتهى آخر تشغيل لها

```sh
kazproof example list CONFIG [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof example show

يعرض كلمة بكلمة ما الذي سيُشغَّل. ولا يُشغَّل شيء

```sh
kazproof example show CONFIG ID [--state-dir PATH] [--json] [--permissions FILE] [--place NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | مثال | إلزامي |
| `--permissions` | قل أيضًا هل يسمح به هذا الملف. ويوجد الملف خارج المشروع | لا شيء |
| `--place` | أي مكان في ملف الأذونات. ويلزم إذا كانت فيه عدة أماكن | لا شيء |

## kazproof example run

يشغّل أمثلة كما هي في آخر النسخ المقروءة، كلًّا منها مع الأخطاء المزروعة فيه

```sh
kazproof example run CONFIG [ID…] [--state-dir PATH] [--json] [--place NAME] [--receipts FILE] [--actor NAME] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--place` | أي مكان في ملف الأذونات. ويلزم إذا كانت فيه عدة أماكن | لا شيء |
| `--receipts` | اكتب النتائج أيضًا على أنها عمليات تشغيل مسجّلة، يستطيع مصدر أن يحتوي عليها على أنها أدلة | لا شيء |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |
| `ID` | أمثلة، بدلًا من كل ما يسمح به ملف الأذونات | لا شيء |

## kazproof group list

يعرض الأسباب المشتركة، والاقتراحات للملاحظات التي بلا سبب

```sh
kazproof group list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--all]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--all` | اعرض أيضًا الأسباب التي دُمجت أو قُسمت أو سُحبت أو حُسمت | متوقف |

## kazproof group show

يعرض سببًا أو اقتراحًا مع كل ملاحظة ومواضعها وسجله

```sh
kazproof group show CONFIG ID [--as NAME…] [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب أو اقتراح | إلزامي |

## kazproof group confirm

يسجّل سببًا مقترحًا، أو سببًا تراه أنت في ملاحظات تختارها

```sh
kazproof group confirm CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | اقتراح، أو ملاحظات لها سبب واحد | إلزامي |
| `--title` | اسم قصير له | لا شيء |
| `--mechanism` | كيف نشأت الملاحظات | لا شيء |
| `--remedy` | ما الذي يحسمها كلها | لا شيء |
| `--owner` | من عليه أن يتصرف. الافتراضي يؤخذ من الملاحظات أو الأسباب. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group join

يضيف ملاحظات إلى سبب

```sh
kazproof group join CONFIG ID FINDING… --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `FINDING` | ملاحظة، أو اقتراح لكل ملاحظاته | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group merge

يصنع من عدة أسباب سببًا واحدًا، وتبقى هي في السجل

```sh
kazproof group merge CONFIG ID… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `--title` | اسم قصير له | لا شيء |
| `--mechanism` | كيف نشأت الملاحظات | لا شيء |
| `--remedy` | ما الذي يحسمها كلها | لا شيء |
| `--owner` | من عليه أن يتصرف. الافتراضي يؤخذ من الملاحظات أو الأسباب. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group split

يصنع من سبب واحد سببين، ويبقى هو في السجل

```sh
kazproof group split CONFIG ID FINDING… --reason TEXT --actor NAME [--state-dir PATH] [--json] [--title TEXT] [--mechanism TEXT] [--remedy TEXT] [--owner VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `FINDING` | ملاحظات لها سبب خاص بها، تصفه الخيارات | إلزامي |
| `--title` | اسم قصير له | لا شيء |
| `--mechanism` | كيف نشأت الملاحظات | لا شيء |
| `--remedy` | ما الذي يحسمها كلها | لا شيء |
| `--owner` | من عليه أن يتصرف. الافتراضي يؤخذ من الملاحظات أو الأسباب. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group withdraw

يقول إنه لا سبب مشترك لملاحظات. وتبقى مفتوحة

```sh
kazproof group withdraw CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group dispute

يقول إن على غيرك أن يتصرف

```sh
kazproof group dispute CONFIG ID --owner VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `--owner` | من عليه أن يتصرف. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy` | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof group assign

يقرر من عليه أن يتصرف، وينهي به خلافًا أيضًا

```sh
kazproof group assign CONFIG ID --owner VALUE --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب | إلزامي |
| `--owner` | من عليه أن يتصرف. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy` | إلزامي |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof fix list

يعرض التصحيحات، والأسباب التي بلا تصحيح

```sh
kazproof fix list CONFIG [--as NAME…] [--state-dir PATH] [--json] [--all]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--all` | اعرض أيضًا التصحيحات التي رُفضت أو تم التحقق منها | متوقف |

## kazproof fix show

يعرض ما يغيّره تصحيح في كل موضع، وسجله

```sh
kazproof fix show CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--output FOLDER]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | تصحيح، أو سببه | إلزامي |
| `--output` | اكتب ملفات التغيير هناك | لا شيء |

## kazproof fix propose

يكتب التصحيح الذي تطلبه الأدلة ويجرّبه على نسخة من الحالة

```sh
kazproof fix propose CONFIG ID --actor NAME [--state-dir PATH] [--json] [--summary TEXT] [--patch SOURCE=FILE…] [--words PLACE=TEXT…] [--claims FILE] [--output FOLDER] [--dry-run]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | سبب مؤكد | إلزامي |
| `--summary` | ما الذي يفعله التصحيح. الافتراضي هو المعالجة المذكورة في السبب |  |
| `--patch` | ملف تغيير كتبته أنت لمصدر، ويمكن تكراره | لا شيء |
| `--words` | كلماتك أنت لموضع واحد، مع رموز تنسيقه كما يعطيها fix show في `passage`، ويمكن تكراره. وتكتب القواعد المواضع الأخرى | لا شيء |
| `--claims` | اكتب أيضًا ملف تغيير لملف العبارات هذا | لا شيء |
| `--output` | اكتب ملفات التغيير هناك | لا شيء |
| `--dry-run` | اعرض التصحيح دون تسجيله | متوقف |
| `--actor` | الشخص المسؤول عن الكلمات | إلزامي |

## kazproof fix approve

يوافق على اقتراح كتبه شخص آخر

```sh
kazproof fix approve CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--revision N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | تصحيح، أو سببه | إلزامي |
| `--revision` | النسخة التي قرأتها. وإذا صارت للتصحيح نسخة أخرى منذ ذلك الحين، لا يتقرر شيء | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof fix reject

يتخلى عن تصحيح، فتنتظر ملاحظاته تصحيحًا آخر

```sh
kazproof fix reject CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--revision N]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | تصحيح، أو سببه | إلزامي |
| `--revision` | النسخة التي قرأتها. وإذا صارت للتصحيح نسخة أخرى منذ ذلك الحين، لا يتقرر شيء | لا شيء |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof fix applied

ينظر في المصادر من جديد بعد أن غيّرها أحد، ويسجّل التصحيح

```sh
kazproof fix applied CONFIG ID --actor NAME [--state-dir PATH] [--json] [--summary TEXT] [--as-of TIME] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | تصحيح ووفق عليه، أو سبب مؤكد صحّحه أحد دون اقتراح | إلزامي |
| `--summary` | ما الذي تغيّر. الافتراضي هو ملخص الاقتراح، أو المعالجة المذكورة في السبب |  |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو وقت آخر تقييم |  |
| `--actor` | الشخص المسؤول عن الكلمات، إذا لم تكن هي التي ووفق عليها | إلزامي |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |

## kazproof fix verify

يقيّم الحالة الجديدة والسابقة من جديد، ويغلق الملاحظات إذا زال الخطأ من كل موضع

```sh
kazproof fix verify CONFIG ID --reason TEXT --actor NAME [--state-dir PATH] [--json] [--inspected ID…] [--as-of TIME] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | تصحيح، أو سببه | إلزامي |
| `--inspected` | موضع قرأته أنت لأنه لا تستطيع أي قاعدة أن تقيّمه، ويمكن تكراره | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو وقت آخر تقييم |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يتحقق. ومن كتب جزءًا من التصحيح لا يستطيع ذلك | إلزامي |
| `--permissions` | ما الذي يجوز لهذا التشغيل فوق قراءة الملفات المحلية، مثل سؤال موقع منشور. ويوجد الملف خارج المشروع | لا شيء |

## kazproof reference

يقارن الجداول المولَّدة في الصفحات بالمنتج، ويكتب ملف تغيير لما يختلف منها

```sh
kazproof reference CONFIG [REFERENCE…] [--state-dir PATH] [--json] [--edited] [--output FOLDER]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `REFERENCE` | الجداول الموصوفة هذه من ملف المشروع فقط | لا شيء |
| `--edited` | استبدل أيضًا جدولًا غيّره أحد باليد | متوقف |
| `--output` | اكتب ملفات التغيير هناك | لا شيء |

## kazproof next

يعرض الأعمال التالية مع أدلتها، والأشد خطورة أولًا

```sh
kazproof next CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--limit N] [--after ID] [--kind VALUE…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--limit` | عدد الأعمال المعروضة معًا، حتى 10. الافتراضي هو 3 | `3` |
| `--after` | تابع بعد هذا العمل | لا شيء |
| `--kind` | هذا النوع فقط، ويمكن تكراره. القيم المسموح بها: `disputed`، `correct`، `approve`، `apply`، `record`، `verify`، `recheck`، `undecided`، `comparison`، `uncertain`، `unclassified` | لا شيء |

## kazproof inbox

يعرض كل ما ينتظر أحدًا، حسب المسؤولين عنه

```sh
kazproof inbox CONFIG [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--owner NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `--owner` | ما ينتظر مالك المصادر هذا أو هذه الجهة أو هذا الشخص فقط | لا شيء |

## kazproof dashboard

يكتب صفحة واحدة عن الحالة والعمل المنتظر والسجل

```sh
kazproof dashboard CONFIG [--as NAME…] [--state-dir PATH] [--json] [--output DIR] [--in VALUE…] [--open]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--output` | مجلد للملفات. الافتراضي هو `dashboard` في مجلد تقارير المشروع |  |
| `--in` | لغة الصفحة، ويمكن تكراره. الافتراضي هو `en`. القيم المسموح بها: `en`، `ar` |  |
| `--open` | اعرض الصفحة في متصفحك | متوقف |

## kazproof explain

يعرض لعبارة واحدة المقاطع والأدلة والبدائل والسجل

```sh
kazproof explain CONFIG ID [--as NAME…] [--state-dir PATH] [--json] [--permissions FILE] [--as-of TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `ID` | عبارة أو موضع أو قرار أو ملاحظة | إلزامي |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |

## kazproof report

يكتب نتيجة آخر تقييم، أو نتيجة حالة مجمّدة، للناس والبرامج

```sh
kazproof report CONFIG [--as NAME…] [--state-dir PATH] [--json] [--font FILE…] [--for AUDIENCE] [--permissions FILE] [--format VALUE…] [--in VALUE…] [--output DIR] [--baseline ID] [--compared-with ID] [--severity VALUE…] [--owner VALUE…] [--status VALUE…] [--since VALUE…] [--question VALUE…] [--source ID…] [--language TAG…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `--font` | خط TrueType لملفات PDF، يُستخدم قبل خطوط هذا الجهاز. ويمكن تكراره | لا شيء |
| `--for` | اكتب فقط ما يسمح ملف الأذونات لهؤلاء القراء بأن يروه. ويحتاج إلى `--output` | لا شيء |
| `--permissions` | يقول ما الذي يجوز لكل مجموعة من القراء أن تراه، ويُستخدم مع `--for`. ويوجد الملف خارج المشروع | `False` |
| `--format` | نوع الملف، ويمكن تكراره. الافتراضي هو `html` إذا ذُكر مجلد، وإلا يُعرض ملخص فقط. القيم المسموح بها: `html`، `markdown`، `pdf`، `xlsx`، `json`، `jsonl`، `csv`، `sarif` |  |
| `--in` | لغة الملفات التي يقرؤها الناس، ويمكن تكراره. الافتراضي هو `en`. القيم المسموح بها: `en`، `ar` |  |
| `--output` | مجلد للملفات، والافتراضي هو مجلد تقارير المشروع |  |
| `--baseline` | اعرض الحالة التي تحفظها هذه الحالة المجمّدة بدلًا من أحدث حالة | لا شيء |
| `--compared-with` | الحالة المجمّدة التي يُقارن بها، أو `none`. الافتراضي هو أحدث حالة قبل المعروضة |  |
| `--severity` | هذه الملاحظات فقط، ويمكن تكراره. القيم المسموح بها: `Critical`، `High`، `Medium`، `Low` | لا شيء |
| `--owner` | الملاحظات لهذه الجهة فقط، ويمكن تكراره. القيم المسموح بها: `docs`، `product`، `publication`، `translation`، `policy`، `unassigned` | لا شيء |
| `--status` | الملاحظات التي لها هذه الحالة فقط، ويمكن تكراره. القيم المسموح بها: `open`، `triaged`، `proposed`، `applied`، `awaiting_verification`، `closed`، `accepted`، `withdrawn`، `deferred`، `uncompared` | لا شيء |
| `--since` | الملاحظات التي تغيّرت هكذا بعد الحالة السابقة فقط، ويمكن تكراره. القيم المسموح بها: `new`، `reopened`، `corrected`، `closed`، `withdrawn`، `accepted`، `passed` | لا شيء |
| `--question` | ما يخص هذا السؤال فقط، ويمكن تكراره. القيم المسموح بها: `behavior`، `obligation`، `publication`، `measurement`، `translation` | لا شيء |
| `--source` | ما هو في هذا المصدر فقط، ويمكن تكراره | لا شيء |
| `--language` | ما هو مكتوب بهذه اللغة فقط، ويمكن تكراره | لا شيء |

## kazproof baseline freeze

يربط النسخ المقروءة والقواعد والعبارات والقرارات بقائمة محتوى واحدة

```sh
kazproof baseline freeze CONFIG [--state-dir PATH] [--json] [--reason TEXT] [--as-of TIME] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--reason` | لماذا تُحفظ هذه الحالة، من أجل السجل | لا شيء |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof baseline verify

يفحص كل جزء، ويحسم كل عبارة من جديد من المحتوى المجمّد

```sh
kazproof baseline verify CONFIG [ID] [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | رمز الحالة المجمّدة، أو `approved` للاعتماد الساري الآن. الافتراضي هو أحدث حالة |  |

## kazproof baseline compare

يعرض ما هو جديد منذ حالة معتمدة، ويقارنه بحدود المشروع

```sh
kazproof baseline compare CONFIG [ID] [--state-dir PATH] [--json] [--with BASELINE] [--limit NUMBER] [--gate-only]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | رمز الحالة المجمّدة، والافتراضي هو آخر تقييم |  |
| `--with` | الحالة السابقة. الافتراضي هو `approved`، أي الاعتماد الساري الآن | `approved` |
| `--limit` | اعرض هذا العدد من البنود على الأكثر في كل قائمة، من 1 إلى 100 | لا شيء |
| `--gate-only` | لا تنتهِ بالرمز 1 إلا إذا تجاوز التغيير حدًّا في الجدول `[gate]`. وبدون حدود لا يعطي هذا إلا نصيحة | متوقف |

## kazproof baseline list

يعرض الحالات المجمّدة والاعتمادات

```sh
kazproof baseline list CONFIG [--as NAME…] [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |

## kazproof baseline promote

يعتمد حالة مجمّدة تم التحقق منها ولا شيء مفتوح فيها، أو مع استثناءاتها، أو لمدة محدودة

```sh
kazproof baseline promote CONFIG [ID] --approver APPROVER [--state-dir PATH] [--json] [--label VALUE] [--until TIME] [--reason TEXT]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | رمز الحالة المجمّدة، والافتراضي هو أحدث حالة |  |
| `--approver` | شخص لم يجمّد الحالة ولم يعمل على تصحيحاتها ولا على استثناءاتها | إلزامي |
| `--label` | يتطلب `clean` ألا يكون شيء مفتوحًا، ويتطلب `exceptions` ألا يكون مفتوحًا إلا الملاحظات المقبولة، ويذكر `provisional` ما هو مفتوح. الافتراضي هو `clean`. القيم المسموح بها: `clean`، `exceptions`، `provisional` | `clean` |
| `--until` | نهاية الاعتماد، ولا يُستخدم مع `clean`. الافتراضي مع `exceptions` هو نهاية أول استثناء |  |
| `--reason` | يلزم مع `provisional` | لا شيء |

## kazproof baseline rollback

يسحب أحدث اعتماد، فيسري الذي قبله من جديد

```sh
kazproof baseline rollback CONFIG [ID] --reason TEXT --actor NAME [--state-dir PATH] [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | الاعتماد الذي يُرجع إليه، والافتراضي هو الذي قبله |  |
| `--reason` | السبب، من أجل السجل | إلزامي |
| `--actor` | الشخص الذي يقرر | إلزامي |

## kazproof uses

يعرض ما يعتمد على ملف أو عبارة أو دليل

```sh
kazproof uses CONFIG ITEM [--as NAME…] [--state-dir PATH] [--json] [--limit N] [--related]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |
| `CONFIG` | ملف المشروع | إلزامي |
| `ITEM` | `SOURCE/PATH` أو رمز سجل | إلزامي |
| `--limit` | أول N فقط، والأقرب أولًا، وكم يوجد غيرها | لا شيء |
| `--related` | اتبع أيضًا النسخ والترجمات والموضوعات والأسباب المشتركة | متوقف |

## kazproof change check

يقارن تغييرًا، أو ما أُعدّ للتسجيل، بأساسه وبقواعد الأساس

```sh
kazproof change check PROJECT [--json] [--base REVISION] [--head REVISION | --staged] [--policy REVISION] [--repository FOLDER] [--state-dir PATH] [--output FOLDER] [--format VALUE…] [--in VALUE…] [--for AUDIENCE] [--permissions FILE] [--limit NUMBER] [--gate-only] [--as-of TIME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `PROJECT` | ملف المشروع بمساره في المستودع، مثل `docs/project.toml` | إلزامي |
| `--base` | فرع أو وسم أو تسجيل أُعدّ التغيير له. ويسري ملف المشروع والعبارات الموجودة فيه. الافتراضي مع `--staged` هو `HEAD` |  |
| `--head` | أحدث تسجيل في التغيير. الافتراضي هو `HEAD` | `HEAD` |
| `--staged` | افحص ما أُعدّ للتسجيل التالي | متوقف |
| `--policy` | خذ ملف المشروع والعبارات من هذه النسخة. ولا تذكر إلا نسخة تثق بها. الافتراضي هو نسخة `--base` |  |
| `--repository` | مجلد في المستودع. الافتراضي هو المجلد الحالي | `.` |
| `--output` | اكتب النتيجة وتعليقًا قصيرًا هنا | لا شيء |
| `--format` | اكتب أيضًا تقريرًا كاملًا من هذا النوع، ويمكن تكراره. القيم المسموح بها: `html`، `markdown`، `pdf`، `xlsx`، `json`، `jsonl`، `csv`، `sarif` | لا شيء |
| `--in` | لغة التعليق والتقرير، ويمكن تكراره. الافتراضي هو الإنجليزية. القيم المسموح بها: `en`، `ar` |  |
| `--for` | اترك ما لا يسمح ملف الأذونات لهؤلاء القراء بأن يروه | لا شيء |
| `--permissions` | ملف أذونات، خارج المستودع | لا شيء |
| `--limit` | اعرض هذا العدد من البنود على الأكثر في كل قائمة، من 1 إلى 100. وفي الملفات كل البنود | لا شيء |
| `--gate-only` | لا تنتهِ بالرمز 1 إلا إذا تجاوز التغيير حدًّا في الجدول `[gate]`. وبدون حدود لا يعطي هذا إلا نصيحة | متوقف |
| `--as-of` | وقت التقييم بتوقيت UTC، أو `now`. الافتراضي هو `as_of` في ملف المشروع |  |

## kazproof change comment

يقول هل مكان التعليق عن تغيير هو تعليق جديد أو تعليق سابق أو لا مكان. ولا يُرسل شيء

```sh
kazproof change comment FOLDER --comments FILE --author NAME --head COMMIT [--json] [--in VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | المجلد الذي كتبه change check | إلزامي |
| `--comments` | التعليقات الموجودة الآن، بصيغة JSON من الخدمة | إلزامي |
| `--author` | الحساب الذي يكتب هذه التعليقات. ولا تُحسب تعليقات الآخرين | إلزامي |
| `--head` | أحدث تسجيل في التغيير الآن، بالاسم الذي تعطيه الخدمة | إلزامي |
| `--in` | لغة التعليق. الافتراضي هو الإنجليزية إذا كان موجودًا بها. القيم المسموح بها: `en`، `ar` |  |

## kazproof import

يستورد تدقيقًا سابقًا أو ملف تصدير على مراحل، ويقارن مجاميعه، ثم يجعله ساريًا

```sh
kazproof import CONFIG ARCHIVE [--state-dir PATH] [--json] [--permissions FILE] [--map NAME=SOURCE…] [--name NAME] [--dry-run] [--keep-local] [--actor NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | ملف أذونات المشروع. لا يحتاج هذا الأمر إلى شيء منه، وينظر فقط هل يناسب، حتى تأخذ كل الأوامر الخيارات نفسها. ويوجد الملف خارج المشروع | لا شيء |
| `ARCHIVE` | مجلد أو ملف ZIP، يُفتح للقراءة فقط | إلزامي |
| `--map` | أي مصدر يحتوي على مستندات التدقيق السابق أو أدلته أو بداية اقتباس فيه، ويمكن تكراره. استخدم `Help/=guide` لكل المسارات التي تبدأ بـ `Help/`، إذا كانت في المصدر بدون هذه البداية، و`Help/=guide/old/` إذا كانت في مجلد داخل المصدر | لا شيء |
| `--name` | مجال الأسماء لسجل قديم لا يسمّي نفسه | `ledger` |
| `--dry-run` | افحص وقارن دون كتابة | متوقف |
| `--keep-local` | اترك السجلات التي راجعها أحد هنا منذ آخر مرة | متوقف |
| `--actor` | من يشغّل هذا، من أجل السجل | `operator` |

## kazproof export

يكتب السجل كله والمحتوى كله في ملف ZIP واحد يمكن نقله

```sh
kazproof export CONFIG TARGET [--state-dir PATH] [--json] [--permissions FILE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `TARGET` | ملف ZIP جديد | إلزامي |
| `--permissions` | يقول أين توجد المجلدات التي خارج المشروع، حتى لا يُكتب شيء بين مستنداتها. ويوجد الملف خارج المشروع | لا شيء |

## kazproof settings show

يعرض ما يقوله ملف المشروع، وما لا يستطيع أن يسمح به لنفسه، وأي النسخ السابقة محفوظة

```sh
kazproof settings show CONFIG [--json] [--permissions FILE] [--earlier NAME]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | اعرض أيضًا ما يسمح به هذا الملف. ويوجد الملف خارج المشروع | لا شيء |
| `--earlier` | اعرض هذه النسخة السابقة. ويبقى الملف كما هو | لا شيء |

## kazproof settings change

يغيّر ملف المشروع ويحتفظ بالنسخة السابقة. وتبقى التعليقات والترتيب وفواصل الأسطر

```sh
kazproof settings change CONFIG [--json] [--with FILE] [--edit JSON] [--was DIGEST] [--dry-run]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--with` | ملف مشروع جديد كامل، يُفحص ويُنسخ | لا شيء |
| `--edit` | تغييرات مفردة في قائمة، مثل `[{"at": "terms[0]", "remove": true}]`. وفي التغييرات الأخرى "to" مع قيمة جديدة، أو "add" مع صف جديد | لا شيء |
| `--was` | فقط إذا كانت ما زالت للملف هذه البصمة، ويذكرها settings show مع `--json` | لا شيء |
| `--dry-run` | افحص التغيير وقل ماذا يعني، دون كتابة | متوقف |

## kazproof settings pairs

يعرض أي الصفحات تُقارن بنسختها بلغة أخرى، وأيها متقابلة حسب أسماء ملفاتها

```sh
kazproof settings pairs CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--take] [--none] [--edit JSON] [--was DIGEST] [--dry-run]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يقول أين توجد المجلدات التي خارج المشروع. ويوجد الملف خارج المشروع | لا شيء |
| `--take` | قارن بين الصفحات المتقابلة حسب أسمائها. ويغيّر هذا ملف المشروع | متوقف |
| `--none` | قل إنه لا توجد صفحة هي نسخة من صفحة أخرى. ويغيّر هذا ملف المشروع أيضًا | متوقف |
| `--edit` | اعرض ما الذي سيشمله تغيير، دون كتابة. وشكله كما في settings change | لا شيء |
| `--was` | فقط إذا كانت ما زالت لملف المشروع هذه البصمة | لا شيء |
| `--dry-run` | مع `--take` أو `--none`، افحص كل شيء دون كتابة | متوقف |

## kazproof settings languages

يعرض المستندات التي عدّها KazProof بلغة غير لغتها، ومع أي لغة رئيسية تجد أغلب الصفحات ما يقابلها

```sh
kazproof settings languages CONFIG [--state-dir PATH] [--json] [--permissions FILE] [--read SOURCE/PATH=TAG…] [--main TAG] [--order TAG…] [--was DIGEST] [--dry-run]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--permissions` | يقول أين توجد المجلدات التي خارج المشروع. ويوجد الملف خارج المشروع | لا شيء |
| `--read` | اقرأ هذا المستند بهذه اللغة من الآن، ويمكن تكراره. ويغيّر هذا ملف المشروع | لا شيء |
| `--main` | اجعل هذه اللغة الرئيسية، وبها يُقرأ كل مستند ليس فيه ما يدل على لغته. وتحتفظ السابقة بالمستندات التي تدل أسماؤها عليها. ويغيّر هذا ملف المشروع أيضًا | لا شيء |
| `--order` | مع `--main`: كل لغات المشروع، إذا كان بعضها جديدًا أو سيُحذف، ويمكن تكراره | لا شيء |
| `--was` | فقط إذا كانت ما زالت لملف المشروع هذه البصمة | لا شيء |
| `--dry-run` | مع `--read` أو `--main`: قل فقط ما الذي سيتغير | متوقف |

## kazproof agent serve

يجيب وكيلًا عبر الدخل والخرج القياسيين (Model Context Protocol) إلى أن يقطع الاتصال

```sh
kazproof agent serve CONFIG [--state-dir PATH] [--json] [--as NAME…]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `--as` | اعرض فقط ما يجوز لهذا الشخص أو هذه المجموعة قراءته، ويمكن تكراره. ويُقيَّم كل شيء دون الباقي | لا شيء |

## kazproof agent skill

يعرّف وكلاءك على KazProof، حتى تكفيهم منك جملة واحدة

```sh
kazproof agent skill [--json] [--output FOLDER | --state | --remove]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `--output` | ضع المجلد `kazproof` هنا. وبدون هذا الخيار يوضع في `.claude/skills` و`.agents/skills` في مجلدك الشخصي، حيث يبحث Claude وأغلب الوكلاء الآخرين عن المهارات | لا شيء |
| `--state` | قل فقط هل المهارة موجودة عند وكلائك | متوقف |
| `--remove` | أزل من مجلدك الشخصي ما كتبه هذا الأمر هناك. ويبقى كل ملف غيّره أحد | متوقف |

## kazproof agent projects

يعرض المشاريع التي فتحتها في النافذة، لوكيل لم يُذكر له إلا اسم

```sh
kazproof agent projects [--json]
```

## kazproof agent prompt install

يعرض النص الذي يثبّت به وكيل KazProof من ملفات إصدار

```sh
kazproof agent prompt install [FOLDER] [--json] [--in VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `FOLDER` | مجلد فيه ملفات إصدار على هذا الجهاز. وبدونه تكون في النص مواضع معلَّمة تملؤها أنت | لا شيء |
| `--in` | لغة النص. ويجيب الوكيل بلغة الشخص. القيم المسموح بها: `en`، `ar` | `en` |

## kazproof agent prompt work

يعرض النص الذي يفحص به وكيل المستندات ويشرح النتيجة

```sh
kazproof agent prompt work [PROJECT] [--json] [--task VALUE] [--documents PATH…] [--decided-by PATH…] [--language TAG…] [--place FOLDER] [--earlier PATH] [--permissions FILE] [--in VALUE]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `PROJECT` | ملف المشروع. لفحص جديد اتركه، واذكر المجلدات مع `--documents` | لا شيء |
| `--task` | `first`: فحص أول. `explain`: ما وجده آخر فحص وما ينتظر إنسانًا. `earlier`: استيراد تدقيق سابق، مع تجربة أولًا. القيم المسموح بها: `first`، `explain`، `earlier`، `judge` | `first` |
| `--documents` | مجلد فيه مستندات تُفحص، ويمكن تكراره. اكتب `ar=PATH` إذا كان كل ما فيه بهذه اللغة ولا يدل اسمه على ذلك | لا شيء |
| `--decided-by` | مجلد فيه مستندات مرجعية، ويمكن تكراره | لا شيء |
| `--language` | لغة المستندات مثل `en` أو `ar`، واللغة الرئيسية أولًا، ويمكن تكراره | لا شيء |
| `--place` | المجلد الجديد الذي ينشئه الوكيل لفحص `--documents` | لا شيء |
| `--earlier` | مجلد أو ملف ZIP للتدقيق السابق، مع `--task earlier` | لا شيء |
| `--permissions` | ملف الأذونات الذي تذكره أوامر النص. الافتراضي هو الملف الذي تستخدمه النافذة لهذا المشروع. ويوجد الملف خارج المشروع |  |
| `--in` | لغة النص. ويجيب الوكيل بلغة الشخص. القيم المسموح بها: `en`، `ar` | `en` |

## kazproof access

يعرض من يجوز له أن يقرأ أي المصادر، والنسخ التي أُنشئت لآخرين

```sh
kazproof access CONFIG [NAME…] [--state-dir PATH] [--json] [--clear]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `NAME` | اعرض ما يجوز لهؤلاء الأشخاص أو المجموعات أن يقرؤوه معًا | لا شيء |
| `--clear` | أزل كل النسخ. وتُنشأ من جديد عندما يستخدم أحد `--as` | متوقف |

## kazproof runs

يعرض الأعمال التي استغرقت وقتًا، مثل عمليات الفحص والاستيراد، مع بدايتها ونهايتها. ولتغييرات مفردة استخدم `kazproof history`

```sh
kazproof runs CONFIG [ID] [--state-dir PATH] [--json] [--limit N] [--before ID]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `ID` | اعرض هذا التشغيل وكل التغييرات التي حُفظت بين بدايته ونهايته، حتى من آخرين | لا شيء |
| `--limit` | أحدث N فقط، من 1 إلى 200 | لا شيء |
| `--before` | ما بدأ قبل هذا التشغيل فقط | لا شيء |

## kazproof history

يعرض كل تغيير محفوظ مع الشخص والوقت والسبب، والأحدث أولًا. ولعمليات فحص كاملة وعمليات الاستيراد استخدم `kazproof runs`

```sh
kazproof history CONFIG [NUMBER] [--state-dir PATH] [--json] [--limit N] [--before NUMBER]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `CONFIG` | ملف المشروع | إلزامي |
| `NUMBER` | اعرض هذا التغيير وحده والسجلات التي كتبها | لا شيء |
| `--limit` | N من التغييرات على الأكثر، من 1 إلى 200. الافتراضي هو 20 | `20` |
| `--before` | التغييرات قبل هذا التغيير فقط | لا شيء |

## kazproof setup show

يعرض كيف ثُبّت KazProof هنا، وأين يوجد، وما الذي يبدؤه

```sh
kazproof setup show [--json]
```

## kazproof setup add

يضع KazProof في قائمة ابدأ أو على سطح مكتب Windows، أو يجعل الأمر `kazproof` يعمل في كل مكان

```sh
kazproof setup add VALUE [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `VALUE` | ما الذي يتغير، لهذا الحساب فقط. القيم المسموح بها: `start-menu`، `desktop`، `command` | إلزامي |

## kazproof setup remove

يزيل واحدًا من هذه من جديد. ويبقى KazProof نفسه

```sh
kazproof setup remove VALUE [--json]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `VALUE` | ما الذي يتغير، لهذا الحساب فقط. القيم المسموح بها: `start-menu`، `desktop`، `command` | إلزامي |

## kazproof app

يفتح نافذة KazProof في المتصفح، لهذا الجهاز فقط

```sh
kazproof app [PROJECT] [--port N] [--window | --no-browser] [--idle MINUTES]
```

| القيمة أو الخيار | المعنى | الافتراضي |
| --- | --- | --- |
| `PROJECT` | ملف المشروع الذي يُفتح أولًا. الافتراضي هو قائمة المشاريع |  |
| `--port` | منفذ على هذا الجهاز. الافتراضي هو منفذ غير مستخدم | `0` |
| `--window` | افتحها في نافذة خاصة بها، بواسطة Chrome أو Edge المثبّت. وإذا لم يوجد أي منهما، تُفتح في المتصفح المعتاد | متوقف |
| `--no-browser` | اعرض العنوان فقط. ويفتح النافذة مرة واحدة. ولمرة أخرى شغّل هذا الأمر من جديد في طرفية ثانية: يعرض عندئذ عنوانًا جديدًا ينتظر دقيقتين | متوقف |
| `--idle` | ينتهي من تلقاء نفسه إذا أُغلقت الصفحة طوال هذه المدة ولم يبق عمل. وبدون هذا الخيار تبقى النافذة إلى أن تضغط Ctrl+C | لا شيء |
