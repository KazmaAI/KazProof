"""Arabic words by the English word they stand for. One Arabic word can have several meanings, and then it is listed with each.

Verbs are listed in the present tense of the third person, all other persons are derived from it. Articles, attached
particles, pronouns and regular plurals are removed before a word is looked up.
"""
from __future__ import annotations

from collections.abc import Callable
import re

_WORDS = """
able: قادر قدرة
above: أعلاه فوق
accept: قبول يقبل مقبول
access: وصول نفاذ يصل دخول ولوج
accident: حادث حوادث
account: حساب حسابات
accurate: دقيق
action: إجراء إجراءات عملية
activate: تفعيل تنشيط يفعل ينشط
active: نشط نشطة فعال فعالة
activity: نشاط أنشطة نشاطات
ad: إعلان إعلانات
adapt: تكييف
add: إضافة يضيف أضف إلحاق مضاف
additional: إضافي إضافية
address: عنوان عناوين
adjust: ضبط يضبط تعديل
administrator: مسؤول مشرف مشرفون مدير مدراء
adult: بالغ بالغون بالغين
advanced: متقدم
affect: تأثير يؤثر
after: بعد عقب
again: مجددا ثانية
agent: وكيل وكلاء
agree: موافقة يوافق اتفاق
agreement: اتفاقية اتفاقيات اتفاق
air: هواء
airport: مطار مطارات
alarm: إنذار إنذارات
alert: تنبيه تنبيهات إنذار
all: كل جميع كافة
allow: سماح يسمح مسموح يتيح إتاحة يجيز
alternative: بديل بدائل
amount: مبلغ مبالغ مقدار كمية قيمة
animal: حيوان حيوانات
announce: إعلان يعلن
annual: سنوي سنويا
answer: إجابة جواب يجيب رد يرد إجابات
apartment: شقة
app: تطبيق تطبيقات
appear: ظهور يظهر
apply: تطبيق يطبق تسري يسري ينطبق
approval: موافقة اعتماد
approve: موافقة يوافق اعتماد يعتمد معتمد
archive: أرشيف أرشفة يؤرشف مؤرشف
area: منطقة مناطق مساحة مجال
argument: وسيط وسائط معامل
array: مصفوفة مصفوفات
arrive: وصول يصل
arrow: سهم أسهم
article: مقال مقالة مادة
ask: سؤال يسأل طلب يطلب اسأل
assign: تعيين يعين إسناد يسند تخصيص
assist: مساعدة يساعد
attach: إرفاق يرفق مرفق مرفقات ملحق
attack: هجوم هجمات مهاجم مهاجمون
attempt: محاولة محاولات يحاول
audio: صوت صوتي
audit: تدقيق مراجعة
authentication: مصادقة توثيق استيثاق
author: مؤلف كاتب
authorize: مخول تخويل يخول
automatic: تلقائي تلقائيا آلي آليا ملء
available: متاح متوفر يتوفر إتاحة توفر
average: متوسط معدل وسطي
background: خلفية
backup: احتياطي احتياطية نسخة نسخ
bag: حقيبة حقائب كيس أكياس
balance: رصيد
bank: بنك بنكي مصرف مصرفي
bar: شريط أشرطة
basic: أساسي أساس أساسية
battery: بطارية بطاريات
become: يصبح
before: قبل
begin: بدء بداية يبدأ ابدأ انطلاق
behavior: سلوك
behind: خلف وراء
believe: يعتقد
belong: ينتمي
below: أدناه تحت
benefit: فائدة ميزة مزايا
best: أفضل
better: أفضل
between: بين
bicycle: دراجة دراجات
bill: فاتورة فواتير فوترة
black: أسود سوداء
block: حظر يحظر محظور كتلة
blue: أزرق زرقاء
boat: قارب قوارب
book: كتاب كتب حجز يحجز
bookmark: مرجعية إشارة إشارات
borrow: اقتراض
both: كلا كلتا
bottle: زجاجة
bottom: أسفل سفلي
box: صندوق علبة مربع
brake: فرامل مكابح
branch: فرع فروع
brand: علامة
break: كسر يكسر استراحة
bring: إحضار يحضر جلب
broken: مكسور معطل
browse: تصفح يتصفح
browser: متصفح متصفحات
build: بناء يبني إنشاء
building: مبنى مباني
bus: حافلة حافلات
business: عمل أعمال شركة تجاري مؤسسة
button: زر أزرار
buy: شراء يشتري اشتر مشتريات
cable: كابل كبل سلك
cache: مؤقت مخبأ
calculate: حساب يحسب احتساب يحتسب
calendar: تقويم
call: اتصال مكالمة يتصل استدعاء
camera: كاميرا كاميرات
cancel: إلغاء يلغي ملغى ألغ
candidate: مرشح
capacity: سعة قدرة
capture: التقاط يلتقط
car: سيارة سيارات
card: بطاقة بطاقات
carrier: ناقل
carry: حمل يحمل
cart: سلة
case: حالة حالات
cash: نقد نقدا
cashier: كاشير صراف
category: فئة فئات تصنيف
cause: سبب يسبب تسبب
certificate: شهادة شهادات
change: تغيير تغير يغير يتغير تعديل يعدل تبديل
chapter: فصل فصول
character: حرف حروف أحرف محرف محارف
charge: رسوم خصم يخصم يحتسب شحن
charger: شاحن
chat: محادثة محادثات دردشة
check: تحقق يتحقق فحص يفحص
child: طفل أطفال
choice: خيار خيارات اختيار
choose: اختيار يختار اختر انتقاء
citizen: مواطن
city: مدينة مدن
claim: مطالبة
class: صنف فئة أصناف صف صفوف
clean: تنظيف ينظف نظيف نظافة
clear: مسح يمسح واضح
click: نقر ينقر انقر ضغط اضغط
clinic: عيادة عيادات
clipboard: حافظة
close: إغلاق يغلق مغلق أغلق إقفال
clothes: ملابس
cloud: سحابة سحابي
cluster: عنقود مجموعة
coach: حافلة حافلات
code: رمز رموز كود شيفرة
colleague: زميل زملاء
collect: جمع يجمع
color: لون ألوان
colour: لون ألوان
column: عمود أعمدة
combine: دمج يدمج جمع
command: أمر أوامر
comment: تعليق تعليقات يعلق
common: شائع مشترك عام
company: شركة شركات
compare: مقارنة يقارن
compatible: متوافق توافق
compensate: تعويض يعوض
complete: اكتمال يكتمل كامل مكتمل إكمال يكمل إتمام
comply: امتثال يمتثل التزام يلتزم
compress: ضغط يضغط مضغوط
computer: حاسوب كمبيوتر حاسب
condition: شرط شروط حالة
confidential: سري سرية
configuration: إعداد إعدادات تهيئة تكوين
configure: إعداد يعد تهيئة يهيئ ضبط يضبط تكوين
confirm: تأكيد يؤكد أكد
congratulation: تهانينا تهنئة
connect: اتصال يتصل ربط يربط توصيل متصل
connection: اتصال اتصالات ربط
consent: موافقة رضا قبول
consist: يتكون يتألف
consult: استشارة يستشير
contact: تواصل يتواصل اتصال يتصل جهة
contain: احتواء يحتوي يضم يتضمن يشمل
container: حاوية حاويات
content: محتوى محتويات مضمون
continue: متابعة يتابع استمرار يستمر مواصلة يواصل
contract: عقد عقود
control: تحكم يتحكم ضبط
conversation: محادثة محادثات
convert: تحويل يحول
copy: نسخ ينسخ نسخة انسخ
corner: زاوية ركن
correct: صحيح تصحيح يصحح
cost: تكلفة تكاليف يكلف كلفة ثمن
count: عدد يعد عد
country: بلد بلدان دولة دول
course: دورة مقرر مساق
court: محكمة
crash: تعطل عطل
create: إنشاء ينشئ أنشئ إعداد
credential: اعتماد
currency: عملة عملات
current: حالي جاري الحالية
custom: مخصص مخصصة خاص
customer: عميل عملاء زبون زبائن
customize: تخصيص يخصص مخصص
daily: يومي يوميا
damage: تلف ضرر أضرار تالف
damaged: تالف تالفة متضرر
dangerous: خطر خطير خطرة
data: بيانات معطيات
database: قاعدة قواعد
date: تاريخ تواريخ موعد
day: يوم أيام يوما يومين
deadline: موعد مهلة
decide: قرار يقرر
decrease: خفض يخفض انخفاض ينخفض تقليل يقلل نقصان
default: افتراضي افتراضيا
define: تعريف يعرف تحديد يحدد
degree: درجة درجات
delay: تأخير يتأخر تأخر
delete: حذف يحذف محذوف احذف إزالة يزيل أزل مسح يمسح
deliver: تسليم يسلم توصيل يوصل
delivery: توصيل تسليم
deny: رفض يرفض منع
depart: مغادرة
department: قسم أقسام إدارة دائرة
depend: اعتماد يعتمد
dependency: تبعية تبعيات اعتمادية
deploy: نشر ينشر
describe: وصف يصف شرح يشرح
description: وصف أوصاف
desktop: سطح مكتب
detail: تفصيل تفاصيل
detect: اكتشاف يكتشف رصد يرصد
develop: تطوير يطور
developer: مطور مطورون
development: تطوير تنمية
device: جهاز أجهزة
dialog: نافذة حوار
different: مختلف مختلفة آخر أخرى
digit: رقم أرقام خانة
direct: مباشر مباشرة
directory: دليل مجلد
disable: تعطيل يعطل معطل عطل إيقاف
discount: خصم خصومات تخفيض
display: عرض يعرض شاشة
doctor: طبيب أطباء
document: مستند مستندات وثيقة وثائق
documentation: توثيق وثائق
dog: كلب كلاب
done: تم انتهاء
door: باب أبواب
dose: جرعة جرعات
double: ضعف مضاعف
down: أسفل
download: تنزيل ينزل نزل تحميل يحمل حمل
draft: مسودة مسودات
drink: شرب مشروب
driver: سائق سائقون سائقين
during: خلال أثناء
earn: كسب يكسب
easy: سهل سهولة بسهولة
edge: حافة حواف
edit: تحرير يحرر تعديل يعدل
editor: محرر محررون
effect: تأثير أثر
elderly: مسن مسنون مسنين
electric: كهربائي كهرباء
electricity: كهرباء
elevator: مصعد مصاعد
email: بريد إيميل
emergency: طوارئ طارئ
employee: موظف موظفون موظفين
empty: فارغ خالي إفراغ يفرغ أفرغ تفريغ
enable: تفعيل يفعل مفعل فعل تمكين يتيح
encourage: تشجيع يشجع
encrypt: تشفير يشفر مشفر
end: نهاية انتهاء ينتهي إنهاء ينهي
endpoint: نقطة طرفية
energy: طاقة
engine: محرك محركات
ensure: ضمان يضمن تأكد يتأكد
enter: إدخال يدخل أدخل كتابة دخول
enterprise: مؤسسة مؤسسات
entry: إدخال إدخالات قيد
environment: بيئة بيئات
equipment: معدات تجهيزات
error: خطأ أخطاء
event: حدث أحداث فعالية
every: كل
exact: دقيق بالضبط
exam: امتحان اختبار
example: مثال أمثلة
exceed: تجاوز يتجاوز يزيد
exclude: استثناء يستثني مستثنى استبعاد يستبعد
exist: موجود يوجد وجود
exit: خروج مخرج يخرج
expand: توسيع يوسع
expect: توقع يتوقع متوقع
expense: مصروف مصروفات نفقات
experience: تجربة خبرة
expire: انتهاء ينتهي صلاحية
explain: شرح يشرح توضيح يوضح
export: تصدير يصدر صدر صادرات
extend: تمديد يمدد توسيع
extension: إضافة إضافات ملحق امتداد
external: خارجي
extra: إضافي
factor: عامل عوامل
fail: فشل يفشل إخفاق يخفق تعذر
false: خطأ خاطئ
family: عائلة أسرة
fast: سريع
favorite: مفضل مفضلة
feature: ميزة ميزات مزايا خاصية
fee: رسوم رسم أجرة
feedback: ملاحظات تعليقات رأي
ferry: عبارة عبارات
field: حقل حقول
file: ملف ملفات
fill: ملء يملأ تعبئة
filter: تصفية يصفي مرشح
find: عثور يعثر إيجاد يجد يوجد بحث
fine: غرامة غرامات
finish: انتهاء ينتهي إنهاء ينهي اكتمال يكتمل إكمال يكمل إتمام
fire: حريق نار حرائق
first: أول أولى الأولى
fish: سمك أسماك
fix: إصلاح يصلح حل
flight: رحلة رحلات
floor: طابق أرضية طوابق
focus: تركيز يركز
folder: مجلد مجلدات
follow: متابعة يتابع اتباع يتبع
follower: تالي تالية
following: تالي تالية
font: خط خطوط
food: طعام غذاء أطعمة
force: فرض يفرض إجبار
forget: نسيان ينسى
form: نموذج نماذج استمارة
format: صيغة صيغ تنسيق تنسيقات
free: مجاني مجانا خالي حر
frequent: متكرر
friday: جمعة
friend: صديق أصدقاء
full: كامل ممتلئ
function: وظيفة وظائف دالة
garden: حديقة حدائق
gas: غاز
gate: بوابة بوابات
general: عام
get: حصول يحصل
gift: هدية هدايا
give: إعطاء يعطي منح يمنح
glass: زجاج
global: عالمي
glove: قفاز قفازات
go: انتقال ينتقل ذهاب يذهب
goal: هدف أهداف غاية
government: حكومة حكومي
grade: درجة درجات
grant: منح يمنح
green: أخضر خضراء
group: مجموعة مجموعات
guarantee: ضمان يضمن
guard: حارس حراس
guest: ضيف ضيوف زائر زوار
guide: دليل أدلة إرشادات
half: نصف
hall: قاعة قاعات
hand: يد أيدي
happen: حدوث يحدث
harbour: ميناء موانئ
harmful: ضار ضارة
header: ترويسة ترويسات رأس عنوان
health: صحة صحي
hear: سمع يسمع
heat: حرارة تسخين
height: ارتفاع
helmet: خوذة خوذ
help: مساعدة يساعد تعليمات
hidden: مخفي خفي
hide: إخفاء يخفي
high: عالي مرتفع
history: سجل تاريخ
hold: إمساك يمسك احتفاظ
holiday: عطلة عطلات إجازة عطل
home: منزل رئيسية بيت
homework: واجب
hospital: مستشفى مستشفيات
hotel: فندق
hour: ساعة ساعات ساعتين
human: بشري إنسان
icon: أيقونة أيقونات رمز
idea: فكرة أفكار
identify: تحديد يحدد تعرف
identity: هوية
ignore: تجاهل يتجاهل
image: صورة صور
immediate: فوري فورا
immediately: فورا فوري حالا
import: استيراد يستورد
important: مهم هام
improve: تحسين يحسن
include: يشمل يتضمن يحتوي تضمين يضم
increase: زيادة يزيد رفع يرفع ارتفاع
individual: فردي فرد
inform: إبلاغ يبلغ إعلام إخطار يخبر يعلم
information: معلومات معلومة بيانات
injury: إصابة إصابات
input: إدخال مدخل مدخلات
insert: إدراج يدرج
inside: داخل
inspect: تفتيش فحص يفحص
install: تثبيت يثبت ثبت تنصيب
installer: تثبيت مثبت
instant: فوري
instruction: تعليمات إرشادات
insurance: تأمين
interest: فائدة
internal: داخلي
internet: إنترنت
invalid: غير
invitation: دعوة دعوات
invite: دعوة دعوات يدعو ادع
invoice: فاتورة فواتير
issue: إصدار يصدر مشكلة مشاكل مشكلات
item: عنصر عناصر سلعة سلع بند بنود
job: مهمة وظيفة
join: انضمام ينضم
journey: رحلة رحلات سفر
keep: حفظ يحفظ محفوظ احتفاظ يحتفظ احتفظ إبقاء يبقي يستبقي
key: مفتاح مفاتيح
kind: نوع
kitchen: مطبخ مطابخ
know: معرفة يعرف علم يعلم معروف
label: تسمية تسميات وسم عنوان ملصق ملصقات بطاقة
landlord: مؤجر
lane: مسار مسارات
language: لغة لغات
large: كبير أكبر ضخم
last: أخير آخر يستمر تستمر يدوم أحدث
later: لاحقا لاحق
law: قانون قوانين
lead: قائد قيادة يؤدي
leader: قائد قادة
learn: تعلم يتعلم معرفة
leave: مغادرة يغادر إجازة ترك يترك إجازات
left: يسار يسرى أيسر متبقي
legal: قانوني
length: طول
lesson: درس دروس
level: مستوى مستويات درجة
liability: مسؤولية
library: مكتبة مكتبات
license: ترخيص تراخيص رخصة
life: حياة
light: ضوء إضاءة فاتح خفيف أضواء مصباح مصابيح
limit: حد حدود يحد تقييد محدود قيد قيود سقف
line: سطر أسطر سطور خط
link: رابط روابط ارتباط ربط
list: قائمة قوائم سرد يسرد
listen: استماع يستمع
load: تحميل يحمل
loan: قرض قروض
local: محلي
location: موقع مواقع مكان
lock: قفل يقفل مقفل قفل إقفال
log: سجل سجلات تسجيل
login: دخول تسجيل ولوج
long: طويل
look: نظر ينظر بحث
lose: فقدان يفقد مفقود ضياع يضيع خسارة
low: منخفض
luggage: أمتعة حقائب
machine: آلة جهاز ماكينة
mail: بريد
main: رئيسي أساسي
maintain: صيانة
maintenance: صيانة
manage: إدارة يدير
manager: مدير مديرون مدراء
manual: يدوي يدويا دليل
mark: علامة علامات تحديد
market: سوق
match: تطابق يتطابق مطابقة مطابق
maximum: أقصى أقصاه أعلى
meal: وجبة وجبات
mean: يعني معنى
measure: قياس يقيس
mechanic: ميكانيكي ميكانيكيون ميكانيكيين
media: وسائط
medicine: دواء أدوية
meeting: اجتماع اجتماعات
member: عضو أعضاء
memory: ذاكرة
mention: ذكر يذكر
menu: قائمة قوائم
merge: دمج يدمج
message: رسالة رسائل
metal: معدن
method: طريقة طرق أسلوب وسيلة وسائل
metric: مقياس مقاييس
microphone: ميكروفون
midnight: منتصف
migrate: ترحيل يرحل نقل
minimum: أدنى أدناه أقل
minute: دقيقة دقائق دقيقتين
missing: ناقص مفقود ينقص غير
mobile: جوال محمول هاتف متنقل
mode: وضع أوضاع
model: نموذج نماذج طراز
money: مال أموال نقود
monitor: مراقبة يراقب شاشة
month: شهر أشهر شهور شهرا شهرين
monthly: شهري شهريا
more: مزيد أكثر
morning: صباح
mouse: ماوس فأرة
move: نقل ينقل انتقال ينتقل تحريك يحرك
museum: متحف متاحف
name: اسم أسماء تسمية
navigate: انتقال ينتقل تنقل يتنقل
necessary: ضروري لازم
need: حاجة يحتاج احتياج يلزم
network: شبكة شبكات
new: جديد جديدة
news: أخبار خبر
next: تالي تالية قادم التالي
night: ليل ليلة ليلا ليالي
node: عقدة عقد
noise: ضوضاء
normal: عادي طبيعي
note: ملاحظة ملاحظات
notice: إشعار تنبيه
notification: إشعار إشعارات تنبيه تنبيهات
notify: إشعار إخطار يخطر تنبيه ينبه يبلغ يعلم
now: الآن حاليا
number: رقم أرقام عدد أعداد
nurse: ممرض ممرضة ممرضات ممرضون ممرضين
object: كائن كائنات اعتراض
obtain: حصول يحصل
offer: عرض عروض يقدم
office: مكتب مكاتب
official: رسمي
oil: زيت
old: قديم أقدم
online: متصل إنترنت
open: فتح يفتح مفتوح افتح
operation: عملية عمليات
opportunity: فرصة
option: خيار خيارات
optional: اختياري
order: طلب طلبات طلبية ترتيب أمر طلبيات
organization: مؤسسة مؤسسات منظمة منظمات تنظيم
original: أصلي أصل
other: آخر أخرى غير
output: إخراج مخرجات ناتج
outside: خارج
overtime: إضافي
own: خاص يملك
owner: مالك مالكون ملاك صاحب
package: حزمة حزم باقة
page: صفحة صفحات
panel: لوحة لوحات
paper: ورق ورقة
paragraph: فقرة فقرات
parameter: معامل معاملات معلمة معلمات
parcel: طرد طرود
parent: والد والدين أب
parking: موقف مواقف
part: جزء أجزاء قسم جزئي قطعة قطع
partner: شريك شركاء
party: جهة جهات طرف أطراف
passenger: راكب ركاب مسافر مسافرون مسافرين
passport: جواز
password: مرور
paste: لصق يلصق
path: مسار مسارات
patient: مريض مرضى
pause: إيقاف توقف يوقف
pay: دفع يدفع سداد يسدد مدفوع
payment: دفع سداد دفعة مدفوعات
penalty: غرامة عقوبة
people: أشخاص شخص أفراد ناس
percent: نسبة مئة بالمئة
performance: أداء
period: مدة فترة مهلة
permanent: دائم نهائي نهائيا
permission: صلاحية صلاحيات إذن أذونات تصريح
person: شخص أشخاص فرد
personal: شخصي شخصية
personalize: تخصيص يخصص
phone: هاتف هاتفي جوال
photo: صورة صور تصوير يصور
picture: صورة صور
piece: قطعة قطع
pin: تثبيت يثبت مثبت
place: مكان أماكن موضع يضع محل
plan: خطة خطط باقة باقات يخطط تخطيط
plastic: بلاستيك
platform: منصة منصات
play: تشغيل يشغل لعب
point: نقطة نقاط
policy: سياسة سياسات
pool: مسبح مسابح
popular: شائع
position: موضع منصب
possible: ممكن إمكانية
post: منشور منشورات نشر
power: طاقة قوة
precise: دقيق
present: تقديم حاضر
press: ضغط يضغط اضغط
pressure: ضغط
prevent: منع يمنع
preview: معاينة
previous: سابق سابقة
price: سعر أسعار ثمن تكلفة يكلف
primary: أساسي رئيسي
print: طباعة يطبع اطبع مطبوع
printer: طابعة طابعات
privacy: خصوصية
private: خاص خصوصي
problem: مشكلة مشاكل مشكلات خلل
proceed: متابعة يتابع استمرار يستمر
process: عملية معالجة يعالج إجراء
product: منتج منتجات منتوج
production: إنتاج إنتاجي
professional: مهني احترافي
profile: ملف شخصي
program: برنامج برامج
progress: تقدم
project: مشروع مشاريع
promise: وعد يعد
protect: حماية يحمي محمي
prove: إثبات يثبت
provide: توفير يوفر تقديم يقدم
provider: مزود مقدم موفر
proxy: وكيل
public: عام عامة عمومي
publish: نشر ينشر
purchase: شراء مشتريات شراء
quality: جودة
quantity: كمية كميات
question: سؤال أسئلة
queue: طابور انتظار
quick: سريع سرعة بسرعة
quota: حصة حصص
raise: رفع يرفع
rare: نادر
rate: معدل
reach: بلوغ يبلغ وصول يصل
read: قراءة يقرأ اقرأ
reader: قارئ قراء
ready: جاهز استعداد مستعد
reason: سبب أسباب
receive: استلام يستلم تلقي يتلقى حصول يحصل يستقبل استقبال
recent: حديث أخير مؤخرا حديثا
recognize: تعرف يتعرف
recommend: توصية يوصي نصح
record: سجل سجلات تسجيل يسجل
red: أحمر حمراء
reduce: تقليل يقلل خفض يخفض
refund: استرداد يسترد استرجاع يسترجع مسترد
region: منطقة مناطق إقليم
register: تسجيل يسجل
registration: تسجيل
regular: منتظم عادي دوري
reimburse: تعويض يعوض سداد
reject: رفض يرفض مرفوض
related: صلة مرتبط متعلق
release: إصدار إصدارات يصدر صدر
relevant: صلة ملائم
remain: بقاء يبقى يتبقى متبقي متبقية
remember: تذكر يتذكر
remote: بعيد بعد
remove: إزالة يزيل حذف يحذف
rename: تسمية
renew: تجديد يجدد يتجدد
rent: إيجار يستأجر يؤجر
rental: إيجار تأجير استئجار
reopen: فتح
repair: إصلاح يصلح
replace: استبدال يستبدل
replacement: استبدال بديل
reply: رد يرد ردود
report: تقرير تقارير بلاغ إبلاغ
repository: مستودع مستودعات
represent: تمثيل يمثل
request: طلب طلبات يطلب
require: يتطلب مطلوب يلزم إلزامي يحتاج يشترط
reservation: حجز حجوزات
reset: ضبط تعيين يعيد
resource: مورد موارد
respond: رد يرد استجابة يستجيب إجابة يجيب
response: استجابة استجابات رد إجابة
responsible: مسؤول مسؤولية
restart: تشغيل بدء
restore: استعادة يستعيد استرجاع يسترجع
restrict: تقييد يقيد مقيد
result: نتيجة نتائج يؤدي
retention: احتفاظ حفظ
retry: محاولة
return: إرجاع يرجع إعادة يعيد عودة يعود رجوع مرتجع
review: مراجعة يراجع
right: حق حقوق صحيح يمين يمنى أيمن
risk: خطر مخاطر
road: طريق طرق
role: دور أدوار
roof: سطح أسطح
room: غرفة غرف
rotate: تدوير يدور
row: صف صفوف
rule: قاعدة قواعد
run: تشغيل يشغل يعمل شغل تنفيذ ينفذ نفذ
safe: آمن آمنة
safety: سلامة أمان
salary: راتب رواتب أجر
sale: بيع مبيعات
same: نفس ذات
save: حفظ يحفظ احفظ محفوظ توفير وفر
say: يقول قول
scan: مسح فحص
schedule: جدول جدولة يجدول جداول
school: مدرسة مدارس
screen: شاشة شاشات
screw: برغي براغي مسمار
script: نص سكربت برنامج
scroll: تمرير يمرر
search: بحث يبحث ابحث
seat: مقعد مقاعد
second: ثانية ثوان ثواني ثان الثاني
secret: سر أسرار سري
section: قسم أقسام
secure: آمن مؤمن
security: أمان أمن حماية
see: رؤية يرى انظر عرض اطلاع يطلع
seem: يبدو
select: اختيار يختار اختر تحديد يحدد حدد
sell: بيع يبيع
send: إرسال يرسل أرسل
sender: مرسل
sensitive: حساس حساسة
sentence: جملة جمل
separate: منفصل فصل يفصل
serve: خدمة يخدم يقدم
server: خادم خوادم
service: خدمة خدمات
session: جلسة جلسات
set: ضبط يضبط اضبط تعيين يعين تحديد
setting: إعداد إعدادات خيار خيارات ضبط
setup: إعداد تهيئة
share: مشاركة يشارك شارك مشترك حصة
shelf: رف رفوف
shift: نوبة وردية
ship: شحن يشحن توصيل سفينة سفن
shipment: شحنة شحنات
shop: متجر متاجر
short: قصير
shortcut: اختصار اختصارات
show: عرض يعرض إظهار يظهر يبين
sick: مرضي مرض
side: جانب جانبي
sign: توقيع يوقع تسجيل علامة
signature: توقيع
simple: بسيط سهل يسير
single: واحد مفرد فردي
sit: يجلس
site: موقع مواقع
size: حجم أحجام مقاس
skill: مهارة مهارات
skip: تخطي يتخطى تجاوز
small: صغير أصغر
smoke: تدخين دخان يدخن
software: برنامج برمجيات برامج
solution: حل حلول
solve: حل يحل
somebody: شخص أحدهم
someone: شخص أحدهم
soon: قريبا
sort: فرز يفرز ترتيب
sound: صوت أصوات
source: مصدر مصادر
space: مساحة مسافة فراغ
spare: غيار احتياطي
speak: تحدث يتحدث
special: خاص
specific: معين محدد
speed: سرعة
spend: إنفاق ينفق
split: تقسيم يقسم
sport: رياضة
square: ساحة ساحات مربع
staff: موظف موظفون طاقم
stage: مرحلة مراحل خطوة
stairs: درج سلالم
stand: يقف
standard: معيار معايير قياسي
start: بدء يبدأ ابدأ تشغيل يشغل شغل بداية انطلاق
state: حالة ذكر يذكر ولاية
station: محطة محطات
status: حالة
stay: بقاء يبقى يظل
step: خطوة خطوات
stock: مخزون
stop: إيقاف يوقف توقف يتوقف أوقف
storage: تخزين مخزن
store: تخزين يخزن مخزن متجر حفظ يحفظ
story: قصة
street: شارع شوارع
strength: قوة
string: سلسلة سلاسل
strong: قوي قوية
student: طالب طلاب طلبة
submit: إرسال يرسل تقديم يقدم
subscribe: اشتراك يشترك
subscription: اشتراك اشتراكات
succeed: نجاح ينجح
suggest: اقتراح يقترح مقترح
suggestion: اقتراح اقتراحات مقترحات
suitcase: حقيبة حقائب
sum: مجموع
summary: ملخص خلاصة
supervisor: مشرف
supplier: مورد موردون
support: دعم يدعم مدعوم متوافق
swim: يسبح سباحة
switch: تبديل يبدل مفتاح
sync: مزامنة يزامن
system: نظام أنظمة منظومة
tab: تبويب تبويبات
table: جدول جداول
tag: وسم وسوم علامة
take: أخذ يأخذ يستغرق
talk: تحدث حديث
task: مهمة مهام
tax: ضريبة ضرائب ضريبي
taxi: أجرة
teacher: معلم معلمون مدرس معلمة
team: فريق فرق
technical: تقني فني
tell: إخبار يخبر
temperature: حرارة
template: قالب قوالب نموذج
temporary: مؤقت مؤقتا
tenant: مستأجر
term: شرط شروط مصطلح
terminal: طرفية
terminate: إنهاء ينهي فسخ
terrace: شرفة شرفات
test: اختبار يختبر اختبارات تجربة
text: نص نصوص نصي
theme: سمة سمات مظهر
thing: شيء أشياء
think: تفكير يفكر يظن
third: ثالث ثالثة
threshold: عتبة حد
ticket: تذكرة تذاكر
time: وقت أوقات مرة مرات زمن توقيت
timeout: مهلة
title: عنوان عناوين
together: معا سويا
token: رمز رموز
tool: أداة أدوات
toolbar: أدوات
top: أعلى علوي
topic: موضوع مواضيع
total: إجمالي مجموع
touch: لمس يلمس
track: تتبع يتتبع
train: تدريب يدرب قطار قطارات
trainee: متدرب متدربون متدربين
trainer: مدرب مدربون مدربين
training: تدريب
transfer: نقل ينقل تحويل يحول تحويلات
translate: ترجمة يترجم
translation: ترجمة ترجمات
travel: سفر يسافر
tree: شجرة أشجار
trial: تجربة تجريبي تجريبية
trigger: مشغل يشغل تشغيل إطلاق
trip: رحلة رحلات
true: صحيح
trust: ثقة موثوق يثق
try: محاولة يحاول تجربة يجرب جرب
turn: دور
turned: مفعل
type: نوع أنواع كتابة يكتب
understand: فهم يفهم
undo: تراجع
unique: فريد
unit: وحدة وحدات
unknown: مجهول
unlock: فتح إلغاء
up: أعلى
update: تحديث يحدث محدث تحديثات
upgrade: ترقية يرقي تحديث
upload: رفع يرفع ارفع تحميل
urgent: عاجل
use: استخدام يستخدم استخدم مستخدم استعمال يستعمل
useful: مفيد
user: مستخدم مستخدمون مستخدمين
vacation: إجازة إجازات
vaccine: لقاح لقاحات
valid: صالح صحيح ساري
value: قيمة قيم
variable: متغير متغيرات
vehicle: مركبة مركبات سيارة
verify: تحقق يتحقق توثيق
version: إصدار إصدارات نسخة
video: فيديو
view: عرض يعرض مشاهدة يشاهد
viewer: مشاهد قارئ
virtual: افتراضي
visa: تأشيرة
visible: مرئي ظاهر
visit: زيارة يزور
visitor: زائر زوار
voice: صوت أصوات
wait: انتظار ينتظر انتظر
want: يريد يرغب رغبة
warehouse: مستودع مخزن مستودعات مخازن
warn: تحذير يحذر
warning: تحذير تحذيرات
warranty: ضمان كفالة
wash: غسل يغسل
waste: نفايات
watch: مشاهدة يشاهد
water: ماء مياه
way: طريقة طرق
wear: ارتداء يرتدي لبس
web: ويب
website: موقع مواقع
week: أسبوع أسابيع أسبوعين
weekday: أيام
weekend: نهاية عطلة
weekly: أسبوعي أسبوعيا
weight: وزن أوزان
wheel: عجلة عجلات
white: أبيض بيضاء
whole: كامل كله
wide: عريض واسع
width: عرض
win: فوز يفوز
window: نافذة نوافذ
withdraw: سحب يسحب
witness: شاهد
word: كلمة كلمات
work: عمل يعمل أعمال
worker: عامل عمال
workspace: مساحة مساحات بيئة
world: عالم
write: كتابة يكتب اكتب
wrong: خاطئ خطأ
year: سنة سنوات عام أعوام عامين سنتين
yearly: سنوي سنويا
yellow: أصفر صفراء
"""


