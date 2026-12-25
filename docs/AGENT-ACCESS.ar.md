# وكيل يقرأ معك

[This guide in English](AGENT-ACCESS.md)

الوكيل الذي يعدّل الشيفرة أو المستندات يستطيع أن يسأل KazProof ماذا يفعل تغييره بالمستندات، ولماذا كانت إجابة ما كما هي، وأي ملاحظة تأتي بعد ذلك. ويحصل على النتائج نفسها التي تحصل عليها في الطرفية. ولا يستطيع بهذه الطريقة أن يصحّح شيئًا أو يعتمده أو يغلقه أو ينشره. وفي مشروع فيه [تقييم بالذكاء الاصطناعي](JUDGE.ar.md) يستطيع أيضًا أن يسجّل إجابات، مع أدلة يتحقق منها KazProof. وليس في مثال هذه الصفحة تقييم كهذا.

إذا لم يكن KazProof مثبّتًا بعد، أو إذا أردت أن يقوم الوكيل بفحص كامل ويشرحه لك، فخذ أحد النصين في [البدء مع وكيل](AGENT-START.ar.md).

## 1. السؤال عما يفعله تغيير

```sh
cp -r examples/sample-help sample
```

```console
$ kazproof init project.toml
Created workspace for sample-help. No source was read. Continue with kazproof snapshot.

$ kazproof snapshot project.toml
product  changed  3 files  complete  content:3a65848caaa63cdf
product-v1  changed  1 file  complete  content:ee0c524c451cb27c
policy  changed  2 files  complete  content:8cb5eccc4498ecd6
drafts  changed  1 file  complete  content:3500c0a4593eba0f
help  changed  2 files  complete  content:cc96dafaa87cfb00
help-v1  changed  1 file  complete  content:2df19910c871d8dd
site  changed  1 file  complete  content:c590bb3077a6e2f7
measurements  changed  1 file  complete  content:1cc8531cb64b2ccb

$ kazproof claims project.toml claims.toml
8 claims, 9 occurrences, 10 selectors, 49 revisions written

$ kazproof watch project.toml
First evaluation at 2027-07-15T00:00:00Z

Direct effects: 0 of 12 rechecked answers
Standing: 11 supported, 1 statement waiting for a person, 0 open findings
```

يزيد أحد، إنسان أو وكيل، مدة حفظ السجلات.

```diff
--- product/settings.toml
-days = 30
+days = 45
```

يقرأ `--keep-nothing` الملفات كما هي الآن ولا يسجّل شيئًا، ولا حتى نسخة مقروءة. ويُبقي `--limit` أشد البنود خطورة في كل قائمة ويعدّ الباقي.

```console
$ kazproof impact project.toml --keep-nothing --limit 1
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
2 more entries with a higher --limit
A watch would leave: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3). Nothing was recorded
```

## 2. أخذ العمل التالي

بعد التقييم يعرض `next` عملًا بعد آخر: الأسباب الأشد خطورة أولًا، ثم الأسئلة التي تنتظر إنسانًا. ومع كل عمل عبارته، والحالات التي تسري فيها، والأدلة، والأوامر لمن يقرر.

```console
$ kazproof watch project.toml
Compared with the evaluation at 2027-07-15T00:00:00Z

Changed
  product  1 value modified

Direct effects: 3 of 7 rechecked answers
now wrong  High  for product  Records on the Basic plan are kept for 30 days.
    help/guide.md:5  en
    site/index.html:6  en
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml
now wrong  High  for product  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    help/ar/guide.md:5  ar
  behavior: supported → contradicted. default-days: stated 30 days, observed 45 days.
  because of product/settings.toml

Related: 2 statements in 1 group, not rechecked
  2  the same subject retention.days
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)

$ kazproof next project.toml --limit 1
2 pieces of work, 1 piece shown, 1 after them

cause:1081f815839d170d6480439c  correct  High  for product
  Records on the Basic plan are kept for 30 days.
  Change the product back, or withdraw the promise where it was made.
  help/guide.md:5  Records on the Basic plan are kept for 30 days.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
  site/index.html:6  Records on the Basic plan are kept for 30 days.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
  help/ar/guide.md:5  تُحفظ السجلات في الخطة الأساسية لمدة 30 يومًا.
    default-days: stated 30 days, observed 45 days. The policy asks for what the statement says, so the product has to be looked at first.  E1 E2 E3 E4
    E1  product/settings.toml:3  days = 45
    E2  drafts/retention.md:3  Records on the Basic plan are kept for 90 days.  (set aside: drafts answers obligation, not behavior)
    E3  policy/retention.md:3  Records on the Basic plan are kept for 30 days.  (set aside: policy answers obligation, not behavior)
    E4  policy/retention-2027-08.md:3  Records on the Basic plan are kept for 14 days.  (set aside: policy answers obligation, not behavior)
  The evidence speaks against these places. Somebody writes a correction.
  kazproof group confirm project.toml cause:1081f815839d170d6480439c --reason REASON --actor NAME
  kazproof fix propose project.toml cause:1081f815839d170d6480439c --actor NAME

Go on with --after cause:1081f815839d170d6480439c
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)
```

