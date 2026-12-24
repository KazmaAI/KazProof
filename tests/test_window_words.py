"""The words of the window. One idea has one word on every page and in the reports, and no text promises that documents are right.

The rules stand in `support/wording.py`. Here is a sample for each entry of its lists, written a second time on purpose: an entry that gets lost has to make a test fail.
To see what breaks the rules in another tree or folder of texts: `python -B tests/test_window_words.py TREE…`
"""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import get_args, get_type_hints
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing
from kazproof.domain.records import Claim
from kazproof.interfaces.window import server
from kazproof.report.texts import SENTENCES, TEXTS, VALUES
from support import wording
from support.wording import ALONE, APPROVALS, AVOID, AVOID_ARABIC, KINDS, ORDERS, RELATIONS, RULES, SPELLING, WORDS, avoided, bare, broken, developer, numbers, orders, plain, promise, read, signs, spelling, states, translated, words

FOLDER = server.WEB / "texts"

# Idea: an English text, the right Arabic one, and one with another word.
IDEAS = {
    "document": ("Open the document.", "افتح المستند.", "افتح الورقة."), "document that decides": ("Name the document that decides.", "حدّد المستند المرجعي.", "حدّد المستند الأول."), "source": ("Add a source.", "أضف مصدرًا.", "أضف موردًا."),
    "statement": ("Read the statements.", "اقرأ العبارات.", "اقرأ الجمل."), "passage": ("Both passages", "المقطعان", "النصان"), "evidence": ("Show the evidence", "عرض الدليل", "عرض السند"), "answers": ("No answers yet", "لا توجد إجابات بعد", "لا توجد ردود بعد"),
    "check again": ("Since the last check", "منذ آخر فحص", "منذ آخر مرة"), "earlier audit": ("Import an earlier audit", "استيراد تدقيق سابق", "استيراد عمل سابق"), "finding": ("Findings", "الملاحظات", "النقاط"), "problem": ("What the problem is", "ما المشكلة", "ما الأمر"),
    "difference": ("The difference", "الاختلاف", "الأمر"), "contradict": ("They contradict each other.", "يتعارض هذا مع ذاك.", "ينفي هذا ذاك."), "open question": ("Open questions", "الأسئلة المفتوحة", "أمور مفتوحة"), "incomplete check": ("The check is incomplete.", "الفحص غير مكتمل.", "الفحص لم ينته."),
    "severity": ("Severity", "الخطورة", "الدرجة"), "decision": ("Your decision", "قرارك", "رأيك"), "confirm": ("Confirm", "تأكيد", "نعم"), "accept for a time": ("Accept for a time", "قبول مؤقت", "سماح مؤقت"), "postpone": ("Postpone", "تأجيل", "لاحقًا"), "dismiss": ("Dismiss", "استبعاد", "إسقاط"),
    "withdraw": ("Withdraw", "سحب", "تراجُع عنه"), "reason": ("Reason", "السبب", "الشرح"), "cause": ("One cause", "سبب واحد", "أصل واحد"), "responsible": ("Responsible", "الجهة المسؤولة", "الجهة"), "correction": ("Correction", "التصحيح", "التعديل"), "proposal": ("Proposed", "مقترح", "مطروح"),
    "approve a correction": ("Approve the correction", "الموافقة على التصحيح", "اعتماد التصحيح"), "approve a state": ("Approve this state", "اعتماد هذه الحالة", "تثبيت هذه الحالة"), "reject": ("Reject", "رفض", "رد"), "verify": ("Verify it", "التحقق منه", "النظر فيه"),
    "freeze": ("Freeze", "تجميد", "حفظ"), "exception": ("One exception", "استثناء واحد", "حالة واحدة"), "go back to an earlier state": ("Go back to an earlier state", "الرجوع إلى حالة سابقة", "عودة إلى حالة سابقة"), "backup": ("New backup", "نسخة احتياطية جديدة", "حفظ جديد"),
    "restore": ("Restore", "استعادة", "إرجاع"), "permission": ("Permissions", "الأذونات", "المسموح"), "settings": ("Settings", "الإعدادات", "الخيارات"), "language": ("Language", "اللغة", "اللسان"), "translation": ("Translation", "الترجمة", "النقل"), "version": ("Version", "النسخة", "الصيغة"),
    "project": ("Project", "المشروع", "العمل"), "folder": ("Folder", "المجلد", "المكان"), "file": ("Two files", "ملفان", "اثنان"), "report": ("Report", "التقرير", "البيانات"), "summary": ("Summary", "الملخص", "الموجز"), "dashboard": ("Dashboard", "لوحة المتابعة", "اللوحة"),
    "overview": ("Overview", "نظرة عامة", "لمحة"), "history": ("History", "السجل", "الماضي"), "limits": ("The limits", "الحدود", "القيود"), "scope": ("Scope", "النطاق", "المجال"), "computer": ("On this computer", "على هذا الجهاز", "هنا"), "download": ("Download", "تنزيل", "جلب"),
    "install": ("Install", "تثبيت", "وضع"), "delete": ("Delete", "حذف", "محو"), "terminal": ("In a terminal", "في الطرفية", "في نافذة"), "scanned page": ("Scanned", "ممسوحة ضوئيًا", "مصوّرة"),
}
# The words of AVOID and AVOID_ARABIC that have to be found, row by row, and the advice for them.
REPLACED = (
    ("document that decides", "governing governs authority authorities authoritative"), ("source", "input inputs corpus corpora"), ("statement", "claim claims assertion assertions"), ("passage", "snippet snippets chunk chunks"),
    ("place", "location locations"), ("evidence", "proof proofs"), ("answer", "verdict verdicts"), ("check", "scan scans"), ("finding", "issue issues bug bugs defect defects"), ("difference", "diff diffs delta deltas"),
    ("severity", "priority priorities"), ("decision", "judgement judgment"), ("confirm", "triage triaged"), ("accept for a time", "waive waiver snooze suppress suppressed ignore ignores ignored ignoring"), ("postpone", "defer deferred"),
    ("withdraw, or take back", "revoke revoked"), ("cause", "root·cause root·causes"), ("the person, or the name", "assignee actor user users"), ("correction", "remedy remediation patch patches fix fixes"), ("reject", "decline declined"), ("verify", "validate validated"),
    ("apply, or install", "deploy deployed"), ("state", "baseline baselines snapshot snapshots"), ("approve", "promote promoted promoting promotion"), ("go back to an earlier state", "roll·back rolled·back rollback revert reverted"), ("backup", "dump dumps archive archives"),
    ("restore", "recover recovery"), ("settings", "preference preferences configure configuration"), ("words in several languages", "glossary glossaries term·list terms·list"), ("version", "build builds revision revisions"), ("project", "workspace workspaces"),
    ("folder", "directory directories"), ("history", "log logs"), ("limit", "threshold thresholds"), ("this computer", "machine machines host hosts"), ("download", "fetch fetched"), ("the window where commands are typed", "shell shells console consoles"), ("scanned page", "OCR"),
    ("what happened, and what to do", "invalid fail failed failure unknown·error unexpected·errors internal·error"), ("nothing", "please sorry oops simply just easy easily obviously"),
)
REPLACED_ARABIC = (
    ("مستند", "وثيقة وثائق"), ("مرجعي", "حاكم حاكمة مستند·معتمد المستند·المعتمد"), ("عبارة", "القول أقوال ادعاء ادعاءات بيان"), ("مقطع", "فقرة فقرات قطعة قطع"), ("دليل", "برهان براهين إثبات إثباتات"), ("إجابة، أو قرار", "جواب أجوبة حكم أحكام"),
    ("اختلاف", "فرق فروق فروقات تباين تباينات"), ("تعارض", "تناقض تناقضات"), ("مفتوح", "معلق معلقة"), ("غير مكتمل", "غير·كامل غير·كاملة غير·منته غير·منتهية ناقص ناقصة"), ("خطورة", "أهمية شدة أولوية"), ("قبول مؤقت، أو استبعاد", "تجاهل يتجاهل نتجاهل متجاهل"),
    ("السبب", "مبرر مبررات"), ("السبب المشترك", "جذر·المشكلة السبب·الجذري أصل·المشكلة"), ("الجهة المسؤولة", "المالك للمالك مكلف"), ("تصحيح", "إصلاح إصلاحات ترقيع"), ("الموافقة، أو الاعتماد", "تصديق"), ("طبق", "نفذ نفذت"), ("حالة", "لقطة لقطات"),
    ("اعتماد", "ترقية موافقة·على·حالة الموافقة·على·الحالة الموافقة·على·هذه·الحالة"), ("رجوع، أو استعادة", "تراجع استرجاع"), ("إذن", "رخصة رخص صلاحية صلاحيات تصريح تصاريح"), ("إعدادات", "تكوين تكوينات ضبط"), ("المصطلحات بعدة لغات", "مسرد"),
    ("لوحة المتابعة", "لوحة·القيادة لوحة·التحكم"), ("حد", "عتبة عتبات"), ("جهاز", "حاسوب حواسيب كمبيوتر كومبيوتر"), ("تنزيل", "تحميل"), ("تثبيت", "تنصيب"), ("إزالة", "حذف·التثبيت إلغاء·التثبيت"), ("ما حدث، وما يلزم عمله", "فشل فشلت يفشل خطأ·غير·معروف خطأ·غير·متوقع"),
    ("كلمة عربية", "سيرفر توكن كاش باكاب أوكي لينك"), ("لا شيء", "ببساطة بكل·سهولة بسهولة من·فضلك رجاء عذرا نأسف آسف"),
)
ALONE_SAID = (("findings", "Problems", "Problems: {count}"), ("what happened, and what to do", "Error", "Errors", "Error: {name}"), ("the verb of what happens", "OK", "Okay", "Submit", "Yes"), ("الملاحظات", "المشكلات", "مشكلات", "المشكلات: {count}"),
              ("ما حدث، وما يلزم عمله", "خطأ", "الخطأ", "خطأ: {name}"), ("السبب", "السبب المذكور"), ("اسم ما يحدث", "موافق", "حسنًا"))
