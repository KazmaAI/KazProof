"""Every fixed word of a report, in each language that a report can be written in. A test compares both columns."""
from __future__ import annotations

from decimal import Decimal
import re

from ..compare.values import show
from .document import Inline, Name, Quote, Text
from .view import Value

LANGUAGES = ("en", "ar")
NAMES = {"en": "English", "ar": "العربية"}

TEXTS = {
    "report": ("Audit report: {project}", "تقرير التدقيق: {project}"),
    "brief": ("Audit summary: {project}", "ملخص التدقيق: {project}"),
    "contents": ("Contents", "المحتويات"),
    "skip": ("Skip to the summary", "انتقل إلى الملخص"),
    "summary": ("Summary", "الملخص"),
    "state": ("State of {moment}", "الحالة في {moment}"),
    "kept": ("This is the state that {baseline} keeps. It was frozen on {date}.", "هذه هي الحالة التي يحفظها {baseline}. جُمِّدت بتاريخ {date}."),
    "approved clean": ("It was approved on {date}, with nothing open at that time.", "اعتُمدت بتاريخ {date}، ولم يكن فيها حينها شيء مفتوح."),
    "approved exceptions": ("It was approved with exceptions on {date}. Only accepted findings were left, and the approval ends on {until}.",
                            "اعتُمدت مع استثناءات بتاريخ {date}. لم تبقَ فيها سوى ملاحظات مقبولة، وينتهي الاعتماد بتاريخ {until}."),
    "approved provisional": ("It was approved provisionally on {date}. Not everything was settled, and the approval ends on {until}.",
                             "اعتُمدت مؤقتًا بتاريخ {date}. لم يُحسم فيها كل شيء، وينتهي الاعتماد بتاريخ {until}."),
    "approved by": ("Approved by: {name}.", "جهة الاعتماد: {name}."),
    "superseded": ("Another approval came later and counts now.", "صدر بعد ذلك اعتماد آخر، وهو الساري الآن."),
    "taken back": ("The approval was taken back on {date}.", "سُحب الاعتماد بتاريخ {date}."),
    "reason given": ("Reason given: {reason}", "السبب المذكور: {reason}"),
    "complete": ("The audit is complete. Every question in its scope has an answer.", "التدقيق مكتمل. لكل سؤال ضمن نطاقه إجابة."),
    "incomplete": ("The audit is incomplete. Some questions have no answer yet, so more may be wrong than this report shows.",
                   "التدقيق غير مكتمل. ما زالت بعض الأسئلة بلا إجابة، وقد تكون هناك أخطاء لا يظهرها هذا التقرير."),
    "for": ("Prepared for: {audience}", "أُعدّ لصالح: {audience}"),
    "shown to": ("Limited to what may be read by: {names}. Everything else was left out before the evaluation.", "يقتصر على ما يجوز أن يقرأه: {names}. وتُرك كل ما عداه قبل التقييم."),
    "hidden": ("Left out: {details}.", "ما استُبعد: {details}."),
    "sign": ("one sign", "علامة واحدة"),
    "signs": ("{count} signs", "{count} من العلامات"),
    "no font": ("No font on this computer has {signs}. This file shows a code instead, such as {example}. The HTML report shows the signs themselves.",
                "لا يوجد على هذا الجهاز خط يتضمن {signs}. يعرض هذا الملف رمزًا بديلًا، مثل {example}. أما تقرير HTML فيعرض العلامات نفسها."),
    "unjoined": ("This file does not join the letters of some of the quoted scripts, which can make them hard to read. The HTML report shows them as they are.",
                 "لا يصل هذا الملف حروف بعض الكتابات المقتبسة، وقد تصعب قراءتها. أما تقرير HTML فيعرضها كما هي."),
    "cut cell": ("… [cut, the JSON file has the whole text]", "… [مقتطع، والنص الكامل في ملف JSON]"),
    "clean": ("No finding is outstanding.", "لا توجد ملاحظات قائمة."),
    "selected": ("This is only a part of the audit: {selection}. Left out: {left}.", "هذا جزء من التدقيق فقط: {selection}. ما استُبعد: {left}."),
    "nothing left": ("nothing", "لا شيء"),
    "outstanding": ("Outstanding findings", "الملاحظات القائمة"),
    "affected": ("Affected places", "المواضع المتأثرة"),
    "unknown": ("Open questions", "الأسئلة المفتوحة"),
    "who acts": ("Responsible", "الجهة المسؤولة"),
    "to do": ("What to do", "المطلوب"),
    "total": ("Total", "المجموع"),
    "changes": ("Changes", "التغييرات"),
    "changed since": ("Since the state of {date}", "منذ الحالة بتاريخ {date}"),
    "unchanged": ("No finding changed since the state of {date}.", "لم تتغير أي ملاحظة منذ الحالة بتاريخ {date}."),
    "not compared": ("There is no earlier state to compare with.", "لا توجد حالة سابقة للمقارنة بها."),
    "number": ("Number", "العدد"),
    "change": ("Change", "التغيير"),
    "urgent": ("Most urgent", "الأكثر إلحاحًا"),
    "more": ("{number} more in the detailed report", "{number} أخرى في التقرير المفصّل"),
    "more sources": ("{number} more sources in the detailed report", "{number} من المصادر الأخرى في التقرير المفصّل"),
    "short": ("Summary on one page", "ملخص في صفحة واحدة"),
    "detailed": ("Detailed report", "التقرير المفصّل"),
    "problem": ("Problem", "المشكلة"),
    "places": ("Places", "المواضع"),
    "findings": ("Findings", "الملاحظات"),
    "findings intro": ("One line for each place of each finding. The statement leads to its explanation below.", "سطر لكل موضع من كل ملاحظة. تقود العبارة إلى شرحها أدناه."),
    "details": ("In detail", "التفاصيل"),
    "settled": ("Settled findings", "الملاحظات المنتهية"),
    "settled intro": ("Closed, withdrawn and accepted findings stay in the report. They do not count as outstanding.", "تبقى الملاحظات المغلقة والمسحوبة والمقبولة في التقرير. ولا تُحسب ضمن الملاحظات القائمة."),
    "severity": ("Severity", "الخطورة"),
    "status": ("Status", "الحالة"),
    "statement": ("Statement", "العبارة"),
    "place": ("Place", "الموضع"),
    "language": ("Language", "اللغة"),
    "scope": ("Scope", "النطاق"),
    "stated": ("States", "تذكر"),
    "observed": ("Found", "الموجود فعلًا"),
    "since": ("Since the earlier state", "منذ الحالة السابقة"),
    "explanation": ("Explanation", "الشرح"),
    "impact": ("Effect", "الأثر"),
    "unrated": ("Nobody has rated the effect. The severity is the default.", "لم يقيّم أحد الأثر، ودرجة الخطورة هي الافتراضية."),
    "fix": ("Suggested correction", "التصحيح المقترح"),
    "reason": ("Reason", "السبب"),
    "cause": ("Common cause", "السبب المشترك"),
    "causes": ("Common causes", "الأسباب المشتركة"),
    "causes intro": ("One correction settles all findings of a cause. Findings that share no cause are not listed here.", "تصحيح واحد يحسم كل ملاحظات السبب. ولا تُدرج هنا الملاحظات التي لا يجمعها سبب."),
    "causes since": ("Common causes since then", "الأسباب المشتركة منذ ذلك الحين"),
    "correction": ("Correction", "التصحيح"),
    "done by": ("{role} {name}", "{role} {name}"),
    "still open": ("places left: {number}", "المواضع المتبقية: {number}"),
    "decisions": ("Next decisions", "القرارات المطلوبة"),
    "decisions none": ("Nobody has to decide anything now.", "لا قرار مطلوبًا الآن."),
    "decision": ("Decision", "القرار"),
    "decide owner": ("Say who is responsible: {command}", "تحديد الجهة المسؤولة: {command}"),
    "decide words": ("Somebody other than the author has to agree with the correction: {command}", "يجب أن يوافق على التصحيح شخص غير من كتبه: {command}"),
    "decide closing": ("Somebody other than the author has to verify the correction: {command}", "يجب أن يتحقق من التصحيح شخص غير من أجراه: {command}"),
    "decide finding": ("Confirm the finding and who acts, or withdraw it: {command}", "تأكيد الملاحظة وتحديد من يتابعها، أو سحبها: {command}"),
    "differences": ("Differences", "الاختلافات"),
    "kind": ("Kind", "النوع"),
    "written": ("Written", "المكتوب"),
    "shown": ("Shown", "المعروض"),
    "original": ("Original", "الأصل"),
    "version": ("Version", "النسخة"),
    "line": ("line {line}", "السطر {line}"),
    "view": ("only {view}", "فقط: {view}"),
    "reworded": ("Old and new words of the correction", "الصياغة السابقة والجديدة في التصحيح"),
    "became": ("What became of it", "ما آل إليه"),
    "earlier audit": ("Findings of the earlier audit", "ملاحظات التدقيق السابق"),
    "earlier intro": ("Each one by its own number, with what became of its sentence. Only words are compared here. A sentence that is no longer there can be corrected, moved or only put in another way.",
                      "كل ملاحظة برقمها الأصلي مع ما آلت إليه عبارتها. تُقارن هنا الكلمات فقط. العبارة التي لم تعد موجودة ربما صُححت أو نُقلت أو تغيّرت صياغتها فقط."),
    "old number": ("Old number", "الرقم القديم"),
    "audit read": ("What the earlier audit had read", "ما قرأه التدقيق السابق"),
    "today": ("What stands there now", "ما يوجد هناك الآن"),
    "most similar": ("The most similar sentence now", "أقرب عبارة إليها الآن"),
    "in a longer one": ("The page has the words only in a longer sentence", "الكلمات موجودة في الصفحة ضمن عبارة أطول فقط"),
    "at its line": ("Line {line} says now", "يذكر السطر {line} الآن"),
    "and more": ("and more places: {number}", "ومواضع أخرى: {number}"),
    "carried": ("Of these, only an earlier audit said it: {number}", "منها ما قاله التدقيق السابق فقط: {number}"),
    "words before": ("Before", "قبل"),
    "words after": ("After", "بعد"),
    "still left": ("This place still has to follow.", "ما زال هذا الموضع بحاجة إلى التصحيح."),
    "also decided": ("Also decided about this statement", "ما تقرر أيضًا بشأن هذه العبارة"),
    "question": ("Question", "السؤال"),
    "answer": ("Answer", "الإجابة"),
    "basis": ("Decided", "كيفية البت"),
    "by": ("{basis}, {person}", "{basis}، {person}"),
    "evidence": ("Evidence", "الأدلة"),
    "evidence intro": ("Every piece of evidence that an answer in this report cites, as it was captured.", "كل دليل تستند إليه إجابة في هذا التقرير، كما التُقط."),
    "excerpt": ("Excerpt", "المقتطف"),
    "capture": ("Capture", "النسخة الملتقطة"),
    "limitations": ("Limits", "القيود"),
    "next": ("To close it", "لإغلاقها"),
    "verify": ("Somebody other than the author has to verify the correction.", "يجب أن يتحقق من التصحيح شخص غير من أجراه."),
    "check again": ("Afterwards {command} checks it again. A corrected finding still has to be verified by somebody other than its author.",
                    "بعد ذلك يعيد الأمر {command} الفحص. وتبقى الملاحظة المصحَّحة بحاجة إلى تحقق من شخص غير من صحّحها."),
    "history": ("History", "السجل"),
    "date": ("Date", "التاريخ"),
    "person": ("By", "بواسطة"),
    "reference": ("Reference", "المرجع"),
    "open": ("Open questions", "الأسئلة المفتوحة"),
    "open none": ("Nothing is open.", "لا توجد أسئلة مفتوحة."),
    "why open": ("Why it is open", "سبب بقائها مفتوحة"),
    "statements": ("Statements and pages", "العبارات والصفحات"),
    "statements intro": ("Everything that was looked at, by answer. A supported statement agrees with the evidence that is linked to it.",
                         "كل ما جرى فحصه، مرتبًا حسب الإجابة. العبارة المدعومة تتفق مع الأدلة المرتبطة بها."),
    "page as written": ("Readers get {page} as it was written", "تصل الصفحة {page} إلى القرّاء كما كُتبت"),
    "version as original": ("{page} says what the original says", "تقول الصفحة {page} ما يقوله الأصل"),
    "without answer": ("Without an answer", "بلا إجابة"),
    "answers": ("Answers", "الإجابات"),
    "before": ("before: {verdict}", "سابقًا: {verdict}"),
    "sources": ("Sources", "المصادر"),
    "source": ("Source", "المصدر"),
    "role": ("Decides", "ما يحسمه"),
    "revision": ("Revision", "المراجعة"),
    "captured": ("Captured", "تاريخ الالتقاط"),
    "coverage": ("Capture", "اكتمال الالتقاط"),
    "files": ("Files", "الملفات"),
    "approval": ("Approval", "الاعتماد"),
    "limits": ("What this report does not say", "ما لا يقوله هذا التقرير"),
    "limit sources": ("Only the sources listed here were read, in the revisions named. Nothing is said about other pages, products or versions.",
                      "لم تُقرأ إلا المصادر المذكورة هنا، بالمراجعات المبيّنة. ولا يقول التقرير شيئًا عن صفحات أو منتجات أو إصدارات أخرى."),
    "limit shared": ("Only the sources listed here are shown. Nothing is said about other pages, products or versions.", "لا يعرض التقرير إلا المصادر المذكورة هنا. ولا يقول شيئًا عن صفحات أو منتجات أو إصدارات أخرى."),
    "limit support": ("Supported means that a statement agrees with its linked evidence. It does not prove that this evidence is enough.",
                      "«مدعومة» تعني أن العبارة تتفق مع الأدلة المرتبطة بها، ولا تثبت أن هذه الأدلة كافية."),
    "limit owner": ("The responsible side is a proposal. A person can decide otherwise.", "الجهة المسؤولة اقتراح. ويمكن لشخص أن يقرر غير ذلك."),
    "limit rules": ("Answers come from the rules {engine} of release {release}.", "الإجابات صادرة عن القواعد {engine} في الإصدار {release}."),
    "tool words": ("Explanations quoted in English are the exact words of the tool.", "الشروح المقتبسة بالإنجليزية هي النص الحرفي للأداة."),
    "instead": ("Found: {value}", "الموجود فعلًا: {value}"),
    "marks": (",;", "،؛"),
    "all": ("All", "الكل"),
    "dashboard": ("Dashboard: {project}", "لوحة المتابعة: {project}"),
    "dashboard short": ("Dashboard", "لوحة المتابعة"),
    "made": ("Made on {moment}.", "أُنشئت في {moment}."),
    "make again": ("The page does not change by itself. This makes it again: {command}", "لا تتغير الصفحة من تلقاء نفسها. لإنشائها مجددًا: {command}"),
    "waits": ("Waiting for somebody", "في انتظار شخص"),
    "waits none": ("Nothing waits for anybody.", "لا شيء ينتظر أحدًا."),
    "waits intro": ("Everything that only a person can do, by the owner of the source. Work of several owners is listed for each of them.", "كل ما لا يستطيع فعله إلا شخص، حسب مالك المصدر. وتُدرج أعمال المالكين المتعددين لدى كل منهم."),
    "waits more": ("{number} more pieces of work: {command}", "{number} من الأعمال الأخرى: {command}"),
    "oldest": ("The oldest: {age}", "الأقدم: {age}"),
    "waiting for": ("Waiting", "مدة الانتظار"),
    "command": ("Command", "الأمر"),
    "only by": ("only {name}", "فقط: {name}"),
    "not by": ("somebody other than {name}", "شخص غير {name}"),
    "and places": ("and {number} more places", "و{number} من المواضع الأخرى"),
    "answered": ("Statements with an answer", "عبارات لها إجابة"),
    "read whole": ("Sources that were read completely", "مصادر قُرئت كاملة"),
    "part of": ("{part} of {whole}", "{part} من {whole}"),
    "corrected of these": ("Corrected and waiting to be verified: {number}", "مصححة وتنتظر التحقق: {number}"),
    "state of day": ("state of {date}", "حالة {date}"),
    "new since then": ("{number} new since then", "الجديد بعدها: {number}"),
    "frozen on": ("State of", "حالة يوم"),
    "approved none": ("Nobody has approved a state.", "لم يعتمد أحد أي حالة."),
    "trend": ("Outstanding findings at the end of each day", "الملاحظات القائمة في نهاية كل يوم"),
    "trend point": ("{date}: {left} outstanding, {new} new, {settled} settled", "{date}: القائمة {left}، الجديدة {new}، المنتهية {settled}"),
    "found new": ("New", "جديدة"),
    "settled then": ("Settled", "انتهت"),
    "outstanding then": ("Outstanding", "قائمة"),
    "earlier days": ("{number} earlier days are not listed.", "لا تُدرج {number} من الأيام السابقة."),
    "history none": ("There was no finding so far.", "لم تظهر أي ملاحظة حتى الآن."),
    "kept states": ("States that were kept", "الحالات المحفوظة"),
    "kept none": ("No state was kept so far. This keeps the present one: {command}", "لم تُحفظ أي حالة حتى الآن. لحفظ الحالة الحاضرة: {command}"),
    "valid until": ("Valid until", "سارية حتى"),
    "read before": ("Age", "العمر"),
    "in the window": ("in the window: {page}", "في النافذة: {page}"),
    "waits window": ("In the window, this work stands on the pages “Review” and “Corrections”.", "في النافذة، تجد هذه الأعمال في صفحتي «المراجعة» و«التصحيحات»."),
    "limit moment": ("This page shows one moment. A source that changed later, or that nobody read since, is not judged here.", "تعرض هذه الصفحة لحظة واحدة. ولا يُحكم هنا على مصدر تغيّر بعدها أو لم يقرأه أحد منذئذ."),
    "filter": ("Filter the tables", "تصفية الجداول"),
    "filter note": ("Lines shown", "الأسطر المعروضة"),
    "nothing found": ("nothing", "لا شيء"),
    "from": ("from {date}", "من {date}"),
    "check": ("Check of a change: {project}", "فحص تغيير مقترح: {project}"),
    "adds nothing": ("This change adds no problem that these rules can find.", "لا يضيف هذا التغيير أي مشكلة يمكن لهذه القواعد اكتشافها."),
    "adds nothing seen": ("Nothing new was found in what could be checked.", "لم يُعثر على جديد فيما أمكن فحصه."),
    "adds nothing shown": ("Nothing new was found in what this version shows.", "لم يُعثر على جديد فيما تعرضه هذه النسخة."),
    "check incomplete": ("This check is incomplete. More may be wrong than it shows.", "هذا الفحص غير مكتمل. قد توجد أخطاء أكثر مما يظهره."),
    "added": ("New problems", "مشكلات جديدة"),
    "altered": ("Still wrong, in another way", "ما زالت خاطئة، لكن على نحو آخر"),
    "no longer": ("No longer wrong", "لم تعد خاطئة"),
    "earlier": ("Found before this change", "موجودة قبل هذا التغيير"),
    "asks": ("New open questions", "أسئلة مفتوحة جديدة"),
    "gate": ("Limits of the project", "حدود المشروع"),
    "gate passed": ("Within the limits", "ضمن الحدود"),
    "gate failed": ("Above the limits", "فوق الحدود"),
    "gate undecided": ("Undecided, because the check is incomplete", "غير محسومة، لأن الفحص غير مكتمل"),
    "gate off": ("Switched off", "متوقفة"),
    "limit": ("{found} (at most {allowed})", "{found} (الحد الأقصى {allowed})"),
    "outdated tables": ("Generated tables to renew", "جداول مولَّدة يجب تجديدها"),
    "not checked": ("Not checked", "لم يُفحص"),
    "place more": ("{number} more", "{number} أخرى"),
    "rows more": ("{number} more in the whole result", "{number} أخرى في النتيجة الكاملة"),
    "compares": ("Compared {base} with {head}.", "قورنت الحالة {base} بالحالة {head}."),
    "compares merge": ("Compared {base} with the result of merging {head} into it.", "قورنت الحالة {base} بنتيجة دمج {head} فيها."),
    "compares staged": ("Compared {base} with what is staged.", "قورنت الحالة {base} بما هو جاهز للإيداع."),
    "rules of": ("The rules are those of {commit}.", "القواعد المعتمدة هي قواعد {commit}."),
    "rules changed": ("This change also edits {files}. That did not count for this check.", "يعدّل هذا التغيير أيضًا {files}، ولم يُحتسب ذلك في هذا الفحص."),
    "advice": ("KazProof only gives advice here. A person decides.", "نتيجة KazProof هنا استشارية فقط، والقرار لشخص."),
    "gate advice": ("A job may stop at these limits. A person decides about the change.", "قد تتوقف مهمة عند هذه الحدود. والقرار بشأن التغيير لشخص."),
    "until": ("until {date}", "حتى {date}"),
}