يؤدي الرمز الذي في النهاية إلى العمل التالي. وإذا لم يعد ذلك العمل ينتظر، يقول `next` ذلك بدلًا من أن يترك شيئًا.

```console
$ kazproof next project.toml --kind undecided
1 piece of work, 1 piece shown, 0 after them

decision:05205cfcb668d21cb52851ea  undecided  help/guide.md:11
  Run `sample export --days 7` to save the records of the last 7 days.
  The statement has no value that can be checked by rule. A reviewer has to decide.
    E1  product/cli.py:4-7  def export(days: int, target: str) -> int: """Write the records of the last days to a file.""" first = today() - days return write(target, [r for r in records()
  No rule can decide this. A person compares the statement with its evidence.
  kazproof review decide project.toml occ:export-example.1 --question behavior --verdict VERDICT --reason REASON --actor NAME
Standing: 3 contradicted, 8 supported, 1 statement waiting for a person, 3 open findings (product 3)
```

إذا قُرئت المصادر بعد آخر تقييم، تقول الإجابة إنها غير مكتملة وتنتهي برمز الخروج 3.

## 3. ربط وكيل

يدعم كثير من الوكلاء البروتوكول Model Context Protocol. يشغّلون برنامجًا ويتبادلون معه النصوص عبر الدخل والخرج القياسيين. اطلب من وكيلك أن يشغّل هذا البرنامج، مع المسار الكامل لملف مشروعك:

```json
{
  "mcpServers": {
    "kazproof": {
      "command": "kazproof",
      "args": ["agent", "serve", "/home/kim/sample/project.toml"]
    }
  }
}
```

يتوقف اسم الملف ومكانه على الوكيل. ولا يكتب KazProof في إعدادات برنامج آخر.

| الأداة | مثل الأمر |
| --- | --- |
| `next` | `kazproof next CONFIG [--limit N] [--after ID] [--kind KIND]` |
| `impact` | `kazproof impact CONFIG --keep-nothing --limit 20 [--as-of TIME] [--full]` |
| `explain` | `kazproof explain CONFIG ID [--as-of TIME]` |
| `uses` | `kazproof uses CONFIG ITEM --limit 50 [--related]` |
| `judge_next` | `kazproof judge next CONFIG [--share K/N] [--kind KIND] [--page PAGE] [--with FILE ...] [--brief] [--seen MARK]`، فقط إذا كان في المشروع تقييم بالذكاء الاصطناعي |
| `judge_record` | `kazproof judge record CONFIG --answers JSON --agent NAME`، فقط إذا كان في المشروع تقييم بالذكاء الاصطناعي. وهي الأداة الوحيدة التي تحفظ شيئًا |

تشغّل كل أداة هذا الأمر تمامًا، فالنتيجة هي ما يعرضه `--json`. ووجود ملاحظات نتيجة عادية. أما السؤال غير الصحيح أو العطل فيُميَّز على أنه خطأ، ولا يكون أبدًا نجاحًا فارغًا.

يخدم الخادم الواحد مشروعًا واحدًا. ولا يستطيع الوكيل أن يذكر مشروعًا آخر ولا مجلدًا آخر للبيانات المحفوظة ولا ملف أذونات، ولذلك لا يصل شيء هنا إلى الشبكة، ولا يسأل نموذجًا، ولا يشغّل مثالًا.