MISSPELLED = """الى او اي ان اذا انت الان لان فى علي إلي حتي التى الذى هذة لاكن شئ شىء اضافة الغاء ايقاف اغلاق اعدادات الاعدادات اعادة ازالة انشاء انهاء اظهار ادخال اجابة الاجابة الادلة اخطاء الاخطاء ابدا اولا مسئول المسئولة إختيار
    إستعادة إستخدام إعتماد إقتراح الإختلاف الإعتماد"""
BRITISH = "colour colours behaviour behaviours centre centres catalogue catalogues licence licences organise recognised summarising generalises analyse analyses analysed programme programmes grey judgement judgements"
PROGRAMMERS = """null undefined NaN none·type API URL URI HTTP CLI JSON ID IDs UUID SHA hash job jobs token tokens payload cache server localhost boolean regex stacktrace stack·trace debug stdout stderr exit·code repository repo commit commits selector selectors
    binding bindings artifact artifacts receipt receipts occurrence occurrences disposition locale parse parsed parser timeout backend frontend endpoint callback config param params arg args TODO FIXME XXX TBD lorem ipsum foo asdf Server Token Payload"""
ORDERED = """احفظ افتح اختر أضف اعرض أظهر أخفِ انسخ ألصق احذف أزل ألغ أغلق أوقف أنهِ ابدأ افحص حاول أعد كرّر اذهب انتقل ارجع عد استمر واصل تابع تخطَّ تخطى انتظر اكتب اقرأ انظر شاهد استعرض اطّلع استخدم استعمل استبعد اقبل ارفض وافق أوافق اعتمد اسحب
    اقترح أجّل صنّف صفِّ رشّح رتّب افرز اشرح وضّح أكمل قرّر احسم قيّم لخّص علّق جمّد قارن حدّد أنشئ اصنع أدخل أدرج أحضر استورد ثبّت نزّل حمّل شغّل فعّل عطّل أطلق جرّب استعد استرجع استبدل بدّل أعدّ جهّز خصّص عيّن سمِّ دع ضع اجعل اسمح امنع اترك أبقِ احتفظ
    خذ حوّل تحقق تأكد راجع عدّل غيّر حدّث انقل ارفع اربط افصل اقسم ادمج اجمع وزّع ترجم احسب اعترض تخلَّ أكّد ابحث صدّر اطبع سجّل املأ صحّح طبّق أرسل شارك انشر قل اسأل اطلب أجب اضغط انقر ادخل اخرج نظّف وسّع كبّر صغّر تعرّف افهم اتبع استخرج"""
BUTTONS = """accept add adjust allow answer apply approve arrange ask assign back·up begin bring cancel change check choose classify clear close collect combine compare complete confirm connect continue convert copy correct count create decide define delete describe dismiss
    download edit enter exclude explain export extend fill filter find finish follow freeze give go hide import improve include install join keep leave let link list load look make mark merge move name open order paste pick postpone prepare press print propose protect publish put
    quit rate read record·the record·this record·a record·an refresh reject remove rename repair repeat replace request reset restore resume retry review run save say search see select send set settle share show skip sort split start stop store suggest switch take test tick
    translate try turn type undo unlink update upgrade use verify view wait withdraw write"""

