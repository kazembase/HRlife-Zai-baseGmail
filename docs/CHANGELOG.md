# CHANGELOG

## ۱۴۰۵/۱۰/۰۴ (۲۰۲۶-۱۲-۲۵)
- گزارش‌های رسمی: چهار فایل باینری در `reports/` آپلود شد و صحت محتوای هر چهار مورد با blob-SHA تأیید شد (`HRLIFEIRAN-live-system-review` و `presentation-slide-relations`، هر یک در قالب Word و PDF). فایل docx تحلیل اسلایدها با پسوند « (1)» رسیده است؛ پس از آپلود نسخهٔ با نام درست، نسخهٔ تکراری حذف و مدخل‌های `MANIFEST.md5` تکمیل می‌شود.
- **hrms-core — گام ۱ نقشهٔ راه (§۱۱.۶)**: درگاه عمومی `/careers/` — فهرست زندهٔ فرصت‌های فعال از API عمومی، فرم همکاری (رزومهٔ PDF با بررسی امضا و سقف ۵MB، فیلد مخفی ضداسپم)، نمایش کد پیگیری، لینک عمیق `?job={id}`، هویت aviation مطابق `docs/07`. هفت تست جدید در `recruitment/tests/test_portal_ui.py`؛ کل مجموعه ۵۴ تست روی کلون تمیز `main` همه سبز.

## ۱۴۰۵/۰۹/۲۶ (۲۰۲۶-۱۲-۱۷)
- مستندات: `docs/10-data-schema-proposal.md`، `docs/11-implementation-status.md`، `docs/12-rebuild-spec.md`.
- **hrms-core** (جدید): موتور گردش‌کار، مدل‌ها، سرویس‌ها، API، رابط RTL فارسی، `seed_demo`، `run.sh`/`run.bat`، تست‌ها (۴۷) و تست سرتاسری.
- رفع: ناهماهنگی کلید `label`/`label_fa`؛ رندر دوبارهٔ ورود؛ افزودن نام مراحل به رویدادها.
