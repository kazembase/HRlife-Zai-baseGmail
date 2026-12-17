# مشخصات بازسازی سامانه جذب HRLifeIran

> منبع: مستندات مخزن kazembase/HRlife-Zai-baseGmail (تحلیل ۱۰۹ اسکرین‌شات + بررسی سامانه زنده توسط مالک). خود سایت از این محیط قابل دسترسی نبود؛ صحت داده‌ها بر عهده مستندات است. اسکیمای دیتابیس، الگوریتم تحلیل شواهد و قرارداد کامل API در مستندات موجود نیست.

## ۱. پشته مشاهده‌شده
Django + نشست کوکی + CSRF، nginx، فونت Vazirmatn، JS سفارشی (careers.js و ...)، UI فارسی RTL، تقویم جلالی. پیشنهاد: Django یا هر پشته دلخواه با همین معماری.

## ۲. موتور گردش‌کار (ماشین حالت)
- فایل `workflow.recruitment.json` همین بسته. هر شغل گردش‌کار مستقل دارد (موجودیت Workflow متصل به Job).
- هر گام: key، نام، نوع (intake/review/assessment/approval/handover/terminal)، نقش مسئول یا کاربر مشخص، نوع تصمیم، شاخه‌های خروجی (برچسب، شرط، مقصد، الزام دلیل).
- سه محور پنهان که باید در مدل باشند: نوع اجرا (انسان/خودکار)، عملیات خودکار (none پیش‌فرض)، مدل تحلیل.
- قواعد: رد و تأیید منابع انسانی دلیل می‌خواهد؛ گذار خودبه‌خود (self-loop) برای بازبینی مجاز است؛ دو گام پایانی completed و rejected.
- وضعیت پرونده دو لایه: مرحله جاری (۱۰ مرحله) + وضعیت جمعی (باز، متوقف برای بررسی، مختومه، تکمیل‌شده، ردشده).
- اجراکننده: تابع `transition(application, branch, actor, reason)` که نقش بازیگر را با مسئول گام می‌سنجد، رویداد AuditLog می‌نویسد و مرحله را عوض می‌کند.

## ۳. نقش‌ها و دسترسی
نقش‌ها: job_owner، recruiter، recruitment_manager، hr_deputy، board_chair، administration، + مدیر فنی/اتصال‌ها.
دسترسی: جدول «قاعده regex مسیر ← ویژگی مجاز» (۲۷ قاعده) و ۱۴ ویژگی برای کارشناس جذب. مسیرهای workflow/، settings/*، audit/، platform/، admin/ برای کارشناس ۴۰۳ است؛ طراح گردش‌کار باز است.

## ۴. مدل داده پیشنهادی
Job (فعال/پیش‌نویس/بسته، فرم‌ساز فیلدها، معیارها + criteria_confirmed)، Workflow، WorkflowStep، Transition، Application (شناسه CAR-YYYYMMDD-XXXXXX، UUID، منبع: دستی/جاب‌ویژن/جابینجا/درگاه)، Criterion، Evidence، InterviewEvent، User/Role، Notification، Task، AuditLog.
فرم درخواست عمومی: نام، تلفن (الزامی)، ایمیل، رزومه PDF (الزامی)، نمونه‌کار، لینکدین، انگیزه، فیلد مخفی ضداسپم.

## ۵. صفحات (مسیرها)
/login، /careers/ و /careers/{id}/، / (میز کار)، /tasks/، /notifications/، /approvals/، /assistant/، /jobs/ و /jobs/{id}/، /jobs/topics/، /journey/?job=، /applications/ و {id}، /workflow/designer/?job=، /control-tower/ (قیف + CSV)، /reports/screening/، /reports/highlight/، /demo/jobs/، /search/، /guide/، /design-system/، API: /api/v1/tour/state، /api/v1/browser-imports.

## ۶. دستیار هوشمند
سه دامنه (پرونده، شغل، عمومی)؛ زمینه شغل → بسته CAG (انقضا ۱۲ ساعت) → بازیابی RAG → پاسخ مستند با جداسازی شواهد متقاضی از دانش شغل. مدل حق تصمیم استخدام ندارد.

## ۷. طراحی
primary #C91F3A، secondary #137C83، ink #142D43، success #18835D، warning #BD7B23، danger #B51F34، border #DBE4EC، muted #EDF2F7؛ فاصله ۴/۸/۱۲/۱۶/۲۴/۳۲؛ گردی کارت ۱۶–۱۸، کنترل ۹–۱۱؛ حرکت ۱۴۰/۲۴۰/۹۰۰ms.

## ۸. شکاف‌ها (در مستندات نیست)
اسکیمای واقعی DB، الگوریتم شواهد رزومه، قرارداد کامل API، صفحات settings/audit/platform، جزئیات اتصال‌ها (جاب‌ویژن/جابینجا).