# Each one breaks exactly this rule.
CONTROLS = {
    "words": [("This finding is new.", "هذه المشكلة جديدة."), ("The note is kept.", "تبقى الملاحظة محفوظة."), ("Approve the correction", "اعتماد التصحيح"), ("Every part was seen.", "شمل التدقيق كل جزء."), ("The audit ends.", "ينتهي التدقيق.")],
    "avoided": [("The governing document", "المستند الذي يحسم"), ("Choose a folder.", "قم باختيار مجلد."), ("And do it.", "وقم به."), ("Accept for a time", "تجاهل مؤقت، أي قبول مؤقت"), ("Who has to act", "المالك"), ("No limits", "بلا حدود ولا عتبات")],
    "spelling": [("Go to the folder.", "انتقل الى المجلد."), ("For example this one.", "مثلاً هذا."), ("The colour of the page", "لون الصفحة"), ("And if it is empty.", "واذا كان فارغًا.")],
    "promise": [("Your documents are correct.", "قُرئت مستنداتك."), ("All documents were read.", "مستنداتك سليمة.")],
    "signs": [("Which one?", "أيها."), ("It is kept.", "يبقى محفوظًا")],
    "translated": [("KazProof", "KazProof"), ("Page 1", "1"), ("Choose a page.", "اختر page."), ("Choose one.", "اختر برنامج Docker."), ("فتح", "فتحه")],
    "length": [(" ".join(["word"] * 29) + ".", "جملة."), ("One two three four five. " * 15 + "End.", "جملة."), (" ".join(["word"] * 15), "عنوان")],
    "developer": [("The token is missing.", "الرمز غير موجود."), ("Set max_size.", "حدّد الحجم."), ("Set maxSize.", "حدّد الحجم."), ("A <b>big</b> sign", "علامة كبيرة"), ("Use ${name}.", "استخدم الاسم."), ("Use {{name}}.", "استخدم الاسم."), ("Use %s here.", "استخدم الاسم."),
                  ("Use {} here.", "استخدم الاسم."), ("It is [object Object].", "هذا هو.")],
    "numbers": [("{count} pages", "الصفحات: {count}"), ("Pages: {count}", "{count} صفحات")],
    "orders": [("Save", "احفظ"), ("Try again", "حاول مرة أخرى"), ("Change it", "غيّره"), ("Choose a folder…", "اختر مجلدًا…"), ("Close the page?", "هل تغلق الصفحة؟")],
    "states": [("Important", "مهمة"), ("High", "كبيرة")],  # of x.severity.High
}
GOOD = [
    ("Findings: {count}", "الملاحظات: {count}"), ("Show {count} more", "عرض {count} أخرى"), ("{number} of {total}", "{number} من {total}"), ("{size} MB", "{size} ميغابايت"), ("{names} was read.", "قُرئ {names}."), ("Delete this backup?", "هل تريد حذف هذه النسخة الاحتياطية؟"),
    ("Is this the right folder?", "هل هذا هو المجلد الصحيح؟"), ("Is it kept?", "هل تبقى محفوظة؟"), ("Choose a folder. Then press “Check now”.", "اختر مجلدًا. ثم اضغط «الفحص الآن»."), ("Save", "حفظ"), ("Stopped", "أُوقف"), ("Approved by", "وافق عليه"), ("You allow KazProof to read it.", "أنت تسمح لـ KazProof بقراءته."),
    ("Type “winget search git” there.", "اكتب «winget search git» هناك."), ("It holds the file archive.json or a path such as C:\\ or /.", "فيه الملف archive.json أو مسار مثل C:\\ أو /."), ("Approve the correction", "الموافقة على التصحيح"), ("Approve this state", "اعتماد هذه الحالة"),
    ("A file with the option --no-index", "ملف مع الخيار \u200e--no-index\u200e"), ("KazProof’s own folder", "مجلد KazProof نفسه"), ("Fill in this field: {name}", "املأ هذا الحقل: {name}"), ("I accept the terms.", "أوافق على الشروط."), ("As a PDF file", "بصيغة PDF"),
    ("Counting the pages", "عدّ الصفحات"), ("Count the pages", "عدّ الصفحات"), ("Row 3", "صفّ 3"), ("About KazProof", "حول KazProof"), ("Record of changes", "سجل التغييرات"), ("Not found", "غير موجود"), ("Skip", "تخطٍّ"), ("Take the pages", "أخذ الصفحات"), ("Show the first one", "أول ما يُعرض"),
    ("KazProof has no proof for it.", "لا دليل لدى KazProof على ذلك."), ("Denial", "الإثبات أو النفي"), ("Where the two differ", "التناقض"), ("You see what will happen.", "سترى ما سيحدث بالضبط."), ("Show why it stands", "بيان سبب بقائه"), ("yes", "نعم"), ("A note about a finding", "تعليق على الملاحظة"), ("Whether it was changed", "هل تغيّر ذلك"), ("Choose this one", "اِختيار هذا"),
    ("This sentence has more words than a label may have, but it ends with a full stop.", "تزيد كلمات هذه الجملة على كلمات العنوان، لكنها تنتهي بنقطة."), ("Audit report", "تقرير التدقيق"), ("Compared with", "مقارنةً بـ"), ("Audit summary", "ملخص التدقيق"), ("This audit was imported before.", "استُورد هذا التدقيق من قبل."),
    ("A sentence with “quotes” (and more) stands here.", "جملة فيها «اقتباس» (وأكثر) هنا."), ("Reading…", "جارٍ القراءة…"), ("It is 3, not 4: that one.", "هو 3 لا 4: ذاك."), ("The page speaks about {name}, and {value} is new.", "تتحدث الصفحة عن {name}، و{value} جديد."),
]
# Every one of these promises that documents are right, or that KazProof decides.
PROMISES = """If the list is empty, your documents are correct.|If this list is empty, everything is right.|If this list is empty everything is right.|Everything is correct, so you do not have to do anything.|Your documents are correct and do not need a change.
    No errors were found after all documents were checked.|In what was checked, everything is right.|KazProof decides which document is right.|KazProof corrects your documents.|KazProof can correct them.|Every page was judged by KazProof.|The result is clean.|An empty list means that all documents are right.
    Nothing was found, which means that your documents are fine.|Nothing was found; everything is in order.|The check did not find anything, so everything is right.|Nothing was proven but all pages are right.|There is nothing to correct.|No finding is open, everything is fine.
    Until now everything is right.|Never worry, all pages are correct.|An error-free page|Free from mistakes|Clear of all errors|No more errors|There is nothing wrong|Nothing wrong was found|Nothing is wrong.|All pages are now correct|The text is accurate|This is guaranteed|A perfect result
    100 % correct|All clear|All good|Verified documents|Without mistakes|Zero errors|A flawless text|A faultless text|You can trust it.|You can rely on it.|Ready to publish|Safe to publish|Your project looks good.|The translation will be right.|It is not empty because all pages are right."""
PROMISES_ARABIC = """إذا كانت القائمة فارغة، فمستنداتك صحيحة.|إذا كانت القائمة فارغة فكل شيء صحيح.|كل شيء صحيح، ولا يلزم فعل شيء.|مستنداتك صحيحة ولا تحتاج إلى تغيير.|لم يُعثر على أي أخطاء بعد فحص كل المستندات.|يقرر KazProof أي المستندات صحيح.|يصحح KazProof مستنداتك.
    KazProof يصحح الأخطاء.|النتيجة نظيفة.|القائمة الفارغة تعني أن كل المستندات صحيحة.|لم يُعثر على شيء، وهذا يعني أن مستنداتك سليمة.|لم يُعثر على شيء وهذا يعني أن مستنداتك سليمة.|إن مستنداتك صحيحة.|لا تقلق، كل الصفحات صحيحة.|لا يظهر شيء لأن كل المستندات صحيحة.|لا توجد أي تناقضات في مستنداتك.
    لا توجد ملاحظات مفتوحة، كل شيء على ما يرام.|صفحة خالية من الأخطاء|نص خالٍ من أي خطأ|صفحات بلا أخطاء|بدون أي مشكلات|لا وجود لأخطاء هنا|لا أخطاء|لا يوجد أي خطأ|لم تظهر أي مشكلة|كل شيء سليم|المستندات كلها صحيحة|نتيجة مضمونة|فيما فُحص كل شيء صحيح.|نضمن النتيجة|نص مثالي|المستندات جاهزة للنشر|صفحة آمنة للنشر|حتى الآن كل شيء صحيح."""
# And these do not: they deny it, ask it, leave it to a person, or say what was checked.
HONEST = """No finding is open in what was checked.|This does not mean that your documents are right.|KazProof never calls a document free of errors.|No mistakes were found in what was compared.|No contradictions were found in the pages that were read.|Whether the text is accurate, only a person can say.
    Nobody can say it: not all pages are correct.|Nobody can say that all pages are correct.|An empty list does not prove that everything is right.|An empty list is no proof that all documents are correct.|You decide which document is right.|Decide which of the two documents is right.|Not every document is right.
    KazProof cannot know whether your documents are right.|KazProof does not decide which document is right.|KazProof never corrects a document.|This change adds no problem that these rules can find.|In what was checked, no mistakes were found.|If your documents are right, nothing changes.|Wait until every page is correct.|Nothing here says that a document is right.|The project file is not right."""
HONEST_ARABIC = """لا توجد ملاحظات مفتوحة فيما فُحص.|لا يعني هذا أن مستنداتك صحيحة.|لا يصف KazProof أي مستند أبدًا بأنه خالٍ من الأخطاء.|لا توجد أخطاء فيما قورن.|فيما فُحص لا توجد أخطاء.|لم يُعثر على تعارض في الصفحات التي قُرئت.|هل النص دقيق؟|ليست كل الصفحات صحيحة.|لا تثبت القائمة الفارغة أن كل شيء صحيح.
    القائمة الفارغة ليست دليلًا على أن كل المستندات صحيحة.|أنت تقرر أي مستند صحيح.|لا يعرف KazProof هل مستنداتك صحيحة.|لا يقرر KazProof أي مستند صحيح.|لا يصحح KazProof أي مستند أبدًا.|لا يضيف هذا التغيير أي مشكلة يمكن لهذه القواعد اكتشافها.|إذا كانت مستنداتك صحيحة، فلا يتغير شيء.
    انتظر حتى تصبح كل الصفحات صحيحة.|ملف المشروع غير صحيح.|لا يعرف أحد هل ما زالت هذه الصفحة صحيحة."""