# Names of values, by property.
VALUES = {
    "owner": {"docs": ("Documentation", "التوثيق"), "product": ("Product", "المنتج"), "publication": ("Publication", "النشر"), "translation": ("Translation", "الترجمة"), "policy": ("Policy", "السياسة"),
              "unassigned": ("Not assigned", "غير محددة")},
    "severity": {"Critical": ("Critical", "حرجة"), "High": ("High", "عالية"), "Medium": ("Medium", "متوسطة"), "Low": ("Low", "منخفضة")},
    "status": {"open": ("Open", "مفتوحة"), "triaged": ("Confirmed", "مؤكدة"), "proposed": ("Correction proposed", "اقتُرح تصحيح لها"), "applied": ("Correction applied", "طُبِّق تصحيحها"),
               "awaiting_verification": ("Corrected, not verified", "مصحَّحة ولم يُتحقق منها"), "closed": ("Closed", "مغلقة"), "accepted": ("Accepted as it is", "مقبولة كما هي"), "withdrawn": ("Withdrawn", "مسحوبة"),
               "deferred": ("Postponed", "مؤجلة")},
    "since": {"new": ("New", "جديدة"), "reopened": ("Open again", "فُتحت مجددًا"), "corrected": ("Corrected, not verified", "مصحَّحة ولم يُتحقق منها"), "closed": ("Closed", "أُغلقت"), "withdrawn": ("Withdrawn", "سُحبت"),
              "accepted": ("Accepted as it is", "قُبلت كما هي"), "passed": ("Came and went in between", "ظهرت وزالت بين الحالتين")},
    "cause": {"candidate": ("Not confirmed", "غير مؤكدة"), "confirmed": ("Confirmed", "مؤكدة"), "disputed": ("Disputed", "محل خلاف"), "resolved": ("Resolved", "محسومة")},
    "changed cause": {"new": ("New", "جديدة"), "reopened": ("Open again", "فُتحت مجددًا"), "resolved": ("Resolved", "حُسمت")},
    "correction": {"proposed": ("Proposed", "مقترح"), "approved": ("Approved", "تمت الموافقة عليه"), "rejected": ("Rejected", "مرفوض"), "applied": ("Applied", "طُبِّق"), "awaiting_verification": ("Applied, not verified", "طُبِّق ولم يُتحقق منه"),
                   "verified": ("Verified", "تم التحقق منه"), "failed": ("Did not pass its verification", "لم يجتز التحقق"), "reopened": ("The mistake came back", "عاد الخطأ")},
    "part": {"editor": ("written by", "كتبه"), "approved_by": ("approved by", "وافق عليه"), "verifier": ("verified by", "تحقق منه")},
    "work": {"disputed": ("Settle a dispute", "حسم خلاف"), "correct": ("Correct a mistake", "تصحيح خطأ"), "approve": ("Approve a correction", "الموافقة على تصحيح"), "apply": ("Apply a correction", "تطبيق تصحيح"),
             "record": ("Record a correction that was already made", "تسجيل تصحيح تم بالفعل"), "verify": ("Verify a correction", "التحقق من تصحيح"), "recheck": ("Confirm an answer again", "تأكيد إجابة من جديد"), "undecided": ("Compare with the evidence", "المقارنة بالأدلة"),
             "comparison": ("Judge a difference between documents", "البت في اختلاف بين المستندات"), "uncertain": ("Look at a page that was only compared in part", "مراجعة صفحة لم تُقارن إلا جزئيًا"),
             "unclassified": ("Say whether it needs evidence", "تحديد هل تحتاج إلى دليل")},
    "window": {"check": ("“Check now” on the page “Overview”", "«الفحص الآن» في صفحة «نظرة عامة»"), "review": ("the page “Review”", "صفحة «المراجعة»"), "correct": ("the page “Corrections”", "صفحة «التصحيحات»"),
               "approve": ("the page “Approved states”", "صفحة «الحالات المعتمدة»"), "reports": ("the page “Reports”", "صفحة «التقارير»")},
    "side": {"review": ("Somebody who decides", "شخص يقرر")},
    "kept": {"audit": ("Frozen", "مجمّدة"), "provisional": ("Approved provisionally", "معتمدة مؤقتًا"), "exceptions": ("Approved with exceptions", "معتمدة مع استثناءات"), "clean": ("Approved, nothing open", "معتمدة ولا شيء مفتوح")},
    "kept standing": {"current": ("Valid", "سارٍ"), "expired": ("Ended", "انتهى"), "superseded": ("Replaced by a later one", "حلّ محله اعتماد لاحق"), "revoked": ("Taken back", "سُحب")},
    "decision": {"dispute": ("Settle a dispute", "حسم خلاف"), "approve": ("Approve a correction", "الموافقة على تصحيح"), "verify": ("Verify a correction", "التحقق من تصحيح"), "triage": ("Confirm a finding", "تأكيد ملاحظة")},
    "question": {"behavior": ("What the product does", "ما يفعله المنتج"), "obligation": ("What was promised", "ما وُعد به"), "publication": ("What readers get", "ما يصل إلى القرّاء"),
                 "measurement": ("What was measured", "ما جرى قياسه"), "translation": ("What the other language says", "ما تقوله اللغة الأخرى")},
    "verdict": {"supported": ("Supported", "مدعومة"), "contradicted": ("Contradicted", "تخالفها الأدلة"), "partial": ("Partly supported", "مدعومة جزئيًا"), "conflict": ("The evidence disagrees", "الأدلة متعارضة"),
                "insufficient": ("Not proven", "غير مثبتة"), "out_of_scope": ("Out of scope", "خارج النطاق")},
    "basis": {"verified": ("by a rule", "بقاعدة"), "imported": ("in an earlier audit", "في تدقيق سابق"), "reviewed": ("by a person", "بقرار شخص")},
    "standing": {"decided": ("Decided", "حُسمت"), "unlinked": ("No evidence is linked", "لا دليل مرتبط بها"), "unclassified": ("Not classified", "غير مصنّفة"), "set aside": ("Set aside", "مستبعدة"),
                 "governs": ("A rule that other statements are held against", "قاعدة تُقاس بها عبارات أخرى"), "asserts nothing": ("Asserts nothing", "لا تقرر شيئًا"), "removed": ("Removed", "أُزيلت")},
    "role": {"behavior": ("What the product does", "ما يفعله المنتج"), "obligation": ("What was promised", "ما وُعد به"), "publication": ("What readers are told", "ما يُقال للقرّاء"),
             "measurement": ("What was measured", "ما جرى قياسه"), "translation": ("What the other language says", "ما تقوله اللغة الأخرى")},
    "completeness": {"complete": ("complete", "مكتمل"), "partial": ("in part", "جزئي"), "unknown": ("unknown", "غير معروف"), "missing": ("not captured", "لم يُلتقط")},
    "approval": {"approved": ("approved", "معتمد"), "draft": ("draft", "مسودة"), "unstated": ("not stated", "غير مذكور")},
    "state": {"current": ("current", "حالي"), "archived": ("archived", "مؤرشف"), "draft": ("draft", "مسودة"), "removed": ("removed", "محذوف"), "unknown": ("unknown", "غير معروف")},
    "truth": {"true": ("yes", "نعم"), "false": ("no", "لا")},
    "open": {"recheck": ("Answers to confirm again", "إجابات تحتاج إلى تأكيد جديد"), "undecided": ("No rule can decide", "لا قاعدة تحسمها"), "insufficient": ("Not proven", "غير مثبتة"), "partial": ("Compared only in part", "قورنت جزئيًا فقط"),
             "comparison": ("Documents that disagree", "مستندات متعارضة"), "unlinked": ("Statements without evidence", "عبارات بلا أدلة"), "unclassified": ("Statements that may need evidence", "عبارات قد تحتاج إلى أدلة"),
             "place": ("Statements that were not found again", "عبارات لم يُعثر عليها مجددًا"), "evidence": ("Evidence that was not found", "أدلة لم يُعثر عليها"), "undocumented": ("Public names that no page explains", "أسماء عامة لا تشرحها أي صفحة"),
             "unread": ("Parts that could not be examined", "أجزاء تعذّر فحصها"), "gap": ("Sources and files that were not captured", "مصادر وملفات لم تُقرأ"), "duty": ("Obligations nobody compared with the product", "التزامات لم يقارنها أحد بالمنتج")},
    "settles": {"recheck": ("The evidence behind an earlier answer changed. Somebody has to decide again.", "تغيّر الدليل الذي استندت إليه إجابة سابقة. يجب أن يبتّ شخص فيها من جديد."),
                "undecided": ("Read the evidence and record an answer.", "اقرأ الأدلة وسجّل إجابة."), "insufficient": ("Name evidence that answers the question, or record an answer.", "حدّد دليلًا يجيب عن السؤال، أو سجّل إجابة."),
                "partial": ("Read what was not compared and record an answer.", "اقرأ ما لم يُقارَن وسجّل إجابة."), "comparison": ("Confirm or dismiss the difference.", "أكّد الاختلاف أو استبعده."),
                "unlinked": ("Link evidence, or say that none is needed.", "اربط دليلًا، أو بيّن أنه لا حاجة إليه."), "unclassified": ("Say what kind of statement it is.", "بيّن نوع العبارة."),
                "place": ("Confirm that the statement is gone, or name its new place.", "أكّد أن العبارة أُزيلت، أو حدّد موضعها الجديد."), "evidence": ("Name other evidence, or restore what was removed.", "حدّد دليلًا آخر، أو أعد ما أُزيل."),
                "undocumented": ("Describe the name, or list it as internal.", "اشرح الاسم، أو أدرجه ضمن الأسماء الداخلية."), "unread": ("See the reason of each line.", "راجع السبب المذكور في كل سطر."),
                "gap": ("Capture it, or take it out of the project.", "التقطها، أو أخرجها من المشروع."), "duty": ("Link evidence from the product. An audit is complete without it.", "اربط دليلًا من المنتج. يكتمل التدقيق بدونه.")},
    "action": {"docs": ("Correct the statement, or show why it is right.", "تصحيح العبارة، أو بيان سبب صحتها."),
               "product": ("Keep the promise, or withdraw it where it was made. Editing the page does not settle it.", "الوفاء بالتعهد، أو سحبه حيث ورد. تعديل الصفحة وحده لا يحسم الأمر."),
               "publication": ("Publish the page as it was written.", "نشر الصفحة كما كُتبت."), "translation": ("Correct the version in the other language.", "تصحيح النسخة باللغة الأخرى."),
               "policy": ("Say which policy applies.", "تحديد السياسة السارية."), "unassigned": ("Decide who looks into it.", "تحديد من يتابع الأمر.")},
    "type": {"contradiction": ("The evidence contradicts it", "تخالفها الأدلة"), "conflict": ("The evidence disagrees", "الأدلة متعارضة"), "imported": ("From an earlier audit", "من تدقيق سابق")},
    "difference": {
        "added": ("Added text", "نص مضاف"), "address": ("Same address", "عنوان مشترك"), "agreement": ("Agreement of words", "تطابق الكلمات نحويًا"), "code": ("Command or name", "أمر أو اسم"), "comment": ("Editors’ comment", "تعليق للمحررين"),
        "content": ("Other content", "محتوى آخر"), "description": ("Description of the page", "وصف الصفحة"), "direction": ("Direction of the text", "اتجاه النص"), "draft": ("Draft", "مسودة"), "error": ("Error page", "صفحة خطأ"),
        "fallback": ("Page in another language", "صفحة بلغة أخرى"), "hidden": ("Hidden text", "نص مخفي"), "image": ("Picture", "صورة"), "index": ("List of pages", "قائمة الصفحات"), "label": ("Label of the program", "تسمية في البرنامج"),
        "language": ("Stated language", "اللغة المذكورة"), "layout": ("Layout", "التنسيق"), "link": ("Link", "رابط"), "meaning": ("Meaning", "المعنى"), "metadata": ("Data for search engines", "بيانات محركات البحث"), "missing": ("Missing text", "نص مفقود"),
        "more": ("Further differences", "اختلافات أخرى"), "notice": ("Warning", "تحذير"), "order": ("Order of steps", "ترتيب الخطوات"), "origin": ("No original", "لا أصل لها"), "page": ("Page", "الصفحة"), "placeholder": ("Unfilled placeholder", "موضع لم يُملأ"),
        "plural": ("Plural forms", "صيغ الجمع"), "review": ("Not confirmed", "غير مؤكدة"), "scope": ("Who or what it applies to", "من أو ما تنطبق عليه"), "section": ("Missing section", "قسم مفقود"), "spelling": ("Spelling", "الإملاء"),
        "stale": ("Outdated text", "نص قديم"), "stray": ("Page without a source", "صفحة بلا مصدر"), "string": ("Label of the site", "تسمية في الموقع"), "style": ("Style sheet", "ورقة الأنماط"), "term": ("Agreed term", "مصطلح متفق عليه"),
        "title": ("Title", "العنوان"), "twice": ("Given twice", "وارد مرتين"), "unread": ("Not examined", "لم يُفحص"), "untranslated": ("Not translated", "غير مترجم"), "value": ("Value", "القيمة"), "wording": ("Wording", "الصياغة"),
    },
    "hidden": {"conclusions": ("answers that rest on other sources", "إجابات تستند إلى مصادر أخرى"), "explanations": ("explanations", "الشروح"), "evidence": ("evidence", "الأدلة"), "remarks": ("remarks of people", "ملاحظات الأشخاص"),
               "people": ("who decided and when", "من قرّر ومتى"), "owners": ("who is responsible", "الجهة المسؤولة"), "scopes": ("scopes", "النطاقات"), "revisions": ("revisions", "المراجعات"), "ids": ("the original reference numbers", "أرقام المراجع الأصلية"),
               "open": ("open questions", "الأسئلة المفتوحة"), "settled": ("settled findings", "الملاحظات المنتهية")},
    "language": {"ar": ("Arabic", "العربية"), "en": ("English", "الإنجليزية"), "fr": ("French", "الفرنسية"), "de": ("German", "الألمانية"), "es": ("Spanish", "الإسبانية"), "pt": ("Portuguese", "البرتغالية"),
                 "it": ("Italian", "الإيطالية"), "nl": ("Dutch", "الهولندية"), "tr": ("Turkish", "التركية"), "fa": ("Persian", "الفارسية"), "ur": ("Urdu", "الأردية"), "he": ("Hebrew", "العبرية"), "hi": ("Hindi", "الهندية"),
                 "id": ("Indonesian", "الإندونيسية"), "ru": ("Russian", "الروسية"), "zh": ("Chinese", "الصينية"), "ja": ("Japanese", "اليابانية"), "ko": ("Korean", "الكورية")},
    "relation": {"ne": ("not {value}", "غير {value}"), "lt": ("less than {value}", "أقل من {value}"), "le": ("at most {value}", "{value} كحد أقصى"), "gt": ("more than {value}", "أكثر من {value}"),
                 "ge": ("at least {value}", "{value} كحد أدنى"), "in": ("one of {value}", "أحد القيم {value}"), "contains": ("contains {value}", "يتضمن {value}"), "matches": ("matches {value}", "يطابق {value}")},
    "kind": {"statement": ("Statement", "عبارة"), "page": ("Page as written", "الصفحة كما كُتبت"), "version": ("Version as the original", "الترجمة كالأصل")},
    "lost": {"changed": ("not on the page now", "غير موجودة في الصفحة الآن"), "gone": ("its page is not there now", "صفحتها غير موجودة الآن"), "unread": ("nobody can tell whether it still stands there", "لا يُعرف هل ما زالت هناك")},
    "became": {"stands": ("Still there", "ما زالت موجودة"), "changed": ("Not on the page now", "غير موجودة في الصفحة الآن"), "gone": ("The page is not there now", "الصفحة غير موجودة الآن"), "unread": ("Not known", "غير معروف")},
    "found": {"resolved": ("found", "وُجدت"), "ambiguous": ("in several places", "في عدة مواضع"), "missing": ("not found", "لم توجد"), "unresolved": ("not found word for word", "لم توجد بنصها"), "inaccessible": ("not accessible", "لا يمكن الوصول إليها")},
    "read": {"resolved": ("found", "وُجد"), "moved": ("found in another place", "وُجد في موضع آخر"), "ambiguous": ("in several places", "في عدة مواضع"), "missing": ("not found", "لم يوجد"), "inaccessible": ("not accessible", "لا يمكن الوصول إليه")},
    "sheet": {"summary": ("Summary", "الملخص"), "findings": ("Findings", "الملاحظات"), "causes": ("Common causes", "الأسباب المشتركة"), "statements": ("Statements", "العبارات"), "evidence": ("Evidence", "الأدلة"), "open": ("Open questions", "الأسئلة المفتوحة"), "sources": ("Sources", "المصادر")},
    "column": {"mechanism": ("How it came about", "كيف نشأت"), "findings": ("Number of findings", "عدد الملاحظات"), "correction": ("Correction", "التصحيح"), "summary": ("What was corrected", "ما جرى تصحيحه"), "editor": ("Written by", "كتبه"),
               "approved_by": ("Approved by", "وافق عليه"), "verifier": ("Verified by", "تحقق منه"), "outstanding": ("Places left", "المواضع المتبقية"), "finding_ids": ("Reference of the findings", "مرجع الملاحظات"),
               "finding": ("Finding", "الملاحظة"), "status": ("Status", "الحالة"), "severity": ("Severity", "الخطورة"), "owner": ("Responsible", "الجهة المسؤولة"), "type": ("Kind of problem", "نوع المشكلة"), "question": ("Question", "السؤال"),
               "title": ("Title", "العنوان"), "statement": ("Statement", "العبارة"), "source": ("Source", "المصدر"), "path": ("File", "الملف"), "line": ("Line", "السطر"), "position": ("Position in the file", "الموضع في الملف"), "language": ("Language", "اللغة"), "edition": ("Edition", "الطبعة"),
               "state": ("State of the page", "حالة الصفحة"), "scope": ("Scope", "النطاق"), "stated": ("Stated", "المذكور"), "observed": ("Found", "الموجود"), "detail": ("Explanation", "الشرح"), "impact": ("Effect", "الأثر"),
               "fix": ("Suggested correction", "التصحيح المقترح"), "reason": ("Reason", "السبب"), "cause": ("Cause", "أصل المشكلة"), "words_before": ("Words before the correction", "الصياغة قبل التصحيح"), "words_after": ("Words of the correction", "الصياغة في التصحيح"), "since": ("Change", "التغيير"), "evidence": ("Evidence", "الدليل"), "places": ("Number of places", "عدد المواضع"),
               "place": ("Reference of the place", "مرجع الموضع"), "answers": ("Reference of the answers", "مرجع الإجابات"), "evidence_ids": ("Reference of the evidence", "مرجع الأدلة"), "kind": ("Kind", "النوع"), "standing": ("Standing", "الوضع"),
               "found": ("Place", "الموضع"), "verdict": ("Answer", "الإجابة"), "before": ("Answer before", "الإجابة السابقة"), "basis": ("Decided", "طريقة القرار"), "actor": ("By", "بواسطة"), "decided_at": ("At", "الوقت"),
               "answer": ("Reference of the answer", "مرجع الإجابة"), "text": ("Text", "النص"), "id": ("Reference", "المرجع"), "role": ("Role", "الدور"), "approval": ("Approval", "الاعتماد"), "languages": ("Languages", "اللغات"),
               "revision": ("Revision", "المراجعة"), "captured_at": ("Captured", "وقت الالتقاط"), "completeness": ("Completeness", "الاكتمال"), "files": ("Files", "عدد الملفات"), "snapshot": ("Snapshot", "اللقطة"),
               "excerpt": ("Excerpt", "المقتطف"), "limits": ("Limits", "الحدود"), "number": ("Old number", "الرقم القديم"), "audit": ("Earlier audit", "التدقيق السابق"), "earlier_statement": ("What the earlier audit had read", "ما قرأه التدقيق السابق"),
               "became": ("What became of it", "ما آل إليه"), "today": ("What stands there now", "ما يوجد هناك الآن")},
    "row": {"findings": ("Findings", "الملاحظات"), "places": ("Places", "المواضع"), "answers": ("Answers", "الإجابات"), "open": ("Open questions", "الأسئلة المفتوحة")},
    "property": {"severity": ("Severity", "الخطورة"), "owner": ("Responsible", "الجهة المسؤولة"), "status": ("Status", "الحالة"), "since": ("Change", "التغيير"), "question": ("Question", "السؤال"), "source": ("Source", "المصدر"),
                 "language": ("Language", "اللغة"), "verdict": ("Answer", "الإجابة")},
}

