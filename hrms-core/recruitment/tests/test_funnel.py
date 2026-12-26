"""Roadmap §11.6 step 3 — funnel dashboard + workflow rail:
step-level counts respect job scoping; the case detail exposes the ordered workflow."""
import copy
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from recruitment import services
from recruitment.models import Job, JobAssignment, Role, UserRole

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())
User = get_user_model()
STATIC = Path(__file__).parent.parent / "static" / "recruitment"


def make_user(name, role):
    u = User.objects.create_user(username=name, password="pw-12345-x")
    UserRole.objects.create(user=u, role=role)
    return u


def client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


class FunnelApi(TestCase):
    def setUp(self):
        cache.clear()
        self.jobs = []
        for i in (1, 2):
            job = Job.objects.create(title=f"شغل {i}", status=Job.Status.ACTIVE)
            services.publish_workflow(job, copy.deepcopy(FIXTURE))
            self.jobs.append(job)
        self.scoped = make_user("scoped", Role.RECRUITER)
        JobAssignment.objects.create(job=self.jobs[0], user=self.scoped, role=Role.RECRUITER)
        self.free = make_user("free", Role.RECRUITER)            # same role, no assignment
        self.wide = make_user("wide", Role.RECRUITMENT_MANAGER)  # organization-wide role
        self.c, self.f, self.w = client(self.scoped), client(self.free), client(self.wide)
        self.anon = APIClient()

    def test_funnel_counts_mine_and_scope(self):
        services.create_application(job=self.jobs[0], applicant_name="الف", phone="09123456789", source="manual")
        app = services.create_application(job=self.jobs[0], applicant_name="ب", phone="09123456789", source="manual")
        services.create_application(job=self.jobs[1], applicant_name="ج", phone="09123456789", source="manual")
        services.advance(application_id=app.pk, branch_label="تکمیل و بازبینی مدارک",
                         actor=self.scoped, expected_step=app.current_step)
        data = {r["job"]["title"]: r for r in self.c.get("/api/v1/funnel/").json()}
        self.assertEqual(set(data), {"شغل 1"})  # scoped: only the assigned job
        f1 = data["شغل 1"]
        steps = {s["key"]: s for s in f1["steps"]}
        self.assertEqual([s["key"] for s in f1["steps"]][0], "identified")  # definition order preserved
        self.assertEqual(steps["identified"]["open"], 1)
        self.assertEqual(steps["identified"]["mine"], 1)      # recruiter owns this step and is assigned
        self.assertEqual(steps["document_ready"]["open"], 1)
        self.assertEqual(steps["document_ready"]["mine"], 1)
        self.assertEqual(f1["totals"]["open"], 2)
        terminals = {s["key"]: s for s in f1["steps"] if s["is_terminal"]}
        self.assertEqual(terminals["completed"]["outcome"], "accepted")
        self.assertEqual(terminals["rejected"]["outcome"], "rejected")
        self.assertEqual(terminals["completed"]["open"], 0)
        # org-wide role sees both jobs, but "mine" follows step roles, not visibility
        data_w = {r["job"]["title"]: r for r in self.w.get("/api/v1/funnel/").json()}
        self.assertEqual(set(data_w), {"شغل 1", "شغل 2"})
        self.assertEqual({s["key"]: s for s in data_w["شغل 1"]["steps"]}["identified"]["mine"], 0)
        # unassigned same-role user sees nothing; anonymous is rejected
        self.assertEqual(self.f.get("/api/v1/funnel/").json(), [])
        self.assertIn(self.anon.get("/api/v1/funnel/").status_code, (401, 403))

    def test_funnel_reflects_transitions_and_terminal_totals(self):
        app = services.create_application(job=self.jobs[0], applicant_name="الف", phone="09123456789", source="manual")
        for label in ("تکمیل و بازبینی مدارک", "ادامه", "ادامه", "نتیجه آماده", "ادامه", "ادامه"):
            app = services.advance(application_id=app.pk, branch_label=label,
                                   actor=self.scoped, expected_step=app.current_step)
        dep = make_user("dep", Role.HR_DEPUTY)
        services.advance(application_id=app.pk, branch_label="رد با دلیل",
                         actor=dep, expected_step="hr_pending", reason="عدم تطابق با معیارها")
        f1 = {r["job"]["title"]: r for r in self.c.get("/api/v1/funnel/").json()}["شغل 1"]
        steps = {s["key"]: s for s in f1["steps"]}
        self.assertEqual(steps["identified"]["open"], 0)
        self.assertEqual(f1["totals"]["open"], 0)
        self.assertEqual(f1["totals"]["rejected"], 1)
        self.assertEqual(f1["totals"]["completed"], 0)

    def test_detail_exposes_ordered_workflow_and_current_step(self):
        app = services.create_application(job=self.jobs[0], applicant_name="الف", phone="09123456789", source="manual")
        d = self.c.get(f"/api/v1/applications/{app.id}/").json()
        wf = d["workflow"]
        self.assertEqual(wf["initial"], "identified")
        keys = [s["key"] for s in wf["steps"]]
        self.assertEqual(keys[0], "identified")
        self.assertEqual(keys[-2:], ["completed", "rejected"])  # fixture keeps both terminals last, in this order
        self.assertTrue(all(s["is_terminal"] for s in wf["steps"] if s["key"] in ("completed", "rejected")))
        self.assertEqual(d["current_step"], "identified")


class FunnelUI(TestCase):
    def test_assets_and_js_contract(self):
        self.assertIsNotNone(finders.find("recruitment/funnel.css"))
        html = self.client.get("/").content.decode()
        self.assertIn("funnel.css", html)
        self.assertNotIn("style=", html.lower())
        js = (STATIC / "app.js").read_text()
        for fragment in ("/funnel/", "#/funnel", "داشبورد قیف", "workflow", "fbar-fill", "rail-chip"):
            self.assertIn(fragment, js)
        css = (STATIC / "funnel.css").read_text()
        for token in (".fbar", ".rail-chip", "var(--primary)"):
            self.assertIn(token, css)
