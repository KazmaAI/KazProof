"""What the check of the judge's answers says, in Arabic. `sentences` joins it with the others."""
from __future__ import annotations

JUDGING = {
    # Why an answer was refused
    "--agent expects a name with at most {n} characters": "يلزم اسم للوكيل، وأقصى عدد لأحرفه: {0}", "a conflict needs two proofs, one from each side": "يحتاج التعارض إلى دليلين، واحد من كل طرف.",
    'a part is an object with "subject", "verdict" and "reason"': "لكل جزء ثلاثة حقول: \u2066subject\u2069 و\u2066verdict\u2069 و\u2066reason\u2069.", "a part names its words in subject, and its verdict is one of {path}": "يذكر كل جزء كلماته في \u2066subject\u2069، ويكون حكمه واحدًا من هذه: {0}",
    'a proof is an object with "file", "line" and "quote"': "لكل دليل ثلاثة حقول: \u2066file\u2069 و\u2066line\u2069 و\u2066quote\u2069.", "also is a list with ids": "الحقل \u2066also\u2069 قائمة بمعرّفات البنود.", "an answer is an object": "الإجابة كائن له حقول.", "an answer names its id": "يجب أن تذكر الإجابة معرّف بندها.",
    "change expects one of {path}": "يقبل الحقل \u2066change\u2069 واحدًا من هذه: {0}",
    "contradicted says that this sentence is wrong, so its page, the rule or the code has to change. If only the other page is wrong, this sentence is supported": "تعني \u2066contradicted\u2069 أن هذه العبارة خاطئة، فيجب تغيير صفحتها أو القاعدة أو البرنامج. إذا كانت الصفحة الأخرى وحدها خاطئة، فهذه العبارة صحيحة.",
    "insufficient needs the files that you read, in looked, as SOURCE/PATH. The verdict waits again when one of them changes": "تحتاج \u2066insufficient\u2069 إلى الملفات التي قُرئت، في الحقل \u2066looked\u2069 بالشكل \u2066SOURCE/PATH\u2069. وإذا تغيّر أحدها انتظر السؤال حكمًا جديدًا.",
    "line is no line number": "قيمة \u2066line\u2069 ليست رقم سطر.", "looked is a list with names of files": "الحقل \u2066looked\u2069 قائمة بأسماء ملفات.", "nothing has to change if the verdict is {path}. Use none": "لا يلزم تغيير شيء مع الحكم {0}. اكتب \u2066none\u2069.",
    "partial needs its parts: what is shown, and what is not": "تحتاج \u2066partial\u2069 إلى أجزائها: ما هو مثبت وما ليس مثبتًا.", "something is wrong, so say in change what has to change: page, rule or code": "يوجد خطأ، فاذكر في \u2066change\u2069 ما يجب تغييره: الصفحة أو القاعدة أو البرنامج.",
    "something is wrong, so severity expects one of {path}": "يوجد خطأ، فيلزم ذكر درجة خطورته: {0}", "the proof from {path} quotes no words": "لا يقتبس الدليل من {0} أي كلمات.", "the sentence itself is no proof of itself. Quote what shows it": "لا تثبت العبارة نفسها بنفسها. اقتبس ما يثبتها.",
    "the sentence or the lines beside it are not those of the package. Take the item again": "تغيّرت العبارة أو الأسطر المجاورة لها منذ إعداد الحزمة. اطلب البند من جديد.",
    "there is no field {path}. The fields are {path}": "لا يوجد حقل اسمه {0}. الحقول هي: {1}", "this file has two different answers for it. The first one counts": "في الملف إجابتان مختلفتان عن هذا البند. تُحتسب الأولى.",
    "this item asks about two texts. Use one of {path}": "يسأل هذا البند عن نصين. استخدم واحدًا من هذه: {0}", "this item asks whether one sentence is right, so {path} is no answer. Use one of {path}": "يسأل هذا البند هل عبارة واحدة صحيحة، فلا تصلح {0} إجابة. استخدم واحدًا من هذه: {1}",
    "verdict expects one of {path}": "يقبل الحقل \u2066verdict\u2069 واحدًا من هذه: {0}", "a verdict needs a reason": "يلزم سبب لكل حكم.", "{path} is no text": "الحقل {0} ليس نصًا.", "{path} holds half of a sign": "في الحقل {0} نصف رمز.",
    "{path} changed since the last check, run kazproof watch first and record the same file again. Items that did not change are taken then": "تغيّر منذ آخر فحص: {0}. أعد الفحص أولًا، ثم سجّل الملف نفسه من جديد. تُقبل عندئذ البنود التي لم تتغير.",
    "{path} has more than {n} characters": "الحقل {0} أطول من الحد، والحد بالأحرف: {1}", "{path} is no list with at most {n} entries": "الحقل {0} ليس قائمة ضمن الحد، وأقصى عدد لعناصرها: {1}",
    "{path} is no captured file of the project. Did you mean {path}": "لم يُقرأ في المشروع ملف باسم {0}. هل المقصود {1}؟", "{path} is no captured file of the project. Name it as SOURCE/PATH": "لم يُقرأ في المشروع ملف باسم {0}. اكتبه بالشكل \u2066SOURCE/PATH\u2069.",
    "{path} is the name of several files: {path}. Name one of them like this": "يوجد أكثر من ملف باسم {0}: {1}. اذكر واحدًا منها بهذا الشكل.",
    "{path} judged it already: {path}. A person decides between two judges, with kazproof review decide": "سبق أن حكم «{0}» في هذا البند: {1}. إذا اختلف حكمان فالقرار لشخص.",
    "{path} needs a proof: the exact words that show it, with their file and line": "يحتاج الحكم {0} إلى دليل: الكلمات التي تثبته بنصها، مع ملفها وسطرها.", "{path} could not be read, so nothing in it is a proof: {said}": "تعذّرت قراءة {0}، فلا يصلح شيء فيه دليلًا: {1}",
    "{quoted} is only a part of a longer word or number in {path}. Quote the whole of it": "{0} جزء من كلمة أو رقم أطول في {1}. اقتبس النص كاملًا.",
    "{quoted} stands {n} times in {path}, and not in line {n}. Name the line": "يتكرر {0} في {2}، وعدد المرات: {1}، وليس في السطر {3}. اذكر السطر.", "{quoted} stands {n} times in {path}, in the lines {path}, and not in line {n}. Name the line": "يتكرر {0} في {2}، وعدد المرات: {1}، والأسطر: {3}. وليس في السطر {4}. اذكر السطر.",
    "{quoted} stands {n} times in {path}, in the lines {path}. Name the line": "يتكرر {0} في {2}، وعدد المرات: {1}، والأسطر: {3}. اذكر السطر.", "{quoted} stands {n} times in {path}, in the lines {path}. Quote more words": "يتكرر {0} في {2}، وعدد المرات: {1}، والأسطر: {3}. اقتبس كلمات أكثر.",
    "{quoted} stands {n} times in {path}. Name the line": "يتكرر {0} في {2}، وعدد المرات: {1}. اذكر السطر.", "{quoted} stands {n} times in {path}. Quote more words": "يتكرر {0} في {2}، وعدد المرات: {1}. اقتبس كلمات أكثر.",
    "{quoted} does not stand in {path}. {said}": "لا يوجد {0} في {1}. {2}",
    "There they stand with other quotation marks, dashes or capital letters. Copy them exactly": "توجد الكلمات هناك بعلامات تنصيص أو شرطات أو أحرف كبيرة مختلفة. انسخها بنصها.", "Nothing similar stands there": "لا يوجد هناك ما يشبهه.",
    "no item has this id. Copy it from the package": "لا يوجد بند بهذا المعرّف. انسخه من الحزمة.", "a person decided this, and the judge never replaces that": "قرر شخص ذلك، ولا يغيّر الذكاء الاصطناعي قرار شخص.", "a person answered this, and the judge never replaces that": "أجاب شخص عن ذلك، ولا يغيّر الذكاء الاصطناعي إجابة شخص.",
    "this does not wait for the judge any more, because the documents changed or a person took it": "لم يعد هذا البند ينتظر حكمًا، لأن المستندات تغيّرت أو تولاه شخص.",
    # Remarks beside an answer that was stored
    "no proof comes from a source that decides, only from pages": "لا يأتي أي دليل من مستند مرجعي، بل من صفحات فقط.", "{quoted} has other spaces or line breaks in {path}. The words are the same": "تختلف المسافات أو فواصل الأسطر في {0} داخل {1}. الكلمات نفسها.",
    "{quoted} stands in line {n} of {path} and not in line {n}. The right line is stored": "يوجد {0} في السطر {1} من {2} وليس في السطر {3}. حُفظ السطر الصحيح.",
    # The package
    "No rule could tell what kind of sentence this is.": "لم تستطع أي قاعدة تحديد نوع هذه العبارة.", "No rule found anything that speaks of this sentence.": "لم تجد أي قاعدة ما يتحدث عن هذه العبارة.", "found by its words": "عُثر عليه بكلماته", "this page in the other language, the place that fits best": "هذه الصفحة باللغة الأخرى، في الموضع الأنسب",
    "{x} judged it before, and since then something changed. {said} Its reason was: {said}": "سبق أن حكم «{0}» في هذه العبارة، ثم تغيّر شيء. {1} وكان السبب: {2}",
    # The commands
    "The judge is on": "حكم الذكاء الاصطناعي يعمل.", "The judge is off": "حكم الذكاء الاصطناعي متوقف.", "The judge is on. Nothing was checked yet": "حكم الذكاء الاصطناعي يعمل. لم يُفحص شيء بعد.", "The judge is off. Nothing was checked yet": "حكم الذكاء الاصطناعي متوقف. لم يُفحص شيء بعد.",
    "The judge is on already": "حكم الذكاء الاصطناعي يعمل من قبل.", "The judge is off already": "حكم الذكاء الاصطناعي متوقف من قبل.", "a file with answers has at most 4 MB": "الحد الأقصى لملف الإجابات 4 ميغابايت.", "name one file with answers, or - for the standard input": "حدّد ملفًا واحدًا فيه الإجابات.",
    "the file holds no answer": "لا توجد إجابات في الملف.", "the file with answers is no text in UTF-8": "ملف الإجابات ليس نصًا بترميز UTF-8.", "stopped after {x}, the verdicts so far are kept": "توقف العمل بعد: {0}. حُفظت الأحكام التي صدرت حتى الآن.",
    "only a project that was checked can be explained. Name its project file": "لا يمكن شرح إلا مشروع سبق فحصه. حدّد ملف المشروع.", "only a project that was checked can be judged. Name its project file": "لا يمكن الحكم إلا في مشروع سبق فحصه. حدّد ملف المشروع.",
    "Judged by AI: {said}": "بحكم الذكاء الاصطناعي: {0}", "the judge was switched on": "شُغّل حكم الذكاء الاصطناعي", "the judge was switched off": "أُوقف حكم الذكاء الاصطناعي",
}