# More forms of the same idea: English texts that need the word, others that do not, and Arabic texts that have it.
NEEDED = {
    "check again": "the·first·check the·last·check a·new·check the·next·check every·check each·check this·check an·incomplete·check check·now check·again check·once·more it·was·checked", "answers": "answers", "incomplete check": "an·incomplete·check the·check·is·incomplete the·check·was·incomplete",
    "confirm": "confirm confirmed confirms", "accept for a time": "accept accepts accepted accepting", "withdraw": "withdrew withdraws withdrawn the·approval·was·taken·back the·approval·is·taken·back take·the·approval·back take·this·approval·back", "correction": "corrections corrected",
    "approve a correction": "approve·the·correction approve·these·words approving·a·proposal", "verify": "verify verified verifies verification", "freeze": "freeze frozen froze", "go back to an earlier state": "go·back·to·an·earlier·state go·back·to·a·former·state", "limits": "the·limits these·limits new·limits own·limits no·limits", "report": "reports",
}
OTHER = {"check again": "it·can·be·checked", "answers": "answers·for", "accept for a time": "accept·the·terms accept·terms", "report": "reports·them reports·it reports·this", "file": "a·PDF·file", "withdraw": "it·was·taken·back"}
HAS_IT = {
    "document that decides": "المرجعي يحسم تحسم", "source": "مصادر", "passage": "مقطع مقاطع", "evidence": "أدلته", "answers": "إجابات يجيب", "check again": "فحوص", "difference": "يختلف اختلافات", "contradict": "تخالفها يتعارض التناقض", "open question": "سؤالًا·مفتوحًا السؤال·المفتوح الأسئلة·المفتوحة", "incomplete check": "غير·مكتمل لم·يكتمل",
    "confirm": "تأكيد مؤكدة أكّد", "accept for a time": "يقبل مقبولة", "postpone": "أجّل مؤجلة تأجيل", "withdraw": "سُحبت مسحوبة", "reason": "أسباب", "cause": "أسباب", "correction": "مصحَّحة تصحيحات", "approve a state": "معتمدة اعتماد", "reject": "مرفوض رفض", "freeze": "مجمّدة تجميد",
    "go back to an earlier state": "رجوع رجع", "backup": "احتياطية نسختك", "restore": "استعادة يستعيد استُعدت", "permission": "الإذن الأذونات", "version": "النسخة الإصدار", "project": "مشاريع", "report": "تقارير", "overview": "نظرة·عامة النظرة·العامة", "limits": "حدود حد", "computer": "أجهزة", "download": "تنزيل نزّل", "install": "تثبيت ثُبّت", "delete": "حذف محذوف",
}
# The parts of the longer rules: rule, whether it has to find something, a text with "@", and what stands there.
FORMS = (
    ("promise", True, "The page is free from @ errors.", "any all such"), ("promise", True, "A page without @", "errors any·errors"), ("promise", True, "There are @ errors.", "no zero 0 no·more no·other no·serious"), ("promise", True, "Nothing @", "wrong incorrect false is·wrong looks·wrong to·correct left·to·correct to·worry·about"),
    ("promise", True, "Your documents @ correct.", "is are was were look looks seem seems must·be will·be stay stays are·now are·all are·also are·both are·still are·quite are·completely in·the·folder·are"), ("promise", False, "Choose the documents which are right@", ". ,·then·go·on."),
    ("promise", True, "All @", "good clear fine right set"), ("promise", True, "Verified @", "document documents page pages"), ("promise", True, "You can @ it.", "trust rely·on"), ("promise", True, "It is @ to publish.", "safe ready"),
    ("promise", True, "KazProof @ your documents.", "decides judges corrects improves can·correct will·correct may·correct also·corrects then·corrects always·corrects itself·corrects can·decide"), ("promise", True, "It was @ by KazProof.", "decided corrected judged"),
    ("promise", True, "KazProof does not say much@ all pages are right.", ", ; ·and ·but ·so ·then ·because ,·which·means ·which·means ·that·means ·this·means"), ("promise", False, "Nobody asks whether @ right.", "documents·are the·page·is a·page·is an·answer·is your·page·is these·pages·are those·pages·are this·page·is that·page·is every·page·is each·page·is any·page·is all·pages·are both·pages·are two·pages·are some·pages·are one·page·is one·of·the·pages·is its·page·is their·page·is"),
    ("promise", False, "@ all pages are right.", "Not Ask·whether Ask·if Unless Wait·until Nobody·says No·one·says It·never·says It·cannot·say Nothing·says It·does·not·say It·does·not·always·say"), ("promise", False, "@ page is right.", "No Say·which"),
    ("promise", False, "No mistakes were found in @.", "what·was·checked what·could·be·compared the·pages·that·were·read all·the·pages·which·were·examined the·parts·that·were·looked·at"), ("promise", False, "It adds no problem @.", "that·these·rules·know"), ("promise", False, "@ no real difference.", "This·is That·is It·is"),
    ("promise", True, "الصفحة @ الأخطاء.", "خالية·من خالي·من خالٍ·من خالية·تمامًا·من خالية·من·كل"), ("promise", True, "صفحة @ أخطاء.", "بلا بدون دون بلا·أي لا لا·توجد لا·يوجد لا·يوجد·أي"), ("promise", True, "لم @ أخطاء.", "يُعثر·على تظهر يظهر يوجد توجد نجد يجد·KazProof تظهر·أي"),
    ("promise", True, "المستندات @.", "صحيحة كلها·صحيحة الآن·كلها·صحيحة صحيحان صحيحتان"), ("promise", True, "@ KazProof ذلك.", "يقرر يصحح يحسم ويقرر"), ("promise", True, "KazProof @ ذلك.", "يقرر يصحح يحسم"), ("promise", True, "أصبح @ صحيحًا.", "مستندك مستندكم مستنده مستندها مستندنا"), ("promise", True, "هي @ للنشر.", "جاهزة جاهز آمنة آمن"),
    ("promise", False, "الصفحات @ صحيحة.", "غير ليست لا·تبدو لم·تكن لن·تكون"), ("promise", True, "لا يقول KazProof الكثير@ كل الصفحات صحيحة.", "، ؛ ·لذلك ·لأن ·لكن ·ولكن ·بل ·إذن ·هذا·يعني ·وهذا·يعني ·مما·يعني ·ما·يعني ·ذلك·يعني ·وذلك·يعني"),
    ("promise", False, "نسأل هل @ صحيحة.", "الصفحات كل·الصفحات كلتا·الصفحات جميع·الصفحات هذه·الصفحات تلك·الصفحات أي·صفحات بعض·الصفحات هي·صفحات ما·زالت·الصفحات"), ("promise", False, "نسأل هل @ صحيح.", "هذا·المستند أن·المستند إن·المستند هو·مستند من·المستندات ما·زال·المستند"), ("promise", False, "لا @ خالٍ من الأخطاء.", "يصفه·بأنه يصفها·أحد·بأنه يصفهم·بأنه يصف·أحد·النص·بأنه"), ("promise", False, "@ كل الصفحات صحيحة.", "لا لم لن ليس ليست هل ما·لم·تكن إذا·كانت ما·إذا·كانت إن·كانت حتى·تكون حتى·تصبح لم·يقل·إن ولن·يقول·إن ليس·وعدًا·بأن ليست·دليلًا·على·أن فلا·يقول·إن"),
    ("promise", False, "لا توجد أخطاء @.", "فيما·فُحص في·ما·فُحص في·كل·ما·قورن في·الصفحات·التي·قُرئت في·المستند·الذي·قُرئ فيما·أمكن·فحصه يمكن·لهذه·القواعد·اكتشافها"),
    ("signs", True, "@ kept.", "it’s that’s there’s you’re we’re they’re i’m what’s who’s it’ll we’ve i’d it's isn’t 'so so'"), ("signs", True, "اختر @ هنا.", "هذا,·ثم «هذا»,·ثم محفوظً,·3 3,·ثم هذا; هذا? جهازـ·KazProof"), ("signs", False, "افتح @ الآن.", "لـ·KazProof لـKazProof لـ3 لـ«هذا»"),
    ("avoided", True, "نص @ هنا.", "مبرر المبرر للمبرر بالمبرر كالمبرر بمبرر لمبرر ومبرر فالمبرر مبرره مبررها مبررهم مبررك مبرركم مبرري مبررا"), ("avoided", False, "@ هنا.", "بيان·سبب بيان·أن بيان·ما بيان·كيف التناقض التناقضات بالضبط بيانات"),
    ("orders", True, "@ الآن", "احفظ احفظه احفظها احفظهم احفظهما"), ("developer", False, "Look at @.", "C:/cache/token.txt --cache cache.txt server/token"),
)