# Fixed sentences of the comparisons and of an import. Whatever is not here is shown in English and marked as such.
SENTENCES = {
    "This earlier audit does not say when it was made. It gives no totals either, so KazProof cannot tell whether something is missing from it.":
        "لا يذكر هذا التدقيق السابق متى أُجري. ولا يذكر أعدادًا إجمالية أيضًا، لذلك لا يستطيع KazProof معرفة هل ينقص منه شيء.",
    "Readers of this language do not get what the original says.": "لا يصل إلى قرّاء هذه اللغة ما يقوله الأصل.",
    "Readers of this language do not get this page.": "لا تصل هذه الصفحة إلى قرّاء هذه اللغة.",
    "Readers of only one language get a page that is not valid.": "يحصل قرّاء لغة واحدة فقط على صفحة غير سارية.",
    "Readers of this language do not learn this.": "لا يعلم قرّاء هذه اللغة بذلك.",
    "Readers of this language do not get this section.": "لا يصل هذا القسم إلى قرّاء هذه اللغة.",
    "Readers get text in a language that they did not choose.": "يحصل القرّاء على نص بلغة لم يختاروها.",
    "Readers of this language are told something that the original does not say.": "يُقال لقرّاء هذه اللغة ما لا يقوله الأصل.",
    "Readers of this language act on another value.": "يعتمد قرّاء هذه اللغة على قيمة مختلفة.",
    "Readers of this language understand another duty, condition or the opposite.": "يفهم قرّاء هذه اللغة واجبًا أو شرطًا مختلفًا، أو عكس المقصود.",
    "Readers of this language take the statement for valid for other people or cases.": "يظن قرّاء هذه اللغة أن العبارة تنطبق على أشخاص آخرين أو حالات أخرى.",
    "Readers meet two names for one thing.": "يجد القرّاء اسمين لشيء واحد.",
    "Readers look for a button or menu that the program calls differently.": "يبحث القرّاء عن زر أو قائمة لها اسم آخر في البرنامج.",
    "Readers copy a command or name that does not work.": "ينسخ القرّاء أمرًا أو اسمًا لا يعمل.",
    "The program shows an unfinished text or stops.": "يعرض البرنامج نصًا غير مكتمل أو يتوقف.",
    "The program shows a wrong form for some numbers.": "يعرض البرنامج صيغة خاطئة مع بعض الأعداد.",
    "The words of the sentence do not fit together.": "كلمات الجملة غير متوافقة.",
    "Readers follow the steps in another order.": "يتبع القرّاء الخطوات بترتيب مختلف.",
    "Readers of this language do not see that this passage warns them.": "لا يرى قرّاء هذه اللغة أن هذا المقطع تحذير لهم.",
    "Commands, paths or numbers are shown in a misleading order.": "تظهر الأوامر أو المسارات أو الأرقام بترتيب مضلّل.",
    "Programs handle the text as another language.": "تعامل البرامج النص على أنه بلغة أخرى.",
    "Search results and navigation name the page wrongly or in another language.": "تسمّي نتائج البحث وقوائم التنقل الصفحة باسم خاطئ أو بلغة أخرى.",
    "Search results describe the page wrongly or in another language.": "تصف نتائج البحث الصفحة وصفًا خاطئًا أو بلغة أخرى.",
    "Readers of this language miss a picture or its description.": "تنقص قرّاء هذه اللغة صورة أو وصفها.",
    "Readers of this language do not arrive where the original sends them.": "لا يصل قرّاء هذه اللغة إلى حيث يوجّههم الأصل.",
    "Readers of this language still get what the original said earlier.": "ما زال قرّاء هذه اللغة يقرؤون ما كان الأصل يقوله سابقًا.",
    "The program ignores one of the two texts.": "يتجاهل البرنامج أحد النصين.",
    "Nobody can tell whether this page is still right.": "لا يمكن لأحد أن يعرف هل ما زالت هذه الصفحة صحيحة.",
    "Readers do not get what was written.": "لا يصل إلى القرّاء ما كُتب.",
    "Readers act on another value than the one that was written.": "يعتمد القرّاء على قيمة غير التي كُتبت.",
    "Readers understand the opposite or another duty than the one that was written.": "يفهم القرّاء عكس ما كُتب أو واجبًا غير الذي كُتب.",
    "Readers get another wording than the one that was written.": "تصل إلى القرّاء صياغة غير التي كُتبت.",
    "The site shows other characters than the page has.": "يعرض الموقع أحرفًا غير الموجودة في الصفحة.",
    "Readers do not get this passage at all.": "لا يصل هذا المقطع إلى القرّاء إطلاقًا.",
    "Readers do not get this section at all.": "لا يصل هذا القسم إلى القرّاء إطلاقًا.",
    "Some readers do not see this passage, although it is in the page.": "لا يرى بعض القرّاء هذا المقطع مع أنه موجود في الصفحة.",
    "Readers do not see that this passage warns them.": "لا يرى القرّاء أن هذا المقطع تحذير لهم.",
    "Commands or lists read differently from how they were written.": "تُقرأ الأوامر أو القوائم على غير ما كُتبت.",
    "Readers find no usable page at this address.": "لا يجد القرّاء صفحة صالحة في هذا العنوان.",
    "Only one of the pages can be reached.": "لا يمكن الوصول إلا إلى إحدى الصفحتين.",
    "Readers get an error instead of the page.": "تظهر للقرّاء رسالة خطأ بدلًا من الصفحة.",
    "Readers get the page in another language without being told.": "يحصل القرّاء على الصفحة بلغة أخرى دون تنبيه.",
    "Readers get the text of something else.": "يحصل القرّاء على نص يخص شيئًا آخر.",
    "Readers take a text for valid that was not released or was replaced.": "يظن القرّاء أن النص سارٍ مع أنه لم يصدر أو استُبدل.",
    "Readers still get a text that was removed.": "ما زال القرّاء يقرؤون نصًا أُزيل.",
    "Readers get a text that no written page explains.": "يحصل القرّاء على نص لا تفسّره أي صفحة مكتوبة.",
    "Readers get an old, foreign or unfinished label.": "تظهر للقرّاء تسمية قديمة أو بلغة أخرى أو غير مكتملة.",
    "Readers see an unfinished expression.": "يرى القرّاء تعبيرًا غير مكتمل.",
    "Readers see a remark that was not meant for them.": "يرى القرّاء ملاحظة لم تكن موجهة إليهم.",
    "Readers miss a picture or its description.": "تنقص القرّاء صورة أو وصفها.",
    "Readers do not arrive where the page sends them.": "لا يصل القرّاء إلى حيث توجّههم الصفحة.",
    "Search results and browser tabs name the page wrongly.": "تسمّي نتائج البحث وعلامات تبويب المتصفح الصفحة باسم خاطئ.",
    "Search results and previews describe the page wrongly.": "تصف نتائج البحث والمعاينات الصفحة وصفًا خاطئًا.",
    "Search engines treat the page differently from what was intended.": "تعامل محركات البحث الصفحة على غير ما أُريد.",
    "Browsers, search engines and screen readers handle the text wrongly.": "تعالج المتصفحات ومحركات البحث وقارئات الشاشة النص معالجة خاطئة.",
    "Readers still reach a page that nobody maintains.": "ما زال القرّاء يصلون إلى صفحة لا يتابعها أحد.",
    "Readers and search engines miss pages or are sent to missing ones.": "يفوّت القرّاء ومحركات البحث صفحات، أو يُوجَّهون إلى صفحات غير موجودة.",
    "No evidence is linked.": "لا دليل مرتبط بها.",
    "Nobody classified the statement.": "لم يصنّف أحد هذه العبارة.",
    "Nobody compared this duty with the product.": "لم يقارن أحد هذا الالتزام بالمنتج.",
    "No statement for readers describes it.": "لا تشرحه أي عبارة موجهة إلى القرّاء.",
    "The source was never captured.": "لم يُلتقط هذا المصدر قط.",
    "No statement of this source is known, so nothing was examined.": "لا تُعرف أي عبارة من هذا المصدر، لذلك لم يُفحص شيء.",
    "The newest evidence no longer contradicts the statement.": "لم تعد أحدث الأدلة تخالف العبارة.",
    "The evidence contradicts the statement again.": "عادت الأدلة تخالف العبارة.",
    "The place of the statement is missing.": "لم يُعثر على موضع العبارة.",
    "The place of the statement is ambiguous.": "للعبارة أكثر من موضع محتمل.",
    "The page does not have this sentence now.": "لا توجد هذه العبارة في الصفحة الآن.",
    "The page is not in the source now.": "لا توجد هذه الصفحة في المصدر الآن.",
    "Nobody can tell whether this sentence still stands on its page.": "لا يُعرف هل ما زالت هذه العبارة في صفحتها.",
    "The place of the statement is unresolved.": "لم يُحدَّد موضع العبارة.",
    "The place of the statement is inaccessible.": "تعذّر الوصول إلى موضع العبارة.",
}
# Counted by themselves, by 3 to 10 and by 11 to 99. Any other unit is shown as the source names it.
ARABIC_UNITS = {
    "millisecond": ("ملي ثانية", "ملي ثانية", "ملي ثانية"), "second": ("ثانية", "ثوانٍ", "ثانية"), "minute": ("دقيقة", "دقائق", "دقيقة"), "hour": ("ساعة", "ساعات", "ساعة"), "day": ("يوم", "أيام", "يومًا"),
    "workday": ("يوم عمل", "أيام عمل", "يوم عمل"), "week": ("أسبوع", "أسابيع", "أسبوعًا"), "month": ("شهر", "أشهر", "شهرًا"), "quarter": ("ربع سنة", "أرباع سنة", "ربع سنة"), "year": ("سنة", "سنوات", "سنة"),
    "byte": ("بايت", "بايت", "بايت"), "kilobyte": ("كيلوبايت", "كيلوبايت", "كيلوبايت"), "megabyte": ("ميغابايت", "ميغابايت", "ميغابايت"), "gigabyte": ("غيغابايت", "غيغابايت", "غيغابايت"),
    "terabyte": ("تيرابايت", "تيرابايت", "تيرابايت"), "gram": ("غرام", "غرامات", "غرامًا"), "kilogram": ("كيلوغرام", "كيلوغرامات", "كيلوغرامًا"), "meter": ("متر", "أمتار", "مترًا"),
    "foot": ("قدم", "أقدام", "قدمًا"), "inch": ("بوصة", "بوصات", "بوصة"), "mile": ("ميل", "أميال", "ميلًا"), "liter": ("لتر", "لترات", "لترًا"), "milliliter": ("مليلتر", "مليلترات", "مليلترًا"), "celsius": ("°م", "°م", "°م"), "fahrenheit": ("°ف", "°ف", "°ف"),
    "centimeter": ("سنتيمتر", "سنتيمترات", "سنتيمترًا"), "millimeter": ("مليمتر", "مليمترات", "مليمترًا"), "kilometer": ("كيلومتر", "كيلومترات", "كيلومترًا"),
    "user": ("مستخدم", "مستخدمين", "مستخدمًا"), "seat": ("مقعد", "مقاعد", "مقعدًا"), "file": ("ملف", "ملفات", "ملفًا"), "page": ("صفحة", "صفحات", "صفحة"), "record": ("سجل", "سجلات", "سجلًا"),
    "character": ("حرف", "أحرف", "حرفًا"), "item": ("عنصر", "عناصر", "عنصرًا"), "device": ("جهاز", "أجهزة", "جهازًا"), "member": ("عضو", "أعضاء", "عضوًا"), "administrator": ("مسؤول", "مسؤولين", "مسؤولًا"), "project": ("مشروع", "مشاريع", "مشروعًا"),
    "request": ("طلب", "طلبات", "طلبًا"), "attempt": ("محاولة", "محاولات", "محاولة"), "copy": ("نسخة", "نسخ", "نسخة"), "row": ("صف", "صفوف", "صفًا"), "test": ("اختبار", "اختبارات", "اختبارًا"), "time": ("مرة", "مرات", "مرة"),
    "kibibyte": ("كيبيبايت", "كيبيبايت", "كيبيبايت"), "mebibyte": ("ميبيبايت", "ميبيبايت", "ميبيبايت"), "gibibyte": ("غيبيبايت", "غيبيبايت", "غيبيبايت"), "tebibyte": ("تيبيبايت", "تيبيبايت", "تيبيبايت"), "milligram": ("مليغرام", "مليغرامات", "مليغرامًا"),
    "lb": ("رطل", "أرطال", "رطلًا"), "oz": ("أونصة", "أونصات", "أونصة"),
}
# Two of them are one word, which ends in another way behind `more than`. Other units keep the figure.
ARABIC_TWO = {"second": "ثانيت", "minute": "دقيقت", "hour": "ساعت", "day": "يوم", "workday": "يوم عمل", "week": "أسبوع", "month": "شهر", "year": "سنت", "meter": "متر", "file": "ملف", "page": "صفحت", "record": "سجل", "user": "مستخدم", "seat": "مقعد", "character": "حرف", "item": "عنصر", "device": "جهاز", "member": "عضو", "administrator": "مسؤول", "project": "مشروع", "request": "طلب", "attempt": "محاولت", "copy": "نسخت",
              "row": "صف", "test": "اختبار", "time": "مرت", "lb": "رطل", "oz": "أونصت"}
