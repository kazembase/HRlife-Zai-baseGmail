# ۱۰. اسکیمای داده (پیاده‌سازی‌شده در `hrms-core/recruitment/models.py`)

این سند از روی `docs/03` و `docs/04` نوشته و سپس **پیاده‌سازی و تست شده** است؛ هر جا با سامانهٔ اصلی فرق دارد، «انحراف» ذکر شده است.

| جدول | فیلدهای کلیدی | قیدها و نکات |
|---|---|---|
| `Job` | id (UUID)، title، description، status (active/draft/closed) | شناسهٔ UUID برای جلوگیری از حدس آدرس |
| `WorkflowVersion` | job، version، definition (JSON)، is_active، created_by | یکتا (job, version)؛ **حداکثر یک نسخهٔ فعال برای هر شغل** (قید جزئی)؛ تعریف قبل از ذخیره اعتبارسنجی می‌شود؛ **تغییرناپذیر** |
| `Application` | id (UUID)، case_number (`CAR-YYYYMMDD-XXXXXX`)، job، workflow_version، applicant_name، phone، email، source، resume (PDF)، portfolio_url، linkedin_url، motivation، current_step، status، closed_at | پرونده به همان نسخهٔ گردش‌کاری که با آن شروع شده پین است؛ شاخص روی (job, current_step) و status |
| `AuditEvent` | application، from_step، to_step، branch_label، actor، reason، created_at | **فقط‌افزودنی** (ویرایش/حذف خطا می‌دهد) |
| `UserRole` | user، role | نقش‌ها: job_owner، recruiter، recruitment_manager، hr_deputy، board_chair، administration، it_admin |

## انحراف‌ها نسبت به سامانهٔ اصلی (تصمیم آگاهانه)
- گردش‌کار به‌صورت **JSON نسخه‌دار** ذخیره می‌شود (نه جدول‌های Step/Branch جدا)، چون تعریف اصلی هم JSON جاسازی‌شده بود و نسخه‌بندی/عکس‌لحظه‌ای را ساده می‌کند. اعتبار ساختاری را `engine.load` تضمین می‌کند.
- جدول‌های `Criterion`، `Evidence`، `InterviewEvent`، `Notification`، `Task` **هنوز پیاده نشده‌اند** (کارتابل فعلاً مشتق از وضعیت پرونده‌هاست).
- قاعده‌های ۲۷گانهٔ regex مسیر→ویژگی هنوز نیست؛ دسترسی فعلاً بر پایهٔ نقش مسئول هر گام و داشتن حداقل یک نقش است.