def samples(text: str, between: str | None = None) -> list[str]:
    """One text with many samples. A raised dot stands for a space in one of them."""
    return [x.strip().replace("·", " ") for line in text.split("\n") for x in line.split(between) if x.strip()]


class RuleTests(unittest.TestCase):
    """Every rule finds what it is for, and leaves good texts alone."""

    def test_each_control_breaks_its_own_rule_only(self):
        self.assertEqual(list(CONTROLS), [r.__name__ for r in RULES])
        for rule, pairs in CONTROLS.items():
            for english, arabic in pairs:
                with self.subTest(rule, english=english, arabic=arabic):
                    key = "x.severity.High" if rule == "states" else "x.y"
                    self.assertEqual([name for _, name in broken({key: (english, arabic)})], [rule])

    def test_good_texts_pass(self):
        for number, pair in enumerate(GOOD):
            with self.subTest(pair):
                self.assertEqual(broken({f"x.{number}": pair}), {})

    def test_every_word_of_the_list(self):
        self.assertEqual(list(IDEAS), [idea for idea, *_ in WORDS])
        for (idea, wanted, example, forms), (english, right, wrong) in zip(WORDS, IDEAS.values(), strict=True):
            with self.subTest(idea):
                told = f"“{idea}” is “{example}”"
                self.assertIn(told, list(words("x", english, wrong)))
                self.assertEqual(list(words("x", english, right)), [])
                for form in example.split("، ") + samples(HAS_IT.get(idea, "")):
                    self.assertNotIn(told, list(words("x", english, form)), form)
                for text in samples(NEEDED.get(idea, "")):
                    self.assertIn(told, list(words("x", text, "كلمة أخرى")), text)
                for text in samples(OTHER.get(idea, "")):
                    self.assertNotIn(told, list(words("x", text, "كلمة أخرى")), text)
        self.assertLessEqual({*NEEDED, *OTHER, *HAS_IT}, set(IDEAS))
        for note in samples("note notes hint hints comment comments"):
            self.assertEqual(list(words("x", f"Your {note}", "ملاحظتك")), ["“ملاحظة” is a finding and nothing else"])
        self.assertEqual(wording.spoken("Open C:/files/report {file} <report> --report report.pdf now").split(), ["Open", "now"])

    def test_every_form_of_the_longer_rules(self):
        rules = {r.__name__: r for r in RULES}
        for name, wanted, text, forms in FORMS:
            for form in samples(forms):
                said = text.replace("@", form)
                with self.subTest(name, text=said):
                    self.assertEqual(bool(list(rules[name]("x", *((said, "نص.") if said.isascii() or "’" in said else ("This one" if name == "orders" else "Text.", said))))), wanted)

    def test_every_word_that_another_one_replaces(self):
        for (_, good, _), (advice, said) in zip(AVOID, REPLACED, strict=True):
            self.assertEqual(good, advice)
            for word in samples(said):
                with self.subTest(word):
                    self.assertIn(f"“{word}”, write {good}", list(avoided("x", f"The {word} here.", "نص.")))
                    self.assertIn(f"“{word.capitalize()}”, write {good}", list(avoided("x", word.capitalize(), "نص.")))
        for (_, good, _), (advice, said) in zip(AVOID_ARABIC, REPLACED_ARABIC, strict=True):
            self.assertEqual(good, advice)
            for word in samples(said):
                for shape in (word, f"{word} هنا", f"و{word}"):
                    with self.subTest(shape):
                        self.assertTrue([x for x in avoided("x", "Text.", shape) if x.endswith(f"write {good}")])
                self.assertEqual(list(avoided("x", "Text.", f"س{word}س")), [], word)
        for (_, good), (advice, *said) in zip(ALONE, ALONE_SAID, strict=True):
            self.assertEqual(good, advice)
            for text in said:
                english, arabic = (text, "نص") if text.isascii() else ("Text", text)
                self.assertIn(f"“{plain(text)}” alone, write {good}", list(avoided("x", english, arabic)))
                self.assertEqual(list(avoided("x", f"See {english} here", f"انظر {arabic} هنا")), [])

    def test_spelling(self):
        self.assertEqual(samples(MISSPELLED), list(SPELLING))
        for word in samples(MISSPELLED):
            self.assertIn(f"“{word}”, write {SPELLING[word]}", list(spelling("x", "Text.", f"نص {word} نص.")))
        for word in samples(BRITISH):
            self.assertEqual(list(spelling("x", f"The {word} here.", "نص.")), [f"“{word}”, write it as the reports do"])

    def test_every_promise(self):
        for promised, honest, pair in ((PROMISES, HONEST, lambda x: (x, "نص")), (PROMISES_ARABIC, HONEST_ARABIC, lambda x: ("Text", x))):
            for text in samples(promised, "|"):
                with self.subTest(text):
                    self.assertTrue(list(promise("x", *pair(text))))
            for text in samples(honest, "|"):
                with self.subTest(text):
                    self.assertEqual(list(promise("x", *pair(text))), [])
        for bad in samples("errors error mistakes problems faults contradictions differences"):
            self.assertTrue(list(promise("x", f"There are no {bad} here.", "نص")), bad)
        for thing in samples("everything all both each documents file page texts translation statements result answers project sources figures"):
            for well in samples("right correct true fine good ok okay in·order accurate reliable consistent sound trustworthy"):
                self.assertTrue(list(promise("x", f"{thing} are {well}", "نص")), (thing, well))
        for bad in samples("أخطاء خطأ مشكلات مشكلة مشاكل عيوب عيب تعارض تعارضات تناقض تناقضات اختلافات"):
            self.assertTrue(list(promise("x", "Text", f"لا توجد {bad} هنا")), bad)
        for thing in samples("كل·شيء كلها كله جميعها كلاهما مستندك المستندات صفحة صفحات ملفاته نصوص النص ترجمة ترجمات العبارات نتيجة النتائج إجابات المصادر مشروعك"):
            for well in samples("صحيح سليمة مضبوط جيدة دقيق نظيفة موثوق متسقة تمام على·ما·يرام"):
                self.assertTrue(list(promise("x", "Text", f"{thing} {well}")), (thing, well))
        for word in samples("mean say said prove show call know tell claim guarantee confirm judge decide"):
            self.assertEqual(list(promise("x", f"This does not {word} that all pages are right.", "نص.")), [], word)
        for word in samples("proof promise guarantee sign"):
            self.assertEqual(list(promise("x", f"This is no {word} that all pages are right.", "نص.")), [], word)
        for word in samples("يعني يقول يثبت يظهر يصف يعد يضمن يؤكد يدل يعلم يعرف يزعم يحكم يبين"):
            self.assertEqual(list(promise("x", "Text.", f"لا {word} هذا أن كل الصفحات صحيحة.")), [], word)

    def test_every_sign(self):
        """One text for each finding, and only this finding."""
        good = ("It is kept.", "يبقى محفوظًا.")
        for english, arabic, told in (
            ('Choose "Open".', None, "straight quotes, write “…”"), ("Choose ‘Open' now.", None, "straight quotes, write “…”"), ("It is، kept.", None, "a sign of Arabic"), ("It is «kept».", None, "a sign of Arabic"), ("Which one؟ It is kept.", None, "a sign of Arabic"), ("Read it – then go on.", None, "a dash, write two sentences"),
            ("It doesn’t end.", None, "a short form, write both words"), (None, "اختر \"فتح\".", "write «…»"), (None, "اختر “فتح”.", "write «…»"), (None, "اختر, ثم تابع.", "a sign of English, write ، ؛ ؟"),
            (None, "أيها? يبقى.", "a sign of English, write ، ؛ ؟"), (None, "هذا, 3.", "a sign of English, write ، ؛ ؟"), (None, "الصفحات ١٢.", "write the digits 0 to 9"), (None, "إيقـــاف.", "a stretched word"), (None, "إلى ـه.", "a stretched word"), (None, "أنت و KazProof.", "“و” stands without a space"), ("Done! It is kept.", None, "no “!”"), (None, "انتهى! يبقى.", "no “!”"),
            ("Wait... It is kept.", None, "three dots, write “…”"), (None, "انتظر... يبقى.", "three dots, write “…”"), ("It is  kept.", None, "two spaces"), (None, "يبقى  محفوظًا.", "two spaces"), (" It is kept.", None, "a space at the start"), (None, " يبقى محفوظًا.", "a space at the start"),
            ("It is kept. ", None, "a space at the end"), (None, "يبقى محفوظًا. ", "a space at the end"), ("It is kept .", None, "a space before a sign"), (None, "اختر ، ثم تابع.", "a space before a sign"), ("Choose “Open.", None, "one of “” is missing"), (None, "اختر «فتح.", "one of «» is missing"), (None, "اختر فتح».", "one of «» is missing"),
            ("It (KazProof is kept.", None, "one of () is missing"), (None, "يبقى (هذا محفوظًا.", "one of () is missing"), ("It is kept", None, "one text ends with a sign and the other does not"), (None, "يبقى محفوظًا:", "one text ends with a sign and the other does not"), (None, "يبقى محفوظًا؟", "one text ends with a sign and the other does not"),
            (None, "يبقى محفوظًا…", "one text ends with a sign and the other does not"),
            ("Is it kept?", "يبقى محفوظًا", "one text ends with a sign and the other does not"), ("It is:", "يبقى محفوظًا", "one text ends with a sign and the other does not"), ("Reading…", "القراءة", "one text ends with a sign and the other does not"), ("It is", "يبقى…", "one text ends with a sign and the other does not"),
            ("It is", "يبقى:", "one text ends with a sign and the other does not"), ("It is", "يبقى؟", "one text ends with a sign and the other does not"),
        ):
            with self.subTest(english=english, arabic=arabic):
                self.assertEqual(list(signs("x", english or good[0], arabic or good[1])), [told])
        self.assertEqual(list(signs("x", *good)), [])

    def test_what_is_not_translated(self):
        for english, arabic, told in (("Open", "Open", "both texts are equal"), ("Open", "", "no Arabic letter"), ("Open", "Offen", "no Arabic letter"), ("فتح", "فتح", "Arabic letters in the English text"), ("Choose a page.", "اختر page.", "“page” is not translated"),
                                      ("Choose one.", "اختر Docker.", "“Docker” is not in the English text")):
            with self.subTest(english=english, arabic=arabic):
                self.assertIn(told, list(translated("x", english, arabic)))
        for word in samples("kazproof winget pip bubblewrap app ar en fr"):
            self.assertEqual(list(translated("x", f"Name {word} here.", f"اكتب {word} هنا.")), [])
        for text in samples("«page·name» (page·name) [[page]] page.txt --page C:/page/name"):
            self.assertEqual(list(translated("x", f"Name {text} here, page name.", f"اكتب {text} هنا.")), [], text)

    def test_words_of_programmers(self):
        for word in samples(PROGRAMMERS):
            with self.subTest(word):
                self.assertEqual(list(developer("x", f"The {word} here.", "نص.")), [f"“{word}” is a word of programmers"])

    def test_nouns_after_numbers(self):
        for name in samples("n count number total open unknown left size amount sum rest more many pages items changes findings days minutes steps files"):
            with self.subTest(name):
                self.assertTrue(list(numbers("x", f"{{{name}}} documents", "نص")))
                self.assertTrue(list(numbers("x", f"{{{name}}} Documents", "نص")))
                self.assertTrue(list(numbers("x", "Text", f"{{{name}}} مستندات")))
        for name in samples("name title names words was is languages others this terms"):
            self.assertEqual(list(numbers("x", f"{{{name}}} documents", f"{{{name}}} مستندات")), [], name)
        for word in samples("more of to s at was were is are has have and or in on by from may can KB MB GB"):
            self.assertEqual(list(numbers("x", f"{{count}} {word}", "نص")), [], word)
        for word in samples("من أخرى ث إلى على في أو كيلوبايت وهذه الأولى"):
            self.assertEqual(list(numbers("x", "Text", f"{{count}} {word}")), [], word)

    def test_every_order_has_its_noun(self):
        self.assertEqual(samples(ORDERED), list(ORDERS))
        for order in samples(ORDERED):
            with self.subTest(order):
                noun = ORDERS[order]
                self.assertEqual(list(orders("x", "This one", f"{order} هذا")), [f"“{order}” is an order, write “{noun}”"])
                self.assertTrue(list(orders("x", "Choose this one", f"{plain(order)} هذا")))
                if order == plain(order):
                    self.assertEqual(list(orders("x", "This one", f"{order[0]}\u0650{order[1:]} هذا"))[0][-len(noun) - 2:], f"“{noun}”")
                self.assertEqual(list(orders("x", "Choose this one", f"{noun} هذا")), [])
                self.assertEqual(list(orders("x", "Choose this.", f"{order} هذا.")), [])

    def test_orders_that_no_list_names(self):
        """With a verb on the English button, the form of the Arabic word tells."""
        for verb in samples(BUTTONS):
            with self.subTest(verb):
                self.assertTrue(list(orders("x", f"{verb.capitalize()} page", "جمد الصفحة")))
        for order in samples("انتخب اغتنم ابعث أرجئ أبعِد حسّن قلّل ميّز"):
            with self.subTest(order):
                found = list(orders("x", "Change the page", f"{order} الصفحة"))
                self.assertEqual(found, [f"“{order}” is an order, write the noun"] if order != "ميّز" else [])
                self.assertEqual(list(orders("x", "The page", f"{order} الصفحة")), [])
        for noun in samples("انتخاب اغتنام الصفحة أخذ أول أحد أكثر أقل أمر أصل أهم أسماء أسئلة مدّة قوّة عدّ سنّ"):
            self.assertEqual(list(orders("x", "Change the page", f"{noun} الصفحة")), [], noun)
        for question in samples("is are do does did has have can was were should may will which what who where when how until why in with"):
            self.assertEqual(list(orders("x", f"{question.capitalize()} it so?", "هل تبقى هكذا؟")), [], question)

    def test_one_english_text_has_one_arabic_text(self):
        one = {"a.x": ("Main language", "اللغة الأساسية"), "b.x": ("Main language", "اللغة الرئيسية"), "c.x": ("Main language", "اللغة الأساسية")}
        self.assertEqual(list(broken(one)), [("b.x", "same")])
        # The article and the gender may differ. So may two ideas that have the same word in English, but only with the words for these two.
        for english, *arabic in (("Finding", "ملاحظة", "الملاحظة"), ("Changed", "تغيّر", "تغيّرت"), ("Open", "فتح", "مفتوحة"), ("Version", "النسخة", "الإصدار"), ("Approved by", "وافق عليه", "اعتمدها"), ("Evidence", "دليل", "الأدلة"), ("Places", "المواضع", "الأماكن", "الأقسام"),
                                 ("Closed", "أُغلقت", "مغلقة"), ("Approved", "تمت الموافقة عليه", "معتمد")):
            with self.subTest(english):
                texts = {f"{name}.x": (english, text) for name, text in zip("abc", arabic)}
                self.assertEqual(broken(texts), {})
                self.assertIn(("d.x", "same"), broken(texts | {"d.x": (english, "كلمة ثالثة")}))
        for end in samples("ة ها ه ت ى"):
            self.assertEqual(wording.alike(f"كتاب{end} الجديد"), wording.alike("الكتاب جديد"), end)
        self.assertIn(("b.x", "same"), broken({"a.x": ("Finished", "اكتمل"), "b.x": ("Finished", "منتهية")}))


