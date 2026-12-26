"""Roadmap §11.6 step 4 — workflow designer: scoped read of the active definition,
versioned publish with full engine validation, job_owner overrides, and the SPA contract."""
import copy
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from recruitment import services
from recruitment.models import Application, Job, JobAssignment, Role, UserRole

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())
User = get_user_model()
STATIC = Path(__file__).parent.parent / "static" / "recruitment"


def make_user(name, *roles):
    u = User.objects.create_user(username=name, password="pw-12345-x")
    for r in roles:
        UserRole.objects.create(user=u, role=r)
    return u


def client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def modified(base=FIXTURE):
    """A small but valid change: rename the first step, add a bypass branch on the second."""
    d = copy.deepcopy(base)
    d["workflow"]["steps"][0]["name_fa"] = "دریافت رزومه (نسخهٔ ۲)"
    d["workflow"]["steps"][1]["branches"].append({"label": "مسیر میان‌بر", "to": "interview_pending"})
    return d


def invalid():
    """Three independent problems the engine must report together."""
    d = copy.deepcopy(FIXTURE)
    d["workflow"]["steps"].append(dict(d["workflow"]["steps"][0]))  # duplicate key
    d["workflow"]["steps"][2]["branches"][0]["to"] = "nope"         # unknown target
    d["workflow"]["steps"][-2].pop("outcome")                       # terminal without outcome
    return d


class WorkflowApi(TestCase):
    def setUp(self):
        cache.clear()
        self.job = Job.objects.create(title="مهندس فرایند تولید", status=Job.Status.ACTIVE)
        services.publish_workflow(self.job, copy.deepcopy(FIXTURE))
        self.other = Job.objects.create(title="شغل دیگر", status=Job.Status.ACTIVE)
        self.owner = make_user("owner", Role.JOB_OWNER)
        JobAssignment.objects.create(job=self.job, user=self.owner, role=Role.JOB_OWNER)
        self.wide = make_user("wide", Role.RECRUITMENT_MANAGER)
        self.rec = make_user("rec", Role.RECRUITER)
        JobAssignment.objects.create(job=self.job, user=self.rec, role=Role.RECRUITER)
        self.free = make_user("free", Role.RECRUITER)  # same role, no assignment
        self.w, self.anon = client(self.wide), APIClient()
        self.url = f"/api/v1/jobs/{self.job.id}/workflow/"

    def test_get_active_definition_and_empty_job(self):
        r = self.w.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["version"], 1)
        self.assertEqual(r.json()["definition"]["workflow"]["initial_step"], "identified")
        empty = self.w.get(f"/api/v1/jobs/{self.other.id}/workflow/").json()
        self.assertEqual((empty["version"], empty["definition"]), (0, None))

    def test_scope_and_design_permission(self):
        self.assertEqual(client(self.rec).get(self.url).status_code, 403)   # sees the job, cannot design
        self.assertEqual(client(self.free).get(self.url).status_code, 404)  # out of scope: nonexistent
        self.assertIn(self.anon.get(self.url).status_code, (401, 403))
        self.assertEqual(client(self.owner).get(self.url).status_code, 200)  # job_owner designs own job
        r = client(self.owner).post(self.url, modified(), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["version"], 2)
        jobs = {j["title"]: j["can_design"] for j in self.w.get("/api/v1/jobs/").json()}
        self.assertEqual(jobs, {"مهندس فرایند تولید": True, "شغل دیگر": True})
        jobs_rec = {j["title"]: j["can_design"] for j in client(self.rec).get("/api/v1/jobs/").json()}
        self.assertEqual(jobs_rec, {"مهندس فرایند تولید": False})
        self.assertEqual(self.w.get(self.url).json()["version"], 2)  # owner's publish took effect

    def test_publish_invalid_returns_every_problem_and_stores_nothing(self):
        r = self.w.post(self.url, invalid(), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "invalid_definition")
        errs = "\n".join(r.json()["errors"])
        self.assertIn("duplicate key", errs)
        self.assertIn("targets unknown step", errs)
        self.assertIn("outcome", errs)
        self.assertEqual(self.w.get(self.url).json()["version"], 1)  # nothing published
        self.assertEqual(self.w.post(self.url, [1, 2], format="json").status_code, 400)  # non-object payload

    def test_new_version_pins_running_cases_and_drives_new_ones(self):
        old = services.create_application(job=self.job, applicant_name="الف", phone="09123456789", source="manual")
        r = self.w.post(self.url, modified(), format="json")
        self.assertEqual(r.status_code, 201)
        detail = client(self.rec).get(f"/api/v1/applications/{old.id}/").json()
        self.assertEqual(detail["workflow"]["steps"][0]["name"], "دریافت رزومه")  # pinned to version 1
        new = services.create_application(job=self.job, applicant_name="ب", phone="09123456789", source="manual")
        f = {x["job"]["title"]: x for x in client(self.rec).get("/api/v1/funnel/").json()}["مهندس فرایند تولید"]
        self.assertEqual(f["steps"][0]["name"], "دریافت رزومه (نسخهٔ ۲)")  # funnel follows the active version
        services.advance(application_id=new.pk, branch_label="تکمیل و بازبینی مدارک",
                         actor=self.rec, expected_step="identified")
        services.advance(application_id=new.pk, branch_label="مسیر میان‌بر",
                         actor=self.rec, expected_step="document_ready")
        new.refresh_from_db()
        self.assertEqual(new.current_step, "interview_pending")  # new branch of version 2 works
        self.assertEqual(Application.objects.filter(current_step="interview_pending").count(), 1)


class DesignerUI(TestCase):
    def test_assets_and_js_contract(self):
        self.assertIsNotNone(finders.find("recruitment/designer.css"))
        html = self.client.get("/").content.decode()
        self.assertIn("designer.css", html)
        self.assertNotIn("style=", html.lower())
        self.assertEqual(html.count("<script"), 1)  # only the external app.js
        js = (STATIC / "app.js").read_text()
        for fragment in ("#/designer", "طراح گردش‌کار", "can_design", "invalid_definition",
                         "initial_step", "d-publish", "d-add-step"):
            self.assertIn(fragment, js)
        css = (STATIC / "designer.css").read_text()
        for token in (".dstep", ".dbranch", ".dgrid", "var(--border)"):
            self.assertIn(token, css)