_FIELD = re.compile(r"\{(\w+)\}")


def fill(pattern: str, **values: Inline | Text | int) -> Text:
    parts: list[Inline] = []
    for number, piece in enumerate(_FIELD.split(pattern)):
        if number % 2:
            value = values[piece]
            parts += value if isinstance(value, tuple) else [str(value) if isinstance(value, int) else value]
        elif piece:
            parts.append(piece)
    return tuple(parts)


def amount(number: str, unit: str, *, after: bool = False) -> str:
    """A figure with its unit as Arabic counts it: `يوم واحد`, `يومان`, `3 أيام`, `11 يومًا`. `after` stands behind a word such as `أقل من`."""
    one, few, many = ARABIC_UNITS[unit]
    if number == "1":
        return f"{one} {'واحدة' if one.split()[0].endswith('ة') else 'واحد'}" if unit in ARABIC_TWO else f"{number} {one}"
    if number == "2" and unit in ARABIC_TWO:
        first, _, rest = ARABIC_TWO[unit].partition(" ")
        return f"{first}{'ي' if after else 'ا'} {rest}" if rest else first + ("ين" if after else "ان")
    count = int(number) % 100 if number.isdecimal() else 0
    return f"{number} {few if 3 <= count <= 10 else many if count > 10 else one}"