class NameTests(unittest.TestCase):
    """Names of states, kinds and answers."""

    def test_states_are_those_of_the_reports(self):
        for key in samples("""status.triaged status.verified status.disputed state.triaged state.verified state.disputed finding.triaged severity.High owner.docs since.reopened since.resolved verdict.supported answer.supported correction.verified cause.disputed cause.new
                standing.expired standing.unlinked"""):
            with self.subTest(key):
                self.assertTrue(list(states(f"x.{key}", "Something else", "شيء آخر")))
                self.assertEqual(list(states(f"x.{key}", "A sentence about it.", "جملة عنه.")), [])
        for key, english, arabic in (("x.status.triaged", "Confirmed", "مؤكدة"), ("x.severity.High", "High", "عالية"), ("x.severity.unknown", "Something else", "شيء آخر"), ("High", "High", "عالية")):
            self.assertEqual(list(states(key, english, arabic)), [])
        for english, right, wrong in (("Not verified yet", "لم يتم التحقق منه بعد", "لم يتم التحقق منه بعد"), ("Postponed", "مؤجلة", "لاحقًا"), ("Supported", "مدعومة", "صحيحة")):
            self.assertEqual(list(states("x.y", english, right)), [])
            self.assertEqual(bool(list(states("x.y", english, wrong))), wrong != right)

    def test_kinds_of_differences_statements_and_approvals(self):
        self.assertEqual(set(APPROVALS), set(VALUES["kept"]))
        self.assertEqual(tuple(RELATIONS), comparing.WORK)
        self.assertEqual(set(KINDS), set(get_args(get_type_hints(Claim)["disposition"])))
        for part, what, names in (("relation", "difference", RELATIONS), ("sort", "kind of statement", KINDS), ("disposition", "kind of statement", KINDS), ("label", "kind of approval", APPROVALS), ("state", "kind of approval", APPROVALS)):
            for kind, (english, arabic) in names.items():
                key = f"x.{part}.{kind}"
                with self.subTest(key):
                    self.assertEqual(broken({key: (english, arabic)}), {})
                    self.assertEqual(list(broken({key: ("Something else", "شيء آخر")})), [(key, "states")])
                    self.assertEqual(list(states(key, english, "شيء آخر"))[-1:], [f"this {what} is “{english}”, “{arabic}”"])

    def test_the_words_are_those_of_the_reports(self):
        """A person sees a report and the window side by side."""
        said = TEXTS | {f"{group}.{value}": pair for group, names in VALUES.items() for value, pair in names.items()} | {english: (english, arabic) for english, arabic in SENTENCES.items()}
        found = {key for key, pair in said.items() for rule in (words, avoided, spelling, promise) if list(rule(key, *pair))}
        known = {
            "column.cause": "has a column for the reason beside it", "settles.evidence": "something is restored by hand there, not from a backup", "column.snapshot": "a technical column", "kind.version": "a translation is meant",
            "complete": "a report calls the whole check an audit", "incomplete": "the same", "selected": "the same", "settles.duty": "the same", "approved clean": "the English sentence still says clean",
            "revision": "a report names the state of a source this way", "column.revision": "the same", "hidden.revisions": "the same", "limit sources": "the same", "The program ignores one of the two texts.": "tells what a program does with a text",
        }
        self.assertEqual(found, set(known))
        self.assertTrue(list(words("x", TEXTS["findings"][0], TEXTS["statements"][1])))


