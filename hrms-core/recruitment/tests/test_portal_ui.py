from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TestCase

STATIC = Path(__file__).parent.parent / "static" / "recruitment"


class CareersPage(TestCase):
    def test_page_is_public_rtl_persian_with_strict_csp(self):
        r = self.client.get("/careers/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('lang="fa" dir="rtl"', html)
        self.assertIn("فرصت‌های شغلی", html)
        csp = r["Content-Security-Policy"]
        for part in ("script-src 'self'", "style-src 'self'", "frame-ancestors 'none'", "object-src 'none'"):
            self.assertIn(part, csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["Referrer-Policy"], "same-origin")

    def test_only_get_allowed(self):
        self.assertEqual(self.client.post("/careers/").status_code, 405)

    def test_template_has_no_inline_script_or_style(self):
        html = self.client.get("/careers/").content.decode().lower()
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script"), 1)  # only the external careers.js
        self.assertIn("careers.js", html.split("<script")[1].split(">")[0])
        self.assertIn("careers.css", html)  # portal styles load on top of app.css

    def test_static_assets_resolve(self):
        for f in ("recruitment/careers.js", "recruitment/careers.css", "recruitment/app.css"):
            self.assertIsNotNone(finders.find(f), f)

    def test_portal_js_never_uses_dangerous_sinks(self):
        js = (STATIC / "careers.js").read_text()
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(sink, js, sink)

    def test_portal_js_speaks_the_api_contract(self):
        js = (STATIC / "careers.js").read_text()
        for fragment in ("/portal/jobs/", "/apply/", "case_number", "website"):  # jobs, apply, tracking code, honeypot
            self.assertIn(fragment, js)

    def test_aviation_glass_identity_matches_docs07(self):
        css = (STATIC / "careers.css").read_text()
        self.assertIn("--aviation-glass-alpha: .91", css)   # 91% opacity
        self.assertIn("--aviation-glass-blur: 12px", css)   # 12px blur
        self.assertIn("backdrop-filter", css)
        self.assertIn("var(--primary)", css)  # reuses the shared design tokens