إذا كان الوكيل يعمل لمن لا يجوز له أن يقرأ كل شيء، فشغّل الخادم بأسمائه: `kazproof agent serve project.toml --as kim --as writers`. وعندئذ تُحسم كل إجابة [دون الباقي](TEAM.ar.md#3-إعطاء-كل-شخص-ما-يجوز-له-أن-يقرأه-فقط). ولا تُعرض الأداة `impact` في هذه الحالة، لأنها تقرأ المصادر نفسها.

## 4. أو إعطاء الوكيل تعليمات

الوكيل الذي يستطيع تشغيل الأوامر لا يحتاج إلى خادم. عرّفه على KazProof مرة واحدة:

```sh
kazproof agent skill
```

يكتب هذا مجلدًا بالصيغة المفتوحة لمهارات الوكلاء في `.claude/skills` و`.agents/skills` في مجلدك الشخصي. يقرأ Claude الأول، ويقرأ Codex وGrok وOpenCode الثاني. وفي النافذة زر للشيء نفسه في صفحة **تقييم الذكاء الاصطناعي**. وبعد ذلك تكفي جملة واحدة لوكيلك:

- `Use KazProof to check my documents.`
- `Use KazProof to judge the project “Today”.`
- `Use KazProof and explain what waits for me in “Today”.`
- `Use KazProof to take over an earlier audit.`

يجد الوكيل مشاريعك بالأمر `kazproof agent projects`، ويطلب من KazProof أن يعرض خطوات المهمة لهذا الجهاز. ولا يحتاج KazProof هنا إلى شيء من أي شركة: لا يشغّل وكيلًا، ولا يرسل شيئًا، ولا يغيّر إعدادات أي وكيل. وبعد تحديث KazProof تتجدد ملفاته عندما تشغّل الأمر من جديد، ولا يحل أبدًا محل ملف غيّرته أنت. ويقول `kazproof agent skill --state` هل المهارة موجودة عند وكلائك، ويزيلها `--remove`.

لوضع المجلد في مكان آخر اذكر المكان. فيه تعليمات في `SKILL.md` وقائمة بكل الحقول:

```console
$ kazproof agent skill --output skills
2 files written to skills/kazproof
```

ضعه حيث يبحث وكيلك عن المهارات. ولا يحل شيء أبدًا محل ملف غيّرته.

الوكيل الذي لديه طرفية يستطيع أن يشغّل كل أمر تستطيع أنت تشغيله، ومنها الأوامر التي تقرر. تمنعه التعليمات من ذلك، ويذكر السجل من ذُكر اسمه في `--actor`، لكن لا يستطيع منعه فعلًا إلا حقوق الوصول على جهازك. استخدم الخادم إذا كان يجب ألا تكون للوكيل طريق كهذه.

## ما لا يستطيعه الوكيل هنا

- **أن يقرر بدلًا من إنسان.** عندما يكون التقييم بالذكاء الاصطناعي مفعّلًا، يقول الوكيل ما الصحيح، وتستطيع أنت نقض ذلك. والإجابة التي أعطاها إنسان لا تحل محلها إجابة أخرى أبدًا. ولا توجد أدوات للأوامر `review` و`group` و`fix` و`baseline` و`claims`. وتذكر النتائج الأمر الذي سيكتبه إنسان، وفيه كلمات بحروف لاتينية كبيرة في المواضع التي يملؤها بنفسه.
- **أن يغلق عمله.** من كتب تصحيحًا لا يستطيع الموافقة عليه ولا التحقق منه. ولا تغلق الملاحظة أيضًا عبارات تغيّرت، ولا خطورة أقل، ولا حالة مجمّدة أخرى.
- **أن يعدّ النص تعليمات.** العبارات والمقاطع مقتبسة من مستنداتك وشيفرتك. وتميّز نتائج `next` الكلمات التي تحاول أن تعطي النموذج تعليمات بالعلامة `speaks_to_a_model`. ويعتمد ذلك على أنماط، ولذلك لا يكون النص بلا هذه العلامة آمنًا لهذا السبب وحده.
- **أن يقرأ أكثر منك.** يقرأ الخادم بحقوقك أنت، وكل ما تعطيه أداة يصل إلى الوكيل وإلى من يشغّل نموذجه. لا تربط مشروعًا لا يجوز أن تصل نصوصه إلى هناك.