class PageTests(unittest.TestCase):
    """Words that a page writes itself."""

    def test_words_are_found(self):
        for code in (
            'title("Two words")', 'button("Save", act)', 'app.say("It is stored.", "ok")', 'app.say("stored", "ok")', 'state("warn", "Not yet")', 'app.parts.state("ok", "stored")', 'el("p", {}, "Some words")', 'el("p", { class: "muted" }, `Some words ${x}`)', 'el("a", { "aria-label": "Go there" })', 'head("عنوان")',
            'el("input", { placeholder: "Your name" })', 'button(busy ? "Please wait" : "check", act)', 'button(busy ? "wait" : "Check now", act)', 'el("p", { class: "muted" }, app.t("x.y"), " and nothing else")', 'node.append("Nothing was found")', 'el("p", {}, ["Nothing was found"])',
            'el("p",\n  { class: "a" },\n  app.t("x.y"),\n  "Nothing was found",\n)', 'el("p", { id: `x${n}` }, "Nothing was found")', '{ "aria-label": x ? "Close it" : y }', '{ "aria-label": x ? y : "Open it" }', 'card("Good to know", body)', 'title("overview")', 'el("p", {}, `${count} pages`)', 'el("p", {}, `pages ${count}`)',
            'node.setAttribute("aria-label", "Close it")', 'node.textContent = "Not yet"', 'node.title = "close"', 'el("i", { title: "close" })', 'el("i", { alt: "close" })', 'el("i", { "aria-label": "close" })', 'el("i", { placeholder: "name" })', 'node.textContent = "none"', 'el("i", { label: "close" })', 'const TITLE = "My page"', 'const TEXTS = { a: "My page" }',
            'const RANK = ["Overview"]', 'el("p", {}, a / b, "It is here")', "el('p', {}, 'It is here')", r'el("p", {}, "it\"s here now")', 'rows.map((x) => "Some words")', 'if (x) return "Some words";', 'const a = /["]/; title("Some words")', 'const a = /[a/"]/; title("Some words")', 'x.replace(/a/g, ""); title("Some words")', '/* a */ title("Some words")', '// a\ntitle("Some words")', 'el("p", {}, "[Some words")', 'el("p", {}, "Some ${ words here")', 'x } title("Some words")', 'x = "{ class: " + "Some words"',
            '{ class: "x", label: "Close it" }', '// a\n"Some words"', '/"a/.test(x); title("Some words")', 'return /"/.test(x) ? "Some words" : ""', 'el("p", {}, "a ${ b"); title("Some words")', 'el("p", {}, "[a"); title("Some words")', 'const SAID = ["a b"]; title("Some words")',
            'const SAID = ["it said"]\ntitle("Some words")', 'title("High")', 'el("p", {}, `a ${x ? "Some words" : ""}`)', 'x = `a ${ {b: 1}.b } c`; title("Some words")', 'el("li", {}, "KazProof", " and more")',
            'text("one")', 'muted("one")', 'primary("one")', 'link("one")', 'to("one", "/x")', 'button("one")', 'head("one")', 'card("one")', 'unseen("one")', 'field("one", node)', 'node.replaceChildren("Some words")', 'el("p", {}, "طرد")',
        ):
            with self.subTest(code):
                self.assertEqual(len(bare(code)), 1)
                self.assertNotIn("(", bare(code)[0])  # it ends where the text ends

    def test_code_is_left_alone(self):
        for code in (
            'title(app.t("review.title"))', 'el("p", { class: "muted small" })', 'el("p", { class: x ? "muted small" : "muted big" })', 'el("div", {}, "–")', 'throw new Error("this is for programmers")', 'console.warn("this is for programmers")', 'const SAID = [["what the program said", "name"]];', 'const SAID = [\n  ["what the program said", "name"],\n  ["it said more", "x"]\n];',
            'el("option", { value: "ar" }, "ar")', 'if (x === "Some words") y();', 'if (x !== "Some words") y();', 'problem.message.includes("no such folder")', 'node.className = "one two"', 'node.setAttribute("class", x ? "one two" : "three")', 'const RANK = ["Critical", "High"];', 'const O = { "statements without evidence": "x", "more of them": "y" };',
            'x.replace(/it is "here"/g, "")', '// "Some words"\ngo();', '/* "Some words" */', '// "Some words"', '/* "Some words"', 'a /* "Some words" */ + b', 'a /* 2 * "Some words" */ + b', '/* one\n "Some words" */ go();', 'const a = /two words/;', 'x = "', '{ class: pick(a, b) + "one two" }', 'export const pages = [{ path: "/review", title: "review.title", icon: "scale" }];', 'import { a } from "../some words.js";', 'case "some words": go();', 'code("kazproof app --window")', 'inside.querySelector("a, button, input")', 'inside.querySelectorAll("input, select")', 'x.closest("input, select")', 'x.matches("input, select")', 'x.replace("some words", "")', 'import "../some words.js";', 'title("KazProof")', 'const rule = `<meta name="a b" content="some words">`;', 'x.startsWith("it is")', 'x.endsWith("it is")',
            'x.indexOf("it is")', 'x.split("it is")', 'x.replaceAll("it is", "")', 'draw(true, "fieldset.entry:last-of-type input")', 'document.title = `${name} · KazProof`', '[["Tab", "tab"], ["Enter", "enter"], ["Space", "space"], ["Esc", "esc"], ["Ctrl", "x"], ["Escape", "x"]]', 'const NAMES = { python: "Python", git: "Git", tesseract: "Tesseract", docker: "Docker" };', '[["en", "English"], ["ar", "العربية"]]',
            'state(ok ? "ok" : "warn", app.t("x.y"))', 'app.say(app.t("x.y"), "error")', '`${a}-${b}`', 'el("a", { rel: "noopener noreferrer" })', 'el("a", { href: "some words" })', 'el("p", {}, `${app.number(3)}`)', 'x.replace("<style>", `<style nonce="${nonce}">`)', 'say("approve", box)', 'el("i", { data: "one two" })', 'el("i", { name: "one two" })', 'el("i", { pattern: "one two" })', 'el("i", { id: "one two" })', 'el("i", { style: "one two" })',
        ):
            with self.subTest(code):
                self.assertEqual(bare(code), [])