def shorten(text: str, size: int = 140) -> str:
    """At most so many characters, cut between words."""
    text = " ".join(text.split())
    if len(text) <= size:
        return text
    head = text[:size].rpartition(" ")[0]
    return (head if len(head) > size // 2 else text[:size]).rstrip(" ,;:–-") + "…"


class Words:
    """The texts of one language."""

    def __init__(self, language: str):
        self.language, self.column = language, LANGUAGES.index(language)
        self.english = VALUES["language"][language][0]

    def __call__(self, key: str, **values: Inline | Text | int) -> Text:
        return fill(TEXTS[key][self.column], **values)

    def text(self, key: str) -> str:
        return TEXTS[key][self.column]

    def name(self, group: str, value: str) -> str | None:
        """The name of a value, or nothing if somebody else made it up."""
        found = VALUES[group].get(value)
        return found[self.column] if found else None

    def value(self, item: Value | None) -> Text:
        """A value with its unit, as this language counts it."""
        if item is None:
            return ("–",)
        if item.form in ("nothing", "truth"):
            return (self.text("nothing found") if item.form == "nothing" else self.name("truth", item.value) or item.value,)
        said: Text = (Quote(shorten(item.value)),) if item.form == "text" else (Name(shorten(item.value)),)
        if item.unit and self.language == "ar" and (forms := ARABIC_UNITS.get(item.unit)):
            count = int(item.value) % 100 if item.value.isdecimal() else 0
            said = (*said, " " + forms[1 if 3 <= count <= 10 else 2 if count > 10 else 0])
            if item.value in ("1", "2") and item.unit in ARABIC_TWO:  # One word says both.
                said = (amount(item.value, item.unit, after=item.relation in ("ne", "lt", "gt", "in")),)
        elif item.unit:
            said = (Name(show(Decimal(item.value) if item.form == "number" else item.value, item.unit)),)
        around = VALUES["relation"].get(item.relation)
        return fill(around[self.column], value=said) if around else said