_OTHERS = frozenset("قبل بعد كون اكون عند عبر علي".split())  # look like a form of a verb and mean something else


def table(key: Callable[[str], str]) -> dict[str, tuple[str, ...]]:
    """English words by folded Arabic word, in the order of the list."""
    found: dict[str, list[str]] = {}
    for line in _WORDS.strip().splitlines():
        name, _, words = line.partition(": ")
        for word in words.split():
            meanings = found.setdefault(key(word), [])
            if name not in meanings:
                meanings.append(name)
    for word in [w for w in found if w.startswith("ي") and len(w) >= 4]:  # `يراجع` also gives `راجع`, `يطلب` gives `اطلب` and `يعيد` gives `اعد`.
        short = word[2] == "ي" and len(word) == 4
        for form in ("ا" + word[1] + word[3] if short else "ا" + word[1:], *([word[1:]] if not short and not word.startswith("يست") else [])):
            if form not in _OTHERS:
                found.setdefault(form, found[word])
    return {k: tuple(v) for k, v in found.items()}



# Plurals by their form, folded: `أشخاص`, `أجهزة`, `مفاتيح`, `رسائل`, `صفحات`. No word that describes one thing looks like them.
_SURE = r"ا\w\wا\w|ا\w{3}ة|\w\wا\w[يو]\w|[^م\W]\wاي\w|\w{3,}ات"