class LookTests(unittest.TestCase):
    """The same rules for a tree that somebody names."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def look(self, *places: Path) -> tuple[int, str]:
        with redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")) as told:
            ended = wording.look([str(x) for x in places])
        told.flush()
        return ended, told.buffer.getvalue().decode("utf-8")

    def tree(self, name: str, english: str, arabic: str | None, code: str = "") -> Path:
        web = self.folder / name / "src/kazproof/interfaces/window/web"
        (web / "texts").mkdir(parents=True)
        (web / "pages").mkdir()
        (web / "texts/a.en.json").write_text(json.dumps({"a.x": english}), encoding="utf-8")
        if arabic is not None:
            (web / "texts/a.ar.json").write_text(json.dumps({"a.x": arabic}), encoding="utf-8")
        (web / "pages/a.js").write_text(code, encoding="utf-8")
        return self.folder / name

    def test_a_tree_or_its_folder(self):
        good, bad = self.tree("good", "Save", "حفظ"), self.tree("bad", "Save", "احفظ", 'title("Some words")')
        for place in (good, good / "src/kazproof/interfaces/window/web", good / "src/kazproof/interfaces/window/web/texts"):
            ended, told = self.look(place)
            self.assertEqual((ended, told.count("\n")), (0, 1), told)
            self.assertIn("1 texts and 1 scripts, 0 break a rule", told)
        shutil.copytree(good / "src/kazproof/interfaces/window/web/texts", self.folder / "bad/other")
        self.assertIn("1 texts and 0 scripts", self.look(self.folder / "bad/other")[1])  # what stands beside a folder with another name is no page
        ended, told = self.look(bad)
        self.assertEqual(ended, 1)
        for line in ("a.x (orders)", "a.js shows words of its own: Some words", "2 break a rule"):
            self.assertIn(line, told)

    def test_a_wrong_folder_is_no_success(self):
        """A folder without texts says nothing about texts, even beside one that has some."""
        good = self.tree("good", "Save", "حفظ")
        (self.folder / "empty").mkdir()
        for places in ((self.folder / "none",), (self.folder / "empty",), (good, self.folder / "none"), (self.folder / "none", good)):
            ended, told = self.look(*places)
            self.assertEqual(ended, 2)
            self.assertIn("no texts there", told)

    def test_a_missing_arabic_file(self):
        ended, told = self.look(self.tree("half", "Save", None))
        self.assertEqual(ended, 1)
        self.assertIn("no Arabic letter", told)


class WindowTextTests(unittest.TestCase):
    maxDiff = None

    def pages(self) -> set[tuple[str, str]]:
        return {(path.name, text) for path in server.WEB.rglob("*.js") for text in bare(path.read_text(encoding="utf-8"))}

    def test_every_page_takes_its_words_from_the_texts(self):
        self.assertEqual({x for x in self.pages() if x not in wording.EXCEPTIONS}, set())

    def test_every_text_keeps_the_rules(self):
        texts = read(FOLDER)
        self.assertGreater(len(texts), 10)
        found = {at: told for at, told in broken(texts).items() if at not in wording.EXCEPTIONS}
        self.assertEqual(found, {}, "\n" + "\n".join(wording.lines(found, texts)))

    def test_two_names_that_newcomers_did_not_understand(self):
        """The window and the reports name them alike, in words that say what is asked."""
        texts = {(name, language): text for name, pair in read(FOLDER).items() for language, text in zip(("en", "ar"), pair)}
        said = {name: value for name, value in texts.items() if name[0].endswith(("question.obligation", "role.obligation"))}
        self.assertGreater(len(said), 4)
        self.assertEqual(set(said.values()), {"What was promised", "ما وُعد به"})
        self.assertEqual({VALUES["question"]["obligation"], VALUES["role"]["obligation"]}, {("What was promised", "ما وُعد به")})
        self.assertEqual(VALUES["open"]["unclassified"], (texts["approve.open.unclassified", "en"], texts["approve.open.unclassified", "ar"]))
        for name in ("approve.open.unclassified", "approve.question.unclassified", "review.kind.unclassified"):
            self.assertIn("may need evidence", texts[name, "en"])
            self.assertIn("قد تحتاج إلى", texts[name, "ar"])

    def test_no_exception_is_left_over(self):
        texts = read(FOLDER)
        there, found = set(texts) | {path.name for path in server.WEB.rglob("*.js")}, set(broken(texts)) | self.pages()
        self.assertEqual([at for at in wording.EXCEPTIONS if at[0] in there and at not in found], [], "take these out of EXCEPTIONS")


if __name__ == "__main__":
    if places := [x for x in sys.argv[1:] if not x.startswith("-") and x.split(".")[0] not in globals()]:
        sys.exit(wording.look(places))
    unittest.main()
