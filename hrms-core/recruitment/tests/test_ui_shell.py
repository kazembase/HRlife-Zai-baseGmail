from pathlib import Path

from django.test import TestCase
from django.contrib.staticfiles import finders

STATIC = Path(__file__).parent.parent / "static" / "recruitment"


class Shell(TestCase):
    def test_shell_is_rtl_persian_with_strict_csp(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('lang="fa" dir="rtl"', html)
        csp = r["Content-Security-Policy"]
        for part in ("script-src 'self'", "style-src 'self'", "frame-ancestors 'none'", "object-src 'none'"):
            self.assertIn(part, csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["Referrer-Policy"], "same-origin")
        self.assertIn("no-cache", r["Cache-Control"])

    def test_template_has_no_inline_script_or_style(self):
        html = self.client.get("/").content.decode().lower()
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script"), 1)  # only the external app.js
        self.assertIn("src=", html.split("<script")[1].split(">")[0])

    def test_static_assets_resolve(self):
        for f in ("recruitment/app.js", "recruitment/app.css", "recruitment/fonts/Vazirmatn-Variable.woff2"):
            self.assertIsNotNone(finders.find(f), f)

    def test_front_end_never_uses_dangerous_sinks(self):
        js = (STATIC / "app.js").read_text()
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(sink, js, sink)

    def test_design_tokens_match_spec(self):
        css = (STATIC / "app.css").read_text()
        for token in ("#C91F3A", "#137C83", "#142D43", "#18835D", "#BD7B23", "#B51F34", "#DBE4EC", "#EDF2F7"):
            self.assertIn(token, css)