def _roots(word: str) -> str:
    """The letters that a word and its plural have in common, as in `شخص` and `أشخاص`."""
    return re.sub(r"(?<=\w{3})(?:ات|ون|ين)$|[اويةء]", "", word)


def nouns(key: Callable[[str], str]) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Things that can be counted, as the list has them: one of them, several of them, and one of those whose plural does not end like two of them."""
    one, many, plain = set(), set(), set()
    for line in _WORDS.strip().splitlines():
        words = [w for x in line.partition(": ")[2].split() if not (w := key(x)).startswith("ي") or w.startswith("يوم")]
        for number, word in enumerate(words):
            single = next((w for w in words[:number] if _roots(w) == _roots(word) and not re.fullmatch(_SURE, w) and w not in (word + "ة", word + "ي")), None)
            if single is None and len(word) == 3:  # `غرفة` and `غرف`
                single = next((w for w in words[:number] if w == word + "ة"), None)
            if single and (re.fullmatch(_SURE, word) or word != single and not re.fullmatch(r"\w+[ةا]|ا\w{3}|(?!\w\wا)\w+ي|م\w\wو\w|بعد", word)):
                one.add(single)
                many.add(word)
                if not word.endswith(("ون", "ين")):
                    plain.add(single)
    return frozenset(one - many), frozenset(many), frozenset(plain - {w for w in plain if w + "ين" in many or w + "ون" in many})


def several(word: str) -> bool:
    """Whether the form alone says that a folded word means more than one thing."""
    return re.fullmatch(_SURE, word) is not None
