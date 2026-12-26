# hrms-core — هسته بک‌اند سامانه جذب

اجرا: `pip install -r requirements.txt && python manage.py migrate && python manage.py test`

- `recruitment/engine.py` — موتور ماشین حالت، مستقل از Django: اعتبارسنجی گراف (کلید تکراری، مقصد ناموجود، گام غیرقابل‌دسترس، چرخه بدون خروج، نقش/خروجی پایانی) و محاسبه گذار (نقش، دلیل اجباری).
- `recruitment/models.py` — Job، WorkflowVersion (نسخه‌بندی و تغییرناپذیر)، Application (پین‌شده به نسخه)، AuditEvent (فقط‌افزودنی)، UserRole، JobAssignment (دسترسی بر پایهٔ شغل؛ نقش‌های سراسری سازمانی معاف‌اند).
- `recruitment/services.py` — publish_workflow، create_application، advance (قفل ردیف + expected_step علیه کلیک کهنه + ثبت ممیزی در همان تراکنش)، available_actions، visible_applications/visible_jobs (محدودهٔ دسترسی بر پایهٔ شغل)، funnel_for_user (دادهٔ داشبورد قیف).
- `recruitment/fixtures/workflow.recruitment.json` — گردش‌کار مرجع ۱۲ گامی.

محدودیت‌ها: ارجاع به کاربر مشخص، گام خودکار، و توقف/مختومه‌سازی پرونده هنوز پیاده نشده‌اند. SQLite برای توسعه؛ برای تولید PostgreSQL (قفل select_for_update فقط آنجا واقعی است).

## API (`/api/v1/`)
| مسیر | دسترسی | کارکرد |
|---|---|---|
| `GET portal/jobs/` | عمومی | فرصت‌های فعال |
| `POST portal/jobs/{id}/apply/` | عمومی، ۱۰ درخواست/ساعت | فرم همکاری (multipart): رزومه PDF با بررسی امضای `%PDF-`، حداکثر ۵MB، فیلد مخفی `website` ضداسپم |
| `GET auth/me/` · `POST auth/login/` · `POST auth/logout/` | نشست + CSRF | ورود (۱۰ تلاش/دقیقه) |
| `GET jobs/` | نقش‌دار | شغل‌های در محدودهٔ دسترسی کاربر (پایهٔ فیلتر «موقعیت شغلی») |
| `GET funnel/` | نقش‌دار | داشبورد قیف: گام‌های مرتب نسخهٔ فعال هر شغل در محدوده، شمارندهٔ باز هر گام، نشان «mine» بر پایهٔ نقش گام، جمع وضعیت‌ها |
| `GET applications/` | نقش‌دار | فقط پرونده‌های در محدودهٔ دسترسی؛ فیلتر: `job`, `step`, `status`, `source`, `q` |
| `GET applications/{id}/` | نقش‌دار | جزئیات + تاریخچه + `available_actions` + مسیر گردش‌کار (`workflow`) |
| `GET applications/{id}/resume/` | نقش‌دار | دانلود رزومه (attachment) |
| `POST applications/{id}/advance/` | نقش مسئول گام | `{branch_label, expected_step, reason}` → 403 نقش، 400 دلیل/شاخه، 409 کهنه/پایانی |
| `GET tasks/` | نقش‌دار | تصمیم‌های در انتظار من |

نکات استقرار: کش throttle باید مشترک باشد (Redis) و پشت nginx تنظیم `NUM_PROXIES` لازم است؛ `private_media/` هرگز نباید مستقیم سرو شود؛ هنوز اسکن ویروس رزومه ندارد.

## رابط کاربری (RTL فارسی)
- باز کردن: `python manage.py migrate && python manage.py runserver` سپس `/` (SPA بدون build، همان‌مبدأ با API تا نشست و CSRF کار کند).
- صفحات همکاران: ورود، میز کار (شمارنده‌ها + نیازمند اقدام)، فهرست پرونده‌ها (فیلتر موقعیت شغلی/وضعیت/منبع + جست‌وجو، صفحه‌بندی)، جزئیات پرونده (مشخصات، اقدام با دیالوگ تأیید و دلیل، تاریخچه، دانلود رزومه).
- داشبورد قیف (`#/funnel`) و ریل گردش‌کار در صفحهٔ پرونده (گام ۳ §۱۱.۶): نوار شمارندهٔ باز هر گام با نشان «نیازمند اقدام شما»، لینک عمیق هر گام به فهرست فیلترشده (چیپ مرحله با دکمهٔ حذف)؛ ریل گام‌ها با وضعیت طی‌شده/جاری/پایان (موفق/رد) از نسخهٔ پین‌شدهٔ پرونده.
- درگاه عمومی `/careers/`: فهرست فرصت‌های فعال + فرم همکاری (رزومهٔ PDF تا ۵MB، کد پیگیری `CAR-…`، فیلد مخفی ضداسپم)؛ لینک عمیق `?job={id}` فرم همان شغل را باز می‌کند؛ هویت aviation (سطح شیشه‌ای ۹۱٪ / محوشدگی ۱۲px از `docs/07`)؛ اعتبارسنجی سمت کاربر با همان قواعد API (فرمت شماره، امضای `%PDF-`، سقف حجم).
- امنیت: CSP سخت‌گیر بدون inline، DOM فقط با `textContent` (هیچ `innerHTML`‌ای نیست؛ تست دارد)، فونت Vazirmatn خودمیزبان (مجوز OFL)، تاریخ جلالی با `Intl`.
- دسترس‌پذیری: skip-link، فوکوس مرئی، برچسب فارسی، وضعیت‌ها با متن (نه فقط رنگ)، `prefers-reduced-motion`.
- استقرار: در تولید `collectstatic` و سرو استاتیک با nginx/whitenoise؛ `DJANGO_DEBUG=0` و `DJANGO_SECRET_KEY` واقعی.
